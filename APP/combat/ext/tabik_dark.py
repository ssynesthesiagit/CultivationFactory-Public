"""Shared area mechanics for owned zones: zone_made_now (the area a use just made), republish (re-publish a changed area
so a saved fight replays it as the same area), _recenter, movable (areas a character may move), the ``move_zone`` effect
and the ``skill_check`` effect, plus the DARKNESS_ROWS id set read by combat/ext/lighting.py.

The old Way of Darkness add-on is kept read-only in reference/addons/combat/ext/tabik_dark.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

from . import effect

DARKNESS = "DARK_BASE_DARKNESS"
# The typed rows that decide which look an area is drawn with. Pure Darkness is the deepest shade; the two that
# reach out and grab a creature (Snagging restrains it on a failed save, Clinging anchors the area to it) get the
# tentacles laid over whatever shade they are.
PURE_DARKNESS = "TAL_DARK_PURE_DARKNESS"
GRASPING_ROWS = frozenset({"TAL_DARK_SNAGGING_DARKNESS", "TAL_DARK_CLINGING_DARKNESS"})
DARKNESS_ROWS = frozenset({DARKNESS, PURE_DARKNESS}) | GRASPING_ROWS


# ------------------------------------------------------------------------------------------------ helpers
def zone_made_now(ctx: Any) -> Any:
    """The area this use of the ability just made."""
    made = [zone for zone in ctx.engine.state.zones.values()
            if zone.active and zone.owner_id == ctx.actor.entity_id and zone.source_definition_id == ctx.source]
    return max(made, key=lambda zone: zone.zone_id.rsplit(":", 1)[-1].zfill(12), default=None)


def republish(engine: Any, zone: Any, source: str) -> None:
    """A changed area is published again (a saved fight replays it as the same area)."""
    from .. import zones

    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
    zones.sync_inside(engine, source)


def _recenter(engine: Any, zone: Any, center: Any) -> None:
    from .. import zones

    zone.center = center
    zone.affected_cells = zones._cells(engine, center, {"size_ft": zone.trigger_profile.get("size_ft"), "shape": zone.trigger_profile.get("shape"),
                                                        "spreads": zone.trigger_profile.get("spreads"),
                                                        # A run of connected cubes keeps the shape it was made with when the
                                                        # area is moved: the direction is the one stored on the area, not
                                                        # one re-decided from wherever its owner now stands.
                                                        **({"blocks": int(zone.trigger_profile["blocks"]),
                                                            "blocks_along": zone.trigger_profile.get("blocks_along")}
                                                           if int(zone.trigger_profile.get("blocks") or 1) > 1 else {})})  # not through walls (docket)


def movable(engine: Any, actor: Any, name: str = "Darkness") -> list[Any]:
    from .. import zones

    return [zone for zone in zones.typed_zones(engine)
            if zone.owner_id == actor.entity_id and (zone.trigger_profile.get("name") or "") == name and not zone.trigger_profile.get("wall")
            and not zone.trigger_profile.get("anchor_id") and (zone.duration_rounds is not None or zone.concentration_link)]


@effect("move_zone")
def move_zone(ctx: Any, eff: dict[str, Any]) -> None:
    engine = ctx.engine
    aim = getattr(ctx.intent, "destination", None)
    name = str(eff.get("zone_name") or "Darkness")
    rows = movable(engine, ctx.actor, name)
    if aim is None or not rows:
        ctx.rider(f"No {name} of yours to move.")
        return
    zone = min(rows, key=lambda row: (engine.grid.distance_ft(row.center, aim), row.zone_id))
    if eff.get("choose_zone"):
        from .needle import CHOICE, ask, checkpoint_id

        eligible = sorted((row for row in rows if engine.grid.distance_ft(row.center, aim) <= int(eff.get("max_ft") or 30)),
                          key=lambda row: row.zone_id)
        selected = ask(engine, ctx.intent, checkpoint_id(engine, "ROLLING_BLACKOUT_AREA", ctx.actor.entity_id),
            ctx.actor, CHOICE + "rolling_blackout_area", [row.zone_id for row in eligible],
            labels={row.zone_id: f"{name} centered at ({row.center.x}, {row.center.y})" for row in eligible},
            preferred=[zone.zone_id], prompt=f"Rolling Blackout: {ctx.actor.display_name} moves Darkness; choose the area to move up to 30 feet")
        if not selected:
            return
        zone = engine.state.zones[selected[0]]
    if engine.grid.distance_ft(zone.center, aim) > int(eff.get("max_ft") or 30):
        ctx.rider(f"{name} moves at most {int(eff.get('max_ft') or 30)} feet.")
        return
    ctx.actor.turn_flags[f"moved_zone:{name}"] = True  # Smoke Veil: once during each turn
    _recenter(engine, zone, aim)
    republish(engine, zone, ctx.source)


@effect("skill_check")
def skill_check(ctx: Any, eff: dict[str, Any]) -> None:
    """The creature's ability check with a skill against the area maker's Cultivation Save DC (Shadow Slick: "a Dexterity
    (Acrobatics) check"); ``on_fail`` runs on it when it fails. Every actual
    check publishes its ability/skill in the native d20 scope, even without a
    tool, so finalized next-check riders can consume the roll they modify."""
    from dataclasses import replace
    from ..check_context import metadata_document
    ctx = replace(ctx, check_metadata=metadata_document(eff.get("metadata")))
    creature = ctx.actor if eff.get('applies_to') == 'self' else ctx.target
    if creature is None or not creature.active:
        return
    from .tabik_scoundrel import modifier, skill

    ability = str(eff.get("ability") or "DEX").upper()[:3]
    from ..ability_checks import ability_modifier

    fallback = ability_modifier(creature, ability,
        fallback=modifier(creature.dexterity_score) if ability == "DEX" else None)
    bonus = skill(ctx.engine, creature, str(eff.get("skill") or ""), fallback)
    dc = int(eff["dc"]) if "dc" in eff else int(ctx.numbers.get("save_dc") or 10)
    from ..typed_executor import check_modes
    from . import run

    # Preserve independent sources until all contextual benefits/penalties are
    # known; adding a mode after cancellation would lose that provenance.
    skill_name = str(eff.get("skill") or "") or None
    modes = check_modes(creature, ability, skill_name, engine=ctx.engine, against_creature=ctx.actor,
                        metadata=ctx.check_metadata)
    modes.update(m for m in run("skill_check_mode", ctx, creature, ability, skill_name)
                 if m in ("ADVANTAGE", "DISADVANTAGE"))
    mode = next(iter(modes)) if len(modes) == 1 else "NORMAL"

    # General, explicit inventory provenance. A skill label alone never names
    # an actual tool. Missing/uncarried references remain unknown and inert.
    from ..item_uses import tool_use
    reason = f"CHECK:{ctx.source}:{eff.get('skill')}"
    used_tool = tool_use(ctx.engine, creature, eff)
    scope = ctx.engine.d20_scope({'kind': 'check', 'actor_id': creature.entity_id,
            'target_id': creature.entity_id, 'source_id': ctx.source,
            'reason': reason, 'skill': skill_name, 'ability': ability, 'dc': dc,
            'used_tool': used_tool})
    with scope:
        roll = ctx.engine.roller.d20(modifier=bonus, actor_id=creature.entity_id, reason=reason,
                                     mode=mode)
    ctx.engine._record_roll(roll)
    from . import floored  # Complete Mandala Auspice (combat/ext/d20_floor.py)

    roll = floored(ctx.engine, creature, roll, dc)
    failed = roll.total < dc or False in run('check_success_allowed', ctx, creature,
        {'kind': 'check', 'ability': ability, 'skill': skill_name, 'metadata': ctx.check_metadata}, roll)
    ctx.engine._append_event("CHECK_ROLLED", ctx.source, actor_id=creature.entity_id, target_ids=(creature.entity_id,),
                             payload={"actor": roll.model_dump(mode="json"), "dc": dc, "success": not failed, "skill": eff.get("skill"),
                                      **({"check_metadata": ctx.check_metadata} if ctx.check_metadata else {})})
    if failed:
        from .. import typed_executor

        typed_executor.run_effects(ctx, [dict(row) for row in eff.get("on_fail") or []])
