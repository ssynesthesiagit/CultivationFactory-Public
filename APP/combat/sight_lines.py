"""Line occluders shared by grid sight, effect rays and table fog.

Walls, objects and blocking terrain keep their movement footprint. Sight uses
connected centre runs with full-depth perpendicular end caps. Tree/bamboo
crosses and horizontal roof surfaces retain their own geometric primitives.
Exported coordinates are integers with an explicit scale for authored stems
(default: doubled integers); fractions are query-only.
"""
from fractions import Fraction
from math import ceil, floor


def cell_runs(cells):
    remaining, runs = set(map(tuple, cells)), []
    while remaining:
        first = min(remaining)
        remaining.remove(first)
        group, pending = {first}, [first]
        while pending:
            x, y = pending.pop()
            for cell in ((x-1,y), (x+1,y), (x,y-1), (x,y+1)):
                if cell in remaining:
                    remaining.remove(cell)
                    group.add(cell)
                    pending.append(cell)
        xs, ys = zip(*group)
        vertical = max(ys)-min(ys) > max(xs)-min(xs)
        rows = {}
        for x, y in group:
            u, v = (y,x) if vertical else (x,y)
            rows.setdefault(v, []).append(u)
        def point(u, v, depth):
            return (2*v+depth, 2*u) if vertical else (2*u, 2*v+depth)
        strips = {}
        for v, values in sorted(rows.items()):
            values.sort()
            start = last = values[0]
            for u in values[1:] + [None]:
                if u != last+1:
                    strips.setdefault((start,last+1),[]).append(v)
                    start = u
                last = u
        # Equal adjoining strips form one thicker wall, with its line through
        # the middle of the whole depth. Different extents retain their ends.
        for (start,end), values in strips.items():
            first = last = values[0]
            for v in values[1:] + [None]:
                if v != last+1:
                    depth = last-first+1
                    runs.append((point(start,first,depth),point(end,first,depth),depth))
                    first = v
                last = v
    return runs


def source(cells, kind, bottom=0, top=None, name='Sight blocker', *, segments=None, scale=2, tag='wall',
           occluder='cell'):
    cells = sorted(set(map(tuple,cells)))
    authored = segments is not None
    if authored:
        if type(scale) is not int or scale <= 0:
            raise ValueError('Sight segment scale must be a positive integer')
        segments = [tuple(map(tuple,s)) for s in segments]
        for a,b in segments:
            if any(type(n) is not int for p in (a,b) for n in p) or len(a)!=2 or len(b)!=2 or a==b or (a[0]!=b[0] and a[1]!=b[1]):
                raise ValueError('Sight segments must be nonempty axis-aligned integer pairs')
    else:
        segments = []
        for a,b,depth in cell_runs(cells):
            segments.append((a,b))
            dx,dy = (depth,0) if a[0] == b[0] else (0,depth)
            segments.extend(((p[0]-dx,p[1]-dy),(p[0]+dx,p[1]+dy)) for p in (a,b))
    return {**({'scale':scale,'surface':False} if authored else {}),
            'cells':cells, 'kind':kind, 'bottom_ft':bottom, 'top_ft':top,
            'name':name, 'segments':segments, 'tag':tag, 'occluder':occluder}


def cross_segments(cells):
    """The centre plus of each square as authored segments at scale 2 (a cell's centre is (2x+1, 2y+1))."""
    out = []
    for x, y in sorted(set(map(tuple, cells))):
        out.append(((2*x, 2*y+1), (2*x+2, 2*y+1)))
        out.append(((2*x+1, 2*y), (2*x+1, 2*y+2)))
    return out


def bind(grid, dynamic=()):
    """Rebuild derived line spans after policy binding or zone/object changes.

    Only matching spans are replaced; independent overlapping crosses remain.
    This seam changes no movement data, saved objects, decisions or abilities.
    """
    sources = []
    grid.solid_cross_spans = {}
    for region in grid._occluder_regions:
        kind = region['terrain_type']
        if kind not in {'BLOCKED','SIGHT_BLOCKED'}:
            continue
        # Unstamped cross-era maps retain their previous tree/cell policy.
        # Ordinary walls/objects still use line runs in either policy.
        if 'sight_segments' not in region and grid.occluder_policy == 'cell-v1' and region.get('occluder') == 'centerline':
            continue
        if 'sight_segments' not in region and grid.occluder_policy == 'cross-v1' and region.get('occluder') == 'centerline':
            if kind == 'BLOCKED':
                bottom = region.get('base_altitude_ft',0) if region.get('height_ft') is not None else 0
                top = bottom+region['height_ft'] if region.get('height_ft') is not None else None
                for c in region['cells']:
                    grid.solid_cross_spans.setdefault((c['x'],c['y']),[]).append((bottom,top))
            continue
        bottom = region.get('base_altitude_ft',0) if region.get('height_ft') is not None else 0
        top = bottom+region['height_ft'] if region.get('height_ft') is not None else None
        cells = [(c['x'],c['y']) for c in region['cells']
                 if (bottom,top) in grid.terrain_spans.get(kind,{}).get((c['x'],c['y']),())]
        authored = region.get('sight_segments')
        sources.append(source(cells,kind,bottom,top,region.get('description') or 'Blocking terrain',
                              tag=region.get('sight_class','wall'),
                              occluder=region.get('occluder','cell'),
                              **({'segments':authored['segments'],'scale':authored['scale']} if authored is not None else {})))
    sources.extend(dynamic)
    grid.sight_line_sources = [row for row in sources if row['cells']]
    grid.sight_line_spans = {}
    grid.sight_line_cells = {}  # square -> source number -> its segments touching that square
    grid.answers = None
    for number, row in enumerate(grid.sight_line_sources):
        scale = row.get('scale', 2)
        for segment in row['segments']:
            (left, low), (right, high) = map(min, *segment), map(max, *segment)
            for x in range(-(-left//scale)-1, right//scale+1):
                for y in range(-(-low//scale)-1, high//scale+1):
                    grid.sight_line_cells.setdefault((x, y), {}).setdefault(number, []).append(segment)
        for cell in row['cells']:
            grid.sight_line_spans.setdefault((row['kind'],tuple(cell)),[]).append((row['bottom_ft'],row['top_ft']))


class Answers(dict):
    def __deepcopy__(self, memo):
        return self  # a copied map has the same walls


_ANSWERS = {}


def answers(grid):
    """What was worked out from exactly these walls and roofs: sight rays, the squares of areas, how far they spread.

    Every copy of the map with the same walls shares it. A wall change rebinds the grid (bind) and so finds other
    answers; walls that come back find theirs again.
    """
    if grid.answers is None:
        walls = repr((grid.width, grid.height, grid.square_size_ft, grid.sight_line_sources, sorted(grid.blocked),
                      sorted(grid.opaque), grid.terrain_spans, grid.terrain_heights, grid.occluder_spans,
                      grid.solid_cross_spans, grid.walk_through_spans, grid.roof_surfaces,
                      getattr(grid, 'roof_tops', None)))
        kept = _ANSWERS.pop(walls, None)
        _ANSWERS[walls] = grid.answers = Answers() if kept is None else kept
        if len(_ANSWERS) > 8:
            del _ANSWERS[next(iter(_ANSWERS))]  # the walls asked about longest ago
    if len(grid.answers) >= 100_000:
        grid.answers.clear()
    return grid.answers


def hit(start, end, row, segments, *, near_endpoint=False):
    bottom, top = row['bottom_ft'], row['top_ft']
    if top is not None and top <= bottom:
        return False
    scale = row.get('scale', 2)
    # Double the authored units so cell centres stay integral at odd scales.
    origin = (scale*(2*start.x+1), scale*(2*start.y+1))
    delta = (2*scale*(end.x-start.x), 2*scale*(end.y-start.y))
    altitude = 5*start.z
    dz = 5*(end.z-start.z)
    lower, upper, clip_den = 0, 1, 1
    occupied_start = False
    end_behind = start_behind = False
    if near_endpoint:
        # Only clip the part of the ray inside an occupied endpoint's cell.
        # Other cells in the same connected source still intervene.
        def occupies(point):
            return ((point.x, point.y) in row['cells'] and bottom <= 5*point.z
                    and (top is None or 5*point.z < top))
        occupied_start, occupied_end = occupies(start), occupies(end)
        if occupied_start or occupied_end:
            # A half-cell along the dominant axis reaches the first cell face.
            # For a vertical ray the endpoint's cell covers the entire ray.
            clip_den = max(abs(delta[0]), abs(delta[1])) or scale
            lower = scale if occupied_start else 0
            upper = clip_den - scale if occupied_end else clip_den
            if lower >= upper:
                return False
            # An intersection exactly on an endpoint cell's entry/exit face is
            # that cell's exposed near face only when no other cell of this
            # source lies across the face along the ray. Across-face source
            # cells (a thick wall's centre line on the seam between its front
            # and behind cells) mean the endpoint is behind an intervening
            # cell, so the face segment itself blocks (MAINREDMUSE47).
            # The across-face cell is looked up along the ray's dominant axis
            # (both axes on an exactly diagonal ray), which is an
            # approximation for a diagonal ray against an L-shaped wall.
            if delta[0] or delta[1]:
                axes = (0, 1) if abs(delta[0]) == abs(delta[1]) else (
                    (0,) if abs(delta[0]) > abs(delta[1]) else (1,))
                cells = row['cells']
                for axis in axes:
                    step = 1 if delta[axis] > 0 else -1
                    if occupied_end:
                        before = [end.x, end.y]
                        before[axis] -= step
                        end_behind = end_behind or tuple(before) in cells
                    if occupied_start:
                        after = [start.x, start.y]
                        after[axis] += step
                        start_behind = start_behind or tuple(after) in cells
    for a, b in segments:
        axis = 0 if a[0] == b[0] else 1
        other = 1-axis
        low, high = sorted((2*a[other], 2*b[other]))
        line = 2*a[axis]
        den = delta[axis]
        if den:
            num = line-origin[axis]
            if den < 0:
                num, den = -num, -den
            # Compare the intersection parameter without creating a fraction.
            at = num * clip_den
            lo, hi = lower * den, upper * den
            if not lo <= at <= hi or (near_endpoint and
                    ((at == hi and not end_behind) or
                     (occupied_start and at == lo and not start_behind))):
                continue
            coord = origin[other]*den + delta[other]*num
            height = altitude*den + dz*num
            if low*den <= coord <= high*den and bottom*den <= height and (top is None or height < top*den):
                return True
        elif origin[axis] == line:
            # This segment overlaps the ray along an interval, not a point.
            from .terrain_occlusion import collinear_span_hit
            clip_start, clip_end = Fraction(lower, clip_den), Fraction(upper, clip_den)
            lo, hi = clip_start, clip_end
            if delta[other]:
                ends = sorted((Fraction(low-origin[other], delta[other]), Fraction(high-origin[other], delta[other])))
                lo, hi = max(lo, ends[0]), min(hi, ends[1])
            if lo > hi or (lo == hi and near_endpoint and
                    ((hi == clip_end and not end_behind) or
                     (occupied_start and lo == clip_start and not start_behind))):
                continue
            if collinear_span_hit(origin[other]+delta[other]*lo, delta[other]*(hi-lo), low, high,
                                  altitude+dz*lo, dz*(hi-lo), bottom, top):
                return True
    return False


def clear(grid, start, end, *, physical=False, near_endpoint=False, screens=False):
    """Whether no bound line source intersects the segment.

    near_endpoint is creature sight (an endpoint's own terrain is visible at its
    near surface). screens keeps that exemption for walk-through screens only:
    a screen never hides its own occupant, while a solid source's interior stays
    exact (terrain_occlusion.segment_clear, MAINREDMISC7F2).
    """
    from .terrain_occlusion import crossed_cells
    if all(type(value) is int for value in (start.x, start.y, end.x, end.y)):
        cells = crossed_cells(start, end)
    else:  # a surface-ended ray starts or stops between square centres
        (x0, x1), (y0, y1) = sorted((start.x, end.x)), sorted((start.y, end.y))
        cells = ((x, y) for x in range(floor(x0), ceil(x1)+1) for y in range(floor(y0), ceil(y1)+1))
    met = {}
    for cell in cells:
        for number, segments in grid.sight_line_cells.get(cell, {}).items():
            met.setdefault(number, set()).update(segments)
    for number, segments in met.items():
        row = grid.sight_line_sources[number]
        if (not physical or row['kind'] == 'BLOCKED') and hit(
                start, end, row, segments,
                near_endpoint=near_endpoint or (screens and row['kind'] == 'SIGHT_BLOCKED')):
            return False
    return True


def remaining_spans(grid, kind, cell):
    rows = list(grid.terrain_spans.get(kind,{}).get(cell,
                [(0,grid.terrain_heights.get(kind,{}).get(cell))]))
    for span in getattr(grid,'sight_line_spans',{}).get((kind,cell),()):
        if span in rows:
            rows.remove(span)
    return rows
