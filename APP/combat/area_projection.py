"""The squares of an area, worked out once per wall layout (sight_lines.answers)."""
from .sight_lines import answers
from .space import point


def geometry_key(area):
    """Every area field that decides which squares it covers; extend it with typed_executor.in_area/area_cells.

    Recipient filters and zone damage/duration/provenance select effects, not squares.
    """
    shape = area.get('shape') or 'sphere'
    return (shape, area.get('size_ft') or 0, (area.get('width_ft') or 5) if shape == 'line' else None,
            bool(area.get('placed')) if shape in ('line', 'cone') else False, bool(area.get('spreads')),
            area.get('height_ft') if shape == 'cylinder' else None,
            bool(area.get('include_origin')) if shape == 'cone' else False, area.get('opening_width_milliinch'), bool(area.get('levels')))


def cells(engine, vertex, aim, area):
    """typed_executor.area_cells, shared by zones._cells and spatial_areas.reaches."""
    from . import typed_executor
    if area.get('opening_width_milliinch') is not None:  # also depends on the openings cut into walls
        return typed_executor.area_cells(engine, vertex, aim, area)
    known, key = answers(engine.grid), ('area', point(vertex), point(aim), geometry_key(area))
    if key not in known:
        known[key] = typed_executor.area_cells(engine, vertex, aim, area)
    return known[key]
