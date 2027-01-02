"""Traps: small areas set to go off. An area is one when its data says {"trap": {"reach_ft": 5, "stays": false}}.

  reach_ft  how far from the trap a creature may be for it to strike when it is made to go off (a dart: 90; a snare: 5)
  stays     it stays armed once it has gone off (a tripwire), and begins to wait anew; any other trap is spent
  wary      a creature that knows of it saves with Advantage (a tripwire)
  kind      another thing that lies in wait and goes off, with a count of its own: a "sigil". Enemies see it. ``beyond_limit``
            keeps one out of the count; ``most``: no more of this very name; ``most_a_round``: so many of the kind strike one creature in a round
  set_off_by  its maker chooses what sets it off as it is laid down: [[text, who, moment], ...] for every trigger that names no
            moment of its own. Moments: "enter", "struck" (what it is on takes damage), "word" (``spring_trap`` with "moment")
  holds     it holds a technique of its maker (combat/borrowed_abilities.py), which its trigger lets go ("release_technique")

A creature maintains as many as its Proficiency Bonus; the oldest makes room. Its ``trap_rules`` blocks change that:
"limit" ("pb": that many more), "height_ft_by_cl" (how high its traps reach), "snaps" (a trap set on an enemy goes off at
once), "stays" (going off uses none of them up), "perception_penalty"; each may name a state it needs ("while") and the ``kind`` it speaks of. An enemy knows of a trap only when its passive
Perception meets the Save DC. Every trap that goes off is the event ``trap_triggered`` ("<kind>_triggered"): by its owner, on the creature it
struck, ``harmed`` when that creature failed its save or lost Hit Points to it.
"""
from __future__ import annotations

import copy
from dataclasses import replace
from typing import Any

from .relation_models import opposed

FALSE_TRIGGER = "false_trigger"


def _rules(engine: Any, owner: Any, kind: str | None = None) -> list[dict[str, Any]]:
    from .typed_executor import active

    return [row for row in engine.typed_passive_rows.get(owner.entity_id, ()) if row.get("block") == "trap_rules" and row.get("kind") == kind
            and (not row.get("while") or active(engine, owner, row["while"]) is not None)]


def is_trap(zone: Any) -> bool:
    return bool(zone.active and zone.trigger_profile.get("trap"))


def owned(engine: Any, owner: Any, kind: str | None = None) -> list[Any]:
    from .zones import typed_zones

    return [zone for zone in typed_zones(engine) if zone.owner_id == owner.entity_id and is_trap(zone) and zone.trigger_profile["trap"].get("kind") == kind]


def armed(ctx: Any, spec: dict[str, Any]) -> dict[str, Any] | None:
    """The trap with what its maker chooses as it is laid down: what sets it off, and the technique it holds (None: it holds none)."""
    from .save_context import pick

    trap, spec = spec["trap"], copy.deepcopy(spec)
    if trap.get("set_off_by"):
        ways = {str(number): way for number, way in enumerate(trap["set_off_by"])}
        chosen = pick(ctx.engine, ctx.actor, "choice:set_off_by", ctx.action.display_name, list(ways), subject=ctx.actor, optional=False,
                      preferred=["0"], labels={key: way[0] for key, way in ways.items()}, trigger=f"{spec['name']}: what sets it off?")
        _text, who, moment = ways[chosen[0]]
        spec["triggers"] = [trigger if trigger.get("on") else {**trigger, "who": who, "on": [moment]} for trigger in spec["triggers"]]
    return _loaded(ctx, spec)


def _loaded(ctx: Any, spec: dict[str, Any]) -> dict[str, Any] | None:
    """The trap with the technique it ``holds``, named on every row that lets it go (None: there is none to hold)."""
    from .borrowed_abilities import set_aside

    if not spec["trap"].get("holds"):
        return spec
    technique, spec = set_aside(ctx, spec["trap"]["holds"], spec["name"]), copy.deepcopy(spec)
    for trigger in spec["triggers"]:
        trigger["effects"] = [{**row, "technique": technique} if row["type"] == "release_technique" else row for row in trigger["effects"]]
    return spec if technique else None


def shaped(engine: Any, owner: Any, spec: dict[str, Any], cl: int) -> dict[str, Any]:
    """The trap as its owner's talents build it: how high its wires reach."""
    heights = [int(feet) for row in _rules(engine, owner) for low, high, feet in row.get("height_ft_by_cl") or () if low <= cl <= high]
    return {**spec, "height_ft": max(heights)} if heights else spec


def make_room(engine: Any, owner: Any, pb: int, trap: dict[str, Any] | None = None, name: str | None = None) -> None:
    from .zones import remove

    trap = trap or {}
    if trap.get("beyond_limit"):
        return
    kind = trap.get("kind")
    limit = pb + sum(pb if row["limit"] == "pb" else int(row["limit"]) for row in _rules(engine, owner, kind) if row.get("limit"))
    mine = [zone for zone in owned(engine, owner, kind) if not zone.trigger_profile["trap"].get("beyond_limit")]
    alike = [zone for zone in mine if zone.trigger_profile["name"] == name] if trap.get("most") else []
    for old in {zone.zone_id: zone for zone in (*mine[:max(0, len(mine) + 1 - limit)], *alike[:max(0, len(alike) + 1 - trap.get("most", 0))])}.values():
        remove(engine, old, "REPLACED")


def _struck(engine: Any, zone: Any) -> str:
    return f"struck_round_{engine.state.round_number}:{zone.trigger_profile['trap'].get('kind')}"


def had_enough(engine: Any, zone: Any, creature: Any) -> bool:
    most = (zone.trigger_profile.get("trap") or {}).get("most_a_round")
    return bool(most and creature.turn_flags.get(_struck(engine, zone), 0) >= most)


def set_down(engine: Any, owner: Any, zone: Any) -> None:
    """A trap was just set: on an enemy's own space it goes off at once, for whoever can snap one there."""
    from .zones import _inside, fire_trigger, hostile_to, remove

    rules = _rules(engine, owner)
    immediate = any(row.get("immediate") for row in rules)
    if immediate or any(row.get("snaps") for row in rules):
        for creature in list(engine.state.actors.values()):
            if creature.active and hostile_to(engine, zone, creature) and _inside(engine, creature, zone):
                fire_trigger(engine, zone, creature, "enter")
                break
    if immediate and zone.active:
        remove(engine, zone, "SPRUNG")


def unnoticed(engine: Any, zone: Any, creature: Any) -> bool:
    """Whether this enemy does not know the trap is there."""
    from .ability_checks import ordinary_check_bonus

    if not is_trap(zone) or zone.trigger_profile["trap"].get("kind") or not (owner := engine.state.actors.get(zone.owner_id)) or owner.team_id == creature.team_id:
        return False
    if creature.team_id in zone.trigger_profile["trap"].get("found_by", ()):
        return False
    penalty = max((int(row.get("perception_penalty") or 0) for row in _rules(engine, owner)), default=0)
    return 10 + ordinary_check_bonus(engine, creature, "WIS", "Perception") - penalty < int(zone.trigger_profile["numbers"]["save_dc"])


def find(ctx: Any, row: dict[str, Any]) -> None:
    """A Cultivation Check finds each hidden enemy trap within ``range_ft`` whose Save DC it meets: {"type": "find_traps", "range_ft": 60}
    (``advantage``: the check is made with Advantage)."""
    from .effect_kinds import republish
    from .history_feed import note
    from .on_hit_data import roll_aspect

    engine, actor = ctx.engine, ctx.actor
    near = [zone for zone in engine.state.zones.values() if unnoticed(engine, zone, actor)
            and min(engine.grid.distance_ft(actor.position, cell) for cell in zone.affected_cells) <= int(row["range_ft"])]
    if near and not row.get("automatic"):
        dcs = {zone.zone_id: int(zone.trigger_profile["numbers"]["save_dc"]) for zone in near}
        shared = {}
        near = [z for z in near if roll_aspect(ctx, "Cultivation Check", dcs[z.zone_id], row, foe=z, shared=shared).total >= dcs[z.zone_id]]
    for zone in near:
        zone.trigger_profile["trap"] = {**zone.trigger_profile["trap"], "found_by": [actor.team_id]}
        republish(engine, zone, zone.source_definition_id)
    note(engine, ctx.source, actor, f"{ctx.action.display_name}: " + (", ".join(f"{zone.trigger_profile['name']} at {zone.center.x + 1}, {zone.center.y + 1}" for zone in near)
                                                                    or "no hidden trap found") + ".")


def fit(ctx, row):
    """Attach attack riders to this installed trap for this instance of a timed state."""
    from .action_geometry import here
    from .object_interaction import _newest_instances
    from .state_events import record_zone_update

    for zone in here(ctx.engine, ctx.actor):
        for iid in _newest_instances(ctx.actor, ["state." + row["while_state"]], ctx.source, ctx.actor.entity_id):
            zone.trigger_profile["fitting"] = {"instance": iid, "on_hit": row["on_hit"], "on_miss": row["on_miss"]}
            record_zone_update(ctx.engine, zone)


def rearm(ctx, row):
    """Do not consume the trap after this delivery. Ordinary turn limits still apply."""
    ctx.damage_cache["_rearmed"] = True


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
    fitting = zone.trigger_profile.get("fitting")
    if fitting and fitting["instance"] in owner.conditions:
        for attack in typed["effects"]:
            if attack["type"] == "attack":
                for branch in ("on_hit", "on_miss"):
                    attack.setdefault(branch, []).extend(fitting[branch])
    if rig == "clicked":
        typed["effects"] = [{**row, "advantage": True} if row.get("type") == "attack" else row for row in typed["effects"]]
        typed["reaction_save_modes"] = {creature.entity_id: "DISADVANTAGE"}
    elif zone.trigger_profile["trap"].get("wary") and not unnoticed(engine, zone, creature):
        typed["reaction_save_modes"] = {creature.entity_id: "ADVANTAGE"}
    return False


def went_off(engine: Any, zone: Any, creature: Any, owner: Any, before: int, *, rearmed=False) -> None:
    from .state_events import record_zone_update
    from .typed_reactions import on_creature_event
    from .zones import remove

    harmed = any(event.event_type == "DAMAGE_COMMITTED" and creature.entity_id in event.target_ids
                 or event.event_type == "SAVE_ROLLED" and event.actor_id == creature.entity_id and not event.payload.get("success")
                 for event in engine.events[before:])
    if zone.trigger_profile["trap"].get("most_a_round"):
        creature.turn_flags[_struck(engine, zone)] = creature.turn_flags.get(_struck(engine, zone), 0) + 1
    if not rearmed and not zone.trigger_profile["trap"].get("stays") and not zone.trigger_profile.get("maintains") and not any(row.get("stays") for row in _rules(engine, owner)):
        remove(engine, zone, "SPRUNG")
    else:
        zone.trigger_profile["went_off_round"] = engine.state.round_number
        record_zone_update(engine, zone)
    on_creature_event(engine, creature, f"{zone.trigger_profile['trap'].get('kind') or 'trap'}_triggered", by=owner, source_id=zone.source_definition_id, harmed=harmed,
                      zone_id=zone.zone_id)


def reaching(engine: Any, actor: Any, target: Any, row: dict[str, Any]) -> dict[str, Any]:
    """The user's armed traps (of this ``kind``) that this row can make go off at the target now; ``anywhere``: however far off they were set."""
    from .zones import _applies, _turn_key

    within, moment, near = int(row.get("within_ft") or 10_000), row.get("moment") or "enter", {}
    for zone in owned(engine, actor, row.get("kind")):
        feet = min(engine.grid.distance_ft(cell, target.position) for cell in zone.affected_cells)
        if (row.get("anywhere") or feet <= min(within, int(zone.trigger_profile["trap"].get("reach_ft", 5)))) and not any(
                key.endswith(f":{target.entity_id}") and when == _turn_key(engine) for key, when in zone.per_turn_triggered.items()) and any(
                moment in trigger["on"] and _applies(engine, zone, target, trigger) for trigger in zone.trigger_profile["triggers"]):
            near[zone.zone_id] = zone
    return near


def spring(ctx: Any, row: dict[str, Any]) -> None:
    """One of the user's armed traps goes off at the target: any that reaches it (and lies ``within_ft`` of it). The user picks.
    ``otherwise``: what happens when none does."""
    from .needle import ask, checkpoint_id
    from .typed_executor import run_effects
    from .zones import fire_trigger

    engine, target = ctx.engine, ctx.target
    near = reaching(engine, ctx.actor, target, row)
    if near:
        chosen = ask(engine, ctx.intent, checkpoint_id(engine, "spring_trap", ctx.source), ctx.actor, "choice:needle.spring_trap", list(near),
                     labels={key: zone.trigger_profile.get("name") or "Trap" for key, zone in near.items()},
                     name=ctx.action.display_name, prompt="Which trap goes off?", target_id=target.entity_id, required=True)
        fire_trigger(engine, near[chosen[0]], target, row.get("moment") or "enter")
    else:
        run_effects(ctx, row.get("otherwise") or [])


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
    return spec if spec.get("trap") and spec["triggers"] and not spec["trap"].get("kind") else None  # a bare line has nothing to lend


def _layer(ctx: Any, trap: dict[str, Any], own: str | None, place: str) -> None:
    """The effect of one more trap the user knows is built into this one ("triggers")."""
    from .needle import ask, checkpoint_id

    known = _kinds(ctx)
    more = [name for name in known if name != own]
    if more:
        chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "layer_trap", place), ctx.actor, "choice:needle.layer_trap", more, labels={name: name for name in more},
                     name=ctx.action.display_name, prompt="Which other trap is built into it?", allow_decline=True)
        for name in chosen:
            built_in = _loaded(ctx, _built(known[name]))
            trap["triggers"][0]["effects"].extend(copy.deepcopy(built_in["triggers"][0]["effects"]) if built_in else [])


def rig(ctx: Any, row: dict[str, Any]) -> None:
    """The newest trap gets this trigger (``rig``), another trap (``layer``) or a follow-up (``then``, e.g. release_technique)."""
    from .effect_kinds import own_areas, republish

    mine = own_areas(ctx.engine, ctx.actor, row) if row.get("area_source") else owned(ctx.engine, ctx.actor)
    if mine and row.get("while_state"):  # one chosen trap carries the follow-up for this state instance
        from .save_context import pick
        from .typed_executor import active

        labels = {z.zone_id: f"{z.trigger_profile['name']} at {z.center.x},{z.center.y}" for z in mine}
        chosen = pick(ctx.engine, ctx.actor, "rig", ctx.action.display_name, list(labels), subject=ctx.actor, labels=labels)
        if not chosen:
            return
        mine = [ctx.engine.state.zones[chosen[0]]]
        mine[0].trigger_profile["then_until"] = active(ctx.engine, ctx.actor, row["while_state"]).instance_id
    if mine:
        if row.get("layer"):
            _layer(ctx, mine[-1].trigger_profile, mine[-1].trigger_profile.get("name"), mine[-1].zone_id)
        else:
            mine[-1].trigger_profile.update({"then": row["then"]} if row.get("then") else {"rig": row["rig"]})
        republish(ctx.engine, mine[-1], ctx.source)


def _sharpen(rows: list[dict[str, Any]], more: list[dict[str, Any]]) -> bool:
    """Whoever this trap catches suffers ``more`` damage: all of it on a failed save or a hit, else half. False: the trap rolls nothing."""
    rolls = False
    for row in rows:
        if row["type"] == "extra_targets":
            rolls |= _sharpen(row["effects"], more)
        elif row["type"] == "save":
            row["on_fail"], rolls = [*row["on_fail"], *({**one, "save_half": True} for one in more)], True
        elif row["type"] == "attack":
            row["on_hit"], row["on_miss"], rolls = [*row["on_hit"], *more], [*row["on_miss"], {"type": "half_damage", "effects": more}], True
    return rolls


def set_several(ctx: Any, row: dict[str, Any]) -> None:
    """The user sets ``count`` traps at once ("pb") in free spaces within ``within_ft``, at no further cost. ``layered``: each
    may hold a second one's effect; ``effects``: what each does besides; ``caught``: what whoever it catches suffers besides (``_sharpen``);
    ``beyond_limit``: they do not count as maintained; ``duration``: how long they stay armed, instead of their own.
    ``under_target``: one trap instead, where the target stands, which goes off at once and is used up."""
    from .factory_compiler import _expected_damage
    from .gate2_runtime_models import Position
    from .needle import ask, cell_id, checkpoint_id, position_of
    from .zones import create, fire_trigger, free_square, remove

    engine, actor, known = ctx.engine, ctx.actor, _kinds(ctx)
    if not known:
        return
    name = ctx.action.display_name
    if row.get("under_target"):
        spaces = [cell_id(ctx.target.position)]
    else:
        foes = [other for other in engine.state.actors.values() if other.active and opposed(other, actor)]
        reach = int(row["within_ft"]) // engine.grid.square_size_ft
        here = actor.position
        cells = [Position(x=here.x + dx, y=here.y + dy, z=here.z) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                 if engine.grid.in_bounds((here.x + dx, here.y + dy))]
        taken = {(zone.center.x, zone.center.y) for zone in owned(engine, actor)}
        cells = sorted((cell for cell in cells if (cell.x, cell.y) not in taken and free_square(engine, cell)), key=lambda cell: (
            min((engine.grid.distance_ft(cell, foe.position) for foe in foes), default=0), engine.grid.distance_ft(cell, here), cell.y, cell.x))
        if not cells:
            return
        count = int(ctx.numbers["pb"]) if row["count"] == "pb" else int(row["count"])
        spaces = ask(engine, ctx.intent, checkpoint_id(engine, "set_traps", ctx.source), actor, "choice:needle.trap_spaces", [cell_id(cell) for cell in cells],
                     labels={cell_id(cell): f"{cell.x},{cell.y}" for cell in cells}, maximum=count, default_count=count, name=name,
                     space_cells={cell_id(cell): {"x": cell.x, "y": cell.y, "z": cell.z} for cell in cells},
                     prompt=f"Where are the traps? Up to {count} spaces.", required=True)
    for number, place in enumerate(spaces, 1):
        kind = ask(engine, ctx.intent, checkpoint_id(engine, "trap_kind", place), actor, "choice:needle.trap_kind", list(known), labels={one: one for one in known},
                   preferred=sorted(known, key=lambda one: -_expected_damage(_built(known[one])["triggers"][0]["effects"], known[one].parameters["typed"]["numbers"])),
                   name=name, prompt=f"Which trap goes in space {number} of {len(spaces)}?", required=True)[0]
        action = known[kind]
        spec = copy.deepcopy(_built(action))
        if row.get("layered"):
            _layer(ctx, spec, kind, place)
        spec["triggers"][0]["effects"].extend(copy.deepcopy(row.get("effects") or []))
        if row.get("caught") and not _sharpen(spec["triggers"][0]["effects"], row["caught"]):
            spec["triggers"][0]["effects"].append({"type": "save", "ability": "DEX", "dc": "technique_save_dc", "applies_to": "target", "on_fail": row["caught"], "on_success": [{"type": "half_damage"}]})
        if row.get("beyond_limit"):
            spec["trap"]["beyond_limit"] = True
        if row.get("duration"):
            spec["duration"] = row["duration"]
        trap = create(replace(ctx, action=action, typed=action.parameters["typed"], targets=[], damage_cache={}), spec, at=position_of(place))
        if row.get("under_target"):
            fire_trigger(engine, trap, ctx.target, "enter")
            if trap.active:
                remove(engine, trap, "SPRUNG")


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
