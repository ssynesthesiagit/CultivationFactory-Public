"""Wind pushes that stop on their printed obstacles, and the Storm Without Direction winds.

Rules text (owner's Aspect Compendium, "Way of Air", authority/typed_mechanics/rules_text.json):

  Gale Push / Pressure Break  "If the target collides with a solid obstacle during this movement, it falls
                      Prone" / "If it collides with a solid obstacle or another creature, it falls Prone" ->
                      effect "air_push" runs its nested push row; when the push stops short against an
                      obstacle (or, for Pressure Break, another creature) the creature falls Prone.
  Storm Without Direction, No Straight Line  "Ranged attacks passing through the area have Disadvantage" ->
                      before_attack: a ranged attack whose line crosses the storm area (into it, out of it,
                      or through it) has Disadvantage.
  Storm Without Direction, No Steady Foot  "Hostile creatures that move more than half their Speed must
                      succeed on a Dexterity saving throw or fall Prone at the end of that movement." ->
                      event: when a hostile creature's own movement this turn inside the area passes half its
                      Speed, it makes the Dexterity save against the area's DC (once a turn); a failure
                      knocks it Prone.

The typed rows carry the markers: air_push (with prone_on_collision "obstacle" or "obstacle_or_creature"),
air_ranged, and air_steady_foot on the zone rows. Each handler returns early unless the row or area is its
own, so creatures and fights without these rows are untouched.
"""

from __future__ import annotations

from typing import Any

AIR = "tianxia.sphere.air"
STEADY_USED = "air_steady_foot_checked"
COLLISION_KEY = "_air_collision_prone"


def _is_air_zone(zone: Any) -> bool:
    from .. import zone_sources

    return str((zone_sources.of(zone) or {}).get("sphere_id") or "") == AIR


def _zone_rows(engine: Any, zone: Any) -> list[dict[str, Any]]:
    action = getattr(engine, "action_catalog", {}).get(zone.source_definition_id)
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else {}
    return [row for row in typed.get("effects") or () if isinstance(row, dict)]


def _zone_rule(engine: Any, zone: Any, marker: str) -> dict[str, Any] | None:
    return next((dict(row[marker]) for row in _zone_rows(engine, zone)
                 if row.get("type") == "zone" and isinstance(row.get(marker), dict)), None)


def _note(engine: Any, source: str, actor: Any, text: str, targets: Any = ()) -> None:
    from .placed import note

    note(engine, source, actor, text, targets)


# ------------------------------------------------------------------------------------------------ pushes

def air_push(ctx: Any, row: dict[str, Any]) -> None:
    """Gale Push / Pressure Break: run the nested push, remembering its collision rule for this push only."""
    from ..typed_executor import block_forced_movement

    previous = ctx.damage_cache.get(COLLISION_KEY)
    ctx.damage_cache[COLLISION_KEY] = str(row.get("prone_on_collision") or "")
    try:
        for push in row.get("effects") or ():
            if isinstance(push, dict) and push.get("type") == "forced_movement":
                block_forced_movement(ctx, dict(push))
    finally:
        ctx.damage_cache[COLLISION_KEY] = previous


def on_forced_collision(ctx: Any, target: Any, blocked_at: Any, remaining_ft: int) -> None:
    """The push stopped short: Gale Push falls Prone on a solid obstacle, Pressure Break also on a creature."""
    rule = str((getattr(ctx, "damage_cache", None) or {}).get(COLLISION_KEY) or "")
    if not rule or not target.active:
        return
    from .rider_support import occupant

    creature = occupant(ctx.engine, blocked_at)
    if creature is not None and rule != "obstacle_or_creature":
        return
    from dataclasses import replace

    from ..typed_executor import run_effects

    run_effects(replace(ctx, target=target, targets=[target]),
                [{"type": "condition", "condition": "prone", "applies_to": "target", "duration": "instant",
                  "evidence": "it collides with a solid obstacle" + (" or another creature" if creature is not None else "") + " and falls Prone"}])
    _note(ctx.engine, ctx.source, ctx.actor, f"{target.display_name} slams into {'another creature' if creature is not None else 'an obstacle'} "
                                             f"and falls Prone.", (target.entity_id,))


# ------------------------------------------------------------------------------------------------ No Straight Line

def _crosses(engine: Any, zone: Any, attacker: Any, target: Any, rule: dict[str, Any]) -> bool:
    from ..spatial_areas import zone_contains

    if zone.trigger_profile.get("height_ft") is not None:
        # A sealed volume is asked about its height, not its painted ground cells.
        if rule.get("into") and zone_contains(engine, target, zone):
            return True
        if rule.get("out") and zone_contains(engine, attacker, zone):
            return True
    elif rule.get("into") and engine._footprint_intersects(target, zone.affected_cells):
        return True
    elif rule.get("out") and engine._footprint_intersects(attacker, zone.affected_cells):
        return True
    if not rule.get("through", True):
        return False
    cells = {(cell.x, cell.y) for cell in zone.affected_cells}
    ray = engine.grid.ray_cells(attacker.position, target.position)
    through = {cell if isinstance(cell, tuple) else (cell.x, cell.y) for cell in ray[1:]}
    return bool(through & cells)


def _matches(kind: str | None, wanted: str) -> bool:
    return kind is not None and (wanted == "ranged" or (wanted == "ranged_weapon" and kind in ("tiny", "thrown")) or (wanted == "tiny" and kind == "tiny"))


def _attack_kind(engine: Any, attacker: Any, context: dict[str, Any]) -> str | None:
    """The attack's kind for a wind rule: "tiny" (Ammunition), "thrown", "ranged", or None (melee)."""
    context = context or {}
    source = str(context.get("source_id") or "")
    action = getattr(engine, "action_catalog", {}).get(source) or context.get("action")
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else (context.get("typed") or {})
    reach = int(context.get("range_ft") or getattr(action, "range_ft", 0) or 0)
    if reach <= 5 and not context.get("ranged"):
        return None
    properties = str((typed.get("weapon") or {}).get("properties") or "").lower()
    kind = str((context.get("effect") or {}).get("attack_kind") or "")
    if "ammunition" in properties:
        return "tiny"
    if "thrown" in properties and kind in ("weapon", ""):
        return "thrown"
    return "ranged"


def storm_line_mode(engine: Any, attacker: Any, defender: Any, intent: Any, context: dict[str, Any]) -> dict[str, Any] | None:
    """No Straight Line: a ranged attack whose line crosses an Air storm area has Disadvantage."""
    from .. import zones

    kind = None
    for zone in zones.typed_zones(engine):
        if not zone.active or not _is_air_zone(zone):
            continue
        rule = _zone_rule(engine, zone, "air_ranged")
        if not rule:
            continue
        kind = kind if kind is not None else _attack_kind(engine, attacker, context) or ""
        if not _matches(kind or None, str(rule.get("kind") or "ranged")) or not _crosses(engine, zone, attacker, defender, rule):
            continue
        owner = engine.state.actors.get(zone.owner_id)
        name = str(zone.trigger_profile.get("name") or "Air Current")
        _note(engine, zone.source_definition_id, owner or attacker,
              f"{name}: the wind turns {attacker.display_name}'s projectile -- Disadvantage on the attack against {defender.display_name}.",
              (attacker.entity_id, defender.entity_id))
        return {"mode": "DISADVANTAGE", "source_id": zone.source_definition_id, "label": name}
    return None


# ------------------------------------------------------------------------------------------------ No Steady Foot

def _steady_zones(engine: Any, mover: Any, path: list[dict[str, int]]) -> list[Any]:
    from .. import zones
    from ..gate2_runtime_models import Position

    out = []
    for zone in zones.typed_zones(engine):
        if not zone.active or not _is_air_zone(zone) or not any(
                engine._footprint_intersects(mover.model_copy(update={"position": Position(**cell)}), zone.affected_cells)
                for cell in path):
            continue
        owner = engine.state.actors.get(zone.owner_id)
        if owner is not None and owner.team_id != mover.team_id and any(
                isinstance(row, dict) and row.get("type") == "zone" and row.get("air_steady_foot")
                for row in _zone_rows(engine, zone)):
            out.append(zone)
    return out


def no_steady_foot(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """A hostile creature that rushes through the storm past half its Speed keeps its feet or falls Prone."""
    if event_type != "MOVEMENT_COMMITTED":
        return
    payload = kwargs.get("payload") or {}
    mover = engine.state.actors.get(kwargs.get("actor_id") or "")
    if mover is None or not mover.active or payload.get("forced") or payload.get("teleport") or mover.turn_flags.get(STEADY_USED):
        return
    if engine.state.current_actor_id != mover.entity_id:
        return
    zones_here = _steady_zones(engine, mover, payload.get("path") or [])
    if not zones_here:
        return
    from .movement_clock import willing_feet

    starts = [event.sequence for event in engine.events if event.event_type == "TURN_STARTED" and event.actor_id == mover.entity_id]
    since = starts[-1] if starts else 0
    moved = sum(willing_feet(engine, event.payload or {}) for event in engine.events
                if event.sequence >= since and event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == mover.entity_id
                and not (event.payload or {}).get("forced") and not (event.payload or {}).get("teleport"))
    if moved * 2 <= int(engine._effective_speed(mover) or 0):
        return
    mover.turn_flags[STEADY_USED] = True
    zone = zones_here[0]
    owner = engine.state.actors.get(zone.owner_id)
    action = engine.action_catalog.get(zone.source_definition_id)
    from .. import typed_executor

    numbers = dict(((getattr(action, "parameters", None) or {}).get("typed") or {}).get("numbers") or {})
    profile = zone.trigger_profile.get("source_profile") or {}
    if not numbers.get("save_dc") and profile.get("save_dc"):
        # The area sealed the caster's save DC when it was made; the printed save uses it even if the
        # action catalog no longer resolves this zone's source (a reloaded or portable fight).
        numbers["save_dc"] = int(profile["save_dc"])
    typed = {"effects": [], "numbers": numbers, "weapon": None,
             "duration": {"kind": "instant"}, "riders": [], "source": zone.source_definition_id}
    _note(engine, zone.source_definition_id, owner, f"No Steady Foot: {mover.display_name} rushes through the storm and must keep its feet.",
          (mover.entity_id,))
    ctx = typed_executor.Context(engine, owner, action, getattr(engine, "_active_intent", None), typed,
                                 [mover], mover, {})
    typed_executor.run_effects(ctx, [{"type": "save", "ability": "dex", "applies_to": "target",
                                      "on_fail": [{"type": "condition", "condition": "prone", "applies_to": "target", "duration": "instant",
                                                   "evidence": "falls Prone at the end of that movement"}], "on_success": [],
                                      "evidence": "Hostile creatures that move more than half their Speed must succeed on a Dexterity saving throw or fall Prone at the end of that movement."}])


def steady_foot_turn_ended(engine: Any, actor: Any) -> None:
    """One check per turn: the movement flag clears when the mover's turn ends."""
    actor.turn_flags.pop(STEADY_USED, None)
