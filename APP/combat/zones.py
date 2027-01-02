"""Ground and area effects that stay on the map, drawn as a visual layer.

An ability that leaves an area behind -- Ashfall's "The area becomes Ash Terrain", a cloud, a field -- places a zone
(the engine's ZoneState, kind "TYPED") for its duration: it ends with the Concentration that holds it, or when its
rounds run out at its creator's turn. The compiler (combat/factory_compiler.py _zone_abilities) writes each such
ability's ``zone_spec``: its named terrain (combat/rules/terrain.json), difficult terrain, obscurement, and the
effects that happen to a creature that enters it or starts its turn inside -- the ability's own ("a creature that
enters the area ... makes a save") and an attached talent's (Soot in the Lungs, "a hostile creature entering Ashfall
for the first time on a turn or starting its turn inside"). Each trigger happens once per turn to a creature. The
table draws every active zone (static/tabletop/board.js).

``until_start_of_its_next_turn`` uses the target's turn without following it. An ``inside`` row with ``throughout``
reaches across that other named area; ``condition_from_center`` imposes a condition whose visible source is this area's center.

Moments a trigger's ``on`` may list: enter, start, cross, technique, and ``prone`` -- a creature
knocked Prone inside the area (Wax).

An area printed as a number of cubes rather than one ("At CL 5, the area becomes two connected 10-foot cubes") carries
``blocks`` in its spec, and :func:`block_cells` is the shared geometry: ``blocks`` cube-shaped blocks of ``size_ft`` laid
in one straight run whose blocks share a face. The run's direction is :func:`run_axis` -- across the line from the area's
user through its aim point, so the area reads as the screen its printed shape describes -- and that direction is written
into the area's own ``trigger_profile`` as ``blocks_along``, so a moved or re-centred run keeps the shape it was made
with instead of re-deciding its direction from wherever its owner now stands. ``blocks`` 1 or absent is the plain cube.
``combat/factory_compiler.py`` ``_area_blocks_for_cl`` resolves a printed ``blocks_by_cl`` table into that integer, and the
count is written into the area's own ``trigger_profile`` so a table commit and reload -- and a later re-centring
(combat/effect_kinds.py) -- keep the same squares. Used by Smoke Veil;
any area with the printed wording may use it.

Named ``move_through`` rules count physical distance in the zone across a creature's committed voluntary movement
events since the current table turn's ``TURN_STARTED`` event, matching the zone system's once-per-turn trigger clock.
Their recorded integer grid paths are the replayable source of truth; forced movement and teleports do not add distance.

An area's persisted ``spreads`` geometry selects shared square-by-square flood-fill: the area can flow around solid
surfaces through connected open cells, while blocked cells remain outside it. This is a shape property, independent of
the effect's source or name, and survives ordinary table commits and cold reloads.
"""

from __future__ import annotations

from path_keys import CP_POOLS
import copy
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Literal

from .relation_models import is_foe, is_friend, opposed
from . import keyed_fields, senses, damage_context, joined_areas, object_interaction, traps, concentration, zone_sources
from .area_recipients import trigger_who
from .terrain_patches import create_patch, terrain_triggers as ground_triggers
from .gate2_runtime_models import ActorState, Position, ZoneState
from rule_files import rule_json
from .read_queries import enumeration_cache, presentation_active, pure, read_frame, shared_query
from .shot_geometry import sight_action
from .effect_cover import stats
from .spatial_areas import surface_recipient, uses_shape, zone_contains
from .zone_subjects import allowed
from .space import point
from .event_filters import touches, _in_state
from .terrain_materials import aura_zones
from .objects import blocking_zones
from .dao_image import out_of_areas

RULES_PATH = Path(__file__).resolve().parent / "rules" / "terrain.json"
KIND = "TYPED"


def terrain_rules() -> dict[str, Any]:
    return rule_json(RULES_PATH)


def run_axis(center: Position, origin: Position) -> str:
    """Which way a run of connected blocks lies: ``"x"`` for a run that steps east-west, ``"y"`` for north-south.

    The run runs across the line from the area's user (``origin``) through its aim point, so the area reads as the
    screen its printed shape describes: an area aimed at a point to the user's east or west gets a north-south run
    (a wall facing the user), and a user standing on the aim point gets an east-west one. Named so the axis can be
    written into the area's own profile and read back, so a moved area keeps the shape it was made with."""
    return "x" if abs(center.y - origin.y) > abs(center.x - origin.x) else "y"


def block_cells(engine: Any, center: Position, spec: dict[str, Any], vertex: Position | None = None) -> tuple[Position, ...]:
    """An area printed as a number of connected cubes ("the area becomes two connected 10-foot cubes"; the same
    wording any Aspect uses for panes, panels or a Domain). General geometry, not an ability's rule: ``blocks``
    is the number of cube-shaped blocks, each ``size_ft`` on a side, laid in one straight run whose blocks share
    a face. The run's direction is ``blocks_along`` -- the ``run_axis`` this area was made with, stored in its own
    profile -- so a run that is moved or re-centred keeps the shape it was made with instead of re-deciding its
    direction from wherever its owner happens to stand. One block is the plain cube, so a record without ``blocks``
    is unchanged. Squares outside the map are dropped; if that would empty the run, the plain cube is returned
    instead, so the area always keeps its aim square."""
    blocks = int(spec.get("blocks") or 1)
    size = max(5, int(spec.get("size_ft") or 5))
    per = max(1, size // engine.grid.square_size_ft)
    if blocks <= 1:
        return ()
    along = (1, 0) if str(spec.get("blocks_along") or run_axis(center, vertex or center)) == "x" else (0, 1)
    total, start = blocks * per, -(blocks * per // 2)
    out = []
    for step in range(total):
        for depth in range(per):  # each block is a cube `size` feet on a side, not a row of squares
            x = center.x + along[0] * (start + step) + along[1] * (depth - (per - 1) // 2)
            y = center.y + along[1] * (start + step) + along[0] * (depth - (per - 1) // 2)
            if engine.grid.in_bounds((x, y)):
                out.append(Position(x=x, y=y, z=center.z))
    return tuple(out)


def _cells(engine: Any, center: Position, spec: dict[str, Any], vertex: Position | None = None) -> tuple[Position, ...]:
    """The squares an area covers: an Aspect or emanation is round, a cube square (or a straight run of connected
    cubes when the spec names how many, see ``block_cells``), a line or cone runs from its user (``vertex``) through
    the aim point -- or from the point it was laid down at, when the compiled area is ``placed``
    (combat/typed_executor.py in_area)."""
    from .area_projection import cells as area_cells

    shape = str(spec.get("shape") or "sphere")
    area = {"shape": shape, "size_ft": int(spec.get("size_ft") or 5), "width_ft": spec.get("width_ft"),
            "spreads": bool(spec.get("spreads"))}  # Darkness "spreads around corners, and cannot extend through walls"
    if spec.get("height_ft") is not None:
        area["height_ft"] = spec["height_ft"]
    if spec.get('opening_width_milliinch') is not None:
        area['opening_width_milliinch']=spec['opening_width_milliinch']
    if spec.get('include_origin'):
        area['include_origin'] = True
    if (spec.get("profile") or {}).get("opens_walls") is True or (spec.get("profile") or {}).get("opens_lesser_walls"):
        area["levels"] = True  # it tears the map's walls down, so they do not stop it
    if spec.get("placed"):  # the shape is laid down at its aim point, so it keeps that placement once it is on the map
        area["placed"] = True
    elif shape in ("line", "cone") and (vertex is None or vertex == center):
        area["shape"] = "sphere"  # no direction to run in
    if shape in ("cube", "square") and int(spec.get("blocks") or 1) > 1:
        run = block_cells(engine, center, spec, vertex)
        if run:
            return run
    cells = area_cells(engine, vertex or center, center, area)
    if not cells and shape in ("line", "cone") and vertex == center:
        # A line or cone laid down on the square its own user stands on has no direction to run
        # in, and no printed rule says which way it should. It therefore covers no square rather
        # than a made-up one: combat/typed_executor.py aim_gives_direction is why the table never
        # offers that aim in the first place, and a fight saved before this rule keeps the squares
        # it stored instead of silently shrinking to one.
        return ()
    return cells or (center,)


def _with_border(engine: Any, cells: tuple[Position, ...]) -> tuple[Position, ...]:
    """An area and the squares right around it."""
    near = {(beside.x, beside.y): beside for cell in cells for beside in engine.grid.cells_in_radius(cell, 1)}
    return tuple(near.values())


def _edge(engine: Any, cells: tuple[Position, ...]) -> tuple[Position, ...]:
    """The outermost squares of an area, with no gap a diagonal step could slip through."""
    area = {(cell.x, cell.y) for cell in cells}
    return tuple(cell for cell in cells if any(
        beside not in area and engine.grid.in_bounds(beside) for beside in ((cell.x + dx, cell.y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))))


def _duration_rounds(duration: dict[str, Any]) -> int | None:
    kind, amount = str(duration.get("kind") or ""), duration.get("amount")
    from .typed_executor import duration_round_count

    counted = duration_round_count(kind, amount)
    if counted is not None:
        return counted
    if kind in ("until_start_of_next_turn", "until_start_of_your_next_turn", "until_end_of_next_turn", "turn"):
        return 1
    return None  # the scene, "until dispelled", Concentration alone: the whole fight


def wall_cells(engine: Any, origin: Position, center: Position, length_ft: int, thick_ft: int = 5) -> tuple[Position, ...]:
    """A straight wall through ``center`` standing across the line from ``origin`` (its user): between the user and
    what lies beyond, blocking sight as well as movement.
    It runs along the grid, ``length_ft`` long and ``thick_ft`` deep away from the user."""
    size = engine.grid.square_size_ft
    count, thick = max(1, int(length_ft) // size), max(1, int(thick_ft) // size)
    dx, dy = center.x - origin.x, center.y - origin.y
    if abs(dx) >= abs(dy):
        along, away = (0, 1), (1 if dx >= 0 else -1, 0)
    else:
        along, away = (1, 0), (0, 1 if dy >= 0 else -1)
    cells = []
    for step in range(-(count // 2), count - count // 2):
        for depth in range(thick):
            x, y = center.x + along[0] * step + away[0] * depth, center.y + along[1] * step + away[1] * depth
            if engine.grid.in_bounds((x, y)):
                cells.append(Position(x=x, y=y))
    return tuple(cells) or (center,)


WALL_PLAN = "condition:typed.wall_plan"


def wall_plan(actor: ActorState) -> list[tuple[int, int]]:
    """The squares its next wall runs through, in order (the player chooses a wall's direction and
    bends; "Wall point", combat/effect_cover.py)."""
    row = next((condition for condition in actor.conditions.values() if condition.condition_id == WALL_PLAN), None)
    return [tuple(point) for point in ((row.data or {}).get("points") or [])] if row is not None else []


def divide_wall(ctx, field, rule):
    """Lay the surviving length in separate straight runs, all inside the same field."""
    from .needle import cell_id
    from .save_context import pick

    for wall in owned(ctx.engine, ctx.actor, rule["wall"]):
        cells = {cell_id(p): p for p in field.affected_cells}
        laid = []
        for part in range(rule["parts"]):
            left = len(wall.affected_cells) - len(laid)
            if not left or not cells:
                break
            start = pick(ctx.engine, ctx.actor, "wall_start", rule["wall"], list(cells), subject=ctx.actor)
            if not start:
                break
            a = cells[start[0]]
            runs = {}
            for key, b in cells.items():
                dx, dy = abs(a.x - b.x), abs(a.y - b.y)
                if max(dx, dy) >= left or dx and dy and dx != dy:
                    continue
                way = [a.model_copy(update={"x": x, "y": y}) for x, y in ctx.engine.grid.ray_cells(a, b)]
                if way and all(cell_id(p) in cells for p in way):
                    runs[key] = way
            end, = pick(ctx.engine, ctx.actor, "wall_end", rule["wall"], list(runs), subject=ctx.actor,
                        preferred=[max(runs, key=lambda k: len(runs[k]))], optional=False)
            for p in runs[end]:
                laid.append(cells.pop(cell_id(p)))
        if laid:
            reshape(ctx.engine, wall, cells=laid)
            sync_walls(ctx.engine)


def clear_wall_plan(engine: Any, actor: ActorState, source: str) -> None:
    for iid, condition in list(actor.conditions.items()):
        if condition.condition_id == WALL_PLAN:
            actor.conditions.pop(iid)
            engine._append_event("CONDITION_REMOVED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"condition_id": condition.condition_id, "instance_id": iid})


def wall_cells_for(engine: Any, actor: ActorState, center: Position, length_ft: int, thick_ft: int = 5, *, course=False) -> tuple[Position, ...]:
    """The squares of a wall its user raises at ``center``: straight across its line (wall_cells), or, when it laid out
    points, from ``center`` through each point in turn -- as long as the wall's length allows. A thicker wall (10 feet)
    adds the squares beside the path on the side away from its user."""
    from .action_geometry import point
    origin = point(engine, actor)
    points = wall_plan(actor)
    if course:  # from the user through the chosen bends to the aim
        points, center = [*points, (center.x, center.y)], origin
    if not points:
        return wall_cells(engine, origin, center, length_ft, thick_ft)
    size = engine.grid.square_size_ft
    count, thick = max(1, int(length_ft) // size), max(1, int(thick_ft) // size)
    path: list[tuple[int, int]] = [(center.x, center.y)]
    for x, y in points:
        for cell in engine.grid.ray_cells(Position(x=path[-1][0], y=path[-1][1]), Position(x=int(x), y=int(y)))[1:]:
            if len(path) >= count:
                break
            if cell not in path:
                path.append(cell)
    cells = list(path)
    for depth in range(1, thick):
        for index, (x, y) in enumerate(path):
            nx, ny = path[min(index + 1, len(path) - 1)] if len(path) > 1 else (x + 1, y)
            px, py = path[max(index - 1, 0)] if len(path) > 1 else (x, y)
            dx, dy = (nx - px) or 0, (ny - py) or 0
            normal = (-(1 if dy > 0 else -1 if dy < 0 else 0), 1 if dx > 0 else -1 if dx < 0 else 0)
            away = [(x + normal[0] * depth * sign, y + normal[1] * depth * sign) for sign in (1, -1)]
            far = max(away, key=lambda cell: (abs(cell[0] - origin.x) + abs(cell[1] - origin.y), cell))
            if far not in cells:
                cells.append(far)
    return tuple(Position(x=x, y=y) for x, y in cells if engine.grid.in_bounds((x, y))) or (center,)


def opened_cells(zone: Any) -> set[tuple[int, int]]:
    """The squares of the map's own walls and rock this area holds open: ``opens_walls`` of its profile, true for all of
    its squares or a list of them."""
    opens = zone.trigger_profile.get("opens_walls") or (zone.trigger_profile.get("profile") or {}).get("opens_walls")
    return {(cell.x, cell.y) for cell in zone.affected_cells} if opens is True else {tuple(cell) for cell in opens or ()}


def _copied(table: dict[str, dict[tuple[int, int], Any]]) -> dict[str, dict[tuple[int, int], Any]]:
    """A grid's spans (a list for each square) or heights (one number) by kind, free to change."""
    return {kind: {cell: [*value] if isinstance(value, list) else value for cell, value in cells.items()} for kind, cells in table.items()}


def sync_walls(engine: Any) -> None:
    """Lay the active walls onto the battle grid: a solid wall's squares are impassable and hide what is behind them,
    a wall of smoke or darkness only hides, a wall of wind or sand gives cover, a dune or a low wall costs extra
    movement. The map's own walls stay as drawn. Squares a creature stands in stay open until it leaves. Called
    whenever a zone appears, ends or a creature moves, and when a saved fight is loaded (the grid is rebuilt from the
    map then; the walls come back from the fight's zones)."""
    grid = engine.grid
    cache = enumeration_cache(engine)
    if cache is not None:  # nothing moves while choices are listed: laid once for all the lists of one pass
        if cache.get("walls_laid") is grid:
            return
        cache["walls_laid"] = grid
    walls = [zone for zone in typed_zones(engine) if zone.trigger_profile.get("wall")]
    tops = [z for z in walls if z.trigger_profile["wall"].get("walk_top")]
    if tops or hasattr(grid, "base_roofs"):
        from .roof_geometry import RoofGeometry
        if not hasattr(grid, "base_roofs"):
            grid.base_roofs = grid.roof_geometry
        grid.roof_geometry = RoofGeometry([{"id": z.zone_id, "height_ft": z.trigger_profile["wall"]["height_ft"],
                               "cells": [(p.x, p.y) for p in z.affected_cells]} for z in tops], existing=grid.base_roofs.surfaces)
        grid.roof_surfaces = grid.roof_geometry.surfaces
        if not tops:
            del grid.base_roofs
    opened = {cell for zone in typed_zones(engine) for cell in opened_cells(zone)}
    if not walls and not opened and engine.__dict__.get('_bare_grid') is grid:
        return  # no wall stood on this grid last time and none does now
    engine._bare_grid = None if walls or opened else grid
    from .sight_lines import bind, source, cross_segments
    line_sources = []
    if closing := engine.__dict__.pop("_wall_opened", None):  # the map's walls stand again before this time's openings are cut
        grid.blocked = {*grid.blocked, *closing["blocked"]}
        grid.terrain_spans, grid.terrain_heights = _copied(grid.terrain_spans), _copied(grid.terrain_heights)
        for name in ("terrain_spans", "terrain_heights"):
            for kind, cell, value in closing[name]:
                getattr(grid, name).setdefault(kind, {})[cell] = value
    base = getattr(engine, "_wall_base", None)
    if base is None:
        base = (frozenset(grid.blocked), frozenset(grid.opaque), frozenset(grid.cover), dict(grid.base_movement_cost))
        engine._wall_base = base
        engine._wall_base_heights = _copied(grid.terrain_heights)
        engine._wall_base_spans = _copied(grid.terrain_spans)
        heights = _copied(engine._wall_base_heights)
        spans = _copied(engine._wall_base_spans)
    else:
        # Only the cells this function laid down last time are its own to take back: terrain
        # added to the grid since then (a test arena, a runtime map change) stays, instead of
        # being overwritten by the first snapshot. Spans and heights follow the same rule as
        # the blocked set: take back only the wall spans/heights this function applied last
        # time, and keep externally added terrain as the new base.
        applied = frozenset(getattr(engine, "_wall_applied_blocked", ()))
        base = (frozenset(set(grid.blocked) - applied), base[1], base[2], base[3])
        engine._wall_base = base
        heights = _copied(grid.terrain_heights)
        for kind, cell in getattr(engine, "_wall_applied_heights", ()):
            snapshot = getattr(engine, "_wall_base_heights", {})
            if cell in snapshot.get(kind, {}):
                heights.setdefault(kind, {})[cell] = snapshot[kind][cell]
            elif kind in heights:
                heights[kind].pop(cell, None)
        spans = _copied(grid.terrain_spans)
        for kind, cell, span in getattr(engine, "_wall_applied_spans", ()):
            rows = spans.get(kind, {}).get(cell)
            if rows and span in rows:
                rows.remove(span)
                if not rows:
                    del spans[kind][cell]
        engine._wall_base_heights = _copied(heights)
        engine._wall_base_spans = _copied(spans)
    blocked, opaque, cover, cost = set(base[0]), set(base[1]), set(base[2]), dict(base[3])
    if opened:
        cut = {name: [(kind, cell, of[kind].pop(cell)) for kind in ("BLOCKED", "SIGHT_BLOCKED") for cell in opened & set(of.get(kind) or ())]
               for name, of in (("terrain_spans", spans), ("terrain_heights", heights))}
        engine._wall_opened = {"blocked": blocked & opened, **cut}
        blocked, opaque = blocked - opened, opaque - opened
    applied_spans, applied_heights = set(), set()
    def add_height(kind, cells, rule):
        height = rule.get("height_ft")
        bottom = int(rule.get("base_altitude_ft", 0))
        if height is not None and (type(height) is not int or height < 0):
            raise ValueError("wall height must be nonnegative integer feet")
        if kind in {'BLOCKED', 'SIGHT_BLOCKED'}:
            # A wall zone's own rule says what its squares look like for sight: the map object presets default to
            # the shared centre plus (combat/object_rules.py sight) so the object's art stays readable, and only a
            # square-filling kind keeps the whole cell. Ability walls state neither and keep their centre runs.
            plus = rule.get('occluder') == 'centerline'
            line_sources.append(source(cells, kind, bottom if height is not None else 0,
                                       bottom+height if height is not None else None,
                                       zone.trigger_profile.get('name') or 'Wall',
                                       tag=rule.get('sight_class') or 'wall',
                                       occluder='centerline' if plus else 'cell',
                                       **({'segments': cross_segments(cells)} if plus else {})))
        for cell in cells:
            prior = heights.setdefault(kind, {})
            prior[cell] = height if cell not in prior else None if prior[cell] is None or height is None else max(prior[cell], height)
            applied_heights.add((kind, cell))
            span = (bottom, bottom+height) if height is not None else (0, None)
            spans.setdefault(kind, {}).setdefault(cell, []).append(span)
            applied_spans.add((kind, cell, span))
    deep: set[tuple[int, int]] = set()  # Three-Quarters Cover (Dune Wall, Wind Wall; gate4_engine _cover_bonus_actor_to_actor)
    wall_cost: dict[tuple[int, int], int] = {}  # what an ability-made wall's own squares cost to cross, kept apart from the
    # map's ground so a terrain exemption can discount one without erasing the other (combat/motion.py wall_traversal_cost)
    if walls:
        occupied = {cell for actor in engine.state.actors.values() if actor.active
                    for cell in grid.footprint_cells(actor.position, engine._footprint(actor.entity_id))}
        gaps = [(z.trigger_profile["numbers"]["cl"], z.affected_cells) for z in typed_zones(engine)
                if (z.trigger_profile.get("profile") or {}).get("opens_lesser_walls")]
        for zone in walls:
            rule = zone.trigger_profile["wall"]
            cells = {(cell.x, cell.y) for cell in zone.affected_cells} - opened - {tuple(row["cell"]) for row in zone.trigger_profile.get("openings") or []}
            if gaps and zone.owner_id in engine.state.actors:
                for level, area in gaps:
                    if zone.trigger_profile["numbers"]["cl"] < level:
                        cells.difference_update((cell.x, cell.y) for cell in area)
            overlapping = occupied
            if rule.get("height_ft") is not None:
                bottom = int(rule.get("base_altitude_ft", 0))
                top = bottom + int(rule["height_ft"])
                overlapping = {(x, y) for actor in engine.state.actors.values() if actor.active
                               for x, y, z in engine._actor_volume(actor) if bottom <= z*5 < top}
            if rule.get("blocks_movement"):
                blocked |= cells - overlapping
                add_height("BLOCKED", cells - overlapping, rule)
            if rule.get("blocks_sight"):
                opaque |= cells
                add_height("SIGHT_BLOCKED", cells, rule)
            if rule.get("cover"):
                cover |= cells
                add_height("SIMPLE_COVER", cells, rule)
                if rule["cover"] == "three_quarters":
                    deep |= cells
            if rule.get("difficult"):
                for cell in cells:
                    cost[cell] = max(cost.get(cell, 1), 2)
            if rule.get("move_cost"):
                for cell in cells:
                    wall_cost[cell] = max(wall_cost.get(cell, 1), int(rule["move_cost"]))
                    cost[cell] = max(cost.get(cell, 1), int(rule["move_cost"]))
    grid.wall_traversal_cost = wall_cost
    grid.blocked, grid.opaque, grid.cover, grid.base_movement_cost = blocked, opaque, cover, cost
    grid.terrain_heights, grid.terrain_spans = heights, spans
    bind(grid, line_sources)
    grid.finite_heights = bool(getattr(grid, 'roof_surfaces', ())) or any(
        height is not None for values in heights.values() for height in values.values())
    engine.__dict__["_cover_three_quarters"] = deep  # derived from the fight's zones, like the grid itself
    engine._wall_applied_blocked = frozenset(blocked) - set(base[0])  # what the next sync may take back
    engine._wall_applied_spans = frozenset(applied_spans)
    engine._wall_applied_heights = frozenset(applied_heights)


def zone_center(ctx: Any, spec: dict[str, Any], destination: Position | None) -> Position:
    """Resolve the same zone origin for execution and prospective placement previews.

    center: "impact" places the area where the ability's aim landed on a creature (its first
    target) or an object instead of at the chosen square: a falling star's crater, an impact burst. With no
    target it keeps the ordinary aim point, so a row that names it on an empty square is unchanged.
    """
    from .action_geometry import point
    origin = point(ctx.engine, ctx.actor)
    if str(spec.get("center") or "") == "departure":
        # The square the owner stood on before this activation's teleport moved them (an abandoned
        # decoy shadow): _teleport records it on the shared context before moving.
        departure = (getattr(ctx, "damage_cache", None) or {}).get(("teleport_departure", ctx.source))
        if departure is not None:
            return departure
    if spec.get("center") == "protected":  # the creature this Reaction protects, else its user
        return point(ctx.engine, ctx.engine.state.actors.get(ctx.typed.get("protects"), ctx.actor))
    anchor = _anchor_id(ctx, spec)
    if anchor is not None and anchor.startswith("object:"):
        # An area anchored to an object ("object:<id>") is centred on that object at creation;
        # follow_object re-centres it when the object next moves (combat/object_placement.py).
        obj = ctx.engine.state.objects.get(anchor[len("object:"):])
        if obj is not None:
            return obj.position
    if anchor in ctx.engine.state.actors:  # what moves with a creature starts on it
        return ctx.engine.state.actors[anchor].position
    if anchor in ctx.engine.state.zones:  # "center the field on your Domain Armament"
        return ctx.engine.state.zones[anchor].center
    if spec.get("center") == "broken":  # where the owner's structure was just broken (structure_destroyed)
        return ctx.engine._broken_at
    if spec.get("center") == "left":  # the square its user's latest movement began on
        from .movement_history import latest_start
        return latest_start(ctx.engine, ctx.actor)
    if spec.get("center") == "target":  # under the creature this very row lands on
        return ctx.target.position
    if spec.get("centered_on_self"):
        return origin
    targets = [row for row in getattr(ctx, "targets", None) or []
               if row is not None and row.entity_id != ctx.actor.entity_id]
    if str(spec.get("center") or "") == "impact":
        struck = ctx.damage_cache.get("_object")
        if targets or struck is not None:
            return (targets[0] if targets else struck).position
    if destination is not None:
        return destination
    return targets[0].position if targets else origin


def spec_size_ft(spec: dict[str, Any]) -> int:
    """An area's side in feet: its printed size plus an optional recorded size change.

    size_delta_ft is the general field a row uses when an area grows or shrinks after it is
    placed (a widened Projected Shield Face): one read, shared by creation and by every later
    re-centring through area_cells. Absent (0) is the printed size exactly.
    """
    return max(5, int(spec.get("size_ft") or 5) + int(spec.get("size_delta_ft") or 0))


def _anchor_id(ctx: Any, spec: dict[str, Any]) -> str | None:
    """What an area is anchored to, from its data: a creature, an object, or nothing.

    A raw actor id, or the role words "self"/"target" resolved at cast time ("anchored to the
    creature"), anchor to a creature; "object:<id>" anchors to that object (zone_center centres
    on it and follow_object re-centres it when object movement moves it). anchor_id is the key
    follow()/follow_object() and moves_with_owner() already read. No row naming it leaves the
    area stationary.
    """
    anchor = spec.get("anchor_id")
    if not anchor:
        return None
    if anchor == "self":
        return ctx.actor.entity_id
    if anchor == "target":
        targets = [row for row in getattr(ctx, "targets", None) or [] if row is not None]
        return targets[0].entity_id if targets else None
    if anchor.startswith("summon:"):  # the user's own creature of that group, just called ("Cover aura")
        from .summons import nearest

        creature = nearest(ctx.engine, ctx.actor, anchor[len("summon:"):], ctx.actor)
        return creature.entity_id if creature else None
    if anchor.startswith("area:"):  # another area of the user's own, by name; it rides that one (carry)
        return next((zone.zone_id for zone in owned(ctx.engine, ctx.actor, anchor[len("area:"):].lower())), None)
    return str(anchor)


def _leaves_with_its_creature(ctx: Any, spec: dict[str, Any]) -> bool:
    """Whether the area surrounds a creature that the same ability called and that leaves when the user's Concentration on it ends:
    the area leaves with it, so the place Concentration has for an area stays free for the ability's own one."""
    body = ctx.engine.state.actors.get(_anchor_id(ctx, spec))
    return bool(body and body.summon and body.summon["concentration"] and f".{ctx.source.split('#', 1)[0]}".endswith("." + body.summon["source"]))


def create(ctx: Any, spec: dict[str, Any], *, at: Position | None = None) -> ZoneState | None:
    """Place the zone an ability leaves (once per activation, anchor and place mark) at its aim point, around its user, or ``at`` a chosen space."""
    engine, actor = ctx.engine, ctx.actor
    if (obj := (spec.get("wall") or {}).get("object")) and obj.get("improve"):
        from .object_layers import improved
        spec = {**spec, "wall": {**spec["wall"], "object": improved(ctx, obj)}}
    if blessings := spec.get("blessing_of"):  # project just the chosen ground's benefits around this anchor
        from .save_context import pick
        areas = {z.zone_id: z for z in owned(engine, actor, "|".join(blessings))}
        if not areas:
            return None
        labels = {key: f"{z.trigger_profile['name']} at {z.center.x},{z.center.y}" for key, z in areas.items()}
        choice, = pick(engine, actor, "blessing", spec["name"], list(areas), subject=ctx.target, labels=labels, optional=False)
        source = areas[choice].trigger_profile
        spec = {**spec, "part_of_area": choice, "inside": source["inside"], "triggers": source["triggers"]}
    from .action_geometry import record_for
    key = ("zone_created", ctx.source, _anchor_id(ctx, spec), spec.get("mark"), spec.get("name"),
           ctx.target.entity_id if spec.get("center") == "target" else None, (record_for(engine, actor) or {}).get("id"))
    if ctx.damage_cache.get(key):
        return None
    ctx.damage_cache[key] = True
    if lift := spec.get("lift"):
        from .needle import cell_id
        from .save_context import pick
        from .effect_cover import open_panel

        terrain = owned(engine, actor, lift["terrain"])
        cells = {cell_id(p): p for area in terrain for p in area.affected_cells
                 if engine._distance_actor_to_cell(actor, p) <= lift["range_ft"]}
        limit = min(len(cells), lift["count"])
        if not limit:
            return None
        selected = pick(engine, actor, "lift", spec["name"], list(cells), subject=actor,
                        maximum=limit, preferred=list(cells)[:limit], optional=False)
        made = None
        for key in selected:
            cell = cells[key]
            for area in terrain:
                if cell in area.affected_cells:
                    open_panel(engine, area, (cell,))
            made = _create(ctx, {**spec, "cells": [cell]}, cell)
        return made
    if spec.get("count"):  # "create up to three": each is laid down in turn
        made = [zone for left in range(int(spec["count"]), 0, -1) if (cell := _asked_place(ctx, spec, left)) and (zone := _create(ctx, spec, cell))]
        return made[0] if made else None
    if spec.get("ask_place") and at is None:
        at = _asked_place(ctx, spec)
        if at is None:
            return None
        if spec["shape"] == "line":
            spec = {**spec, "cells": wall_cells(engine, actor.position, at, spec["size_ft"])}
    center = zone_center(ctx, spec, at or getattr(ctx.intent, "destination", None))
    if not spec.get("apart"):
        return _create(ctx, spec, center)
    from .action_geometry import point  # "create four Lattice Spaces": each block is an area of its own

    blocks = min(_most(ctx, spec), ctx.formula(spec.get("blocks") or 1) + int(spec.get("more_blocks") or 0))
    made = None
    for cell in block_cells(engine, center, {**spec, "blocks": blocks}, point(engine, actor)) or (center,):
        made = _create(ctx, {**spec, "blocks": None}, cell)
    return made


def _walked_cells(ctx: Any, spec: dict[str, Any]) -> tuple[Position, ...]:
    """The last free squares its target walked over this turn (``squares`` of them, a formula) optionally within an owned area ``within``."""
    from .event_filters import walked_routes

    engine = ctx.engine
    ground = {(c.x, c.y) for zone in owned(engine, ctx.actor, spec["within"]) for c in zone.affected_cells} if spec.get("within") else None
    occupied = {xy for one in engine.state.actors.values() if one.active for xy in engine.grid.footprint_cells(one.position, engine._footprint(one))}
    way = dict.fromkeys((c.x, c.y) for route in walked_routes(engine, ctx.target or ctx.actor) for c in reversed(route)
                        if (c.x, c.y) not in occupied and (ground is None or (c.x, c.y) in ground))
    return tuple(Position(x=x, y=y) for x, y in list(way)[:ctx.formula(spec["squares"])])


def places(engine: Any, actor: ActorState, spec: dict[str, Any]) -> tuple[int, dict[str, Position]]:
    """How far from its user an area asked for may lie, and the squares it may have."""
    from .needle import cell_id
    from .typed_reactions import physical_melee_reach

    feet = (physical_melee_reach(engine, actor) or 5) if spec["ask_place"] == "reach" else int(spec["ask_place"])
    taken = (set() if spec.get("under") else {tuple(cell) for cell in engine._occupied_cells_except(actor.entity_id)} | {(actor.position.x, actor.position.y)}) | {
        (c.x, c.y) for old in owned(engine, actor, spec["name"] if (spec.get("wall") or {}).get("touching") else _kind(spec)) for c in old.affected_cells}
    return feet, {cell_id(cell): cell for cell in engine.grid.cells_in_radius(actor.position, feet // engine.grid.square_size_ft)
                  if (cell.x, cell.y) not in taken and engine.grid.in_bounds((cell.x, cell.y))
                  and (not spec.get("visible") or engine._line_of_sight_actor_to_cell(actor, cell))}


def _asked_place(ctx: Any, spec: dict[str, Any], left: int = 1) -> Position | None:
    """Where its user lays an area on the ground when no button aims it ("at the start of each of your turns, place ..."):
    ``visible`` requires line of sight. ``ask_place`` is how far from its user in feet, or "reach"; ``unoccupied`` leaves out the places where the area would hold a creature.
    ``under``: also where somebody stands, first under "ally". ``left``: so many are still to be laid. A line runs across the way from its user, ``size_ft`` long."""
    from .gate2_engine import MOVE_QUESTION
    from .needle import cell_id
    from .save_context import pick

    engine, actor = ctx.engine, ctx.actor
    feet, cells = places(engine, actor, spec)
    foes = [other for other in engine.state.actors.values() if other.active and opposed(other, actor)]
    near = [other.position for other in engine.state.actors.values() if other.active and not opposed(other, actor)] if spec.get("under") == "ally" else [foe.position for foe in foes]
    if ground := (spec.get("wall") or {}).get("touching"):
        base = [p for z in owned(engine, actor, ground) for p in z.affected_cells]
        cells = {key: p for key, p in cells.items() if any(engine.grid.distance_ft(p, q) <= 5 for q in base)
                 and len(wall_cells_for(engine, actor, p, spec["size_ft"])) == spec["size_ft"] // 5}
    if spec.get("unoccupied"):  # nobody stands in the area it would fill
        there = [other.position for other in engine.state.actors.values() if other.active]
        cells = {key: cell for key, cell in cells.items() if all(engine.grid.distance_ft(cell, one) > spec["size_ft"] for one in there)}
    order = sorted(cells, key=lambda key: (min((engine.grid.distance_ft(cells[key], one) for one in near), default=0), key))
    if spec.get("joins") and not spec.get("under"):  # first where its lines run over the most enemies
        best = [cell_id(cell) for cell in joined_areas.best_ends(engine, actor, _kind(spec), spec["joins"]["feet"], list(cells.values()), foes, left)[0]]
        order = [*best, *(key for key in order if key not in best)]
    name = str(spec["name"])
    chosen = pick(engine, actor, MOVE_QUESTION + "place", name, order, subject=actor, preferred=order[:1], optional=True,
                  labels={key: f"Put it at {cell.x},{cell.y}" for key, cell in cells.items()},
                  prompt=f"{actor.display_name} — {name}: {spec.get('asks') or 'choose a space'} within {feet} feet.")
    return cells[chosen[0]] if chosen else None


def _most(ctx: Any, spec: dict[str, Any]) -> int:
    """How many of this area its owner may have at once: a number, or a formula with its printed least."""
    most = spec.get("at_once")
    return 1000 if not most else max(int(spec.get("at_least") or 1), ctx.formula(most))


def _kinds(area: dict[str, Any]) -> list[str]:
    """What an area counts as besides its own name (its spec or its stored profile): one kind, or several."""
    named = (area.get("profile") or {}).get("counts_as") or []
    return [named] if isinstance(named, str) else named


def _kind(area: dict[str, Any]) -> str:
    return next(iter(_kinds(area)), str(area.get("name") or "").lower())


def severity(engine: Any, zone: ZoneState, creature: ActorState) -> int:
    """How severe this weather is to the creature: its own Severity, less what shelters the creature from it."""
    from .typed_executor import condition_rules

    if creature.entity_id in zone.trigger_profile.get("sheltered_ids", ()):
        return 0
    return int((zone.trigger_profile.get("profile") or {}).get("severity") or 0) - max(
        (int(rule.get("weather_shelter") or 0) for rule in condition_rules(creature)), default=0)


def _limited(engine: Any, actor: ActorState, source: str, spec: dict[str, Any]) -> list[ZoneState]:
    """The areas that count against ``at_once``: the owner's that have a limit themselves, of this ability (any button of it) or this kind."""
    kind = _kind(spec)
    ability = source.partition("+")[0]
    return [old for old in typed_zones(engine) if old.owner_id == actor.entity_id and old.trigger_profile.get("at_once")
            and (old.source_definition_id.partition("+")[0] == ability or kind and kind in ground_names(old) - {str(name).lower() for name in old.trigger_profile.get("talents") or ()})]


def _create(ctx: Any, spec: dict[str, Any], center: Position) -> ZoneState | None:
    """An area with ``also_at`` can spread from a marked place to the others near a field, e.g. within 60 feet.
    A marked area with mark_limit (e.g. "pb") shares its slots with marks on creatures."""
    engine, actor = ctx.engine, ctx.actor
    if spec.get("mark_limit"):
        from .mark_limits import _mark_id, reserve_mark_slot
        if not reserve_mark_slot(ctx, {_mark_id(spec["mark"], actor.entity_id)}, ctx.formula(spec["mark_limit"])):
            return None
    zone_id = f"zone:typed:{actor.entity_id}:{engine.state.event_sequence + 1}"
    wall = spec.get("wall")
    if spec.get("menu_parts"):
        from . import effect_eligibility as menus  # the parts a choose-N menu's picked options give the area (combat/effect_eligibility.py)

        spec = menus.zone_parts(ctx, spec)
    spec = _shaped(ctx, spec)
    if (spec.get("centre_object") or {}).get("pool"):  # its Hit Points are a pool of its owner's, and stay lost when it is taken up again
        spec = {**spec, "centre_object": {**spec["centre_object"], "hp": actor.resources[spec["centre_object"]["pool"]]}}
    if "reach_plus_ft" in spec:  # an aura of "melee reach + 10 ft"
        from .typed_reactions import physical_melee_reach

        spec = {**spec, "size_ft": (physical_melee_reach(engine, actor) or 5) + int(spec["reach_plus_ft"])}
    if spec.get("trap"):
        spec = traps.shaped(engine, actor, spec, int(ctx.numbers.get("cl") or 1))
        spec = traps.armed(ctx, spec)
        if spec is None:
            return None
        traps.make_room(engine, actor, int(ctx.numbers["pb"]), spec["trap"], spec["name"])
    zone = prospective_zone(ctx, spec, center, zone_id=zone_id)
    from .effect_cover import anchored_wall
    anchored = anchored_wall(zone, ctx)  # a wall placed against a surface or between solid anchors
    if anchored is not None:
        zone = anchored
    from .borrowed_abilities import ready_casts
    for trigger in zone.trigger_profile["triggers"]:
        packet = trigger.get("effects")
        if packet and not trigger.get("who"):
            # Bind the common scope once. The packet runs on one entrant, not a second area.
            trigger["who"] = trigger_who(packet)
            scopes = {row.get("applies_to") for row in packet}
            if scopes == {"other_creatures_in_area"}:
                trigger["exclude_owner"] = True
            if len(scopes) == 1 and scopes <= {"enemies_in_area", "allies_in_area", "creatures_in_area", "other_creatures_in_area"}:
                for row in packet:
                    row.pop("applies_to", None)
    ready_casts(ctx, zone.trigger_profile["triggers"])
    # Choose once at placement, not every time a creature crosses the boundary.
    profile = zone.trigger_profile
    for part in (profile, *profile.get("modes", {}).values()):
        for row in (part.get("profile", {}), *part.get("inside", []), *part.get("triggers", [])):
            if choice := row.get("preselect"):
                field = choice["field"]
                if field not in profile:
                    profile[field] = viewer_choices(ctx, row)
    if name := (wall or {}).get("release_prepared"):
        from .borrowed_abilities import prepared_actions, _pick
        copies = prepared_actions(engine, actor, name)
        chosen = _pick(ctx, [engine.action_catalog[k] for k in copies], name)
        if not chosen:
            return None
        held = copies[chosen.source_definition_id]
        zone.trigger_profile["stored_cast"] = chosen.source_definition_id.split(chosen.owner_id + ".", 1)[1]
        engine._remove_condition_instance(engine.state.actors[chosen.owner_id], held.instance_id, ctx.source)
    if spec.get("facets"):
        joined_areas.dress(ctx, zone, spec)
    if (cells := joined_areas.followed(engine, actor.entity_id, spec)) is not None:
        zone.affected_cells, zone.trigger_profile["shape"] = cells, "painted"  # that ground only, whatever the shape of the ability
    if wall:
        clear_wall_plan(engine, actor, ctx.source)  # the points it laid out are used up
    from .action_geometry import here
    for greater in (here(engine, actor) if spec["part_of_area"] == "here" else owned(engine, actor, spec["part_of_area"]))[:1] if spec.get("part_of_area") else ():
        zone.trigger_profile["depends_on" if spec.get("blessing_of") else "with_area"] = greater.zone_id  # a section of a greater work falls with it
    if spec.get("at_once"):  # how many of this area its owner may have: the oldest makes room
        mine = _limited(engine, actor, ctx.source, spec)
        too_many = max(0, len(mine) + 1 - _most(ctx, spec))
        for old in _given_up(ctx, mine, too_many) if too_many and spec.get("replaces") == "choice" else mine[:too_many]:
            _give_up(engine, actor, old)
    if spread := spec.get("also_at"):
        from .action_geometry import mark_cells, record_for
        from .save_context import pick
        places = mark_cells(engine, actor, spread["mark"])
        for field in owned(engine, actor, spread["near"])[:1]:
            nodes = [p for p in places if p != center and engine.grid.distance_ft(field.center, p) <= spread["within_ft"]]
            if nodes and record_for(engine, actor) and center in places and pick(engine, actor, "also_at", ctx.action.display_name, [spread["mark"]], subject=actor, preferred=[spread["mark"]]):
                zone.affected_cells = tuple(dict.fromkeys((*zone.affected_cells, *(cell for p in nodes for cell in _cells(engine, p, spec)))))
                zone.trigger_profile["shape"] = "painted"
    others = _other_areas(ctx, spec, zone) if spec.get("second_area") else []
    if wall and wall.get("ring") == "outside" and "keys" not in profile:  # a wall around the area: the ground within it is an area of its own
        others.append(prospective_zone(ctx, {**spec, "wall": None}, center, zone_id=f"zone:typed:{actor.entity_id}:{engine.state.event_sequence + 2}"))
    if any((row.get("rule", {}).get("save_to_cross") or {}).get("cultivation_action") for row in profile.get("inside", ())):
        from .inner_land import meet
        if not meet(engine, actor, zone):
            return None
    if (profile.get("profile") or {}).get("key_limit") and not keyed_fields.open_field(ctx, zone):
        return None
    engine.state.zones[zone.zone_id] = zone
    if any(e.get("type") == "ring_step" for t in profile["triggers"] for e in t.get("effects") or ()):
        from .trades.formations import DIRECTIONS
        from .save_context import pick
        direction, = pick(engine, actor, "slide", "Slide direction", list(DIRECTIONS), subject=actor, optional=False)
        profile["slide"] = DIRECTIONS.index(direction)
    if ctx.typed.get("ring_choice") or (profile.get("profile") or {}).get("territory"):
        from .formation_gates import open_ring
        open_ring(ctx, zone)
    engine._append_event("ZONE_CREATED", ctx.source, actor_id=actor.entity_id, payload={"zone": zone.model_dump(mode="json")})
    if "keys" in profile:
        keyed_fields.arrive(engine, zone)
    conc = actor.concentration
    if zone.concentration_link and conc is not None and conc.source_definition_id == ctx.source:
        if conc.zone_id and conc.zone_id in engine.state.zones and conc.zone_id != zone.zone_id:
            remove(engine, engine.state.zones[conc.zone_id], "REPLACED")
        conc.zone_id = zone.zone_id  # ending the Concentration removes the zone (gate2_engine._end_concentration)
    for other in others:
        engine.state.zones[other.zone_id] = other
        engine._append_event("ZONE_CREATED", ctx.source, actor_id=actor.entity_id, payload={"zone": other.model_dump(mode="json")})
    if wall or opened_cells(zone) or (zone.trigger_profile.get("profile") or {}).get("opens_lesser_walls"):
        sync_walls(engine)
    sync_inside(engine, ctx.source)
    for made in (zone, *others):  # trigger "created": what it does at once to whoever it closes around
        for creature in list(engine.state.actors.values()):
            if _inside(engine, creature, made):
                fire_trigger(engine, made, creature, "created")
    if spec.get("trap"):
        traps.set_down(engine, actor, zone)
    from .typed_reactions import on_creature_event

    on_creature_event(engine, actor, "area_made", source_id=ctx.source, typed=ctx.typed)
    return zone


def _give_up(engine: Any, actor: ActorState, zone: ZoneState) -> None:
    """An area that makes room for a new one goes, and the Concentration on it with it."""
    states = [state for _, state in concentration.held(actor)] + ([actor.concentration] if actor.concentration else [])
    for state in states:
        if state.zone_id == zone.zone_id:
            concentration.end_copy(engine, actor, state.started_sequence, "REPLACED")
    remove(engine, zone, "REPLACED")


def _given_up(ctx: Any, mine: list[ZoneState], count: int) -> list[ZoneState]:
    """Which of its areas the owner gives up for the new one ("replaces": "choice"); the oldest when it has no wish."""
    from .save_context import pick

    labels = {zone.zone_id: f"{zone.trigger_profile['name']} at {zone.center.x},{zone.center.y}" for zone in mine}
    chosen = pick(ctx.engine, ctx.actor, "area_replaced", ctx.action.display_name, list(labels), subject=ctx.actor, labels=labels,
                  preferred=list(labels)[:count], maximum=count, minimum=count, optional=False, choose="Choose which one goes." if count == 1 else f"Choose which {count} go, in order.")
    return [ctx.engine.state.zones[key] for key in chosen]


def _other_areas(ctx: Any, spec: dict[str, Any], first: ZoneState) -> list[ZoneState]:
    """The separate other pieces of an area, where its user puts them. ``second_area``: {"size_ft" or "size_ft_by_cl" (a wall's length),
    "within_ft" of the first, "shape" (a cube), "count" of further pieces (1, or "pb-1") or "in_all" pieces with the first, "apart_ft" from each other, "at_middle": on the first one's own middle, "each" (what the pieces are, where the
    first is only the field they stand in)}. Each is the same area in every other way and ends with the first."""
    from .gate2_engine import MOVE_QUESTION, _legal_center
    from .needle import cell_id
    from .save_context import pick

    engine, piece = ctx.engine, spec["second_area"]
    size = piece.get("size_ft") or next(feet for low, high, feet in piece["size_ft_by_cl"] if low <= int(ctx.numbers["cl"]) <= high)
    reach = piece.get("within_ft", 0) // engine.grid.square_size_ft
    foes = [other.position for other in engine.state.actors.values() if other.active and opposed(other, ctx.actor)]
    name = str(spec.get("name") or ctx.action.display_name)
    plain = {**{key: value for key, value in spec.items() if key not in ("second_area", "blocks", "becomes", "at_once")}, "size_ft": size, "shape": piece.get("shape", "cube"),
             **({"inside": [], "triggers": [], "difficult": None, **piece["each"]} if piece.get("each") else {})}
    placed: list[ZoneState] = []
    further = ctx.formula(piece["in_all"]) - 1 if "in_all" in piece else ctx.formula(piece.get("count", 1))
    for number in range(2, further + 2):
        taken = {(cell.x, cell.y) for zone in (first, *placed) for cell in ((zone.center,) if piece.get("shape") else zone.affected_cells)}
        around = first.affected_cells if reach < max(engine.grid.width, engine.grid.height) else first.affected_cells[:1]
        cells = {cell_id(first.center): first.center} if piece.get("at_middle") else {
            cell_id(cell): cell for near in around for cell in engine.grid.cells_in_radius(near, reach)
                 if (cell.x, cell.y) not in taken and _legal_center(engine, cell)
                 and all(engine.grid.distance_ft(cell, other.center) >= piece.get("apart_ft", 0) for other in placed)}
        order = sorted(cells, key=lambda key: (min((engine.grid.distance_ft(cells[key], foe) for foe in foes), default=0), key))
        chosen = order if piece.get("at_middle") else pick(engine, ctx.actor, f"{MOVE_QUESTION}second_area:{number}", name, order, subject=ctx.actor, preferred=order[:1], optional=True,
                      labels={key: f"Put it at {cell.x},{cell.y}" for key, cell in cells.items()},
                      prompt=f"{ctx.actor.display_name} — {name}: put number {number} within {piece['within_ft']} feet of the first.")
        if not chosen:
            break
        other = prospective_zone(ctx, plain, cells[chosen[0]], zone_id=f"zone:typed:{ctx.actor.entity_id}:{engine.state.event_sequence + number}")
        other.concentration_link = False
        other.trigger_profile["with_area"] = first.zone_id
        placed.append(other)
    return placed


def prospective_zone(ctx: Any, spec: dict[str, Any], center: Position, *, zone_id: str | None = None, preview: bool = False) -> ZoneState:
    """Pure zone construction shared by actual placement and area-safety previews.

    A line with ``height_ft: 30`` fills those columns up to its height.
    The caller supplies the effective shape/spec. No payment, event or state
    mutation occurs; geometry, source provenance and recipient predicates match
    the zone that creation commits. "deals" keeps a named damage type (e.g. {"blade": "fire"}) on this area.
    """
    engine, actor = ctx.engine, ctx.actor
    from .action_geometry import point, record_for
    origin = point(engine, actor)
    if (spec.get("profile") or {}).get("grow_on_difficult") and (center.x, center.y) in difficult_cells(engine, actor):
        spec = {**spec, "size_delta_ft": spec["profile"]["grow_on_difficult"]}
    if extra := (spec.get("profile") or {}).get("summon_inside"):  # projected from a summoned creature
        body = engine.state.actors.get((record_for(engine, actor) or {}).get("id"))
        if body and body.summon:
            spec = {**spec, "inside": [*spec["inside"], *extra]}
    zone_id = zone_id or f"zone:typed:{actor.entity_id}:{engine.state.event_sequence + 1}"
    duration = spec.get("duration") or {}
    wall = spec.get("wall")
    if wall and wall.get("on_open"):
        wall = {**wall, "aim": {"x": 2 * center.x - origin.x, "y": 2 * center.y - origin.y}}
    from .source_compilation import sees_own_areas

    # For a preview the compiled source and artwork are read-only. Only a
    # placed area needs to capture the activation's numbers and own its art.
    source_profile = spec.get("source_profile") if preview else zone_sources.capture(spec.get("source_profile"), ctx.numbers)
    visual = spec.get("visual") or {"material": "generic"}
    inside = [*(spec.get("inside") or []), *((wall or {}).get("inside") or [])]
    zone = ZoneState(
        zone_id=zone_id, source_definition_id=ctx.source, owner_id=actor.entity_id, center=center,
        radius_cells=0 if wall else max(0, spec_size_ft(spec) // engine.grid.square_size_ft), affected_cells=(),
        concentration_link=bool(duration.get("concentration")) and not _leaves_with_its_creature(ctx, spec), duration_rounds=_duration_rounds(duration),
        created_round=engine.state.round_number,
        trigger_profile={"kind": KIND, "name": spec.get("name"), "terrain": list(spec.get("terrain") or []),
                         **({"domain": dict(spec["domain"])} if "domain" in spec else {}),
                         **({"ability": spec["ability"]} if spec.get("ability") else {}),
                         **({"clock_actor": ctx.target.entity_id, "start_of_owner_turn": ctx.target.turns_started + 1}
                            if duration.get("kind") == "until_start_of_its_next_turn" else {}),
                         **({"end_after_owner_turn": actor.turns_started + 1}
                            if duration.get("kind") == "until_end_of_your_next_turn" else {}),
                         "difficult": spec.get("difficult"), "obscured": spec.get("obscured"), "color": spec.get("color"),
                         "follows_owner": bool(spec.get("follows_owner")), "shape": spec.get("shape"), "size_ft": spec.get("size_ft"),
                         # General zone fields, each read once in this module and inert when absent: the creature it
                         # rides (follow), a lifetime no round count ends (expire_owned_zones), a recorded size change
                         # (area_cells), who sees through it and a one-way vantage (_blocks reads the last two).
                         **({"anchor_id": anchor} if (anchor := _anchor_id(ctx, spec)) else {}),
                         **({"until_cleared": 1} if spec.get("until_cleared") else {}),
                         **({"trap": dict(spec["trap"])} if spec.get("trap") else {}),  # combat/traps.py
                         **({"seal": spec["seal"]} if spec.get("seal") else {}),  # the door it holds shut (object_interaction.seals)
                         **({"size_delta_ft": int(spec["size_delta_ft"])} if spec.get("size_delta_ft") else {}),
                         **({"size_while": copy.deepcopy(spec["size_while"])} if spec.get("size_while") else {}),  # _resize
                         **({key: copy.deepcopy(spec[key]) for key in ("modes", "mode", "modes_while", "overlap", "lasts_while") if spec.get(key)}),  # _remode
                         **({"lightly_obscured_viewer_ids": list(spec["lightly_obscured_viewer_ids"])}
                            if spec.get("lightly_obscured_viewer_ids") else {}),
                         # Creatures preselected as exempt from this area's inside rules (choose_viewers
                         # writes the same field from a row's preselect; continuous_rule_applies reads it).
                         **({"exempt_ids": list(spec["exempt_ids"])} if spec.get("exempt_ids") else {}),
                         **({"spared_ids": ctx.typed["_spared_ids"]} if ctx.typed.get("_spared_ids") else {}),
                         **({"owner_sees": True} if spec.get("owner_sees") or sees_own_areas(engine, actor, ctx.source) else {}),
                         # The mark this place bears: what starts from that mark may start here (action_geometry.origins).
                         **({"mark": spec["mark"]} if spec.get("mark") else {}),
                         **({"becomes": copy.deepcopy(spec["becomes"])} if spec.get("becomes") else {}),
                         **({"team_sees": True} if spec.get("team_sees") else {}),
                         **({"at_once": spec["at_once"]} if spec.get("at_once") else {}),
                         **{key: spec[key] for key in ("closed_in", "along", "along_ft", "around") if spec.get(key)},
                         **{key: spec[key] for key in ("line", "sections") if spec.get(key)},  # joined_areas.stepped, effect_cover.stats
                         **({"divides": dict(spec["divides"])} if spec.get("divides") else {}),  # combat/divisions.py
                         **({"keeps_objects": dict(spec["keeps_objects"])} if spec.get("keeps_objects") else {}),  # objects._kept
                         **({"joins": dict(spec["joins"])} if spec.get("joins") else {}),  # lines to its owner's others (joined_areas)
                         **({"shots": dict(spec["shots"])} if spec.get("shots") else {}),  # attack_modes.crossing_modes
                         **({"shot_cover": copy.deepcopy(spec["shot_cover"])} if spec.get("shot_cover") else {}),  # attack_modes.crossing_cover
                         **({"height_ft": spec["height_ft"]} if spec.get("height_ft") is not None else {}),
                         # A line laid by hand lies across the way from its user: its own squares count, not a ray from the user (spatial_areas).
                         **({"footprint_height_ft": spec["height_ft"]} if (spec.get("ask_place") or spec.get("shape") == "line") and "height_ft" in spec else {}),
                         **({"leash_ft": int(spec["leash_ft"])} if spec.get("leash_ft") else {}),
                         **({"leash_from": spec["leash_from"]} if spec.get("leash_from") else {}),
                         **({"serves_as": spec["serves_as"]} if spec.get("serves_as") else {}),  # gate2_engine._areas_of
                         # General cone geometry choice survives projection and reload.
                         **({'include_origin': 1} if spec.get('include_origin') else {}),
                         **({"blocks": int(spec["blocks"]),
                             "blocks_along": run_axis(center, origin)} if int(spec.get("blocks") or 1) > 1 else {}),
                         **({"area_vertex": [actor.position.x, actor.position.y, actor.position.z],
                             "width_ft": spec.get("width_ft")} if spec.get("shape") in {"line", "cone"} else {}),
                         **({"spreads": True} if spec.get("spreads") else {}),
                         **({"holds_marks": list(spec["holds_marks"])} if spec.get("holds_marks") else {}),
                         # A small placed thing in its middle square with its own AC and hit points: destroyed, the area ends (combat/effect_cover.py).
                         **({"centre_object": {**spec["centre_object"], "scope": "section" if spec["centre_object"].get("posts") else "wall"}} if spec.get("centre_object") else {}),
                         **({"dispels": copy.deepcopy(spec["dispels"])} if spec.get("dispels") else {}),
                         **({"suppresses": copy.deepcopy(spec["suppresses"])} if spec.get("suppresses") else {}),
                         **({'opening_width_milliinch':spec['opening_width_milliinch']} if spec.get('opening_width_milliinch') is not None else {}),
                         # A shape laid down at its aim point keeps that placement in the saved fight, so a reloaded
                         # or re-centered area covers the same squares it did when it was cast (a plain 1, never a
                         # float or object: the fight state is JSON-canonical).
                         **({"placed": 1} if spec.get("placed") else {}),
                         # A preview only reads the rules. A placed zone owns its copy.
                         "triggers": (spec.get("triggers") or []) if preview else copy.deepcopy(spec.get("triggers") or []),
                         "move_through": spec.get("move_through"), "talents": list(spec.get("talents") or []),
                         "inside": inside if preview else copy.deepcopy(inside),
                         **({"modified_by": list(spec["modified_by"])} if spec.get("modified_by") else {}),
                         **({"inside_text": list(spec.get("inside_text") or [])} if spec.get("inside_text") else {}),
                         "augments": str((ctx.typed.get("modifier") or {}).get("name") or "").split(" + ") if ctx.typed.get("augments") else [],
                         # The same augments as mechanic ids, so a reader (a plug-in's zone_visual, a client)
                         # can tell which typed rows shaped the area without matching the display names above.
                         "augment_ids": [str(key) for key in ctx.typed.get("augments") or []],
                         **({"deals": spec["deals"]} if spec.get("deals") else {}),
                         "visual": visual if preview else copy.deepcopy(visual),
                         # A plug-in's own configuration for this area (the material a Ward excludes, the families it
                         # repels). A plain JSON dict copied onto the zone and recorded by the ZONE_CREATED event like
                         # every other profile field, so a saved fight reloads with it; absent for every other area.
                         **({"profile": copy.deepcopy(spec["profile"])} if isinstance(spec.get("profile"), dict) else {}),
                         "numbers": dict(ctx.numbers), **({"wall": dict(wall)} if wall else {}),
                         **({"source_profile": source_profile} if source_profile is not None else {})},
    )
    if preview and (spec.get("profile") or {}).get("key_limit"):
        zone.trigger_profile["keys"] = [a.entity_id for a in engine.state.actors.values()
                                        if a.active and a.team_id == actor.team_id][:spec["profile"]["key_limit"]]
    # Safety only asks who is inside. Native volumes answer without drawing the map projection.
    if preview and uses_shape(zone):
        return zone
    # Exact cells are a public geometry seam for effects whose area follows an
    # existing footprint. The caller supplies Position values; they are saved
    # with the zone and participate in the same suppression and terrain rules.
    sized = {**spec, "size_ft": spec_size_ft(spec)}
    cells = (tuple(spec["cells"]) if spec.get("cells") is not None else
        tuple(dict.fromkeys(Position(x=x, y=y) for one, two in zip(ctx.targets, ctx.targets[1:]) for x, y in engine.grid.ray_cells(one.position, two.position)))
        if spec.get("shape") == "between" else  # the straight lines from each of its targets to the next
        _walked_cells(ctx, spec) if spec.get("shape") == "path" else
        tuple(Position(x=x, y=y, z=origin.z) for x, y in engine.grid.ray_cells(origin, center)) if wall and wall.get("span") else
        wall_cells_for(engine, actor, center, spec_size_ft(spec), int(wall.get("thick_ft") or 5), course=wall.get("course")) if wall and not wall.get("ring") else
        _cells(engine, center, sized, origin))
    if wall and wall.get("ring"):
        cells = _edge(engine, cells) if wall["ring"] != "outside" else tuple(
            cell for cell in _edge(engine, _with_border(engine, cells)) if (cell.x, cell.y) not in {(own.x, own.y) for own in cells})
    zone.affected_cells = cells
    return zone


# ------------------------------------------------------------------ the talents that shape an area, and what it does inside
SHAPING = "condition:typed.shaping"
ZONE_EFFECT = "condition:typed.zone_effect"


def shaping_of(actor: ActorState, family: str) -> list[str] | None:
    """The talents its user chose for this kind of area ("Shape Darkness"), or None when it has not chosen."""
    for condition in actor.conditions.values():
        if condition.condition_id == SHAPING and (condition.data or {}).get("zone") == family:
            return list((condition.data or {}).get("talents") or [])
    return None


def shape_costs(spec: dict[str, Any], talents: list[str]) -> dict[str, int]:
    """What the chosen talents cost on top of the area itself (Pitch Black: "Pay the normal CP cost of every applied
    talent", and its own 1 CP)."""
    shapes = spec.get("shapes") or {}
    rows = [row for talent in talents for row in (shapes.get(talent) or {}).get("costs") or []]
    if len(talents) > 1:
        rows += list((spec.get("pair") or {}).get("costs") or [])
    need: dict[str, int] = {}
    for resource, amount in rows:
        need[str(resource)] = need.get(str(resource), 0) + int(amount)
    return {resource: amount for resource, amount in need.items() if amount}


def uses_default_shape(engine: Any, actor: Any) -> bool:
    """Only an explicitly AI-controlled caster (or its companion) gets an unchosen talent."""
    modes = getattr(engine, "typed_control_modes", {}) or {}
    owner = actor.owner_id if not actor.primary_combatant else None
    return modes.get(owner or actor.entity_id) == "LOCAL_AUTO"


def _shaped(ctx: Any, spec: dict[str, Any]) -> dict[str, Any]:
    """An area with the talents that change it (Numbing Darkness); Pure Darkness and Pitch Black
    combine with any of the others. "Only one Darkness talent normally modifies
    one Darkness area" -- the user's choice (Shape Darkness), or the compiler's default for an unchosen AI caster; Pitch
    Black adds Pure Darkness to one other. Their costs are paid here; a choice it cannot afford leaves the area plain."""
    from .action_geometry import record_for
    from .save_context import pick

    if spec.get("shapes") and (count := (record_for(ctx.engine, ctx.actor) or {}).get("free_shapes")):
        labels = {key: row["name"] for key, row in spec["shapes"].items() if key not in (spec.get("bars_shapes") or [])}
        choices = pick(ctx.engine, ctx.actor, "choice:shape", spec["name"], list(labels), subject=ctx.actor, labels=labels,
                       preferred=list(labels)[:count], maximum=count, minimum=0)
        return shaped_spec(ctx.engine, ctx.actor, spec, free=choices)[0]
    shaped, need = shaped_spec(ctx.engine, ctx.actor, spec)
    if (price := spec.get("reversible")) and ctx.actor.resources.get("resource:core.qi", 0) >= price and pick(
            ctx.engine, ctx.actor, "reverse", spec["name"], ["Reversible"], labels={"Reversible": f"Reversible (+{price} CP)"},
            subject=ctx.actor, preferred=["Reversible"]):
        ctx.engine._spend_resource(ctx.actor, "resource:core.qi", price, ctx.source)
        shaped = {**shaped, "profile": {**shaped.get("profile", {}), "reversible": True}}
    for resource, amount in need.items():
        ctx.engine._spend_resource(ctx.actor, resource, amount, ctx.source)
    return shaped


def shaped_spec(engine: Any, actor: Any, spec: dict[str, Any], *, free=None) -> tuple[dict[str, Any], dict[str, int]]:
    """Pure selected/default zone talents and their affordable additional costs.

    Shared by creation and area-safety previews. The caller accounts for
    activation costs before querying; this function never spends or mutates.
    """
    from .typed_executor import active

    shapes = spec.get("shapes") or {}
    if not shapes:
        return spec, {}
    chosen = free if free is not None else shaping_of(actor, str(spec.get("family") or ""))
    if chosen is None:
        chosen = (spec.get("default_shape") or []) if uses_default_shape(engine, actor) else []
    chosen = [talent for talent in chosen if talent in shapes and talent not in (spec.get("bars_shapes") or ())]
    pair = spec.get("pair") or {}
    if free is None and len(chosen) > 1 and pair.get("while"):  # any two, for nothing more, while its user is in that state
        if active(engine, actor, pair["while"]):
            spec = {**spec, "pair": None}
        elif not pair.get("any") and pair.get("with") not in chosen:
            chosen = chosen[:1]
    need = {} if free is not None else shape_costs(spec, chosen)
    if any(actor.resources.get(resource, 0) < amount for resource, amount in need.items()):
        chosen, need = [], {}
    if not chosen:
        return spec, {}
    rows = [shapes[talent] for talent in chosen]
    veil = next((row["obscured"] for row in rows if row.get("obscured") == "heavy"), None) or next((row["obscured"] for row in rows if row.get("obscured")), None)
    through = next((row["move_through"] for row in rows if row.get("move_through")), None)  # Shadow Slick
    # What the chosen talents' printed inside-clauses say (Pure Darkness's halved senses): text for the zone card, kept
    # apart from ``inside`` so it never becomes a condition on a creature (sync_inside reads that list).
    clauses = [clause for row in rows for clause in row.get("inside_text") or []]
    difficult = next((row["difficult"] for row in rows if row.get("difficult")), None)
    return {**spec, "talents": [row["name"] for row in rows], **({"difficult": difficult} if difficult and not spec.get("difficult") else {}),
            **({"obscured": veil} if veil and not spec.get("obscured") else {}),
            **({"move_through": through} if through else {}),
            **({"inside_text": clauses} if clauses else {}),
            "triggers": [*(spec.get("triggers") or []), *[trigger for row in rows for trigger in row.get("triggers") or []]],
            "inside": [*(spec.get("inside") or []), *[rule for row in rows for rule in row.get("inside") or []]]}, need


def prospective_effects(engine: Any, zone: ZoneState, creature: ActorState) -> list[list[dict[str, Any]]]:
    """Pure applicable delayed effect groups for area-safety placement risk.

    Use runtime immunity, ownership and per-trigger recipient gates. Each
    group represents a possible exposure, not every future turn summed.

    """
    # A surface-bound field cares about the aim's height. Its trigger radius
    # and other position-dependent tests still run for each individual aim.
    from .read_queries import invariant_query
    profile = zone.trigger_profile
    key = ('zone_subject', zone.source_definition_id, zone.owner_id, profile['name'],
           tuple(profile['terrain']), tuple(profile.get('spared_ids', ())), zone.center.z,
           id(creature), point(creature.position))
    if not invariant_query(engine, key, lambda: subject_allowed(engine, zone, creature), refs=(creature,)):
        return []
    groups = [trigger.get('effects') or [] for trigger in zone.trigger_profile.get('triggers') or []
              if _applies(engine, zone, creature, trigger)]
    rule = zone.trigger_profile.get('move_through')
    if rule and _applies(engine, zone, creature, rule):
        groups.append(_through_effects(rule))
    return groups


def current_inside_grants(engine: Any, actor: ActorState, word: str = "") -> dict[str, tuple[ZoneState, dict[str, Any]]]:
    """Pure continuous grants at the actor's current position, before reconciliation; with ``word`` only those whose rule says that word.

    Return zone/row pairs keyed like persisted zone-effect conditions. Apply the
    reconciler's geometry, active-actor, recipient, immunity and newest-copy
    policy without emitting events or reading stale inside conditions. Consumers
    may query during landed movement before sync_inside updates stored grants.

    Within one read-only query frame the answer for one unchanged projected
    creature is shared: several plug-in hooks ask this same question for the
    same square (terrain exemption, Speed, continuous effects). Held objects keep
    their identity alive for the frame, so a recycled id cannot alias a stale
    answer. Outside a query frame every call computes afresh.
    """
    key = ('zone_inside_grants', id(actor), point(actor.position), bool(actor.active), word)
    return shared_query(engine, key, lambda: _current_inside_grants(engine, actor, word), refs=(actor,))


def cut_off(engine: Any, zone: ZoneState, actor: ActorState) -> bool:
    """Condition rule ``cut_off``: a creature severed from its formation gains nothing from its allies' areas, and the areas
    that move with it give its allies nothing."""
    from .typed_executor import condition_rules

    owner = engine.state.actors.get(zone.owner_id)
    return owner is not None and owner is not actor and owner.team_id == actor.team_id and any(
        row.get("cut_off") for who in (actor, *([owner] if follows_now(engine, zone) else ())) for row in condition_rules(who))


def _current_inside_grants(engine: Any, actor: ActorState, word: str) -> dict[str, tuple[ZoneState, dict[str, Any]]]:
    newest: dict[tuple[str, str, str, str], tuple[int, ZoneState, dict[str, Any]]] = {}
    if actor.active:
        for zone in typed_zones(engine):
            rows = [row for row in zone.trigger_profile.get("inside") or () if not word or (row.get("rule") or {}).get(word)]
            if not rows:
                continue
            within = _inside(engine, actor, zone)
            rows = [row for row in rows if (_in_state(engine, engine.state.actors[zone.owner_id], actor, "inside " + row["throughout"])
                                         if row.get("throughout") else within or row.get("beside") and touches(engine, actor, [zone]))]
            if not rows:
                continue
            if cut_off(engine, zone, actor):
                continue
            order = int(zone.zone_id.rsplit(":", 1)[-1]) if zone.zone_id.rsplit(":", 1)[-1].isdigit() else 0
            technique = concentration.technique_of(engine, zone.source_definition_id)
            # Same technique's effect applies once, from its newest eligible copy.
            for row in rows:
                if not continuous_rule_applies(engine, zone, actor, row):
                    continue
                same = (zone.owner_id, zone.zone_id if row.get("condition_from_center") else row.get("of") or technique, str(row.get("id")), str(row.get("name")))
                if same not in newest or order > newest[same][0]:
                    newest[same] = (order, zone, row)
    return {f"{zone.zone_id}|{row.get('id')}": (zone, row) for _order, zone, row in newest.values()}


def sync_inside(engine: Any, source: str = "zone", *, removals_only: bool = False) -> None:
    """Reconcile continuous area effects, including nested ending cascades.

    A removal subscriber may reconcile again before its parent finishes. Mark
    that pass dirty and settle it afterward instead of replaying a stale plan.
    Individual effect endings use removals_only to retire obsolete membership
    without recreating a continuous effect that was deliberately suppressed or
    removed. Area/movement callers retain full reconciliation. A nested full
    request upgrades the pending pass. No pending state is serialized; errors
    unwind the owning transaction.
    """
    if getattr(engine, "_syncing_zone_inside", False):
        engine._zone_inside_dirty = True
        if not removals_only:
            engine._zone_inside_full = True
        return
    engine._syncing_zone_inside = True
    engine._zone_inside_full = not removals_only
    try:
        for _ in range(64):
            engine._zone_inside_dirty = False
            joined_areas.redraw(engine)
            _sync_inside_pass(engine, source, removals_only=not engine._zone_inside_full)
            if not engine._zone_inside_dirty:
                break
        else:
            from .control_flow import CheckpointError
            raise CheckpointError("Area effects did not settle; the action was cancelled.")
    finally:
        engine._syncing_zone_inside = False
        engine._zone_inside_dirty = False
        engine._zone_inside_full = False
    if not removals_only:
        from . import area_safety, suppression

        area_safety.standing_dispels(engine)
        suppression.standing(engine)


@contextmanager
def settling_after(engine: Any, source: str) -> Any:
    """What stands only "as long as it bears the mark" goes once this is over, not in the middle of it."""
    if getattr(engine, "_syncing_zone_inside", False):
        yield
        return
    engine._syncing_zone_inside, engine._zone_inside_dirty, engine._zone_inside_full = True, False, False
    try:
        yield
    finally:
        engine._syncing_zone_inside = False
    if engine._zone_inside_dirty:
        sync_inside(engine, source, removals_only=not engine._zone_inside_full)


def _ridden(engine: Any, zone: ZoneState) -> ActorState:
    """The creature the area rides, else its owner."""
    return engine.state.actors.get(zone.trigger_profile.get("anchor_id")) or engine.state.actors[zone.owner_id]


def _resize(engine: Any, zone: ZoneState) -> None:
    """"The aura increases to 20 feet" while its owner, or the creature it rides, is in a state: ``size_while`` [[state, feet], ...],
    the widest one that holds; "+10": that much more than its own size."""
    owner, profile = engine.state.actors[zone.owner_id], zone.trigger_profile
    grown = max((int(feet) - (0 if isinstance(feet, str) else profile["size_ft"]) for state, feet in profile["size_while"]
                 if _in_state(engine, owner, _ridden(engine, zone), state)), default=0)
    if grown == int(profile.get("size_delta_ft") or 0):
        return
    profile["size_delta_ft"] = grown
    zone.radius_cells = spec_size_ft(profile) // engine.grid.square_size_ft
    zone.affected_cells = _unsuppressed(zone, area_cells(engine, zone))
    engine._append_event("PASSIVE_TRIGGERED", zone.source_definition_id, actor_id=zone.owner_id,
                         payload={"zone_id": zone.zone_id, "zone_after": zone.model_dump(mode="json"), "history_hidden": 1})


def _remode(engine: Any, zone: ZoneState) -> None:
    """An area with several ``modes`` {word: {"name", "inside", "triggers", "difficult"}} does, besides its own rows, what the
    modes it projects say: its own ``mode``; or, while its owner is in a state of ``modes_while`` [[state, how], ...], "all" of
    them or those "shared" among its owner's areas of that ability."""
    owner, profile = engine.state.actors[zone.owner_id], zone.trigger_profile
    how = next((how for state, how in profile.get("modes_while") or () if _in_state(engine, owner, owner, state)), None)
    own = {profile["mode"]} if how is None else {other.trigger_profile["mode"] for other in typed_zones(engine) if other.owner_id == zone.owner_id
                                                 and other.trigger_profile.get("ability") == profile.get("ability") and other.trigger_profile.get("mode")}
    quiet = owner.turns_started < profile.get("quiet_until_turn", 0)  # carried too far this turn (bind_area)
    now = [word for word in profile["modes"] if (how == "all" or word in own) and not quiet]
    if now == profile.get("modes_now"):
        return
    plain = profile.setdefault("plain", {key: profile.get(key) for key in ("name", "inside", "triggers", "difficult")})
    rows = [profile["modes"][word] for word in now]
    profile.update(modes_now=now, name=f"{plain['name']}: {', '.join(row['name'] for row in rows) or 'silent'}",
                   difficult=next((row["difficult"] for row in rows if row.get("difficult")), plain["difficult"]),
                   **{key: copy.deepcopy([*(plain[key] or []), *(line for row in rows for line in row.get(key) or [])]) for key in ("inside", "triggers")})
    engine._append_event("PASSIVE_TRIGGERED", zone.source_definition_id, actor_id=zone.owner_id,
                         payload={"zone_id": zone.zone_id, "zone_after": zone.model_dump(mode="json"), "history_hidden": 1})


def bind_area(ctx: Any, row: dict[str, Any]) -> None:
    """"Bind one Vein Anchor to your Domain Armament": one of the user's areas called ``area`` rides its area ``onto`` from now on, or
    stays behind again. Carried more than ``still_ft`` in a turn, it projects none of its modes until its owner's next turn."""
    from .effect_kinds import republish
    from .save_context import pick

    engine, owner = ctx.engine, ctx.actor
    onto = next(iter(owned(engine, owner, row["onto"])), None)
    mine = {zone.zone_id: zone for zone in owned(engine, owner, row["area"])}
    if onto is None or not mine:
        return
    labels = {key: f"{'Set down' if zone.trigger_profile.get('anchor_id') else 'Bind'} the one at {zone.center.x},{zone.center.y}" for key, zone in mine.items()}
    chosen = pick(engine, owner, "choice:gate2.bind_area", ctx.action.display_name, list(labels), subject=owner, labels=labels, optional=True, preferred=[],
                  trigger=ctx.action.display_name)
    for key, zone in mine.items():
        if chosen and (key == chosen[0] or zone.trigger_profile.get("anchor_id") == onto.zone_id):  # one at a time
            profile = {name: value for name, value in zone.trigger_profile.items() if name not in ("anchor_id", "still_ft")}
            binds = key == chosen[0] and not zone.trigger_profile.get("anchor_id")
            zone.trigger_profile = {**profile, **({"anchor_id": onto.zone_id, "still_ft": row["still_ft"]} if binds else {})}
            if binds:
                zone.center = onto.center
                zone.affected_cells = area_cells(engine, zone)
            republish(engine, zone, ctx.source)


def set_area_mode(ctx: Any, row: dict[str, Any]) -> None:
    """"Change the Mode of one Vein Anchor within 120 feet": up to ``count`` (1) of the user's own areas with several modes that
    count as ``area``, each to a mode it does not have; "then": what the change of one brings.
    "to": "containment" sets that mode around the aimed creature and resolves "then" on the occupants."""
    from .effect_kinds import republish
    from .save_context import pick

    engine, owner = ctx.engine, ctx.actor
    mine = {zone.zone_id: zone for zone in owned(engine, owner, row["area"]) if zone.trigger_profile.get("modes")
            and (not row.get("to") or _inside(engine, ctx.target, zone)) and (not row.get("range_ft") or engine.grid.distance_ft(owner.position, zone.center) <= row["range_ft"])}
    for _number in range(min(len(mine), int(row.get("count") or 1))):
        labels = {f"{key}|{word}": f"The one at {zone.center.x},{zone.center.y}: {mode['name']}" for key, zone in mine.items()
                  for word, mode in zone.trigger_profile["modes"].items() if (word == row["to"] if row.get("to") else word != zone.trigger_profile["mode"])}
        chosen = pick(engine, owner, "choice:gate2.set_area_mode", ctx.action.display_name, list(labels), subject=owner, labels=labels, optional=True,
                      preferred=[], trigger=f"{ctx.action.display_name}: which one changes, and to what")
        if not chosen:
            return
        key, word = chosen[0].rsplit("|", 1)
        zone = mine.pop(key)
        zone.trigger_profile["mode"] = word
        republish(engine, zone, ctx.source)
        if row.get("then"):
            from .typed_executor import run_effects

            if row.get("to"):
                from dataclasses import replace
                ctx = replace(ctx, target=None, targets=[a for a in engine.state.actors.values() if a.active and _inside(engine, a, zone)])
            run_effects(ctx, row["then"])


def _sync_inside_pass(engine: Any, source: str, *, removals_only: bool) -> None:
    """What an area does to every creature inside it for as long as it stays there ("Creatures inside your Darkness have
    Disadvantage on Strength, Dexterity, and Constitution ability checks and saving throws"): a condition carrying that
    rule, added when a creature is inside and taken away when it leaves or the area ends. Called after anything moves,
    and whenever an area is made, moved or ended; each change is an event, so a reloaded fight has them too.
    The pure zone_subject_allowed veto also excludes continuous rows and their
    modifiers. Owning plug-ins call this reconciler when eligibility changes:
    only zone-derived effects are removed, and eligible effects resume once."""
    from . import speech
    from .cost_reductions import seal_cap
    for zone in typed_zones(engine):
        state = zone.trigger_profile.get("lasts_while")  # "as long as the creature it rides bears the Shroud"
        if state and not _in_state(engine, engine.state.actors[zone.owner_id], _ridden(engine, zone), state):
            remove(engine, zone, "DURATION_ENDED")
            continue
        if zone.trigger_profile.get("size_while"):
            _resize(engine, zone)
        if zone.trigger_profile.get("modes"):
            _remode(engine, zone)
    answers: dict = {}  # the areas are the same for every creature until something is recorded
    for actor in engine.state.actors.values():
        for iid, held in list(actor.conditions.items()):  # "until it leaves": lasts_inside names the area of whoever gave it
            area = (held.data or {}).get("lasts_inside")
            if area and (not any(_inside(engine, actor, zone) for zone in owned(engine, engine.state.actors[held.source_actor_id], area))
                         or held.data.get('voice') and speech.silenced(actor)):
                from .effect_endings import remove_instance

                remove_instance(engine, actor, "condition", iid, source)
            state = (held.data or {}).get("lasts_while")  # "as long as two of the Stones still stand around it"
            if state and iid in actor.conditions:
                from .effect_endings import remove_instance

                if not _in_state(engine, engine.state.actors[held.source_actor_id], actor, state):
                    remove_instance(engine, actor, "condition", iid, source)
        with read_frame(engine, answers):
            want = current_inside_grants(engine, actor)
        have = {str((condition.data or {}).get("key")): iid for iid, condition in actor.conditions.items() if "zone_modifiers" in condition.data}
        for key, iid in have.items():
            if key not in want:
                condition = actor.conditions.get(iid)
                if condition is None:
                    continue
                # Disarm membership before nested modifier/condition observers
                # reconcile this same area; keep the exact removed provenance.
                del actor.conditions[iid]
                for mid in condition.data.get("zone_modifiers") or []:
                    engine._remove_modifier_instance(actor, mid, condition.source_definition_id, actor_id=actor.entity_id,
                        payload={"modifier_id": mid, "reason": "LEFT_ZONE"})
                engine._append_event("CONDITION_REMOVED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                     payload={"condition_id": condition.condition_id, "instance_id": iid},
                                     _ended_effect=condition.model_dump(mode="json"))
        if removals_only:
            continue
        for key, (zone, row) in want.items():
            if key not in have and not any(c.data.get("key") == key and "zone_modifiers" in c.data
                                           for c in actor.conditions.values()):
                before = set(actor.modifiers)
                for modifier in row.get("modifiers") or []:
                    operation = modifier.get("operation", "SET")
                    if operation not in ("SET", "ADD"):
                        raise ValueError("Continuous area modifiers support SET or ADD only.")
                    engine._add_modifier(actor, zone.source_definition_id, modifier["field"], operation, modifier["value"],
                                         "WHILE_INSIDE_ZONE", expires_on="UNTIL_REMOVED",
                                         source_actor_id=zone.owner_id if operation == "ADD" else None)
                speeds = {name: engine._effective_speed(actor) if feet == "speed" else feet for name, feet in (row.get("speeds") or {}).items()}
                condition, rule = row.get("condition_from_center"), copy.deepcopy(row.get("rule") or {})
                seal_cap(rule, zone.trigger_profile.get("numbers") or {})
                engine._apply_condition(actor, "condition:typed." + condition if condition else ZONE_EFFECT,
                                        zone.source_definition_id, zone.owner_id, expires_on="UNTIL_REMOVED",
                                        data={"key": key, "zone_id": zone.zone_id, "name": row.get("name"), "reading": row.get("reading"),
                                              **({"avoid": zone.zone_id} if condition else {}),
                                              **speeds,  # "allies gain Swim 60 ft": {"swim_speed_ft": 60}; "speed" is its walking Speed
                                              "rule": rule, "muffles": bool(row.get("muffles")),
                                              "zone_modifiers": sorted(set(actor.modifiers) - before)})


def muffled(engine: Any, actor: ActorState) -> bool:
    """Whether it stands where sound is dimmed (Pure Darkness: "Wisdom (Perception) checks relying on hearing have
    Disadvantage")."""
    return any(condition.condition_id == ZONE_EFFECT and (condition.data or {}).get("muffles") for condition in actor.conditions.values())


def veiled_from_outside(engine: Any, viewer: ActorState, target: ActorState) -> bool:
    """Whether the target stands in an area that hampers seeing into it and the viewer stands outside that area."""
    return any(row.get("rule", {}).get("searched_from_outside") == "DISADVANTAGE" and not _inside(engine, viewer, zone)
               for zone, row in current_inside_grants(engine, target).values())


def feed_area(ctx: Any, eff: dict[str, Any]) -> None:
    """The user's newest ``area`` takes up to ``most`` of the user's small areas called ``with`` that lie in it or within
    ``within_ft`` of it; for each one the user picks what the area gains: ``grow_ft`` of radius, ``dice``
    more on its damage rolls, ``becomes`` (squares it leaves behind when it ends), or ``effects``. An option's ``most`` caps it."""
    from .effect_kinds import republish
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import run_effects

    engine = ctx.engine
    area = next(iter(owned(engine, ctx.actor, eff["area"])), None)
    if area is None:
        return
    gap = lambda zone: min(engine.grid.distance_ft(a, b) for a in zone.affected_cells for b in area.affected_cells)
    food = [zone for zone in owned(engine, ctx.actor, eff["with"]) if gap(zone) <= int(eff["within_ft"])]
    taken: dict[str, int] = {}
    profile = area.trigger_profile
    for eaten in food[:ctx.formula(eff["most"])]:
        left = {str(n): option for n, option in enumerate(eff["options"]) if taken.get(str(n), 0) < option.get("most", 99)}
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "feed_area", ctx.source, eaten.zone_id), ctx.actor, CHOICE + "feed_area", list(left),
                     labels={key: option["label"] for key, option in left.items()}, allow_decline=True, name=ctx.action.display_name,
                     prompt=f"What does this {eff['with']} give {eff['area']}?")
        if not picked:
            break
        option = left[picked[0]]
        taken[picked[0]] = taken.get(picked[0], 0) + 1
        remove(engine, eaten, "SPENT")
        if option.get("grow_ft"):
            profile = {**profile, "size_ft": int(profile["size_ft"]) + option["grow_ft"]}
            area.radius_cells += option["grow_ft"] // engine.grid.square_size_ft
            area.affected_cells = _cells(engine, area.center, {key: profile.get(key) for key in ("size_ft", "shape", "spreads")})
        if option.get("dice"):
            profile = {**profile, "triggers": _more_dice(profile.get("triggers"), option["dice"])}
        if option.get("becomes"):
            profile = {**profile, "becomes": {**option["becomes"], "squares": taken[picked[0]]}}
        area.trigger_profile = profile
        if option.get("effects"):
            run_effects(ctx, option["effects"])
    if taken:
        republish(engine, area, ctx.source)


def _more_dice(rows: Any, dice: dict[str, int]) -> Any:
    """The same effects with these dice of damage beside every damage roll."""
    if isinstance(rows, dict):
        return {key: _more_dice(value, dice) for key, value in rows.items()}
    if not isinstance(rows, list):
        return rows
    out: list[Any] = []
    for row in rows:
        out.append(_more_dice(row, dice))
        if isinstance(row, dict) and row.get("type") == "damage":
            out.append({**{key: value for key, value in row.items() if key not in ("dice_by_cl", "formula")}, "dice": dict(dice)})
    return out


def _release_wall(engine, zone, wall):
    """A breach lets a line out from the wall, away from its original maker."""
    from . import action_geometry, typed_executor
    from .event_filters import natural_ground

    row = wall["on_open"]
    if not any(natural_ground(engine, cell, row["ground"]) for cell in zone.affected_cells):
        return
    owner = engine.state.actors[zone.owner_id]
    action = _area_action(zone, owner)
    typed = {"numbers": zone.trigger_profile["numbers"], "area": row["area"], "effects": row["effects"], "duration": {"kind": "instant"}}
    with action_geometry.activate(engine, owner, zone.source_definition_id, {**action_geometry._area_origin(zone, None), "fixed": 1}, action=action):
        targets = typed_executor._area_targets(engine, owner, zone.center.model_copy(update=wall["aim"]), row["area"], typed=typed)
        ctx = typed_executor.Context(engine, owner, action, getattr(engine, "_active_intent", None), typed, targets, None, {})
        typed_executor.run_effects(ctx, copy.deepcopy(row["effects"]))


def remove(engine: Any, zone: ZoneState, reason: str) -> None:
    if not zone.active:
        return
    from .state_events import record_zone_update

    if reason == "DESTROYED" and (keys := zone.trigger_profile.get("replacements")):
        from .save_context import pick
        owner = engine.state.actors[zone.owner_id]
        eyes = {k: engine.state.zones[k] for k in keys if engine.state.zones[k].active and engine.state.zones[k].trigger_profile.get("eye")}
        choice = pick(engine, owner, "replace", "Replace the boundary Stone", list(eyes), subject=owner,
                      labels={k: f"{z.center.x},{z.center.y}" for k,z in eyes.items()}) if eyes else []
        if choice:
            eye = eyes[choice[0]]
            _recenter(engine, eye, zone.center, owner.entity_id)
            reshape(engine, eye, profile={"eye": None})
    others = []
    for row in list(engine.state.zones.values()):
        if row.active and row.trigger_profile.get("with_area") == zone.zone_id:
            others.append(row)
        elif row.active and row.trigger_profile.get("depends_on") == zone.zone_id:
            remove(engine, row, reason)
    if others and reason in ("SPENT", "DESTROYED"):  # one piece is gone: the next holds the rest, and the Concentration on them
        lead, held = others[0], engine.state.actors[zone.owner_id].concentration
        lead.concentration_link = zone.concentration_link
        if held is not None and held.zone_id == zone.zone_id:
            held.zone_id = lead.zone_id
        for row in others:
            row.trigger_profile["with_area"] = lead.zone_id if row is not lead else None
            record_zone_update(engine, row)
        others = []
    zone.active = False
    if "keys" in zone.trigger_profile:
        keyed_fields.close(engine, zone)
    if mark := zone.trigger_profile.get("mark"):
        from .typed_reactions import on_event
        on_event(engine, {"kind": "mark_removed", "actor": engine.state.actors[zone.owner_id], "mark": mark, "source_id": zone.source_definition_id})
    if reason in ("DISPELLED", "DESTROYED") and (wall := zone.trigger_profile.get("wall")) and wall.get("on_open"):
        _release_wall(engine, zone, wall)
    if zone.trigger_profile.get("maintains"):
        from .borrowed_abilities import let_go

        let_go(engine, zone, reason)
    engine._append_event("ZONE_REMOVED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone_id": zone.zone_id, "reason": reason})
    if opened_cells(zone) or (zone.trigger_profile.get("profile") or {}).get("opens_lesser_walls"):
        from .routes import close
        sync_walls(engine)
        close(engine, zone)
    # Native ending dispatch owns wall aftermath and inside reconciliation once.
    becomes = zone.trigger_profile.get("becomes")
    if becomes and reason not in ("REPLACED", "SPENT", "DISPELLED", "UNWOVEN"):  # its time or its Concentration ran out: what the area settles into
        whole = [(zone.center, zone.radius_cells * engine.grid.square_size_ft, zone.affected_cells)]
        near = sorted(zone.affected_cells, key=lambda cell: (engine.grid.distance_ft(zone.center, cell), cell.x, cell.y))
        for center, radius, cells in [(cell, 0, (cell,)) for cell in near[:becomes["squares"]]] if becomes.get("squares") else whole:
            create_patch(engine, owner_id=zone.owner_id, source=zone.source_definition_id, center=center, radius_ft=radius, cells=cells,
                         effect=becomes, numbers=zone.trigger_profile.get("numbers") or {})
    for other in others:
        remove(engine, other, reason)
    from .typed_executor import ride_inside

    ride_inside(engine, zone)
    if (stored := zone.trigger_profile.get("stored_cast")) and reason in ("DESTROYED", "DURATION_ENDED"):
        from .borrowed_abilities import cast_technique
        owner = engine.state.actors[zone.owner_id]
        action = _area_action(zone, owner)
        ctx = delayed_area_effect_context(engine, zone, owner, typed=zone.trigger_profile, owner=owner,
                                          action=action, intent=getattr(engine, "_active_intent", None), moment="ended")
        cast_technique(ctx, {"readied": stored, "panels": zone.affected_cells, "name": action.display_name, "paid": True})


def _breaks(engine: Any, zone: ZoneState, source: str) -> bool:
    """Whether a wall that something shatters outright falls: its owner may still turn that (effect_cover.withstands)."""
    from .effect_cover import hit_points_left, sections_of, stats, withstands

    if zone.trigger_profile.get("domain"):
        return False
    if stats(zone) is None:
        return True
    section = sections_of(zone)[0]
    return withstands(engine, zone, section, max(1, hit_points_left(zone, section)), source) >= hit_points_left(zone, section)


def shatter_barriers(ctx: Any, row: dict[str, Any]) -> None:
    """"Destroys non-Secret Barriers in its path": every wall raised in the fight that this technique's area touches falls,
    and so does every ordinary temporary barrier object there. ``everywhere``: the whole map; ``inside``: the user's areas of
    that name; ``below_cl``: only those whose maker's Cultivation Level is lower."""
    from . import object_rules, objects, typed_executor
    from .source_expressions import numbers_of
    from .observer_information import protected_power, stored_power

    engine, start = ctx.engine, ctx.actor.position
    aim = ctx.damage_cache.get("_checkpoint_aim") or (ctx.target.position if ctx.target else start)
    everywhere = row.get("everywhere")
    area = None if everywhere else {**(row.get("area") or ctx.typed["area"]), "spreads": True}  # the walls themselves do not stop it

    named = {(cell.x, cell.y) for zone in owned(engine, ctx.actor, row["inside"]) for cell in zone.affected_cells} if row.get("inside") else None

    def touched(cells: Any, reached: Any) -> bool:
        return everywhere or (reached() if named is None else any((cell.x, cell.y) in named for cell in cells))

    def falls(maker_id: Any) -> bool:
        maker = engine.state.actors.get(maker_id)
        return not (row.get("below_cl") and maker) or numbers_of(engine, maker).get("cl", 0) < ctx.numbers["cl"]

    for zone in list(engine.state.zones.values()):
        if (zone.active and zone.trigger_profile.get("wall")
                and not protected_power(*(stored_power(engine, zone.source_definition_id) or ({}, "")))
                and falls(zone.owner_id)
                and touched(zone.affected_cells, lambda: any(typed_executor.in_area(engine, start, aim, cell, area) for cell in zone.affected_cells))
                and _breaks(engine, zone, ctx.source)):
            remove(engine, zone, "SHATTERED")
    for obj in list(engine.state.objects.values()):
        if not obj.destroyed and obj.current_hp and object_rules.has_tag(obj, "temporary_barrier") \
                and falls((obj.component or {}).get("owner_id")) and touched((obj.position,), lambda: objects.area_reaches(engine, start, aim, obj, area)):
            objects.deal(engine, ctx.actor, obj, [(obj.current_hp, "FORCE")], ctx.source, ignore_threshold=True, ignore_resistance=True)
    sync_walls(engine)


def placed_zones(engine: Any) -> list[ZoneState]:
    """The areas that stand where they were made: stored, drawn on the map, or filled by a map object. No aura is one."""
    return [zone for zone in sorted(engine.state.zones.values(), key=lambda row: row.zone_id)
            if zone.active and zone.trigger_profile.get("kind") == KIND] + map_zones(engine) + blocking_zones(engine)


def typed_zones(engine: Any) -> list[ZoneState]:

    def collect():
        return [zone for zone in sorted(engine.state.zones.values(), key=lambda row: row.zone_id)
                if zone.active and zone.trigger_profile.get("kind") == KIND] + map_zones(engine) + _hooked_zones(engine)

    return list(shared_query(engine, ('typed_zones',), collect))


def owned(engine: Any, owner: Any, name: str | list[str], *, linked_from: ActorState | None = None, inside: str | None = None) -> list[ZoneState]:
    """The owner's areas of this name or zone id ("any": all of them), carrying the talent of this name, or counting as one (lower case; "a|b": of either).
    "a without b": its areas a that none of its areas b covers. ``inside`` limits centers to an owned field, e.g. "Mist". ``linked_from`` with "10 60 beacon": another beacon within 60 feet of one within 10 feet (or "nearest") to the mover."""
    if isinstance(name, list):
        name = "|".join(name)
    if linked_from is not None:
        near, span, kind = name.split(" ", 2)
        areas = owned(engine, owner, kind)
        starts = sorted(areas, key=lambda a: engine._distance_actor_to_cell(linked_from, a.center))[:1] if near == "nearest" else [
            a for a in areas if engine._distance_actor_to_cell(linked_from, a.center) <= int(near)]
        return [a for a in areas if any(a is not b and engine.grid.distance_ft(a.center, b.center) <= int(span) for b in starts)]
    if " without " in name:  # "source seal without open seal": those with none of the owner's other kind on them
        name, _, other = name.partition(" without ")
        held = {cell for zone in owned(engine, owner, other) for cell in zone.affected_cells}
        return [zone for zone in owned(engine, owner, name) if zone.center not in held]
    if name.startswith("* "):
        return [zone for zone in owned(engine, owner, "any", inside=inside)
                if any(label.endswith(name[1:].lower()) for label in ground_names(zone))]
    fields = owned(engine, owner, inside) if inside else ()
    return [zone for zone in typed_zones(engine) if zone.owner_id == owner.entity_id
            and (not inside or any(zone.center in field.affected_cells for field in fields)) and (name in ("any", zone.zone_id) or not ground_names(zone).isdisjoint(map(str.strip, name.lower().split("|"))))]


def crosses_threshold(engine: Any, who: ActorState, start: Position, end: Position, areas: list | None = None) -> bool:
    """Whether going from one square to another crosses a threshold: the edge of an area, or a door, gate or window between them;
    with ``areas``, the edge of one of those."""
    feet = engine.grid.distance_ft
    edges = typed_zones(engine) if areas is None else areas
    return any(_inside(engine, who, zone, start) != _inside(engine, who, zone, end) for zone in edges) or areas is None and any(
        obj.object_kind in ("door", "gate", "window") and not obj.destroyed
        and feet(start, obj.position) + feet(obj.position, end) <= feet(start, end) for obj in engine.state.objects.values())


def at_threshold(engine: Any, who: ActorState) -> bool:
    here = who.position
    return any(crosses_threshold(engine, who, here, here.model_copy(update={"x": here.x + dx, "y": here.y + dy}))
               for dx in (-1, 0, 1) for dy in (-1, 0, 1) if engine.grid.in_bounds((here.x + dx, here.y + dy)))


def ground_names(zone: ZoneState) -> set[str]:
    """What an area is called (lower case): its own names, its talents, its terrain and the terrain that one is a kind of, and
    "structure" if it can be attacked and broken."""
    row = zone.trigger_profile
    terrain = list(row.get("terrain") or [])
    known = terrain_rules()["terrains"]
    return {str(name).lower() for name in (row.get("name"), (row.get("centre_object") or {}).get("name"), stats(zone) and "structure", (row.get("plain") or {}).get("name"), row.get("ability"), *_kinds(row),
                                           *(row.get("talents") or ()), *(row["modes"][word]["name"] for word in row.get("modes_now") or ()), *terrain, *((row.get("facets") or {}).get("picked") or ()),
                                           *((known.get(name) or {}).get("kind_of") for name in terrain)) if name}


def _hooked_zones(engine: Any) -> list[ZoneState]:
    """Areas worked out from the fight as it stands, never stored: an aura centered on its owner
    (combat/terrain_materials.aura_zones), then standing map objects that fill their
    squares like walls (combat/objects.blocking_zones)."""
    return [zone for rows in (aura_zones(engine), blocking_zones(engine)) for zone in rows or []]


def suspended(engine, zone):
    condition = (zone.trigger_profile.get('profile') or {}).get('inactive_during')
    return condition and any(c.condition_id == condition and c.source_actor_id == zone.owner_id
                             for a in engine.state.actors.values() for c in a.conditions.values())


def _inside(engine: Any, actor: ActorState, zone: ZoneState, position: Position | None = None) -> bool:
    """Membership for one unchanged projected creature and one area.

    ``sustained_by`` allows a bearer to supply the voice. ``inactive_during`` suspends membership without changing expiry.
    ``profile.extends_to`` includes the owner’s other areas of that name, with one shared trigger history.
    Membership is a pure query over the creature's volume and the area's stored
    geometry, so a read-only frame shares it between the hooks that ask the same
    question (obscurement, continuous grants, terrain exemption). Both objects
    stay referenced for the frame; outside a frame every call computes afresh.
    """
    profile = zone.trigger_profile.get('profile') or {}
    if suspended(engine, zone) or out_of_areas(actor):
        return False
    if voices := profile.get('sustained_by'):
        from .speech import silenced
        if silenced(engine.state.actors[zone.owner_id]) and not any(
                a.active and not silenced(a) and zone_contains(engine, a, zone)
                for a in engine.state.actors.values() if any(c.condition_id in voices and c.source_actor_id == zone.owner_id
                                                          for c in a.conditions.values())):
            return False
    if (wall := zone.trigger_profile.get("wall")) and wall.get("walk_top") and (position or actor.position).z * 5 == wall["height_ft"]:
        return any((p.x, p.y) in engine._actor_cells(actor, position) for p in zone.affected_cells)
    # Fog and light already measured the floor of every heavy area. Roofs have two surfaces.
    if (getattr(actor, 'perception_cell', False) and not (position or actor.position).z
            and presentation_active(engine) and not engine.grid.roof_surfaces and zone in _heavy(engine)):
        cell = position or actor.position
        inside = (cell.x, cell.y) in _squares_inside(engine, zone)
    else:
        key = ('zone_inside', id(actor), id(zone), point(actor.position),
               point(position) if position is not None else None)
        inside = shared_query(engine, key, lambda: zone_contains(engine, actor, zone, at=position), refs=(actor, zone))
    if inside:
        return True
    if name := profile.get("extends_to"):
        return any(zone_contains(engine, actor, other, at=position)
                   for other in owned(engine, engine.state.actors[zone.owner_id], name))
    return False


def actor_inside_zone(engine: Any, actor: ActorState, zone: ZoneState) -> bool:
    """Whether ``actor`` (at ``position`` or its current cell) lies inside ``zone``.

    Public name for plug-ins; delegates to the same area test the engine uses.
    """
    return _inside(engine, actor, zone, None)


def hostile_to(engine: Any, zone: ZoneState, actor: ActorState) -> bool:
    """Public seam for plug-ins: whether ``actor`` counts as hostile to ``zone``'s owner, the same test the engine's
    "hostile" recipient rules use (the map's terrain included)."""
    if zone.owner_id == MAP_OWNER:
        return True  # the map's own terrain takes no side
    owner = engine.state.actors.get(zone.owner_id)
    return owner is not None and is_foe(engine, owner, actor)


def allied_to(engine: Any, zone: ZoneState, actor: ActorState) -> bool:
    owner = engine.state.actors.get(zone.owner_id)
    return owner is not None and is_friend(engine, owner, actor)


MAP_OWNER = "map"


def map_zones(engine: Any) -> list[ZoneState]:
    """Named terrain painted on a tabletop map (combat/tabletop.py to_battlefield "map_terrain"): an area with that terrain's rules (difficult ground,
    obscurement, what moving through it does) for the whole fight. Like the map's walls and grid, it is read from the
    fight's sealed arena, so a reloaded or replayed fight has exactly the same ground. Entry/start usage alone is
    persisted as inactive MAP_TERRAIN_USAGE records, excluded from gameplay zone queries; the ground stays derived.
    It has no creator: the map's own save DC and Proficiency Bonus stand in, and it takes no side."""
    cached = engine.__dict__.get("_map_zones")
    if cached is not None:
        for zone in cached:
            persisted = engine.state.zones.get(zone.zone_id)
            if persisted is not None:
                zone.per_turn_triggered = copy.deepcopy(persisted.per_turn_triggered)
        return cached
    rows = (getattr(engine, "battlefield_document", None) or {}).get("map_terrain") or []
    terrains = terrain_rules().get("terrains") or {}
    cached = []
    for index, row in enumerate(rows):
        rule = terrains.get(str(row.get("terrain") or ""))
        cells = tuple(Position(x=int(x), y=int(y)) for x, y in row.get("cells") or [] if engine.grid.in_bounds((int(x), int(y))))
        if not rule or not cells:
            continue
        zone_id = f"zone:map:{index + 1}"
        triggers = ground_triggers(zone_id, "terrain", rule)
        persisted_usage = engine.state.zones.get(zone_id)
        usage = copy.deepcopy(persisted_usage.per_turn_triggered) if persisted_usage else {}
        cached.append(ZoneState(
            zone_id=f"zone:map:{index + 1}", source_definition_id="system:battlefield.terrain", owner_id=MAP_OWNER, center=cells[0],
            radius_cells=0, affected_cells=cells, concentration_link=False, duration_rounds=None, created_round=0,
            per_turn_triggered=usage,
            trigger_profile={"kind": KIND, "name": str(row["terrain"]).title(), "terrain": [row["terrain"]],
                             "difficult": "all" if rule.get("difficult") else None, "obscured": rule.get("obscured"), "color": rule.get("color"),
                             "follows_owner": False, "shape": "painted", "size_ft": 5, "triggers": triggers,
                             "move_through": copy.deepcopy(rule.get("move_through")), "talents": [], "inside": [], "map": True,
                             "natural_haze": bool(row.get("natural_haze")),
                             "visual": {"material": rule.get("material") or "generic"},
                             "numbers": {"save_dc": int(row.get("save_dc") or 13), "pb": int(row.get("pb") or 2), "cl": 1}},
        ))
    engine.__dict__["_map_zones"] = cached
    return cached


def _marked_by_owner(zone: ZoneState, actor: ActorState, mark: str) -> bool:
    """"creatures bearing your Beauty Mark treat the area as difficult terrain" (Aura of Unapproachable Elegance): difficult only for
    a creature that bears the named mark the zone's creator placed (the zone's ``difficult`` is "marked:<mark name>")."""
    from .typed_executor import bears_mark

    return bears_mark(actor, zone.owner_id, mark)


def zone_is_difficult(engine: Any, zone: ZoneState, actor: ActorState, *, nonmagical_ignored: bool | None = None) -> bool:
    """Whether this one area costs ``actor`` extra movement, read with exactly the rules difficult_cells uses.

    Public seam: an ability that exempts its own ground still has to know whether
    *another* area on the same square charges this creature, because difficult_cells unions every area's
    squares before subtracting exemptions. Such a plug-in asks here instead of reading ``difficult`` again,
    so ground that does not reach this creature -- a policy aimed at other creatures, a marked-creature
    policy whose mark this creature does not bear, ground it ignores as nonmagical -- is never mistaken for
    ground that still costs. ``nonmagical_ignored`` passes the one answer difficult_cells already computed
    (combat/motion.py ignores_difficult) so a fight with many map terrains asks it once per creature.

    Whole-square exemptions (the ``difficult_exempt`` plug-in hook) are decided by difficult_cells, not here:
    this answers one area's own policy, so it is safe to call from such a hook.
    """
    # A route search asks the same recipient policy for every destination.
    # Non-projected actors/areas are unchanged during this pure query; projected
    # footprint subjects retain distinct identity and position. Hold references
    # to prevent temporary-object id reuse. Outside a query nothing is cached.
    from .read_queries import memo
    return memo(engine, ('zone_difficult_policy', id(zone), id(actor), point(actor.position), nonmagical_ignored),
                lambda: (zone, actor, _zone_is_difficult(engine, zone, actor,
                                         nonmagical_ignored=nonmagical_ignored)))[2]


def _zone_is_difficult(engine, zone, actor, *, nonmagical_ignored=None):
    """Uncached policy body for zone_is_difficult's call-local query seam."""
    from . import motion

    if motion.ignores_area_difficult(engine, actor):
        return False
    targets = zone.trigger_profile.get("difficult_target_ids")
    if targets is not None and actor.entity_id not in targets:
        return False
    rule = zone.trigger_profile.get("difficult")
    if "ring" in zone.trigger_profile:
        from .formation_gates import sheltered
        if sheltered(engine, zone, actor, {"slows": True}):
            return False

    if terrain_difficulty(engine, actor, zone) is True:  # a printed terrain exemption excuses this area's ground
        return False
    if any(owner_id == zone.owner_id and ground_names(zone) & set(rule.get("hampered_by") or ()) for owner_id, rule in _ground_rules(engine, actor)):
        return True  # the ground of whoever laid this rule on it is hard for it
    if isinstance(rule, dict):
        if rule.get("owner") and not _in_state(engine, engine.state.actors[zone.owner_id], engine.state.actors[zone.owner_id], rule["owner"]):
            return False
        if rule.get("flying"):  # hard only for what is off the ground
            from .falling import supported
            if supported(engine, actor):
                return False
        return _applies(engine, zone, actor, {key: value for key, value in rule.items() if key != "within_ft"})
    if zone.owner_id == MAP_OWNER and rule:
        plain = motion.ignores_difficult(engine, actor) if nonmagical_ignored is None else nonmagical_ignored
        if plain or motion.firm_ground(engine, actor, zone.trigger_profile["visual"]["material"]):
            return False  # terrain painted on the map is nonmagical (Unimpeded Positioning, Silent Step)
    return bool(rule == "all" or rule == "hostile" and hostile_to(engine, zone, actor)
                or (isinstance(rule, str) and rule.startswith("marked:")
                    and _marked_by_owner(zone, actor, rule[7:])))


@pure
def difficult_cells(engine: Any, actor: ActorState) -> set[tuple[int, int]]:
    """Squares that cost double to ``actor``: all, hostile, or explicitly targeted terrain.

    Optional ``difficult_target_ids`` restricts either terrain policy to those
    actor ids. Absent the field, existing areas keep their usual policy. This
    supports creature-specific Forms and other individually targeted areas.

    Two ways an ability can excuse ground, and they answer different
    questions. ``difficult_zone_exempt`` is asked about one area at a time and
    decides whether that area's ground costs anything, so it survives an
    overlap: a square one area excuses still costs when a second, unexcused
    difficult area covers the same ground (Source's Quarry Walker over stony
    map rubble, with a magical stone area laid over it). ``difficult_exempt``
    instead names squares outright ("ignore difficult terrain"), which beats
    every area, so it is applied to the finished set.
    """
    from .motion import exempt_cells

    cells, ability = _difficult_sources(engine, actor)
    if cells:
        cells -= exempt_cells(engine, actor)
    if ability:
        ability -= exempt_cells(engine, actor, terrain="magical")
    return cells | ability


def _difficult_sources(engine: Any, actor: ActorState) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """Shared applicable map/ability terrain sources before square exemptions."""
    from .motion import ignores_area_difficult, ignores_difficult

    cells: set[tuple[int, int]] = set()
    ability: set[tuple[int, int]] = set()  # ground an ability made: only a benefit that ignores ALL difficult
    # terrain covers it, so it is subtracted with the "magical" scope below
    if ignores_area_difficult(engine, actor):
        return cells, ability  # Juggernaut: "ignore difficult terrain" -- the map's and any area's
    plain = None  # whether it ignores nonmagical difficult terrain (combat/motion.py), asked once
    for zone in typed_zones(engine):
        made = zone.owner_id != MAP_OWNER
        if plain is None and not made and zone.trigger_profile.get("difficult"):
            plain = ignores_difficult(engine, actor)
        if zone_is_difficult(engine, zone, actor, nonmagical_ignored=plain):
            (ability if made else cells).update(difficult_ground(zone))
    return cells, ability


def difficult_ground(zone: ZoneState) -> set[tuple[int, int]]:
    """The squares of an area that are difficult: all of them, or those its rule's own "within_ft" of the centre names."""
    rule = zone.trigger_profile.get("difficult")
    feet = rule.get("within_ft") if isinstance(rule, dict) else None
    return {(cell.x, cell.y) for cell in zone.affected_cells
            if not feet or max(abs(cell.x - zone.center.x), abs(cell.y - zone.center.y)) * 5 <= feet}


def _turn_key(engine: Any) -> int:
    return engine.state.round_number * 1000 + engine.state.current_slot_index


def subject_allowed(engine: Any, zone: ZoneState, creature: ActorState, rule: dict[str, Any] | None = None) -> bool:
    """Pure eligibility for a map/typed zone's triggered and continuous effects.

    Three rules may veto before rolls, trigger accounting or effects: a creature (or
    the area's owner) away from the battlefield,
    a surface-bound area's recipient off its surface (combat/spatial_areas.surface_recipient), and one its owner made
    immune to it (unharmed_by); that protection may itself be a continuous ``rule`` of the area, which it does not refuse.
    Zone ownership stays explicit even when map terrain uses its recipient as a
    synthetic caster for typed arithmetic. sync_inside reconciles its owned
    conditions/modifiers through this same query.
    """
    from .typed_executor import zones as absent_veto

    if creature.entity_id in (zone.trigger_profile.get("spared_ids") or ()):  # an ally its maker left out (recipient_choices)
        return False
    if "ring" in zone.trigger_profile:
        from .formation_gates import sheltered
        if sheltered(engine, zone, creature, rule):
            return False
    answers = (absent_veto(engine, zone, creature), surface_recipient(engine, zone, creature))
    return not any(answer is False for answer in answers) and bool(
        ((rule or {}).get("rule") or {}).get("unharmed_by") or not unharmed_by(zone, creature))


def unharmed_by(zone: ZoneState, creature: ActorState) -> bool:
    """A condition from the area's owner with the rule ``unharmed_by`` naming this area or its terrain: nothing it does touches the bearer.
    With ``anyones`` the condition may come from somebody else (an opening an ally cut)."""
    from .typed_executor import condition_rule_instances

    names = {str(zone.trigger_profile.get("name") or "").lower(), *(zone.trigger_profile.get("terrain") or ())}
    return any(names & set(rule.get("unharmed_by") or ()) and (rule.get("anyones") or held.source_actor_id == zone.owner_id) for held, rule in condition_rule_instances(creature))


def _runtime_marks(zone: ZoneState, creature: ActorState) -> dict[str, int]:
    """Counters live in recorded state, never the derived map-zone cache.

    Actor runtime receipts capture/restore these primitive turn flags. Map
    geometry stays sealed; queries never create counters.
    """
    if zone.trigger_profile.get('map'):
        return creature.turn_flags.setdefault('map_zone_runtime:' + zone.zone_id, dict(zone.per_turn_triggered))
    return zone.per_turn_triggered


def _run(engine: Any, zone: ZoneState, creature: ActorState, trigger: dict[str, Any], moment: str) -> None:
    from .paid_relocation import activation

    # Standing areas are separate deliveries, including the creator's own
    # older areas. Map terrain has no creature responsible for its effects.
    owner = None if zone.owner_id == MAP_OWNER else engine.state.actors.get(zone.owner_id)
    with activation(engine, owner, zone.source_definition_id, independent=True):
        _run_trigger(engine, zone, creature, trigger, moment)


def delayed_area_effect_context(engine: Any, zone: ZoneState, creature: ActorState, *, typed: dict[str, Any],
                                owner: Any, action: Any, intent: Any, moment: str) -> Any:
    """Build the shared context for a delayed area effect activation.

    A zone trigger is a new activation, separate from the action that created
    the zone. Stored creator numbers remain sealed for saves and damage, but
    Qi Technique Potency was paid for the creating action and must not be
    added again. Native zone triggers and plug-in dispatchers both use this
    helper so the delayed-activation rule stays consistent across areas.
    """
    from . import typed_executor
    # An area carried by the creature the caster entered still acts outside that body.
    carried = zone.trigger_profile.get("anchor_id")
    return typed_executor.Context(engine, owner, action, intent, typed, [creature], creature,
                                  {"_potency_used": True, "_delayed_zone": zone},
                                  effect_resolution="stored_consequence" if carried and carried == typed_executor.host_of(owner) else "ordinary")


def _run_trigger(engine: Any, zone: ZoneState, creature: ActorState, trigger: dict[str, Any], moment: str) -> None:
    """One trigger on one creature, once per turn (per zone and trigger); once per round when the talent says so (Hungry
    Darkness: "A creature may take this damage only once per round, regardless of how often it enters or leaves");
    ``requires_mark`` gates before spending a trigger; ``once_per_creature`` limits it to this activation.
    ``overlap``: areas of e.g. "mist" share one trigger with extra effects where they overlap.
    ``first_each_round``: once per round for the whole area, whichever creature comes first.
    ``first_entrant``: once ever for the whole area, whichever creature comes first.
    ``strike_with``: its effects deal the damage of an attack of its owner's own (weapon_delivery.own_strike), "unarmed"."""
    from .weapon_delivery import own_strike

    if not subject_allowed(engine, zone, creature) or traps.had_enough(engine, zone, creature):
        return
    if trigger.get("requires_mark") and not _marked_by_owner(zone, creature, str(trigger["requires_mark"])):
        return
    from .stealth import sign_hidden
    if (any(row.get("beside_center") for row in trigger["effects"]) and zone.owner_id in engine.state.actors
            and sign_hidden(creature, engine.state.actors[zone.owner_id], "route")):
        return
    base = trigger.get('id') or trigger.get('name')
    if overlap := zone.trigger_profile.get("overlap"):
        base = overlap["area"]
        areas = owned(engine, engine.state.actors[zone.owner_id], overlap["area"])
        if any(other is not zone and _inside(engine, creature, other) for other in areas):
            trigger = {**trigger, "all_areas": base, "effects": overlap["effects"] + trigger["effects"]}
    key = f"{base}:{creature.entity_id}"
    when = -engine.state.round_number if trigger.get("per_round") else _turn_key(engine)
    marks = _runtime_marks(zone, creature)
    if trigger.get("first_entrant"):
        # The first creature ever to meet this trigger, once for this area's whole life: the fixed
        # stamp 1 never matches a later round or turn, so the "<trigger>:first" mark never re-fires.
        key, when = f"{base}:first", 1
    elif trigger.get("first_each_round"):
        # "The first hostile creature each round that enters the area or starts its turn there" (Wax's Soft Spread):
        # one creature a round for the whole area, not one per creature.
        key, when = f"{base}:first", -engine.state.round_number
    if marks.get(key) == when or trigger.get("once_per_creature") and key in marks:
        return
    if trigger.get("once_per_creature") == "pb" and sum(
            k.startswith(f"{base}:") for k in marks) >= engine.state.actors[zone.owner_id].proficiency_bonus:
        return
    if trigger.get("all_areas") and any(_runtime_marks(other, creature).get(key) == when  # once a turn for all its owner's areas of this name
                                        for other in owned(engine, engine.state.actors[zone.owner_id],
                                                                                   trigger["all_areas"] if isinstance(trigger["all_areas"], str) else _kind(zone.trigger_profile))):
        return
    # Hungry Darkness: the save is "the first time on a turn", so an entry this turn that has been saved (or
    # hurt) does not get a second save this turn, even though the round's damage stamp may be released below.
    turn_stamp = f"{key}:turn"
    if trigger.get("damage_once") and marks.get(turn_stamp) == _turn_key(engine):
        return
    previous = marks.get(key)
    marks[key] = when
    if trigger.get("damage_once"):
        marks[turn_stamp] = _turn_key(engine)
    # The map's own terrain has no creator: what it does to a creature is worked out as that creature's (its numbers are
    # the map's DC and Proficiency Bonus).
    owner = creature if zone.owner_id == MAP_OWNER else engine.state.actors.get(zone.owner_id)
    action = engine.action_catalog.get(zone.source_definition_id) or _area_action(zone, owner)
    if owner is None:
        return
    typed = {"effects": copy.deepcopy(trigger.get("effects") or []), "numbers": dict(zone.trigger_profile.get("numbers") or {}),
             "weapon": own_strike(engine, owner, trigger["strike_with"]).parameters["typed"]["weapon"] if trigger.get("strike_with") else None, "duration": {"kind": "instant"}, "source": trigger.get("id") or zone.source_definition_id,
             "_area_centre": (zone.center.x, zone.center.y)}  # "pulled 10 feet toward the center" (typed_executor._push)
    for effect in typed["effects"]:
        effect.setdefault("applies_to", "target")
    from .area_safety import weakened
    weakened(engine, zone, typed["effects"])
    payload = {"zone_id": zone.zone_id, "trigger": trigger.get("name"), "moment": moment}
    if zone.owner_id == MAP_OWNER and moment in {"enter", "start"}:
        # Map zones are derived from the sealed battlefield, so persist only their usage record.
        # PASSIVE_TRIGGERED already replays a zone_after snapshot into state.zones.
        usage = zone.model_copy(deep=True)
        usage.active = False
        usage.trigger_profile["kind"] = "MAP_TERRAIN_USAGE"
        usage.per_turn_triggered.update(marks)
        engine.state.zones[usage.zone_id] = usage
        payload["zone_after"] = usage.model_dump(mode="json")
    events_before = len(engine.events)
    engine._append_event("PASSIVE_TRIGGERED", zone.source_definition_id, actor_id=owner.entity_id, target_ids=(creature.entity_id,),
                         payload=payload)
    # Turn-boundary payloads retain the accepted transaction's player answers.
    # A zone trigger is its own activation, not the Qi-powered activation that placed the area, so it
    # never spends that activation's Qi Technique Potency. The creator's numbers (including
    # "potency") are stored on the area, so the flag is what keeps the key modifier off the save.
    if zone.trigger_profile.get("trap") and traps.clicks(engine, zone, creature, owner, typed):
        return
    ctx = delayed_area_effect_context(engine, zone, creature, typed=typed, owner=owner, action=action,
                                      intent=getattr(engine, "_active_intent", None), moment=moment)
    # What an area does to a creature is one general kind of delivery (a standing area, named by its
    # zone id), so a printed "damage from an environmental hazard" limit can tell an area from a
    # creature's own attack. Transient and restored; combat/damage_context.py.
    # A blow the area itself strikes (a trap's dart) starts from the area: its reach and cover are measured from there.
    from .action_geometry import _area_origin, activate
    strikes = any(effect.get("type") == "attack" for effect in typed["effects"])
    with damage_context.delivering(engine, typed["source"], hazard=damage_context.AREA, area=zone.zone_id), \
            activate(engine, owner, ctx.source, {**_area_origin(zone, None), "fixed": 1} if strikes else None, action=action):
        from . import typed_executor
        typed_executor.run_effects(ctx, typed["effects"])
    if trigger.get("spend_area"):
        remove(engine, zone, "SPENT")
    if zone.trigger_profile.get("trap"):
        if extra := zone.trigger_profile.pop("then", None):
            from .state_events import record_zone_update

            until = zone.trigger_profile.pop("then_until", None)
            record_zone_update(engine, zone)
            if not until or until in owner.conditions:
                typed_executor.run_effects(ctx, extra)
        traps.went_off(engine, zone, creature, owner, events_before, rearmed=ctx.damage_cache.get("_rearmed"))
    # Hungry Darkness limits the damage, not the save ("may take this damage only once per round"): a save that succeeds
    # deals none, so the creature may still take it on a later turn this round. Release the round's stamp unless damage
    # was committed to the creature. Other per-round rows keep their limit; map terrain's usage record already carries it.
    if (trigger.get("damage_once") and zone.owner_id != MAP_OWNER
            and not any(ev.event_type == "DAMAGE_COMMITTED" and creature.entity_id in ev.target_ids
                        for ev in engine.events[events_before:])):
        if previous is None:
            marks.pop(key, None)
        else:
            marks[key] = previous


def _area_action(zone: ZoneState, owner: ActorState | None) -> Any:
    """The act behind an area no button made: the map's own terrain, or an area a reaction left behind."""
    from .gate2_runtime_models import ActionDefinition, EconomyKind

    if owner is None:
        return None
    source, name = (("system:battlefield.terrain", "Map terrain") if zone.owner_id == MAP_OWNER
                    else (zone.source_definition_id, str(zone.trigger_profile.get("name") or "Area")))
    return ActionDefinition(source_definition_id=source, display_name=name, owner_id=owner.entity_id,
                            economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF", parameters={})


def _applies(engine: Any, zone: ZoneState, creature: ActorState, trigger: dict[str, Any], *, default_who="hostile") -> bool:
    """Check the trigger or continuous rule’s roster and eligibility requirements."""
    if "chosen_ids" in zone.trigger_profile and trigger.get("preselect") and creature.entity_id not in zone.trigger_profile["chosen_ids"]:
        return False
    if trigger.get("within_ft") and max(abs(creature.position.x - zone.center.x), abs(creature.position.y - zone.center.y)) * 5 > trigger["within_ft"]:
        return False  # a smaller area inside this one (World as Canvas's 20-foot Binding Zone)
    if trigger.get("from_severity") and severity(engine, zone, creature) < trigger["from_severity"]:
        return False  # what this weather only does from that Severity on
    if trigger.get("is"):  # only a creature in that state ("mantled allies ignore Difficult Terrain in your weather")
        owner = engine.state.actors.get(zone.owner_id)  # missing from what a fighter knows while its owner is out of sight
        if owner is None or not _in_state(engine, owner, creature, trigger["is"]):
            return False
    who = trigger.get("who") or (trigger_who(trigger["effects"]) if trigger.get("effects") else default_who)
    if who in ("keyed", "unkeyed"):
        return keyed_fields.keyed(zone, creature) == (who == "keyed") and allowed(engine, zone, creature, trigger)
    if who == "self":  # "you", in your own area
        return creature.entity_id == zone.owner_id and allowed(engine, zone, creature, trigger)
    return (who == "any" or (allied_to if who == "ally" else hostile_to)(engine, zone, creature)) and allowed(engine, zone, creature, trigger)


def fire_trigger(engine: Any, zone: ZoneState, creature: ActorState, moment: str, *, forced: bool = False) -> None:
    """Run a zone's declared trigger with its normal eligibility/usage guards. A trigger that is ``voluntary`` is not for whoever was forced in.

    Public seam for custom moments (for example a creature using a technique);
    entry and turn-start triggers use the same guarded dispatcher internally.
    No trigger matching the moment means no effect.
    """
    if not creature.active or engine.state.terminal_result is not None:
        return
    if moment == 'grappler_start':
        # The printed grappler clock burns only a creature whose own hold is
        # on the zone's owner. The producer offers every creature starting a
        # turn (a long-reach hold need not stand in the area), so the actual
        # Grappled condition sourced by this creature is the gate.
        owner = engine.state.actors.get(zone.owner_id)
        if owner is None or not any(
                c.condition_id == 'condition:typed.grappled'
                and c.source_actor_id == creature.entity_id
                for c in owner.conditions.values()):
            return
    for trigger in zone.trigger_profile.get("triggers") or []:
        if moment in (trigger.get("on") or []) and not (forced and trigger.get("voluntary")) and _applies(engine, zone, creature, trigger):
            if group := trigger.get("exchange"):  # voluntary benefit on every entry, even if immune to the hazard
                from .effect_choose_from import exchange
                exchange(engine, engine.state.actors[zone.owner_id], creature, group)
                continue
            if moment == "enter" and _enters_hazard(engine, zone, creature):
                return
            if trigger.get("conflict") and not _prevails(engine, zone, creature, trigger["conflict"], moment):
                continue
            _run(engine, zone, creature, trigger, moment)
            if not creature.active or engine.state.terminal_result is not None:
                return


def suffer_entry(ctx: Any, row: dict[str, Any]) -> None:
    """The target suffers what the user's ``area`` of this name does to whoever enters it, as if it had come in now."""
    for zone in owned(ctx.engine, ctx.actor, row["area"].lower()):
        fire_trigger(ctx.engine, zone, ctx.target, "enter")


def from_each_area(ctx: Any, row: dict[str, Any]) -> None:
    """The effects once from each of the user's areas called ``area``, as if it stood there ("each of your Domain Armaments ...")."""
    from .action_geometry import _area_origin, activate
    from .typed_executor import run_effects

    for zone in owned(ctx.engine, ctx.actor, row["area"]):
        with activate(ctx.engine, ctx.actor, ctx.source, {**_area_origin(zone, None), "fixed": 1}, action=ctx.action):
            run_effects(ctx, copy.deepcopy(row["effects"]))


def _enters_hazard(engine: Any, zone: ZoneState, creature: ActorState) -> bool:
    """Tell whoever helps a creature about to be harmed by the area it comes into. True: they got it out again."""
    from .typed_reactions import on_creature_event

    owner = engine.state.actors.get(zone.owner_id)
    if owner is not None and owner.team_id == creature.team_id:
        return False
    came_to = creature.position
    on_creature_event(engine, creature, "enters_hazard", source_id=zone.source_definition_id, by=owner)
    return creature.position != came_to and not _inside(engine, creature, zone)


def continuous_rule_applies(engine: Any, zone: ZoneState, creature: ActorState, rule: dict[str, Any]) -> bool:
    """Pure continuous-rule policy for reconciliation and terrain plug-ins.

    Geometry is checked by the caller. Harmful owner rulings and all existing
    subject/talent/row vetoes apply; benefits keep their declared recipients.
    A creature the casting row preselected as exempt ("exempt_ids": Mantra Silence's
    "choose PB exemptions") takes none of this area's inside grants; its triggers
    are untouched, because exemptions name the inside rules, not the whole area.
    "is" names a state of combat/event_filters.py the creature must be in ("marked", "beast_ally").
    "dull": besides its "kinds", whoever has at most this Intelligence modifier.
    """
    if rule.get("gate") and "ring" in zone.trigger_profile:
        from .formation_gates import gate
        if gate(zone, creature.position) != rule["gate"]:
            return False
    if "listed" in rule and creature.entity_id not in zone.trigger_profile["ring"].get(rule["listed"], ()):  # who sits, who fell
        return False
    if (rule.get("rule") or {}).get("unseen_until_attack") and zone.trigger_profile.get("revealed", {}).get(creature.entity_id) == creature.turns_started:
        return False
    if rule.get("boundary") and not any(_division(zone, creature.position) != _division(zone, cell)
            for cell in engine.grid.cells_in_radius(creature.position, 1) if cell in zone.affected_cells):
        return False
    if creature.entity_id in (zone.trigger_profile.get("exempt_ids") or ()):
        return False
    if rule.get("kinds"):
        from .ability_checks import ability_modifier
        from .creature_types import matches
        if not matches(creature, rule["kinds"]) and not ("dull" in rule and ability_modifier(creature, "INT", engine=engine) <= rule["dull"]):
            return False
    return subject_allowed(engine, zone, creature, rule) and _applies(engine, zone, creature, rule, default_who="any")


def on_moment(engine: Any, actor: ActorState, moment: str) -> None:
    """What these areas do to a creature inside that starts a "technique", ends its turn ("end"; "end near": also within 5 feet of the
    area), or is "hurt": about to lose Hit Points."""
    if moment == "end":
        keyed_fields.end_turn(engine, actor)
    for zone in typed_zones(engine):
        if moment == "end" and any("end near" in (row.get("on") or []) for row in zone.trigger_profile.get("triggers") or []) and touches(engine, actor, [zone]):
            fire_trigger(engine, zone, actor, "end near")
        if _inside(engine, actor, zone):
            fire_trigger(engine, zone, actor, moment)


def expire_owned_zones(engine: Any, actor: ActorState) -> None:
    """Shared real/nominal expiry, including data-defined terrain transitions.

    A becomes row rebuilds the destination terrain on the surviving cells (remove). No entry fires.
    """
    for zone in typed_zones(engine):
        if zone.owner_id == actor.entity_id and (home := zone.trigger_profile.get("return_center")) and home[0] < engine.state.round_number:
            from .effect_kinds import _recenter, republish
            del zone.trigger_profile["return_center"]
            _recenter(engine, zone, Position(**home[1]))
            republish(engine, zone, zone.source_definition_id)
        if zone.trigger_profile.get("until_cleared"):
            continue  # "until cleared": only an effect that ends it removes it, never the round count
        if zone.owner_id == actor.entity_id and zone.duration_rounds and engine.state.round_number - zone.created_round >= zone.duration_rounds:
            remove(engine, zone, "DURATION_ENDED")


def on_turn_start(engine: Any, actor: ActorState) -> None:
    """A creature's turn begins: its own zones whose rounds have run out end; openings it made in a wall close; it may
    start its turn inside a zone."""
    close_openings(engine, actor)
    sync_walls(engine)
    for zone in typed_zones(engine):  # "owner_start": what its maker's turn sets off in it, for everyone inside
        if zone.owner_id == actor.entity_id and any("owner_start" in trigger["on"] for trigger in zone.trigger_profile.get("triggers") or ()):
            for creature in [who for who in engine.state.actors.values() if _inside(engine, who, zone)]:
                fire_trigger(engine, zone, creature, "owner_start")
    expire_owned_zones(engine, actor)
    from .formation_gates import arrive
    arrive(engine, actor)
    for zone, _ in list(keyed_fields.fields(engine)):
        keyed_fields.start_turn(engine, zone, actor)
    # Owner data can change without movement or a service restart. Reconcile
    # continuous harm before start-turn packets use that same current policy.
    sync_inside(engine, "zone")
    for zone in typed_zones(engine):
        if actor.active and _inside(engine, actor, zone):
            fire_trigger(engine, zone, actor, "start")


def attack_modes(engine: Any, attacker: ActorState, target: ActorState, *, lit: bool = False) -> tuple[str, ...]:
    """Pure uncancelled obscuration contributions for selective removal.

    Being unable to see the target and being unseen by it are independent. Keep
    both until the native removal policy runs; attack_mode retains the original
    combined result for callers that do not remove individual contributions.
    ``lit`` answers as if the map's light let everyone see (areas and walls still count).
    """
    from . import lighting

    # A wall's "hinders_attacks": attacks whose line passes through it have Disadvantage, seen or not (Spatial Barrier).
    through = _through_obscuring_wall(engine, attacker, target) or any(
        _line_crosses_wall(zone, attacker, target) for zone in typed_zones(engine)
        if (zone.trigger_profile.get("wall") or {}).get("hinders_attacks"))
    heavy = _heavy(engine)
    attacker_blocked = observer_blocked(engine, attacker, target)
    target_blocked = observer_blocked(engine, target, attacker)
    # Light (docs/specs/LIGHTING_SPEC.md §5.2 row 5, OQ-2): a square one side cannot see into contributes exactly
    # what an area of darkness contributes, and cancels the same way. Obscuration by light keeps its own rules --
    # Dim Light never touches an attack -- and every ordinary obscuration answer above is unchanged.
    # A sense that sees through darkness (Blindsight, Truesight, Spiritual Sense; spec §2.8) lifts the Dark answer for
    # its own direction only: the attacker's sense lets it see the target; the target's sense does not help it.
    # Light contributes only when the map declares a lighting model. On legacy maps, a failed physical sight ray
    # must not become a new attack modifier; sight-blocking retains its existing independent rules.
    light_declared = not lit and lighting.declared(engine)
    dark_target = (light_declared and lighting.creature_heavily_obscured(engine, attacker, target)
                   and not senses.sees_into_dark(engine, attacker, target))
    dark_attacker = (light_declared and lighting.creature_heavily_obscured(engine, target, attacker)
                     and not senses.sees_into_dark(engine, target, attacker))
    if not heavy and not attacker_blocked and not target_blocked and not dark_target and not dark_attacker:
        return ('DISADVANTAGE',) if through else ()
    unseen_target = (through or attacker_blocked or dark_target
                     or any(_blocks(engine, zone, attacker, target) for zone in heavy))
    unseen_attacker = (target_blocked or dark_attacker
                       or any(_blocks(engine, zone, target, attacker) for zone in heavy))
    return tuple(mode for mode, applies in (('DISADVANTAGE', unseen_target), ('ADVANTAGE', unseen_attacker)) if applies)


def sees_through(engine: Any, zone: ZoneState, viewer: ActorState) -> bool:
    """Whether the area's own data lets this creature see through it."""
    profile = zone.trigger_profile
    owner = engine.state.actors.get(zone.owner_id)
    return viewer.entity_id in profile.get("lightly_obscured_viewer_ids", ()) or bool(profile.get("owner_sees")) and (
        viewer is owner or bool(profile.get("team_sees")) and owner is not None and owner.team_id == viewer.team_id)


def _blocks(engine: Any, zone: ZoneState, viewer: ActorState, seen: ActorState, *, sight_only: bool = False,
            pierce: bool = True) -> bool:
    """Whether the area keeps ``viewer`` from seeing ``seen``: it can't see into it, and two creatures inside can't see
    each other; one inside sees out. Directional Darkness ("Creatures outside see inward clearly") turns that around:
    those outside see in, and those inside can't see out."""
    profile = zone.trigger_profile
    if sees_through(engine, zone, viewer):
        return False  # "You see normally through your own Smoke Veil" (and the creatures it chose see it only lightly obscured)
    if pierce and senses.pierces(engine, zone, viewer, seen, sight_only=sight_only):
        return False  # Darkvision through plain Darkness, Blindsight, Truesight within range (combat/senses.py)
    direction = (profile.get("visual") or {}).get("sees")
    if direction == "inward":
        return _inside(engine, viewer, zone)
    return _inside(engine, seen, zone) and (direction != "outward" or not _inside(engine, viewer, zone))


def _heavy(engine: Any) -> tuple[ZoneState, ...]:
    """Areas heavily obscured, or magically dark, for everyone in them.

    The list is fixed for one unchanged set of areas, so a read-only frame shares
    it between every observer/target pair it checks.
    """

    return shared_query(engine, ('zone_heavy',), lambda: tuple(
        zone for zone in typed_zones(engine)
        if not zone.trigger_profile.get("wall")
        and (zone.trigger_profile.get("obscured") == "heavy"
             or (zone.trigger_profile.get("visual") or {}).get("darkness"))))


def heavy_zones(engine: Any) -> tuple[ZoneState, ...]:
    """The same list, public: the light model caps a square at Dark when one of these takes it from a viewer
    (combat/lighting.py _area_dark; docs/specs/LIGHTING_SPEC.md §4.1 step 4)."""
    return _heavy(engine)


def dark_cell(engine: Any, viewer: ActorState, seen: Any) -> bool:
    """Whether an area of darkness or heavy obscurement makes square seen Dark for this viewer (spec §4.1 step 4).

    This is the one area question the light model asks, so it stays public instead of reaching into _blocks. It is
    the concealment question with the senses left out ("pierce=False"): an area caps the light level whatever light
    reaches inside it, and the capped level is then raised one step by the viewer's own Darkvision (spec §2.8), which
    is why a torch inside magical Darkness lights nothing even for a Darkvision viewer (spec E10).
    """
    return any(_blocks(engine, zone, viewer, seen, sight_only=True, pierce=False) for zone in _heavy(engine))


def pierced_cell(engine: Any, viewer: ActorState, seen: Any) -> bool:
    """Whether the viewer's own sense sees through a heavy area that would otherwise hide square seen (spec §2.8).

    True only when the area hides the square from this viewer without the sense and the viewer's piercing sense
    (Darkvision through a named Darkness, Blindsight, Truesight, as combat/senses.py pierces) lifts that hiding. The
    light level itself is unchanged; this answers only whether the Dim penalty on sight checks applies.
    """
    return any(_blocks(engine, zone, viewer, seen, sight_only=True, pierce=False)
               and not _blocks(engine, zone, viewer, seen, sight_only=True)
               for zone in _heavy(engine))


def hidden_from(engine: Any, viewer: ActorState, target: ActorState, *, sight_only: bool = False) -> bool:
    """Whether ``viewer`` can't see ``target`` for obscurement: it stands in darkness or a heavy cloud, or behind a wall of
    smoke or darkness from the viewer (line of sight itself is the grid's; combat/stealth.py).

    ``sight_only`` passes the visual-only sense filter through both area and wall
    policy. Ownership, direction, light suppression and observer restrictions
    are shared unchanged; the default retains combat sight permissions.
    """
    key = ('zones.hidden_from', id(viewer), point(viewer.position),
           id(target), point(target.position), sight_only, sight_action(engine, viewer),
           tuple(sorted(str(c.condition_id) for c in viewer.conditions.values())),
           tuple(sorted(str(c.condition_id) for c in target.conditions.values())))
    return shared_query(engine, key, lambda: (
        observer_blocked(engine, viewer, target, sight_only=sight_only)
        or _through_obscuring_wall(engine, viewer, target, sight_only=sight_only)
        or any(_blocks(engine, zone, viewer, target, sight_only=sight_only) for zone in _heavy(engine))),
        refs=(viewer, target))



def _squares_inside(engine: Any, zone: ZoneState) -> frozenset[tuple[int, int]]:
    """The map squares whose floor, or roof, lies in the area: one answer for every eye."""
    from .spatial_areas import positions_inside_zone

    def places(x, y):
        roof = engine.grid.roof_height_at(x, y)
        return ((x, y, 0),) if roof is None else ((x, y, 0), (x, y, int(roof // 5)))
    return shared_query(engine, ('zone_squares', id(zone)), lambda: frozenset(
        (x, y) for y in range(engine.grid.height) for x in range(engine.grid.width)
        if positions_inside_zone(engine, places(x, y), zone)), refs=(zone,))


def dark_squares(engine: Any, viewer: ActorState | None) -> frozenset[tuple[int, int]] | None:
    """The only squares that can be Dark for this viewer through an area (dark_cell): those inside darkness or a heavy cloud.
    None: any square, for the viewer stands in an area that is dark to look out of."""
    heavy = _heavy(engine)
    if viewer is not None and any((zone.trigger_profile.get("visual") or {}).get("sees") == "inward" and _inside(engine, viewer, zone)
                                  for zone in heavy):
        return None
    return frozenset().union(*(_squares_inside(engine, zone) for zone in heavy))


def hidden_squares(engine: Any, viewer: ActorState) -> frozenset[tuple[int, int]] | None:
    """The only squares an area could keep from this viewer (hidden_from). None: any square, for a wall hides what is behind it,
    or the viewer's sight is barred or dark."""
    if (any((zone.trigger_profile.get("wall") or {}).get("obscures") for zone in typed_zones(engine))
            or any(condition.condition_id == CONDITION for condition in viewer.conditions.values())):
        return None
    return dark_squares(engine, viewer)


def observer_blocked(engine: Any, viewer: ActorState, target: ActorState, *, sight_only: bool = False) -> bool:
    """Pure observer restriction (an area that bars its subject's view, blocks),
    sharing the perception query's sense filter."""
    if not any(c.condition_id == CONDITION for c in viewer.conditions.values()):
        return False
    query_options = {"sight_only": True} if sight_only else {}
    return any(blocks(engine, zone, viewer, target, **query_options) is True for zone in typed_zones(engine))


def _line_crosses_wall(zone: ZoneState, attacker: ActorState, target: ActorState) -> bool:
    from .space import ray

    rule = zone.trigger_profile["wall"]
    cells, height = {(cell.x, cell.y) for cell in zone.affected_cells}, rule.get("height_ft")
    base = rule.get("base_altitude_ft", zone.center.z * 5)
    return any((x, y) in cells and (height is None or base <= z * 5 < base + height)
               for x, y, z in ray(attacker.position, target.position)[1:-1])


def _through_obscuring_wall(engine: Any, attacker: ActorState, target: ActorState, *, sight_only: bool = False) -> bool:
    """An attack whose line crosses a wall of smoke, darkness or rain the attacker can't see through (Wall of Smoke:
    "ranged attacks that pass through ... have Disadvantage if the attacker relies on sight"; Monsoon Wall hides only
    from its creator's foes)."""
    walls = shared_query(engine, ('obscuring_walls',), lambda: tuple(
        zone for zone in typed_zones(engine) if (zone.trigger_profile.get("wall") or {}).get("obscures")))
    for zone in walls:
        if zone.trigger_profile["wall"]["obscures"] == "hostile" and not hostile_to(engine, zone, attacker):
            continue
        if _line_crosses_wall(zone, attacker, target) and not senses.pierces_wall(engine, zone, attacker, target, sight_only=sight_only):  # Blindsight through smoke (combat/senses.py)
            return True
    return False


# ------------------------------------------------------------------ what a wall leaves, and getting through one
def on_zone_removed(engine: Any, zone_id: str) -> None:
    """A wall that leaves ground when it ends (Lava Wall: "its space becomes Molten Terrain until the start of your next
    turn or Obsidian Terrain for 1 minute"). Once per wall, whichever path ended it.
    ``profile.ends_state`` (e.g. "armed") ends the owner's corresponding state with the area."""
    zone = engine.state.zones.get(zone_id)
    if zone and (name := (zone.trigger_profile.get("profile") or {}).get("ends_state")):
        from .typed_executor import PREFIX, remove_conditions

        remove_conditions(engine, engine.state.actors[zone.owner_id], zone.source_definition_id, zone.owner_id, PREFIX + name)
    done = engine.__dict__.setdefault("_walls_left", set())
    rule = ((zone.trigger_profile.get("wall") or {}).get("leaves") if zone is not None else None) or None
    if zone is None or not rule or zone_id in done:
        return
    done.add(zone_id)
    terrain = terrain_rules().get("terrains", {}).get(str(rule.get("terrain") or ""))
    if not terrain:
        return
    left_id = f"{zone_id}:left"
    left = ZoneState(
        zone_id=left_id, source_definition_id=zone.source_definition_id, owner_id=zone.owner_id, center=zone.center, radius_cells=0,
        affected_cells=tuple(zone.affected_cells), concentration_link=False, duration_rounds=_duration_rounds(rule.get("duration") or {}),
        created_round=engine.state.round_number,
        trigger_profile={"kind": KIND, "name": str(rule["terrain"]).title(), "terrain": [rule["terrain"]], "difficult": terrain.get("difficult"),
                         "obscured": terrain.get("obscured"), "color": terrain.get("color"), "follows_owner": False, "shape": "wall",
                         "size_ft": zone.trigger_profile.get("size_ft"), "triggers": [], "move_through": copy.deepcopy(terrain.get("move_through")),
                         "visual": {"material": terrain.get("material") or "rubble"}, "numbers": dict(zone.trigger_profile.get("numbers") or {})},
    )
    engine.state.zones[left_id] = left
    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": left.model_dump(mode="json")})


_SIZES = ("TINY", "SMALL", "MEDIUM", "LARGE", "HUGE", "GARGANTUAN")


def _movement_history(engine: Any) -> tuple[dict[str, int], dict[str, list[Any]]]:
    """Index zone creation and this turn's movement once per event-list version.

    The index is transient engine cache data: it is never part of fight state or replay output.
    """
    events = engine.events
    cache = getattr(engine, "_zone_movement_history_cache", None)
    last = events[-1] if events else None
    # A rolled-back reply can truncate and refill the list to the same length; the last event object tells them apart.
    key = (id(engine.state), id(events), len(events), id(last), getattr(last, "sequence", None))
    if cache is not None and cache[0] == key:
        return cache[1], cache[2]

    created: dict[str, int] = {}
    for event in events:
        if event.event_type == "ZONE_CREATED":
            zone_id = (event.payload or {}).get("zone", {}).get("zone_id")
            if zone_id:
                created.setdefault(zone_id, event.sequence)

    movements: dict[str, list[Any]] = {}
    for event in reversed(events):
        if event.event_type == "TURN_STARTED":
            break
        if event.event_type == "MOVEMENT_COMMITTED" and event.actor_id:
            movements.setdefault(event.actor_id, []).append(event)
    engine._zone_movement_history_cache = (key, created, movements)
    return created, movements


def breachable(engine: Any, actor: ActorState, result: str) -> tuple[ZoneState, Position] | None:
    """The nearest section beside ``actor`` of a wall it may try to get through (Dune Wall: a Large or larger creature
    forces through; Puzzle Wall: any creature beside it works the puzzle)."""
    width = int(getattr(engine._footprint(actor.entity_id), "width_cells", 1) or 1)
    size = {1: "MEDIUM", 2: "LARGE", 3: "HUGE"}.get(width, "GARGANTUAN")  # a footprint's squares across
    best = None
    for zone in typed_zones(engine):
        rule = (zone.trigger_profile.get("wall") or {}).get("breach") or {}
        if rule.get("result") != result:
            continue
        if rule.get("min_size") and _SIZES.index(size if size in _SIZES else "MEDIUM") < _SIZES.index(str(rule["min_size"]).upper()):
            continue
        opened = {tuple(row["cell"]) for row in zone.trigger_profile.get("openings") or []}
        for cell in _gate(zone, rule) if result == "gate" else zone.affected_cells:
            if (cell.x, cell.y) in opened and result != "gate":
                continue
            distance = engine.grid.distance_ft(actor.position, cell)
            key = (distance, abs(cell.x - actor.position.x) + abs(cell.y - actor.position.y))  # the section in front before a corner
            if distance <= engine.grid.square_size_ft and (best is None or key < best[0]):
                best = (key, zone, cell)
    return (best[1], best[2]) if best else None


def _gate(zone: ZoneState, rule: dict[str, Any]) -> tuple[Position, ...]:
    """The squares of a wall's gate: ``gate_ft`` of its middle."""
    count, cells = int(rule["gate_ft"]) // 5, sorted(zone.affected_cells, key=lambda cell: (cell.x, cell.y))
    first = max(0, (len(cells) - count) // 2)
    return tuple(cells[first:first + count])


def breach(engine: Any, actor: ActorState, zone: ZoneState, cell: Position, lasts: bool | None = None) -> None:
    """A successful check: Dune Wall's section collapses; Puzzle Wall opens until the start of the creature's next turn."""
    result = ((zone.trigger_profile.get("wall") or {}).get("breach") or {}).get("result")
    if result == "collapse":
        zone.affected_cells = tuple(other for other in zone.affected_cells if other != cell)
    elif result == "gate":  # it stands open, for anybody, until somebody closes it
        zone.trigger_profile = {**zone.trigger_profile, "openings": [] if zone.trigger_profile.get("openings") else [
            {"cell": [gate.x, gate.y], "by": "gate"} for gate in _gate(zone, zone.trigger_profile["wall"]["breach"])]}
    else:
        zone.trigger_profile = {**zone.trigger_profile, "openings": [*(zone.trigger_profile.get("openings") or []),
                                                                     {"cell": [cell.x, cell.y], "by": "solved" if lasts else actor.entity_id}]}
    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
    if not zone.affected_cells:
        remove(engine, zone, "COLLAPSED")
    sync_walls(engine)
    if result == "opening":
        from .typed_reactions import on_event

        on_event(engine, {"kind": "wall_opened", "actor": engine.state.actors[zone.owner_id], "subject": actor, "source_id": zone.source_definition_id})


def close_openings(engine: Any, actor: ActorState) -> None:
    """Openings a creature made close at the start of its next turn."""
    for zone in typed_zones(engine):
        openings = zone.trigger_profile.get("openings") or []
        kept = [row for row in openings if row.get("by") != actor.entity_id]
        if len(kept) != len(openings):
            zone.trigger_profile = {**zone.trigger_profile, "openings": kept}
            engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})


def _crosses_line(zone: ZoneState, start: Position, end: Position) -> bool:
    """Whether this move took ``start`` and ``end`` to opposite sides of a line-shaped zone (Earthbind
    Line: "The first time on a turn that a hostile creature crosses the line" -- distinct from merely
    entering or leaving the line's own cells, which the "enter" moment above already covers, and true
    even when the mover jumps or teleports clean over the line without ever standing in it). The line's
    own affected cells give its direction (first cell to last); a side is the sign of the cross product of
    that direction against the point, so two points strictly on opposite sides have opposite signs. A
    point ON the line itself (side 0) never counts as "having crossed"."""
    cells = zone.affected_cells
    if len(cells) < 2:
        return False
    ax, ay, bx, by = cells[0].x, cells[0].y, cells[-1].x, cells[-1].y
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return False

    def side(point: Position) -> int:
        value = dx * (point.y - ay) - dy * (point.x - ax)
        return (value > 0) - (value < 0)

    start_side, end_side = side(start), side(end)
    return start_side != 0 and end_side != 0 and start_side != end_side


def _movement_distance_through_zone(engine: Any, mover: ActorState, zone: ZoneState,
                                    extra_path: tuple[Position, Position] | None = None,
                                    fallback_path: tuple[Position, Position] | None = None) -> tuple[int, bool]:
    """Distance traveled in a zone this table turn, read from recorded movement paths; return whether the current path
    intersects the zone. Used by move-through resolution and AI hazard prediction, so split moves share one rule."""
    cells = {(cell.x, cell.y) for cell in zone.affected_cells}
    if not cells:
        return 0, False
    created, movements = _movement_history(engine)
    zone_created = created.get(zone.zone_id, 0)
    total, current_intersects, found_current_event = 0, False, False
    for event in movements.get(mover.entity_id, ()):
        payload = event.payload or {}
        path = [Position(x=int(point["x"]), y=int(point["y"])) for point in payload.get("path") or []
                if isinstance(point, dict) and "x" in point and "y" in point]
        if fallback_path is None:
            is_current = not found_current_event
            found_current_event = True
        else:
            is_current = bool(path and path[0] == fallback_path[0] and path[-1] == fallback_path[1])
            found_current_event = found_current_event or is_current
        if event.sequence <= zone_created:
            continue
        # Only movement the creature did not choose is left out of the cumulative count. "carried_by"
        # says who carried it, not that it was involuntary: a mount walking where its rider directed it
        # is walking by choice (a mount rider's controlled move, a mount's own move carrying its rider),
        # so its travel through terrain counts exactly as its rider's does. A push, drag or teleport is
        # still excluded by the flags that actually mean "moved against its will".
        if payload.get("forced") or payload.get("teleport"):
            continue
        for start, end in zip(path, path[1:]):
            if (start.x, start.y) in cells or (end.x, end.y) in cells:
                total += int(engine.grid.distance_ft(start, end))
                if is_current:
                    current_intersects = True
    if extra_path is not None:
        start, end = extra_path
        if (start.x, start.y) in cells or (end.x, end.y) in cells:
            total += int(engine.grid.distance_ft(start, end))
            current_intersects = True
    elif fallback_path is not None and not found_current_event:
        # Some established internal callers resolve a hypothetical move directly without first committing a table
        # movement event. Preserve their single-move behavior; table movement always uses its recorded path above.
        start, end = fallback_path
        if (start.x, start.y) in cells or (end.x, end.y) in cells:
            total += int(engine.grid.distance_ft(start, end))
            current_intersects = True
    return total, current_intersects


def _through_effects(rule: dict[str, Any]) -> list[dict[str, Any]]:
    """What a named terrain does to a creature that moves through it: Ash Terrain's "moving more than 10 feet through ...
    makes a Constitution saving throw", or Shattered Glass's damage for moving through at all (no save)."""
    if rule.get("effects") and not rule.get("ability"):
        return copy.deepcopy(rule["effects"])
    return [{"type": "save", "ability": rule.get("ability") or "CON", "on_fail": copy.deepcopy(rule.get("on_fail") or []), "on_success": []}]


def _hurts(effects: Any, numbers: dict[str, Any]) -> bool:
    """Whether what a trigger does deals damage to the creature it works on, on any branch of it (a save's failure, an
    attack's hit). Damage that is the creator's own (``applies_to`` "self") and what waits for a later trigger does not."""
    from . import typed_executor

    cl = int(numbers.get("cl") or 1)
    return any(row.get("type") in ("damage", "extra_damage") and row.get("applies_to") != "self" and not row.get("deferred")
               and cl >= int(row.get("min_cl") or 0) for row in typed_executor._walk_rows(effects))


def geometry_snapshot(engine: Any, actor: ActorState) -> dict[str, bool]:
    """Pure zone membership before changing an anchor or footprint."""
    return {zone.zone_id: _inside(engine, actor, zone) for zone in typed_zones(engine)}


def geometry_changed(engine: Any, actor: ActorState, previous_inside: dict[str, bool]) -> None:
    """Reconcile recorded geometry without inventing a path or movement reactions.

    Capture membership before mutation, record the new geometry, then call this
    in the same transaction. Expansion can enter a zone without moving its anchor.
    Entry, attached zones, wall openings, inside effects and sight remain native.
    This does not spend movement, cross a line, or count willing travel distance.
    """
    for zone in typed_zones(engine):
        if not previous_inside.get(zone.zone_id, False) and _inside(engine, actor, zone):
            fire_trigger(engine, zone, actor, 'enter')
    _sync_geometry(engine, actor)


def on_moved(engine: Any, mover: ActorState, start: Position, end: Position, *, forced: bool = False,
             triggers: bool = True, finalize: bool = True, landed_step: bool = False,
             entry_at: Position | None = None, reappeared: bool = False) -> None:
    """After a move: entering a zone, crossing a line-shaped one, and a named terrain's "moving more than
    10 feet through" save (Ash Terrain). Being pushed or pulled in counts as entering ("Being moved through
    Molten Terrain can trigger the terrain if the movement causes the creature to enter it"); the terrains'
    moving-through rules are for willing movement. landed_step=True records a
    native segment before the final path event; the default reads already
    committed paths for legacy callers. Both share the per-turn distance receipt.
    Snapshot arrival membership before any area displaces the mover. Other
    overlapping entry/leave triggers still apply if the mover remains eligible;
    stale path-crossing work does not. Nested movement owns its new entries.
    A declared ``traverse`` moment fires when movement starts inside a zone,
    including movement along or out of a terrain panel and climbing within it.
    entry_at opts into a committed segment endpoint for deferred mounted entry;
    following areas and inside conditions still use the live position.
    Traversal consults zone_recipient_allowed with the original move_through
    rule before spending its trigger or rolling; a veto leaves independent
    enter/start damage and the physical distance receipt intact."""
    live_endpoint = mover.position if entry_at is not None else end
    if triggers:
        from .field_pickups import collect
        collect(engine, mover, entry_at or end)
    arrivals = [(zone, engine.state.zones.get(zone.zone_id) is zone,
                 False if reappeared else _inside(engine, mover, zone, start), _inside(engine, mover, zone, entry_at if entry_at is not None else end))
                for zone in list(typed_zones(engine))] if triggers else ()
    if any((was or now) and "ring" in zone.trigger_profile for zone, _, was, now in arrivals):
        from .formation_gates import arrive
        arrive(engine, mover, start, entry_at or end)
    for zone, stored, was, now in arrivals:
        if was and not now and "keys" in zone.trigger_profile:
            keyed_fields.crossed(engine, zone, mover, start, end)
        if not mover.active or engine.state.terminal_result is not None:
            break
        if stored:
            if engine.state.zones.get(zone.zone_id) is not zone or not zone.active:
                continue
        else:
            # Map terrain and hook areas need not live in state.zones. Hooks
            # may rebuild an equivalent projection each time they are queried.
            zone = next((current for current in typed_zones(engine)
                         if current.zone_id == zone.zone_id and current.active), None)
        if zone is None:
            continue
        if mover.entity_id == zone.owner_id and (zone.trigger_profile.get("profile") or {}).get("ends_on_departure"):
            radius = zone.trigger_profile["size_ft"]
            if engine.grid.distance_ft(start, zone.center) <= radius < engine.grid.distance_ft(end, zone.center):
                remove(engine, zone, "LEFT_AREA")
                continue
        inside = _inside(engine, mover, zone)
        if now and not was and (inside or (entry_at is not None and mover.position == live_endpoint)):
            if (zone.trigger_profile.get("profile") or {}).get("fallback"):
                from .state_events import record_zone_update
                zone.trigger_profile.setdefault("entries", {})[mover.entity_id] = start.model_dump()
                record_zone_update(engine, zone)
            fire_trigger(engine, zone, mover, "enter", forced=forced)
            if forced and not reappeared:
                fire_trigger(engine, zone, mover, "forced")
        if not was and not now and joined_areas.stepped_over(engine, zone, start, end):
            fire_trigger(engine, zone, mover, "enter", forced=forced)
        if was and start != end:
            fire_trigger(engine, zone, mover, "traverse")
        if was and not now and not inside:
            fire_trigger(engine, zone, mover, "leave")
        if not mover.active or mover.position != live_endpoint:
            continue
        if (zone.trigger_profile.get("shape") == "line" or (zone.trigger_profile.get("shape") == "wall" and (was or now))) and _path_crosses_line(zone, mover, start, end):
            fire_trigger(engine, zone, mover, "cross")
        rule = zone.trigger_profile.get("move_through")
        # "min_ft": "half_speed" -- Shadow Slick's "more than half its Speed"; "who": "any" -- every creature, not only foes.
        least = engine._effective_speed(mover) // 2 if (rule or {}).get("min_ft") == "half_speed" else int((rule or {}).get("min_ft", 10))
        distance, intersects = _movement_distance_through_zone(engine, mover, zone, fallback_path=(start, end))
        if rule and not forced:
            key = f'move_distance:{mover.entity_id}'
            turn_key = key + ':turn'
            marks = _runtime_marks(zone, mover)
            if landed_step:
                # The complete MOVEMENT_COMMITTED path is recorded after its
                # checkpoints. Count each landed segment now, retaining the
                # recorded-path query for old callers and pure AI prediction.
                intersects = was or now
                if marks.get(turn_key) == _turn_key(engine):
                    distance = marks.get(key, 0) + (engine.grid.distance_ft(start, end) if intersects else 0)
            marks[key] = int(distance)
            marks[turn_key] = _turn_key(engine)
        crossed = distance >= least if (rule or {}).get("inclusive") else distance > least
        if rule and not forced and intersects and (rule.get("who") == "any" or hostile_to(engine, zone, mover)) \
                and crossed and allowed(engine, zone, mover, rule):
            _run(engine, zone, mover, {"id": f"{zone.zone_id}:move_through", "name": "moving through the terrain",
                 "effects": _through_effects(rule)},
                 "move_through")
    _sync_geometry(engine, mover, finalize=finalize)


def _sync_geometry(engine: Any, mover: ActorState, *, finalize: bool = True) -> None:
    if any((follows_now(engine, zone) and zone.owner_id == mover.entity_id) or zone.trigger_profile.get("anchor_id") == mover.entity_id
           for zone in typed_zones(engine)):
        follow(engine, mover)
    if any(zone.trigger_profile.get("wall") for zone in typed_zones(engine)):
        sync_walls(engine)  # the square it left in a wall closes
    sync_inside(engine, "move")
    from . import stealth

    if finalize:
        stealth.after_move(engine, mover)


def _path_crosses_line(zone, mover, start, end):
    """Remember the last non-line side so two adjacent steps can cross a line."""
    if len(zone.affected_cells) < 2:
        return False
    a, b = zone.affected_cells[0], zone.affected_cells[-1]
    def side(p):
        n = (b.x-a.x)*(p.y-a.y) - (b.y-a.y)*(p.x-a.x)
        return (n > 0) - (n < 0)
    first, last = side(start), side(end)
    key = f"cross_side:{mover.entity_id}"
    prior = first or zone.per_turn_triggered.get(key, 0)
    if last or first:
        zone.per_turn_triggered[key] = last or first
    return bool(prior and last and prior != last)


def on_step(engine, mover, start, end, *, forced=False, interrupt_harm=True):
    """Resolve one landed step; return whether its zone effects stop this path.

    Called by the movement_step consumer and native typed pushes. No typed zone
    is an exact no-op. Player pauses propagate to the existing transaction.
    Damage includes absorbed Temporary HP; forced paths ignore preexisting Speed0.
    interrupt_harm=False resolves the same effects for a push/pull whose printed
    distance is not shortened by damage, Prone or Speed loss. Death/displacement
    still stops that path; willing and dragged paths retain their interruption.
    """
    if not forced:
        leave_trail(engine, mover, start)
    joined_areas.stepped_over_marks(engine, mover, start, end)
    if not any(typed_zones(engine)):
        return False
    joined_areas.stepped(engine, mover, start, end)
    from .movement_speeds import can_move
    from .typed_executor import condition_rules
    before = len(engine.events)
    mobile_before = interrupt_harm and can_move(engine, mover)
    rules_before = list(condition_rules(mover))
    prone = any(row.get("ends_on_stand_up") for row in rules_before)
    incapacitated = any(row.get("no_actions") for row in rules_before)
    on_moved(engine, mover, start, end, forced=forced, finalize=False, landed_step=True)
    damaged = any(ev.event_type == "DAMAGE_COMMITTED" and mover.entity_id in ev.target_ids
                  and int(ev.payload.get("reduced_to", 0)) > 0 for ev in engine.events[before:])
    return (not mover.active or mover.position != end
            or (interrupt_harm and (damaged or (mobile_before and not can_move(engine, mover))
            or (not incapacitated and any(row.get("no_actions") for row in condition_rules(mover)))
            or (not prone and any(row.get("ends_on_stand_up") for row in condition_rules(mover))))))


def leave_trail(engine: Any, mover: ActorState, left: Position) -> None:
    """The ground a walker leaves behind: a condition's ``trail`` is the terrain_patch row for each square it walks out of, over
    the first ``feet`` of the turn (without it: all of them) once it has moved ``after_ft``, each ``size_ft`` wide. One turn's squares are one patch."""
    from .compiled_numbers import sealed_actor_numbers
    from .state_events import record_zone_update

    for condition in _conditions(mover):
        row = (condition.data or {}).get("trail")
        if not row:
            continue
        key = f"trail:{condition.condition_id}"
        walked = mover.turn_flags.get(key, 0)
        mover.turn_flags[key] = walked + engine.grid.square_size_ft
        if not row.get("after_ft", 0) <= walked < row.get("feet", 1000):
            continue
        source = condition.source_definition_id
        wider = range(row.get("size_ft", 5) // engine.grid.square_size_ft)
        cells = tuple(dict.fromkeys(Position(x=x + dx, y=y + dy) for x, y, *_rest in (cell if isinstance(cell, tuple) else (cell.x, cell.y)
                      for cell in engine.grid.footprint_cells(left, engine._footprint(mover.entity_id))) for dx in wider for dy in wider
                      if 0 <= x + dx < engine.grid.width and 0 <= y + dy < engine.grid.height))
        old = next((zone for zone in reversed(typed_zones(engine)) if zone.trigger_profile.get("trail") == _turn_key(engine)
                    and zone.source_definition_id == source and zone.owner_id == condition.source_actor_id), None)
        if old is not None:
            old.affected_cells = (*old.affected_cells, *(cell for cell in cells if cell not in old.affected_cells))
            record_zone_update(engine, old)
            continue
        made = create_patch(engine, owner_id=condition.source_actor_id, source=source, center=left, radius_ft=0, cells=cells, effect=row,
                            numbers=sealed_actor_numbers(engine, engine.state.actors[condition.source_actor_id]) or {})
        made.trigger_profile["trail"] = _turn_key(engine)
        record_zone_update(engine, made)


def _division(zone, cell):
    """The square subdivision of a field containing this cell, counted from its center."""
    width = (2 * zone.radius_cells + 1) / zone.trigger_profile["profile"]["divisions"]
    return tuple(round((a - b) / width) for a, b in ((cell.x, zone.center.x), (cell.y, zone.center.y)))


def _crosses(engine: Any, mover: ActorState, zone: ZoneState, how: str, start: Position, end: Position) -> bool:
    """Whether a step enters (or, with how="out", leaves) an area; "closer" also counts each step nearer its center."""
    was, now = _inside(engine, mover, zone, start), _inside(engine, mover, zone, end)
    if isinstance(how, list):  # gates of an open ring (formation_laws.shut)
        from .formation_gates import gate
        return now and gate(zone, end) in how and not (was and gate(zone, start) in how)
    if how == "divisions":
        return was and now and _division(zone, start) != _division(zone, end)
    if how == "out":
        return was and not now
    if how == "any":
        return was != now
    return now and (not was or how == "closer" and engine.grid.distance_ft(end, zone.center) < engine.grid.distance_ft(start, zone.center))


def in_users_area(engine: Any, actor: ActorState, target: ActorState, action: Any) -> bool:
    """``target_inside``: the target stands in the user's own area of that name; for a lent button, in the lender's."""
    typed = (action.parameters or {}).get("typed") or {}
    around = typed.get("target_inside")
    lender = engine.state.actors[action.owner_id] if typed.get("lent") else actor
    if not around:
        return True
    areas = [zone for zone in owned(engine, lender, around) if _inside(engine, target, zone)]
    if any("ring" in zone.trigger_profile for zone in areas):
        from .formation_gates import sheltered
        areas = [zone for zone in areas if not sheltered(engine, zone, target)]
    return bool(areas)


def only_from_inside(engine: Any, actor: ActorState, candidate: Any, action: Any) -> bool | None:
    """An action printed for a creature inside one of its side's areas of that name (``requires_inside``), or on creatures
    inside one of its user's own (``target_inside``)."""
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    if isinstance(typed.get("lent"), dict) and "bearer" in typed["lent"] and action.owner_id == actor.entity_id:
        return False
    if typed.get("target_inside") and not all(in_users_area(engine, actor, engine.state.actors[target_id], action)
                                              for target_id in candidate.target_ids or ()):
        return False
    where = typed.get("requires_inside")
    if isinstance(where, dict):
        from .object_interaction import bound
        from .typed_executor import bears_mark
        lender = engine.state.actors[action.owner_id]
        if actor is lender or not bears_mark(actor, lender.entity_id, where['mark']):
            return False
        if not any(obj.position in area.affected_cells for obj in engine.state.objects.values() if not obj.destroyed
                   and (obj.component or {}).get('name') == where['object'] and bound(obj)['owner'] == lender.entity_id
                   for area in owned(engine, lender, where['area'])):
            return False
        return None
    if not where or any(_inside(engine, actor, zone) for owner in engine.state.actors.values()
                        if owner.team_id == actor.team_id for zone in owned(engine, owner, where)):
        return None
    return False


def lend_uses(engine: Any) -> None:
    """At the start of the fight every ally of the owner of a lent button gets that button's own use counter."""
    for action in engine.action_catalog.values():
        if ((action.parameters or {}).get("typed") or {}).get("lent"):
            owner = engine.state.actors[action.owner_id]
            for key in (key for key, _amount in action.costs if key.startswith("resource:uses.")):
                for ally in engine.state.actors.values():
                    if ally.team_id == owner.team_id:
                        ally.resources.setdefault(key, owner.resources[key])
                        ally.resource_maximums.setdefault(key, owner.resource_maximums[key])


def owner_funded(engine, actor, owner_id, source, terms, *, spend=False):
    """One loan per round across all allies and options. Ask the lender, then reserve it before the owner answers its own payment."""
    from .effect_eligibility import once_gate
    from .event_filters import _in_state

    owner = engine.state.actors[owner_id]
    key = "once_per_round:loan:" + source
    price = terms["price"]
    pool, amount = price["resource_id"], price["amount"]
    if (not owner.active or actor.team_id != owner.team_id or once_gate(engine, owner, key, "round")
            or owner.resources.get(pool, 0) < amount or not _in_state(engine, owner, actor, terms["requires"])):
        return False
    if spend:
        from .paid_relocation import activation
        from .resource_labels import resource_name
        from .targeting import asks_consent

        if not asks_consent(engine, engine._active_intent, owner, resource_name(pool),
                            f"Spend {amount} {resource_name(pool)} for {actor.display_name}?", prefer_accept=True, asker=actor):
            return False
        once_gate(engine, owner, key, "round", spend=True)
        with activation(engine, owner, source):
            engine._spend_resource(owner, pool, amount, source)
    return True


def funded_action(engine, actor, action, *, spend=False):
    """None for ordinary actions and loans paid by the borrower."""
    if action.costs and action.parameters.get("typed", {}).get("move"):
        from .wheel_moves import fund
        return fund(engine, actor, action, spend)
    if action.owner_id != actor.entity_id:
        typed = action.parameters.get("typed") or {}
        terms = typed.get("lent")
        if isinstance(terms, dict):
            if group := terms.get("summon"):
                from .summons import commandable
                if actor not in commandable(engine, engine.state.actors[action.owner_id], group):
                    return False
            if "bearer" in terms:
                from .event_filters import _in_state
                return _in_state(engine, engine.state.actors[action.owner_id], actor, terms["bearer"])
            price = terms["price"]
            return action.costs == ((price["resource_id"], price["amount"]),) and owner_funded(
                engine, actor, action.owner_id, typed["source"], terms, spend=spend)


def lent_actions(engine: Any, actor: ActorState) -> list[str]:
    """What an ally's area lets everyone keyed to it do (typed ``lent``), unless the creature has that button itself.
    ``only_from_inside`` keeps it to creatures standing in the area."""
    from .catalog_queries import catalog_fact, owned_actions

    lent = catalog_fact(engine, "lent", lambda catalog: tuple(
        action for action in catalog.values() if ((action.parameters or {}).get("typed") or {}).get("lent")))
    if not lent:
        return []
    own = {action.display_name for action in owned_actions(engine, actor.entity_id)}
    offered = {action.display_name: action.source_definition_id for action in lent
               if action.display_name not in own and engine.state.actors[action.owner_id].team_id == actor.team_id}
    return list(offered.values())


def run_effects(engine: Any, zone: ZoneState, creature: ActorState, effects: list[dict[str, Any]], name: str) -> None:
    """What an area does to one creature outside its ordinary triggers (a failed save to leave it)."""
    _run(engine, zone, creature, {"id": name, "name": name, "effects": effects}, "cross")


def edge_save(engine: Any, mover: ActorState, start: Position, end: Position, *, teleport: bool = False) -> dict[str, Any] | None:
    """An area edge that takes a save to cross ("inside" rule save_to_cross): one save a turn; a failure stops the step and runs ``on_fail``.
    A jump over it needs one only where the rule says ``teleport``; "dc" is the edge's own, else the area's."""
    refused = edges_refused(engine, mover, teleport=teleport)
    if refused and (stop := refused(start, end)):
        return stop
    for zone in typed_zones(engine):
        for row in zone.trigger_profile.get("inside") or []:
            rule = (row.get("rule") or {}).get("save_to_cross")
            if not rule or teleport and not rule.get("teleport") or not continuous_rule_applies(engine, zone, mover, row) or not _crosses(engine, mover, zone, rule["way"], start, end):
                continue
            key = _edge_key(row, zone)
            if key in mover.turn_flags and rule["way"] != "divisions":
                continue
            dc = rule.get("dc") or zone.trigger_profile["numbers"]["save_dc"]
            bonus = max(((z.trigger_profile.get("profile") or {}).get("traverse", 0) for z in typed_zones(engine)
                         if start in z.affected_cells or end in z.affected_cells), default=0) if rule.get("aspect") or rule.get("check") else 0
            if rule.get("cultivation_action"):
                from .ability_checks import key_modifier
                if not mover.action_available or engine.state.current_actor_id != mover.entity_id:
                    return _stop(zone, row["name"], mover, "leave")
                mover.action_available = False
                roll = engine.roller.d20(modifier=mover.proficiency_bonus + key_modifier(engine, mover),
                                         actor_id=mover.entity_id, reason="CULTIVATION_CHECK")
                engine._record_roll(roll)
                mover.turn_flags[key] = roll.total >= dc
                if roll.total < dc:
                    return _stop(zone, row["name"], mover, "leave")
                continue
            if rule.get("aspect"):
                from .source_expressions import cultivation_check_detail, numbers_of
                roll, passed = cultivation_check_detail(engine, mover, numbers_of(engine, mover), dc - bonus, zone.source_definition_id, rule["aspect"], foe=zone)
                if not passed:
                    return _stop(zone, row["name"], mover, "cross the edge")
                if roll.total >= dc + rule["free_by"]:
                    mover.turn_flags[key] = True
                continue
            ability = max(rule["ability"].upper().split("_OR_"), key=lambda one: mover.saving_throws.get(one, 0))
            if rule.get("check"):  # "must pass a Strength check to cross"
                from .ability_checks import ability_modifier

                roll = engine.roll_check(modifier=ability_modifier(mover, ability, engine=engine) + bonus, actor_id=mover.entity_id, reason=f"CHECK:{ability}", ability=ability)
            else:
                roll = engine._roll_save(mover, ability, dc, zone.source_definition_id)
            mover.turn_flags[key] = bool(roll and roll.total >= dc)
            outcome = row["rule"].get("on_success" if mover.turn_flags[key] else "on_fail")
            if outcome:
                run_effects(engine, zone, mover, outcome, key)
            if not mover.turn_flags[key]:
                return _stop(zone, row["name"], mover, "cross the edge this turn")
    return None


def _stop(zone: ZoneState, name: str, mover: ActorState, what: str) -> dict[str, Any]:
    return {"stop": True, "source_id": zone.source_definition_id, "label": f"{name}: {mover.display_name} cannot {what}."}


def _edge_key(row: dict[str, Any], zone: ZoneState) -> str:
    """Where an edge save's answer is kept: a turn's, or with "lasting" for the whole fight ("cannot cross for 1 hour")."""
    lasting = "_round_" if row["rule"]["save_to_cross"].get("lasting") else ""
    return f"edge_save:{lasting}{row['id']}:{zone.zone_id}"


def edges_refused(engine: Any, mover: ActorState, *, teleport: bool = False) -> Callable[[Position, Position], dict[str, Any] | None] | None:
    """What an area's edge forbids a creature, as one question for one read-only query, or None when no area forbids it anything: the
    rules ``no_leaving`` and ``no_entering``, ground ``closed_to`` it, and an edge it already failed its save against this turn."""
    bars = []
    for zone in typed_zones(engine):
        if "ring" in zone.trigger_profile:
            from .formation_laws import shut
            if gates := shut(engine, zone, mover):
                bars.append((zone, None, gates, _stop(zone, zone.trigger_profile["name"], mover, "enter that gate")))
        if not teleport and mover.entity_id in (zone.trigger_profile.get("closed_to") or ()):
            bars.append((zone, None, "in", _stop(zone, zone.trigger_profile["name"], mover, "enter")))
        for row in zone.trigger_profile.get("inside") or []:
            rule = row.get("rule") or {}
            cross = rule.get("save_to_cross") or {}
            if rule.get("no_leaving"):
                bars.append((zone, row, "out", _stop(zone, row["name"], mover, "leave")))
            if rule.get("no_entering") and not teleport:
                bars.append((zone, row, "in", _stop(zone, row["name"], mover, "enter")))
            if cross and (cross.get("teleport") or not teleport) and mover.turn_flags.get(_edge_key(row, zone)) is False:
                bars.append((zone, row, cross["way"], _stop(zone, row["name"], mover, "cross the edge this turn")))
    if not bars:
        return None
    return lambda start, end: next((stop for zone, row, way, stop in bars if (row is None or continuous_rule_applies(engine, zone, mover, row))
                                    and _crosses(engine, mover, zone, way, start, end)), None)


def harmed_at(engine: Any, zone: ZoneState, creature: ActorState, at: Position, triggers: list[dict[str, Any]]) -> bool:
    """Whether one of these triggers of the area would be for the creature if it stood on this square."""
    there = creature.model_copy(update={"position": at})
    return any(_applies(engine, zone, there, trigger) for trigger in triggers)


def coming_harm(engine: Any, creature: ActorState) -> Iterator[tuple[ZoneState, int, list[Position]]]:
    """Each area the creature stands in that goes off when its maker's next turn starts, its harm, and the squares where that would meet it."""
    from .factory_compiler import _expected_damage

    for zone in typed_zones(engine):
        triggers = [row for row in zone.trigger_profile.get("triggers") or () if "owner_start" in row["on"]]
        if triggers and _inside(engine, creature, zone) and harmed_at(engine, zone, creature, creature.position, triggers):
            yield (zone, sum(_expected_damage(row["effects"], zone.trigger_profile["numbers"]) for row in triggers),
                   [cell for cell in zone.affected_cells if harmed_at(engine, zone, creature, cell, triggers)])


def hurts_at_start(engine, creature):
    return any("start" in trigger.get("on", ()) and _applies(engine, zone, creature, trigger)
               and _hurts(trigger.get("effects"), zone.trigger_profile.get("numbers") or {})
               for zone in typed_zones(engine) if actor_inside_zone(engine, creature, zone)
               for trigger in zone.trigger_profile.get("triggers", ()))


def hazard_test(engine: Any, creature: ActorState, *,
                movement_mode: Literal["walking", "teleport", "forced"] = "walking",
                immediate_only: bool = False,
                zone_states: Iterable[ZoneState] | None = None) -> Callable[[Position], bool] | None:
    """For an AI choosing a movement endpoint, test whether it exposes ``creature`` to zone damage: entry or start effects,
    crossing a line, or cumulative distance through damaging terrain this table turn. Named-terrain distance uses prior
    committed movement paths plus the proposed step. Teleport and forced modes retain endpoint and line risks but skip
    move_through, matching on_moved(forced=True) and recorded movement distance. Walking is the unchanged default.
    None when no map zone would hurt the creature. immediate_only excludes
    start-only damage for destination rules that forbid immediate harm; absent
    it retains the historical AI entry/start risk query. zone_states optionally
    supplies a caller's perceived geometry/effects projection; None retains
    native zones. This pure seam shares footprint, crossing and distance
    semantics with personal AI previews without widening their knowledge."""
    ends: list[tuple[frozenset[tuple[int, int]], bool]] = []  # squares that hurt on ending a step in them; and whether it stands in them
    choosy: list[tuple[frozenset[tuple[int, int]], ZoneState, list[dict[str, Any]]]] = []  # what only harms a creature in some state: as it would stand there
    lines: list[ZoneState] = []
    terrains: list[tuple[ZoneState, frozenset[tuple[int, int]], bool, int]] = []  # zone, squares, standing, feet threshold
    for zone in typed_zones(engine) if zone_states is None else zone_states:
        if not zone.affected_cells or traps.unnoticed(engine, zone, creature):
            continue
        profile = zone.trigger_profile
        numbers = profile.get("numbers") or {}
        squares = frozenset((cell.x, cell.y) for cell in zone.affected_cells)
        standing = engine._footprint_intersects(creature, zone.affected_cells)
        harmful = [trigger for trigger in profile.get("triggers") or [] if _hurts(trigger.get("effects"), numbers)]
        moments = {moment for trigger in harmful if _applies(engine, zone, creature, trigger) for moment in trigger.get("on") or []}
        soon = {"enter"} if immediate_only else {"enter", "start", "owner_start"}
        if by_state := [trigger for trigger in harmful if trigger.get("is") and soon & set(trigger["on"])]:
            if not standing:
                choosy.append((squares, zone, by_state))
        elif moments & soon:
            ends.append((squares, standing))
        if "cross" in moments and profile.get("shape") == "line":
            lines.append(zone)
        rule = profile.get("move_through")
        if movement_mode == "walking" and rule and (rule.get("who") == "any" or hostile_to(engine, zone, creature)) and _hurts(_through_effects(rule), numbers):
            least = engine._effective_speed(creature) // 2 if rule.get("min_ft") == "half_speed" else int(rule.get("min_ft", 10))
            terrains.append((zone, squares, standing, least))
    if not (ends or choosy or lines or terrains):
        return None
    here = creature.position
    # One query may test hundreds of destinations and shared path prefixes.
    # Union equivalent non-standing enter/start hazards once; membership in
    # any original zone is exactly membership in this union.
    dangerous_cells = frozenset(cell for squares, standing in ends if not standing for cell in squares)

    def hurts_there(destination: Position) -> bool:
        cells = set(engine._actor_cells(creature, destination))
        if cells & dangerous_cells or any(_crosses_line(zone, here, destination) for zone in lines):
            return True
        if any(cells & squares and harmed_at(engine, zone, creature, destination, triggers) for squares, zone, triggers in choosy):
            return True
        for zone, squares, standing, least in terrains:
            through, intersects = _movement_distance_through_zone(engine, creature, zone, (here, destination))
            if through > least and (standing or cells & squares or intersects):
                return True
        return False

    return hurts_there


def moves_with_owner(zone: ZoneState) -> bool:
    """An aura that moves with its creator, or an area anchored to a creature (see follow)."""
    return bool(zone.trigger_profile.get("follows_owner") or zone.trigger_profile.get("anchor_id"))


def follows_now(engine: Any, zone: ZoneState) -> bool:
    """Whether this area rides its owner right now (see follow): the recorded ``follows_owner`` decides."""
    return bool(zone.trigger_profile.get("follows_owner"))


def area_cells(engine: Any, zone: ZoneState) -> tuple[Position, ...]:
    """The squares an area that moves (moves_with_owner) covers around its current center, before any suppression.

    Stationary placed areas (including Earthbind Line) use stored ``affected_cells`` during
    play. The placed reconstruction below uses the owner's current position, not cast-time
    facing, and omits width: moving/anchored placed lines and cones are unsupported until
    facing, width and a complete footprint are persisted and tested. If the owner is absent
    or on the center, return the stored cells without inventing a direction. That fallback
    also preserves any suppression; it cannot reconstruct cells already removed by it.
    Unplaced areas retain their existing center-based reconstruction.
    """
    owner = getattr(engine.state, "actors", {}).get(zone.owner_id)
    placed = bool(zone.trigger_profile.get("placed"))
    if placed and (owner is None or (owner.position.x, owner.position.y) == (zone.center.x, zone.center.y)):
        return tuple(zone.affected_cells)  # nothing left to give it a direction; the stored squares stand
    return _cells(engine, zone.center, {"size_ft": spec_size_ft(zone.trigger_profile), "shape": zone.trigger_profile.get("shape"),
                                        "spreads": zone.trigger_profile.get("spreads"),
                                        **({'opening_width_milliinch':zone.trigger_profile['opening_width_milliinch']} if zone.trigger_profile.get('opening_width_milliinch') is not None else {}),
                                        **({'include_origin': 1} if zone.trigger_profile.get('include_origin') else {}),
                                        **({"blocks": int(zone.trigger_profile["blocks"]),
                                            "blocks_along": zone.trigger_profile.get("blocks_along")}
                                           if int(zone.trigger_profile.get("blocks") or 1) > 1 else {}),
                                        **({"placed": True} if placed else {})},
                  owner.position if placed and owner is not None else None)


def _unsuppressed(zone: ZoneState, cells: tuple[Position, ...]) -> tuple[Position, ...]:
    """General seam (combat/area_safety.py): squares a suppression holds stay out of a re-centered
    area. ``trigger_profile["suppressed"]`` lists records; one with ``all`` empties the area, others name their squares.
    No record (every area but a suppressed one) leaves ``cells`` exactly as computed."""
    rows = zone.trigger_profile.get("suppressed") or []
    if not rows:
        return cells
    if any(int(row.get("all") or 0) for row in rows):
        return ()
    held = {tuple(cell) for row in rows for cell in row.get("cells") or []}
    return tuple(cell for cell in cells if (cell.x, cell.y) not in held)


def _recenter(engine: Any, zone: ZoneState, position: Position, actor_id: str) -> None:
    """Move one area to a new centre in place, keeping its own id and suppression.

    The quiet record (history_hidden) is what the reducer replays via zone_after, so a move adds
    no ZONE_CREATED line (only the creation logs once). Shared by follow() and follow_object().
    """
    if zone.center == position:
        return
    zone.center = position
    zone.affected_cells = _unsuppressed(zone, area_cells(engine, zone))
    object_interaction.carried(engine, zone)
    engine._append_event("PASSIVE_TRIGGERED", zone.source_definition_id, actor_id=actor_id,
                         payload={"zone_id": zone.zone_id, "zone_after": zone.model_dump(mode="json"), "history_hidden": 1})


def rides(engine: Any, zone: ZoneState, creature: ActorState) -> bool:
    """Whether this area is centered on this creature and moves with it."""
    return (zone.owner_id == creature.entity_id and follows_now(engine, zone)) or zone.trigger_profile.get("anchor_id") == creature.entity_id


def follow_area(engine: Any, carrier: ZoneState) -> None:
    """Areas centered on another area ("The field moves with it"; a front around a Domain Armament) go where that one goes."""
    for zone in typed_zones(engine):
        if zone.trigger_profile.get("anchor_id") in (carrier.zone_id, f"zone:{carrier.zone_id}") and zone.center != carrier.center:
            if "still_ft" in zone.trigger_profile and engine.grid.distance_ft(zone.center, carrier.center) > zone.trigger_profile["still_ft"]:
                zone.trigger_profile["quiet_until_turn"] = engine.state.actors[zone.owner_id].turns_started + 1  # _remode
            before = zone.center
            _recenter(engine, zone, carrier.center, zone.owner_id)
            center_moved(engine, [zone], before, carrier.center)


def follow(engine: Any, owner: ActorState) -> None:
    """An aura that moves with its creator ("It moves with you") is re-centered after the creator moves; so is an area
    anchored to a creature (Clinging Darkness: "The Darkness is anchored to the creature or object and moves with it").
    An aura that is worked out from the fight as it stands (_hooked_zones) needs no moving."""
    for zone in typed_zones(engine):
        if zone.zone_id in engine.state.zones and rides(engine, zone, owner):
            _recenter(engine, zone, owner.position, owner.entity_id)
    if owner.summon:  # whoever has gone inside it goes with it
        from .typed_executor import host_of

        rider = engine.state.actors[owner.summon["owner"]]
        if host_of(rider) == owner.entity_id:
            rider.position = owner.position
    sync_inside(engine, "move")


def follow_object(engine: Any, obj: Any) -> None:
    """Re-centre every area anchored to this object ("object:<id>") after the object moves.

    Called by the existing object movement (combat/object_placement.py displace_object); an
    object-anchored area is static until its object next moves that way.
    """
    anchor = f"object:{obj.object_id}"
    for zone in typed_zones(engine):
        if zone.trigger_profile.get("anchor_id") == anchor:
            _recenter(engine, zone, obj.position, zone.owner_id)
    sync_inside(engine, "move")


def _conditions(actor):
    from .typed_executor import is_active_typed_condition
    return [r for r in actor.conditions.values() if is_active_typed_condition(r)]


def _ground_rules(engine, actor):
    """(who gave it, rule) for each state on the creature and each area it stands in."""
    # Zone-derived conditions can still describe the previous square during a
    # landed step. Resolve those grants with the same pure policy as sync_inside.
    grants = [(c.source_actor_id, ((c.data or {}).get('rule') or {}))
              for c in _conditions(actor) if c.condition_id != ZONE_EFFECT]
    grants.extend((field.owner_id, row.get('rule') or {})
                  for field, row in current_inside_grants(engine, actor).values())
    return grants


def _terrain_exempt(engine, actor, zone, part):
    from . import motion

    names = ground_names(zone)
    grants = _ground_rules(engine, actor)
    grants.extend((actor.entity_id, {'terrain_immunity': row})
                  for row in motion._active(engine, actor, 'terrain_immunity'))
    for owner_id, rule in grants:
        spec = rule.get('terrain_immunity') or {}
        if part not in spec.get('parts', ['difficult', 'move_through']):
            continue
        if names & {str(n).lower() for n in spec.get('names') or []}:
            if spec.get('owner') == 'any' or owner_id == zone.owner_id:
                return True
    return False


def terrain_difficulty(engine, actor, zone):
    return _terrain_exempt(engine, actor, zone, 'difficult') or unharmed_by(zone, actor) or None


def terrain_triggers(engine, zone, actor, spec):
    if spec.get('exclude_owner') and actor.entity_id == zone.owner_id:
        return False
    if spec == zone.trigger_profile.get('move_through') and _terrain_exempt(engine, actor, zone, 'move_through'):
        return False
    return None


def conditional_concentration(engine, target, ability, dc, source_id, roll_context):
    if source_id == 'system:combat.concentration':
        for c in _conditions(target):
            required = ((c.data or {}).get('rule') or {}).get('concentration_disadvantage_if')
            if required and any(r.condition_id == 'condition:typed.' + required for r in _conditions(target)):
                return 'DISADVANTAGE'
    return None


def lesser_concealment(engine, actor):
    from .typed_executor import condition_rule_instances, condition_rules
    if any(r.get('hide_in_light_obscurement') for r in condition_rules(actor)):
        from .motion import obscured
        return obscured(engine, actor) or any(z.trigger_profile.get('obscured') in ('light', 'heavy') and _inside(engine, actor, z)
                                              for z in typed_zones(engine))
    # ``hide_inside``: areas, by name, of whoever gave the condition
    return any(_inside(engine, actor, z) for held, rule in condition_rule_instances(actor) for name in rule.get('hide_inside') or ()
               for z in owned(engine, engine.state.actors[held.source_actor_id], name))


def visible_residue(engine, attacker, target):
    """Concealment one creature cannot benefit from against another, in the printed scopes:
    ``suppress_hide`` masks the bearer's Hidden condition for every viewer (Court of the Last Ember:
    enemies "cannot Hide unless behind Total Cover", an area rule with no invisibility clause), and
    ``no_benefit_from`` lists "hidden" and/or "invisible", masked for every viewer (light that dispels invisibility), with
    ``against_source`` only for whoever caused it (then "obscured" too: combat/senses.py), and
    ``suppress_hide_invisibility_against_source`` masks both only for the viewer who
    owns the granting area (Court of the Second Silhouette: "cannot benefit from invisibility against
    you"). The grant's source actor is the area's owner (sync_inside applies it that way), so an ally
    gains nothing from the Shadow caster's suppression."""
    from .typed_executor import condition_rule_instances

    concealed = {'condition:typed.hidden', 'condition:typed.invisible'}
    out = {}
    for bearer, viewer in ((target, attacker), (attacker, target)):
        if bearer is None or viewer is None:
            continue
        masked = set()
        for c, row in condition_rule_instances(bearer):
            if row.get('suppress_hide'):
                masked.update(iid for iid, cond in bearer.conditions.items()
                              if cond.condition_id == 'condition:typed.hidden')
            if row.get('no_benefit_from') and (not row.get('against_source') or c.source_actor_id == viewer.entity_id):
                named = {f'condition:typed.{name}' for name in row['no_benefit_from']}
                masked.update(iid for iid, cond in bearer.conditions.items() if cond.condition_id in named)
            if row.get('suppress_hide_invisibility_against_source') and c.source_actor_id == viewer.entity_id:
                masked.update(iid for iid, cond in bearer.conditions.items() if cond.condition_id in concealed)
        if masked:
            out[bearer.entity_id] = masked
    return out or None


def field_step(ctx, target):
    from .typed_executor import condition_rules
    if target is None or not target.active or target.team_id == ctx.actor.team_id:
        return
    feet = max([int(r.get('step_after_enemy_miss_ft') or 0) for r in condition_rules(target)] or [0])
    if not feet:
        return
    from .needle import ask, checkpoint_id, cell_id, CHOICE
    from .granted_movement import choices, move
    from .choice_presentation import action_context
    from . import motion
    from .senses import perceives

    grant = next((c for c in _conditions(target)
                  if int(((c.data or {}).get('rule') or {}).get('step_after_enemy_miss_ft') or 0) == feet), None)
    source = grant.source_definition_id if grant else ''
    action = ctx.engine.action_catalog.get(source)
    name = action.display_name if action else 'Granted movement'
    with motion.terrain_for(ctx.engine, target):
        paths = choices(ctx.engine, target, feet)
        if not paths:
            return
        destinations = {cell_id(c.destination): c for c in paths}
        stay = cell_id(target.position)
        options = [stay, *[key for key in destinations if key != stay]]
        labels = {key: f'Move to {c.destination.x},{c.destination.y} ({c.movement_cost_ft} feet)'
                  for key, c in destinations.items()}
        labels[stay] = 'Stay where you are'
        away = (max(paths, key=lambda c: ctx.engine.grid.distance_ft(ctx.actor.position, c.destination)).destination
                if perceives(ctx.engine, target, ctx.actor) else target.position)
        presentation = action_context(ctx.engine, ctx.actor, ctx.source, target)
        presentation['cost'] = 'No Action, Reaction or resource cost'
        chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'FIELD_STEP', target.entity_id), target,
                     CHOICE+'field_miss_step', options, labels=labels, preferred=[cell_id(away)], allow_decline=True,
                     name=name, feature_id=source, prompt_context=presentation,
                     prompt=f'{ctx.actor.display_name} uses {ctx.action.display_name} and misses {target.display_name}. '
                            f'{name}: move up to {feet} feet without provoking opportunity attacks; '
                            'no Action, Reaction or resource cost. Your ordinary movement is unchanged.',
                     target_id=target.entity_id)
        if chosen and chosen[0] != stay:
            ignored = [a.entity_id for a in ctx.engine.state.actors.values()
                       if a.active and opposed(a, target)]
            move(ctx.engine, target, destinations[chosen[0]], ctx.intent, feet, ignored, name=name)


def appearance(engine, owner, creature, source_id):
    traits = (creature.summon or {}).get('appearance_traits')
    if traits:
        numbers = dict(((engine.action_catalog[source_id].parameters or {}).get('typed') or {}).get('numbers') or {})
        engine._apply_condition(creature, 'condition:typed.summon_appearance', source_id, owner.entity_id,
                                expires_on='UNTIL_REMOVED', data={**traits, 'numbers': numbers})
        if traits.get('rider_damage'):  # what hitting or holding this creature costs: a rider_damage_state's own rows
            engine._apply_condition(creature, 'condition:typed.rider_damage_state.summon', source_id, owner.entity_id,
                                    expires_on='UNTIL_REMOVED', data={'spec': traits['rider_damage'], 'numbers': numbers})


def destroyed_patch(engine, event_type, kwargs):
    if event_type != 'ENTITY_DEFEATED':
        return
    creature = engine.state.actors.get(kwargs.get('actor_id'))
    if creature is None or not creature.summon or creature.current_hp > 0:
        return
    for iid, c in list(creature.conditions.items()):
        spec = (c.data or {}).get('destroyed_terrain')
        owner = engine.state.actors.get(c.source_actor_id)
        if not spec or owner is None:
            continue
        terrain = terrain_rules()['terrains'][spec['terrain']]
        # Cast-time arithmetic is sealed on the summon condition at appearance.
        place(engine, owner, source=c.source_definition_id, tag='destroyed_summon_terrain',
                     cells=[creature.position, *[cell for cell in area(engine, creature.position, 'sphere', int(spec['radius_ft'])) if cell != creature.position]],
                     shape='sphere', size_ft=int(spec['radius_ft']), name=spec['name'], material=terrain.get('material') or 'ash',
                     terrain=[spec['terrain']], difficult=terrain.get('difficult'), obscured=terrain.get('obscured'),
                     numbers=(c.data or {}).get('numbers') or {},
                     extra={'move_through':terrain.get('move_through'),
                            'until_owner_next_start':bool(spec.get('until_owner_next_start'))})
        from .condition_requirements import remove_instance
        remove_instance(engine, creature, iid, c.source_definition_id)


def patch_ends(engine, actor):
    for zone in of(engine, 'destroyed_summon_terrain', owner_id=actor.entity_id):
        if zone.trigger_profile.get('until_owner_next_start'):
            remove(engine, zone, 'OWNER_NEXT_TURN')


def patch_nominal_end(engine, actor, checkpoint):
    """Expiry only when the owner's next slot is omitted; no turn effects."""
    if checkpoint == 'START_OF_TURN':
        patch_ends(engine, actor)


def field_defenses(engine, target, damage_type, typed, source_actor_id):
    """Terrain exemption only: immunity inside a damage-exempt area.

    Condition-granted resistances (``damage_resistance_rules`` and flat
    ``damage_resistances``) are read once by
    ``condition_requirements.condition_defenses``, which every damage reader
    consults beside this function; duplicating that loop here left One With
    The Night's mundane resistance dependent on a zone helper instead of the
    condition reader.
    """
    zone = engine.state.zones.get(damage_context.area(engine))
    if zone is not None and _terrain_exempt(engine, target, zone, 'damage'):
        return [{'kind': 'immunity', 'damage_types': [str(damage_type).upper()]}]
    return None


import copy


def _preselect(row: dict[str, Any]) -> dict[str, Any]:
    """The preselection a choose_zone_viewers row states, or the smoke default when it states none.

    {"field": "lightly_obscured_viewer_ids|exempt_ids", "pool": "allies|any|team", "max": "pb|all"}:
    field is the trigger_profile key the choice writes, pool is who may be picked (by relation()
    in combat/relations.py, or team), max is "pb" (the caster's Proficiency Bonus: Mantra
    Silence's "choose PB exemptions"), "all", or a plain count. Absent preselect is the original
    smoke choice unchanged: Lightly Obscured viewers, anyone located when the caster decides by
    hand, allies only when the default shape answers.
    """
    return row.get("preselect") or {}


def viewer_choices(ctx, row):
    from .target_knowledge import located
    from .targeting import line_of_effect
    from .relations import relation
    from .needle import ask, checkpoint_id, CHOICE
    preselect = _preselect(row)
    field = str(preselect.get("field") or "lightly_obscured_viewer_ids")
    pool_kind = str(preselect.get("pool") or "")
    automatic = uses_default_shape(ctx.engine, ctx.actor) if not pool_kind else False

    def _in_pool(s):
        if pool_kind == "any":
            return True
        if pool_kind == "hostile":
            return relation(ctx.engine, ctx.actor, s) == 'ENEMY'
        if pool_kind == "allies":
            return relation(ctx.engine, ctx.actor, s) == 'ALLY'
        if pool_kind == "team":
            return s.team_id == ctx.actor.team_id
        return not automatic or relation(ctx.engine, ctx.actor, s) == 'ALLY'

    pool = [ctx.actor] if preselect.get("user") else []  # the user may be one of them
    pool += [s for s in ctx.engine.state.actors.values() if s.active and s is not ctx.actor
            and located(ctx.engine, ctx.actor, s) and line_of_effect(ctx.engine, ctx.actor, target=s)
            and _in_pool(s)]
    allies = [s.entity_id for s in pool if s is ctx.actor or relation(ctx.engine, ctx.actor, s) == 'ALLY']
    preferred = ([s.entity_id for s in pool if relation(ctx.engine, ctx.actor, s) == 'ENEMY']
                 if preselect.get("prefer") == "hostile" else allies)
    stated_max = preselect.get("max")
    if stated_max == "pb":
        maximum = ctx.actor.proficiency_bonus
    elif stated_max == "all" or stated_max is None:
        maximum = len(pool)
    else:
        maximum = int(stated_max)
    maximum = max(0, min(maximum, len(pool)))
    if preselect:
        what = ("who can see through it as Lightly Obscured. You also gain this benefit."
                if field == "lightly_obscured_viewer_ids"
                else "exempt from its effects while inside it.")
        if field in ("chosen_ids", "sheltered_ids"):
            what = "to shelter." if field == "sheltered_ids" else "to affect."
        prompt = f'{ctx.action.display_name}: choose up to {maximum} creature{"s" if maximum != 1 else ""} {what}'
        key = field
    else:
        prompt = (f'{ctx.action.display_name}: choose creatures who can see through your smoke as Lightly Obscured '
                  'for one minute while you maintain Concentration. You also gain this benefit.')
        key = 'cloud_viewers'
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, key, ctx.source),
        ctx.actor, CHOICE+'cloud_viewers', [s.entity_id for s in pool],
        labels={s.entity_id:s.display_name for s in pool}, minimum=0, maximum=maximum,
        allow_decline=True, preferred=preferred[:maximum], default_count=min(len(preferred), maximum),
        prompt=prompt) if pool else []
    # The caster always gains the Lightly Obscured benefit of their own area; an exemption list
    # names only the creatures chosen for it.
    return [ctx.actor.entity_id, *picked] if field == "lightly_obscured_viewer_ids" else list(picked)


def choose_before_smoke(ctx):
    row = next((r for r in ctx.typed.get('effects') or [] if r.get('type') == 'choose_zone_viewers'), None)
    if row is not None:
        ctx.damage_cache['chosen_cloud_viewers'] = viewer_choices(ctx, row)


def choose_viewers(ctx, row):
    zone = next((z for z in reversed(typed_zones(ctx.engine))
                 if z.owner_id == ctx.actor.entity_id and z.source_definition_id == ctx.source), None)
    if zone is None:
        raise ValueError('Choose cloud observers requires a zone created by this activation')
    selected = ctx.damage_cache.get('chosen_cloud_viewers')
    if selected is None:
        raise ValueError('Choose cloud observers requires the pre-creation choice')
    profile = copy.deepcopy(zone.trigger_profile)
    profile[str(_preselect(row).get("field") or 'lightly_obscured_viewer_ids')] = list(selected)
    zone.trigger_profile = profile
    ctx.engine._append_event('ZONE_CREATED', ctx.source, actor_id=ctx.actor.entity_id,
                            payload={'zone':zone.model_dump(mode='json')})


# Shared darkness classification for Radiance's darkness_lifted hook and
# Yang Overbright Trail's ordinary-concealment exemption.
#
# Supernatural technique zones are magical, even when Darkvision can see through
# them. Explicit ordinary map darkness stays ordinary; superior sources require a
# contest and are never suppressed automatically. Classification is conservative
# when saved zones predate tier metadata.


def scope(engine: Any, zone: Any) -> str:
    visual = zone.trigger_profile.get("visual") or {}
    source = str(getattr(zone, "source_definition_id", ""))
    action = engine.action_catalog.get(source)
    typed = (action.parameters or {}).get("typed") or {} if action is not None else {}
    tier = str(visual.get("tier") or typed.get("tier") or typed.get("rarity") or "").lower()
    if visual.get("legendary") or visual.get("secret") or tier in ("legendary", "secret"):
        return "superior"
    if visual.get("magical") is False or visual.get("ordinary"):
        return "ordinary"
    if visual.get("magical") or typed.get("aspect") or source.startswith(("DARK_", "TAL_", "tianxia.", "action:typed.")):
        return "magical"
    return "ordinary"


# Apply a reviewed linger_area option to one of the owner's concentrated areas.


KEY = "lingering_area"


def _technique(engine: Any, source_id: str) -> str:
    action = engine.action_catalog.get(str(source_id))
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else {}
    return str(typed.get("option_of") or typed.get("source") or "")


def held_areas(engine: Any, actor: Any, record: str) -> list[Any]:
    """This actor's areas from ``record`` that its Concentration still holds."""
    return [zone for _key, zone in sorted(engine.state.zones.items()) if zone.active and zone.owner_id == actor.entity_id
            and zone.concentration_link and _technique(engine, zone.source_definition_id) == record]


def actions(info: dict[str, Any]) -> list[Any] | None:
    from .factory_compiler import RESOURCE_IDS
    from .gate2_runtime_models import ActionDefinition, EconomyKind

    made = []
    # The area itself (zone_spec) is written after this hook runs (factory_compiler._zone_abilities): the ability's own action is enough.
    have = {str(((row.parameters or {}).get("typed") or {}).get("source") or "") for row in info.get("actions") or []}
    pool = RESOURCE_IDS.get(str(info.get("primary") or "qi"), "resource:core.qi")
    for record in sorted(have.intersection(info.get("owned_ids") or [])):
        mechanic = info["mechanics"].get(record) or {}
        option = next((entry for entry in mechanic.get("options") or []
                       if any(row.get("type") == "linger_area" for row in entry.get("effects") or [])), None)
        if option is None:
            continue
        name, area = option["label"], mechanic["name"]
        cost = option["cost"][0][0]["amount"]
        typed = {"effects": option["effects"], "numbers": dict(info["numbers"]),
                 "duration": {"kind": "instant"}, "source": f"{KEY}:{record}"}
        made.append(ActionDefinition(
            source_definition_id=f"action:typed.{info['short']}.{KEY}.{record}", display_name=f"{name} ({cost} CP)",
            owner_id=info["actor_id"], economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
            costs=((pool, cost),),
            parameters={"typed": typed, "expected_damage": 0, "player_only": True, KEY: record, "area_name": area, "augment_name": name,
                        "description": (f"On your turn, without using an action, spend {cost} cultivation points: your "
                                        f"{area} stays for the rest of its duration without your Concentration.")}))
    return made or None


def offered(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    record = ((getattr(action, "parameters", None) or {}).get(KEY)) if action is not None else None
    if not record:
        return None
    return None if engine.state.current_actor_id == actor.entity_id and held_areas(engine, actor, record) else False


def _release(engine: Any, actor: Any, zone: Any, source: str) -> None:
    """End the Concentration that holds ``zone`` without ending the zone."""
    current = actor.concentration
    if current is not None and current.zone_id == zone.zone_id:
        concentration.end_copy(engine, actor, current.started_sequence, "LINGERING", retain_zone=True)
        return
    for _instance_id, state in concentration.held(actor):
        if state.zone_id != zone.zone_id:
            continue
        concentration.end_copy(engine, actor, state.started_sequence, "LINGERING", retain_zone=True)
        return


def linger(ctx: Any, row: dict[str, Any]) -> None:
    from .gate2_engine import whereabouts
    from .needle import CHOICE, ask, checkpoint_id

    engine, actor = ctx.engine, ctx.actor
    record = str(row.get("record") or "")
    parameters = ctx.action.parameters
    name, area = parameters["augment_name"], parameters["area_name"]
    zones = held_areas(engine, actor, record)
    if not zones:
        return
    zone = zones[0]
    if len(zones) > 1:
        labels = {z.zone_id: f"{area} ({whereabouts(actor, z.center)})" for z in zones}
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "LINGER", actor.entity_id), actor, CHOICE + KEY, list(labels),
                     labels=labels, name=name, feature_id=record,
                     prompt=f"{name}: which of {actor.display_name}'s areas stays without Concentration?")
        zone = next((z for z in zones if z.zone_id in picked), zone)
    _release(engine, actor, zone, ctx.source)
    zone.concentration_link = False
    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
    ctx.rider(f"{name}: {actor.display_name}'s {area} now lasts for the rest "
              "of its duration without Concentration.")



def a_line_aimed_at_its_user_own_square(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """Leave out an aim a line or cone has no direction to run in from. None keeps every other choice."""
    from . import typed_executor

    destination = getattr(candidate, "destination", None)
    if destination is None:
        return None
    area = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("area") or {}
    if required := area.get("includes_mark"):
        return any(typed_executor.bears_mark(other, actor.entity_id, required)
                   and typed_executor.in_area(engine, actor.position, destination, other.position, area)
                   for other in engine.state.actors.values())
    if not area.get("placed"):
        return None
    return None if typed_executor.aim_gives_direction(area, actor.position, destination) else False




def profiled_zones(engine, flag):
    """Skip derived-area work unless a stored source field opts into this clock."""
    if not any(z.active and (z.trigger_profile.get('profile') or {}).get(flag)
               for z in engine.state.zones.values()):
        return []
    return [z for z in typed_zones(engine) if (z.trigger_profile.get('profile') or {}).get(flag)]


def spent_in_field(engine, event):
    if event.event_type == 'TURN_STARTED':
        actor = engine.state.actors.get(event.actor_id)
        if actor is not None:
            for zone in profiled_zones(engine, 'grappling_owner'):
                if (zone.trigger_profile.get('profile') or {}).get('grappling_owner'):
                    # A long-reach grappler need not stand in the mantle's
                    # ten-foot LIGHT. Its actual hold is the printed trigger.
                    fire_trigger(engine, zone, actor, 'grappler_start')
        return
    if event.event_type == 'DAMAGE_COMMITTED' and str((event.payload or {}).get('damage_type') or '').upper() == 'FIRE':
        if int(event.payload.get('hp_damage') or 0) + int(event.payload.get('temporary_hp_absorbed') or 0) > 0:
            # A realm consequence cannot start another Territory tick. All overlapping fields
            # answer the original damage in order, never each other's damage.
            from . import mythic
            def gift(owner, source):
                actor = engine.state.actors.get(owner)
                return source.startswith(mythic.KEY) or actor and source in (mythic._body_of(engine, actor) or {}).get("territories", ())

            consequence = gift(event.actor_id, event.source_definition_id)
            for zone in profiled_zones(engine, 'fire_damage_tick'):
                if consequence and gift(zone.owner_id, zone.source_definition_id):
                    continue
                for aid in event.target_ids:
                    target = engine.state.actors.get(aid)
                    if target is not None and zone_contains(engine, target, zone):
                        fire_trigger(engine, zone, target, 'fire_damage')
        return
    if event.event_type != 'RESOURCE_SPENT' or int((event.payload or {}).get('amount') or 0) <= 0:
        return
    if (event.payload or {}).get('resource_id') not in CP_POOLS:
        return
    actor = engine.state.actors.get(event.actor_id)
    if actor is None:
        return
    for zone in profiled_zones(engine, 'cp_spent_tick'):
        if (zone.trigger_profile.get('profile') or {}).get('cp_spent_tick') and zone_contains(engine, actor, zone):
            fire_trigger(engine, zone, actor, 'cp_spent')


def center_approach(engine, mover, previous, destination, intent):
    """One step of a creature: every area it is the center of moves along."""
    center_moved(engine, [zone for zone in profiled_zones(engine, 'center_impact') if rides(engine, zone, mover)], previous, destination)


def center_moved(engine, areas, previous, destination):
    from .state_events import record_zone_update
    for zone in areas:
        if not (zone.trigger_profile.get('profile') or {}).get('center_impact'):
            continue
        # The source says the center must MOVE ten feet, then enter the
        # creature's five-foot reach. Initial placement never reaches this
        # hook, and a pushed or pulled center moves the same printed way,
        # so this producer subscribes to both step hooks. They are mutually
        # exclusive; once-per-turn accounting is shared below.
        key = 'center_impact_distance'
        clock = next((e.sequence for e in reversed(engine.events) if e.event_type == 'TURN_STARTED'), 0)
        amount = (int(zone.per_turn_triggered.get(key, 0)) if zone.per_turn_triggered.get(key + ':clock') == clock else 0)
        amount += engine.grid.distance_ft(previous, destination)
        zone.per_turn_triggered[key] = amount
        zone.per_turn_triggered[key + ':clock'] = clock
        record_zone_update(engine, zone)
        profile = zone.trigger_profile.get('profile') or {}
        if amount < int(profile.get('impact_min_ft', 10)):
            continue
        reach = int(profile.get('impact_reach_ft', 5))
        for target in list(engine.state.actors.values()):
            # Distances use the engine's occupied-footprint metric: a Large
            # creature is every square it occupies, not its anchor alone.
            near = engine._distance_actor_to_cell(target, destination) <= reach
            entered = engine._distance_actor_to_cell(target, previous) > reach
            if target.active and near and (entered or profile.get('impact_pass_within')):
                fire_trigger(engine, zone, target, 'center_approach')


CONDITION = 'condition:typed.zone_view_restriction'


def restrict(ctx: Any, row: dict) -> None:
    from .typed_executor import effect_expiry
    from .condition_requirements import refresh_owned
    target = ctx.target
    if target is None:
        return
    refresh_owned(ctx.engine, target, CONDITION, ctx.actor.entity_id, ctx.source)
    ctx.engine._apply_condition(target, CONDITION, ctx.source, ctx.actor.entity_id,
        expires_on=effect_expiry(ctx, row, target, condition=True),
        data={'zone_source': row['zone_source'], 'preserve_senses': list(row.get('preserve_senses') or []),
              'label': f"{row.get('name', ctx.action.display_name)}: cannot see through {ctx.actor.display_name}'s {row.get('zone_name', 'area')}"})


def blocks(engine: Any, zone: Any, viewer: Any, seen: Any, *, sight_only: bool = False) -> bool | None:
    if viewer is seen:
        return None
    matching = [c for c in viewer.conditions.values() if c.condition_id == CONDITION and not c.data.get('suppressed')
        and c.source_actor_id == zone.owner_id and c.data.get('zone_source') in zone.source_definition_id]
    if not matching:
        return None
    from .space import ray
    if not any(zone_contains(engine, senses.cell_probe(Position(x=x, y=y, z=z)), zone)
               for x, y, z in ray(viewer.position, seen.position)):
        return None
    available = senses.perception_senses(engine, viewer, seen, sight_only=sight_only)
    for c in matching:
        if not any(engine._distance_actor_to_actor(viewer, seen) <= senses.reach(engine, viewer, sense, seen)
                   and senses.reach(engine, viewer, sense, seen) > 0
                   for sense in c.data.get('preserve_senses') or [] if sense in available):
            return True
    return None


# --- Placed and delayed effects ---

TAG_KEY = "placed"


def nominal_placements(engine: Any, actor: Any, checkpoint: str) -> None:
    from .effect_endings import stored_token_due
    for zone in list(of(engine)):
        until = data(zone).get("until")
        if until and stored_token_due(engine, until, zone.per_turn_triggered, "placed_until",
                                      actor=actor, checkpoint=checkpoint):
            if zone.active:
                remove(engine, zone, "DURATION_ENDED")


def new_id(engine: Any, owner: Any, tag: str) -> str:
    """The id the next placement will have (its own events number it: two placements in one action still differ)."""
    return f"zone:placed:{tag}:{owner.entity_id}:{engine.state.event_sequence + 1}"


def place(engine: Any, owner: Any, *, source: str, tag: str, cells: Any, name: str, placed: dict[str, Any] | None = None,
          triggers: list[dict[str, Any]] | None = None, numbers: dict[str, Any] | None = None, duration_rounds: int | None = None,
          color: str | None = None, material: str = "generic", terrain: list[str] | None = None, difficult: str | None = None,
          anchor_id: str | None = None, follows_owner: bool = False, concentration: bool = False, zone_id: str | None = None,
          shape: str = "cube", size_ft: int = 5, inside: list[dict[str, Any]] | None = None, obscured: str | None = None,
          extra: dict[str, Any] | None = None, radial_volume: bool = False) -> Any:
    """Put a placement on the map.  ``source`` must be an action of its creator's catalog (zones._run looks it up to run a
    trigger); ``cells`` are the squares it fills (a Position or a list of them). Shared radial_volume is opt-in for Great Mantra and Silence: the first cell is the center, shape/size supply native 3D membership. Default False retains explicit painted footprints."""
    cells = tuple(cells) if isinstance(cells, (list, tuple, set)) else (cells,)
    cells = tuple(cell if isinstance(cell, Position) else Position(x=int(cell[0]), y=int(cell[1])) for cell in cells)
    zone_id = zone_id or new_id(engine, owner, tag)
    zone = ZoneState(
        zone_id=zone_id, source_definition_id=source, owner_id=owner.entity_id, center=cells[0], radius_cells=(size_ft // engine.grid.square_size_ft if radial_volume else 0), affected_cells=cells,
        concentration_link=bool(concentration), duration_rounds=duration_rounds, created_round=engine.state.round_number,
        trigger_profile={"kind": KIND, "name": name, "terrain": list(terrain or []), "difficult": difficult, "obscured": obscured,
                         "color": color, "follows_owner": bool(follows_owner), "shape": shape, "size_ft": size_ft,
                         "triggers": copy.deepcopy(triggers or []), "move_through": None, "talents": [], "inside": copy.deepcopy(inside or []),
                         "visual": {"material": material}, "numbers": dict(numbers or {}),
                         **({"anchor_id": anchor_id} if anchor_id else {}), **(extra or {}),
                         TAG_KEY: {"tag": tag, **copy.deepcopy(placed or {})}})
    engine.state.zones[zone_id] = zone
    engine._append_event("ZONE_CREATED", source, actor_id=owner.entity_id, payload={"zone": zone.model_dump(mode="json")})
    # Ending the Concentration must remove this zone (gate2_engine._end_concentration follows conc.zone_id), as zones.create links it.
    conc = owner.concentration
    if zone.concentration_link and conc is not None and conc.source_definition_id == source:
        if conc.zone_id and conc.zone_id in engine.state.zones and conc.zone_id != zone_id:
            remove(engine, engine.state.zones[conc.zone_id], "REPLACED")
        conc.zone_id = zone_id
    sync_inside(engine, source)
    return zone


def data(zone: Any) -> dict[str, Any]:
    """Plug-in placement metadata; ordinary typed zones use a scalar placement stamp.

    Shared by Banner, Trap and the other placement consumers in this module's
    documented list. Scalar stamps are not plug-in records and remain inert.
    """
    record = (zone.trigger_profile or {}).get(TAG_KEY)
    return record if isinstance(record, dict) else {}


def of(engine: Any, tag: str | None = None, *, owner_id: str | None = None) -> list[Any]:
    """Active placements, oldest first, of one tag and/or one creator."""
    rows = [zone for zone in engine.state.zones.values() if zone.active and data(zone) and (tag is None or data(zone).get("tag") == tag)
            and (owner_id is None or zone.owner_id == owner_id)]
    return sorted(rows, key=lambda zone: (zone.created_round, int(zone.zone_id.rsplit(":", 1)[-1])))


def update(engine: Any, zone: Any, **changes: Any) -> None:
    """Change what a placement remembers (a warned creature, a spent charge): the whole zone is re-recorded so a reload
    or replay sees it."""
    zone.trigger_profile = {**zone.trigger_profile, TAG_KEY: {**data(zone), **changes}}
    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})


def reshape(engine: Any, zone: Any, *, cells: Any = None, profile: dict[str, Any] | None = None, **placed: Any) -> None:
    """Change the squares, name or triggers of a placement together with what it remembers, as one recorded change.  ``profile``
    changes the zone's own settings (shape, size_ft, difficult, anchor_id, ...); a value of None takes the setting away.  An
    area zone keeps its ``center`` (the square its shape is drawn round); by default the first of ``cells``."""
    if cells is not None:
        cells = tuple(cells) if isinstance(cells, (list, tuple, set)) else (cells,)
        zone.affected_cells = tuple(cell if isinstance(cell, Position) else Position(x=int(cell[0]), y=int(cell[1])) for cell in cells)
        zone.center = zone.affected_cells[0]
    settings = dict(zone.trigger_profile)
    for key, value in (profile or {}).items():
        if value is None:
            settings.pop(key, None)
        else:
            settings[key] = copy.deepcopy(value)
    settings[TAG_KEY] = {**data(zone), **placed}
    zone.trigger_profile = settings
    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})


def area(engine: Any, centre: Any, shape: str, size_ft: int, vertex: Any = None) -> tuple[Any, ...]:
    """The squares a shape of a size covers around a centre (a "10-foot-radius sphere" is ``area(engine, cell, "Aspect", 10)``)."""
    return _cells(engine, centre, {"shape": shape, "size_ft": size_ft}, vertex)


def context(engine: Any, owner: Any, source: str, numbers: dict[str, Any], targets: Any = (), *, action: Any = None) -> Any:
    """A typed Context (combat/typed_executor.py) for a placement's own effects: ``owner`` uses ``action`` (a catalog action;
    the placement's source by default) against ``targets``. Blossom, Trap and
    Formation consumers can supply a full recipient roster. Bind target only
    for a single recipient; a bound target otherwise narrows a multi-save root."""
    from .typed_executor import Context

    targets = list(targets)
    typed = {"effects": [], "numbers": dict(numbers), "weapon": None, "duration": {"kind": "instant"}, "source": source}
    action = action or engine.action_catalog.get(source)
    if action is None:  # a passive's: it has no button of its own
        from .typed_reactions import generic_reaction_context

        action = generic_reaction_context(engine, owner, None, {"feature_id": source, "numbers": numbers}).action
    return Context(engine, owner, action, getattr(engine, "_active_intent", None), typed, targets,
                   targets[0] if len(targets) == 1 else None, {})


def note(engine: Any, source: str, actor: Any, text: str, targets: Any = ()) -> None:
    """A plain log line for something that happened (a GM_RIDER is quiet in the entry)."""
    engine._append_event("PASSIVE_TRIGGERED", source, actor_id=getattr(actor, "entity_id", actor), target_ids=tuple(t.entity_id for t in targets),
                         payload={"text": text})


def notice(ctx: Any, text: str) -> None:
    """Plain resolved-effect notice shared by Formations, mounts and spirit abilities.

    Keep ctx.rider for mechanics requiring a GM ruling or skipped automation.
    """
    note(ctx.engine, ctx.source, ctx.actor, text, ctx.targets)


def occupied(engine: Any, cell: Any) -> bool:
    """Whether a creature stands on the square (any part of its footprint)."""
    return any(actor.active and engine._footprint_intersects(actor, (cell,)) for actor in engine.state.actors.values())


def free_square(engine: Any, cell: Any) -> bool:
    """Check map and creature occupancy, shared by placement consumers including Candle Procession."""
    grid = engine.grid
    return grid.in_bounds((cell.x, cell.y)) and (cell.x, cell.y) not in grid.blocked and not occupied(engine, cell)


# ----------------------------------------------------------------------------------------------- the path of a move
def squares_passed_through(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """The engine reads a move by where it starts and ends (zones.on_moved); a trap is sprung by entering one of its
    squares "for the first time on a turn" even when the mover walks on (Trap core, Default Trigger: "even if that creature
    crosses several spaces occupied by the same trap").  So every square of a committed path is offered to the placements'
    "enter" triggers, in order, after the move: the mover's own end square is left to zones.on_moved (the per-turn
    guard makes a second look harmless).  A per-step hook in the movement loop (gate2_engine, saved-fight lock) would stop a
    mover Restrained or Prone by the trap at that square; this hook applies the trap's effect once the move is over."""
    if event_type != "MOVEMENT_COMMITTED":
        return None
    payload = kwargs.get("payload") or {}
    path = payload.get("path") or ()
    mover = engine.state.actors.get(kwargs.get("actor_id") or "")
    if mover is None or not path or not any(zone.trigger_profile.get("triggers") and data(zone).get("walk_through") for zone in of(engine)):
        return None

    seen: set[str] = set()
    for step in path[1:-1]:  # not the square it started on, nor the one it ended on (zones.on_moved sees that)
        cell = step if isinstance(step, Position) else Position(x=int(step["x"]), y=int(step["y"])) if isinstance(step, dict) else Position(x=int(step[0]), y=int(step[1]))
        for zone in of(engine):
            if zone.zone_id in seen or not data(zone).get("walk_through") or not zone.active:
                continue
            if any((square.x, square.y) == (cell.x, cell.y) for square in zone.affected_cells):
                seen.add(zone.zone_id)
                if mover.active:
                    fire_trigger(engine, zone, mover, "enter")
    return None


def _prevails(engine, zone, creature, conflict, moment):
    """Resolve only competing rules, once per pair per round. Independent triggers keep firing."""
    from .object_interaction import standing_posts
    from .objects import deal
    from .state_events import record_zone_update
    from .typed_executor import _roll

    def muted(area):
        until = area.trigger_profile['domain'].get('muted', {}).get(conflict)
        return until and engine.state.actors[until[0]].turns_started < until[1]

    def roll(area, mode):
        actor = engine.state.actors[area.owner_id]
        domain, numbers = area.trigger_profile['domain'], area.trigger_profile['numbers']
        bonus = numbers['pb'] + numbers['key_mod']
        if domain.get('used') != current:
            bonus += domain['bonus']
            domain['used'] = current
        check = engine.roll_check(modifier=bonus, actor_id=area.owner_id, reason='CHECK:Domain', skill='Domain Check', modes=(mode,))
        engine._record_roll(check)
        return check

    if muted(zone):
        return False
    current = engine.state.round_number
    for other in typed_zones(engine):
        p = other.trigger_profile
        if other.owner_id == zone.owner_id or not p.get('domain') or muted(other) or not _inside(engine, creature, other):
            continue
        if not any(t.get('conflict') == conflict and moment in t['on'] and _applies(engine, other, creature, t) for t in p['triggers']):
            continue
        first, second = sorted((zone, other), key=lambda z: z.zone_id)
        results = first.trigger_profile['domain'].setdefault('contests', {})
        key = conflict + ':' + second.zone_id
        if results.get(key, [None])[0] != current:
            from .source_expressions import opposed_modes
            left, right = opposed_modes(first.trigger_profile["numbers"], second.trigger_profile["numbers"])
            from .roll_reasons import text
            rolls = roll(first, left), roll(second, right)
            a, b = (r.total for r in rolls)
            explanation = " ".join(text(r.mode, r.mode_sources) for r in rolls if r.mode_sources)
            winner, loser = (first, second) if a >= b else (second, first)
            results[key] = [current, winner.zone_id]
            actor = engine.state.actors[winner.owner_id]
            domain, numbers = loser.trigger_profile['domain'], loser.trigger_profile['numbers']
            note(engine, winner.source_definition_id, actor, f'Domain Checks {a} against {b} {explanation}: {actor.display_name} prevails.')
            if abs(a - b) >= 5:
                domain.setdefault('muted', {})[conflict] = [winner.owner_id, actor.turns_started + 1]
            if abs(a - b) >= 10:
                ctx = context(engine, actor, winner.source_definition_id, winner.trigger_profile['numbers'])
                amount = _roll(ctx, ctx.dice(winner.trigger_profile['domain']['dice']), 'INTEGRITY')
                if posts := standing_posts(engine, loser.zone_id):
                    deal(engine, actor, posts[0], [(amount, 'UNTYPED')], ctx.source, ignore_threshold=True)
                else:
                    domain['integrity'] = domain.get('integrity', 5 * (numbers['pb'] + max(0, numbers['key_mod']))) - amount
                    if domain['integrity'] <= 0:
                        remove(engine, loser, 'DESTROYED')
            for area in (first, second):
                if area.active:
                    record_zone_update(engine, area)
        if results[key][1] != zone.zone_id:
            return False
    return True
