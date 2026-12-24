"""Curves, outlines and noise a map is drawn with, in squares and fractions of a square."""
from __future__ import annotations

import math


class Noise:
    """Smooth random hills between 0 and 1; `size` is how many squares one hill is wide."""

    def __init__(self, rng):
        self.rows = [[rng.random() for _ in range(64)] for _ in range(64)]

    def at(self, x: float, y: float, size: float) -> float:
        return .65 * self._one(x / size, y / size) + .35 * self._one(x / size * 2.3 + 17, y / size * 2.3 + 31)

    def _one(self, x: float, y: float) -> float:
        i, j = math.floor(x), math.floor(y)
        u, v = x - i, y - j
        u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
        top, low = self.rows[j % 64], self.rows[(j + 1) % 64]
        return (top[i % 64] * (1 - u) + top[(i + 1) % 64] * u) * (1 - v) + (low[i % 64] * (1 - u) + low[(i + 1) % 64] * u) * v


def smooth(points, step=1.2, closed=False):
    """A soft curve through the points, with a point about every `step` squares."""
    n, out = len(points), []
    for i in range(n if closed else n - 1):
        a, b, c, d = (points[(i + k) % n] if closed else points[max(0, min(n - 1, i + k))] for k in (-1, 0, 1, 2))
        cuts = max(1, round(math.dist(b, c) / step))
        for k in range(cuts):
            t = k / cuts
            out.append(tuple(.5 * (2 * b[m] + (c[m] - a[m]) * t + (2 * a[m] - 5 * b[m] + 4 * c[m] - d[m]) * t * t
                                   + (3 * b[m] - a[m] - 3 * c[m] + d[m]) * t ** 3) for m in (0, 1)))
    return out if closed else out + [tuple(points[-1])]


def wander(a, b, sway, rng, bends=None, step=1.2):
    """A way from a to b that swings up to `sway` squares to either side."""
    length = math.dist(a, b)
    bends = bends or max(2, round(length / 9))
    across = (-(b[1] - a[1]) / length, (b[0] - a[0]) / length)
    side, points = rng.choice((-1, 1)), [a]
    for i in range(1, bends + 1):
        t, off = (i - .5 + rng.uniform(-.2, .2)) / bends, side * sway * rng.uniform(.35, 1)
        points.append((a[0] + (b[0] - a[0]) * t + across[0] * off, a[1] + (b[1] - a[1]) * t + across[1] * off))
        side = -side if rng.random() < .8 else side
    return smooth([*points, b], step)


def normals(line):
    out = []
    for i in range(len(line)):
        a, b = line[max(0, i - 1)], line[min(len(line) - 1, i + 1)]
        long = math.dist(a, b) or 1
        out.append((-(b[1] - a[1]) / long, (b[0] - a[0]) / long))
    return out


def beside(line, offs):
    """The line moved sideways, by its own distance at every point."""
    return [(x + nx * off, y + ny * off) for (x, y), (nx, ny), off in zip(line, normals(line), offs)]


def ribbon(line, left, right):
    """The outline of a band along the line, `left` and `right` wide at every point."""
    return beside(line, left) + beside(line, [-off for off in right])[::-1]


def blob(x, y, rx, ry, rng, rough=.25, points=9):
    turn = rng.random() * math.tau
    ring = [(x + math.cos(turn + math.tau * i / points) * rx * (r := 1 + rng.uniform(-rough, rough)),
             y + math.sin(turn + math.tau * i / points) * ry * r) for i in range(points)]
    return smooth(ring, max(.7, (rx + ry) / 7), closed=True)


def inside(area, x, y) -> bool:
    odd = False
    for i in range(len(area)):
        (ax, ay), (bx, by) = area[i - 1], area[i]
        if (ay <= y) != (by <= y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            odd = not odd
    return odd


def away(line, x, y) -> float:
    """How far a place is from a line."""
    best = 1e9
    for i in range(1, len(line)):
        (ax, ay), (bx, by) = line[i - 1], line[i]
        u, v = bx - ax, by - ay
        t = max(0., min(1., ((x - ax) * u + (y - ay) * v) / (u * u + v * v or 1)))
        best = min(best, (x - ax - u * t) ** 2 + (y - ay - v * t) ** 2)
    return math.sqrt(best)


def rectangle(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def trace(field, w, h, step=1.1, grain=.5):
    """The outlines of everywhere `field(x, y)` is above 0, as (loop, hole): a hole is the rim of an island inside. An
    outline that would leave the map is closed one square outside it."""
    nx, ny = int((w + 2) / grain) + 1, int((h + 2) / grain) + 1
    at = lambda i, j: (i * grain - 1, j * grain - 1)
    rows = [[-1. if i in (0, nx - 1) or j in (0, ny - 1) else field(*at(i, j)) or 1e-6 for i in range(nx)] for j in range(ny)]
    follows, points = {}, {}
    for j in range(ny - 1):
        for i in range(nx - 1):
            corners = ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))
            values = [rows[v][u] for u, v in corners]
            if all(v > 0 for v in values) or all(v <= 0 for v in values):
                continue
            into, out = [], []   # walking round the cell: where one steps in, and where out again
            for k in range(4):
                a, b, va, vb = corners[k], corners[(k + 1) % 4], values[k], values[(k + 1) % 4]
                if (va > 0) != (vb > 0):
                    key = (min(a, b), max(a, b))
                    t, (ax, ay), (bx, by) = va / (va - vb), at(*a), at(*b)
                    points[key] = (ax + (bx - ax) * t, ay + (by - ay) * t)
                    (into if vb > 0 else out).append((k, key))
            for k, key in into:
                follows[min(out, key=lambda o: (o[0] - k) % 4)[1]] = key
    loops = []
    while follows:
        key, loop = next(iter(follows)), []
        while key in follows:
            loop.append(points[key])
            key = follows.pop(key)
        size = sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(loop, loop[1:] + loop[:1])) / 2
        out, gone = [loop[0]], 0.
        for a, b in zip(loop, loop[1:]):
            gone += math.dist(a, b)
            if gone >= step:
                out.append(b)
                gone = 0.
        if len(out) > 3:
            loops.append((abs(size), out, size < 0))
    loops.sort(key=lambda row: -row[0])
    return [(loop, hole) for _, loop, hole in loops]
