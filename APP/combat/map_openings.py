"""Openings in walls, shared by map rasterization and arena export: placed doors and windows, and gaps left in a drawn line.

The editor stores integer hundredths for the wall coordinate. Legacy maps have
no mount metadata and retain precisely their previous rasterization.
"""
import math


def opening_cells(wall, objects):
    cells = set()
    if wall.get('shape') != 'line':
        return cells
    for obj in objects:
        if obj.get('kind') not in {'door', 'gate', 'window'}:
            continue
        for a, b in zip(wall['points'], wall['points'][1:]):
            axis = 'h' if a[1] == b[1] else 'v' if a[0] == b[0] else None
            if axis is None or obj.get('mount_axis') != axis:
                continue
            cross = 1 if axis == 'h' else 0
            along = 1 - cross
            lo = obj['y'] if along else obj['x']
            if (obj.get('mount_line') == round(a[cross] * 100)
                    and min(a[along], b[along]) <= lo and max(a[along], b[along]) >= lo + 1):
                cells.add((obj['mount_line'] // 100 if axis == 'v' else obj['x'],
                           obj['mount_line'] // 100 if axis == 'h' else obj['y']))
    return cells


def _apart(p, a, b):
    """How far the point p lies from the line from a to b, in squares."""
    along, down = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * along + (p[1] - a[1]) * down) / (along * along + down * down or 1)))
    return math.sqrt((p[0] - a[0] - along * t) ** 2 + (p[1] - a[1] - down * t) ** 2)


def loose_ends(wall, walls):
    """The squares a drawn line only reaches into with an end that stands free: at most half of the square is walled, so it
    belongs to the gap. An end within one square of another wall closes against it; a wider gap lets a creature through."""
    cells = set()
    if wall.get('shape') != 'line' or wall['points'][0] == wall['points'][-1]:
        return cells
    others = [segment for other in walls if other.get('shape') == 'line' and other['id'] != wall['id']
              for segment in zip(other['points'], other['points'][1:])]
    for end, before in (wall['points'][:2], wall['points'][:-3:-1]):
        if any(_apart(end, a, b) < .999 for a, b in others):
            continue
        x, y = math.floor(end[0]), math.floor(end[1])
        length = math.sqrt((before[0] - end[0]) ** 2 + (before[1] - end[1]) ** 2) or 1
        ways = [((far - at) if step > 0 else (at - near)) / abs(step) for at, step, near, far in
                ((end[0], (before[0] - end[0]) / length, x, x + 1), (end[1], (before[1] - end[1]) / length, y, y + 1)) if step]
        if min([length, *ways]) <= .5 + 1e-9:
            cells.add((x, y))
    return cells


def placed_wall_cells(wall, document, raster):
    # Cut each matching segment before unioning: another segment of the same
    # polyline can still block the aperture square, just like another wall.
    segments = ([{**wall, 'points': [a, b]}
                 for a, b in zip(wall['points'], wall['points'][1:])]
                if wall.get('shape') == 'line' else [wall])
    cells, loose = set(), loose_ends(wall, document['walls'])
    for segment in segments:
        cells.update(raster(segment, document['width_squares'], document['height_squares'])
                     - opening_cells(segment, document.get('objects', [])))
    return cells - loose
