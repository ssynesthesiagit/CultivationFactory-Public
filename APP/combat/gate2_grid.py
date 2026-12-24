from __future__ import annotations

import heapq
import json
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from threading import RLock
from types import MappingProxyType
from typing import Any, Callable, Iterable

from .gate2_runtime_models import Position
from .space import point, position, projection, volume, ray as spatial_ray
from .motion import terrain_cost
from .resonance import normalize_media
from .roof_geometry import RoofGeometry
from .route_environment import normalize
from .sight_lines import answers, bind
from .terrain_materials import material_tag
from .terrain_occlusion import terrain_visible


NEIGHBORS = tuple(
    sorted(
        (dx, dy)
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
        if (dx, dy) != (0, 0)
    )
)


# Bounds/centers/radius are the entire geometry input. Retain frozen Positions,
# never grids, engines, candidates or mutable terrain; keep this in the binding.
_CACHE: OrderedDict[tuple, tuple[Position, ...]] = OrderedDict()
_LOCK = RLock()
_CELL_COUNT = 0
_ENTRY_LIMIT = 4096
_CELL_LIMIT = 524288
_CENTER_LIMIT = 64


@lru_cache(maxsize=16384)
def _radius_position(x: int, y: int) -> Position:
    """Share frozen coordinates across overlapping radius keys, with a hard bound."""
    return Position(x=x, y=y)


def scan_radius(width: int, height: int, centers: Iterable[tuple[int, int]], radius: int) -> tuple[Position, ...]:
    """Original row-major Chebyshev scan; also the uncached reference path."""
    if not centers:
        return ()
    return tuple(
        Position(x=x, y=y)
        for y in range(height)
        for x in range(width)
        if min(max(abs(x - cx), abs(y - cy)) for cx, cy in centers) <= radius
    )


def _radius_regions(width: int, height: int, centers: Iterable[tuple[int, int]], radius: int) -> tuple[Position, ...]:
    """Union clipped Chebyshev squares in the original row-major order.

    Work follows the covered rows/cells, not every map cell times every center.
    This is geometry only: occupancy, walls and terrain do not affect radius.
    """
    if radius < 0 or width <= 0 or height <= 0:
        return ()
    rectangles = []
    for cx, cy in centers:
        left, right = max(0, cx - radius), min(width - 1, cx + radius)
        top, bottom = max(0, cy - radius), min(height - 1, cy + radius)
        if left <= right and top <= bottom:
            rectangles.append((left, right, top, bottom))
    if len(rectangles) == 1:
        left, right, top, bottom = rectangles[0]
        return tuple(_radius_position(x, y) for y in range(top, bottom + 1) for x in range(left, right + 1))
    rows: dict[int, list[tuple[int, int]]] = {}
    for left, right, top, bottom in rectangles:
        for y in range(top, bottom + 1):
            rows.setdefault(y, []).append((left, right))
    cells = []
    for y, intervals in sorted(rows.items()):
        last = -1
        for left, right in sorted(intervals):
            cells.extend(_radius_position(x, y) for x in range(max(left, last + 1), right + 1))
            last = max(last, right)
    return tuple(cells)


def radius_geometry(width: int, height: int, centers: Iterable[tuple[int, int]], radius: int) -> tuple[Position, ...]:
    """Return exact immutable geometry with bounded process-wide reuse."""
    global _CELL_COUNT
    centers = frozenset(centers)
    if len(centers) > _CENTER_LIMIT:
        return _radius_regions(width, height, centers, radius)
    key = (width, height, centers, radius)
    with _LOCK:
        cells = _CACHE.get(key)
        if cells is not None:
            _CACHE.move_to_end(key)
            return cells
        cells = _radius_regions(width, height, centers, radius)
        if len(cells) <= _CELL_LIMIT:
            _CACHE[key] = cells
            _CELL_COUNT += len(cells)
            while len(_CACHE) > _ENTRY_LIMIT or _CELL_COUNT > _CELL_LIMIT:
                _, removed = _CACHE.popitem(last=False)
                _CELL_COUNT -= len(removed)
        return cells


class SquareGrid:
    def __init__(self, document: dict):
        self.route_regions = normalize(document.get('route_regions', []), document['width_squares'], document['height_squares'])
        self.width = int(document["width_squares"])
        self.height = int(document["height_squares"])
        self.square_size_ft = int(document["square_size_ft"])
        self.resonant_media = normalize_media(document.get('resonant_media', []), self.width, self.height)
        self.catch_dc = document.get('catch_dc')
        if self.catch_dc is not None and (type(self.catch_dc) is not int or self.catch_dc < 0):
            raise ValueError('Scene catch difficulty must be a nonnegative integer')
        self.starting_positions = {
            k: Position.model_validate(v)
            for k, v in document["starting_positions"].items()
        }
        self.blocked: set[tuple[int, int]] = set()
        # SIGHT_BLOCKED (tabletop maps, owner 2026-09-25): walls drawn as "blocks sight only" -
        # they block line of sight but can be walked through (curtains, mist, paper screens).
        self.opaque: set[tuple[int, int]] = set()
        self.cover: set[tuple[int, int]] = set()
        self.qi_hazard: set[tuple[int, int]] = set()
        self.drops: dict[tuple[int, int], int] = {}  # squares without ground: the feet one falls there
        self.base_movement_cost: dict[tuple[int, int], int] = {}
        self.material_regions: dict[tuple[int, int], list[dict]] = {}
        self.roof_geometry = RoofGeometry(document.get('roof_surfaces', ()))
        self.roof_surfaces = self.roof_geometry.surfaces
        # Missing heights retain the historical infinite-column wall/cover rule.
        self.terrain_heights: dict[str, dict[tuple[int, int], int | None]] = {}
        self.terrain_spans: dict[str, dict[tuple[int, int], list[tuple[int, int | None]]]] = {}
        self.occluder_policy = 'cross-v1'
        self.occluder_spans = {}
        self.centerline_cells = set()
        self._occluder_regions = document['terrain_regions']
        self.bind_occluder_policy(self.occluder_policy)
        for region in document["terrain_regions"]:
            cells = {(int(c["x"]), int(c["y"])) for c in region["cells"]}
            terrain_type = region["terrain_type"]
            height = region.get("height_ft")
            if terrain_type == "DROP":
                self.drops.update(dict.fromkeys(cells, height))
                continue
            if height is not None and (type(height) is not int or height < 0):
                raise ValueError("terrain height must be nonnegative integer feet")
            heights = self.terrain_heights.setdefault(terrain_type, {})
            spans = self.terrain_spans.setdefault(terrain_type, {})
            bottom = region.get("base_altitude_ft", 0)
            if type(bottom) is not int or bottom < 0:
                raise ValueError("terrain base altitude must be nonnegative integer feet")
            for cell in cells:
                self.material_regions.setdefault(cell, []).append({
                    'material': material_tag(region.get('material')), 'terrain_type': terrain_type,
                    'sealed': bool(region.get('sealed')), 'bottom': bottom,
                    'top': bottom + height if height is not None else None})
                if region.get('material_only'):
                    continue
                spans.setdefault(cell, []).append((bottom, bottom + height) if height is not None else (0, None))
                if cell not in heights:
                    heights[cell] = height
                elif heights[cell] is not None:
                    heights[cell] = None if height is None else max(heights[cell], height)
            if region.get('material_only'):
                continue
            if terrain_type == "BLOCKED":
                self.blocked |= cells
            elif terrain_type == "SIGHT_BLOCKED":
                self.opaque |= cells
            elif terrain_type == "SIMPLE_COVER":
                self.cover |= cells
            elif terrain_type == "QI_HAZARD":
                self.qi_hazard |= cells
            for cell in cells:
                self.base_movement_cost[cell] = int(region["movement_cost"])
        self.finite_heights = bool(self.roof_surfaces) or any(height is not None for heights in self.terrain_heights.values() for height in heights.values())
        bind(self)

    @classmethod
    def load(cls, path: Path) -> "SquareGrid":
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def bind_occluder_policy(self, policy: str) -> None:
        """General immutable-map seam: cell-v1 preserves unstamped saves;
        cross-v1 honors region occluder modes. Call before any restored query.
        No movement/cover changes; spans use integer feet, top exclusive.
        """
        from .terrain_occlusion import CELL_POLICY, CROSS_POLICY
        if policy not in {CELL_POLICY, CROSS_POLICY}:
            raise ValueError('Unknown terrain occlusion policy')
        self.occluder_policy = policy
        self.occluder_spans = {}
        self.centerline_cells = set()
        screens, solids = {}, {}
        for region in self._occluder_regions:
            if region.get('material_only'):
                continue
            if region['terrain_type'] not in {'BLOCKED', 'SIGHT_BLOCKED'}:
                continue
            mode = region.get('occluder', 'cell')
            if mode not in {'cell', 'centerline'}:
                raise ValueError('Terrain occluder must be cell or centerline')
            if policy == CELL_POLICY:
                mode = 'cell'
            height = region.get('height_ft')
            bottom = region.get('base_altitude_ft', 0) if height is not None else 0
            top = bottom + height if height is not None else None
            span = (bottom, top)
            spans = screens if region['terrain_type'] == 'SIGHT_BLOCKED' else solids
            for c in region['cells']:
                cell = (int(c['x']), int(c['y']))
                self.occluder_spans.setdefault(cell, []).append((mode, bottom, top))
                spans.setdefault(cell, set()).add(span)
                if mode == 'centerline':
                    self.centerline_cells.add(cell)
        # A sight-only span is a walk-through screen: a creature can stand in its
        # square (curtain, mist, bamboo stems), so the engine's near-endpoint rule
        # shows it at that square's near face (terrain_occlusion.endpoint_in_span).
        # One solid span of the same height in the same square removes the
        # exemption: that square is an interior, exactly as for a wall.
        self.walk_through_spans = {}
        for cell, room in screens.items():
            screen = room - solids.get(cell, set())
            if screen:
                self.walk_through_spans[cell] = screen
        if hasattr(self, 'sight_line_sources'):
            bind(self)

    @staticmethod
    def _cell_tuple(cell: Position | tuple[int, int]) -> tuple[int, int]:
        return projection(cell)

    def terrain_at(self, cell, kind: str) -> bool:
        """Whether this altitude intersects a terrain column of the given kind."""
        x, y, z = point(cell)
        columns = {"BLOCKED": self.blocked, "SIGHT_BLOCKED": self.opaque, "SIMPLE_COVER": self.cover}
        if (x, y) not in columns[kind]:
            return False
        spans = self.terrain_spans.get(kind, {}).get((x, y))
        if spans:
            return any(z * 5 >= bottom and (top is None or z * 5 < top) for bottom, top in spans)
        height = self.terrain_heights.get(kind, {}).get((x, y))
        return height is None or z * 5 < height

    def materials_at(self, cell):
        """Authored material records at an altitude; no traversal or sight grant."""
        from .terrain_materials import at
        return at(self, cell)

    def roof_at(self, x: int, y: int):
        """Highest roof over this authored cell, including an open aperture."""
        return self.roof_geometry.roof_at(x, y)

    def roof_height_at(self, x: int, y: int) -> int | None:
        """Standing height on the roof over this cell (walking rounding), or None."""
        roof = self.roof_at(x, y)
        return roof.walk_ft if roof is not None else None

    def roof_supported(self, anchor, footprint=None) -> bool:
        """Feet exactly on any solid roof cell under the creature's footprint."""
        return self.roof_geometry.supported(anchor, footprint)

    def roof_step_blocked(self, start, end, footprint=None) -> bool:
        return self.roof_geometry.step_blocked(start, end, footprint)

    def roof_ray_blocked(self, start, end, *, sight=False) -> bool:
        return self.roof_geometry.ray_blocked(start, end, sight=sight)

    def roof_cover_bonus(self, start, end) -> int:
        return self.roof_geometry.cover_bonus(start, end)

    def volume_legal(self, anchor, *, footprint=None, occupied_cells=()) -> bool:
        if self.roof_geometry.volume_blocked(anchor, footprint):
            return False
        occupied = occupied_cells if isinstance(occupied_cells, set) and (not occupied_cells or len(next(iter(occupied_cells))) == 3) else {point(cell) for cell in occupied_cells}
        return all(self.in_bounds((x, y)) and not self.terrain_at((x, y, z), "BLOCKED")
                   and (x, y, z) not in occupied for x, y, z in volume(anchor, footprint))

    def volume_step_legal(self, current, nxt, *, footprint=None, occupied_cells=()) -> bool:
        """All crossed side volumes must fit, including a vertical diagonal."""
        from itertools import combinations
        start, end = point(current), point(nxt)
        axes = [i for i in range(3) if start[i] != end[i]]
        if not axes or any(abs(start[i] - end[i]) > 1 for i in axes):
            return False
        if self.roof_step_blocked(current, nxt, footprint):
            return False
        occupied = {point(cell) for cell in occupied_cells}
        for count in range(1, len(axes) + 1):
            for selected in combinations(axes, count):
                cell = tuple(end[i] if i in selected else start[i] for i in range(3))
                if not self.volume_legal(cell, footprint=footprint, occupied_cells=occupied):
                    return False
        return True

    @classmethod
    def _cell_set(
        cls,
        cells: Iterable[Position | tuple[int, int]],
    ) -> set[tuple[int, int]]:
        if isinstance(cells, set) and all(
            isinstance(cell, tuple) and len(cell) == 2 for cell in cells
        ):
            return cells
        return {cls._cell_tuple(cell) for cell in cells}

    @staticmethod
    def footprint_cells(
        anchor: Position | tuple[int, int],
        footprint: Any | None = None,
    ) -> tuple[tuple[int, int], ...]:
        anchor_t = (anchor.x, anchor.y) if isinstance(anchor, Position) else anchor
        if footprint is None:
            return (anchor_t,)
        return tuple(footprint.occupied_cells(anchor_t))

    def in_bounds(self, cell: tuple[int, int]) -> bool:
        x, y = cell
        return 0 <= x < self.width and 0 <= y < self.height

    def drop_at(self, anchor, footprint=None) -> int:
        """The feet one falls here; 0 where any square under the creature has ground."""
        return min(self.drops.get(cell, 0) for cell in self.footprint_cells(projection(anchor), footprint)) if self.drops else 0

    def placement_legal(
        self,
        anchor: Position | tuple[int, int],
        *,
        footprint: Any | None = None,
        occupied_cells: Iterable[Position | tuple[int, int]] = (),
    ) -> bool:
        if self.roof_geometry.volume_blocked(anchor, footprint) or self.drop_at(anchor, footprint):
            return False
        cells = self.footprint_cells(anchor, footprint)
        occupied = self._cell_set(occupied_cells)
        return all(
            self.in_bounds(cell)
            and not self.terrain_at((*cell, 0), "BLOCKED")
            and cell not in occupied
            for cell in cells
        )

    @staticmethod
    def distance_cells(
        a: Position | tuple[int, int],
        b: Position | tuple[int, int],
    ) -> int:
        """The native cell metric is independent of a particular map instance."""
        ax, ay, az = point(a)
        bx, by, bz = point(b)
        return max(abs(ax - bx), abs(ay - by), abs(az - bz))

    def distance_ft(
        self,
        a: Position | tuple[int, int],
        b: Position | tuple[int, int],
    ) -> int:
        return self.distance_cells(a, b) * self.square_size_ft

    def distance_between_cell_sets(
        self,
        a_cells: Iterable[Position | tuple[int, int]],
        b_cells: Iterable[Position | tuple[int, int]],
    ) -> int:
        left = {point(cell) for cell in a_cells}
        right = {point(cell) for cell in b_cells}
        if not left or not right:
            raise ValueError("distance requires two non-empty cell sets")
        return min(max(abs(ax - bx), abs(ay - by), abs(az - bz))
                   for ax, ay, az in left for bx, by, bz in right)

    def distance_between_cell_sets_ft(
        self,
        a_cells: Iterable[Position | tuple[int, int]],
        b_cells: Iterable[Position | tuple[int, int]],
    ) -> int:
        return self.distance_between_cell_sets(a_cells, b_cells) * self.square_size_ft

    def _step_legal(
        self,
        current: tuple[int, int],
        nxt: tuple[int, int],
        occupied_cells: set[tuple[int, int]],
        footprint: Any | None,
    ) -> bool:
        if not self.placement_legal(
            nxt,
            footprint=footprint,
            occupied_cells=occupied_cells,
        ):
            return False
        dx, dy = nxt[0] - current[0], nxt[1] - current[1]
        if dx and dy:
            # A diagonal translation is legal only when the complete footprint
            # could occupy both orthogonal intermediate anchor placements. This
            # prevents any edge of a multi-cell creature from clipping a corner.
            side_a = (current[0] + dx, current[1])
            side_b = (current[0], current[1] + dy)
            if not self.placement_legal(
                side_a,
                footprint=footprint,
                occupied_cells=occupied_cells,
            ):
                return False
            if not self.placement_legal(
                side_b,
                footprint=footprint,
                occupied_cells=occupied_cells,
            ):
                return False
        return True

    @property
    def altitude_ceiling_z(self) -> int:
        """The highest authored standing altitude, in 5-foot steps (0 on a flat map).

        The general query behind every altitude-aware square enumeration (teleport
        landings, anchor choices): roofs carry walkers at ``walk_ft``; terrain
        spans retain absolute tops (``base_altitude_ft + height_ft``), not just
        thicknesses. Round upward so a top between grid levels does not hide
        the first clear standing level above it. A map with no authored heights
        returns 0. Pure geometry read: no state, no events, no rolls."""
        ceiling_ft = 0
        for roof in self.roof_surfaces:
            ceiling_ft = max(ceiling_ft, int(roof.walk_ft))
        for cells in self.terrain_spans.values():
            for spans in cells.values():
                for _, top in spans:
                    if top is not None:
                        ceiling_ft = max(ceiling_ft, top)
        # Keep the legacy zero-base height index usable for generated geometry.
        for heights in self.terrain_heights.values():
            for height in heights.values():
                if height is not None:
                    ceiling_ft = max(ceiling_ft, height)
        return (ceiling_ft + 4) // 5

    def step_legal(
        self,
        current: Position | tuple[int, int],
        nxt: Position | tuple[int, int],
        *,
        occupied_cells: Iterable[Position | tuple[int, int]] = (),
        footprint: Any | None = None,
    ) -> bool:
        current_t = self._cell_tuple(current)
        next_t = self._cell_tuple(nxt)
        dx, dy = next_t[0] - current_t[0], next_t[1] - current_t[1]
        if (dx, dy) not in NEIGHBORS:
            return False
        return self._step_legal(
            current_t,
            next_t,
            self._cell_set(occupied_cells),
            footprint,
        )

    def movement_step_multiplier(
        self,
        current: Position | tuple[int, int],
        nxt: Position | tuple[int, int],
        *,
        footprint: Any | None = None,
        difficult_cells: set[tuple[int, int]] | None = None,
        extra_step_multiplier: int = 0,
    ) -> int:

        current_cells = set(self.footprint_cells(current, footprint))
        next_cells = set(self.footprint_cells(nxt, footprint))
        entered = next_cells - current_cells
        evaluated = entered or next_cells
        difficult = difficult_cells or set()
        multiplier = 1
        for cell in evaluated:
            multiplier = max(multiplier, terrain_cost(self, cell))
            if cell in difficult:
                multiplier = max(multiplier, 2)
        return multiplier + extra_step_multiplier

    def shortest_path(
        self,
        start: Position,
        goal: Position,
        *,
        occupied: Iterable[Position | tuple[int, int]] = (),
        occupied_cells: Iterable[Position | tuple[int, int]] | None = None,
        difficult_cells: set[tuple[int, int]] | None = None,
        end_blocked_cells: Iterable[Position | tuple[int, int]] = (),
        max_cost_ft: int | None = None,
        footprint: Any | None = None,
        edge_allowed: Callable[[Position, Position], bool] | None = None,
        extra_step_multiplier: int = 0,
        extra_step_cost_ft: int = 0,
        edge_surcharge: Callable[[Position, Position], int] | None = None,
        edge_limit: Callable[[Position, Position], int] | None = None,
    ) -> tuple[tuple[Position, ...], int] | None:
        """Shortest legal route; edge_limit may further cap cumulative cost at each step."""
        start_t, goal_t = (start.x, start.y), (goal.x, goal.y)
        occupied_t = self._cell_set(occupied)
        if occupied_cells is not None:
            occupied_t |= self._cell_set(occupied_cells)
        difficult = difficult_cells or set()
        if not self.placement_legal(
            start_t,
            footprint=footprint,
            occupied_cells=(),
        ):
            return None
        if not self.placement_legal(
            goal_t,
            footprint=footprint,
            occupied_cells=occupied_t | self._cell_set(end_blocked_cells),
        ):
            return None
        queue: list[tuple[int, int, int, tuple[int, int]]] = [
            (0, start_t[1], start_t[0], start_t)
        ]
        best = {start_t: 0}
        previous: dict[tuple[int, int], set[tuple[int, int]]] = {}
        while queue:
            cost, _, _, cell = heapq.heappop(queue)
            if cost != best[cell]:
                continue
            if cell == goal_t:
                path = self._straight_path(start_t, goal_t, previous)
                return tuple(Position(x=x, y=y) for x, y in path), cost
            for dx, dy in NEIGHBORS:
                nxt = (cell[0] + dx, cell[1] + dy)
                if not self._step_legal(cell, nxt, occupied_t, footprint):
                    continue
                if edge_allowed is not None and not edge_allowed(Position(x=cell[0], y=cell[1]), Position(x=nxt[0], y=nxt[1])):
                    continue
                multiplier = self.movement_step_multiplier(
                    cell,
                    nxt,
                    footprint=footprint,
                    difficult_cells=difficult,
                    extra_step_multiplier=extra_step_multiplier,
                )
                if multiplier <= 0:
                    continue
                extra = edge_surcharge(Position(x=cell[0], y=cell[1]), Position(x=nxt[0], y=nxt[1])) if edge_surcharge is not None else 0
                if type(extra) is not int or extra < 0:
                    raise ValueError('Movement edge surcharge requires nonnegative integer feet')
                new_cost = cost + self.square_size_ft * multiplier + extra_step_cost_ft + extra
                if max_cost_ft is not None and new_cost > max_cost_ft:
                    continue
                if edge_limit is not None and new_cost > edge_limit(Position(x=cell[0], y=cell[1]), Position(x=nxt[0], y=nxt[1])):
                    continue
                if new_cost < best.get(nxt, 10**9):
                    best[nxt] = new_cost
                    previous[nxt] = {cell}
                    heapq.heappush(queue, (new_cost, nxt[1], nxt[0], nxt))
                elif new_cost == best.get(nxt):
                    previous[nxt].add(cell)
        return None

    @staticmethod
    def _straight_path(start, goal, previous):
        """Choose among cost-optimal predecessors nearest the start→goal line.

        Integer cross-products avoid floating-point ties. Equal deviations prefer
        continuing the current segment, then stable coordinates. The predecessor
        DAG strictly decreases cost, retaining terrain/corner/footprint legality.
        """
        dx, dy = goal[0] - start[0], goal[1] - start[1]
        path = [goal]
        while path[-1] != start:
            cell = path[-1]
            direction = (path[-2][0] - cell[0], path[-2][1] - cell[1]) if len(path) > 1 else None
            def rank(p):
                cross = abs(dx * (p[1] - start[1]) - dy * (p[0] - start[0]))
                turn = direction is not None and (cell[0] - p[0], cell[1] - p[1]) != direction
                return cross, turn, p[1], p[0], p[2:]
            path.append(min(previous[cell], key=rank))
        return list(reversed(path))

    def reachable(
        self,
        start: Position,
        *,
        movement_ft: int,
        occupied: Iterable[Position | tuple[int, int]] = (),
        occupied_cells: Iterable[Position | tuple[int, int]] | None = None,
        difficult_cells: set[tuple[int, int]] | None = None,
        end_blocked_cells: Iterable[Position | tuple[int, int]] = (),
        footprint: Any | None = None,
        edge_allowed: Callable[[Position, Position], bool] | None = None,
        extra_step_cost_ft: int = 0,
        edge_surcharge: Callable[[Position, Position], int] | None = None,
        extra_step_multiplier: int = 0,
        path_selector=None,
        crossing=None,
        edge_limit: Callable[[Position, Position], int] | None = None,
    ) -> dict[Position, tuple[tuple[Position, ...], int]]:
        """Cost-optimal legal paths; an optional pure edge predicate prunes steps.

        Apply restrictions while searching, so a forbidden shortest path cannot
        hide legal equal-cost or longer routes. None preserves legacy tie order.
        An optional nonnegative per-square surcharge adds to terrain cost;
        zero preserves the original paths and tie order.
        Optional granted_movement.CrossingConstraint adds a progress coordinate
        to search nodes (x, y, phase); geometry and prices still use (x, y).
        Selectors, if supplied, see that expanded cost-optimal DAG.
        Optional edge_limit further caps cumulative cost at each real edge.
        """
        if type(extra_step_cost_ft) is not int or extra_step_cost_ft < 0:
            raise ValueError("Movement surcharge requires nonnegative integer feet")
        start_t = (start.x, start.y)
        occupied_t = self._cell_set(occupied)
        if occupied_cells is not None:
            occupied_t |= self._cell_set(occupied_cells)
        difficult = difficult_cells or set()
        if not self.placement_legal(start_t, footprint=footprint):
            return {}

        origin = (*start_t, crossing.phase(start_t)) if crossing is not None else start_t
        queue = [(0, start_t[1], start_t[0], origin)]
        best, previous = {origin: 0}, {}
        while queue:
            cost, _, _, node = heapq.heappop(queue)
            if cost != best[node]:
                continue
            cell = node[:2]
            for dx, dy in NEIGHBORS:
                anchor = (cell[0] + dx, cell[1] + dy)
                if not self._step_legal(cell, anchor, occupied_t, footprint):
                    continue
                if edge_allowed is not None and not edge_allowed(Position(x=cell[0], y=cell[1]), Position(x=anchor[0], y=anchor[1])):
                    continue
                if crossing is not None:
                    phase = crossing.phase(anchor, node[2])
                    if phase is None:
                        continue
                    nxt = (*anchor, phase)
                else:
                    nxt = anchor
                multiplier = self.movement_step_multiplier(
                    cell,
                    anchor,
                    footprint=footprint,
                    difficult_cells=difficult,
                    extra_step_multiplier=extra_step_multiplier,
                )
                if multiplier <= 0:
                    continue
                extra = edge_surcharge(Position(x=cell[0], y=cell[1]), Position(x=nxt[0], y=nxt[1])) if edge_surcharge is not None else 0
                if type(extra) is not int or extra < 0:
                    raise ValueError('Movement edge surcharge requires nonnegative integer feet')
                new_cost = cost + self.square_size_ft * multiplier + extra_step_cost_ft + extra
                if new_cost > movement_ft:
                    continue
                if edge_limit is not None and new_cost > edge_limit(Position(x=cell[0], y=cell[1]), Position(x=nxt[0], y=nxt[1])):
                    continue
                if new_cost < best.get(nxt, 10**9):
                    best[nxt] = new_cost
                    previous[nxt] = {node}
                    heapq.heappush(queue, (new_cost, nxt[1], nxt[0], nxt))
                elif new_cost == best.get(nxt):
                    previous[nxt].add(node)

        # A selector sees only the native cost-optimal DAG. It cannot admit
        # a new edge, change a cost, or remove a reachable destination.
        selected = path_selector(origin, MappingProxyType({cell: frozenset(parents) for cell, parents in previous.items()}),
                                 MappingProxyType(best), None) if path_selector else {}
        results: dict[Position, tuple[tuple[Position, ...], int]] = {}
        end_blocked = self._cell_set(end_blocked_cells)
        for node, cost in best.items():
            goal_t = node[:2]
            if (goal_t == start_t or (crossing is not None and not crossing.accepts(node[2]))
                    or (end_blocked and not self.placement_legal(goal_t, footprint=footprint, occupied_cells=end_blocked))):
                continue
            goal = Position(x=goal_t[0], y=goal_t[1])
            if goal in results and results[goal][1] <= cost:
                continue
            path = selected.get(node) or self._straight_path(origin, node, previous)
            if path[0] != origin or path[-1] != node or any(a not in previous.get(b, ()) for a, b in zip(path, path[1:])):
                raise ValueError("Route selection must use an equal-cost native path")
            results[goal] = (
                tuple(Position(x=p[0], y=p[1]) for p in path),
                cost,
            )
        return results

    @staticmethod
    def compress_path(path: tuple[Position, ...]) -> tuple[Position, ...]:
        if len(path) <= 2:
            return path
        compressed = [path[0]]
        last_dx = path[1].x - path[0].x
        last_dy = path[1].y - path[0].y
        last_dz = path[1].z - path[0].z
        for i in range(1, len(path) - 1):
            dx = path[i + 1].x - path[i].x
            dy = path[i + 1].y - path[i].y
            dz = path[i + 1].z - path[i].z
            if (dx, dy, dz) != (last_dx, last_dy, last_dz):
                compressed.append(path[i])
                last_dx, last_dy, last_dz = dx, dy, dz
        compressed.append(path[-1])
        return tuple(compressed)

    def effect_ray_cells(self, start: Position, end: Position) -> tuple[tuple[int, int, int], ...]:
        """Physical area ray; all crossed voxel interiors, with integer tie rules."""
        from .space import effect_ray
        return effect_ray(start, end)

    def ray_cells(self, start: Position, end: Position) -> tuple[tuple[int, int], ...]:
        x0, y0, x1, y1 = start.x, start.y, end.x, end.y
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        cells = []
        while True:
            cells.append((x0, y0))
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy
        return tuple(cells)

    def line_of_sight(
        self,
        start: Position,
        end: Position,
        *,
        obscured_cells: set[tuple[int, int]] | None = None,
    ) -> bool:
        known, key = answers(self), (point(start), point(end))
        if key not in known:
            # General terrain seam: finite spans use the actual segment height,
            # including dynamic object/wall spans; infinite cells keep their raster.
            known[key] = not self.roof_ray_blocked(start, end, sight=True) and terrain_visible(self, start, end)
        if not known[key]:
            return False
        if not obscured_cells:
            return True
        ray = spatial_ray(start, end) if start.z or end.z else self.ray_cells(start, end)
        for cell in ray[1:-1]:
            if obscured_cells and (point(cell) in obscured_cells or projection(cell) in obscured_cells):
                return False
        if obscured_cells and (
            point(start) in obscured_cells or projection(start) in obscured_cells
            or point(end) in obscured_cells or projection(end) in obscured_cells
        ):
            return False
        return True

    def line_of_physical_transmission(self, start: Position, end: Position) -> bool:
        """Whether a physical signal can pass between points through represented solid terrain.

        This deliberately ignores sight-only terrain and visual obscuration. It is
        suitable for contact or vibration senses; visual queries should continue
        to use :meth:`line_of_sight` and the engine's zone-aware sight policy.
        """
        ray = spatial_ray(start, end) if start.z or end.z else self.ray_cells(start, end)
        if self.centerline_cells:
            # Check only BLOCKED regions: occluder_spans also contains
            # SIGHT_BLOCKED geometry, which must not stop physical transmission.
            from .terrain_occlusion import cross_hit
            cells = {tuple(cell[:2]): (cell[2] * 5 if len(cell) > 2 else 0) for cell in ray[1:-1]}
            for region in self._occluder_regions:
                if region['terrain_type'] != 'BLOCKED':
                    continue
                mode = region.get('occluder', 'cell') if self.occluder_policy == 'cross-v1' else 'cell'
                bottom = region.get('base_altitude_ft', 0) if region.get('height_ft') is not None else 0
                top = bottom + region['height_ft'] if region.get('height_ft') is not None else None
                for raw in region['cells']:
                    cell = (int(raw['x']), int(raw['y']))
                    if mode == 'centerline':
                        if cross_hit(start, end, cell, bottom, top):
                            return False
                    elif cell in cells and bottom <= cells[cell] and (top is None or cells[cell] < top):
                        return False
            return True
        return not any(self.terrain_at(cell, 'BLOCKED') for cell in ray[1:-1])

    def line_of_sight_between_cell_sets(
        self,
        a_cells: Iterable[Position | tuple[int, int]],
        b_cells: Iterable[Position | tuple[int, int]],
        *,
        obscured_cells: set[tuple[int, int]] | None = None,
    ) -> bool:
        left = sorted({point(cell) for cell in a_cells})
        right = sorted({point(cell) for cell in b_cells})
        known = {} if obscured_cells else answers(self)
        return any(
            known[a, b] if (a, b) in known else
            self.line_of_sight(position(a), position(b), obscured_cells=obscured_cells)
            for a in left
            for b in right
        )

    def cover_bonus(self, start: Position, end: Position) -> int:
        roof = self.roof_cover_bonus(start, end)
        if not self.cover:
            return roof
        return max(roof, (
            2
            if any(
                self.terrain_at(cell, "SIMPLE_COVER")
                for cell in (spatial_ray(start, end) if start.z or end.z else self.ray_cells(start, end))[1:-1]
            )
            else 0
        ))

    def cover_bonus_between_cell_sets(
        self,
        attacker_cells: Iterable[Position | tuple[int, int]],
        target_cells: Iterable[Position | tuple[int, int]],
        *,
        obscured_cells: set[tuple[int, int]] | None = None,
    ) -> int:
        # The attacker may use any legal sight line from its occupied footprint
        # to any exposed target cell. Cover applies only when every available
        # legal line crosses typed cover geometry.
        bonuses: list[int] = []
        for a in sorted({point(cell) for cell in attacker_cells}):
            for b in sorted({point(cell) for cell in target_cells}):
                start = position(a)
                end = position(b)
                if self.line_of_sight(
                    start,
                    end,
                    obscured_cells=obscured_cells,
                ):
                    bonuses.append(self.cover_bonus(start, end))
        return min(bonuses) if bonuses else 0

    def cells_in_radius(self, center: Position, radius_cells: int) -> tuple[Position, ...]:
        cells = self.cells_in_radius_of_cells((center,), radius_cells)
        return tuple(p.model_copy(update={"z": center.z}) for p in cells) if center.z else cells

    def cells_in_radius_of_cells(
        self,
        centers: Iterable[Position | tuple[int, int]],
        radius_cells: int,
    ) -> tuple[Position, ...]:
        return radius_geometry(self.width, self.height, self._cell_set(centers), radius_cells)
