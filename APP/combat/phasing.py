"""Moving through solid matter.

A state rule ``phases`` lets its holder move through walls, floors and objects as Difficult Terrain. Matter that is ``sealed``, an
artifact, and whatever locks its holder against teleporting still stop it: ``phases: true`` never passes them, ``phases: "contest"``
tries each with an opposed Cultivation Check, once a turn, and passes a sealed barrier of its own Cultivation Level or lower;
``phases: 10`` is ``true`` through solids at most that many feet thick. The rule
``no_phasing`` takes phasing away. Movement asks ``grid`` for the map as its mover crosses it; a move still has to end in a free space
of the real map, and ``ejected`` moves out whoever is stopped inside one.

on_event: ``emerged`` (out of matter or a creature's space), ``ejected`` (it could not go on and was moved out).
"""
from __future__ import annotations

from typing import Any

from .gate2_grid import SquareGrid
from .read_queries import memo
from .roof_geometry import RoofGeometry
from .space import point

LOCK = "phase:lock"


class PhaseGrid(SquareGrid):
    """The battle map without the solids one creature passes; ``shut`` tells which cells still stop it."""

    def __init__(self, original: SquareGrid, shut: Any) -> None:
        self.__dict__.update(original.__dict__)
        self.original, self.shut, self.roof_geometry = original, shut, RoofGeometry()

    def terrain_at(self, cell: Any, kind: str) -> bool:
        return self.original.terrain_at(cell, kind) and (kind != "BLOCKED" or self.shut(point(cell)))


def _rule(mover: Any) -> Any:
    rows = [one.data["rule"] for one in mover.conditions.values() if one.data.get("rule")]
    found = [row["phases"] for row in rows if row.get("phases")]
    return None if not found or any(row.get("no_phasing") for row in rows) else "contest" if "contest" in found else True if True in found else max(found)


def _locked(mover: Any) -> bool:
    from .granted_movement import CONDITION
    from .typed_executor import teleport_blocked

    return teleport_blocked(mover) or any(one.condition_id == CONDITION for one in mover.conditions.values())


def _holders(engine: Any, mover: Any, cell: Any, rule: Any) -> list[tuple[str, Any]]:
    """What would still stop this creature in a cell: (turn-flag key, the barrier's area or None for the map's own)."""
    from .source_authority import effective_level
    from .terrain_materials import at
    from .zones import typed_zones

    found = [("phase:map", None)] if any(row["sealed"] and row["terrain_type"] == "BLOCKED" for row in at(engine.grid, cell)) else []
    for zone in typed_zones(engine):
        wall = zone.trigger_profile.get("wall") or {}
        if not wall.get("blocks_movement") or not any((one.x, one.y) == cell[:2] for one in zone.affected_cells):
            continue
        thing = engine.state.objects.get(zone.trigger_profile.get("object") or "")
        sealed = wall.get("sealed") or zone.trigger_profile.get("sealed")
        if sealed and rule == "contest" and zone.trigger_profile["numbers"].get("cl", 0) <= effective_level(engine, mover):
            sealed = False
        if sealed or thing is not None and thing.component.get("artifact"):
            found.append((f"phase:{zone.zone_id}", zone))
    return found


def _thicker(grid: Any, cell: Any, feet: int) -> bool:
    """Whether the solid around this cell is thicker than that in every direction."""
    most = feet // grid.square_size_ft

    def run(dx: int, dy: int) -> int:
        length = 1
        for way in (1, -1):
            x, y = cell[0] + way * dx, cell[1] + way * dy
            while length <= most and grid.in_bounds((x, y)) and grid.terrain_at((x, y, *cell[2:]), "BLOCKED"):
                length, x, y = length + 1, x + way * dx, y + way * dy
        return length
    return min(run(1, 0), run(0, 1)) > most


def grid(engine: Any, mover: Any) -> SquareGrid:
    """The map as this creature may cross it. What it can still try to pass stays open until it has failed."""
    from .creature_passage import own_grid

    rule = _rule(mover)
    if not rule or (_locked(mover) and (rule != "contest" or mover.turn_flags.get(LOCK) is False)):
        return own_grid(engine, mover)

    def build() -> SquareGrid:
        known: dict[Any, bool] = {}

        def shut(cell: Any) -> bool:
            if cell not in known:
                known[cell] = any(rule != "contest" or mover.turn_flags.get(key) is False for key, _ in _holders(engine, mover, cell, rule)) \
                    or type(rule) is int and _thicker(engine.grid, cell, rule)
            return known[cell]
        return PhaseGrid(own_grid(engine, mover), shut)
    return memo(engine, ("phase_grid", mover.entity_id, id(mover)), build)


def passes(engine: Any, mover: Any) -> bool:
    """Whether it can now cross solid matter it may not stop in."""
    return isinstance(grid(engine, mover), PhaseGrid)


def solid(engine: Any, mover: Any, position: Any = None) -> bool:
    """Whether a phasing creature is, or would be, inside solid matter."""
    return any(engine.grid.terrain_at(cell, "BLOCKED") for cell in engine._actor_volume(mover, position or mover.position))


def solids(engine: Any, mover: Any) -> set[tuple[int, int]]:
    """The ground squares it can cross and not stop in."""
    return set(engine.grid.blocked) if passes(engine, mover) else set()


def attempt(engine: Any, mover: Any, position: Any) -> dict[str, Any] | None:
    """The opposed Cultivation Check of a step into something that would hold it."""
    from .source_expressions import cultivation_check_detail, numbers_of

    if _rule(mover) != "contest" or not solid(engine, mover, position):
        return None
    held = [row for cell in engine._actor_volume(mover, position) for row in _holders(engine, mover, point(cell), "contest")]
    if _locked(mover):
        held.append((LOCK, None))
    for key, zone in held:
        if key not in mover.turn_flags:
            against = engine.state.actors.get(zone.owner_id) if zone is not None else None
            source = zone.source_definition_id if zone is not None else "system:combat.move"
            dc = 15  # the Bible's Difficulty Class where nobody opposes
            if against is not None:
                dc = cultivation_check_detail(engine, against, zone.trigger_profile["numbers"], 0, source)[0].total + 1
            mover.turn_flags[key] = cultivation_check_detail(engine, mover, numbers_of(engine, mover), dc, source)[1]
        if not mover.turn_flags[key]:
            return {"stop": True, "source_id": "system:combat.move", "label": f"{mover.display_name} cannot pass this barrier this turn."}
    return None


def stepped(engine: Any, mover: Any, previous: Any) -> None:
    """``emerged``: the step just taken left matter or a creature's space for open ground."""
    from .typed_reactions import on_event

    def inside(position: Any) -> bool:
        return solid(engine, mover, position) or bool(set(engine._actor_volume(mover, position)) & engine._occupied_volumes_except(mover.entity_id))
    if _rule(mover) and inside(previous) and not inside(mover.position):
        on_event(engine, {"kind": "emerged", "actor": mover, "subject": mover, "source_id": "system:combat.move"})


def ejected(engine: Any, mover: Any) -> bool:
    """A phasing creature that can go no further inside matter or a creature goes to the nearest free space."""
    from .movement_paths import to_nearest_space
    from .movement_speeds import can_move
    from .typed_reactions import on_event

    if not _rule(mover) or (mover.movement_remaining_ft and can_move(engine, mover)):
        return False
    to_nearest_space(engine, mover, "system:combat.move", by=mover)
    on_event(engine, {"kind": "ejected", "actor": mover, "subject": mover, "source_id": "system:combat.move"})
    return True
