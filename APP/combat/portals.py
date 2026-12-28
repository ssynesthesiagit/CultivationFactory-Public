"""Linked portals: one area with two mouths, and whoever stops in one comes out of the other.

``{"type": "open_far_end", "range_ft": 120}`` runs beside a zone row and gives that area its second mouth, the same shape,
on a square the user picks: in sight within the range (``apart_ft``: and no farther than this from the first), or with ``"behind_wall": true`` out of sight within it (the other
side of a door), or with ``"where": "remains"`` beside a corpse or a servant. ``{"type": "through_portal"}`` is the area's own "enter" trigger. Both mouths are one zone, so one trigger
a turn, its duration, Concentration and removal are the zone's own.

``{"type": "through_portal", "area": "air current", "within_ft": 120, "cost_ft": 10}`` joins areas the user already has: a
creature in one comes out of another of that name, at that cost in movement.
"""
from __future__ import annotations

from typing import Any

from .relation_models import opposed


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
    signs = None
    if row.get("where") == "remains":  # beside a corpse or a servant, seen or not
        from .area_safety import beside_remains

        signs = beside_remains(engine, actor)
    spots = []
    for x in range(max(0, start.x - reach), min(engine.grid.width, start.x + reach + 1)):
        for y in range(max(0, start.y - reach), min(engine.grid.height, start.y + reach + 1)):
            aim = zone.center.model_copy(update={"x": x, "y": y})
            cells = shifted(aim)
            if row.get("apart_ft") and engine.grid.distance_ft(aim, zone.center) > row["apart_ft"]:
                continue
            if (all(engine.grid.volume_legal(c, occupied_cells=taken) and (c.x, c.y, c.z) not in near for c in cells)
                    and (any((c.x, c.y, c.z) in signs for c in cells) if signs is not None
                         else engine._line_of_sight_actor_to_cell(actor, aim) != bool(row.get("behind_wall")))):
                spots.append(aim)
    if not spots:
        ctx.rider(f"{ctx.action.display_name}: there is no place for the far opening.")
        return
    foes = [a.position for a in engine.state.actors.values() if a.active and opposed(a, actor)] or [actor.position]
    spots.sort(key=lambda cell: min(engine.grid.distance_ft(cell, foe) for foe in foes))
    chosen = ask(engine, ctx.intent, checkpoint_id(engine, "far_end", actor.entity_id), actor, CHOICE + "teleport_destination",
                 [cell_id(cell) for cell in spots], preferred=[cell_id(spots[0])], required=True, name=ctx.action.display_name,
                 prompt=f"{ctx.action.display_name}: choose where the other opening stands.")
    far = shifted(position_of(chosen[0]))
    zone.affected_cells = (*zone.affected_cells, *far)
    zone.trigger_profile["far_end"] = [[c.x, c.y, c.z] for c in far]
    engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=actor.entity_id,
                         payload={"zone_id": zone.zone_id, "zone_after": zone.model_dump(mode="json"), "history_hidden": 1})


def _through_own(ctx: Any, row: dict[str, Any]) -> None:
    from . import zones
    from .movement_steps import spend
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import teleport_subject

    engine, mover = ctx.engine, ctx.target
    areas = zones.owned(engine, ctx.actor, row["area"])
    here = [zone for zone in areas if zones.actor_inside_zone(engine, mover, zone)]
    ways = {zone.zone_id: zone for zone in areas if zone not in here
            and any(engine.grid.distance_ft(zone.center, start.center) <= int(row["within_ft"]) for start in here)}
    foes = [a.position for a in engine.state.actors.values() if a.active and opposed(a, mover)] or [mover.position]
    ids = sorted(ways, key=lambda key: min(engine.grid.distance_ft(ways[key].center, foe) for foe in foes))
    if not ids or mover.movement_remaining_ft < int(row["cost_ft"]):
        return
    chosen = ask(engine, ctx.intent, checkpoint_id(engine, "own_portal", mover.entity_id), mover, CHOICE + "own_portal", ids,
                 labels={key: f"{ways[key].trigger_profile.get('name')} at {ways[key].center.x},{ways[key].center.y}" for key in ids},
                 allow_decline=True, name=ctx.action.display_name, prompt=f"{ctx.action.display_name}: come out of which one?")
    if chosen:
        exits = ways[chosen[0]]
        taken = engine._occupied_volumes_except(mover.entity_id)
        cell = next((c for c in sorted(exits.affected_cells, key=lambda c: engine.grid.distance_ft(c, exits.center))
                     if engine.grid.volume_legal(c, footprint=engine._footprint(mover), occupied_cells=taken)), None)
        if cell and spend(engine, mover, int(row["cost_ft"])):
            teleport_subject(ctx, mover, cell)


def move_mouth(ctx: Any, row: dict[str, Any]) -> None:
    """"Move one Gate up to 30 feet to another legal space you can perceive": inside restricts either mouth to another owned area."""
    from . import zones
    from .needle import CHOICE, ask, cell_id, checkpoint_id, position_of

    engine, actor = ctx.engine, ctx.actor
    zone = zones.owned(engine, actor, row["name"].lower())[-1]
    near, far = _mouths(zone)
    taken = engine._occupied_volumes_except(actor.entity_id) | set(engine._actor_volume(actor))
    if row.get('inside'):
        from .save_context import pick
        cells = {c for area in zones.owned(engine, actor, row['inside']) for c in area.affected_cells}
        ends = {f'Gate at {m[0].x},{m[0].y}': m for m in (near, far)}
        answer = pick(engine, actor, 'mouth', row['name'], list(ends), subject=actor, intent=ctx.intent)
        if not answer:
            return
        places = ((ends[answer[0]], c) for c in sorted(cells, key=lambda p: (p.x, p.y, p.z)))
    else:
        places = ((m, c) for m in (near, far) for c in engine.grid.cells_in_radius(m[0], row["distance_ft"] // engine.grid.square_size_ft))
    spots = {cell_id(cell): (mouth, cell) for mouth, cell in places
             if engine.grid.volume_legal(cell, occupied_cells=taken) and cell not in zone.affected_cells and engine._line_of_sight_actor_to_cell(actor, cell)}
    if not spots:
        return
    chosen = ask(engine, ctx.intent, checkpoint_id(engine, "move_mouth", actor.entity_id), actor, CHOICE + "teleport_destination", list(spots),
                 allow_decline=True, name=row["name"], prompt=f"{row['name']}: choose where one of the two openings goes.")
    if not chosen:
        return
    mouth, aim = spots[chosen[0]]
    moved = [aim] if mouth is far else [*far]
    zone.affected_cells = (*(near if mouth is far else [aim]), *moved)
    zone.trigger_profile["far_end"] = [[c.x, c.y, c.z] for c in moved]
    if mouth is near:
        zone.center = aim
    engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=actor.entity_id,
                         payload={"zone_id": zone.zone_id, "zone_after": zone.model_dump(mode="json"), "history_hidden": 1})


def through(ctx: Any, row: dict[str, Any]) -> None:
    """The creature standing in one mouth comes out at the nearest free square of the other, or beside it."""
    from .typed_executor import teleport_subject

    engine, mover = ctx.engine, ctx.target
    if row.get("area"):
        return _through_own(ctx, row)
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
