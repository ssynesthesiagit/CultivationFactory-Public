"""Which cells a body fills, worked out once per footprint and anchor.

Footprints are frozen, so the answer never changes; each entry keeps its
footprint (or cell tuple) alive so the identity in its key cannot be reused.
"""
MAX_ENTRIES = 65536
_volumes = {}
_position_volumes = {}


def _keep(cache, key, value):
    if len(cache) >= MAX_ENTRIES:
        cache.clear()
    cache[key] = value
    return value[1]


def volume(anchor, footprint, native):
    key = (id(footprint), anchor)
    hit = _volumes.get(key)
    return hit[1] if hit is not None else _keep(_volumes, key, (footprint, native(anchor, footprint)))


def positions(cells, native):
    """The same cells as Positions, shared for one occupied-cell tuple."""
    hit = _position_volumes.get(id(cells))
    return hit[1] if hit is not None else _keep(
        _position_volumes, id(cells), (cells, tuple(native(cell) for cell in cells)))
