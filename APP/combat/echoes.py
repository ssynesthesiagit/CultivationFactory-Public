"""Effects that read earlier rolls, promises and damage from the fight journal."""

from . import typed_executor as te
from .gate2_runtime_models import Position
from .save_context import pick


def _choose(ctx, key, labels, *, optional=False):
    if labels:
        answer = pick(ctx.engine, ctx.actor, key, ctx.action.display_name, list(labels), labels=labels,
                      optional=optional, subject=ctx.actor, intent=ctx.intent)
        if answer:
            return answer[0]


def answers(engine, owner, creatures, row):
    """Rank the available old rolls by how far the die favours the chosen side."""
    nearby = {a.entity_id: a for a in creatures if a.active
              and engine.grid.distance_ft(owner.position, a.position) <= row["range_ft"]}
    if row.get("donor") == "self":
        nearby = {owner.entity_id: owner}
    if row.get("donor") == "ally":
        nearby = {i: a for i, a in nearby.items() if i != owner.entity_id and a.team_id == owner.team_id}
    dice = {}
    for event in reversed(engine.events):
        if event.actor_id in nearby and event.event_type in ("ATTACK_ROLLED", "SAVE_ROLLED", "CHECK_ROLLED"):
            if die := event.payload.get("actor", event.payload).get("natural_result"):
                dice.setdefault(event.actor_id, die)
                if len(dice) == len(nearby):
                    break
    def advantage(key):
        friendly = {"self": False, "ally": True}.get(row.get("donor"), nearby[key].team_id == owner.team_id)
        return (dice[key] - 10.5) * (-1 if row.get("reverse") else 1) * (1 if friendly else -1)

    return [(nearby[key], dice[key], advantage(key)) for key in sorted(dice, key=advantage, reverse=True)]


def recall_die(ctx, row):
    """Name a recorded d20 before the next roll. A missing answer cannot be chosen."""
    engine, owner = ctx.engine, ctx.actor
    answers_here = answers(engine, owner, engine.state.actors.values(), row)
    nearby = {a.entity_id: a for a, _, _ in answers_here}
    dice = {a.entity_id: die for a, die, _ in answers_here}
    if not row.get("every"):
        labels = {i: f"{nearby[i].display_name} rolled {die}" for i, die in dice.items()}
        chosen = _choose(ctx, "answer", labels, optional=True)
        if not chosen:
            return
        dice = {chosen: dice[chosen]}
    for key, value in dice.items():
        target = {"self": ctx.target, "ally": owner}.get(row.get("donor"), nearby[key])
        value = 21 - value if row.get("reverse") else value
        offer = dict(who="any", rolls=["attack", "check", "save"], op="set", when="before",
                     value=value)
        if row.get("uses") == 2:
            offer["then"] = {"always": [dict(type="condition", applies_to="protected", condition="repeated_die",
                duration="one_minute", condition_data=dict(label=f"Repeat {value}", on_roll=dict(offer)))]}
        engine._remove_condition(target, "condition:typed.repeated_die", ctx.source)
        te.block_condition(ctx.on_hit_context(target), dict(type="condition", applies_to="target", condition="repeated_die",
            condition_data=dict(label=f"Repeat {value}", on_roll=offer),
            duration="until_start_of_your_next_turn" if row.get("every") else "one_minute"))


def set_terms(ctx, row):
    """A single promise per debtor and creditor. An unbroken promise may renew at another price."""
    other, owner, engine = ctx.target, ctx.actor, ctx.engine
    if not row.get("against") and not row.get("mutual"):
        options = {owner.entity_id: "Spare me"} if row.get("pay") else {owner.entity_id: "Do not attack me", "stay": "Stay put"}
        options.update({a.entity_id: f"Do not attack {a.display_name}" for a in engine.state.actors.values()
                        if a.active and a is not owner and a.team_id == owner.team_id
                        and (not row.get("pay") or engine._distance_actor_to_actor(owner, a) <= 60)})
        against = _choose(ctx, "promise", options)
        if not against:
            return
        row = {**row, "against": against}
    cid = te.mark_condition_id(row["name"], owner.entity_id)
    for held in list(other.conditions.values()):
        if held.condition_id == cid:
            engine._remove_condition_instance(other, held.instance_id, ctx.source)
            previous, = held.data["on_expire"]
            settle_terms(ctx, {**previous, "renew": None, "pay": None})
    duration = "until_end_of_your_next_turn" if row.get("mutual") else "until_end_of_next_turn"
    terms = {**row, "type": "settle_terms", "since": engine.state.event_sequence}
    label = "Do not attack each other" if row.get("mutual") else (
        "Stay put" if row["against"] == "stay" else "Spare " + engine.state.actors[row["against"]].display_name)
    engine._apply_condition(other, cid, ctx.source, owner.entity_id,
        expires_on=te.effect_expiry(ctx, {"duration": duration}, other, condition=True),
        data={"label": row["name"] + " · " + label, "numbers": ctx.numbers, "on_expire": [terms]})


def settle_terms(ctx, row):
    engine, owner, other = ctx.engine, ctx.actor, ctx.target
    if row.get("collect"):
        for bearer in engine.state.actors.values():
            for held in list(bearer.conditions.values()):
                if held.source_actor_id != owner.entity_id:
                    continue
                for debt in held.data.get("on_expire", ()):
                    if debt["type"] == "settle_terms":
                        engine._remove_condition_instance(bearer, held.instance_id, ctx.source)
                        te.run_effects(ctx.on_hit_context(bearer), debt["consequence"] + row["then"])
        return
    # Only the named turn counts, except for mutual promises which begin as soon as signed.
    started = row.get("mutual")
    for event in engine.events[row["since"]:]:
        if event.event_type == "TURN_STARTED" and event.actor_id == other.entity_id:
            started = True
        if not started:
            continue
        if row.get("mutual"):
            pair = {owner.entity_id: other.entity_id, other.entity_id: owner.entity_id}
            broken = event.event_type == "ATTACK_ROLLED" and pair.get(event.actor_id) in event.target_ids
        elif event.actor_id != other.entity_id:
            continue
        elif row["against"] == "stay":
            broken = event.event_type == "MOVEMENT_COMMITTED"
        else:
            broken = event.event_type == "ATTACK_ROLLED" and row["against"] in event.target_ids
        if broken:
            te.run_effects(ctx.on_hit_context(engine.state.actors[event.actor_id]), row["consequence"])
            return
    if row.get("renew"):
        set_terms(ctx, {**row, "consequence": row["renew"], "renew": None})
    if row.get("pay"):
        te.run_effects(ctx.on_hit_context(engine.state.actors[row["against"]]), row["pay"])


def wounds(engine, previous, creatures):
    """Undo movement as we read backwards, so a wound belongs to the square it happened on."""
    positions = {a.entity_id: a.position for a in creatures}
    for event in reversed(engine.events):
        if event.event_type == "ROUND_STARTED":
            if not previous:
                break
            previous = False
        elif event.event_type == "MOVEMENT_COMMITTED" and event.actor_id in positions and event.payload.get("path"):
            positions[event.actor_id] = Position.model_validate(event.payload["path"][0])
        elif not previous and event.event_type == "DAMAGE_COMMITTED":
            for key in event.target_ids:
                if key in positions and event.payload["hp_damage"]:
                    yield positions[key], event.payload["hp_damage"]


def bank_harm(ctx, row):
    """Keep either some of an incoming packet or wounds measured around a point."""
    charge = dict(type="release_harm", name=row["name"], damage_type=row["damage_type"])
    if row.get("radius_ft"):
        point = ctx.destination or ctx.intent.destination
        history = wounds(ctx.engine, row.get("previous"), ctx.engine.state.actors.values())
        amount = sum(n for cell, n in history if ctx.engine.grid.distance_ft(cell, point) <= row["radius_ft"]) // row["divisor"]
        charge.update(point=point.model_dump(), radius_ft=row["radius_ft"])
    else:
        amount = ctx.formula("trigger_damage")
        charge["range_ft"] = row["range_ft"]
    charge["amount"] = min(amount, row["cap"])
    _hold(ctx, charge)


def _hold(ctx, charge):
    te.state(ctx, dict(type="state", name=charge["name"], applies_to="self", duration="until_end_of_your_next_turn",
                       label=f"{charge['name']} · {charge['amount']}", rule={}, on_expire=[charge]))


def release_harm(ctx, row):
    engine, owner = ctx.engine, ctx.actor
    if "amount" not in row:
        held = te.active(engine, owner, row["name"])
        if not held:
            return
        charge, = held.data["on_expire"]
        engine._remove_condition_instance(owner, held.instance_id, ctx.source)
        if row.get("extend"):
            return _hold(ctx, {**charge, "amount": charge["amount"] + row["extend"]})
        row = {**charge, **row}
    amount = row["amount"] // row.get("divisor", 1)
    foes = [a for a in engine.state.actors.values() if a.active and a.team_id != owner.team_id]
    if row.get("direct"):
        targets = [ctx.target]
    elif row.get("radius_ft"):
        point = (ctx.destination or ctx.intent.destination) if row.get("relocate") else Position.model_validate(row["point"])
        targets = [a for a in foes if engine._distance_actor_to_cell(a, point) <= row["radius_ft"]]
    else:
        choices = {a.entity_id: a.display_name for a in foes if engine._distance_actor_to_actor(owner, a) <= row["range_ft"]}
        key = _choose(ctx, "delivery", choices)
        targets = [engine.state.actors[key]] if key else []
    packet = dict(type="damage", applies_to="target", flat=amount, damage_types=[row["damage_type"]])
    for target in targets:
        te.run_effects(ctx.on_hit_context(target), [packet, *row.get("then", [])])


def first_turn(ctx, row):
    """Only the first member of this group to begin a turn receives all its shares."""
    if "batch" in row:
        for actor in ctx.engine.state.actors.values():
            for held in list(actor.conditions.values()):
                if actor is not ctx.target and held.data.get("spec", {}).get("batch") == row["batch"]:
                    ctx.engine._remove_condition_instance(actor, held.instance_id, ctx.source)
        te.run_effects(ctx, row["consequence"])
        return
    batch = ctx.engine.state.event_sequence
    effects = [{**item, "dice": {**item["dice"], "count": item["dice"]["count"] * len(ctx.targets)}}
               if "dice" in item else item for item in row["consequence"]]
    te.activate(ctx, dict(name=row["name"], applies_to="target", duration="one_minute", batch=batch, once=True,
                          own_turn_start=[dict(type="first_turn", batch=batch, consequence=effects)]))


def pass_mark(ctx, row):
    """At the turn boundary a mark gets one chance to pass to a new bearer."""
    mark, owner, target = row["mark"], ctx.actor, ctx.target
    if row.get("pass"):
        if not te.bears_mark(target, owner.entity_id, mark):
            return
        choices = [a for a in ctx.engine.state.actors.values() if a.active and a.team_id == target.team_id
                   and not te.bears_mark(a, owner.entity_id, mark)
                   and ctx.engine._distance_actor_to_actor(a, target) <= row["radius_ft"]]
        if not choices:
            return
        ctx = ctx.on_hit_context(min(choices, key=lambda a: ctx.engine._distance_actor_to_actor(a, target)))
    te.block_mark(ctx, dict(type="mark", mark=mark, applies_to="target", duration="one_minute"))
    te.state(ctx, dict(name=mark, applies_to="target", duration="until_end_of_next_turn",
                       on_expire=[{**row, "pass": True}]))


def veil(ctx, row):
    """The viewers are chosen at the instant the veil falls."""
    for target in te.effect_subjects(ctx, row, harmful=False):
        viewers = [a.entity_id for a in ctx.engine.state.actors.values() if a is not target
                   and (a.team_id == target.team_id) == (row["who"] == "ally")
                   and ctx.engine._distance_actor_to_actor(target, a) > row["beyond_ft"]]
        if viewers:
            te.state(ctx.on_hit_context(target), dict(name=row["name"], applies_to="target", duration=row["duration"],
                rule={"veil": "hostile" if row["who"] == "enemy" else "area", "viewers": viewers, "unsearchable": True}))


def unvisited_step(ctx, row):
    """A separately budgeted walk to new ground. Read history only when offering this walk.
    ``applies_to: "self"``: the user walks instead of the target. ``since: "own_turn"``: ground is new again if it was last trodden before
    the walker's latest turn began. ``then`` follows the step, which is then no choice; ``otherwise`` happens when no new ground is in reach."""
    from . import granted_movement
    from .action_legality import vetoed

    engine, mover, feet = ctx.engine, ctx.actor if row.get("applies_to") == "self" else ctx.target, row["distance_ft"]
    intent, past = ctx.intent or engine._active_intent, engine.events
    if row.get("since") == "own_turn":
        past = past[max((i for i, e in enumerate(past) if e.event_type == "TURN_STARTED" and e.actor_id == mover.entity_id), default=0):]
    visited = {(p["x"], p["y"], p.get("z", 0)) for event in past
               if event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == mover.entity_id
               for p in event.payload.get("path", ())}
    smooth = mover.turn_flags.get("ignore_difficult_ft", 0)
    mover.turn_flags["ignore_difficult_ft"] = feet
    try:
        routes = granted_movement.candidates(engine, mover, feet, intent, ctx.source, native_modes=True)
        options = {key: c for key, c in routes.items() if c.destination != mover.position
                   and (c.destination.x, c.destination.y, c.destination.z) not in visited and not vetoed(engine, mover, c, None)}
        if options:
            labels = {key: f"Walk to {c.destination.x},{c.destination.y} ({c.movement_cost_ft} ft)" for key, c in options.items()}
            choice = pick(engine, mover, "walk", ctx.action.display_name, list(labels), labels=labels,
                          subject=mover, intent=intent, optional="then" not in row)
            if choice:
                engine._resolve_movement(mover, options[choice[0]], intent, granted_ft=feet,
                                         ignore_oa_from=tuple(engine.state.actors))
                te.run_effects(ctx, row.get("then", []))
        else:
            te.run_effects(ctx, row.get("otherwise", []))
    finally:
        mover.turn_flags["ignore_difficult_ft"] = smooth
