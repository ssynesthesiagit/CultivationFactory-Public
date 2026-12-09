"""Destructible objects and structures: what one is, and what damage does to it (owner 2026-09-29, task O: "destructible
objects and structures per D&D 5.5e -- object AC/HP by material and size, damage thresholds, what they can't be affected by
-- placeable on the map, attackable, with the abilities whose text damages objects using them").

Pure rules, no engine: the tables are combat/rules/objects.json (2024 DMG object AC by material and hit points by size; its
"source" and "*_note" keys say where each number comes from), the owner's own numbers ride on the placement, and the order
damage is worked out in is the owner's (Body Refining R8: "Double damage applies once, after Resistance, Immunity, Damage
Threshold and other modifiers"; the Aspect Compendium's glossary: Damage Threshold is the 2024 meaning, immune to all damage
unless one instance of it is at least the threshold).

    one instance = every packet one attack or effect deals to the object, added up
    1  Damage Threshold     under it, the instance does nothing (an ability may reduce it or ignore it, for that instance only)
    2  Immunity             a packet of an immune kind (Poison and Psychic for every object) does nothing
    3  Resistance           half, rounded down; Vulnerability doubles
    4  "double damage"      once, however many abilities say so (a "one additional die" is rolled by the ability, before 1)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .read_queries import file_snapshot

RULES_PATH = Path(__file__).resolve().parent / "rules" / "objects.json"
_CACHE: dict[str, Any] = {}


def rules() -> dict[str, Any]:
    """combat/rules/objects.json: checked once per read_queries.file_snapshot_scope, else on every call."""
    return file_snapshot(("object_rules", RULES_PATH), _current_rules)


def _current_rules() -> dict[str, Any]:
    stamp = RULES_PATH.stat().st_mtime_ns
    if _CACHE.get("stamp") != stamp:
        _CACHE.update(stamp=stamp, data=json.loads(RULES_PATH.read_text(encoding="utf-8")))
    return _CACHE["data"]


def presets() -> dict[str, dict[str, Any]]:
    return rules()["presets"]


def simple_door_state(row: dict[str, Any]) -> dict[str, Any] | None:
    """Explicit interaction metadata shared by tabletop, objects and Thread.

    Only a door explicitly designated simple has an interaction state. All
    three flags must be whole integer 0/1; missing state is never unlocked.
    This describes the attached door, not permission to move it as a loose item.
    """
    keys = ("door_open", "door_locked", "door_jammed")
    if (row.get("kind") != "door" or row.get("interaction") != "simple_door"
            or any(type(row.get(k)) is not int or row[k] not in (0, 1) for k in keys)):
        return None
    return {"interaction": "simple_door", **{k: row[k] for k in keys}}


def _kinds(values: Any) -> tuple[str, ...]:
    return tuple(sorted({str(value).upper() for value in values or [] if str(value).strip()}))


def stats(row: dict[str, Any]) -> dict[str, Any]:
    """The numbers of one placed object. ``row`` is a map row: {"kind", "material", "size", "resilient", "ac", "hp", "threshold",
    "blocks", "unattended", "immune", "vulnerable", "resist", "name"}; anything it leaves out comes from its preset and the tables."""
    table = rules()
    preset = presets().get(str(row.get("kind") or ""), presets()["custom"])
    material = str(row.get("material") or preset["material"]).lower()
    size = str(row.get("size") or preset["size"]).lower()
    resilient = bool(preset.get("resilient", True) if row.get("resilient") is None else row.get("resilient"))
    ac = int(row["ac"]) if row.get("ac") else int(table["materials"].get(material, table["materials"]["wood"]))
    hp = int(row["hp"]) if row.get("hp") else int(table["sizes"].get(size, table["sizes"]["medium"])["resilient" if resilient else "fragile"])
    return {"kind": str(row.get("kind") or "custom"), "name": str(row.get("name") or preset["name"]), "material": material, "size": size,
            "resilient": resilient, "ac": ac, "hp": hp,
            "threshold": int(row["threshold"]) if row.get("threshold") else (int(preset["threshold"]) if preset.get("threshold") else None),
            "blocks": bool(preset.get("blocks") if row.get("blocks") is None else row.get("blocks")),
            "structure": bool(preset.get("structure")),
            "unattended": True if row.get("unattended") is None else bool(row.get("unattended")),
            "immune": _kinds([*table["immune"], *(row.get("immune") or [])]),
            "vulnerable": _kinds([*(preset.get("vulnerable") or []), *(row.get("vulnerable") or [])]),
            "resist": _kinds(row.get("resist")),
            "flammable": material in table["flammable"]}


def sight(kind: Any) -> dict[str, str]:
    """Sight shape and stroke kind of one placed object kind (owner 2026-10-23: "plus symbols should be default
    for most objects so you can see what the object is and it still blocks the sight").

    Every blocking object is seen through the shared centre plus: one horizontal and one vertical segment through
    the middle of each of its squares, so its art stays readable. A kind that really fills its square says
    ``"occluder": "cell"`` in combat/rules/objects.json (doors, gates, wall sections and the wall-like barriers) and
    keeps full-square sight. ``"sight": "door"`` marks the kinds that read as part of a wall line, so the table draws
    their rule stroke; everything else is scenery art. Display names are never read.
    """
    preset = presets().get(str(kind or ""), presets()["custom"])
    occluder = preset.get("occluder", "centerline")
    if occluder not in {"cell", "centerline"}:
        raise ValueError(f"Object sight shape must be cell or centerline: {kind}")
    return {"occluder": occluder, "sight_class": preset.get("sight", "object")}


def footprint(row: dict[str, Any]) -> str:
    """How much floor one placed object covers (objects.json "footprint_note"): "tiny", "small", "medium" or "large".
    A door, gate or window set in a wall fills its opening ("large"). Look and placement only; no rule reads it."""
    if row.get("mount_axis"):
        return "large"
    preset = presets().get(str(row.get("kind") or ""), presets()["custom"])
    size = str(row.get("size") or preset["size"]).lower()
    if preset.get("footprint") and size == preset["size"]:  # a placement that resizes the object resizes its footprint too
        size = preset["footprint"]
    return size if size in rules()["footprint_fill"] else "medium"


def fill(row: dict[str, Any]) -> int:
    return int(rules()["footprint_fill"][footprint(row)])


def square_problem(rows: list[dict[str, Any]]) -> str | None:
    """Why these objects cannot all stand in one 5-foot square, in plain words, or None when they fit."""
    capacity = int(rules()["square_capacity"])
    if len(rows) < 2 or sum(fill(row) for row in rows) <= capacity:
        return None
    counts: dict[str, int] = {}
    for row in rows:
        name = stats(row)["name"].lower()
        counts[name] = counts.get(name, 0) + 1
    names = [name if count == 1 else f"{count} {name if name.endswith('s') else name + 's'}" for name, count in counts.items()]
    listed = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]
    return (f"Too much in one 5-foot square ({listed}). A square holds up to 4 tiny objects, 2 small ones, 1 small and 2 tiny, "
            "or 1 medium or large object on its own. Move one to another square.")


def editor_defaults() -> dict[str, Any]:
    """Durability lookup for map previews, resolved by the table's own stats function.

    Keep resolution in Python: the client selects a preset and optional material,
    size and sturdiness entries, then applies placement HP/AC overrides.
    """
    return {
        "presets": {kind: {**{key: value for key, value in stats({"kind": kind}).items()
                              if key in ("hp", "ac", "size", "resilient", "threshold")},
                           "footprint": footprint({"kind": kind}), "sight": sight(kind),
                           "blocks": bool(preset.get("blocks")),
                           "name": preset["name"], "description": preset.get("description", ""), "group": preset.get("group", "decor")}
                    for kind, preset in presets().items()},
        "materials": {material: stats({"material": material})["ac"] for material in rules()["materials"]},
        "sizes": {size: {str(int(resilient)): stats({"size": size, "resilient": resilient})["hp"]
                         for resilient in (False, True)} for size in rules()["sizes"]},
        "groups": rules().get("groups", {}),
        "footprint_fill": dict(rules()["footprint_fill"]),
        "square_capacity": int(rules()["square_capacity"]),
    }


def label(obj: Any) -> str:
    """Its name on the table and in the log."""
    return str((getattr(obj, "component", None) or {}).get("name") or str(getattr(obj, "object_kind", "") or "Object").replace("_", " ").title())


def has_tag(obj: Any, tag: str) -> bool:
    """A word an ability's text names: "wooden", "stone", "structure", "unattended", "barrier", ...."""
    component = getattr(obj, "component", None) or {}
    tag = tag.lower()
    if tag == "unattended":
        return bool(obj.unattended)
    if tag == "wooden":
        return component.get("material") == "wood"
    if tag == "structure":
        return bool(component.get("structure"))
    if tag == "flammable":
        return bool(obj.flammable)
    if tag == "fragile":  # Explicit map classification takes precedence over the brittle-material fallback.
        if isinstance(component.get("fragile"), bool):
            return component["fragile"]
        return component.get("material") in ("glass", "crystal", "ice")
    if isinstance(component.get(tag), bool):
        return component[tag]
    return component.get("material") == tag or component.get("kind") == tag or getattr(obj, "object_kind", None) == tag


def work_out(packets: list[tuple[int, str]], obj: Any, *, ignore_threshold: bool = False, reduce_threshold: int = 0,
             ignore_resistance: bool = False, multiplier: int = 1, ignore_resistance_types: tuple[str, ...] = (),
             extra_resist_types: tuple[str, ...] = (), extra_vulnerable_types: tuple[str, ...] = ()) -> dict[str, Any]:
    """What one instance of damage (its packets, ``(amount, TYPE)``) does to the object, in the order above. Returns
    {"total": hit points lost, "notes": plain-word reasons, "packets": [(amount taken, TYPE)]}.

    ``extra_resist_types`` is the general seam for a Resistance that is not the object's own material
    (combat/ext/objects.deal collects it from the ``object_damage_defenses`` plug-in hook, e.g. Stand Against the
    Calamity's "structures inside gain Resistance to all damage"). Those types share this function's ordinary
    resistance: the same halving, the same rounding down, the same plain-word note, and the same suppression by
    ``ignore_resistance`` / ``ignore_resistance_types``. No plug-in special case lives here."""
    # Projected Vulnerability shares native doubling, after threshold/immunity,
    # and never modifies the object material or persisted component.
    component = getattr(obj, "component", None) or {}
    notes: list[str] = []
    instance = sum(max(0, int(amount)) for amount, _kind in packets)
    threshold = getattr(obj, "damage_threshold", None)
    if threshold and not ignore_threshold:
        effective = max(0, int(threshold) - max(0, int(reduce_threshold)))
        if effective != int(threshold):
            notes.append(f"Damage Threshold {threshold} cut to {effective} for this attack")
        if instance < effective:
            return {"total": 0, "packets": [], "notes": [*notes, f"{instance} damage is under its Damage Threshold of {effective}: no effect"]}
    elif threshold and ignore_threshold:
        notes.append(f"ignored its Damage Threshold of {threshold}")
    immune, vulnerable = set(getattr(obj, "damage_immunities", ()) or ()), {str(kind).upper() for kind in component.get("vulnerable") or []}
    vulnerable |= {str(kind).upper() for kind in extra_vulnerable_types}
    resist = {str(kind).upper() for kind in component.get("resist") or []} | {str(kind).upper() for kind in extra_resist_types or ()}
    taken: list[tuple[int, str]] = []
    for amount, kind in packets:
        kind = str(kind).upper()
        amount = max(0, int(amount))
        if kind in immune:
            if amount:
                notes.append(f"immune to {kind.lower()} damage")
            continue
        if kind in resist and not ignore_resistance and kind not in ignore_resistance_types:
            amount //= 2
            notes.append(f"resists {kind.lower()} damage")
        if kind in vulnerable:
            amount *= 2
            notes.append(f"vulnerable to {kind.lower()} damage")
        taken.append((amount, kind))
    if multiplier > 1 and any(amount for amount, _kind in taken):
        taken = [(amount * multiplier, kind) for amount, kind in taken]
        notes.append("double damage" if multiplier == 2 else f"x{multiplier} damage")
    return {"total": sum(amount for amount, _kind in taken), "packets": taken, "notes": notes}


def creation_bonus(ctx, kind):
    return 0


# ---- folded from combat/ext/object_subjects.py (ENGINEIN4B): Native spiritual object profiles and source-clocked object relationships. ----
import copy
from types import SimpleNamespace


KEY = "source_relationships"


def validate_profile(value):
    if not isinstance(value, dict) or set(value) - {"external_anchor", "cultivation_asset", "internal_anchor", "affectable", "saving_throws", "known_to"}:
        raise ValueError("Invalid explicit spiritual object profile")
    for key, val in value.items():
        if key == "known_to":
            if not isinstance(val, list) or any(not isinstance(v, str) for v in val):
                raise ValueError("Spiritual object knowledge must list actor ids")
            continue
        if key == "saving_throws":
            if not isinstance(val, dict) or any(k not in {"STR", "DEX", "CON", "INT", "WIS", "CHA"} or type(v) is not int for k, v in val.items()):
                raise ValueError("Object saving throws require explicit integer modifiers")
        elif type(val) is not int or val not in (0, 1):
            raise ValueError("Spiritual object profile flags must be 0 or 1")
    return copy.deepcopy(value)


def known_to(obj, actor):
    """Explicit anchor knowledge or an openly manifested native spirit asset."""
    return (obj.owner_id == actor.entity_id or obj.object_kind == "SPIRIT_ASSET"
            or actor.entity_id in (obj.component.get("spiritual_profile") or {}).get("known_to", []))


def eligible(obj):
    profile = obj.component.get("spiritual_profile") or {}
    return not obj.destroyed and not profile.get("internal_anchor") and (
        obj.object_kind == "SPIRIT_ASSET" and bool(obj.component.get("spirit_asset"))
        or profile.get("affectable") == 1 and (profile.get("external_anchor") == 1 or profile.get("cultivation_asset") == 1))


def geometry(engine, obj):
    """Read-only body geometry for existing body-aware ray/route enumerators.

    A map object's sealed ``width_cells``/``length_cells``/``rotation`` describe
    the body a targeting consumer already sees (``objects.rectangular_footprint``);
    the movement proxy uses that same footprint, so a route or destination is
    validated against the real rectangle and cannot squeeze through an undersized
    gap or leave its far edge off the battlefield. Objects without explicit
    dimensions keep the native size-category volume.
    """
    from .footprints import native_actor_footprint
    from .dynamic_size import category_name
    from .ext.objects import rectangular_footprint
    size = category_name(obj.component.get("size"))
    footprint = rectangular_footprint(obj)
    if footprint is None:
        footprint = native_actor_footprint(obj.object_id, size)
    engine.actor_footprints[obj.object_id] = footprint
    conditions = {str(r["created_sequence"]): SimpleNamespace(condition_id=r["data"]["condition_id"],
        source_actor_id=r["source_actor_id"], source_definition_id=r["data"]["source_record_id"],
        data={"native_source_record": r["data"]}) for r in records(obj, "source_protection")}
    return SimpleNamespace(entity_id=obj.object_id, position=obj.position, active=not obj.destroyed,
        display_name=obj.component.get("name") or "spiritual object", transformed_size_category=None,
        size_category=size, conditions=conditions, team_id="team:object")


def records(obj, kind=None, owner=None):
    return [r for r in obj.component.get(KEY, []) if (kind is None or r["kind"] == kind)
            and (owner is None or r["source_actor_id"] == owner)]


def put(engine, obj, owner, kind, data, source, *, boundary="scene"):
    if boundary not in {"scene", "start", "end"}:
        raise ValueError("Unknown object relationship expiry boundary")
    obj = engine.state.objects[obj.object_id]
    identity = str(data.get("id") or kind)
    rows = [r for r in records(obj) if (r["kind"], r["source_actor_id"], r.get("identity", r["kind"])) != (kind, owner.entity_id, identity)]
    rows.append({"kind": kind, "source_actor_id": owner.entity_id, "source_definition_id": source,
        "source_cl": int(data.get("source_cl") or 0), "created_sequence": int(engine.state.event_sequence + 1),
        "identity": identity, "boundary": boundary, "due_turn": int(owner.turns_started) + 1, "data": copy.deepcopy(data)})
    engine._update_object(obj.model_copy(update={"component": {**obj.component, KEY: rows}}), source, owner.entity_id)




def save(ctx, obj, ability):
    """Return failed/succeeded using assigned object saves, else automatic fail."""
    saves = (obj.component.get("spiritual_profile") or {}).get("saving_throws") or {}
    if ability.upper() not in saves:
        ctx.engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id,
            target_ids=(obj.object_id,), payload={"log": f"{obj.component.get('name') or 'The spiritual object'} has no assigned {ability.title()} score and fails its saving throw."})
        return True
    dc = int(ctx.numbers["save_dc"])
    roll = ctx.engine.roller.d20(actor_id=obj.object_id, modifier=saves[ability.upper()], reason=f"SAVE:{ctx.source}:{ability.upper()}")
    ctx.engine._record_roll(roll)
    ctx.engine._append_event("SAVE_ROLLED", ctx.source, actor_id=obj.object_id, target_ids=(obj.object_id,),
        payload={**roll.model_dump(mode="json"), "dc": dc, "success": roll.total >= dc})
    return roll.total < dc




def movement_grid(engine, obj):
    """Omit only this object's own blocking overlay for its path query."""
    from .zones import query_grid
    return query_grid(engine, excluded_zone_ids=(f"zone:{obj.object_id}",)) if obj.component.get("blocks") else engine.grid


def relationship_status(engine, obj, row):
    if obj.destroyed:
        return "SUBJECT_UNAVAILABLE"
    from .ext.source_records import contact_allowed, effective_level
    from .targeting import line_of_effect
    source = engine.state.actors.get(row["source_actor_id"])
    if source is None or effective_level(engine, source) < int(row["data"].get("minimum_source_cl") or 1):
        return "FEATURE_UNAVAILABLE"
    proxy = geometry(engine, obj)
    from copy import copy
    view = copy(engine)
    view.grid = movement_grid(engine, obj)
    if not line_of_effect(view, source, target=proxy):
        return "NO_LINE_OF_EFFECT"
    return "ACTIVE" if contact_allowed(engine, source, proxy, effective_level(engine, source)) else "CONTACT_DENIED"


def refresh_relationships(engine):
    for obj in list(engine.state.objects.values()):
        rows = copy.deepcopy(records(obj))
        changed = False
        for row in rows:
            if row["kind"] == "handspan_subject":
                status = relationship_status(engine, obj, row)
                if row["data"].get("contact_status") != status:
                    row["data"]["contact_status"] = status
                    changed = True
        if changed:
            engine._update_object(obj.model_copy(update={"component": {**obj.component, KEY: rows}}), "system:object_contact", None)


def relationship_events(engine, event_type, kwargs):
    if event_type in {"OBJECT_UPDATED", "MOVEMENT_COMMITTED", "CONDITION_APPLIED", "CONDITION_REMOVED", "CONDITION_DATA_UPDATED"}:
        refresh_relationships(engine)


def movement_held(obj):
    """A native asset's source movement is unavailable while a speed-zero hold lasts."""
    return bool(records(obj, "speed_zero"))


def expression_active(obj, identity, source_actor=None):
    """A source's exact named permission; independent expressions stay active."""
    suppressed = {r["data"]["expression_sequence"] for r in records(obj, "expression_suppression")}
    return any(r["identity"] == identity and (source_actor is None or r["source_actor_id"] == source_actor)
               and r["created_sequence"] not in suppressed for r in records(obj, "contact_expression"))


def expression_permission(engine, actor, candidate, action):
    rows = source_effects(action)
    # This primitive has an object consumer only. Source protections alone
    # still support creatures through their ordinary typed effect handler.
    if any(row["type"] == "object_source_expression" for row in rows):
        targets = getattr(candidate, "target_ids", ())
        if not targets or any(target not in engine.state.objects for target in targets):
            return False
    required = (getattr(action, "parameters", None) or {}).get("requires_object_expression")
    if not required:
        return None
    obj = engine.state.objects.get(required["object_id"])
    return None if obj is not None and expression_active(obj, required["expression_id"], required["source_actor_id"]) else False


def produce_expression(ctx, obj, row):
    """Source-authored native object expression, consumed by exact action gates.

    The descriptor names its category/authority and visibility explicitly. It
    grants no generic control or movement; its original source's native actions
    opt into requires_object_expression for that one permission.
    """
    from .ext.source_records import EXPRESSIONS
    if row["category"] not in EXPRESSIONS or type(row["ordinary"]) is not int or row["ordinary"] not in (0, 1):
        raise ValueError("Object expression needs explicit category and ordinary authority")
    if not all(isinstance(row.get(k), str) and row[k].strip() for k in ("id", "name")):
        raise ValueError("Object expression must name its exact permission")
    known = row.get("known_to", [])
    if not isinstance(known, list) or any(not isinstance(v, str) for v in known):
        raise ValueError("Object expression knowledge must list actor ids")
    put(ctx.engine, obj, ctx.actor, "contact_expression", {"id": row["id"], "name": row["name"],
        "category": row["category"], "ordinary": row["ordinary"], "known_to": list(known),
        "source_cl": int(ctx.numbers["cl"]), "save_dc": int(ctx.numbers["save_dc"])}, ctx.source,
        boundary=row.get("boundary", "scene"))


def produce_protection(ctx, obj, row):
    from .ext.source_records import validate, effective_level, EXPRESSIONS
    from .ext.spirit_traditions import feature_of
    source = feature_of(ctx.action)
    data = {"id": row["condition_id"], "condition_id": row["condition_id"], "name": row["name"],
        "category": row["category"], "scope": row["scope"], "ordinary": row["ordinary"],
        "source_record_id": source, "source_cl": effective_level(ctx.engine, ctx.actor)}
    validate(data, {source})
    if data["category"] in EXPRESSIONS:
        raise ValueError("Use object_source_expression for a named expression")
    kind = (row.get("duration") or {}).get("kind", "scene")
    boundaries = {"scene": "scene", "until_start_of_your_next_turn": "start", "until_end_of_your_next_turn": "end"}
    if kind not in boundaries:
        raise ValueError("Object source protections need an explicit source-turn or scene duration")
    put(ctx.engine, obj, ctx.actor, "source_protection", data, ctx.source, boundary=boundaries[kind])


def source_effects(action):
    """Pure object-expression/protection packets supported by this consumer."""
    rows = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("effects") or []
    return rows if rows and all(r.get("type") == "object_source_expression" or
        r.get("type") == "source_protection" and r.get("applies_to") == "target" for r in rows) else []


def expression_targets(engine, actor, action):
    if source_effects(action):
        return [obj.object_id for obj in engine.state.objects.values() if eligible(obj) and known_to(obj, actor)]
    return None


def expression_action(engine, actor, action, obj, candidate, intent):
    rows = source_effects(action)
    if not rows:
        return None
    from .ext.spirit_traditions import context
    ctx = context(engine, actor, action, [], intent=intent)
    from .typed_executor import activation_reactions
    from .ext.objects import _technique_start_refused

    if _technique_start_refused(engine, actor, action) or not activation_reactions(ctx):
        return True
    for row in rows:
        (produce_expression if row["type"] == "object_source_expression" else produce_protection)(ctx, obj, row)
    from .typed_executor import _technique_used

    _technique_used(ctx)
    return True


def expire(engine, actor=None, boundary="scene", *, nominal=False):
    from .ext.effect_durations import custom_turn_due
    for obj in list(engine.state.objects.values()):
        rows = [r for r in records(obj) if not (r["boundary"] == boundary
            and (actor is None or r["source_actor_id"] == actor.entity_id
                 and custom_turn_due(actor, r["due_turn"], actor.turn_flags,
                     f"object:{obj.object_id}:{r['created_sequence']}", nominal=nominal)))]
        if len(rows) != len(records(obj)):
            engine._update_object(obj.model_copy(update={"component": {**obj.component, KEY: rows}}), "system:object_relationships", getattr(actor, "entity_id", None))


def start_expiry(engine, actor):
    expire(engine, actor, "start")


def end_expiry(engine, actor, *, nominal=False):
    expire(engine, actor, "end")


def nominal_expiry(engine, actor, checkpoint):
    expire(engine, actor, "start" if checkpoint == "START_OF_TURN" else "end", nominal=True)


def scene_expiry(engine):
    expire(engine)


# ---- folded from combat/ext/piercing_areas.py (ENGINEIN4B): Ordered line damage: destroyed obstructions open the same activation's path. ----
def piercing_area(ctx, row):
    from copy import deepcopy
    from . import typed_executor as te
    from .object_geometry import target_cells
    from .space import position
    from .target_knowledge import can_see
    from .ext.objects import deal, area_reaches
    from .ext.needle import ask, checkpoint_id

    engine, actor = ctx.engine, ctx.actor
    from .action_geometry import point
    origin = point(engine, actor) if row.get('scoped_origin') is True else actor.position
    aim = ctx.damage_cache.get('_checkpoint_aim') or ctx.destination
    if aim is None or aim == origin:
        return
    area = ctx.typed.get('area') or {}
    if area.get('shape') != 'line':
        raise ValueError('piercing_area requires a line')
    save = deepcopy(row['effects'][0])
    damage = next(e for e in save['on_fail'] if e['type'] == 'damage')
    known = [t for t in ctx.targets if t.team_id != actor.team_id and can_see(engine, actor, t)]
    kinds = [str(k).upper() for k in damage.get('damage_types') or []]
    if len(kinds) > 1:
        # Only perceived recipients inform the automatic preference. The line
        # can later damage a hidden creature without disclosing its defenses
        # to the choice made before the shot.
        from .typed_reactions import damage_factor
        preferred = max(kinds, key=lambda k: (sum(damage_factor(engine,t,k,ctx.source,actor.entity_id) for t in known), -kinds.index(k)))
        choice = ask(engine, ctx.intent, checkpoint_id(engine, 'piercing_area_type', actor.entity_id), actor,
            'choice:needle.piercing_area_type', kinds, preferred=[preferred],
            labels={k:k.title() for k in kinds}, name=ctx.action.display_name,
            prompt=f'{ctx.action.display_name}: choose the damage type for this shot.')
        selected = choice[0] if choice else preferred
        for e in save['on_fail'] + save['on_success']:
            if e.get('damage_types'):
                e['damage_types'] = [selected]
    ctx.damage_cache['_area_targets'] = known
    # "spreads" here asks only for the mathematical shape, never for around-
    # corner propagation. Each recipient's current line of effect is tested
    # below, after the nearer objects have actually taken damage.
    shape = {**area, 'spreads': True}
    entries = []
    for creature in engine.state.actors.values():
        if creature.active and (row.get('all_creatures') is True or creature.team_id != actor.team_id):
            cells = [position(p) for p in engine._actor_volume(creature) if te.in_area(engine, origin, aim, position(p), shape)]
            if cells:
                entries.append((min(engine.grid.distance_ft(origin, p) for p in cells), 1, creature.entity_id, creature))
    for obj in engine.state.objects.values():
        if not obj.destroyed and obj.current_hp is not None and obj.ac is not None:
            cells = [p for p in target_cells(engine, obj) if te.in_area(engine, origin, aim, p, shape)]
            if cells:
                entries.append((min(engine.grid.distance_ft(origin, p) for p in cells), 0, obj.object_id, obj))
    ctx.damage_cache['_ordered_objects'] = True
    for _, kind, _, target in sorted(entries, key=lambda e: e[:3]):
        if kind == 0:
            if not area_reaches(engine, origin, aim, target, area):
                continue
            amount, damage_type = te._damage_roll(ctx, damage)
            deal(engine, actor, target, [(amount, damage_type)], ctx.source,
                 multiplier=int(row.get('object_multiplier') or 1))
        elif target.active and any(te.in_area(engine, origin, aim, position(p), area) for p in engine._actor_volume(target)):
            # A singleton Context bounds recipient selection, not save scope.
            # Keep the row's explicit area recipient: defenses must see the
            # selecting area save even while delivery proceeds nearest first.
            sub = te.Context(engine, actor, ctx.action, ctx.intent, ctx.typed, [target], target, ctx.damage_cache)
            te.run_effects(sub, [save])
