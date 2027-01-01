"""Integer combat geometry: five-foot altitude and creature volumes.

Two-coordinate terrain/footprint cells remain valid ground projections. Callers
needing reach, sight or occupancy use points/volumes, never infer altitude from
the projection. No state or ability ownership is stored here.
"""
from . import volume_queries
from .gate2_runtime_models import Position
from fractions import Fraction
from functools import cache
from typing import NamedTuple


class SurfacePoint(NamedTuple):
    """Transient exact ray endpoint; never serialized into fight state."""
    x: Fraction
    y: Fraction
    z: int


def point(cell):
    if isinstance(cell, Position):
        return cell.x, cell.y, cell.z
    if type(cell) is tuple and len(cell) == 3:
        return cell
    return (cell[0], cell[1], cell[2] if len(cell) > 2 else 0)


def position(cell):
    """Keep derived fractional endpoints exact; integer cells remain Positions."""
    x, y, z = point(cell)
    if any(isinstance(v, Fraction) and v.denominator != 1 for v in (x,y,z)):
        return SurfacePoint(x,y,z)
    return Position(x=x, y=y, z=z)


def saved_cell(cell):
    """A Position exactly as a fight file stores it: ground height is left out."""
    return {'x': cell.x, 'y': cell.y, 'z': cell.z} if cell.z else {'x': cell.x, 'y': cell.y}


def projection(cell):
    x, y, _ = point(cell)
    return x, y


def volume(anchor, footprint=None):
    """Exact pure native footprint derivation, with bounded immutable reuse."""
    return volume_queries.volume(point(anchor), footprint, _volume)


def _volume(anchor, footprint=None):
    x, y, z = point(anchor)
    cells = tuple(footprint.occupied_cells((x, y))) if footprint is not None else ((x, y),)
    height = max(max(cx for cx, _ in cells) - min(cx for cx, _ in cells) + 1,
                 max(cy for _, cy in cells) - min(cy for _, cy in cells) + 1)
    return tuple((cx, cy, cz) for cx, cy in cells for cz in range(z, z + height))


def heights(cells):
    """By square of the map, the heights taken by any of these cells, one bit each."""
    found = {}
    for x, y, z in cells:
        found[x, y] = found.get((x, y), 0) | 1 << z
    return found


def touching(footprint, marks):
    """Whether a body standing at a cell reaches a marked height; ``marks`` gives a square's heights as ``heights`` does.
    A search asks this of every cell of the air, so the squares under a body are put together once."""
    body, under = (1 << max(footprint.width_cells, footprint.height_cells)) - 1, {}

    def touches(cell):
        x, y, z = cell
        if (x, y) not in under:
            bits = 0
            for square in footprint.occupied_cells((x, y)):
                bits |= marks(square)
            under[x, y] = bits
        return bool(under[x, y] >> z & body)
    return touches


def room(grid, footprint, occupied, top):
    """``grid.volume_legal`` for one body, up to anchor height ``top``, while nothing moves."""
    tall, taken, roofs = max(footprint.width_cells, footprint.height_cells), heights(occupied), grid.roof_geometry.by_cell

    def marks(square):
        if not grid.in_bounds(square):
            return -1
        solid = sum(1 << z for z in range(top + tall) if grid.terrain_at((*square, z), "BLOCKED")) if square in grid.blocked else 0
        return solid | taken.get(square, 0)

    @cache
    def slabs(x, y):
        return {roof.walk_ft for square in footprint.occupied_cells((x, y)) for roof in roofs.get(square, ()) if roof.solid_at(*square)}
    touches = touching(footprint, cache(marks))
    return lambda cell: not touches(cell) and not (roofs and any(cell[2] * 5 < at < (cell[2] + tall) * 5 for at in slabs(*cell[:2])))


def measured_apart(actor, target):
    """The feet between two creatures that somebody has measured as a pair (rule "feet_apart" on both, by the same hand),
    wherever they stand; else None."""
    hands = [c.source_actor_id for c in actor.conditions.values() if "feet_apart" in (c.data.get("rule") or ())]
    return next((c.data["rule"]["feet_apart"] for c in target.conditions.values()
                 if c.source_actor_id in hands and "feet_apart" in (c.data.get("rule") or ())), None) if hands else None


def gap(anchor, footprint, other, other_footprint=None):
    """Squares from one body to another, counted along the axis on which they are farthest apart. Every body the game makes
    fills the box around it; a footprint with a hole in it has to be measured cell by cell (None)."""
    (ax, ay, az), (bx, by, bz) = point(anchor), point(other)
    aw, ah = footprint.width_cells, footprint.height_cells
    bw, bh = (other_footprint.width_cells, other_footprint.height_cells) if other_footprint is not None else (1, 1)
    if len(footprint.occupied_relative_cells) != aw * ah or (
            other_footprint is not None and len(other_footprint.occupied_relative_cells) != bw * bh):
        return None
    return max(ax - bx - bw + 1, bx - ax - aw + 1, ay - by - bh + 1, by - ay - ah + 1,
               az - bz - max(bw, bh) + 1, bz - az - max(aw, ah) + 1, 0)


def ray(start, end):
    """A deterministic integer 3D center ray, including both endpoints."""
    left, right = point(start), point(end)
    steps = max(abs(a - b) for a, b in zip(left, right))
    if not steps:
        return (left,)
    return tuple(tuple((2 * (a * steps + (b - a) * i) + steps) // (2 * steps)
                       for a, b in zip(left, right)) for i in range(steps + 1))


def effect_ray(start, end):
    """Every voxel whose interior a center-to-center effect segment crosses.

    Integer cross-products order boundary crossings exactly in 2D or 3D.
    Simultaneous crossings advance all tied axes: touching only a corner/edge
    does not enter either grazed voxel. Includes endpoints and is reversible.
    Used for physical area propagation, not legacy attack sight rasterization.
    """
    current, finish = list(point(start)), point(end)
    distance = [abs(b-a) for a,b in zip(current,finish)]
    direction = [1 if b>a else -1 for a,b in zip(current,finish)]
    crossed = [0,0,0]
    cells = [tuple(current)]
    while tuple(current) != finish:
        active = [i for i in range(3) if current[i] != finish[i]]
        first = active[0]
        for i in active[1:]:
            if (2*crossed[i]+1)*distance[first] < (2*crossed[first]+1)*distance[i]:
                first = i
        tied = [i for i in active if (2*crossed[i]+1)*distance[first] == (2*crossed[first]+1)*distance[i]]
        for i in tied:
            current[i] += direction[i]
            crossed[i] += 1
        cells.append(tuple(current))
    return tuple(cells)


def surface_ray(start, end):
    """Exact voxels crossed by a surface-ended segment, for cover consumers.

    effect_cover uses this for transient face origins.
    Boundary-only cells are excluded; tied crossings enter only the next voxel.
    An endpoint on a face belongs to the cell on the interior of the segment.
    """
    from math import floor
    left, right = point(start), point(end)
    delta = [b-a for a,b in zip(left,right)]
    step = [1 if d>0 else -1 for d in delta]
    current = [floor(a+Fraction(1,2)) - (1 if d<0 and (a+Fraction(1,2))%1==0 else 0)
               for a,d in zip(left,delta)]
    times = [(Fraction(current[i],1)+Fraction(step[i],2)-left[i])/delta[i]
             if delta[i] else None for i in range(3)]
    cells = [tuple(current)]
    while True:
        active = [t for t in times if t is not None]
        if not active or min(active)>=1:
            return tuple(cells)
        first = min(active)
        for i,t in enumerate(times):
            if t==first:
                current[i]+=step[i]
                times[i]+=Fraction(1,abs(delta[i]))
        cells.append(tuple(current))
