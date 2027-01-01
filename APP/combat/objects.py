"""Destructible objects and structures on the map (per D&D 5.5e): placeable on the map, attackable, with the abilities whose text damages objects/structures/barriers using them.

What an object is and how damage works on it is combat/object_rules.py (the numbers: combat/rules/objects.json). This plug-in
is everything that touches the fight:

  the map        objects placed on a tabletop map ("map_objects" in the sealed arena, combat/tabletop.py to_battlefield) become
                 RuntimeObjectState records the first time the fight looks (seed), through _update_object, so a saved fight
                 replays them; a blocking one (door, gate, pillar) fills its square, like a wall, until it is destroyed
  Attack an object   a player's Action: one weapon's attacks (Extra Attack included) against an object in reach or range,
                 against its AC. Talents that change what a weapon does to objects are "object_damage" rows (block
                 "object_damage" in combat/rules/feature_blocks.d/sysv2_objects.json): Work-Axe Eye's Proficiency Bonus,
                 Gate-Splitting Blow's extra dice past the Damage Threshold (one variant of the action per way to pay it),
                 Great Destroyer's double damage, ...
  object_damage  an effect type for a technique's own text ("It takes 40 Force or Necrotic damage, ignoring Resistance and
                 treating Damage Threshold as 0": Crumble Matter, Reduce Structure): aimed at an object it rolls and deals
                 that damage; aimed at a creature it does nothing (that half of the text stays the GM's). Every source uses
                 this one row type: the printed limits ride the row as data -- "needs"/"forbids" tags (which object the text
                 names), "fixed_amount": true (a printed fixed amount, so no damage roll happens and activation potency has
                 no roll to join), and per-source permissions answered through the object_damage_modifiers hook
  area techniques   a technique whose own text says objects in its area take its damage ("Objects and ordinary barriers
                 inside take double damage") has an "object_damage" row for that feature: after its effects ran, each object
                 in the area takes the technique's damage roll (an object makes no saving throw: the texts have it "take" the
                 damage, not half), doubled once when the text says so; a row's "dice" gives objects their own printed amount
                 ("Objects ... in the line take 24d10 Ruin damage automatically"), its "formula" an amount without dice ("2*cl"; of its "damage_type", else of
                 the technique's first); "ignites": loose things that burn catch fire, and nothing takes damage
 direct rows    (an attack technique aimed at an object) also take "add_pb": true, or how many times (Black Trace's Crack) and "after_effects": the
                ability's own top-level row types to run after the attack at the object, hit or miss (Unbound Trace's price);
                like every object row they take the tag words "needs"/"needs_any"/"forbids", read by allows at
                offering (object_targets) and at the roll (_direct) alike
 add_pb_for   one printed "or" list of object words ("an unattended object, brittle structure or ordinary barrier"): the
                Proficiency Bonus is added when the object carries ANY of the tags. A word that is really a group of
                words ("a brittle structure" is a structure that is fragile) is one entry of the general
                "add_pb_for_groups" key instead: a list of tag groups, any ONE of which must match in full. The same
                key names a creature kind ("construct") on the creature side, where the typed damage row's own
                "bonus_if_kind" (combat/creature_types.py) carries it -- the two readers never overlap, because
                an object target never reaches the creature attack path and a creature target never reaches these.
 object delivery  an attack effect's own opt-in, for a technique whose hit payload is one of its named effects rather than an
                  ordinary "damage" row: "object_target": "unattended" | "any" (which objects it may be aimed at),
                  "object_before_effects": [types] (the action's top-level rows that still resolve before the attack, such as a
                  release's payment), "object_on_hit_effects": [types] (the attack's on-hit rows that run at the object once it is
                  hit). The attack rolls against the object's AC exactly as any object attack does; the payload effect itself
                  decides what a hit does (Destructive Blast: "One creature or object")
 upgrade rows   ("on": "upgrade") what another ability of the same character adds to a direct row's damage: "of" names the
                  abilities (or "aspect" all of one Aspect), "costs" what its user may pay for it on a hit, "add_pb", "add_cl" (so many times the Cultivation Level), "extra_die" (one more of its dice), "add_dice" (its own dice, "add_dice_by_cl" by level; without "sides" more of the ability's dice), "double", "ignore_resistance" and "on_destroy" (see _burst; its own "costs" are asked once it breaks) what it adds, "needs_any" to what,
                  "unless_augment", "needs_condition" and "once_per_turn" when; an area technique takes the rows without "costs"
 damage marks   an object can carry an expiring mark that the next matching damage consumes for extra dice ("objects damaged by
                  Fracturing Break count as cracked until the start of your next turn: the next Bludgeoning, Thunder, or Force
                  damage against one deals one additional Destruction Die"): mark_object stores the mark in the object's component,
                  deal consumes it and rolls its dice into the incoming packet, and the source actor's turn_start takes it back off
Shared helper: ``record_creator`` records projected Banner provenance.
Shared helper: ``deal`` (sky_treading.py and sumo.py: the map object a collision hits takes its damage; still_water.py: a barrier cut on
Heaven Divided Before Sound's line).
Shared helpers ``technique_damage_row`` and ``roll_technique_attack`` are used by
force_second_pass for native object targeting, rather than duplicating the object attack roll.
Shared helper: ``rectangular_footprint`` (object_rules.geometry: the spiritual-object movement
proxy uses the same explicit dimensions a targeting consumer sees).
"""

from __future__ import annotations

import copy
import re
from typing import Any
from factory_authoring.typed_mechanics import dice_for_cl
from .relation_models import opposed
from .gate2_runtime_models import Position, ZoneState
from .read_queries import invariant_memo, shared_query
from .object_geometry import target_cells
from .footprints import ActorFootprintDefinition
from .space import point
from .event_filters import _in_state


BLOCK = "object_damage"
SOURCE = "system:battlefield.object"
# ------------------------------------------------------------------------------------------------ the map's objects
def rectangular_footprint(obj: Any, *, grid: Any = None) -> Any:
    """The sealed body footprint a map object's explicit dimensions describe, or ``None``.

    Shared by the object_target_cells targeting geometry (:func:`rectangular_cells`) and the
    spiritual-object movement proxy (``object_rules.geometry``) so a route or destination a
    consumer validates uses the same body the targeting consumer sees. ``grid`` optionally bounds
    the rectangle to the battlefield. Never infers dimensions from kind or size: no explicit
    ``width_cells``/``length_cells`` returns ``None`` and the caller keeps its own default.
    """

    component = obj.component or {}
    if "width_cells" not in component and "length_cells" not in component:
        return None
    width, length = component.get("width_cells"), component.get("length_cells")
    rotation = component.get("rotation", 0)
    if (type(width) is not int or type(length) is not int or width < 1 or length < 1
            or type(rotation) is not int or rotation not in (0, 90)):
        raise ValueError("object_target_cells requires positive integer width_cells/length_cells and rotation 0/90")
    if rotation == 90:
        width, length = length, width
    # Bound the allocation before building the footprint. The anchor is northwest
    # at either rotation, with width east and length south, at the object's z.
    if grid is not None and not grid.in_bounds((obj.position.x + width - 1, obj.position.y + length - 1)):
        raise ValueError("object_target_cells rectangle exceeds the battlefield")
    return ActorFootprintDefinition.rectangle(width, length,
        footprint_id=f"footprint:object.{obj.object_id}",
        source_definition_id=f"system:combat.object_footprint:{obj.object_id}")


def rectangular_cells(engine: Any, obj: Any) -> tuple[Any, ...] | None:
    """Explicit sealed dimensions only; never infer dimensions from kind/size."""

    footprint = rectangular_footprint(obj, grid=engine.grid)
    if footprint is None:
        return None
    return tuple(Position(x=x, y=y, z=obj.position.z) for x, y in footprint.occupied_cells(obj.position))


def object_id(row: dict[str, Any]) -> str:
    return f"object:map.{int(row['id'])}"


def ignite(engine: Any, object_id: str, source_id: str, actor_id: str) -> None:
    """Evented ignition of an unattended flammable object, shared by runtime engines.

    This records only ignition; it invents no ongoing damage or destruction.
    """
    obj = engine.state.objects.get(object_id)
    if obj is None:
        raise ValueError("typed object target does not exist")
    if not obj.unattended or not obj.flammable:
        raise ValueError("object ignition requires an unattended flammable object")
    if obj.ignited or "FIRE" in engine.blocked_damage:
        return
    obj.ignited = True
    obj.ignition_source_definition_id = source_id
    obj.ignition_actor_id = actor_id
    obj.ignition_sequence = engine.state.event_sequence + 1
    engine._append_event(
        "OBJECT_IGNITED",
        source_id,
        actor_id=actor_id,
        payload={"object": obj.model_dump(mode="json")},
    )


def seed(engine: Any) -> None:
    """Journal any missing placed objects and make their geometry available immediately."""
    if engine.__dict__.get("_objects_seeding"):
        return
    rows = (getattr(engine, "battlefield_document", None) or {}).get("map_objects") or []
    fresh = [row for row in rows if isinstance(row, dict) and object_id(row) not in engine.state.objects]
    if not fresh:
        return
    _place(engine, fresh)


def place_object(ctx, row):
    """Place one ordinary map object on a visible, vacant square."""
    from .object_placement import destinations
    engine, user = ctx.engine, ctx.actor
    cells = destinations(engine, user, row["within_ft"])
    if cells:
        at = max(cells, key=lambda cell: engine._distance_actor_to_cell(user, cell))
        _place(engine, [{**row["object"], "id": -engine.state.event_sequence, **at.model_dump()}])


def _place(engine, fresh):
    from . import object_rules, zones
    from .gate2_runtime_models import Position, RuntimeObjectState

    engine.__dict__["_objects_seeding"] = True
    try:
        for row in fresh:
            if not engine.grid.in_bounds((int(row["x"]), int(row["y"]))):
                continue
            numbers = object_rules.stats(row)
            floor = object_rules.presets().get(numbers["kind"], {}).get("floor")
            door = object_rules.simple_door_state(row)
            if door is not None:
                numbers["blocks"] = not bool(door["door_open"])
            # Generic sealed property providers own their schema; conflicting
            # ownership is an error rather than a last-writer-wins data loss.
            extra = {}
            from .object_interaction import properties as _object_properties

            for contribution in tuple(value for value in (_object_properties(engine, row),) if value is not None):
                if not isinstance(contribution, dict) or set(extra) & set(contribution):
                    raise ValueError("map_object_components requires disjoint dictionaries")
                extra.update(contribution)
            component = {"name": numbers["name"], "material": numbers["material"], "size": numbers["size"], "blocks": numbers["blocks"],
                           "structure": numbers["structure"], "resilient": numbers["resilient"], "vulnerable": list(numbers["vulnerable"]),
                           "resist": list(numbers["resist"]), "artifact": bool(row.get("artifact")), "kind": numbers["kind"],
                           **({'opening_width_milliinch':row['opening_width_milliinch']} if type(row.get('opening_width_milliinch')) is int else {}),
                           **({'source_cl':row['source_cl']} if type(row.get('source_cl')) is int else {}),
                           **({"weight_lb": row["weight_lb"]} if type(row.get("weight_lb")) is int and row["weight_lb"] >= 0 else {}),
                           **({"source_cl": row["source_cl"]} if type(row.get("source_cl")) is int and row["source_cl"] >= 0 else {}),
                           **{key: row[key] for key in ('rotation', 'mount_axis', 'mount_line', 'nudge') if key in row},
                           **{key: row[key] for key in ('fragile', 'temporary_barrier', 'formation_anchor', 'world_scale') if type(row.get(key)) is bool},
                           # An editor row's explicit extents, as documented for
                           # ``object_target_cells``. Only positive integers are forwarded, so an
                           # arena without them keeps its historical single-cell footprint and a
                           # malformed row still raises in ``rectangular_cells`` rather than
                           # silently producing a differently shaped object.
                           **{key: row[key] for key in ('width_cells', 'length_cells')
                              if type(row.get(key)) is int and row[key] >= 1},
                           **({"cover": row["cover"]} if "cover" in row else {}),
                           **({"floor": floor} if floor else {}), **(door or {})}
            # A property provider owns new component keys only: the reading,
            # blocking, extents and door state above stay core truth.
            if set(component) & set(extra):
                raise ValueError("map_object_components must not overwrite a core object component")
            engine._update_object(RuntimeObjectState(
                object_id=object_id(row), object_kind=numbers["kind"], position=Position(x=int(row["x"]), y=int(row["y"]), z=int(row.get("z", 0))),
                height_ft=row.get("height_ft"),
                unattended=numbers["unattended"], flammable=numbers["flammable"], ac=numbers["ac"], current_hp=numbers["hp"],
                maximum_hp=numbers["hp"], damage_immunities=numbers["immune"], damage_threshold=numbers["threshold"], destroyed=False,
                component={**component, **extra}),
                SOURCE, None)
        zones.sync_walls(engine)
    finally:
        engine.__dict__["_objects_seeding"] = False


def _turn_start(engine: Any, actor: Any) -> None:
    seed(engine)


def _event(engine: Any, event_type: str, kwargs: Any) -> None:
    seed(engine)


def blocker_at(engine: Any, position: Any) -> Any | None:
    """The standing object that fills ``position`` (its "blocks"), or None when nothing placed there blocks it (a wall
    or a trunk did). Several objects may share a square (SOL201): only a blocking one stops a creature, so a collision
    there hits that one, never a cushion lying beside it. Ties go to the lowest object id, so it is the same every time."""
    found = [obj for obj in engine.state.objects.values()
             if not obj.destroyed and obj.current_hp is not None and (obj.component or {}).get("blocks")
             and position in target_cells(engine, obj)]
    return min(found, key=lambda obj: obj.object_id) if found else None


def blocking_zones(engine: Any) -> list[Any]:
    """A door, gate, pillar or barricade that is still standing fills its square like a wall, a table or a barrel gives
    cover there (combat/zones.py sync_walls)."""
    # Map objects are invariant during pure enumeration, unlike projected actors.
    # Construct and validate each derived wall once; lists stay caller-owned.
    geometry = (rectangular_cells,)
    return list(invariant_memo(engine, ('object_blocking_zones', geometry), lambda: tuple(_blocking_zones(engine))))


def _blocking_zones(engine: Any) -> list[Any]:
    kept = engine.__dict__.setdefault("_object_zones", {})  # object id -> what it stood like, and the area made of it then
    out = []
    for obj in sorted(engine.state.objects.values(), key=lambda row: row.object_id):
        component = obj.component or {}
        if not component.get("floor") and (obj.destroyed or not (component.get("blocks") or component.get("cover"))):
            continue
        stands = (obj.destroyed, obj.object_kind, point(obj.position), obj.height_ft, obj.component)
        if kept.get(obj.object_id, (None,))[0] != stands:
            kept[obj.object_id] = (copy.deepcopy(stands), _object_zone(engine, obj))
        out.append(kept[obj.object_id][1])
    return out


def _object_zone(engine: Any, obj: Any) -> ZoneState:
    from . import zones
    from .object_rules import sight as object_sight

    # combat/object_rules.py sight: the preset's sight shape and stroke kind, so the table never has to guess
    # from a name (the centre plus is the default; a square-filling kind says otherwise).
    # One source for the kind: the state's object_kind, the field tabletop_service.py also reads (never component.kind).
    sight = object_sight(obj.object_kind)
    component = obj.component or {}
    height = obj.height_ft
    if height is not None and not component.get("blocks") and not component.get("floor"):
        height = min(4, height)   # low cover never hides what is behind it (combat/scenery_sight.py)
    return ZoneState(
        zone_id=f"zone:{obj.object_id}", source_definition_id=SOURCE, owner_id=zones.MAP_OWNER, center=obj.position, radius_cells=0,
        affected_cells=target_cells(engine, obj), concentration_link=False, duration_rounds=None, created_round=0,
        trigger_profile={"kind": zones.KIND, "name": component.get("name") or "Object", "object": obj.object_id,
                         "wall": {"difficult": True} if obj.destroyed else {
                                  **({"walk_top": True} if component.get("floor") else {}),
                                  **({"blocks_movement": True} if component.get("blocks") else {}), **sight,
                                  **({"cover": component["cover"]} if component.get("cover") else {}),
                                  **({"height_ft": height, "base_altitude_ft": obj.position.z * 5} if height is not None else {})},
                         "follows_owner": False, "shape": "painted", "size_ft": 5, "triggers": [],
                         "talents": [], "inside": [], "map": True, "numbers": {"save_dc": 10, "pb": 2, "cl": 1}})


# ------------------------------------------------------------------------------------------------ the rows and actions
def _compile_block(block: str, spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any]) -> list[dict[str, Any]] | None:
    if block != BLOCK:
        return None
    # keeps_compiling: these talents are also actions (Unmake Barrier, Falling Star) or modifiers (Iron Meridian Body) that
    # compile as they always did; listing them here must not make the compiler treat them as done and skip them.
    # at_cl: {"14": {...}} -- what the row says as well from that Cultivation Level on.
    cl = int(numbers.get("cl") or 1)
    later = {key: value for least, words in (spec.get("at_cl") or {}).items() if cl >= int(least) for key, value in words.items()}
    return [{**row, **{key: value for key, value in {**spec, **later}.items() if key not in {"block", "resource", "why", "at_cl"}},
             "pb": int(numbers.get("pb") or 2), "cl": cl, "keeps_compiling": True}]


def _rows(engine: Any, actor_id: str, on: str) -> list[dict[str, Any]]:
    from .typed_reactions import _rows as rows

    actor = engine.state.actors.get(actor_id)
    return [row for row in rows(engine, actor_id, BLOCK) if row.get("on") == on
            and (not row.get("self") or _in_state(engine, actor, actor, row["self"]))]


def attack_group(typed: dict[str, Any], attack: dict[str, Any]) -> str:
    from weapon_requirements import weapon_groups

    if attack.get("attack_kind") == "unarmed":
        return "unarmed"
    return "axe" if str(typed["weapon"].get("implement_id")).split(".")[-1] in weapon_groups()["axe"] else "weapon"


def paid_attacks(info: dict[str, Any], action: Any, group: str) -> list[Any]:
    """An attack on an object or raised wall, once more for each talent that adds to it for a cost ("ways")."""
    from .factory_compiler import RESOURCE_IDS

    out = []
    for rider in info.get("passives") or []:
        if rider.get("block") != BLOCK or rider.get("on") != "attack" or not rider.get("ways") or rider.get("weapon") not in (
                None, group, "melee" if action.parameters["typed"]["object_melee"] else None):
            continue
        slug = re.sub(r"\W+", "_", str(rider["feature_id"]).lower())
        # "1 CP" is the character's own pool.
        own = {"cp", *(info.get("pools") or ())}
        paid = {info.get("primary") or "qi" if way in own else way: amount for way, amount in reversed(rider["ways"])}
        for way, amount in reversed(paid.items()):
            pool = RESOURCE_IDS.get(way) or (way if way.startswith("resource:") else None)
            if pool:
                out.append(action.model_copy(update={
                    "source_definition_id": f"{action.source_definition_id}+{slug}.{way.rpartition('.')[2]}",
                    "display_name": f"{action.display_name} + {rider.get('label')} ({amount} {'CP' if way == 'cp' else way.rpartition('.')[2].replace('_', ' ')})",
                    "costs": ((pool, int(amount)),),
                    "parameters": {**action.parameters, "typed": {**action.parameters["typed"], "object_rider": rider["feature_id"]}}}))
    return out


def object_actions(info: dict[str, Any]) -> list[Any] | None:
    from .gate2_runtime_models import ActionDefinition, EconomyKind

    best: dict[str, tuple[int, str, Any, dict[str, Any], dict[str, Any]]] = {}
    for row in info.get("actions") or []:
        typed = (row.parameters or {}).get("typed") or {}
        economy = getattr(row.economy, "value", row.economy)
        attack = next((item for item in typed.get("effects") or [] if isinstance(item, dict) and item.get("type") == "attack"), None)
        if (economy == "ACTION" and row.target_kind == "HOSTILE_ENTITY" and typed.get("weapon") and attack is not None
                and not typed.get("variant_of") and not str(typed.get("source") or "").startswith("improvised")
                and "#" not in row.source_definition_id and not (row.parameters or {}).get("requires_condition")):
            value = (int(row.parameters.get("expected_damage") or 0), row.source_definition_id, row, typed, attack)
            group = attack_group(typed, attack)
            if group not in best or value[:2] > best[group][:2]:
                best[group] = value
    unarmed_talent = any(row.get("block") == BLOCK and row.get("on") == "attack" and row.get("weapon") == "unarmed" for row in info.get("passives") or [])
    if not best or (unarmed_talent and "unarmed" not in best):  # nothing to swing, or a talent for fists: an Unarmed Strike (2024: 1 + Strength modifier, no die)
        from .factory_compiler import unarmed_strike_weapon

        strength = int((info.get("mods") or {}).get("STR") or 0)
        weapon = unarmed_strike_weapon(strength)
        typed = {"weapon": weapon, "numbers": {**(info.get("numbers") or {}), "attack_bonus": int(info.get("pb") or 2) + strength}}
        best["unarmed"] = (0, "", None, typed, {"count": 1})
    out = []
    for group, (_value, _id, row, typed, attack) in sorted(best.items()):
        name = (row.display_name[:-len(" attack")] if row is not None and row.display_name.endswith(" attack")
                else (row.display_name if row is not None else "Unarmed Strike"))
        base = {"typed": {"effects": [{"type": "object_attack", "count": int((attack or {}).get("count") or 1)}],
                          "object_weapon": dict(typed["weapon"]), "object_weapon_source": _id, "object_weapon_group": group, "object_melee": not typed.get("range_ft"), "mundane": typed.get("mundane"),
                          "numbers": dict(typed.get("numbers") or {}), "duration": {"kind": "instant"},
                          "source": "object_attack", **({"aspect": typed["aspect"]} if typed.get("aspect") else {})},
                "expected_damage": 0, "player_only": True, "object_attack": True, "basic": True,
                "description": f"Use your Action to make {name} attacks against a reachable object or structure, applying its defenses and damage rules."}
        reach = int((row.range_ft if row is not None else None) or 5)
        label = "Attack an object" if len(best) == 1 else f"Attack an object: {name}"
        out.append(ActionDefinition(
            source_definition_id=f"action:typed.{info['short']}.object_attack.{group}", display_name=label, owner_id=info["actor_id"],
            economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="OBJECT", range_ft=reach, parameters=base))
        out.extend(paid_attacks(info, out[-1], group))
    # An area technique the engine offers only where the area catches a creature (a door between you and the foe stops that)
    # gets a player-only sibling aimed at any square whose area reaches an object it damages: "Heaven-Crushing Palm (at an object)".
    techniques = [row for row in info.get("passives") or [] if row.get("block") == BLOCK and row.get("on") == "technique"]
    for row in info.get("actions") or []:
        typed = (row.parameters or {}).get("typed") or {}
        area = typed.get("area") or {}
        if (row.target_kind != "CELL" or (row.parameters or {}).get("any_cell") or not area.get("size_ft") or (area.get("shape") or "sphere") == "wall"
                or typed.get("weapon") is not None or not any(_names(mine, typed) for mine in techniques)):
            continue
        out.append(row.model_copy(update={"source_definition_id": row.source_definition_id + "#object", "display_name": f"{row.display_name} (at an object)",
                                          "parameters": {**(row.parameters or {}), "any_cell": True, "player_only": True, "object_area": True, "expected_damage": 0, **_version_of(row)}}))
    return out or None


def _version_of(row: Any) -> dict[str, Any]:
    """The sibling of one augmented version of an ability is offered while that version is (combat/loadout.py hidden)."""
    return {"augment_loadout": None, "targeting_variant_of": row.source_definition_id}


def object_target_actions(info: dict[str, Any]) -> list[Any] | None:
    """Explicit source-backed object delivery preserves this option's own attack and effects: an attack effect carrying
    object_target "unattended" (needs the tag) or "any" gains a sibling aimed at objects. compile_basic_actions runs after
    every compile_actions provider, so a technique a plug-in publishes itself (Destructive Blast is one) gets the same
    sibling as a catalog action. No opt-in means no extra action and no change to legacy delivery."""
    out = []
    for row in info.get("actions") or []:
        typed = (row.parameters or {}).get("typed") or {}
        attack = next((eff for eff in typed.get("effects") or [] if isinstance(eff, dict) and eff.get("type") == "attack"), {})
        carried = typed.get("carries") and any(r.get("carried_property") and _names(r, typed) for r in info["passives"])
        if ((carried or attack.get("object_target") in ("unattended", "any")) and row.target_kind not in ("OBJECT", "CELL")
                and not row.source_definition_id.endswith("#object")):
            out.append(row.model_copy(update={"source_definition_id": row.source_definition_id + "#object",
                                            "display_name": row.display_name + " (at an object)", "target_kind": "OBJECT",
                                            "parameters": {**(row.parameters or {}), **_version_of(row)}}))
        # The same technique aimed at a wall raised by a power: a wall is a zone, so it is picked by its square.
        if row.target_kind not in ("CELL", "SELF") and _touches_walls(info, typed, attack):
            out.append(row.model_copy(update={
                "source_definition_id": row.source_definition_id + "#wall", "display_name": row.display_name + " (at a wall)", "target_kind": "CELL",
                "parameters": {**row.parameters, "typed": {**typed, "effects": [{"type": "wall_attack", "effects": typed["effects"]}]},
                               "expected_damage": 0, "any_cell": True, "wall_attack": True, "player_only": True, **_version_of(row)}}))
    return out or None


def _touches_walls(info: dict[str, Any], typed: dict[str, Any], attack: dict[str, Any]) -> bool:
    """Whether a technique's own words let it damage a raised wall: any object, or one of a wall's tags."""
    from types import SimpleNamespace
    from .effect_cover import WALL_TAGS

    wall = SimpleNamespace(unattended=False, flammable=False, component=WALL_TAGS)
    if any(isinstance(eff, dict) and eff.get("type") == "object_damage" and allows(wall, eff) for eff in typed.get("effects") or []):
        return True
    return attack.get("object_target") == "any" or bool(attack) and any(
        row.get("block") == BLOCK and row.get("on") == "direct" and row.get("object_target") != "unattended" and allows(wall, row)
        and _names(row, typed) for row in info.get("passives") or [])


def at_wall(ctx: Any, eff: dict[str, Any], section: Any) -> None:
    """Aim an attack, or a technique ("effects"), at one section of a raised wall."""
    from . import typed_executor

    if not eff.get("effects"):
        return _attack(ctx, section)
    ctx.damage_cache["_object"] = section
    typed = {**ctx.typed, "effects": eff["effects"]}
    inner = typed_executor.Context(ctx.engine, ctx.actor, ctx.action, ctx.intent, typed, [], None, ctx.damage_cache)
    aimed = [row for row in eff["effects"] if row.get("type") == "object_damage"]
    if aimed:
        return typed_executor.run_effects(inner, copy.deepcopy(aimed))
    row = _direct_row(ctx.engine, ctx.actor, ctx.action.model_copy(update={
        "source_definition_id": ctx.action.source_definition_id.removesuffix("#wall"), "parameters": {**ctx.action.parameters, "typed": typed}}))
    if row.get("typed_activation"):
        typed_executor.run_effects(inner, [copy.deepcopy(item) for item in eff["effects"] if item.get("type") in (row.get("before_effects") or ())])
    _direct(inner, section, row)
    _direct_after(inner, row)


OBJECT_EFFECTS = ("object_damage", "seal_object")  # what a technique may do to one chosen object


def _object_effects(action: Any) -> list[dict[str, Any]]:
    return [item for item in ((action.parameters or {}).get("typed") or {}).get("effects") or []
            if isinstance(item, dict) and item.get("type") in ("object_attack", *OBJECT_EFFECTS)]


def _names(row: dict[str, Any], typed: dict[str, Any]) -> bool:
    """Whether an "object_damage" row speaks for this technique: the ability itself or one of its parts, or every ability of an
    Aspect ("aspect": "Sound talents deal double damage to ...")."""
    source = str(typed.get("source") or "")
    if prop := row.get("carried_property"):
        return bool(typed.get("carries") and prop in (typed.get("weapon") or {}).get("properties", "").lower())
    if row.get("aspect"):
        return row["aspect"] == typed.get("aspect")
    return source == row["feature_id"] or source.startswith(row["feature_id"] + "#")


def _row_for(engine: Any, actor: Any, typed: dict[str, Any], on: str) -> dict[str, Any] | None:
    """The character's row for this technique; its own words come before its Aspect's."""
    return min((row for row in _rows(engine, actor.entity_id, on) if _names(row, typed)), key=lambda row: bool(row.get("aspect")), default=None)


def _direct_row(engine: Any, actor: Any, action: Any) -> dict[str, Any] | None:
    """The character's row saying this attack technique may be aimed at an object (Unmake Barrier, Heaven-Emptying Lance), or
    the technique's own "object_target" opt-in on its attack effect (Destructive Blast: "One creature or object").

    The opt-in is data on the printed action: "object_target" names which objects it may be aimed at ("unattended" for
    loose map objects only, "any" for anything with AC and hit points), "object_before_effects" the action's own
    top-level rows that still resolve before the attack (a release's payment), "object_on_hit_effects" the attack's
    on-hit rows that run at the object once it is hit. An "(at an object)" sibling carries the same typed parameters
    under its own "<source>#object" id, so the technique is recognised from either the action itself or that sibling.
    Nothing here names a particular ability."""
    typed = (action.parameters or {}).get('typed') or {}
    # Grapple and Shove borrow the weapon for later attacks, not for choosing their target.
    if typed.get("unarmed_option"):
        return None
    row = _row_for(engine, actor, typed, "direct")
    attack = next((e for e in typed.get('effects') or [] if e.get('type') == 'attack'), {})
    base = str(action.source_definition_id).removesuffix('#object')
    if (action.owner_id == actor.entity_id and base in actor.action_ids
            and attack.get('object_target') in ('unattended', 'any')):
        target = str(attack.get('object_target'))
        return {**{key: value for key, value in (row or {}).items() if key in ("double", "double_for", "add_pb_for_groups")},
                **attack.get('object_damage', {}), 'typed_activation': True, 'object_target': target,
                'needs': ['unattended'] if target == 'unattended' else [],
                'before_effects': list(attack.get('object_before_effects') or []),
                'on_hit_effects': list(attack.get('object_on_hit_effects') or []),
                'non_damaging': attack.get('object_non_damaging') is True}
    return row


def allows(obj: Any, row: dict[str, Any]) -> bool:
    """Whether an "object_damage" row's own tag words let it touch this object or raised wall: "needs" (every tag),
    "needs_any" (one tag) and "forbids" (no tag). One check for attacks, aimed techniques and areas."""
    from .object_rules import has_tag

    if any(has_tag(obj, tag) or (obj.component or {}).get(tag) for tag in row.get("forbids") or []):
        return False
    if not all(has_tag(obj, tag) for tag in row.get("needs") or []):
        return False
    return not row.get("needs_any") or any(has_tag(obj, tag) for tag in row["needs_any"])


def object_targets(engine: Any, actor: Any, action: Any) -> list[str]:
    if not _object_effects(action) and _direct_row(engine, actor, action) is None:
        return []
    direct = _direct_row(engine, actor, action) or {}
    return [obj.object_id for obj in engine.state.objects.values() if not obj.destroyed and obj.ac is not None and obj.current_hp is not None
            and allows(obj, direct)]


def candidate_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """An action that only ever damages an object (Crumble Matter) is not offered against a creature; an area technique's
    "(at an object)" sibling is offered at the squares whose area reaches an object it damages."""
    if (getattr(action, "parameters", None) or {}).get("object_area"):
        aim = getattr(candidate, "destination", None)
        typed = action.parameters.get("typed") or {}
        if aim is None or not engine.state.objects:
            return False
        row = shared_query(engine, ("object_area", id(actor), actor.position, id(action)),
                           lambda: _technique_row(engine, actor, typed), refs=(actor, action))
        return bool(row is not None and _struck(engine, actor.position, aim, typed.get("area") or {}, row))
    if candidate.source_definition_id.endswith("#object") and not candidate.metadata.get("object_target"):
        return False
    effects = [eff for eff in ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("effects") or []
               if eff.get("type") != "menu"]
    if effects and all(isinstance(item, dict) and item.get("type") in ("object_attack", *OBJECT_EFFECTS) for item in effects):
        if not (getattr(candidate, "metadata", None) or {}).get("object_target"):
            return False
        obj = engine.state.objects.get(next(iter(getattr(candidate, "target_ids", None) or ()), None))
        # An object the ability cannot touch (Crumble Matter and an artifact) is not offered, rather than offered and refused.
        return None if obj is None or all(_why_not(obj, item) is None for item in effects if item.get("type") in OBJECT_EFFECTS) else False
    return None


# ------------------------------------------------------------------------------------------------ damage
def _hardness_gone(owner: Any) -> bool:
    """Whether what this creature raised resists nothing for now: its rule ``structures_bare``."""
    from .typed_executor import condition_rules

    return owner is not None and any(rule.get("structures_bare") for rule in condition_rules(owner))


def _bare(obj: Any) -> dict[str, Any]:
    return {"damage_immunities": [], "component": {**obj.component, "resist": [], "resist_mundane": []}}


def deal(engine: Any, actor: Any, obj: Any, packets: list[tuple[int, str]], source: str, *, area_scope_resolved: bool = False, **modifiers: Any) -> dict[str, Any]:
    """One instance of damage on one object, worked out (combat/object_rules.py work_out), taken off its hit points and
    recorded in one OBJECT_UPDATED event (combat/history_feed.py tells it in plain words). A destroyed object opens its
    square. Returns work_out's answer plus {"destroyed": bool}.
    ``area_scope_resolved`` is transient admission context: callers may set it
    only after filtering every packet with the shared per-payload area policy
    (including authoritative overrides) for this recipient. Admission hooks
    retain other guards, such as once-per-activation shared pools. It is not a
    damage modifier and is never persisted. A caller may also pass
    ``ignore_resistance_types``: the named damage kinds ignore their ordinary
    Resistance for this one instance (e.g. Scouring Erosion's bludgeoning,
    piercing and slashing bypass)."""
    from . import effect_cover, object_interaction, object_rules, zones
    from .needle import numbers_of
    from .gate2_runtime_models import RuntimeObjectState

    if engine.blocked_damage:
        packets = [(n, kind) for n, kind in packets if kind.upper() not in engine.blocked_damage]
    if _in_ruin(engine, obj, source) or _doubled(engine, actor, obj, source, packets):
        modifiers["multiplier"] = max(2, int(modifiers.get("multiplier") or 1))
    if isinstance(obj, effect_cover.WallSection):
        spent, packets, soft = _with_marks(engine, actor or engine.state.actors[obj.zone.owner_id], obj, packets, source)
        if _hardness_gone(engine.state.actors.get(obj.zone.owner_id)):
            obj.__dict__.update(_bare(obj))
        if actor is not None and numbers_of(engine, actor)["cl"] < int((obj.zone.trigger_profile.get("numbers") or {}).get("cl") or 0):
            owner, spared = engine.state.actors.get(obj.zone.owner_id), obj.component["spared_while"]
            if spared and _in_state(engine, owner, owner, spared):
                packets = [(0, kind) for _amount, kind in packets]
            if obj.component["resist_below_cl"]:
                modifiers["extra_resist_types"] = tuple(kind for _amount, kind in packets)
        profile = obj.zone.trigger_profile
        adapts = (profile.get("centre_object") or {}).get("adapts")
        if adapts:
            until = profile.setdefault("immune_through", {})
            obj.damage_immunities = effect_cover.stats(obj.zone)["immune"] + [kind for kind, end in until.items() if end >= engine.state.round_number]
        taken = object_rules.work_out(packets, obj, ignore_resistance_types=(*soft, *(modifiers.pop("ignore_resistance_types", ()) or ())), **modifiers)
        if adapts and taken["total"]:
            until.update({kind: engine.state.round_number + 1 for amount, kind in taken["packets"] if amount and kind in adapts})
        result = obj.damaged(engine, taken, source)
        if result["total"] and not result["destroyed"]:
            if spent:
                _set_marks(engine, obj, _unmarked(obj.component, spent).get(MARK_KEY) or {}, source, obj.zone.owner_id)
            _leaves_marks(engine, actor, obj, source)
        return result
    from .control_flow import CheckpointError
    from .asset_anchor_runtime import one_area_hit_per_pool

    admitted = tuple(value for value in (one_area_hit_per_pool(engine, actor, obj, packets, source,
                                          area_scope_resolved=area_scope_resolved),) if value is not None)
    if any(type(answer) is not bool for answer in admitted):
        raise CheckpointError("object_damage_admission must return bool or None")
    from .formation_gates import dig, protected
    if any(answer is False for answer in admitted) or protected(engine, obj, actor):
        return {"total": 0, "packets": [], "notes": [], "destroyed": bool(obj.destroyed)}
    packets = [*packets, *dig(engine, actor, obj)]
    if (instead := (object_interaction.bound(obj) or {}).get("instead")) and not (other := engine.state.objects[instead]).destroyed:
        from .save_context import pick
        owner = engine.state.actors[object_interaction.bound(other)["owner"]]
        if pick(engine, owner, "instead", obj.component["name"], [other.component["name"]], subject=owner):
            obj = other
    before_exposure = obj
    spent, packets, bypass = _with_marks(engine, actor, obj, packets, source)
    held = object_interaction.bound(obj) or {}
    from . import event_filters
    keeper = engine.state.actors.get(held.get("owner"))
    if held.get("resists_while") and keeper is not None and not modifiers.get("ignore_resistance") \
            and event_filters._in_state(engine, keeper, keeper, held["resists_while"]):  # to all damage while its owner is in that state
        modifiers = {**modifiers, "extra_resist_types": tuple(sorted({str(kind).upper() for _amount, kind in packets}))}
    # Per-instance offensive permissions must not rewrite the object's saved defenses.
    extra_bypass = tuple(str(kind).upper() for kind in (modifiers.pop("ignore_resistance_types", ()) or ()))
    inside = actor is not None and actor.entity_id == held.get("holder")
    if inside and held.get("outside") == "resist":
        modifiers["ignore_resistance"] = True
    struck = obj.model_copy(update=_bare(obj)) if _hardness_gone(keeper) else obj
    # Combine plug-in and caller bypasses for this damage instance.
    result = object_rules.work_out(packets, struck, ignore_resistance_types=tuple(sorted(set(bypass) | set(extra_bypass))), **modifiers)
    taken = 0 if held.get("outside") == "immune" and not inside else int(result["total"])
    if keeper is not None and taken >= int(obj.current_hp) > 0:
        taken = object_interaction.withstands(engine, obj, taken)
        held = object_interaction.bound(obj := engine.state.objects[obj.object_id]) or {}
    if held.get("shares_hp") and taken:
        engine._commit_damage(keeper, taken, result["packets"][0][1], source, actor.entity_id, None, reaction_depth=0,
                              damage_label=obj.component["name"])
        return {**result, "destroyed": False}
    if taken == 0:
        obj = before_exposure  # immunity/threshold/reduction prevented it taking any damage
    left = max(_kept(engine, actor, obj), int(obj.current_hp) - taken)
    # General destruction protection preserves HP without turning it into immunity.
    if left > max(0, int(obj.current_hp) - taken):
        taken = int(obj.current_hp) - left
        result = {**result, 'total':taken, 'notes':[*result['notes'], 'Destruction protection preserves the object']}
    destroyed = taken > 0 and left == 0
    component = _unmarked(obj.component, spent) if spent and taken > 0 else obj.component
    if destroyed:
        from .object_layers import defer
        if delayed := defer(engine, component or {}):
            component, destroyed = delayed, False
    opens = destroyed and bool((obj.component or {}).get("blocks"))
    shelters = destroyed and bool((obj.component or {}).get("cover"))
    after = RuntimeObjectState.model_validate(obj.model_copy(update={
        "current_hp": left, "destroyed": destroyed or bool(obj.destroyed), "component": component}).model_dump(mode="json"))
    engine._update_object(after, source, actor.entity_id, payload={
        "damage": {"taken": taken, "kinds": ", ".join(sorted({kind.lower() for amount, kind in result["packets"] if amount})), "notes": list(result["notes"]),
                   "opened": opens}})
    for mark in (obj.component or {}).get(MARK_KEY, {}).values() if destroyed else ():
        if mark.get("then") and spent:
            _shatters(engine, mark, obj)
    collapse = destroyed and (obj.component or {}).get("floor")
    if opens or shelters or collapse:
        zones.sync_walls(engine)
    if collapse:
        from .falling import settle
        settle(engine, source)
    if opens or collapse:
        from .typed_reactions import on_event

        on_event(engine, {"kind": "structure_destroyed", "actor": actor, "subject": actor, "source_id": source, "struck_with": source})
    if taken > 0 and not destroyed:
        _leaves_marks(engine, actor, after, source)
    return {**result, "destroyed": destroyed}


def _mine(row: dict[str, Any], obj: Any, actor: Any, typed: dict[str, Any]) -> bool:
    """Whether a talent's row applies to this weapon (axe, unarmed, any melee, a weapon group, or its own name) and this object (its tags: "wooden", ...)."""
    from weapon_requirements import fits_delivery_family, weapon_groups

    wants = row.get("weapon")
    if wants == "melee":
        if not typed.get("object_melee"):
            return False
    elif wants not in (None, typed.get("object_weapon_group"), str((typed.get("object_weapon") or {}).get("implement_id")).split(".")[-1],
                       (typed.get("object_weapon") or {}).get("key")):
        weapon = {"item_id": (typed.get("object_weapon") or {}).get("implement_id"), "name": ""}
        if wants not in weapon_groups() or not fits_delivery_family(weapon, {"family": wants}):
            return False
    if row.get("thrown") and typed.get("object_melee"):
        return False
    if row.get("needs_focus") and not int((actor.resources or {}).get("resource:core.martial_focus", 0)):
        return False
    if row.get("needs_condition") and not any(c.condition_id == row["needs_condition"] for c in actor.conditions.values()):
        return False  # only while a timed state is on (Mountain-Felling Axe Body's form)
    return allows(obj, row)


# ------------------------------------------------------------------------------------------------ damage marks
MARK_KEY = "damage_marks"


def _with_marks(engine: Any, actor: Any, obj: Any, packets: list[tuple[int, str]], source: str) -> tuple[list[str], list[tuple[int, str]], tuple[str, ...]]:
    """The marks this damage uses up, the damage with what they add, and the kinds whose Resistance they take away.

    A mark adds its die to the damage of its kind, so it meets that damage's own Threshold, Resistance and Vulnerability
    once (a separate packet would round resistance down a second time)."""
    spent, extra = _marks_consumed(engine, actor, obj, packets, source)
    for amount, kind in extra:
        for index, (have, have_kind) in enumerate(packets):
            if str(have_kind).upper() == kind:
                packets = [*packets[:index], (int(have) + amount, have_kind), *packets[index + 1:]]
                break
        else:
            packets = [*packets, (amount, kind)]
    marks = (obj.component or {}).get(MARK_KEY) or {}
    return spent, packets, tuple(kind for mark_id in spent for kind in marks[mark_id].get("ignores") or ())


def _leaves_marks(engine: Any, actor: Any, obj: Any, source: str) -> None:
    """What this creature marks by damaging it: its "object_damage" rows ``"on": "damaged"`` ({"mark": an object_mark's words, "dice_by_cl"},
    "of": only with these abilities)."""
    for row in _rows(engine, actor.entity_id, "damaged") if actor is not None else ():
        if allows(obj, row) and (not row.get("of") or any(name in source for name in row["of"])):
            mark_object(engine, actor, obj, {**row["mark"], **(dice_for_cl(row.get("dice_by_cl"), row["cl"]) or {})}, row["feature_id"])


def _set_marks(engine: Any, obj: Any, marks: dict[str, Any], source: str, actor_id: str) -> None:
    from .effect_cover import WallSection
    from .gate2_runtime_models import RuntimeObjectState

    if isinstance(obj, WallSection):  # the whole wall bears it
        obj.zone.trigger_profile = {**obj.zone.trigger_profile, MARK_KEY: marks}
        engine._append_event("ZONE_CREATED", obj.zone.source_definition_id, actor_id=obj.zone.owner_id, payload={"zone": obj.zone.model_dump(mode="json")})
        return
    component = {key: value for key, value in obj.component.items() if key != MARK_KEY} | ({MARK_KEY: marks} if marks else {})
    engine._update_object(RuntimeObjectState.model_validate(obj.model_copy(update={"component": component}).model_dump(mode="json")), source, actor_id)


def mark_object(engine: Any, actor: Any, obj: Any, spec: dict[str, Any], source: str) -> None:
    """Put (or refresh) one expiring mark on an object, evented.

    "spec" is the ability's own data: "mark" names it ("cracked"), "sides"/"count" the dice the next matching damage
    rolls, "damage_types" the kinds that consume it (empty: any damage), "expires_on" the clock (the only clock this seam
    implements is the source actor's next turn start). Marks live in the object's own component dict, so a saved fight
    and its replay carry them without another record type. Shared by any ability that leaves an object marked; nothing
    here names one."""
    current = engine.state.objects.get(obj.object_id, obj)
    if current.destroyed:
        return
    key = str(spec.get("mark") or "marked")
    marks = dict((current.component or {}).get(MARK_KEY) or {})
    if spec.get("if_marked") and f"{spec['if_marked']}:{actor.entity_id}" not in marks:
        return
    marks[f"{key}:{actor.entity_id}"] = {
        "mark": key,
        "owner": str(actor.entity_id),
        "source": str(source),
        "sides": max(1, int(spec.get("sides") or 8)),
        "count": int(spec.get("count", 1)),  # 0: a bare name, which only ``ignores`` lets damage use up
        "damage_types": [str(kind).upper() for kind in spec.get("damage_types") or []],
        "expires_on": str(spec.get("expires_on") or "START_OF_SOURCE_NEXT_TURN"),
        # "takes double <Aspect> damage until the end of your next turn": every such hit, so nothing uses it up
        # "Break the Line": whoever left it is asked, may have it add this much, and what befalls a creature when the object breaks
        **({"formula": spec["formula"], "group": spec["group"], "then": spec["then"], "kind": spec["damage_type"].upper(), "expires_on": "START_OF_SOURCE_TURN_AFTER_NEXT"} if spec.get("formula") else {}),
        **({"doubles": [spec["doubles"]] if isinstance(spec["doubles"], str) else spec["doubles"], "expires_on": spec.get("expires_on") or "START_OF_SOURCE_TURN_AFTER_NEXT"} if spec.get("doubles") else {}),
        **({"kind": spec["damage_type"].upper()} if spec.get("damage_type") else {}),  # its dice are of this type, not the damage's own
        **({"ignores": [kind.upper() for kind in spec["ignores"]]} if spec.get("ignores") else {}),  # the next damage ignores Resistance to these
    }
    _set_marks(engine, current, marks, source, actor.entity_id)


def _marks_consumed(engine: Any, actor: Any, obj: Any, packets: list[tuple[int, str]], source: str) -> tuple[list[str], list[tuple[int, str]]]:
    """The marks this damage instance consumes, and the extra dice they owe it -- rolled here so they are part of the same
    packet and meet the same Threshold, Resistance and Vulnerability. A mark's "damage_types" decides which damage consumes
    it; the extra die is dealt as the incoming packet's own type."""
    from .gate2_runtime_models import DiceSpec

    marks = dict((obj.component or {}).get(MARK_KEY) or {})
    kinds = {str(kind).upper() for amount, kind in packets if int(amount) > 0}
    spent: list[str] = []
    extra: list[tuple[int, str]] = []
    for mark_id in sorted(marks):
        mark = marks[mark_id]
        if mark.get("doubles"):
            continue
        if mark.get("formula"):
            ctx = _asked(engine, mark, obj)
            if ctx is not None:
                extra.append((int(ctx.formula(mark["formula"]) or 0), mark["kind"]))
                spent.append(mark_id)
            continue
        allowed = {str(kind).upper() for kind in mark.get("damage_types") or []}
        hit = sorted(kinds & allowed) if allowed else sorted(kinds)
        if not hit or not (mark["count"] or mark.get("ignores")):
            continue
        if not mark["count"]:
            spent.append(mark_id)
            continue
        roll = engine.roller.roll(DiceSpec(count=int(mark["count"]), sides=int(mark.get("sides") or 8), modifier=0),
                                  actor_id=actor.entity_id, reason=f"DAMAGE:{source}:object_mark")
        engine._record_roll(roll)
        extra.append((int(roll.total), mark.get("kind") or hit[0]))
        spent.append(mark_id)
    return spent, extra


def _asked(engine: Any, mark: dict[str, Any], obj: Any) -> Any:
    """Whether whoever left this mark spends it now; its answer counts as one of the ``group`` (turn_uses.response_use)."""
    from . import turn_uses
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import Context

    owner, action, use = engine.state.actors[mark["owner"]], engine.action_catalog.get(mark["source"]), {"type": "response_use", **mark["group"]}
    if action is None or not turn_uses.available(engine, owner, use) or not ask(
            engine, engine._active_intent, checkpoint_id(engine, "TURN", mark["source"]), owner, CHOICE + "object_mark", ["use"], labels={"use": "Spend the mark"},
            name=mark["mark"], prompt=f"{(obj.component or {}).get('name') or 'The marked object'} takes damage: spend your {mark['mark']} on it?", allow_decline=True):
        return None
    ctx = Context(engine, owner, action, engine._active_intent, action.parameters["typed"], [], owner)
    turn_uses.use(ctx, use)
    return ctx


def _shatters(engine: Any, mark: dict[str, Any], obj: Any) -> None:
    """The marked object broke by it: ``then`` befalls one creature within 5 feet of the user's choice."""
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import Context, run_effects

    owner, action = engine.state.actors[mark["owner"]], engine.action_catalog[mark["source"]]
    near = {who.entity_id: who for who in engine.state.actors.values() if who.active and engine.grid.distance_ft(who.position, obj.position) <= 5}
    foes = [key for key, who in near.items() if opposed(who, owner)]
    for key in ask(engine, engine._active_intent, checkpoint_id(engine, "TURN", mark["source"] + "#broken"), owner, CHOICE + "object_broken", list(near),
                   labels={key: who.display_name for key, who in near.items()}, preferred=foes, default="first" if foes else "decline", allow_decline=True,
                   name=mark["mark"], prompt="It breaks: which creature beside it do the pieces strike?") if near else ():
        run_effects(Context(engine, owner, action, engine._active_intent, action.parameters["typed"], [near[key]], near[key]), mark["then"])


def _aspect(engine: Any, source: str) -> str:
    typed = ((getattr(engine.action_catalog.get(source), "parameters", None) or {}).get("typed")) or {}
    return str(typed.get("aspect") or "").rsplit(".", 1)[-1]


def _doubled(engine: Any, actor: Any, obj: Any, source: str, packets: list[tuple[int, str]]) -> bool:
    """Whether this damage is doubled against the object: a mark on the object names the ability's Aspect, a damage type or "any",
    or a state of the user, or an area it stands in, does the same with ``doubles_objects`` ("your Water attacks deal double damage to objects")."""
    from .typed_executor import condition_rules

    doubled = {word for mark in ((obj.component or {}).get(MARK_KEY) or {}).values() for word in mark.get("doubles") or ()}
    doubled |= {rule["doubles_objects"] for rule in (condition_rules(actor) if actor else ()) if "doubles_objects" in rule}
    return bool(doubled & {"any", _aspect(engine, source) or None, *(str(kind).upper() for amount, kind in packets if amount > 0)})


def creations_vulnerable(ctx: Any, eff: dict[str, Any]) -> None:
    """Every creature, wall and Barrier the target called or made with its latest act takes double damage until the start of the user's next turn."""
    from dataclasses import replace

    from .effect_cover import WallSection, stats
    from .factory_compiler import _DAMAGE_TYPES
    from .typed_executor import block_vulnerability

    engine = ctx.engine
    for event in reversed(engine.events):
        if event.event_type == "INTENT_ACCEPTED":
            return
        if event.event_type == "SUMMON_APPEARED" and event.actor_id == ctx.target.entity_id:
            for key in event.target_ids:
                called = engine.state.actors[key]
                block_vulnerability(replace(ctx, target=called, targets=[called]), {"applies_to": "target", "damage_types": _DAMAGE_TYPES, "duration": "until_start_of_your_next_turn"})
        if event.event_type == "ZONE_CREATED" and event.actor_id == ctx.target.entity_id and (zone := engine.state.zones.get(event.payload["zone"]["zone_id"])) and stats(zone):
            mark_object(engine, ctx.actor, WallSection(zone, zone.center), {"mark": "vulnerable", "count": 0, "doubles": "any", "expires_on": "START_OF_SOURCE_NEXT_TURN"}, ctx.source)


def _in_ruin(engine: Any, obj: Any, source: str) -> bool:
    """Whether the object stands in an area whose profile says such things take double damage there ("structures and Barriers
    inside take double damage"): ``double_damage`` lists their tags, ``double_damage_from`` the only Aspect whose hits count."""
    from . import object_geometry, object_rules, zones

    cells = {(cell.x, cell.y) for cell in object_geometry.target_cells(engine, obj)}
    return any(cells & {(cell.x, cell.y) for cell in zone.affected_cells}
               and any(object_rules.has_tag(obj, tag) for tag in zone.trigger_profile["profile"]["double_damage"])
               for zone in zones.typed_zones(engine) if (zone.trigger_profile.get("profile") or {}).get("double_damage")
               and zone.trigger_profile["profile"].get("double_damage_from") in (None, _aspect(engine, source)))


def _unmarked(component: dict[str, Any] | None, spent: list[str]) -> dict[str, Any]:
    """The object's component without the marks this damage consumed (the key goes when nothing is left)."""
    left = {mark_id: mark for mark_id, mark in dict((component or {}).get(MARK_KEY) or {}).items() if mark_id not in spent}
    out = dict(component or {})
    if left:
        out[MARK_KEY] = left
    else:
        out.pop(MARK_KEY, None)
    return out


def object_mark(ctx: Any, eff: dict[str, Any]) -> None:
    """Leave an expiring mark on the object this damage instance just damaged (see mark_object).

    As data: "mark" names it, "damage_types" the kinds that consume it, "expires_on" its clock, and "count"/"sides" the
    dice the next matching damage adds -- the ability passes its own dice, so nothing here knows an Aspect. "dice" is
    descriptive only (a reviewer's note of which printed die this is); the resolver supplies concrete count/sides.
    "doubles": "water" is the other kind: every hit of that Aspect does double damage to it until the end of your next turn
    (a list of damage types, in capitals: every hit of those types)."""
    obj = ctx.damage_cache.get("_object")
    if obj is None:
        return
    mark_object(ctx.engine, ctx.actor, obj, eff, ctx.source)


def expire_marks(engine: Any, actor: Any) -> None:
    """A mark expires at the start of the turn of the actor that left it ("until the start of your next turn"); one that
    lasts through that turn, at the start of the one after."""
    from .effect_cover import WallSection

    walls = [WallSection(zone, zone.center) for zone in engine.state.zones.values() if zone.trigger_profile.get(MARK_KEY)]
    for obj in [*sorted(engine.state.objects.values(), key=lambda row: row.object_id), *walls]:
        marks = dict((obj.component or {}).get(MARK_KEY) or {})
        due = {mark_id: mark for mark_id, mark in marks.items() if mark.get("owner") == actor.entity_id}
        if not due:
            continue
        expired = [mark_id for mark_id, mark in due.items() if mark["expires_on"] == "START_OF_SOURCE_NEXT_TURN"]
        held = {mark_id: {**mark, "expires_on": "START_OF_SOURCE_NEXT_TURN"} for mark_id, mark in due.items() if mark_id not in expired}
        left = {mark_id: mark for mark_id, mark in {**marks, **held}.items() if mark_id not in expired}
        _set_marks(engine, obj, left, str(next(iter(due.values())).get("source") or SOURCE), actor.entity_id)


def object_attack(ctx: Any, eff: dict[str, Any]) -> None:
    """A binding or other incidental object has a fixed AC, not a map body. Map objects go to object_action."""
    if "fixed_ac" in eff:
        from .typed_executor import run_effects
        from .weapon_delivery import with_own_strike
        shot = with_own_strike(ctx, eff["strike_with"])
        if attack_object_roll(shot, None, fixed_ac=eff["fixed_ac"])[0]:
            run_effects(ctx, eff["on_hit"])
        return
    ctx.rider("An object attack needs an object to aim at.")


def impact(ctx, cell, row):
    """A shove into a destructible surface can carry the striking blow through to it."""
    from .effect_cover import WallSection, section_at
    from .typed_executor import damage_roll
    from .unmaking import cultivation_level

    wall = section_at(ctx.engine, cell)
    obj = WallSection(*wall) if wall else next((o for o in ctx.engine.state.objects.values()
        if not o.destroyed and o.current_hp and o.position == cell), None)
    if obj is None:
        return
    maker = ctx.engine.state.actors.get(wall[0].owner_id) if wall else None
    breach = row.get("breach_by_cl") and (not maker or cultivation_level(ctx.engine, maker) <= ctx.numbers["cl"])
    packets = []
    if row.get("include_hit"):
        strike = {"object_weapon_group": ctx.damage_cache["strike_group"], "object_melee": True}
        multiplier = max((r["multiplier"] for r in _rows(ctx.engine, ctx.actor.entity_id, "attack")
                          if r.get("multiplier") and _mine(r, obj, ctx.actor, strike)), default=1)
        for event in reversed(ctx.engine.events):
            if event.event_type == "ATTACK_ROLLED" and event.payload.get("roll_id") == ctx.attack_damage_context.roll_id:
                break
            if event.event_type == "DAMAGE_COMMITTED" and event.payload.get("hit_roll_id") == ctx.attack_damage_context.roll_id and ctx.target.entity_id in event.target_ids:
                packets.append((multiplier * event.payload["rolled_or_pending_damage"], event.payload["damage_type"]))
    deal(ctx.engine, ctx.actor, obj, [*packets, damage_roll(ctx, row)], ctx.source, ignore_threshold=breach,
         ignore_resistance_types=("BLUDGEONING", "FORCE") if breach else ())


def split_cover(ctx: Any, eff: dict[str, Any]) -> None:
    """The weapon's damage falls also on what stands between the user and its target: an object, or a wall raised by a power."""
    from .effect_cover import WallSection, section_at
    from .typed_executor import damage_roll
    from .zones import note

    engine = ctx.engine
    if ctx.target is None:
        return
    for x, y in engine.grid.ray_cells(ctx.actor.position, ctx.target.position)[1:-1]:
        wall = section_at(engine, Position(x=x, y=y))
        cover = WallSection(*wall) if wall else next((obj for obj in engine.state.objects.values() if not obj.destroyed and obj.current_hp
                                                      and (obj.position.x, obj.position.y) == (x, y)), None)
        if cover is not None:
            deal(engine, ctx.actor, cover, [damage_roll(ctx, {"type": "damage", "weapon_damage": True})], ctx.source)
            return
    note(engine, ctx.source, ctx.actor, f"{ctx.target.display_name} stands behind nothing that can be split.")


def _why_not(obj: Any, eff: dict[str, Any]) -> str | None:
    """Why an object_damage effect cannot touch this object ("needs" / "forbids" are the ability's own words, as tags)."""
    from . import object_rules

    if eff.get("type") == "seal_object":
        return None if object_rules.simple_door_state(obj.component or {}) else "needs a door."
    for tag in eff.get("needs") or []:
        if not object_rules.has_tag(obj, tag):
            return f"needs a {tag} object; {object_rules.label(obj)} is not."
    for tag in eff.get("forbids") or []:
        if object_rules.has_tag(obj, tag) or (obj.component or {}).get(tag):
            return f"cannot damage {object_rules.label(obj)} ({tag})."
    return None


def _groups(row: dict[str, Any]) -> list[list[str]]:
    """The printed "or" groups whose match adds the Proficiency Bonus.

    ``add_pb_for`` is one flat any-of list of single tags; the general
    ``add_pb_for_groups`` key is a list of tag groups, any one of which must
    match in full ("a brittle structure" = structure and fragile). Both keys
    may ride one row; a match in either adds the bonus once."""
    flat = [(tag,) for tag in row.get("add_pb_for") or []]
    grouped = [tuple(group) for group in row.get("add_pb_for_groups") or [] if group]
    return [list(group) for group in [*flat, *grouped]]


def _matches_group(obj: Any, group: list[str]) -> bool:
    from . import object_rules

    return bool(group) and all(object_rules.has_tag(obj, tag) for tag in group)


def object_beside(ctx: Any, eff: dict[str, Any]) -> None:
    """One Barrier, wall or object within ``within_ft`` of the target takes damage too: what this attack ``dealt``, or the
    row's own."""
    from . import effect_cover, object_rules, typed_executor, zones
    from .gate2_engine import dealt_since
    from .needle import CHOICE, ask, checkpoint_id

    engine, spot = ctx.engine, ctx.target.position
    near = {f"object:{obj.object_id}": obj for obj in engine.state.objects.values()
            if not obj.destroyed and obj.current_hp and engine.grid.distance_ft(spot, obj.position) <= eff["within_ft"]}
    for zone in zones.typed_zones(engine):
        cells = [cell for cell in zone.affected_cells if engine.grid.distance_ft(spot, cell) <= eff["within_ft"]]
        if cells and effect_cover.stats(zone) is not None:
            near[f"wall:{zone.zone_id}"] = effect_cover.WallSection(zone, min(cells, key=lambda cell: engine.grid.distance_ft(spot, cell)))
    if not near:
        ctx.rider(f"{ctx.action.display_name}: no Barrier or object stands beside {ctx.target.display_name}.")
        return
    chosen = ask(engine, ctx.intent, checkpoint_id(engine, "object_beside", ctx.source), ctx.actor, CHOICE + "object_beside", list(near),
                 labels={key: object_rules.label(thing) for key, thing in near.items()}, name=ctx.action.display_name, maximum=1,
                 prompt=f"{ctx.action.display_name}: which Barrier or object beside {ctx.target.display_name} takes the blow too?")
    amount, kind = (dealt_since(engine, ctx.actor, ctx.target, "ATTACK_ROLLED", ctx.actor), typed_executor._inherited_damage_type(ctx, ctx.target)) \
        if eff.get("dealt") else typed_executor.damage_roll(ctx, eff)
    for key in chosen or ():
        deal(engine, ctx.actor, near[key], [(int(amount), str(kind).upper())], ctx.source)


def _kept(engine: Any, actor: Any, obj: Any) -> int:
    """An area with "keeps_objects" ({"below": 1}): what its owner placed inside is not destroyed by a creature at least that
    many Cultivation Levels below them."""
    from .source_authority import effective_level
    from .zones import typed_zones

    return int(any(zone.owner_id == obj.owner_id and obj.position in zone.affected_cells
                   and zone.trigger_profile["numbers"]["cl"] - effective_level(engine, actor) >= zone.trigger_profile["keeps_objects"]["below"]
                   for zone in typed_zones(engine) if zone.trigger_profile.get("keeps_objects")))


def _all_inside(ctx: Any, eff: dict[str, Any]) -> None:
    """``inside``: every object and every section of a barrier standing in the user's own area of that name takes the damage."""
    from . import effect_cover, object_geometry, typed_executor, zones

    engine = ctx.engine
    areas = [zone for zone in zones.typed_zones(engine) if zone.owner_id == ctx.actor.entity_id and zone.trigger_profile.get("name") == eff["inside"]]
    cells = {(cell.x, cell.y) for zone in areas for cell in zone.affected_cells}
    things = [obj for obj in list(engine.state.objects.values())
              if not obj.destroyed and cells & {(cell.x, cell.y) for cell in object_geometry.target_cells(engine, obj)}]
    things += [effect_cover.WallSection(zone, section) for zone in zones.typed_zones(engine) if zone not in areas and effect_cover.stats(zone)
               for section in effect_cover.sections_of(zone) if (section.x, section.y) in cells]
    for obj in things:
        if allows(obj, eff) and not obj.destroyed:
            amount, kind = typed_executor.damage_roll(ctx, eff)
            deal(engine, ctx.actor, obj, [(int(amount), str(kind).upper())], ctx.source)


def object_damage(ctx: Any, eff: dict[str, Any]) -> None:
    """An owned "object" ("Ward") can take the triggering "hit"; "beside_ft": 5 moves its owner beside it first."""
    from . import object_interaction, object_rules, typed_executor, unmaking

    if eff.get("inside"):
        _all_inside(ctx, eff)
        return
    obj = ctx.damage_cache.get("_object")
    if eff.get("object"):
        from .terrain_materials import free_square
        obj, = object_interaction.set_up(ctx.engine, ctx.actor, eff["object"], within_ft=eff["within_ft"], choose="one")
        if eff.get("beside_ft") and (spot := free_square(ctx, {"name": eff["object"], "within_ft": eff["beside_ft"]}, obj.position)):
            typed_executor.teleport_subject(ctx, ctx.actor, spot)
    if eff.get("bound"):  # the object that holds this creature ("deal damage to the Prison Anchor")
        obj = object_interaction.holding(ctx.engine, ctx.target)
    if obj is None:
        return  # aimed at a creature: the object clause of the text has nothing to act on
    obj = ctx.engine.state.objects.get(obj.object_id, obj)
    if obj.destroyed:
        return
    why = _why_not(obj, eff)
    if why:
        ctx.rider(f"{ctx.action.display_name} {why}")
        return
    if debt := eff.get("debt"):
        from . import deferred_damage
        from .gate2_engine import hp_cost
        amount = deferred_damage.held(ctx.actor, debt)
        room = obj.current_hp
        for held in deferred_damage._waiting(ctx.actor):
            if held.source_definition_id == debt:
                ctx.engine._remove_condition_instance(ctx.actor, held.instance_id, ctx.source)
        paid = deal(ctx.engine, ctx.actor, obj, [(amount, "UNTYPED")], ctx.source)["total"]
        if amount > min(room, paid):
            hp_cost(ctx, {"amount": amount - min(room, paid), "unreducible": True})
        return
    if eff.get("breaks"):
        _break_outright(ctx, obj, eff["breaks"])
        return
    natural = 0
    if eff.get("attack_roll"):
        # "Make a Sound Cultivation Attack against the object's AC" (Shatter Vessel, Bell That Breaks the
        # Formation): the ability's own attack roll against the object, then its damage on a hit (a natural 20 rolls the dice twice).
        hit, natural = attack_object_roll(ctx, obj, 0)
        if not hit:
            return
    if eff.get("hit"):
        spec = ctx.typed["triggering_attack_spec"]
        if not spec.get("damage"):
            return
        amount, kind = typed_executor._roll(ctx, spec["damage"], "DAMAGE"), spec["damage_type"]
    elif eff.get("fixed_amount"):
        # A row whose printed clause gives a fixed amount rather than dice ("It takes 40 Force
        # or Necrotic damage"): no damage roll happens, so the once-per-activation potency
        # bonus (typed_executor.take_activation_bonus) has no roll to join. Dice rows are
        # unchanged. The printed kinds are still a choice, resolved like any other row.
        kinds = typed_executor.damage_choices(eff)
        named = eff.get("resolved_damage_type")
        amount = int(eff.get("flat") or 0)
        kind = str(named).upper() if named else (typed_executor.choose_damage_type(ctx, kinds, []) if kinds else "UNTYPED")
    else:
        amount, kind = typed_executor.damage_roll(ctx, eff)
    if natural == 20:
        from .gate2_runtime_models import DiceSpec

        dice = ctx.dice(typed_executor._effect_dice(ctx, eff))
        if isinstance(dice, DiceSpec):
            amount += typed_executor._roll(ctx, DiceSpec(count=dice.count, sides=dice.sides, modifier=0), "DAMAGE")
    check = eff.get("check")
    if check:  # "Success: deal 8d10; Failure: deal half damage and ..."
        from .on_hit_data import roll_aspect

        if roll_aspect(ctx, str(check.get("name") or "Check"), int(check["dc"])).total < int(check["dc"]):
            amount //= 2
            typed_executor.run_effects(ctx, copy.deepcopy(check.get("on_failure") or []))
    if any(_matches_group(obj, group) for group in _groups(eff)):
        amount += int(ctx.numbers.get("pb") or 0)
    only = eff.get("multiplier_for")  # tag groups, like add_pb_for_groups; without it every object
    multiplier = int(eff.get("multiplier") or 1) if not only or any(_matches_group(obj, group) for group in only) else 1
    result = deal(ctx.engine, ctx.actor, obj, [(int(amount), str(kind).upper())], ctx.source, ignore_threshold=bool(eff.get("ignore_threshold")),
                  ignore_resistance=bool(eff.get("ignore_resistance")), multiplier=multiplier)
    unmaking.overdraw_object(ctx, obj, eff.get("overdraw"))
    typed_executor.run_effects(ctx, copy.deepcopy(eff.get("then") or []))  # what using it on an object costs its user
    burst = eff.get("on_destroy")
    if burst and result.get("destroyed"):
        _burst(ctx, obj, burst)


def _break_outright(ctx: Any, obj: Any, how: Any) -> None:
    """It falls whole, whatever Hit Points it has left (``breaks``: true). With a check's name that check must succeed first, and a
    Secret one always takes it: against the Save DC of whoever made the thing, or the Armor Class of a thing nobody made."""
    from . import typed_executor, zones
    from .observer_information import protected_power, stored_power
    from .on_hit_data import roll_aspect
    from .source_expressions import numbers_of

    engine, zone = ctx.engine, getattr(obj, "zone", None)
    maker = engine.state.actors.get(zone.owner_id if zone else (obj.component or {}).get("owner_id"))
    secret = zone is not None and protected_power(*(stored_power(engine, zone.source_definition_id) or ({}, "")))
    if how is not True or secret:
        dc = int(numbers_of(engine, maker).get("save_dc") or obj.ac) if maker else int(obj.ac)
        if roll_aspect(ctx, how if isinstance(how, str) else "Cultivation Check", dc, foe=zone or obj.component).total < dc:
            return
    if zone is None:
        deal(engine, ctx.actor, obj, [(obj.current_hp, "FORCE")], ctx.source, ignore_threshold=True, ignore_resistance=True)
    elif zones._breaks(engine, zone, ctx.source):
        zones.remove(engine, zone, "SHATTERED")
        zones.sync_walls(engine)


def _burst(ctx: Any, obj: Any, burst: dict[str, Any]) -> None:
    """What happens around an object the ability just destroyed ("If this damage destroys the object ... creatures within 5 feet
    make Dexterity saving throws or take 1d8 Thunder damage from the burst", Shatter Vessel): the burst's own effects, run once for
    every creature within its radius of any occupied object cell (friend or foe: the text says "creatures"), with ``who: "self"``
    for the ability's user wherever they stand, or ``who: "enemy"`` for the nearest enemy within the radius."""
    from . import typed_executor

    reach = int(burst.get("radius_ft") or 5)
    cells = target_cells(ctx.engine, obj)
    if burst.get("ground"):  # what it leaves where it stood
        for cell in cells[:2 if burst["ground"].get("two_if_large") else 1]:
            typed_executor.run_effects(ctx, [{**burst["ground"], "center": cell}])
    away = lambda one: min(ctx.engine._distance_actor_to_cell(one, cell) for cell in cells)
    creatures = [one for one in sorted(ctx.engine.state.actors.values(), key=lambda row: row.entity_id) if one.active]
    if burst.get("who") == "self":
        creatures = [ctx.actor]
    elif burst.get("who") == "enemy":
        creatures = sorted((one for one in creatures if opposed(one, ctx.actor) and away(one) <= reach), key=away)[:1]
    else:
        creatures = [one for one in creatures if away(one) <= reach]
    for creature in creatures:
        inner = typed_executor.Context(ctx.engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, [creature], creature, ctx.damage_cache)
        typed_executor.run_effects(inner, copy.deepcopy(burst.get("effects") or []))


def object_action(engine: Any, actor: Any, action: Any, obj: Any, candidate: Any, intent: Any) -> bool | None:
    from . import typed_executor

    typed = dict((action.parameters or {}).get("typed") or {})
    typed["numbers"] = dict(typed.get("numbers") or {})
    ctx = typed_executor.Context(engine, actor, action, intent, typed, [], None)
    ctx.damage_cache["_object"] = obj
    if (action.parameters or {}).get("object_attack"):
        _attack(ctx, obj)
        return True
    effects = [item for item in typed.get("effects") or [] if isinstance(item, dict) and item.get("type") in OBJECT_EFFECTS]
    if not effects:
        direct = _direct_row(engine, actor, action)
        if direct is None:
            return None
        # Opt-in for a technique's object delivery: preserve its activation
        # gates, preparations and completion without changing legacy rows.
        if direct.get("typed_activation"):

            # Acceptance consumes shared activation limits even if a start veto
            # or counter later cancels delivery, just as creature techniques do.
            if _technique_start_refused(engine, actor, action):
                return True
            if not typed_executor.activation_reactions(ctx):
                return True  # canceled; Action, costs and preparations stay spent
            wanted = set(direct.get("before_effects") or ())
            typed_executor.run_effects(ctx, [copy.deepcopy(eff) for eff in typed.get("effects") or []
                                            if eff.get("type") in wanted])
        _direct(ctx, obj, direct)
        _direct_after(ctx, direct)
        if direct.get("typed_activation"):
            from .typed_executor import _technique_used

            _technique_used(ctx)
            from .paid_relocation import technique_completed
            technique_completed(ctx)
        return True
    if (typed.get("duration") or {}).get("concentration"):
        engine._start_concentration(actor, action.source_definition_id)
    menus = [item for item in typed.get('effects') or [] if item.get('type') == 'menu']
    typed_executor.run_effects(ctx, [*menus, *effects])
    from .paid_relocation import technique_completed
    technique_completed(ctx)
    return True


def attack_roll_bonus(ctx: Any) -> int:
    """The attacker's shared flat modifier for one roll against an inanimate defense.

    The printed technique's own ``attack_bonus`` plus every ``attack_bonus`` subscriber
    (a Riding sign, Jinxed Name, Turning Wheel, Exhaustion, a forged penalty). The general
    seam for any roll made against an object, a wall section or another inanimate defense:
    a route that rolled from ``ctx.numbers`` alone silently dropped every rider whose
    printed text modifies the attack roll, and left consumable riders (Jinxed Name's
    once-per-round penalty) unspent for a later attack. Mirrors the native fold in
    ``combat/typed_executor``'s attack path; no subscriber means the printed bonus exactly.
    """
    from .typed_executor import _exhaustion_attack_penalty
    from .item_uses import refinement_attack
    from .on_hit_data import exposed_bonus

    bonus = int(ctx.numbers.get("attack_bonus") or 0)
    return bonus + sum(int(value) for value in (_exhaustion_attack_penalty(ctx, ctx.actor),
                                                refinement_attack(ctx, ctx.actor),
                                                exposed_bonus(ctx, ctx.actor)) if isinstance(value, int))


def object_attack_damage_bonus(ctx: Any, obj: Any, attack_kind: str, dice: Any) -> int:
    """Applicable bonuses to ordinary object-attack damage; shared with special object attacks."""
    return 0


def attack_object_roll(ctx: Any, obj: Any, index: int = 0, *, modes: Any = (), fixed_ac=None) -> tuple[bool, int]:
    """One attack roll against the object's AC (a natural 20 hits, a natural 1 misses; cover does not apply to an object).
    Shared by this module and death_decay.py (Rotting Grasp). ``modes`` adds the caller's own printed attack modes (The One
    Opening Beneath Heaven rolls with Advantage); native conditions and modifiers still contribute through direct_attack_mode.
    Recorded as ATTACK_ROLLED, which the fight feed reads as "... vs Wooden door (AC 15): ... Hit/Miss."""
    engine, actor = ctx.engine, ctx.actor
    if any(c.data.get("container") == getattr(obj, "object_id", None) for c in actor.conditions.values() if c.data.get("container")):
        return True, 0
    bonus = attack_roll_bonus(ctx)
    modes = (*modes, *(row["mode"] for row in _rows(engine, actor.entity_id, "attack") if "mode" in row))
    if (opening := (getattr(obj, "component", None) or {}).get("opening")) and actor.team_id == opening[0]:
        from .gate2_runtime_models import DiceSpec
        bonus += engine.roller.roll(DiceSpec(count=1, sides=opening[1], modifier=0), actor_id=actor.entity_id,
                                    reason=f"ATTACK:{ctx.source}:opening", critical=False).total
        component = {k: v for k, v in obj.component.items() if k != "opening"}
        engine._update_object(obj.model_copy(update={"component": component}), ctx.source, actor.entity_id)
    from .area_safety import seam_mode
    from .effect_cover import WallSection

    if isinstance(obj, WallSection):
        from .zones import _ground_rules

        modes = (*modes, *seam_mode(engine, actor, obj.zone), *(rule["attacks_your_walls"] for owner_id, rule in _ground_rules(engine, actor)
                                                                if rule.get("attacks_your_walls") and owner_id == obj.zone.owner_id))
    roll = engine.roller.d20(
        modifier=bonus,
        actor_id=actor.entity_id,
        reason=f'ATTACK:{ctx.source}:object:{index + 1}',
        mode=engine.direct_attack_mode(actor, modes=tuple(modes)),
    )
    engine._record_roll(roll)
    natural = int(roll.natural_result or 0)
    ac = int(obj.ac) if obj is not None else fixed_ac
    hit = natural != 1 and (natural == 20 or roll.total >= ac)

    if isinstance(obj, WallSection):
        engine._append_event("CHECK_ROLLED", ctx.source, actor_id=actor.entity_id, target_ids=(),
                             payload={"actor": roll.model_dump(mode="json"), "dc": ac, "success": hit, "check": "Attack on a wall section",
                                      "zone_id": obj.zone.zone_id, "cell": [obj.position.x, obj.position.y]})
        return hit, natural
    engine._append_event("ATTACK_ROLLED", ctx.source, actor_id=actor.entity_id, target_ids=(obj.object_id,) if obj else (),
                         payload={**roll.model_dump(mode="json"), "modified_total": int(roll.total), "target_ac": ac, "cover_bonus": 0,
                                  "provisional_hit": hit, **({"object_id": obj.object_id} if obj else {})})
    return hit, natural


def _attack(ctx: Any, obj: Any) -> None:
    """The Attack action's swings at a map object or a section of a raised wall."""
    from . import object_rules
    from .effect_eligibility import once_gate
    from .gate2_runtime_models import DiceSpec
    from .typed_reactions import _counts_as_mundane

    engine, actor, typed = ctx.engine, ctx.actor, ctx.typed
    weapon = typed.get("object_weapon") or {}
    rows = [row for row in _rows(engine, actor.entity_id, "attack") if not row.get("ways") or row["feature_id"] == typed.get("object_rider")]
    for index in range(int((typed.get("effects") or [{}])[0].get("count") or 1)):
        obj = engine.state.objects.get(obj.object_id, obj)
        if obj.destroyed:
            return
        from .typed_executor import weapon_riders
        hit, natural = attack_object_roll(ctx, obj, index)
        bonuses = weapon_riders(ctx, typed["object_weapon_source"].split("#")[0], obj if hit else None)
        if not hit:
            continue  # the ATTACK_ROLLED line already reads "... vs Wooden door (AC 15): ... Miss."
        # A cost paid for one attack (Gate-Splitting Blow) is that first attack's; the others swing as usual.
        mine = [row for row in rows if _mine(row, obj, actor, typed) and (not row.get("ways") or index == 0)
                and not once_gate(engine, actor, row.get("once_per_turn") and f"object_upgrade:{row['feature_id']}", "turn")]
        for row in mine:
            once_gate(engine, actor, row.get("once_per_turn") and f"object_upgrade:{row['feature_id']}", "turn", spend=True)
        mine.extend(bonuses)
        dice = DiceSpec(**weapon["damage"]) if weapon.get("damage") else DiceSpec(count=1, sides=4, modifier=0)
        attack_kind = str(typed.get("object_weapon_group") or "weapon")
        bonus = object_attack_damage_bonus(ctx, obj, attack_kind, dice)
        if bonus:
            dice = dice.model_copy(update={"modifier": int(dice.modifier) + bonus})
        kind = str(weapon.get("damage_type") or "BLUDGEONING").upper()
        kinds = [kind]
        if kinds != [kind]:
            from .typed_executor import choose_damage_type
            kind = choose_damage_type(ctx, kinds, [])
        critical = natural == 20
        main = engine.roller.roll(dice, actor_id=actor.entity_id, reason=f"DAMAGE:{ctx.source}:object:{index + 1}", critical=critical,
                                  fixed_damage=weapon.get("fixed_damage"))
        engine._record_roll(main)
        packets = [(int(main.total) + sum(int(row.get("add_pb") or 0) * int(row.get("pb") or 0) + int(row.get("add_cl") or 0) * row["cl"] for row in mine), kind)]
        for row in mine:
            extra = None
            if row.get("add_weapon_die") and weapon.get("damage"):
                extra = DiceSpec(count=int(row["add_weapon_die"]), sides=int(weapon["damage"]["sides"]), modifier=0)
            elif row.get("add_dice"):
                add = dice_for_cl(row.get("add_dice_by_cl"), row["cl"]) or row["add_dice"]
                extra = DiceSpec(count=int(add["count"]), sides=int(add["sides"]), modifier=0)
            if extra is not None:
                if row.get("maximize") or any(object_rules.has_tag(obj, tag) for tag in row.get("maximize_for") or []):
                    amount = extra.count * extra.sides * (2 if critical else 1)  # a printed maximum, no roll
                else:
                    roll_extra = engine.roller.roll(extra, actor_id=actor.entity_id, reason=f"DAMAGE:{row['feature_id']}:object:{index + 1}", critical=critical)
                    engine._record_roll(roll_extra)
                    amount = int(roll_extra.total)
                packets.append((amount, str(row.get("damage_type") or kind).upper()))
        reduce = sum(int(row.get("reduce_threshold") or 0) + (int(row["pb"]) if row.get("reduce_threshold_pb") else 0) for row in mine)
        mundane = (obj.component or {}).get("resist_mundane") or [] if _counts_as_mundane(engine, typed, actor.entity_id, ctx.source) else []
        deal(engine, actor, obj, packets, ctx.source, ignore_threshold=any(row.get("ignore_threshold") for row in mine), reduce_threshold=reduce,
             extra_resist_types=tuple(kind for _amount, kind in packets) if "ALL" in mundane else tuple(mundane),
             ignore_resistance=any(row.get("ignore_resistance") is True for row in mine),
             ignore_resistance_types=tuple(str(word).upper() for row in mine if isinstance(row.get("ignore_resistance"), list)
                                           for word in row["ignore_resistance"]), multiplier=max([1, *(int(row.get("multiplier") or 1) for row in mine)]))


def _technique_start_refused(engine, actor, action) -> bool:
    """Whether a technique-start rule refuses this activation (option payment rechecked, activation
    noted, a Nick extra attack's shared use spent); every rule is asked."""
    from .alternative_payments import legacy_option_start
    from .prefight import note_activation_start
    from .turn_uses import spend_nick_extra_attack

    return any(value is True for value in (legacy_option_start(engine, actor, action),
                                           note_activation_start(engine, actor, action),
                                           spend_nick_extra_attack(engine, actor, action)))

def _direct(ctx: Any, obj: Any, row: dict[str, Any]) -> None:
    """An attack technique aimed at an object (Unmake Barrier, Heaven-Emptying Lance): its own attack roll against the
    object's AC, then the damage of its "on hit" (a critical hit rolls the dice twice, 2024 core rules); the creature-only
    parts (a saving throw, a condition) have nothing to act on. The row's own words: ignore_threshold, double_for, maximum (its dice
    fall on their highest).

    A technique whose hit payload is a named effect rather than an ordinary "damage" row (row["on_hit_effects"]) still gets
    the same roll and gets that effect run at the object on a hit, with the object in scope and the natural result of the
    attack that delivered it. A named effect that is also the literal damage row is not run twice."""
    from . import object_rules, typed_executor, unmaking
    from .effect_eligibility import eligible
    from .gate2_runtime_models import DiceSpec

    if not allows(obj, row):
        return  # the row's own words exclude this object (an artifact, say): no roll, as when it is not offered
    attack = next((item for item in ctx.typed.get("effects") or [] if isinstance(item, dict) and item.get("type") == "attack"), None)
    if attack is None:
        return
    damage = _first_damage(attack.get("on_hit"))
    extras = [eff for eff in attack.get("on_hit") or [] if isinstance(eff, dict) and eff is not damage
              and eff.get("type") in ("object_mark", *(row.get("on_hit_effects") or []))]
    if damage is None and not extras and not row.get("non_damaging"):
        return
    if damage is None and not extras:
        return
    hit, natural = attack_object_roll(ctx, obj, 0)
    if not hit:
        return
    if damage is not None and row.get("typed_activation"):

        kinds = typed_executor.damage_choices(damage)
        damage = {**damage, "damage_types": kinds}
    if damage is not None:
        amount, kind = typed_executor.damage_roll(ctx, damage)
        dice = DiceSpec(**ctx.typed["weapon"]["damage"]) if damage.get("weapon_damage") else ctx.dice(typed_executor._effect_dice(ctx, damage))
        if row.get("maximum"):
            amount = dice.count * dice.sides + dice.modifier
        if natural == 20 and isinstance(dice, DiceSpec):
            amount += typed_executor._roll(ctx, DiceSpec(count=dice.count, sides=dice.sides, modifier=0), "DAMAGE")
        for one in attack.get("on_hit") or []:  # the dice an augment adds
            if one is not damage and one.get("type") == "extra_damage" and not one.get("on_hit_bonus") and eligible(ctx, one):
                amount += typed_executor.damage_roll(ctx, one)[0]
        more = _upgrades(ctx, lambda one: allows(obj, one))
        amount += _added(ctx, more, dice)
        double = any(one.get("double") for one in (row, *more)) or any(object_rules.has_tag(obj, tag) for tag in row.get("double_for") or [])
        if any(_matches_group(obj, group) for group in _groups(row)):
            amount += int(ctx.numbers.get("pb") or 0)  # Resonant Note: "add your Proficiency Bonus to the damage"
        if row.get("add_pb"):
            amount += int(ctx.numbers.get("pb") or 0)  # Black Trace's Crack: "If the target is an object ... additional Ruin damage equal to your PB"
        packets, choice = [], {}
        if options := row.get("hit_choices"):
            from . import typed_reactions, object_placement
            from .save_context import pick
            for part in attack["on_hit"]:
                if part is not damage and part["type"] == "damage" and eligible(ctx, part):
                    packets.append(typed_executor.damage_roll(ctx, part))
            if ctx.engine.state.current_actor_id == ctx.actor.entity_id and not typed_reactions._once_used(ctx.engine, ctx.actor, row) and _paid(ctx, row):
                amount += typed_executor.damage_roll(ctx, {**damage, "dice_only": True})[0]
                offered = [label for label, opt in options.items() if not opt.get("distance_ft") or obj.unattended and obj.object_id in ctx.engine.state.objects]
                chosen, = pick(ctx.engine, ctx.actor, "object_upgrade", row["label"], offered, subject=ctx.actor, optional=False)
                choice = options[chosen]
                if choice.get("dice"):
                    packets.append(typed_executor.damage_roll(ctx, choice))
        packets.insert(0, (int(amount), str(kind).upper()))
        result = deal(ctx.engine, ctx.actor, obj, packets, ctx.source, ignore_threshold=any(one.get("ignore_threshold") for one in (row, *more, choice)),
                      reduce_threshold=row.get("reduce_threshold", 0), ignore_resistance=any(one.get("ignore_resistance") for one in (row, *more)),
                      ignore_resistance_types=(kind,) if choice.get("ignore_resistance") else (), multiplier=2 if double else 1)
        if choice.get("distance_ft") and not result.get("destroyed"):
            object_placement.move_object(ctx, ctx.engine.state.objects[obj.object_id], choice["distance_ft"], row["label"])
        _destroyed(ctx, obj, more, result)
        unmaking.overdraw_object(ctx, obj)
    if extras:
        typed_executor.run_effects(ctx, [{**eff, 'recipient_object_id': obj.object_id, 'object_attack_natural': natural} for eff in extras])


def _upgrades(ctx: Any, allowed: Any, *, asks: bool = True) -> list[dict[str, Any]]:
    """The upgrade rows this use adds to its damage to an object that ``allowed`` answers for (``asks``: also those its user pays for)."""
    from .effect_eligibility import once_gate

    source, used, held = str(ctx.typed.get("source") or ""), set(ctx.typed.get("augments") or ()), {one.condition_id for one in ctx.actor.conditions.values()}
    rows = [one for one in _rows(ctx.engine, ctx.actor.entity_id, "upgrade")
            if (_names(one, ctx.typed) if one.get("aspect") else any(source == name or source.startswith(name + "#") for name in one["of"])) and not used & set(one.get("unless_augment") or ())
            and (not one.get("needs_condition") or one["needs_condition"] in held) and allowed(one)
            and not (one.get("once_per_turn") and once_gate(ctx.engine, ctx.actor, f"object_upgrade:{one['feature_id']}", "turn"))
            and (not one.get("costs") or asks and _paid(ctx, one))]
    for one in rows:
        if one.get("once_per_turn"):
            once_gate(ctx.engine, ctx.actor, f"object_upgrade:{one['feature_id']}", "turn", spend=True)
    return rows


def _added(ctx: Any, more: list[dict[str, Any]], dice: Any) -> int:
    """What the upgrade rows add to one roll whose own dice are ``dice``."""
    from . import typed_executor
    from .gate2_runtime_models import DiceSpec

    amount = int(ctx.numbers.get("pb") or 0) * sum(bool(one.get("add_pb")) for one in more)
    for one in more:
        add = {"count": 1} if one.get("extra_die") else dice_for_cl(one.get("add_dice_by_cl"), one["cl"]) or one.get("add_dice")
        if add:
            amount += typed_executor._roll(ctx, DiceSpec(count=int(add["count"]), sides=int(add.get("sides") or dice.sides), modifier=0), "DAMAGE")
    return amount


def _destroyed(ctx: Any, obj: Any, more: list[dict[str, Any]], result: dict[str, Any]) -> None:
    for one in more:
        burst = one.get("on_destroy")
        if burst and result.get("destroyed") and _paid(ctx, {**one, "costs": burst.get("costs")}):
            _burst(ctx, obj, burst)


def _paid(ctx: Any, row: dict[str, Any]) -> bool:
    """Whether a costed upgrade is taken: its user is asked, and pays."""
    from . import typed_reactions
    from .needle import CHOICE, ask, checkpoint_id

    if not row.get("costs"):
        return True
    row = {**row, "free": True, "costs": [typed_reactions._path_cost(ctx.actor, cost) for cost in row["costs"]]}
    if not typed_reactions._generic_affordable(ctx.engine, ctx.actor, row):
        return False
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "OBJECT_UPGRADE", row["feature_id"]), ctx.actor, CHOICE + "object_upgrade", ["use", "skip"],
                 labels={"use": f"{row['label']} ({row['costs'][0]['amount']} CP)", "skip": "Don't use it"}, name=row["label"])
    return (picked or ["skip"])[0] == "use" and typed_reactions._spend_generic(ctx.engine, ctx.actor, row) is not False


def _direct_after(ctx: Any, row: dict[str, Any]) -> None:
    """A direct row's "after_effects": the ability's own top-level rows of those types, run once the attack at the object resolved,
    hit or miss (Unbound Trace: "After the attack resolves, whether it hits or misses, choose one" price)."""
    from . import typed_executor

    wanted = set(row.get("after_effects") or ())
    if wanted:
        typed_executor.run_effects(ctx, [copy.deepcopy(eff) for eff in ctx.typed.get("effects") or [] if isinstance(eff, dict) and eff.get("type") in wanted])


# ------------------------------------------------------------------------------------------------ area techniques
def _first_damage(effects: Any) -> dict[str, Any] | None:
    for item in effects or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "damage":
            return item
        for key in ("on_fail", "on_success", "on_hit", "effects"):
            found = _first_damage(item.get(key)) if isinstance(item.get(key), list) else None
            if found is not None:
                return found
    return None


def area_reaches(engine: Any, vertex: Any, aim: Any, obj: Any, area: dict[str, Any]) -> bool:
    """Shared by effect_kinds.piercing_area and this module: whether an area reaches an object: inside its shape, with no other blocking square in the way. The general rule
    ("the wall's own squares are not in it", typed_executor._clear_line) keeps an area out of a wall's square; an object that
    fills its square is the very thing the area strikes, so only the squares before it count."""
    return bool(cells_reached(engine, vertex, aim, target_cells(engine, obj), area))


def cells_reached(engine: Any, vertex: Any, aim: Any, cells: Any, area: dict[str, Any]) -> list[Any]:
    """The squares of one solid thing (an object, a raised wall) that an area reaches."""
    from . import typed_executor

    own_cells = {(cell.x, cell.y) for cell in cells}
    blocked = getattr(engine.grid, "blocked", None) or set()
    origin = vertex if (area.get("shape") or "sphere") in ("line", "cone") else aim
    return [cell for cell in cells if typed_executor.in_area(engine, vertex, aim, cell, {**area, "spreads": True})
            and not any(p in blocked and p not in own_cells for p in engine.grid.ray_cells(origin, cell)[1:-1])]


def _technique_row(engine: Any, actor: Any, typed: dict[str, Any]) -> dict[str, Any] | None:
    """The character's row saying this area technique damages objects (the feature block "object_damage", on "technique")."""
    return next((row["object_damage"] for row in typed.get("effects", ()) if "object_damage" in row), None) or _row_for(engine, actor, typed, "technique")


def _struck(engine: Any, vertex: Any, aim: Any, area: dict[str, Any], row: dict[str, Any]) -> list[Any]:
    return [obj for obj in sorted(engine.state.objects.values(), key=lambda item: item.object_id)
            if not obj.destroyed and obj.ac is not None and obj.current_hp is not None and area_reaches(engine, vertex, aim, obj, area)
            and allows(obj, row)]


def walls_struck(engine: Any, vertex: Any, aim: Any, area: dict[str, Any], row: dict[str, Any]) -> list[Any]:
    """The sections of raised walls that the area reaches (one for a wall with one pool of hit points)."""
    from . import effect_cover, zones

    struck = []
    for zone in zones.typed_zones(engine):
        numbers = effect_cover.stats(zone)
        if numbers is None:
            continue
        cells = cells_reached(engine, vertex, aim, effect_cover.sections_of(zone), area)
        struck += [effect_cover.WallSection(zone, cell) for cell in (cells[:1] if numbers["scope"] == "wall" else dict.fromkeys(
            effect_cover.panel(zone, cell)[0] for cell in cells))]
    return [section for section in struck if allows(section, row)]


def technique_used(ctx: Any) -> None:
    """Objects in a technique's area take its damage when its own text says so (an "object_damage" row for that feature)."""
    from . import object_rules, typed_executor
    from .effect_eligibility import eligible
    from .effect_rows import walk_effects
    from .gate2_runtime_models import DiceSpec

    if ctx.damage_cache.get('_ordered_objects'):
        return  # an owning ordered-area effect already resolved these objects
    typed, engine, actor = ctx.typed or {}, ctx.engine, ctx.actor
    area = typed.get("area") or {}
    if typed.get("weapon") is not None or not area.get("size_ft") or (area.get("shape") or "sphere") == "wall":
        return
    row = _technique_row(engine, actor, typed)
    if row is None:
        return
    aim = ctx.damage_cache.get("_checkpoint_aim") or actor.position
    # Everything the blast reaches is found before any of it takes damage: a wall in front shields what is behind it,
    # and a door the blast breaks does not open the way for the same blast.
    # What this use has just put up itself (a prison's own anchor) is not among them.
    itself = {"owner": actor.entity_id, "source": ctx.source}
    struck = [*(obj for obj in _struck(engine, actor.position, aim, area, row) if not itself.items() <= (obj.component.get("bound") or {}).items()),
              *walls_struck(engine, actor.position, aim, area, row)]
    if not struck:
        return
    if row.get("ignites"):
        for obj in struck:
            if obj.unattended and obj.flammable:
                ignite(engine, obj.object_id, ctx.source, actor.entity_id)
        return
    packets = [value for key, value in ctx.damage_cache.items() if isinstance(key, int) and isinstance(value, tuple) and len(value) == 2
               and isinstance(value[0], int) and isinstance(value[1], str)]
    if row.get("dice"):  # its own number for objects ("Objects ... in the line take 24d10 Ruin damage automatically")
        first = _first_damage(typed.get("effects")) or {}
        rolled = engine.roller.roll(DiceSpec(count=int(row["dice"]["count"]), sides=int(row["dice"]["sides"]), modifier=0),
                                    actor_id=actor.entity_id, reason=f"DAMAGE:{ctx.source}:object", critical=False)
        engine._record_roll(rolled)
        packets = [(int(rolled.total), str((first.get("damage_types") or ["force"])[0]).upper())]
    if row.get("formula"):  # a printed amount without dice ("2 x CL Lightning damage automatically")
        first = _first_damage(typed.get("effects")) or {}
        packets = [(ctx.formula(row["formula"]), str(row.get("damage_type") or (first.get("damage_types") or ["force"])[0]).upper())]
    if not packets and row.get("packet_types"):
        first = _first_damage(typed.get("effects")) or {}
        declared = {str(kind).upper() for kind in first.get("damage_types") or []}
        allowed = {str(kind).upper() for kind in row["packet_types"]}
        if declared and declared.isdisjoint(allowed):
            return  # no qualifying object packet: do not draw an unused damage roll
    if not packets:  # nobody in the area rolled it (an empty yard, or every creature saved): the objects still take the damage
        first = _first_damage(typed.get("effects"))
        if first is None:
            return
        amount, kind = typed_executor.damage_roll(ctx, first)
        packets = [(int(amount), str(kind))]
    if row.get("packet_types"):
        allowed_types = {str(kind).upper() for kind in row["packet_types"]}
        packets = [(amount, kind) for amount, kind in packets if str(kind).upper() in allowed_types]
        if not packets:
            return
    first = _first_damage(typed.get("effects")) or {}
    sides = int((typed_executor._effect_dice(ctx, first) or {}).get("sides") or 0) if first else 0

    ctx.damage_cache["_object"] = struck[0]
    own = [one for one in walk_effects(typed.get("effects") or []) if one.get("against_objects") and eligible(ctx, one)]

    def dealt(tagged: Any) -> tuple[list[tuple[int, str]], int, list[dict[str, Any]]]:
        """This blast's packets, multiplier and upgrade rows for one thing it strikes; ``tagged`` answers for the words of the row."""
        each = [(int(amount), str(kind).upper()) for amount, kind in packets]
        if any(tagged(tag) for tag in row.get("maximize_for") or []):
            dice = typed_executor._effect_dice(ctx, first)
            each = [(int(dice["count"]) * int(dice["sides"]) + int(dice.get("modifier") or 0), each[0][1])]
        if row.get("extra_die") and sides >= 2 and (not row.get("extra_die_for") or any(tagged(tag) for tag in row["extra_die_for"])):
            extra = engine.roller.roll(DiceSpec(count=1, sides=sides, modifier=0), actor_id=actor.entity_id, reason=f"DAMAGE:{ctx.source}:object", critical=False)
            engine._record_roll(extra)
            each.append((int(extra.total), each[0][1]))
        for one in own:
            each[0] = (each[0][0] + typed_executor.damage_roll(ctx, one)[0], each[0][1])
        upgrades = _upgrades(ctx, lambda one: not one.get("needs_any") or any(tagged(tag) for tag in one["needs_any"]), asks=False)
        if upgrades:
            each[0] = (each[0][0] + _added(ctx, upgrades, DiceSpec(count=1, sides=max(2, sides), modifier=0)), each[0][1])
        more = not row.get("double_for") or any(tagged(tag) for tag in row["double_for"])
        double = 2 if row.get("double") and more or any(one.get("double") for one in upgrades) else 1
        for one in upgrades:
            if excluded := one.get("exclude_damage"):
                each = [(amount, kind) for amount, kind in each if kind not in excluded]
        return each, int(row.get("multiplier") or double) if more else double, upgrades

    for obj in struck:
        each, multiplier, upgrades = dealt(lambda tag: object_rules.has_tag(obj, tag))
        if obj.destroyed:
            continue  # an earlier section took the whole wall with it
        if row.get("shatters") and any(object_rules.has_tag(obj, tag) for tag in ("structure", "barrier", "temporary_barrier")):
            deal(engine, actor, obj, [(int(obj.current_hp), "UNTYPED")], ctx.source, ignore_threshold=True)
        else:
            result = deal(engine, actor, obj, each, ctx.source, ignore_threshold=any(one.get("ignore_threshold") is True for one in (row, *upgrades))
                          or row.get("ignore_threshold") == "by_cl" and _yields(ctx, obj),
                          reduce_threshold=row.get("reduce_threshold", 0), ignore_resistance=any(one.get("ignore_resistance") for one in (row, *upgrades)), multiplier=multiplier)
            _destroyed(ctx, obj, upgrades, result)


def _yields(ctx: Any, obj: Any) -> bool:
    """Whether a barrier's Damage Threshold gives way ("ignore_threshold": "by_cl"): that of an equal or higher Cultivation
    Level only on a Cultivation Check against its Save DC. An ordinary object has no level."""
    from .effect_endings import cultivation_dc
    from .on_hit_data import roll_aspect
    from .unmaking import cultivation_level

    maker = ctx.engine.state.actors.get(getattr(getattr(obj, "zone", None), "owner_id", None))
    if maker is None or cultivation_level(ctx.engine, maker) < int(ctx.numbers.get("cl") or 1):
        return True
    dc = cultivation_dc(ctx.engine, maker)
    return roll_aspect(ctx, "Cultivation Check", dc, foe=obj.zone).total >= dc


def technique_damage_row(effects):
    """First ordinary damage row in a technique's selected effect tree."""
    return _first_damage(effects)
