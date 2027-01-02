"""An attack prepared now and made later: its user picks what it waits for and what its hit does besides.

  prepare_attack    {"name": "...", "duration": "until_start_of_next_turn", "waits_for": [{"id": "attack", "name": "..."}],
                    "count_by_cl": [[1, 4, 1]], "effects": [choose_effects rows: the talents it carries], "more": [...]}
                    One state holds what was picked. An ability that changes the preparation adds a row to ``more`` (the
                    ``prepare`` word of its ``upgrades``): {"while": a state it needs, "count": more triggers, "riders": more talents,
                    "waits_for": [more triggers to pick from], "rows": [...]}.
  prepared_riders   {"name": "...", "when": "before" | "hit" | "miss"}: runs what the preparation holds for that moment. A hit or a
                    miss ends it, unless one of those rows "stays".

A held row is {"when", "where": event_filters limits, "effects", "stays"}; a talent's effect belongs to the hit unless it says
"when": "before". "per_forgone_attack": its dice are dealt once for each attack its user gives up as it prepares. The act it answers is a reaction row whose ``where`` names the state and the triggers it stands for
({"prepared": "...", "for": ["attack"]}), so asking, paying and reach are those of every other Reaction. In a held row "$act" is the
trigger that was met.
"""
from __future__ import annotations

import json
from dataclasses import replace
from typing import Any


def held(actor: Any, name: str) -> tuple[str, dict[str, Any]] | None:
    from .typed_executor import PREFIX, slug

    return next(((key, condition.data["prepared"]) for key, condition in actor.conditions.items()
                 if condition.condition_id == PREFIX + slug(name) and "prepared" in (condition.data or {})), None)


def waits(actor: Any, line: dict[str, Any]) -> bool:
    """Whether the actor's preparation of this name waits for one of these."""
    found = held(actor, line["prepared"])
    return found is not None and not set(found[1]["waits_for"]).isdisjoint(line["for"])


def prepare(ctx: Any, row: dict[str, Any]) -> None:
    from .action_variants import forgo_rest
    from .effect_choose_from import picked_options
    from .event_filters import _holds_state
    from .typed_executor import PREFIX, effect_expiry, remove_conditions, slug
    from .typed_reactions import after_condition

    engine, actor, name, cl = ctx.engine, ctx.actor, row["name"], int(ctx.numbers["cl"])
    own = replace(ctx, target=actor)
    more = [extra for extra in row.get("more") or [] if not extra.get("while") or _holds_state(engine, actor, extra["while"])]
    triggers = [trigger for extra in more for trigger in extra.get("waits_for") or []] + row["waits_for"]
    count = next(number for low, high, number in row["count_by_cl"] if low <= cl <= high) + sum(extra.get("count", 0) for extra in more)
    waiting = picked_options(own, {"name": name, "count": count, "result": "waits for these triggers", "options": [
        {"label": trigger["id"], "display_label": trigger["name"]} for trigger in triggers]})
    riders = [option for spec in row["effects"] for option in picked_options(
        own, {**spec, "count": spec.get("count", 1) + sum(extra.get("riders", 0) for extra in more)})]
    rows = [{"when": effect.get("when", "hit"), "effects": [effect]} for option in riders for effect in option["effects"]]
    for one in list(rows):
        effect = one["effects"][0]
        if effect.get("per_forgone_attack"):
            forgone = forgo_rest(engine, actor, ctx.action)
            if not forgone:
                rows.remove(one)
            # a row of its own: the talent's printed dice stay as they are for the next preparation
            one["effects"] = [{**effect, "dice_by_cl": [[low, high, dice * forgone, sides] for low, high, dice, sides in effect["dice_by_cl"]]}]
    rows += [held_row for extra in more for held_row in extra.get("rows") or []]
    label = f"{name}: " + "; ".join([*(option["display_label"] for option in waiting), *(option["display_label"] for option in riders)])
    remove_conditions(engine, actor, None, actor.entity_id, PREFIX + slug(name))
    engine._apply_condition(actor, PREFIX + slug(name), ctx.source, actor.entity_id, expires_on=effect_expiry(ctx, row, actor, condition=True),
                            data={"label": label, "name": name, "prepared": {"waits_for": [option["label"] for option in waiting], "rows": rows}})
    after_condition(own, "state." + slug(name), actor)  # what its user does "when preparing"


def _due(ctx: Any, row: dict[str, Any], found: dict[str, Any]) -> list[dict[str, Any]]:
    from .event_filters import fits

    return [one for one in found["rows"] if one["when"] == row["when"]
            and fits(ctx.engine, ctx.actor, one.get("where") or {}, {"actor": ctx.actor, "subject": ctx.target})]


def run_held(ctx: Any, row: dict[str, Any]) -> None:
    """``from: "$event:ended_effect"`` uses the expired preparation, never a fresh one."""
    from .condition_requirements import remove_instance
    from .typed_executor import run_effects

    found = (None, row["from"]["data"]["prepared"]) if "from" in row else held(ctx.actor, row["name"])
    if found is None:
        return
    iid, prepared = found
    rows = _due(ctx, row, prepared)
    if iid and row["when"] != "before" and not any(one.get("stays") for one in rows):
        remove_instance(ctx.engine, ctx.actor, iid, ctx.source)
    answers = ctx.typed.get("answers_to") or [""]
    act = next((name for name in answers if name in prepared["waits_for"] and name != "any"), answers[0])
    for one in rows:
        run_effects(ctx, json.loads(json.dumps(one.get("effects") or []).replace("$act", act)))


def regain_reaction(ctx: Any, row: dict[str, Any]) -> None:
    """``economy`` "action": the same for the Action ("immediately take 1 full Action")."""
    economy = row.get("economy") or "reaction"
    setattr(ctx.actor, f"{economy}_available", True)
    ctx.engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id,
                             payload={"log": f"{ctx.actor.display_name} regains their {economy.title()}."})


def with_reaction(ctx: Any, row: dict[str, Any]) -> None:
    """What the Reaction (or, with ``economy`` "bonus_action", the Bonus Action) buys on the spot ("spend your restored Reaction to ...").
    ``by`` "target": the chosen creature's own ("allies may use their Reactions to ...")."""
    from .typed_executor import run_effects

    held = row.get("economy", "reaction") + "_available"
    payer = ctx.target if row.get("by") == "target" else ctx.actor
    if getattr(payer, held):
        if row.get("optional"):
            from .save_context import pick
            from .typed_reactions import can_react
            if not can_react(ctx.engine, payer) or not pick(ctx.engine, payer, "join", ctx.action.display_name, ["Join"], subject=payer):
                return
        setattr(payer, held, False)
        run_effects(ctx, row["effects"])


def _acting(engine: Any, foe: Any, of: str | None) -> set[str]:
    """What the creature is in the middle of. ``of``: "technique": only a technique, or the attack one makes;
    "teleport": only the teleport it has just made."""
    from .movement_steps import context
    from .typed_reactions import _source_attack_kinds, _typed

    if of == "teleport":
        return {"teleport"} if (getattr(engine, "_teleporting", None) or [None])[0] == foe.entity_id else set()
    technique, attack = getattr(engine, "_typed_pending_technique", None), getattr(engine, "_typed_pending_attack", None)
    acts = {"technique"} if technique and technique["actor"] == foe.entity_id else set()
    if attack and attack["attacker"] == foe.entity_id and not (
            of == "technique" and {"weapon", "unarmed"} & _source_attack_kinds(_typed(engine, attack["source_id"]))):
        acts.add("attack")
    if of != "technique":
        acts |= {name for name, there in (("step", context(engine, foe)), ("beginning", getattr(engine, "_act_beginning", None) == foe.entity_id),
                                          ("check", getattr(engine, "_check_pending", None) == foe.entity_id)) if there}
    return acts


def if_acting(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import run_effects

    if _acting(ctx.engine, ctx.target, row.get("of")):
        run_effects(ctx, row["effects"])


def fail_act(ctx: Any, row: dict[str, Any]) -> None:
    """The act being answered fails, whatever it is, and what it cost is lost: the technique, the attack, the step, the check, or the
    act about to begin. ``kept``: a stopped act keeps its economy and resources, including a Reaction.
    ``refund``: a technique's cost comes back. ``spares: "self"``: a technique fails only against whoever answers it and still reaches its other targets."""
    from .movement_steps import stop_movement
    from .paid_relocation import preserve_pending
    from .technique_interception import give_back

    engine, foe = ctx.engine, ctx.target
    acts = _acting(engine, foe, row.get("of"))
    if "technique" in acts:
        reached = engine._typed_pending_technique["context"]
        if row.get("spares") and len(reached.targets) > 1:
            reached.targets = [target for target in reached.targets if target is not ctx.actor]
        else:
            preserve_pending(engine, "_typed_countered")
            engine._typed_countered = True
            if row.get("refund"):
                give_back(engine, foe, reached.action, ctx.source)
    if "attack" in acts:
        attack = engine._typed_pending_attack
        preserve_pending(engine, "_typed_negated")
        engine._typed_negated = {*engine._typed_negated, (attack["attacker"], attack["target"])}
    if "step" in acts:
        stop_movement(ctx, row)
    if "teleport" in acts:
        from . import zones

        gone, foe.position = foe.position, engine._teleporting[1]
        path = [gone.model_dump(mode="json"), foe.position.model_dump(mode="json")]
        engine._append_event("MOVEMENT_COMMITTED", ctx.source, actor_id=foe.entity_id,
                             payload={"destination": path[1], "path": path, "cost_ft": 0, "teleport": True, "forced": True})
        zones.on_moved(engine, foe, gone, foe.position, forced=True)
    if "beginning" in acts:
        engine._act_beginning = "kept" if row.get("kept") else None
    if "check" in acts:
        preserve_pending(engine, "_typed_roll_outcome")
        engine._typed_roll_outcome = {**(getattr(engine, "_typed_roll_outcome", None) or {}), foe.entity_id: "failure"}
    if acts:
        engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(foe.entity_id,),
                             payload={"log": f"{ctx.action.display_name}: what {foe.display_name} was doing fails."})


def put_off(engine: Any, actor: Any, candidate: Any) -> bool:
    """A state whose rule ``puts_off`` acts holds this one back, unpaid, until the end of the creature's turn; it is over with that."""
    from .condition_requirements import remove_instance
    from .history_feed import note
    from .typed_executor import condition_rule_instances

    held, economy = next((c for c, rule in condition_rule_instances(actor) if rule.get("puts_off")), None), candidate.kind.value
    if held is None:
        return False
    remove_instance(engine, actor, held.instance_id, held.source_definition_id)
    actor.turn_flags["put_off"] = {"economy": economy, "source": candidate.source_definition_id, "targets": list(candidate.target_ids),
                                   "destination": candidate.destination and candidate.destination.model_dump(mode="json")}
    setattr(actor, economy.lower() + "_available", False)
    note(engine, held.source_definition_id, actor, f"{actor.display_name}: {candidate.display_name} is held back until the end of the turn.")
    return True


def resume_put_off(engine: Any, actor: Any) -> None:
    """The held-back act happens now, if it still can; otherwise it is lost and what it would have cost is kept."""
    from .gate2_runtime_models import ActionIntent
    from .history_feed import note
    from .placement_menu import resolve as place
    from .technique_interception import activation

    kept = actor.turn_flags.pop("put_off", None)
    if kept is None or not actor.active:
        return
    setattr(actor, kept["economy"].lower() + "_available", True)
    candidate = next((c for c in engine.legal_candidates() if c.source_definition_id == kept["source"] and list(c.target_ids) == kept["targets"]
                      and (c.destination and c.destination.model_dump(mode="json")) == kept["destination"]), None)
    if candidate is None:
        setattr(actor, kept["economy"].lower() + "_available", False)
        note(engine, kept["source"], actor, f"{actor.display_name}: the held-back act is no longer possible and is lost.")
        return
    ending = engine._active_intent
    intent = ActionIntent(intent_id=f"put-off:{engine.state.event_sequence}", reaction_decisions=ending.reaction_decisions if ending else (),
                          **{key: getattr(candidate, key) for key in ("decision_id", "candidate_id", "state_version", "actor_id", "target_ids", "destination")})
    action = engine.action_catalog[candidate.source_definition_id]
    with activation(engine, actor, action, candidate, intent):
        placed = place(engine, actor, action, candidate, intent)
        if engine._pay_action(actor, action) and engine._resolve_action(actor, action, *placed) is not False:
            engine._run_final_riders("resolution_final", engine, actor, action, candidate, intent)


def _blow(engine: Any, actor: Any, action: Any, intent: Any) -> dict[str, Any]:
    """What kind of act begins: a weapon attack, and whether it is aimed past the spaces beside its user."""
    if action is None:
        return {}
    typed = action.parameters.get("typed") or {}
    aimed = [engine.state.actors[one] for one in intent.target_ids if one in engine.state.actors]
    far = (any(engine._distance_actor_to_actor(actor, one) > 5 for one in aimed)
           or not aimed and intent.destination is not None and engine._distance_actor_to_cell(actor, intent.destination) > 5)
    return {"ranged": far, **({"typed": typed} if typed else {}), **({"attack": True} if action.resolution_kind == "ATTACK" or typed.get("weapon") else {})}


def act_begins(engine: Any, actor: Any, economy: str, source_id: str | None, action: Any = None, via: str | None = None, intent: Any = None,
               typed: dict[str, Any] | None = None) -> bool:
    """A creature is about to take an Action, a Bonus Action or a Reaction it has paid for (creature_acts). False: it no longer happens, and what
    it cost is lost, except that fail_act "kept" gives ``action`` and its costs back. ``via`` is the button pressed, ``typed`` what a Reaction
    does."""
    from .paid_relocation import paid
    from .technique_interception import give_back
    from .typed_executor import condition_rules
    from .typed_reactions import dispatch_creature_reactions, on_event

    outer, engine._act_beginning, before = getattr(engine, "_act_beginning", None), actor.entity_id, engine.state.event_sequence
    try:
        event = {"actor": actor, "subject": actor, "source_id": source_id or via, "via": via, "paid": paid(engine, actor),
                 **({"typed": typed} if typed else _blow(engine, actor, action, intent))}
        dispatch_creature_reactions(engine, actor, "creature_acts", accept=lambda row, _watcher: economy in row["economies"], event=event)
        on_event(engine, {"kind": "creature_acts", **event})
        if engine._act_beginning == "kept":
            setattr(actor, economy.lower() + "_available", True)
            if action:
                give_back(engine, actor, action, via)
            else:  # Reactions pay within their own resolution, not through a button.
                for resource, amount in paid(engine, actor).items():
                    engine._gain_resource(actor, resource, amount, source_id, cost_source_id=source_id)
        return engine.state.event_sequence == before or engine._act_beginning == actor.entity_id and actor.active and not any(
            rule.get("no_actions") for rule in condition_rules(actor))
    finally:
        engine._act_beginning = outer


def leaving_space(engine: Any, mover: Any, previous: Any, nxt: Any) -> None:
    """A creature is about to leave its space (leaves_space): asked as a move begins, and on the step out of the watcher's reach; a
    reading that says "leaving" an area of the watcher: on the step out of that area."""
    from . import zones
    from .movement_steps import context
    from .typed_reactions import dispatch_creature_reactions, physical_melee_reach

    zones.on_moment(engine, mover, "move")
    first = not context(engine, mover).get("travelled_ft")
    if first:
        from .wheel_moves import watch
        watch(engine, mover)

    def asked(row: dict[str, Any], watcher: Any) -> bool:
        if limit := (row.get("where") or {}).get("leaving_range"):
            return engine._distance_actor_to_actor(watcher, mover) <= limit < engine._distance_actor_to_actor(watcher, mover, target_position=nxt)
        if (row.get("where") or {}).get("leaving"):
            areas = zones.owned(engine, watcher, row["where"]["leaving"])
            return any(zones._inside(engine, mover, zone) for zone in areas) and not any(zones._inside(engine, mover, zone, nxt) for zone in areas)
        reach = physical_melee_reach(engine, watcher) or 5
        return first or engine._distance_actor_to_actor(watcher, mover) <= reach < engine._distance_actor_to_actor(watcher, mover, target_position=nxt)

    dispatch_creature_reactions(engine, mover, "leaves_space", accept=asked)


# {"type": "charge", "distance_ft": "half_speed", "when": "before"}: a straight walk to where the strike reaches the creature;
# "turns": true: it may bend. It is a move like any other: whoever it leaves may strike, unless it is a "flash", which rough ground
# does not slow either.
def _charge_path(engine: Any, actor: Any, foe: Any, reach: int, row: dict[str, Any], numbers: dict[str, Any]) -> tuple[Any, ...] | None:
    from .granted_movement import path_cost
    from .typed_executor import condition_rules, movement_distance_ft, reaction_walks, step_rule

    feet = movement_distance_ft(engine, actor, row["distance_ft"], numbers) + sum(int(r.get("charge_plus_ft") or 0) for r in condition_rules(actor))
    (legal, _), start = step_rule(engine, actor), actor.position

    def straight(end: Any) -> tuple[Any, ...] | None:
        way = {axis: getattr(end, axis) - getattr(start, axis) for axis in "xyz"}
        steps = max(map(abs, way.values()))
        cells = [start.model_copy(update={axis: getattr(start, axis) + round(far * n / steps) for axis, far in way.items()}) for n in range(steps + 1)]
        return tuple(cells) if all(legal(a, b) for a, b in zip(cells, cells[1:])) else None

    if row.get("ignore_target"):
        ray = (start.model_copy(update={"x": x, "y": y}) for x, y in engine.grid.ray_cells(start, foe.position))
        end = next(cell for cell in ray if engine._distance_actor_to_actor(actor, foe, actor_position=cell) <= reach)
        path = straight(end)
        return path if path and path_cost(engine, actor, path) <= feet else None
    for end, walk in reaction_walks(engine, actor, feet).items():  # nearest first
        if end == start or engine._distance_actor_to_actor(actor, foe, actor_position=end) > reach:
            continue
        path = walk if row.get("turns") else straight(end)
        if path and (row.get("flash") or path_cost(engine, actor, path) <= feet):
            return path
    return None


def _reach(ctx: Any) -> int:
    from .attack_reach import maximum

    return maximum(ctx.engine, ctx.actor, ctx.action, base=ctx.action.reach_ft or 5, opportunity=False)


def charge(ctx: Any, row: dict[str, Any]) -> None:
    from .attack_reach import melee_reach
    from .flight import step_allowed
    from .granted_movement import movement_mode, resolve_path
    from .terrain_materials import placement_legal

    reach = melee_reach(ctx.engine, ctx.actor) if row.get("ignore_target") else _reach(ctx)
    if row.get("pass_target"):
        start, at = ctx.actor.position, ctx.target.position
        dx, dy = at.x - start.x, at.y - start.y
        n = max(abs(dx), abs(dy), 1)
        path = [start]
        while len(path) < n + 2 or ctx.engine._distance_actor_to_actor(ctx.actor, ctx.target, actor_position=path[-1]) == 0:
            i = len(path)
            path.append(start.model_copy(update={"x": start.x + round(dx * i / n), "y": start.y + round(dy * i / n)}))
        mode = movement_mode(ctx.engine, ctx.actor, path)
        if path[1] == start or not placement_legal(ctx.engine, ctx.actor, path[-1], observed=True) or not all(
                step_allowed(ctx.engine, ctx.actor, a, b, mode=mode, observed=True) for a, b in zip(path, path[1:])):
            return  # straight above it, or a wall or somebody else behind it: stays beside it
    elif ctx.engine._distance_actor_to_actor(ctx.actor, ctx.target) <= reach:
        return
    else:
        path = _charge_path(ctx.engine, ctx.actor, ctx.target, reach, row, ctx.numbers)
    if path:
        resolve_path(ctx.engine, ctx.actor, path, ctx.source, feet=(len(path) - 1) * ctx.engine.grid.square_size_ft * 2, intent=ctx.intent,
                     provokes=not row.get("flash"), ignore_oa_from=(ctx.target.entity_id,) if row.get("ignore_target") or row.get("pass_target") else ())


def charge_reaches(ctx: Any, effects: list[dict[str, Any]]) -> bool:
    """Whether what is done before the strike (by the ability, or by the preparation it answers with) brings the creature into reach."""
    from .motion import legal_weapons

    for row in effects:
        found = held(ctx.actor, row["name"]) if row.get("type") == "prepared_riders" else None
        for effect in [row, *(effect for one in (_due(ctx, row, found[1]) if found else ()) for effect in one.get("effects") or [])]:
            if effect["type"] == "move_then_attack":
                return bool(legal_weapons(ctx.engine, ctx.actor, ctx.target, ctx.action, effect))
            if effect["type"] == "charge" and _charge_path(ctx.engine, ctx.actor, ctx.target, _reach(ctx), effect, ctx.numbers):
                return True
    return False


def launch(ctx: Any, row: dict[str, Any]) -> None:
    """{"type": "launch", "feet": 15, "dice": [2, 6]}: straight up, the creature's move ends, and it falls for the printed dice."""
    from . import falling
    from .movement_steps import stop_movement

    stop_movement(ctx, row)
    falling.displace(ctx.engine, ctx.target, row["feet"] // 5, ctx.source, settle_after=False)
    falling.settle(ctx.engine, ctx.source, ctx.intent, dice=row["dice"])
