"""General terrain geometry used by SquareGrid and its saved-policy loaders.

The cell-v1 predecessor ignores map modes. cross-v1 enables each region's
occluder (cell or centerline); missing modes still mean cell. Endpoint terrain
is visible, as before; dynamic obscurement remains the caller's separate rule.
Crosses include their tips: adjacent crosses join without diagonal pinholes.
All geometry uses integer cross products, including altitude at intersection.
"""
from .sight_lines import clear
CELL_POLICY = 'cell-v1'
CROSS_POLICY = 'cross-v1'


def saved_policy(events):
    for event in reversed(events):
        kind = event.event_type if hasattr(event, 'event_type') else event['event_type']
        payload = event.payload if hasattr(event, 'payload') else event.get('payload', {})
        if kind == 'MATCH_CREATED' and 'terrain_occlusion_policy' in payload:
            policy = payload['terrain_occlusion_policy']
            if policy not in {CELL_POLICY, CROSS_POLICY}:
                raise ValueError('Unknown saved terrain occlusion policy')
            return policy
    return CELL_POLICY  # Every unstamped predecessor used whole cells.


def crossed_cells(start, end):
    """Supercover of a centre-to-centre ray, including corner-touching cells."""
    x, y = start.x, start.y
    nx, ny = abs(end.x - x), abs(end.y - y)
    sx, sy = (1 if end.x > x else -1), (1 if end.y > y else -1)
    ix = iy = 0
    yield x, y
    while ix < nx or iy < ny:
        a, b = (1 + 2 * ix) * ny, (1 + 2 * iy) * nx
        if a == b:
            yield x + sx, y
            yield x, y + sy
            x, y, ix, iy = x + sx, y + sy, ix + 1, iy + 1
        elif a < b:
            x, ix = x + sx, ix + 1
        else:
            y, iy = y + sy, iy + 1
        yield x, y


def cross_hit(start, end, cell, bottom, top):
    """Does this ray meet either edge-to-edge centre segment at its height?"""
    if top is not None and top <= bottom:
        return False
    if start.x == end.x and start.y == end.y:
        if cell != (start.x, start.y):
            return False
        low, high = sorted((start.z * 5, end.z * 5))
        return high >= bottom and (top is None or low < top)
    x, y = cell
    origin = (2 * start.x + 1, 2 * start.y + 1)
    delta = (2 * (end.x - start.x), 2 * (end.y - start.y))
    dz = (end.z - start.z) * 5
    for axis, center, low, high in ((0, 2*x+1, 2*y, 2*y+2), (1, 2*y+1, 2*x, 2*x+2)):
        d = delta[axis]
        if not d:
            # Height changes along a parallel arm: its midpoint alone cannot
            # stand in for the whole segment, unlike a horizontal ground ray.
            if origin[axis] == center and collinear_span_hit(
                    origin[1-axis], delta[1-axis], low, high, start.z*5, dz, bottom, top):
                return True
            continue
        n = center - origin[axis]
        if d < 0:
            n, d = -n, -d
        other = origin[1-axis] * d + delta[1-axis] * n
        altitude = start.z * 5 * d + dz * n
        if 0 <= n <= d and low*d <= other <= high*d and bottom*d <= altitude and (top is None or altitude < top*d):
            return True
    return False


def collinear_span_hit(origin, delta, low, high, altitude, dz, bottom, top):
    """Exact height interval along a cross arm, including XY tips.

    Used by cross_hit for collinear 3D rays; the vertical span remains top
    exclusive. Fractions are transient query values, never fight state.
    """
    from fractions import Fraction
    lower, upper = Fraction(0), Fraction(1)
    if delta:
        a, b = Fraction(low-origin)/delta, Fraction(high-origin)/delta
        lower, upper = max(lower,min(a,b)), min(upper,max(a,b))
        if lower > upper:
            return False
    elif not low <= origin <= high:
        return False
    a, b = altitude+dz*lower, altitude+dz*upper
    return max(a,b) >= bottom and (top is None or min(a,b) < top)


def terrain_visible(grid, start, end, ray, *, near_endpoint=True):
    """Terrain spans only; no actor, zone, sense or ability special cases.

    near_endpoint=True is creature sight: an endpoint's own terrain is visible at its near surface (a wall being
    targeted, or the square a creature stands in). Light rays pass False: an endpoint that is a wall is geometry like
    any other, so light stops at the wall instead of reaching through it.
    """
    if not clear(grid, start, end, near_endpoint=near_endpoint):
        return False
    if not roofs_visible(grid, start, end):
        return False
    endpoints = {(start.x, start.y), (end.x, end.y)}
    key = (start.x,start.y,start.z,end.x,end.y,end.z,near_endpoint)
    cached = grid._centerline_sight_cache.get(key)
    def remember(value):
        # Only immutable cross geometry is retained. Full cells and dynamic
        # obscurement are checked afresh. Rebinding clears the bounded cache.
        if len(grid._centerline_sight_cache) >= 8192:
            grid._centerline_sight_cache.clear()
        grid._centerline_sight_cache[key] = value
        return value
    for cell in ray[1:-1]:
        x, y = cell[:2]
        if (x, y) not in grid.blocked and (x, y) not in grid.opaque:
            continue
        z = cell[2] * 5 if len(cell) > 2 else 0
        # Infinite full-cell obstacles keep their historical raster policy.
        # Finite cell spans are checked at the exact segment below, not z's
        # rounded voxel (which can put a low wall above the flying viewer).
        for bottom, top in cell_spans(grid, (x, y)):
            if top is None and bottom <= z:
                return False
        for mode, bottom, top in grid.occluder_spans.get((x, y), ()):
            if near_endpoint and endpoint_in_span(start, end, (x, y), bottom, top):
                continue
            if cached is None and mode == 'centerline' and cross_hit(start, end, (x,y), bottom, top):
                return remember(False)
    for cell in crossed_cells(start, end):
        if cell not in grid.blocked and cell not in grid.opaque:
            continue
        for bottom, top in cell_spans(grid, cell):
            if top is None:
                continue
            # Preserve sight of an obstacle's near-side endpoint, while a
            # raised roof between endpoints in the same column still blocks.
            if near_endpoint and cell in endpoints and endpoint_in_span(start, end, cell, bottom, top):
                continue
            if cell_span_hit(start, end, cell, bottom, top):
                return False
    if not grid.centerline_cells:
        return True
    if cached is not None:
        return cached
    for cell in crossed_cells(start, end):
        if cell not in grid.centerline_cells:
            continue
        for mode, bottom, top in grid.occluder_spans[cell]:
            if near_endpoint and endpoint_in_span(start, end, cell, bottom, top):
                continue
            if mode == 'centerline' and cross_hit(start, end, cell, bottom, top):
                return remember(False)
    return remember(True)


def endpoint_in_span(start, end, cell, bottom, top):
    """Near-side endpoints stay visible; a span between their heights does not."""
    return any((p.x, p.y) == cell and bottom <= p.z * 5 and (top is None or p.z * 5 < top)
               for p in (start, end))


def cell_spans(grid, cell):
    """Full-cell sight spans, shared by immutable terrain and dynamic objects.

    Static centerline spans are removed once from the current terrain spans;
    overlapping dynamic full-cell walls must retain their own geometry.
    """
    spans = []
    for kind, cells in (("BLOCKED", grid.blocked), ("SIGHT_BLOCKED", grid.opaque)):
        if cell not in cells:
            continue
        from .sight_lines import remaining_spans
        spans.extend(remaining_spans(grid, kind, cell))
    for mode, bottom, top in grid.occluder_spans.get(cell, ()):
        if mode == 'centerline' and (bottom, top) in spans:
            spans.remove((bottom, top))
    return spans


def cell_span_hit(start, end, cell, bottom, top):
    """Exact ray intersection with a cell interior and [bottom, top) feet.

    Slab bounds are rational integer pairs, never rounded altitude or floats.
    Corner-only contact does not enter the obstacle. Terrain and objects use
    this same seam; the start and end z coordinates are the sight origins.
    """
    lower, upper = (0, 1), (1, 1)
    for axis, (origin, delta, low, high) in enumerate((
            (2 * start.x + 1, 2 * (end.x - start.x), 2 * cell[0], 2 * cell[0] + 2),
            (2 * start.y + 1, 2 * (end.y - start.y), 2 * cell[1], 2 * cell[1] + 2),
            (start.z * 5, (end.z - start.z) * 5, bottom, top))):
        if not delta:
            inside = (low < origin < high if axis < 2 else
                      low <= origin and (high is None or origin < high))
            if not inside:
                return False
            continue
        a = (low - origin, delta)
        b = (high - origin, delta) if high is not None else None
        if delta < 0:
            a, b = ((-b[0], -delta) if b is not None else None), (-a[0], -delta)
        if a is not None and a[0] * lower[1] > lower[0] * a[1]:
            lower = a
        if b is not None and b[0] * upper[1] < upper[0] * b[1]:
            upper = b
        if lower[0] * upper[1] >= upper[0] * lower[1]:
            return False
    return True


def segment_clear(grid, start, end, *, physical=False, obscured_cells=(), screens=False):
    """Exact surface-ended sight/effect segment, sharing the ordinary 3D slabs.

    Projectile endpoints have no terrain exemption by default: the segment sees
    the exact geometry it ends in. screens=True is the perception probe of a
    creature standing somewhere: a walk-through screen never hides its own
    occupant at that square's near face (the creature near-endpoint rule), while
    a solid span keeps this exact policy, so a wall's interior stays unlit
    (MAINREDMISC7F2). Physical queries check solid line/cross spans; sight also
    checks visual blockers and obscurement. Independent overlapping sources
    remain barriers. Fractional endpoints are transient points from
    space.surface_point.
    """
    if type(obscured_cells) in (tuple, list, set, frozenset) and not obscured_cells:
        from .read_queries import presentation_grid_memo
        key = ('segment_clear', start.x, start.y, start.z, end.x, end.y, end.z,
               bool(physical), bool(screens))
        return presentation_grid_memo(grid, key, lambda: _segment_clear(
            grid, start, end, physical=physical, obscured_cells=obscured_cells,
            screens=screens))
    # Dynamic obscurement may be a one-shot iterable. Preserve its original
    # evaluation and never consume it merely to construct a memo key.
    return _segment_clear(grid, start, end, physical=physical, obscured_cells=obscured_cells,
                          screens=screens)


def _segment_clear(grid, start, end, *, physical, obscured_cells, screens=False):
    """Uncached kernel for segment_clear; all exact slab policies stay here."""
    from .sight_lines import remaining_spans
    if not clear(grid, start, end, physical=physical, screens=screens):
        return False
    if grid.roof_ray_blocked(start,end,sight=not physical):
        return False
    if not physical and not roofs_visible(grid, start, end):
        return False
    cells = grid.blocked if physical else grid.blocked | grid.opaque
    # A segment can only meet cells inside its XY bounding box. The old scan
    # visited every blocked map cell for every ray, even on long open maps;
    # enumerate the smaller of that box and the existing blocker set, then
    # leave exact 3D intersection to cell_span_hit/cross_hit below.
    from math import ceil, floor
    x0, x1 = floor(min(start.x, end.x)), ceil(max(start.x, end.x))
    y0, y1 = floor(min(start.y, end.y)), ceil(max(start.y, end.y))
    box_area = (x1 - x0 + 1) * (y1 - y0 + 1)
    if all(type(value) is int for value in (start.x, start.y, end.x, end.y)):
        # The supercover contains every cell touched by an integer-centred XY
        # segment, including corner contacts. The exact slab test below still
        # excludes grazes and applies altitude; do not scan its entire rectangle.
        candidates = (cell for cell in crossed_cells(start, end) if cell in cells)
    elif box_area < len(cells):
        candidates = ((x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)
                      if (x, y) in cells)
    else:
        candidates = (cell for cell in cells
                      if x0 <= cell[0] <= x1 and y0 <= cell[1] <= y1)
    # A screen's own occupant is visible at its near face; a solid interior is
    # not (see segment_clear). Only spans a creature can stand in are exempt.
    screen_spans = getattr(grid, 'walk_through_spans', {}) if screens and not physical else {}
    def occupied(cell, bottom, top):
        return ((bottom, top) in screen_spans.get(cell, ())
                and endpoint_in_span(start, end, cell, bottom, top))
    for cell in candidates:
        spans = remaining_spans(grid, 'BLOCKED', cell) if physical else cell_spans(grid, cell)
        if physical:
            for bottom,top in getattr(grid,'solid_cross_spans',{}).get(cell,()):
                if (bottom,top) in spans:
                    spans.remove((bottom,top))
                if cross_hit(start,end,cell,bottom,top):
                    return False
        if any(cell_span_hit(start, end, cell, bottom, top) for bottom, top in spans
               if not occupied(cell, bottom, top)):
            return False
        if not physical and any(mode == 'centerline' and cross_hit(start, end, cell, bottom, top)
                                for mode, bottom, top in grid.occluder_spans.get(cell, ())
                                if not occupied(cell, bottom, top)):
            return False
    for cell in (() if physical else obscured_cells):
        bottom, top = (cell[2] * 5, (cell[2] + 1) * 5) if len(cell) == 3 else (0, None)
        if cell_span_hit(start, end, cell[:2], bottom, top):
            return False
    return True


def roofs_visible(grid, start, end):
    """Exact intersection with authored horizontal roof surfaces.

    A ray ending on the surface sees its near side. Crossing it hides the room;
    flying entirely above it leaves sight clear. Roofs never become columns.
    """
    dz = (end.z - start.z) * 5
    if not dz:
        return True
    roofs = getattr(grid, 'roof_tops', {})
    # A horizontal plane has one intersection point per ray, regardless of
    # how many roof tiles share that height. Query only the containing tiles;
    # exact boundary points also touch the preceding tile on each axis.
    from .read_queries import presentation_grid_memo
    levels = presentation_grid_memo(grid, ('roof_levels',), lambda: set(roofs.values()))
    for top in levels:
        n, d = top - start.z * 5, dz
        if d < 0:
            n, d = -n, -d
        if not 0 <= n < d or (n == 0 and dz > 0):
            continue
        px = (2 * start.x + 1) * d + 2 * (end.x - start.x) * n
        py = (2 * start.y + 1) * d + 2 * (end.y - start.y) * n
        denominator = 2 * d
        x, y = px // denominator, py // denominator
        xs = (x, x - 1) if px == x * denominator else (x,)
        ys = (y, y - 1) if py == y * denominator else (y,)
        if any(roofs.get((int(cx), int(cy))) == top for cx in xs for cy in ys):
            return False
    return True


def bind_roofs(grid, document):
    """Bind immutable authored sight surfaces at engine construction.

    The terrain_occlusion match_start provider calls this on both new and
    restored engines. No events, runtime method replacement or movement spans.
    Direct grid consumers can bind the same battlefield data explicitly.
    """
    grid.roof_tops = {(row['x'], row['y']): row['roof_top_height_ft']
                      for row in document.get('roof_cells', ())}


def sight_geometry(grid):
    """Presentation seam: current bound sight spans, in integer feet.

    Shared by the table fog and numerical client checks. Includes live object
    spans installed through the normal zone seam; no editor defaults or new
    height guesses. Missing tops remain infinite. Horizontal roofs stay apart.
    A centre-plus span carries the source's own name and kind, so the table
    names a boulder's plus as a boulder rather than guessing from the grid.
    Every span also says whether a creature can stand in it (a sight-only
    screen, whose near face the engine's endpoint rule leaves visible) rather
    than in a solid interior; the client needs that to draw the same square.
    """
    names = {}
    for region in getattr(grid, '_occluder_regions', ()):
        if region.get('occluder') != 'centerline':
            continue
        for cell in region.get('cells') or []:
            names.setdefault((int(cell['x']), int(cell['y'])),
                             (region.get('description') or 'Blocking terrain', region.get('sight_class') or 'wall'))
    walk_through = getattr(grid, 'walk_through_spans', {})
    volumes = []
    for cell in sorted(grid.blocked | grid.opaque):
        x, y = cell
        solids = grid.terrain_spans.get('BLOCKED', {}).get(cell, ())
        screen = walk_through.get(cell, ())
        volumes.extend({'x': x, 'y': y, 'mode': 'cell', 'bottom_ft': bottom, 'top_ft': top,
                        'solid': (bottom, top) in solids,
                        **({'walk_through': 1} if (bottom, top) in screen else {})}
                       for bottom, top in cell_spans(grid, cell))
        _name, _tag = names.get(cell, (None, None))
        volumes.extend({'x': x, 'y': y, 'mode': mode, 'bottom_ft': bottom, 'top_ft': top,
                        **({'name': _name, 'tag': _tag} if mode == 'centerline' else {}),
                        **({'walk_through': 1} if (bottom, top) in screen else {})}
                       for mode, bottom, top in grid.occluder_spans.get(cell, ())
                       if mode == 'centerline')
    for row in getattr(grid, 'sight_line_sources', ()):
        if not row['segments']:
            continue
        volumes.extend({'x':x,'y':y,'mode':'line','bottom_ft':row['bottom_ft'],
                        'top_ft':row['top_ft'],'solid':row['kind']=='BLOCKED' and row.get('surface',True)}
                       for x,y in row['cells'])
    return {'volumes': volumes, 'lines': [row for row in getattr(grid, 'sight_line_sources', []) if row['segments']], 'roofs': [
        {'x': x, 'y': y, 'top_ft': top}
        for (x, y), top in sorted(getattr(grid, 'roof_tops', {}).items())]}


def record_terrain_occlusion(engine):
    bind_roofs(engine.grid, getattr(engine, 'battlefield_document', None) or {})
    # Default maps with no thin geometry keep identical stock history bytes.
    if not engine.grid.centerline_cells:
        return
    for event in engine.events:
        if event.event_type == 'MATCH_CREATED':
            event.payload['terrain_occlusion_policy'] = CROSS_POLICY
            return
