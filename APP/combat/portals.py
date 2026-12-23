"""Linked portals: one area with two mouths, and whoever stops in one comes out of the other.

``{"type": "open_far_end", "range_ft": 120}`` runs beside a zone row and gives that area its second mouth, the same shape,
on a square the user picks: in sight within the range, or with ``"behind_wall": true`` out of sight within it (the other
side of a door). ``{"type": "through_portal"}`` is the area's own "enter" trigger. Both mouths are one zone, so one trigger
a turn, its duration, Concentration and removal are the zone's own.
"""
from __future__ import annotations

from typing import Any


def _mouths(zone: Any) -> tuple[list[Any], list[Any]]:
    far = {tuple(cell) for cell in zone.trigger_profile.get("far_end") or ()}
    cells = zone.affected_cells
    return [c for c in cells if (c.x, c.y, c.z) not in far], [c for c in cells if (c.x, c.y, c.z) in far]


def open_far_end(ctx: Any, row: dict[str, Any]) -> None:
    from . import zones
    from .needle import CHOICE, ask, cell_id, checkpoint_id, position_of

    engine, actor = ctx.engine, ctx.actor
    zone = max((row for row in zones.typed_zones(engine) if row.owner_id == actor.entity_id and row.source_definition_id == ctx.source),
               key=lambda row: int(row.zone_id.rsplit(":", 1)[1]))
    near = {(c.x, c.y, c.z) for c in zone.affected_cells}

    def shifted(aim: Any) -> list[Any]:
        return [aim.model_copy(update={"x": c.x + aim.x - zone.center.x, "y": c.y + aim.y - zone.center.y, "z": c.z + aim.z - zone.center.z})
                for c in zone.affected_cells]

    start = zone.center if row.get("behind_wall") else actor.position
    reach = int(row["range_ft"]) // engine.grid.square_size_ft
    taken = engine._occupied_volumes_except(actor.entity_id)
    spots = []
    for x in range(max(0, start.x - reach), min(engine.grid.width, start.x + reach + 1)):
        for y in range(max(0, start.y - reach), min(engine.grid.height, start.y + reach + 1)):
            aim = zone.center.model_copy(update={"x": x, "y": y})
            cells = shifted(aim)
            if (all(engine.grid.volume_legal(c, occupied_cells=taken) and (c.x, c.y, c.z) not in near for c in cells)
                    and engine._line_of_sight_actor_to_cell(actor, aim) != bool(row.get("behind_wall"))):
                spots.append(aim)
    if not spots:
        ctx.rider(f"{ctx.action.display_name}: there is no place for the far opening.")
        return
    foes = [a.position for a in engine.state.actors.values() if a.active and a.team_id != actor.team_id] or [actor.position]
    spots.sort(key=lambda cell: min(engine.grid.distance_ft(cell, foe) for foe in foes))
    chosen = ask(engine, ctx.intent, checkpoint_id(engine, "far_end", actor.entity_id), actor, CHOICE + "teleport_destination",
                 [cell_id(cell) for cell in spots], preferred=[cell_id(spots[0])], required=True, name=ctx.action.display_name,
                 prompt=f"{ctx.action.display_name}: choose where the other opening stands.")
    far = shifted(position_of(chosen[0]))
    zone.affected_cells = (*zone.affected_cells, *far)
    zone.trigger_profile["far_end"] = [[c.x, c.y, c.z] for c in far]
    engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=actor.entity_id,
                         payload={"zone_id": zone.zone_id, "zone_after": zone.model_dump(mode="json"), "history_hidden": 1})


def through(ctx: Any, row: dict[str, Any]) -> None:
    """The creature standing in one mouth comes out at the nearest free square of the other, or beside it."""
    from .typed_executor import teleport_subject

    engine, mover = ctx.engine, ctx.target
    zone = ctx.damage_cache["_delayed_zone"]
    near, far = _mouths(zone)
    here = (mover.position.x, mover.position.y, mover.position.z)
    exits = far if here in {(c.x, c.y, c.z) for c in near} else near if here in {(c.x, c.y, c.z) for c in far} else []
    if not exits:
        return
    taken = engine._occupied_volumes_except(mover.entity_id)
    around = [c.model_copy(update={"x": c.x + dx, "y": c.y + dy}) for c in exits for dx in (0, 1, -1) for dy in (0, 1, -1)]
    around.sort(key=lambda c: min(engine.grid.distance_ft(c, e) for e in exits))
    for cell in around:
        if engine.grid.volume_legal(cell, footprint=engine._footprint(mover), occupied_cells=taken):
            teleport_subject(ctx, mover, cell)
            return
