"""Volume membership for areas; stored cells remain compact drawing projections."""
from itertools import product

from .area_projection import cells as area_cells, geometry_key
from .gate2_runtime_models import Position
from .sight_lines import answers
from .space import point, position
from .read_queries import memo, presentation_active, presentation_memo, shared_query
from .volume_queries import positions


def reaches(engine, vertex, aim, destination, area, *, everywhere=False):
    """Whether an area gets to one cube. ``everywhere``: it lies on the map and is asked about square after square."""
    from .typed_executor import in_area
    if not in_area(engine, vertex, aim, destination, area):
        return False
    if not area.get('spreads'):
        return True
    grid, minimum = engine.grid, area.get('opening_width_milliinch')
    if minimum is not None:
        from .opening_passage import grid_with_minimum
        grid = grid_with_minimum(engine, minimum)
    if grid is engine.grid and not (vertex.z or aim.z or destination.z or grid.finite_heights):
        return destination in area_cells(engine, vertex, aim, area)
    # Only height-aware spreading needs volume search. Flat darkness keeps its plane projection.
    known = answers(grid) if grid is engine.grid else {}
    if 'ceiling' not in known:
        known['ceiling'] = grid.altitude_ceiling_z
    x, y, z = target = point(destination)
    top = max(known['ceiling'], vertex.z, aim.z, z)  # the sky above is as open as the first level over the roofs
    key = ('spread', point(vertex), point(aim), geometry_key(area), top)
    spread = known.get(key)
    if spread is None:
        if not everywhere and _straight(engine, grid, vertex, aim, area, target):
            return True
        steps = known.get(('steps', top)) or known.setdefault(('steps', top), _steps(grid, top))
        spread = known[key] = _spread(engine, grid, steps, vertex, aim, area, top)
    return grid.in_bounds((x, y)) and bool(spread >> _cube(grid, x, y, z) & 1)


def _straight(engine, grid, vertex, aim, area, target):
    """An open straight walk from the middle settles it; only something in the way needs the full spread."""
    from .typed_executor import in_area
    cell = point(aim)
    while cell != target:
        nxt = tuple(a + (b > a) - (b < a) for a, b in zip(cell, target))
        if not (in_area(engine, vertex, aim, position(nxt), area) and grid.volume_step_legal(cell, nxt)):
            return False
        cell = nxt
    return True


def _cube(grid, x, y, z=0):
    """A cube's bit on a board: one whole number for all the cubes of the map, with an empty edge so that no step wraps around."""
    return x + 1 + (grid.width + 2) * (y + 1 + (grid.height + 2) * z)


def _steps(grid, top):
    """The steps the map lets every area on it walk, as in grid.volume_step_legal: how far each goes on a board, and the cubes it may leave."""
    roofs, free, lids, steps = grid.roof_geometry.by_cell, 0, 0, []
    for x, y, z in product(range(grid.width), range(grid.height), range(top + 1)):
        roofed = (x, y) in roofs
        if not roofed and (x, y) not in grid.blocked or grid.volume_legal((x, y, z)):  # nothing solid in the cube
            free |= 1 << _cube(grid, x, y, z)
        if roofed and grid.roof_step_blocked((x, y, z), (x, y, z + 1)):  # a roof between the cube and the one above it
            lids |= 1 << _cube(grid, x, y, z)
    middle = _cube(grid, 0, 0)

    def beside(board, dx, dy, dz):  # the cubes whose neighbour that way is on the board
        far = _cube(grid, dx, dy, dz) - middle
        return board >> far if far >= 0 else board << -far
    for dx, dy, dz in product((-1, 0, 1), repeat=3):
        leave = -1
        for cx, cy in {(0, 0), (dx, 0), (0, dy), (dx, dy)}:  # a slanting step does not squeeze past a corner
            for cz in {0, dz}:
                if cx or cy or cz:
                    leave &= beside(free, cx, cy, cz)
            if dz:
                leave &= ~beside(lids, cx, cy, min(0, dz))
        if dx or dy or dz:
            steps.append((_cube(grid, dx, dy, dz) - middle, leave))
    return steps


def _spread(engine, grid, steps, vertex, aim, area, top):
    """The board of every cube an area walks to from its middle, all its edge one step at a time."""
    from .typed_executor import _Cell, _in_shape, _squares_around
    inside, (row, rows), shape = _in_shape(engine, vertex, aim, area), _squares_around(engine, vertex, aim, area), 0
    for y, z in product(rows, range(top + 1)):  # no shape has a gap in it: its first and last cube settle a row
        first = next((x for x in row if inside(_Cell(x, y, z))), None)
        if first is not None:
            last = next(x for x in reversed(row) if inside(_Cell(x, y, z)))
            shape |= (2 << last - first) - 1 << _cube(grid, first, y, z)
    found = edge = 1 << _cube(grid, *point(aim))
    while edge:
        reached = 0
        for far, leave in steps:
            reached |= (edge & leave) << far if far > 0 else (edge & leave) >> -far
        edge = reached & shape & ~found
        found |= edge
    return found


def actor_in_area(engine, actor, vertex, aim, area):
    """Pure volume membership, shared by targeting, area risk and zone queries.

    A preview may ask again for each effect/save branch at the same placement.
    Reuse only in a read frame; actor_positions retains the actor object.
    Actor projections, explicit positions, vertices and aims stay distinct.
    Geometry specification is bound once per object; holding it prevents ID
    recycling. Recipient filters are applied by the caller, not by reaches.
    The pure-query contract forbids spec mutations during the frame.
    """
    geometry = memo(engine, ('area_signature', id(area)), lambda: (area, geometry_key(area)))[1]
    key = ('area_member', id(actor), point(actor.position), geometry, point(vertex), point(aim))
    return shared_query(engine, key, lambda: any(reaches(engine, vertex, aim, cell, area)
                                                for cell in actor_positions(engine, actor)), refs=(actor,))


def actor_positions(engine, actor):
    """Index immutable volume positions within one pure geometry query.

    Area previews and terrain membership share this helper. Explicit projected
    origins stay separate; outside a read frame every call computes afresh.
    No Position or footprint is retained in saved state.
    """
    memo(engine, ('volume_actor', id(actor)), lambda: actor)
    key = ('volume_positions', id(actor), point(actor.position))
    return memo(engine, key, lambda: positions(engine._actor_volume(actor), position))


def zone_contains(engine, actor, zone, *, at=None):
    """Check membership, optionally clipping the footprint to saved cells.

    footprint_is_authoritative is a general zone seam: affected_cells defines
    the effective horizontal footprint while native shape and height continue
    to define the zone's vertical volume. Clipping only ever narrows columns;
    it never invents altitude, so a retained wall section or single space still
    reports membership strictly inside its own recorded extent.
    """
    if not presentation_active(engine):
        return positions_inside_zone(engine, engine._actor_volume(actor, at), zone)
    positions = tuple(engine._actor_volume(actor, at))
    key = ('zone_contains', id(zone), frozenset(positions))
    # Key the actual occupied volume, including temporary size projections.
    # Retain the zone until the read ends to prevent identity reuse.
    return presentation_memo(engine, key, lambda: (zone,
        positions_inside_zone(engine, positions, zone)))[1]


def _zone_columns(engine, zone):
    """Surviving columns for one area, shared inside a query.

    Building the column set from ``affected_cells`` (and subtracting removed
    sections) is fixed for one unchanged area object, while membership is asked
    for many projected creatures and path cells. Hold the area for the frame so
    an id cannot be reused, and return immutable data.
    """
    def build():
        spec = zone.trigger_profile
        suppressed = spec.get('suppressed') or []
        if any(row.get('all') for row in suppressed):
            return frozenset()
        columns = {(cell.x, cell.y) for cell in zone.affected_cells}
        held = {tuple(cell)[:2] for row in suppressed for cell in row.get('cells') or []}
        return frozenset(columns - held)

    return shared_query(engine, ('zone_columns', id(zone)), build, refs=(zone,))


def _grown(zone):
    """The zone's stored profile at the size it has now (zones.spec_size_ft)."""
    spec = zone.trigger_profile
    if not spec.get('size_delta_ft'):
        return spec
    from .zones import spec_size_ft

    return {**spec, 'size_ft': spec_size_ft(spec)}


def uses_shape(zone):
    """Whether membership uses the native volume rather than the drawn columns."""
    spec = zone.trigger_profile
    return (zone.radius_cells > 0 and (spec.get('size_ft') or spec.get('size_delta_ft'))
            and spec.get('footprint_height_ft') is None
            and spec.get('shape') not in (None, 'wall', 'painted', 'cube', 'square'))


def positions_inside_zone(engine, positions, zone):
    """Public point-volume query shared by actor membership and attack paths.

    Positions are integer grid triples, not display cells. Native shape/height,
    authoritative footprints and suppressed columns determine membership.
    This pure query neither widens a footprint nor changes saved zone state.
    """
    spec = _grown(zone)
    if uses_shape(zone):
        # Only clipped shapes need the drawing too: do not refill missing sections.
        if spec.get('footprint_is_authoritative') or spec.get('suppressed'):
            columns = _zone_columns(engine, zone)
            positions = ((x, y, z) for x, y, z in positions if (x, y) in columns)
        vertex = position(spec.get('area_vertex', point(zone.center)))
        lies = bool(zone.affected_cells)  # a trial placement (zones.prospective_zone) is not drawn: only its creatures are asked about
        return any(reaches(engine, vertex, zone.center, position(cell), spec, everywhere=lies) for cell in positions)
    columns = _zone_columns(engine, zone)
    # Explicit footprint extrusions keep their recorded columns and base plane.
    # The exclusive top is independent of the display shape/radius. Unstamped
    # saved areas retain their historical geometry below.
    height = spec.get('footprint_height_ft')
    if height is not None:
        if type(height) is not int or height <= 0:
            raise ValueError('footprint_height_ft must be positive integer feet')
        base = zone.center.z * engine.grid.square_size_ft
        return any((x, y) in columns and base <= z * engine.grid.square_size_ft < base + height
                   for x, y, z in positions)
    # A saved block owns its recorded horizontal footprint, including legacy
    # cubes. New blocks already record the half-open grid geometry. Altitude
    # uses the block's size; radial membership is a separate rule below.
    if spec.get('shape') in ('cube', 'square') and spec.get('size_ft'):
        half = int(spec['size_ft']) / 2
        return any((x, y) in columns and -half <= (z-zone.center.z)*engine.grid.square_size_ft < half
                   for x, y, z in positions)
    # Explicit painted terrain stays on its stated plane. Radius-backed native
    # zones and plug-in auras also extend above/below the recorded center.
    if spec.get('wall'):
        height = spec['wall'].get('height_ft')
        base = spec['wall'].get('base_altitude_ft', zone.center.z*5)
        return any((x, y) in columns and (height is None or base <= z*5 < base+height)
                   for x, y, z in positions)
    radius = zone.radius_cells
    return any((x, y) in columns and abs(z-zone.center.z) <= radius
               for x, y, z in positions)


def zone_contains_cells(engine, volume, zone):
    """Shared whole-delivery membership query using the attack-path geometry.

    Any supplied cell must intersect the live native zone. Callers requiring
    complete containment query each cell separately. Delegate to the same
    public query as actor membership so suppression and clipping stay shared.
    """
    return positions_inside_zone(engine, volume, zone)


def zone_volume_cells(engine, zone):
    """Stream a zone's native 3D region for exact whole-delivery consumers.

    Source-region defenses use this without pretending the creator is the
    source. Native cube/painted footprints, clipping and explicit extrusion
    retain their stored columns; radial/ray shapes use native area geometry.
    Unbounded walls have unknown complete volume and yield no proof. The
    iterator is resolution-local, never persisted, and allows early rejection.
    """
    spec = _grown(zone)
    columns = sorted({(p.x, p.y) for p in zone.affected_cells})
    square = engine.grid.square_size_ft
    height = spec.get('footprint_height_ft')
    wall = spec.get('wall')
    if height is not None:
        zs = range(zone.center.z, zone.center.z + (int(height) + square - 1) // square)
    elif wall:
        height = wall.get('height_ft')
        if height is None:
            return
        # Match the native wall membership above, whose stored altitude unit
        # is five feet even in legacy grids with a different square size.
        unit = 5
        base = int(wall.get('base_altitude_ft', zone.center.z * unit))
        zs = range(max(0, (base + unit - 1) // unit), (base + int(height) + unit - 1) // unit)
    elif spec.get('shape') in ('cube', 'square') and spec.get('size_ft'):
        reach = int(spec['size_ft']) // square + 1
        zs = range(max(0, zone.center.z - reach), zone.center.z + reach + 1)
    elif zone.radius_cells > 0 and spec.get('shape') not in (None, 'wall', 'painted') and spec.get('size_ft'):
        from .typed_executor import area_cells
        vertex = position(spec.get('area_vertex', point(zone.center)))
        for p in area_cells(engine, vertex, zone.center, spec, include_altitude=True):
            cell = (p.x, p.y, p.z)
            if zone_contains_cells(engine, [cell], zone):
                yield cell
        return
    else:
        zs = range(max(0, zone.center.z - zone.radius_cells), zone.center.z + zone.radius_cells + 1)
    for x, y in columns:
        for z in zs:
            cell = (x, y, z)
            if zone_contains_cells(engine, [cell], zone):
                yield cell


def zone_volume_inside(engine, source, destination):
    """True only with nonempty, complete source-region containment evidence."""
    seen = False
    for cell in zone_volume_cells(engine, source):
        seen = True
        if not zone_contains_cells(engine, [cell], destination):
            return False
    return seen


def display_cells(engine, zone):
    """Effective plane footprint for Table shading, including continued old zones.

    Stored cells and journals remain untouched. Round zones use current radial
    geometry; cubes, squares, explicit paint and walls retain recorded cells.
    The continuation dialog already discloses changed engine behavior.
    """
    spec = zone.trigger_profile
    if (zone.radius_cells > 0 and spec.get('shape') not in (None, 'wall', 'painted', 'cube', 'square')
            and spec.get('size_ft')):
        from .typed_executor import area_cells
        vertex = position(spec.get('area_vertex', point(zone.center)))
        cells = area_cells(engine, vertex, zone.center, spec)
        if spec.get('footprint_is_authoritative'):
            recorded = {(p.x, p.y) for p in zone.affected_cells}
            return tuple(p for p in cells if (p.x, p.y) in recorded)
        return cells
    return zone.affected_cells


def difficult_at(engine, actor, destination):
    """Volumetric difficult areas affect flying movement; ground paint does not.

    Route searches price many edges entering the same cell. Reuse its boolean
    only in the existing read frame, keyed by state version/event sequence in
    read_queries.memo and by actor object, actual origin and destination here.
    Outside a read query (including execution), always compute afresh.
    """
    return memo(engine, ('area_difficult', id(actor), point(actor.position), point(destination)),
                lambda: (actor, _difficult_at(engine, actor, destination)))[1]


def _rough_areas(engine, actor):
    """The areas whose ground is difficult for this creature, and the squares it is excused on. An area with a height of
    its own may judge the creature by where it stands, so those are asked again at each square."""
    from . import zones
    from .motion import exempt_cells, ignores_area_difficult

    def collect():
        if ignores_area_difficult(engine, actor):
            return actor, (), ()
        areas = [zone for zone in zones.typed_zones(engine)
                 if zone.trigger_profile.get('shape') and zone.owner_id != zones.MAP_OWNER]
        # These are ground an ability made, so only a benefit that ignores ALL difficult terrain reaches it (the
        # "magical" scope); Death's Court of the Ninth Grave says "nonmagical" and does not (combat/motion.py exempt_cells).
        return (actor, exempt_cells(engine, actor, terrain="magical"),
                [zone for zone in areas if zone.trigger_profile.get('footprint_height_ft') is not None
                 or zones.zone_is_difficult(engine, zone, actor)])
    return memo(engine, ('rough_areas', id(actor), point(actor.position)), collect)[1:]


def _difficult_at(engine, actor, destination):
    from . import zones
    excused, areas = _rough_areas(engine, actor)
    if (destination.x, destination.y) in excused:
        return False
    return any(zone_contains(engine, actor, zone, at=destination)
               and (zone.trigger_profile.get('footprint_height_ft') is None
                    or zones.zone_is_difficult(engine, zone, actor.model_copy(update={'position': destination})))
               for zone in areas)


# Shared bounds-safe positions for extension placement and movement scans.
#
# Used by Smoke Veil, Ash Core, Banner, Falling Tree, Exorcist, Magma Crust,
# Mercy Flayer, Seraphic Molter, Thread the Object, Trap, Vessel and Vermilion Gate. Bounds are
# checked on integers before constructing the validated Position; callers still
# check blocked squares, occupancy, footprints and movement rules themselves.
from copy import deepcopy


def supported_at(engine, point):
    if not engine.grid.volume_legal(point):
        return False
    return point.z == 0 or engine.grid.terrain_at((point.x, point.y, point.z - 1), 'BLOCKED')


def _bound(action):
    typed = (getattr(action, 'parameters', None) or {}).get('typed') or {}
    return (typed.get('area') or {}).get('surface_bound') is True or any(
        row.get('surface_bound') is True for row in typed.get('effects') or [] if isinstance(row, dict))


def surface_target(engine, actor, candidate, action):
    if not _bound(action):
        return None
    point = getattr(candidate, 'destination', None)
    if point is not None:
        return None if supported_at(engine, point) else False
    from .falling import supported
    targets = [engine.state.actors[aid] for aid in candidate.target_ids if aid in engine.state.actors]
    return None if targets and all(supported(engine, target) for target in targets) else False


def surface_recipient(engine, zone, creature):
    if not _bound(engine.action_catalog.get(zone.source_definition_id)):
        return None
    from .falling import supported
    return None if creature.position.z == zone.center.z and supported(engine, creature) else False


def movable(engine, actor, source):
    from . import zones, concentration
    def technique(action):
        typed = (getattr(action, 'parameters', None) or {}).get('typed') or {}
        return typed.get('option_of') or typed.get('source')
    wanted = technique(engine.action_catalog.get(source)) or source
    return [zone for zone in zones.typed_zones(engine) if zone.active and zone.owner_id == actor.entity_id
            and (zone.source_definition_id == source or technique(engine.action_catalog.get(zone.source_definition_id)) == wanted)
            and zone.concentration_link and concentration.concentrating_on(actor, zone.source_definition_id)]


def translation(engine, zone, aim, maximum, minimum=0):
    """Pure translated positions, or None when any part lacks a continuous surface."""
    if aim.z != zone.center.z or aim == zone.center or not minimum <= engine.grid.distance_ft(zone.center, aim) <= maximum:
        return None
    # A rigid area can turn a corner, but cannot cut a diagonal through solids.
    # Breadth-first search finds a continuous route within the printed budget.
    from collections import deque
    size = engine.grid.square_size_ft
    steps = maximum // size
    goal = (aim.x-zone.center.x, aim.y-zone.center.y)
    pending = deque([((0, 0), 0)])
    visited = {(0, 0)}

    def shifted(offset):
        result = []
        for cell in zone.affected_cells:
            x, y = cell.x+offset[0], cell.y+offset[1]
            if not engine.grid.in_bounds((x, y)):
                return None
            point = Position(x=x, y=y, z=cell.z)
            if not supported_at(engine, point):
                return None
            result.append(point)
        return result

    while pending:
        offset, distance = pending.popleft()
        if offset == goal:
            return shifted(offset)
        if distance >= steps:
            continue
        previous = shifted(offset)
        if previous is None:
            continue
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if not dx and not dy:
                    continue
                nxt = (offset[0]+dx, offset[1]+dy)
                if nxt in visited:
                    continue
                # Both orthogonal swept footprints must have floor as well as
                # free volume. Endpoint support alone can bridge empty air.
                if dx and dy and (shifted((offset[0]+dx, offset[1])) is None
                                  or shifted((offset[0], offset[1]+dy)) is None):
                    continue
                moved = shifted(nxt)
                if moved is None or any(not engine.grid.volume_step_legal(old, new)
                                        for old, new in zip(previous, moved)):
                    continue
                visited.add(nxt)
                pending.append((nxt, distance+1))
    return None


def destinations(engine, actor, action, spec):
    """Pure perceived endpoints around each owned area, without a casting-range cap."""
    from . import targeting, area_knowledge
    points = {}
    steps = spec['max_ft'] // engine.grid.square_size_ft
    for zone in movable(engine, actor, spec['source']):
        for dx in range(-steps, steps+1):
            for dy in range(-steps, steps+1):
                aim = map_position(engine, zone.center.x+dx, zone.center.y+dy, z=zone.center.z)
                if aim is None or not targeting.line_of_effect(engine, actor, destination=aim) \
                        or not area_knowledge.origin_allowed(engine, actor, action, aim):
                    continue
                if translation(engine, zone, aim, spec['max_ft'], spec.get('min_ft', 0)) is not None:
                    points[(aim.x, aim.y, aim.z)] = aim
    return [points[key] for key in sorted(points)]


def moving_surface(engine, actor, candidate, action):
    spec = (getattr(action, 'parameters', None) or {}).get('surface_translation')
    if spec is None:
        return None
    aim = getattr(candidate, 'destination', None)
    if aim is None:
        return bool(destinations(engine, actor, action, spec))
    return any(translation(engine, zone, aim, spec['max_ft'], spec.get('min_ft', 0)) is not None
               for zone in movable(engine, actor, spec['source']))


def placement_value(engine, actor, zone, cells):
    """Pure hostile placement preference using only currently perceived creatures.

    Utility is future exposure, never immediate damage or a finishing estimate.
    Unknown and remembered enemies supply no current location or hidden stats.
    """
    from . import target_knowledge
    from .relations import relation, ENEMY, ALLY
    from .falling import supported
    occupied = {(p.x, p.y, p.z) for p in cells}
    value = 0
    for other in engine.state.actors.values():
        # Query the real creature's perception before reading its footprint.
        # A remembered projection deliberately strips hidden conditions and
        # must not be mistaken for a currently visible creature.
        if not target_knowledge.located(engine, actor, other) or not other.active:
            continue
        if other.position.z != zone.center.z or not supported(engine, other):
            continue
        if not occupied.intersection(engine._actor_volume(other)):
            continue
        side = relation(engine, actor, other)
        value += 4 if side == ENEMY else -8 if side == ALLY else -8
    return value


def preference(engine, actor, spec, aim):
    """Best improvement among eligible copies; stable geometry breaks ties."""
    scores = []
    for zone in movable(engine, actor, spec['source']):
        cells = translation(engine, zone, aim, spec['max_ft'], spec.get('min_ft', 0))
        if cells is not None:
            value = placement_value(engine, actor, zone, cells)
            old = placement_value(engine, actor, zone, zone.affected_cells)
            scores.append((value-old, value, -engine.grid.distance_ft(zone.center, aim)))
    return max(scores, default=(0, 0, 0))


def preferred_destinations(engine, actor, action, spec, points):
    if spec.get('ai_preference') != 'hostiles':
        return points
    return sorted(points, key=lambda p: (tuple(-v for v in preference(engine, actor, spec, p)), p.x, p.y, p.z))


def useful_translation(engine, actor, candidate, action):
    spec = (getattr(action, 'parameters', None) or {}).get('surface_translation')
    if not spec or spec.get('ai_preference') != 'hostiles':
        return None
    points = ([candidate.destination] if candidate.destination is not None
              else destinations(engine, actor, action, spec))
    return any((score := preference(engine, actor, spec, point))[0] > 0 and score[1] > 0 for point in points)


def destination_id(point):
    """Keep historical floor IDs; distinguish destinations on elevated planes."""
    return f"cell:{point.x},{point.y}" + (f",{point.z}" if point.z else "")


def copy_labels(engine, actor, copies):
    """Readable identities and clocks from retained areas, without exposing IDs.

    Casting round orders copies; retained zone order breaks same-round ties.
    Number all owned movable copies before destination or AI preference sorting,
    so narrowing the eligible list cannot rename a player's existing copies.
    """
    from .gate2_engine import whereabouts

    labels = {}
    for number, zone in enumerate(sorted(copies, key=lambda z: z.created_round), 1):
        clock = f"cast in round {zone.created_round}"
        if zone.duration_rounds:
            remaining = max(0, zone.created_round + zone.duration_rounds - engine.state.round_number)
            clock += f"; {remaining} {'round' if remaining == 1 else 'rounds'} remaining"
        labels[zone.zone_id] = (f"{zone.trigger_profile.get('name') or 'Area'} — copy {number} ({clock}) "
                                f"({whereabouts(actor, zone.center)})")
    return labels


def move_surface(ctx, row):
    from . import zones
    from .state_events import record_zone_update
    aim = getattr(ctx.intent, 'destination', None)
    if aim is None:
        from .needle import ask, checkpoint_id, CHOICE
        points = preferred_destinations(ctx.engine, ctx.actor, ctx.action, row,
                                        destinations(ctx.engine, ctx.actor, ctx.action, row))
        if not points:
            return
        distance = ('up to ' if row.get('min_ft', 0) < row['max_ft'] else '') + f"{row['max_ft']} feet"
        chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'surface_destination', ctx.source),
                     ctx.actor, CHOICE+'surface_destination', [destination_id(point) for point in points],
                     preferred=[destination_id(points[0])], allow_decline=False,
                     labels={destination_id(point): f"Move the area's origin to ({point.x}, {point.y})"
                             + (f" at {point.z * ctx.engine.grid.square_size_ft} feet above the arena floor" if point.z else "") for point in points},
                     prompt=f"{ctx.action.display_name}: choose where to move the line, {distance} along a continuous surface. "
                            'Its width and direction remain the same. It cannot cross walls or empty air.')
        if not chosen:
            return
        aim = next(point for point in points if destination_id(point) == chosen[0])
    copies = movable(ctx.engine, ctx.actor, row['source'])
    eligible = [(zone, translation(ctx.engine, zone, aim, row['max_ft'], row.get('min_ft', 0)))
                for zone in copies]
    eligible = [(zone, cells) for zone, cells in eligible if cells is not None]
    if not eligible:
        return
    def copy_preference(pair):
        zone, cells = pair
        if row.get('ai_preference') != 'hostiles':
            return (0, 0, zone.zone_id)
        value = placement_value(ctx.engine, ctx.actor, zone, cells)
        old = placement_value(ctx.engine, ctx.actor, zone, zone.affected_cells)
        return (old-value, -value, zone.zone_id)
    eligible.sort(key=copy_preference)
    if len(eligible) > 1:
        from .needle import ask, checkpoint_id, CHOICE
        selected = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'surface_area', ctx.source),
                       ctx.actor, CHOICE+'surface_area', [zone.zone_id for zone, _ in eligible],
                       preferred=[eligible[0][0].zone_id], allow_decline=False,
                       labels=copy_labels(ctx.engine, ctx.actor, copies),
                       prompt='Choose which of your concentrating areas to move. This uses the Bonus Action already chosen.')
        eligible = [pair for pair in eligible if pair[0].zone_id in selected]
    for zone, cells in eligible[:1]:
        dx, dy = aim.x-zone.center.x, aim.y-zone.center.y
        vertex = zone.trigger_profile.get('area_vertex')
        if vertex is not None:
            zone.trigger_profile = deepcopy(zone.trigger_profile)
            zone.trigger_profile['area_vertex'] = [vertex[0]+dx, vertex[1]+dy, vertex[2]]
        zone.center = aim
        zone.affected_cells = tuple(cells)
        record_zone_update(ctx.engine, zone)
        zones.sync_inside(ctx.engine, ctx.source)
        return


# Bounds-safe map positions. Bounds are
# checked on integers before constructing the validated Position; callers still
# check blocked squares, occupancy, footprints and movement rules themselves.


def map_position(engine, x: int, y: int, *, z: int = 0):
    """Return a Position inside the battlefield, or None; never clamp an aim."""
    if not engine.grid.in_bounds((x, y)):
        return None
    return Position(x=x, y=y, z=z)
