"""Explicit swimming terrain and capabilities shared by native movement.

WATER terrain represents water that must be swum, rather than shallow ground.
A Swim Speed waives the normal extra foot per foot, not difficult terrain.
Flight and jumps above the water do not swim. No WATER regions means no change.
"""
from .movement_speeds import has_swim_speed
from .source_compilation import has_trait


def in_water(engine, actor, destination):
    """Whether the ground footprint enters authored WATER.

    Editor-painted WATER carries height 0, so its span is (0, 0): presence of
    a ground-based span is the authored water, whatever its top.
    """
    water = engine.grid.terrain_spans.get('WATER')
    return bool(water and not destination.z and any(
        any(bottom == 0 for bottom, _top in water.get((x, y), ()))
        for x, y in engine._actor_cells(actor, destination)))


def surcharge(engine, actor, previous, destination, mode):
    from .motion import firm_ground
    return (engine.grid.square_size_ft
            if mode == 'walk' and in_water(engine, actor, destination) and not has_swim_speed(engine, actor)
            and not firm_ground(engine, actor, 'water')
            else 0)
