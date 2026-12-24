"""Traps: small areas set to go off. An area is one when its data says {"trap": {"reach_ft": 5, "stays": false}}.

  reach_ft  how far from the trap a creature may be for it to strike when it is made to go off (a dart: 90; a snare: 5)
  stays     it stays armed once it has gone off (a tripwire); any other trap is spent
  wary      a creature that knows of it saves with Advantage (a tripwire)

A creature maintains as many as its Proficiency Bonus; the oldest makes room. Its ``trap_rules`` blocks change that:
"limit" ("pb": that many more), "height_ft_by_cl" (how high its traps reach), "snaps" (a trap set on an enemy goes off at
once), "perception_penalty"; each may name a state it needs ("while"). An enemy knows of a trap only when its passive
Perception meets the Save DC. Every trap that goes off is the event ``trap_triggered``: by its owner, on the creature it
struck, ``harmed`` when that creature failed its save or lost Hit Points to it.
"""
from __future__ import annotations

import copy
from dataclasses import replace
from typing import Any

FALSE_TRIGGER = "false_trigger"


def _rules(engine: Any, owner: Any) -> list[dict[str, Any]]:
    from .typed_executor import active

    return [row for row in engine.typed_passive_rows.get(owner.entity_id, ()) if row.get("block") == "trap_rules"
            and (not row.get("while") or active(engine, owner, row["while"]) is not None)]


def is_trap(zone: Any) -> bool:
    return bool(zone.active and zone.trigger_profile.get("trap"))


def owned(engine: Any, owner: Any) -> list[Any]:
    from .zones import typed_zones

    return [zone for zone in typed_zones(engine) if zone.owner_id == owner.entity_id and is_trap(zone)]


def shaped(engine: Any, owner: Any, spec: dict[str, Any], cl: int) -> dict[str, Any]:
    """The trap as its owner's talents build it: how high its wires reach."""
    heights = [int(feet) for row in _rules(engine, owner) for low, high, feet in row.get("height_ft_by_cl") or () if low <= cl <= high]
    return {**spec, "height_ft": max(heights)} if heights else spec


def make_room(engine: Any, owner: Any, pb: int) -> None:
    from .zones import remove

    limit = pb + sum(pb if row["limit"] == "pb" else int(row["limit"]) for row in _rules(engine, owner) if row.get("limit"))
    mine = [zone for zone in owned(engine, owner) if not zone.trigger_profile["trap"].get("beyond_limit")]
    for old in mine[:max(0, len(mine) + 1 - limit)]:
        remove(engine, old, "REPLACED")


def set_down(engine: Any, owner: Any, zone: Any) -> None:
    """A trap was just set: on an enemy's own space it goes off at once, for whoever can snap one there."""
    from .zones import _inside, fire_trigger, hostile_to

    if any(row.get("snaps") for row in _rules(engine, owner)):
        for creature in list(engine.state.actors.values()):
            if creature.active and hostile_to(engine, zone, creature) and _inside(engine, creature, zone):
                fire_trigger(engine, zone, creature, "enter")
                return


def unnoticed(engine: Any, zone: Any, creature: Any) -> bool:
    """Whether this enemy does not know the trap is there."""
    from .ability_checks import ordinary_check_bonus

    if not is_trap(zone) or not (owner := engine.state.actors.get(zone.owner_id)) or owner.team_id == creature.team_id:
        return False
    penalty = max((int(row.get("perception_penalty") or 0) for row in _rules(engine, owner)), default=0)
    return 10 + ordinary_check_bonus(engine, creature, "WIS", "Perception") - penalty < int(zone.trigger_profile["numbers"]["save_dc"])


def clicks(engine: Any, zone: Any, creature: Any, owner: Any, typed: dict[str, Any]) -> bool:
    """A trap rigged with a False Trigger only clicks the first time (True); the second time it strikes better."""
    from .effect_kinds import republish
    from .typed_reactions import on_event

    rig = zone.trigger_profile.get("rig")
    if rig == FALSE_TRIGGER:
        zone.trigger_profile["rig"] = "clicked"
        republish(engine, zone, zone.source_definition_id)
        on_event(engine, {"kind": "trap_clicked", "actor": owner, "subject": creature, "source_id": zone.source_definition_id,
                          "zone_id": zone.zone_id})
        return True
    if rig == "clicked":
        typed["effects"] = [{**row, "advantage": True} if row.get("type") == "attack" else row for row in typed["effects"]]
        typed["reaction_save_modes"] = {creature.entity_id: "DISADVANTAGE"}
    elif zone.trigger_profile["trap"].get("wary") and not unnoticed(engine, zone, creature):
        typed["reaction_save_modes"] = {creature.entity_id: "ADVANTAGE"}
    return False


def went_off(engine: Any, zone: Any, creature: Any, owner: Any, before: int) -> None:
    from .typed_reactions import on_creature_event
    from .zones import remove

    harmed = any(event.event_type == "DAMAGE_COMMITTED" and creature.entity_id in event.target_ids
                 or event.event_type == "SAVE_ROLLED" and event.actor_id == creature.entity_id and not event.payload.get("success")
                 for event in engine.events[before:])
    if not zone.trigger_profile["trap"].get("stays"):
        remove(engine, zone, "SPRUNG")
    on_creature_event(engine, creature, "trap_triggered", by=owner, source_id=zone.source_definition_id, harmed=harmed,
                      zone_id=zone.zone_id)


def spring(ctx: Any, row: dict[str, Any]) -> None:
    """One of the user's armed traps goes off at the target: any that reaches it (and lies ``within_ft`` of it). The user picks."""
    from .needle import ask
    from .zones import _turn_key, fire_trigger

    engine, target = ctx.engine, ctx.target
    within = int(row.get("within_ft") or 10_000)
    near = {}
    for zone in owned(engine, ctx.actor):
        feet = min(engine.grid.distance_ft(cell, target.position) for cell in zone.affected_cells)
        if feet <= min(within, int(zone.trigger_profile["trap"].get("reach_ft") or 5)) and not any(
                key.endswith(f":{target.entity_id}") and when == _turn_key(engine) for key, when in zone.per_turn_triggered.items()):
            near[zone.zone_id] = zone
    if near:
        chosen = ask(engine, ctx.intent, f"spring-trap:{ctx.source}", ctx.actor, "choice:spring_trap", list(near),
                     labels={key: zone.trigger_profile.get("name") or "Trap" for key, zone in near.items()},
                     name=ctx.action.display_name, prompt="Which trap goes off?", target_id=target.entity_id)
        fire_trigger(engine, near[chosen[0]], target, "enter")


def _kinds(ctx: Any) -> dict[str, Any]:
    """The traps the user knows how to set, by name: each the action that sets it."""
    known: dict[str, Any] = {}
    for key in ctx.actor.action_ids:
        action = ctx.engine.action_catalog[key]
        if _built(action):
            known.setdefault(action.display_name.split(" (")[0], action)
    return known


def _built(action: Any) -> dict[str, Any] | None:
    spec = ((action.parameters or {}).get("typed") or {}).get("zone_spec") or {}
    return spec if spec.get("trap") else None


def _layer(ctx: Any, trap: dict[str, Any], own: str | None, place: str) -> None:
    """The effect of one more trap the user knows is built into this one ("triggers")."""
    from .needle import ask

    known = _kinds(ctx)
    more = [name for name in known if name != own]
    if more:
        chosen = ask(ctx.engine, ctx.intent, f"layer-trap:{place}", ctx.actor, "choice:layer_trap", more, labels={name: name for name in more},
                     name=ctx.action.display_name, prompt="Which other trap is built into it?", allow_decline=True)
        for name in chosen:
            trap["triggers"][0]["effects"].extend(copy.deepcopy(_built(known[name])["triggers"][0]["effects"]))


def rig(ctx: Any, row: dict[str, Any]) -> None:
    """The user's newest trap gets this trigger (``rig``), or the effect of one more trap (``layer``)."""
    from .effect_kinds import republish

    mine = owned(ctx.engine, ctx.actor)
    if mine:
        if row.get("layer"):
            _layer(ctx, mine[-1].trigger_profile, mine[-1].trigger_profile.get("name"), mine[-1].zone_id)
        else:
            mine[-1].trigger_profile["rig"] = row["rig"]
        republish(ctx.engine, mine[-1], ctx.source)


def set_several(ctx: Any, row: dict[str, Any]) -> None:
    """The user sets ``count`` traps at once ("pb") in free spaces within ``within_ft``, at no further cost. ``layered``: each
    may hold a second one's effect; ``effects``: what each does besides; ``beyond_limit``: they do not count as maintained;
    ``duration``: how long they stay armed, instead of their own."""
    from .gate2_runtime_models import Position
    from .needle import ask, cell_id, position_of
    from .zones import create, free_square

    engine, actor, known = ctx.engine, ctx.actor, _kinds(ctx)
    foes = [other for other in engine.state.actors.values() if other.active and other.team_id != actor.team_id]
    reach = int(row["within_ft"]) // engine.grid.square_size_ft
    here = actor.position
    cells = [Position(x=here.x + dx, y=here.y + dy, z=here.z) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
             if engine.grid.in_bounds((here.x + dx, here.y + dy))]
    taken = {(zone.center.x, zone.center.y) for zone in owned(engine, actor)}
    cells = sorted((cell for cell in cells if (cell.x, cell.y) not in taken and free_square(engine, cell)), key=lambda cell: (
        min((engine.grid.distance_ft(cell, foe.position) for foe in foes), default=0), engine.grid.distance_ft(cell, here), cell.y, cell.x))
    if not known or not cells:
        return
    count = int(ctx.numbers["pb"]) if row["count"] == "pb" else int(row["count"])
    name = ctx.action.display_name
    spaces = ask(engine, ctx.intent, f"set-traps:{ctx.source}", actor, "choice:trap_spaces", [cell_id(cell) for cell in cells],
                 labels={cell_id(cell): f"{cell.x},{cell.y}" for cell in cells}, maximum=count, default_count=count, name=name,
                 space_cells={cell_id(cell): {"x": cell.x, "y": cell.y, "z": cell.z} for cell in cells},
                 prompt=f"Where are the traps? Up to {count} spaces.")
    for place in spaces:
        kind = ask(engine, ctx.intent, f"trap-kind:{place}", actor, "choice:trap_kind", list(known), labels={one: one for one in known},
                   name=name, prompt=f"Which trap is at {place}?")[0]
        action = known[kind]
        spec = copy.deepcopy(_built(action))
        if row.get("layered"):
            _layer(ctx, spec, kind, place)
        spec["triggers"][0]["effects"].extend(copy.deepcopy(row.get("effects") or []))
        if row.get("beyond_limit"):
            spec["trap"]["beyond_limit"] = True
        if row.get("duration"):
            spec["duration"] = row["duration"]
        create(replace(ctx, action=action, typed=action.parameters["typed"], targets=[], damage_cache={}), spec, at=position_of(place))


def copy_beside(ctx: Any, row: dict[str, Any]) -> None:
    """One more trap of the kind that just clicked, in the free space beside it nearest to the target."""
    from .gate2_runtime_models import Position
    from .zones import free_square, sync_inside

    engine, clicked = ctx.engine, next((zone for zone in reversed(owned(ctx.engine, ctx.actor))
                                        if zone.trigger_profile.get("rig") == "clicked"), None)
    if clicked is None:
        return
    centre = clicked.center
    spaces = [Position(x=centre.x + dx, y=centre.y + dy, z=centre.z) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
              if (dx or dy) and engine.grid.in_bounds((centre.x + dx, centre.y + dy))]
    spaces = [cell for cell in spaces if free_square(engine, cell)]
    if spaces:
        make_room(engine, ctx.actor, int(ctx.numbers["pb"]))
        cell = min(spaces, key=lambda one: engine.grid.distance_ft(one, ctx.target.position))
        profile = {key: value for key, value in clicked.trigger_profile.items() if key != "rig"}
        zone = clicked.model_copy(deep=True, update={
            "zone_id": f"zone:typed:{ctx.actor.entity_id}:{engine.state.event_sequence + 1}", "center": cell, "affected_cells": (cell,),
            "trigger_profile": profile, "per_turn_triggered": {}, "created_round": engine.state.round_number})
        engine.state.zones[zone.zone_id] = zone
        engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=ctx.actor.entity_id, payload={"zone": zone.model_dump(mode="json")})
        sync_inside(engine, ctx.source)
