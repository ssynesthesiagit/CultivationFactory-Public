"""What was, brought back: how a creature stood when an earlier turn began, and one event as it happened.

``remember`` (an effect): how its target stands now is kept with it: its place, Hit Points, Cultivation Points, the conditions
on it, its transformation or stance (``states``: these named states too) and where its Domain Armament floats. The last ten.

``go_back`` (an effect): its target is again as it was when its latest turn began. ``what`` lists what comes back: "place",
"hit_points", "cultivation_points", "conditions" (with the transformation or stance), "armament". ``ask``: the user names one
of them, and any of the turns remembered. "place" also brings back whoever is gone from the battlefield. ``marked``: it is whoever bears
this mark of the user's, wherever that is. ``to``: back to the place this state of the user's on it keeps (``keep_place``). ``paid``: this many of the Cultivation Points stay spent, the price of the return.

``note_event`` (an effect of an "on_event" row): what just happened is kept on the user under a name (``as``), up to ``most``
(dice and formula). Then, about the event kept ``as`` that name:

  with_event        its ``effects`` land on the creature that did it (``on``: "actor"), on whom it was done to ("subject"), or on the
                    row's own target. In them the formula "trigger_damage" is its amount, "$type" its damage type and "$condition" its
                    condition, "$gain" the kind of recovery ("healing" or "temp_hp"), "$resist" the save against such a movement ("str",
                    or "cha" for a teleport). ``on_success``: when what happened allowed a saving throw it is made again, and these
                    rows are for a success.
  retrace           the target is moved as far as the event moved its subject, the same way or (``back``) toward where it began
  repeat_technique  the technique goes off again at the user's own numbers and for its cost: from whoever used it, at whom it was aimed,
                    or with ``anew`` from the user or its Domain Armament at targets the user picks. ``free``: at no cost.
                    One kept when the user passed the saving throw against it ("own_save_succeeded") was aimed at the user alone
  undo_technique    ``what`` it did is turned round: "damage" is healed, a "push" is taken back, a "restriction" ends and
                    the creature may walk 10 feet, "concealment" is lifted

``reopen_wound`` (an effect): the target's largest fresh wound happens to it once more (twice on a Critical Hit): the same Hit
Points, up to ``most``, of the same type, which nothing lessens a second time. ``fresh_wounds`` says what counts.
"""
from __future__ import annotations

import json
from typing import Any

from .relation_models import opposed
from .typed_executor import ABSENT, CONDITION_PREFIX, effect_subjects, _roll, _walk_rows, absent, active, bears_mark, run_effects

MEMORY = "former_states"
_KEPT = 10
_NOTE = "noted_event "


# ------------------------------------------------------------------------------------------------ a creature as it was
def _own_shape(engine: Any, creature: Any, held: Any, states: Any) -> bool:
    from .effect_endings import of_kind
    from .stances import PREFIX

    name = held.condition_id.removeprefix(CONDITION_PREFIX + "state.")
    return held.condition_id.startswith(PREFIX) or name in states or of_kind(engine, creature, held, "transformation")


def _conditions(engine: Any, creature: Any, states: Any) -> dict[str, Any]:
    """The conditions a return restores: the printed ones, what a foe laid on it, and its own shape or stance."""
    from .reaction_triggers import rules

    printed = {CONDITION_PREFIX + name for name in rules()["limits"]["conditions"]}

    def foes(held: Any) -> bool:
        giver = engine.state.actors.get(held.source_actor_id)
        return giver is not None and giver.team_id != creature.team_id and not (held.data or {}).get("zone_id")

    return {key: held for key, held in creature.conditions.items()
            if not (held.data or {}).get("lasts_while") and not held.condition_id.endswith("." + MEMORY)  # it stands as long as what gives it
            and (held.condition_id in printed or foes(held) or _own_shape(engine, creature, held, states))}


def _armament(engine: Any, creature: Any) -> Any:
    from .event_filters import ARMAMENT
    from .zones import typed_zones

    return next((zone for zone in typed_zones(engine) if zone.owner_id == creature.entity_id and zone.source_definition_id == ARMAMENT + "manifest"), None)


def _memory(engine: Any, creature: Any) -> list[dict[str, Any]]:
    held = active(engine, creature, MEMORY)
    return list(held.data["kept"]) if held else []


def remember(ctx: Any, row: dict[str, Any]) -> None:
    from .roll_modifiers import cp_pool

    engine, states = ctx.engine, tuple(row.get("states") or ())
    for creature in effect_subjects(ctx, row, harmful=False):
        pool, zone = cp_pool(creature), _armament(engine, creature)
        now = {"round": engine.state.round_number, "place": creature.position.model_dump(mode="json"), "hit_points": creature.current_hp, "states": states,
               "cultivation_points": creature.resources[pool] if pool else None, "armament": zone.center.model_dump(mode="json") if zone else None,
               "conditions": {key: held.model_dump(mode="json") for key, held in _conditions(engine, creature, states).items()}}
        held, data = active(engine, creature, MEMORY), {"kept": [*_memory(engine, creature), now][-_KEPT:], "label": "", "quiet": True}
        if held:
            engine._update_condition_data(creature, held, data, ctx.source)
        else:
            engine._apply_condition(creature, CONDITION_PREFIX + "state." + MEMORY, ctx.source, ctx.actor.entity_id, expires_on=None, data=data, unavoidable=True)


def _differs(engine: Any, creature: Any, then: dict[str, Any], what: str) -> bool:
    from .roll_modifiers import cp_pool

    if what == "place":
        return then["place"] != creature.position.model_dump(mode="json")
    if what == "hit_points":
        return then["hit_points"] != creature.current_hp
    if what == "cultivation_points":
        return then["cultivation_points"] is not None and then["cultivation_points"] != creature.resources[cp_pool(creature)]
    if what == "armament":
        zone = _armament(engine, creature)
        return bool(zone and then["armament"]) and zone.center.model_dump(mode="json") != then["armament"]
    return set(then["conditions"]) != set(_conditions(engine, creature, then["states"]))


def _restore(ctx: Any, creature: Any, then: dict[str, Any], what: str, paid: int) -> None:
    from .gate2_runtime_models import Position
    from .life_state import _healing_event
    from .movement_paths import to_nearest_space
    from .roll_modifiers import cp_pool

    engine, source = ctx.engine, ctx.source
    if not _differs(engine, creature, then, what) and not (what == "place" and absent(creature)):
        return
    if what == "place":
        for key in [key for key, held in creature.conditions.items() if held.condition_id == ABSENT]:
            engine._remove_condition_instance(creature, key, source, actor_id=ctx.actor.entity_id)
        to_nearest_space(engine, creature, source, by=ctx.actor, near=Position.model_validate(then["place"]))
    elif what == "hit_points":
        before, creature.current_hp = creature.current_hp, min(creature.maximum_hp, then["hit_points"])
        _healing_event(engine, creature, then["hit_points"] - before, source, ctx.actor.entity_id, before)
    elif what == "cultivation_points":
        pool = cp_pool(creature)
        change = max(0, min(then["cultivation_points"], creature.resource_maximums[pool]) - paid) - creature.resources[pool]
        if change > 0:
            engine._gain_resource(creature, pool, change, source, by=ctx.actor.entity_id)
        elif change:
            engine._spend_resource(creature, pool, -change, source)
    elif what == "armament":
        from .gate2_engine import put_area

        put_area(engine, _armament(engine, creature), Position.model_validate(then["armament"]), source)
    else:
        for key, held in _conditions(engine, creature, then["states"]).items():
            if key not in then["conditions"] and key in creature.conditions:
                engine._remove_condition_instance(creature, key, source, actor_id=ctx.actor.entity_id)
        for key, held in then["conditions"].items():
            if key not in creature.conditions:
                engine._apply_condition(creature, held["condition_id"], held["source_definition_id"], held["source_actor_id"],
                                        expires_on=held.get("expires_on"), data=held.get("data"), unavoidable=True)


def _say(creature: Any, then: dict[str, Any], what: str) -> str:
    when = f"as round {then['round']} began for it"
    names = [str((held.get("data") or {}).get("label") or held["condition_id"].rpartition(".")[2]).replace("_", " ").title() for held in then["conditions"].values()]
    return {"place": f"Where it stood {when}", "hit_points": f"{then['hit_points']} Hit Points (it has {creature.current_hp}), {when}",
            "cultivation_points": f"{then['cultivation_points']} Cultivation Points, {when}", "armament": f"Where its Domain Armament floated {when}",
            "conditions": f"Its conditions ({', '.join(names) or 'none'}), {when}"}[what]


def cut_short(ctx: Any, row: dict[str, Any]) -> None:
    """The way it has just moved or teleported is cut in half: it stands in the space nearest to the middle of that way."""
    from .gate2_runtime_models import Position
    from .movement_paths import to_nearest_space

    for creature in effect_subjects(ctx, row, harmful=True):
        walk = ctx.engine.movement_scope(creature.entity_id)
        way = [space.model_dump() for space in walk["way"]] if walk else next(
            event.payload["path"] for event in reversed(ctx.engine.events) if event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == creature.entity_id)
        middle = way[len(way) // 2] if len(way) > 2 else {axis: (way[0].get(axis, 0) + way[-1].get(axis, 0)) // 2 for axis in ("x", "y", "z")}
        to_nearest_space(ctx.engine, creature, ctx.source, by=ctx.actor, near=Position.model_validate(middle))


def go_back(ctx: Any, row: dict[str, Any]) -> None:
    from .blessings import held
    from .save_context import pick

    engine = ctx.engine
    for creature in [who for who in engine.state.actors.values() if bears_mark(who, ctx.actor.entity_id, row["marked"])] if row.get("marked") \
            else effect_subjects(ctx, row, harmful=False):
        kept, wanted = [{"place": held(creature, row["to"], ctx.actor.entity_id).data["place"]}] if row.get("to") else _memory(engine, creature), row["what"]
        if not kept:
            continue
        chosen = [(len(kept) - 1, what) for what in wanted]
        if row.get("ask"):
            # Every state it was really in, the one that costs it the most first.
            ways = {f"{at}.{what}": (at, what) for at in reversed(range(len(kept))) for what in wanted if _differs(engine, creature, kept[at], what)}
            loss = {key: creature.current_hp - kept[at]["hit_points"] if what == "hit_points" else 0 for key, (at, what) in ways.items()}
            ranked = sorted(ways, key=lambda key: -loss[key])
            picked = pick(engine, ctx.actor, "choice:former_state", ctx.action.display_name, ranked, subject=creature, preferred=ranked[:1],
                          labels={key: _say(creature, kept[at], what) for key, (at, what) in ways.items()},
                          trigger=f"{ctx.action.display_name}: which earlier state does {creature.display_name} return to?") if ranked else ()
            chosen = [ways[key] for key in picked]
        for at, what in chosen:
            _restore(ctx, creature, kept[at], what, row.get("paid") or 0)
        if "hit_points" in [what for _at, what in chosen]:
            ctx.typed["damage_undone"] = True  # the blow this answers never landed


# ------------------------------------------------------------------------------------------------ one event as it happened
def _noted(ctx: Any, name: str) -> dict[str, Any] | None:
    held = active(ctx.engine, ctx.actor, _NOTE + name)
    return held.data["event"] if held else None


def _save_of(engine: Any, source: str, condition: str | None) -> tuple[str, int] | None:
    """The saving throw this ability allowed against the damage, or against this condition, and its DC."""
    typed = (getattr(engine.action_catalog.get(source), "parameters", None) or {}).get("typed") or {}
    for row in _walk_rows(typed.get("effects")):
        if row.get("type") == "save" and any(one.get("condition") == condition if condition else one.get("type") == "damage" for one in _walk_rows(row.get("on_fail"))):
            return row["ability"], int((typed.get("numbers") or {}).get("save_dc") or 10)
    return None


def note_event(ctx: Any, row: dict[str, Any]) -> None:
    engine, told = ctx.engine, ctx.engine._event_told
    source = str(told.get("source_id") or "")
    most, amount = row.get("most"), int(told.get("amount") or sum((told.get("amounts") or {}).values()))
    if most:
        amount = min(amount, most["feet"] if "feet" in most else _roll(ctx, ctx.dice(most.get("dice"), formula=most.get("formula")), "AMOUNT"))
    subject, teleport = told.get("subject") or told.get("actor"), told["kind"] == "teleported"
    event = {"kind": told["kind"], "actor": getattr(told.get("actor"), "entity_id", None), "subject": subject.entity_id, "amount": amount,
             "type": str(told.get("damage_type") or "").upper() or None, "condition": told.get("condition"), "source": source,
             "gain": "temp_hp" if told["kind"] == "temp_hp_gained" else "healing", "resist": "cha" if teleport else "str", "save": _save_of(engine, source, told.get("condition")), "sequence": engine.state.event_sequence}
    if told["kind"] in ("moved", "teleported", "forced_moved"):
        way = next(one.payload for one in reversed(engine.events) if one.event_type == "MOVEMENT_COMMITTED" and one.actor_id == subject.entity_id)
        event["path"] = [way["path"][0], way["destination"]]
    if told["kind"] == "technique_used":
        flight = engine._typed_pending_technique["context"]
        event["source"] = flight.action.source_definition_id
        if repeatable(engine, event) is None:
            return
        event["targets"] = [one.entity_id for one in flight.targets if one is not None]
        spot = getattr(flight.intent, "destination", None)
        event["destination"] = spot.model_dump(mode="json") if spot else None
    if told["kind"] == "own_save_succeeded":  # the technique it was made against, as it came at this creature
        if repeatable(engine, event) is None:
            return
        event.update(targets=[subject.entity_id], destination=subject.position.model_dump(mode="json") if engine.action_catalog[source].target_kind == "CELL" else None)
    run_effects(ctx, [{"type": "state", "name": _NOTE + row["as"], "label": f"{row['label']} (kept)", "applies_to": "self", "duration": "until_removed"}])
    held = active(engine, ctx.actor, _NOTE + row["as"])
    engine._update_condition_data(ctx.actor, held, {**held.data, "event": event}, ctx.source)


def with_event(ctx: Any, row: dict[str, Any]) -> None:
    engine, event = ctx.engine, _noted(ctx, row["of"])
    subject = engine.state.actors.get(event[row["on"]]) if row.get("on") else ctx.target
    if subject is None or not subject.active:
        return
    text = json.dumps(row["effects"])
    for word in ("type", "condition", "gain", "resist"):
        text = text.replace("$" + word, str(event[word]))
    rows = json.loads(text)
    if row.get("on_success") is not None and event["save"]:
        ability, dc = event["save"]
        rows = [{"type": "save", "ability": ability, "dc": dc, "applies_to": "target", "on_fail": rows, "on_success": row["on_success"]}]
    before, engine._typed_trigger_damage = getattr(engine, "_typed_trigger_damage", 0), event["amount"]
    try:
        run_effects(ctx.on_hit_context(subject), rows)
    finally:
        engine._typed_trigger_damage = before


def fresh_wounds(engine: Any, owner: Any, who: Any, source: str) -> dict[int, tuple[int, str]]:
    """What each single blow has taken from it since the owner's last turn ended and since it last regained Hit Points:
    {event: (Hit Points, damage type)}. Not what this source dealt itself, nor a wound the source has opened before."""
    wounds, opened = {}, set()
    for event in reversed(engine.events):
        if event.event_type == "TURN_ENDED" and event.actor_id == owner.entity_id:
            break
        if who.entity_id not in event.target_ids:
            continue
        if event.event_type == "HEALING_APPLIED":
            break
        if event.event_type == "WOUND_REOPENED":
            opened.add(event.payload["wound"])
        elif event.event_type == "DAMAGE_COMMITTED" and event.payload["hp_damage"] and event.payload["damage_type"] != "SELF" \
                and event.source_definition_id != source and event.sequence not in opened:
            wounds[event.sequence] = event.payload["hp_damage"], event.payload["damage_type"]
    return wounds


def reopen_wound(ctx: Any, row: dict[str, Any]) -> None:
    if not (wounds := fresh_wounds(ctx.engine, ctx.actor, ctx.target, ctx.source)):
        return
    wound = max(wounds, key=wounds.get)
    amount, kind = wounds[wound]
    ctx.engine._append_event("WOUND_REOPENED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.target.entity_id,), payload={"wound": wound})
    run_effects(ctx, [{"type": "damage", "applies_to": "target", "flat": min(amount, ctx.formula(row["most"])),
                       "damage_types": [kind], "unreducible": True}] * (2 if ctx.critical_hit else 1))


def retrace(ctx: Any, row: dict[str, Any]) -> None:
    from .gate2_runtime_models import Position
    from .movement_paths import to_nearest_space

    engine, event = ctx.engine, _noted(ctx, row["of"])
    start, end = event["path"]
    longest = max(1, *(abs(end[axis] - start[axis]) for axis in "xy"))
    share = min(1, event["amount"] / (longest * engine.grid.square_size_ft)) * (-1 if row.get("back") else 1)
    for creature in effect_subjects(ctx, row, harmful=False):
        spot = {axis: getattr(creature.position, axis) + round((end[axis] - start[axis]) * share) for axis in "xy"}
        spot = {"x": min(max(spot["x"], 0), engine.grid.width - 1), "y": min(max(spot["y"], 0), engine.grid.height - 1), "z": creature.position.z}
        to_nearest_space(engine, creature, ctx.source, by=ctx.actor, near=Position.model_validate(spot))


def repeatable(engine: Any, event: dict[str, Any]) -> Any:
    """The technique of a kept event when it is one that can go off again: no Secret Inheritance or Immortal Art, nothing it
    calls, and gone within a minute."""
    from .observer_information import is_secret_inheritance

    action = engine.action_catalog.get(event["source"])
    typed = ((action.parameters if action else None) or {}).get("typed") or {}
    lasts = typed.get("duration") or {}
    short = lasts.get("kind") in (None, "instant", "rounds", "turn", "special") or str(lasts.get("kind")).startswith("until_") \
        or lasts.get("kind") == "minutes" and int(lasts.get("amount") or 1) <= 1
    if not typed.get("effects") or not short or is_secret_inheritance(action) or "Immortal" in " ".join(typed.get("tags") or ()) \
            or any(effect.get("type") == "summon" for effect in typed["effects"]):
        return None
    return action


def _pay(ctx: Any, action: Any) -> bool:
    from .roll_modifiers import cp_pool

    shared = ctx.damage_cache.get("shared_price")
    if shared is not None and action.source_definition_id in shared:
        return True
    pool, cost = cp_pool(ctx.actor), sum(amount for pool, amount in action.costs if pool.startswith("resource:core."))
    if ctx.actor.resources.get(pool, 0) < cost:
        ctx.rider(f"{action.display_name} would cost {cost} Cultivation Points.")
        return False
    if shared is not None:
        shared.add(action.source_definition_id)
    if cost:
        ctx.engine._spend_resource(ctx.actor, pool, cost, ctx.source)
    return True


def repeat_technique(ctx: Any, row: dict[str, Any]) -> None:
    from .borrowed_abilities import _start, go_off
    from .gate2_runtime_models import Position
    from .save_context import pick

    engine, event = ctx.engine, _noted(ctx, row["of"])
    action, state = repeatable(engine, event), engine.state
    if action is None or not row.get("free") and not _pay(ctx, action):
        return
    caster, targets = state.actors[event["actor"]], [state.actors[key] for key in event["targets"] if state.actors[key].active]
    place, spot = caster.position, Position.model_validate(event["destination"]) if event["destination"] else None
    if row.get("anew"):
        zone, reach = _armament(engine, ctx.actor), max(5, int(action.range_ft or 0))
        places = {"self": ctx.actor.position, **({"armament": zone.center} if zone else {})}
        hostile = any(opposed(one, caster) for one in targets) or not targets
        near = {key: [one for one in state.actors.values() if one.active and (opposed(one, ctx.actor)) == hostile
                      and ("shared_price" not in ctx.damage_cache or one not in targets)
                      and engine._distance_actor_to_cell(one, at) <= reach] for key, at in places.items()}
        ways = [key for key in places if near[key]]
        if not ways:
            return
        where = pick(engine, ctx.actor, "choice:technique_from", action.display_name, ways, subject=ctx.actor, preferred=ways[:1],
                     labels={"self": "From yourself", "armament": "From your Domain Armament"}, trigger=f"{action.display_name}: from where?")[0]
        ids = [one.entity_id for one in sorted(near[where], key=lambda one: engine._distance_actor_to_cell(one, places[where]))]
        picked = pick(engine, ctx.actor, "choice:technique_at", action.display_name, ids, subject=ctx.actor, preferred=ids[:1],
                      labels={key: state.actors[key].display_name for key in ids}, trigger=f"{action.display_name}: at whom?")
        place, targets = places[where], [state.actors[picked[0]]]
        spot = targets[0].position if spot else None
    if targets or spot or action.target_kind == "SELF":
        typed = {**action.parameters["typed"], "numbers": {**action.parameters["typed"].get("numbers", {}), **ctx.numbers}, "use_limit": None}
        go_off(ctx, action.model_copy(update={"owner_id": ctx.actor.entity_id, "costs": (), "parameters": {**action.parameters, "typed": typed}}), _start(place), targets, spot)


def undo_technique(ctx: Any, row: dict[str, Any]) -> None:
    from .gate2_runtime_models import Position
    from .movement_paths import to_nearest_space

    engine, event = ctx.engine, _noted(ctx, row["of"])
    action, what = repeatable(engine, event), row["what"]
    if action is None or not _pay(ctx, action):
        return
    did = [one for one in engine.events if one.sequence > event["sequence"] and one.source_definition_id == event["source"]]
    for creature in list(engine.state.actors.values()):
        rows: list[dict[str, Any]] = []
        if what == "damage":
            dealt = sum(one.payload["reduced_to"] for one in did if one.event_type == "DAMAGE_COMMITTED" and creature.entity_id in one.target_ids)
            rows = [{"type": "healing", "applies_to": "target", "flat": dealt}] if dealt else []
        elif what == "push":
            moved = next((one for one in did if one.event_type == "MOVEMENT_COMMITTED" and one.actor_id == creature.entity_id and one.payload.get("forced")), None)
            if moved:
                to_nearest_space(engine, creature, ctx.source, by=ctx.actor, near=Position.model_validate(moved.payload["path"][0]))
        else:
            hidden = what == "concealment"
            ended = [key for key, held in creature.conditions.items() if held.source_definition_id == event["source"]
                     and (held.condition_id.rpartition(".")[2] in ("invisible", "hidden")) == hidden and (hidden or held.source_actor_id != creature.entity_id)]
            for key in ended:
                engine._remove_condition_instance(creature, key, ctx.source, actor_id=ctx.actor.entity_id)
            rows = [{"type": "rider_step", "applies_to": "target", "distance_ft": 10, "label": "Freed", "no_oa": True}] if ended and not hidden else []
        if rows and creature.active:
            run_effects(ctx.on_hit_context(creature), rows)
