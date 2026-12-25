"""Pure object cells shared by candidate targeting, objects, areas and collisions.

Providers use the documented object_target_cells extension query. Objects without
an explicit provider retain their historical anchor, including its serialization.

Shared helper `actor_distance_ft` is the object analogue of the engine's
`_distance_actor_to_actor`: the feet from a creature to an object's own occupied
squares, nearest square first. Consumers: Talismans' Remote Activation measures a
formula's printed reach from the talisman to an object target with it. Any later reach
or targeting consumer that must treat an object like a creature's body (a displaced or
wide object is reached at its nearest square, never only at its anchor) uses it too.
"""
from .gate2_runtime_models import Position


def target_cells(engine, obj):
    """Return one deterministic, nonempty occupied-cell tuple; never mutate state."""
    from .objects import rectangular_cells
    answer = rectangular_cells(engine, obj)
    if answer is None:
        return (obj.position,)
    cells = tuple(answer)
    if not cells or any(not isinstance(cell, Position) or not engine.grid.in_bounds((cell.x, cell.y))
                        for cell in cells):
        raise ValueError("object_target_cells requires nonempty in-bounds Positions")
    keys = {(cell.x, cell.y, cell.z) for cell in cells}
    if len(keys) != len(cells):
        raise ValueError("object_target_cells requires distinct cells")
    return tuple(sorted(cells, key=lambda cell: (cell.x, cell.y, cell.z)))
