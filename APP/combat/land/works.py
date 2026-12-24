"""Places people shaped on a grand scale: steps in the land, a stage, canals, long aisles, walkways over a drop, a tower's
floors. What a place is made of stands in places.json; these only lay it out."""
from __future__ import annotations

import math

from .nature import between, chambers
from .parts import BUSY, PROPS, centre, corner, corners, fields, grow, hazards, heaps, house, huts, inside, lamps, patches, planks, road, shores, walkway
from .rooms import furnish
from .shapes import away, blob, normals, rectangle, ribbon, smooth, trace
from .site import CLIFF, DATA, DRESS, LANE, PAVED, ROOM, SOLID, STANDING, START, WATER


def edge(s, line, gaps, look, ft=4, half=1.3, steps=None):
    """A wall along the line, open at the gaps; steps lie in each of them."""
    run, keep = [], lambda v, limit: round(min(limit, max(0, v)), 2)
    for p in [*line, None]:
        if p and all(math.dist(p, gap) > half for gap in gaps) and not (run and math.dist(p, run[-1]) > 2):
            run.append(p)
            continue
        if len(run) > 2:
            s.wall([(keep(x, s.w), keep(y, s.h)) for x, y in (*run[:-1:3], run[-1])], look, ft)
        run = [p] if p and all(math.dist(p, gap) > half for gap in gaps) else []
    for gap in gaps if steps else ():
        i = min(range(len(line)), key=lambda k: math.dist(line[k], gap))
        s.put(steps, *line[i], rot=math.degrees(math.atan2(*normals(line)[i][::-1])) + 90, avoid=0, mark=DRESS)


def pairs(s, table, points, avoid=STANDING | START | LANE, **more):
    """One kind of thing at every one of the points."""
    name = s.pick(table)
    return [s.put(name, x, y, rot=more.get("rot", 0), scale=more.get("scale", 1), avoid=avoid) for x, y in points]


def shell(s, look, doors):
    """The outer walls of a great room, open at the doors in the west and east wall."""
    w, h = s.w, s.h
    for y in (.5, h - .5):
        s.wall([(.5, y), (w - .5, y)], look, 20)
    for x in (.5, w - .5):
        lo = .5
        for y in (*doors, None):
            s.wall([(x, lo), (x, y - 1 if y else h - .5)], look, 20)
            lo = y and y + 1


# -- steps in the land ------------------------------------------------------------------------------------------------
def tiers(s):
    (slope if s.place["tiers"]["shape"] == "slope" else rings)(s, s.place["tiers"])


def slope(s, row):
    """Terraces one above the other, each with a path along its outer edge, joined by steps."""
    rng, w, h = s.rng, s.w, s.h
    count = 3 if h < 28 else 4 if h < 38 else 5
    deep, bend = h / count, rng.uniform(1.2, 2.2)
    turn = rng.random() * 6
    level = lambda k: lambda x: h * k / count + bend * math.sin(x / w * 5 + turn + k * .35) * (0 < k < count)
    line = lambda k, off=0.: [(x / 2, level(k)(x / 2) + off) for x in range(-2, 2 * w + 3)]
    path = lambda k: line(k + 1, -2.1 if k < count - 1 else -1.8)
    at = lambda k, x: (x, level(k + 1)(x) - (2.1 if k < count - 1 else 1.8))
    a, b = (count - 1) // 2, count // 2
    s.starts, s.middle = [at(a, 4.5), at(b, w - 4.5)], (w / 2, h / 2)
    stairs = {}
    for k in range(1, count):
        n = 2 if w < 40 else 3
        stairs[k] = [w * (i + .5) / n + rng.uniform(-.16, .16) * w / n for i in range(n)]
    for k in range(count):
        s.lane([p for p in path(k) if 3 < p[0] < w - 3], 2.4)
    for k, xs in stairs.items():
        for x in xs:
            s.lane([at(k - 1, x), at(k, x)], 2.4)
    s.begin(3.3)
    patches(s, 5 + w // 10)
    s.measure()
    for k in range(count):
        s.ground(s.place["path"], path=path(k)[::3], width=1.5, bit=PAVED)
    for k, xs in stairs.items():
        s.ground(s.place["foot"], area=ribbon(line(k, .5)[::3], *[[.7] * len(line(k)[::3])] * 2))
        for x in xs:
            s.ground(s.place["path"], path=[at(k - 1, x), at(k, x)], width=1.3, bit=PAVED)
        edge(s, line(k), [(x, level(k)(x)) for x in xs], s.pick(s.place["edge"]), steps="stone_steps")
    # Between two flights of steps lies a bed, or here and there a house or a dry yard with a little scene.
    plots = [(k, x0 + 1.5, x1 - 1.5) for k in range(count) for x0, x1 in zip([-1.5, *stairs.get(k, stairs[1])], [*stairs.get(k, stairs[1]), w + 1.5])]
    rng.shuffle(plots)
    homes = [r for r in s.plan["buildings"] for _ in range(r["count"])]
    yards = [s.plan["clutter"][k % len(s.plan["clutter"])] for k in range(1 + w // 20)] if s.plan["clutter"] else []
    for k, x0, x1 in plots:
        x0, x1 = (max(x0, 8.6) if k in (a, b) else x0), (min(x1, w - 8.6) if k in (a, b) else x1)
        if x1 - x0 < 3:
            continue
        top, low = (lambda x, k=k: level(k)(x) + (1.2 if k else -.5)), (lambda x, k=k: at(k, x)[1] - 1.3)
        y0, y1 = math.ceil(max(top(x0), top(x1), top((x0 + x1) / 2))), math.floor(min(low(x0), low(x1), low((x0 + x1) / 2)))
        if homes and x1 - x0 >= 7 and y1 - max(1, y0) >= 4:
            r, wide = homes.pop(), rng.randint(6, min(9, int(x1 - x0)))
            tall = min(6, y1 - max(1, y0))
            house(s, round(rng.uniform(x0, x1 - wide)), y1 - tall, wide, tall, "s", r["kind"], ruined=r["ruined"])
            continue
        if yards and x1 - x0 >= 4:
            x = (max(x0, 0) + min(x1, w)) / 2
            corner(s, yards.pop(), x, (max(top(x), 0) + low(x)) / 2)
            continue
        xs = [x0 + (x1 - x0) * i / 12 for i in range(13)]
        bed = lambda by: [(x, top(x) - by) for x in xs] + [(x, low(x) + by) for x in xs[::-1]]
        beds = row["beds"]
        s.ground(beds["rim"], area=bed(.35))
        s.ground(beds["floor"], area=bed(0), **({"terrain": "DIFFICULT", "bit": WATER} if beds.get("wet") else {}))
        dx, dy = beds["step"]
        full = rng.random() < beds.get("full", 1)
        for i in range(int((x1 - x0) / dx) if full else 0):
            x = x0 + (i + .5) * dx
            for j in range(max(0, int((low(x) - top(x)) / dy))):
                if rng.random() < .93:
                    s.put(s.pick(beds["plants"]), x, top(x) + (j + .5) * dy, rot=rng.randint(-5, 5), scale=beds["scale"] * rng.uniform(.92, 1.06), avoid=STANDING | LANE)
    lamps(s, s.lanes[:count], 9)
    grow(s, .8, None)


def rings(s, row):
    """Steps in rings: down into a pit, up to a peak, or the stands round an arena. Both sides start on the rim, or on
    the floor within."""
    rng, w, h, plan = s.rng, s.w, s.h, s.plan
    within, cx, cy = row.get("start") == "floor", w / 2, h / 2
    bow = row["bow"]
    loop = lambda rx, ry: smooth([(cx + math.copysign(abs(math.cos(a)) ** bow, math.cos(a)) * rx, cy + math.copysign(abs(math.sin(a)) ** bow, math.sin(a)) * ry) for a in (math.tau * k / 32 for k in range(32))], .5, closed=True)
    wide, high = (w / 2 - 5.4, h / 2 - 4.6) if within else (w / 2 - 8.6, h / 2 - 3.8)
    wide *= row.get("wide", 1)
    count = 1 if within else 2 if h < 38 else 3
    radii = [(wide - 3.3 * k, high - 2.9 * k) for k in range(count) if high - 2.9 * k > 2.4]
    s.middle = (cx, cy)
    s.starts = [(cx - wide + 3.6, cy), (cx + wide - 3.6, cy)] if within else [(4.5, cy), (w - 4.5, cy)]
    reach = DATA["centres"][plan["centre"]]["reach"]
    if within:
        off = min(high - 1.8, reach + 1.6)
        for side in (-1, 1):
            s.lane(smooth([s.starts[0], (cx - wide * .4, cy + side * off * .9), (cx, cy + side * off), (cx + wide * .4, cy + side * off * .9), s.starts[1]]), 2.8)
    else:
        for side in (-1, 1):   # round the rim, above and below
            s.lane(smooth([s.starts[0], (cx - wide, cy + side * (high - 1.5)), (cx - wide * .6, cy + side * (high + 1.9)), (cx + wide * .6, cy + side * (high + 1.9)), (cx + wide, cy + side * (high - 1.5)), s.starts[1]]), 2.6)
    # Each ring opens at two or four places, turned against those of the ring before.
    gaps = []
    for k, (rx, ry) in enumerate(radii):
        ring = loop(rx, ry)
        turns = (.75, 2.4, 3.9, 5.5) if within or k % 2 == 0 and w >= 40 else (0, math.pi) if k % 2 == 0 else (math.pi / 2, 3 * math.pi / 2)
        gaps.append([min(ring, key=lambda p, a=a: abs(math.remainder(math.atan2((p[1] - cy) / ry, (p[0] - cx) / rx) - a, math.tau))) for a in turns])
        for x, y in gaps[-1]:
            out, long = (x - cx, y - cy), math.dist((x, y), (cx, cy))
            s.lane([(x + out[0] / long * 2.4, y + out[1] / long * 2.4), (x - out[0] / long * 2.4, y - out[1] / long * 2.4)], 2.4)
        if within:
            for side in (-1, 1):
                gate = (cx + side * rx, cy)
                gaps[-1].append(gate)
                s.lane([gate, (cx + side * w / 2, cy)], 2.6)
    if not within:
        s.lane([(cx - radii[-1][0], cy), (cx, cy + reach), (cx + radii[-1][0], cy)], 2)
    s.begin(3.2)
    patches(s, 6 + w // 8)
    s.measure()
    if within:
        s.ground(s.pick(s.place["court"]), area=rectangle(-1, -1, w + 1, h + 1))
    look, floors = s.pick(s.place["edge"]), row["levels"]
    for k, (rx, ry) in enumerate(radii):
        s.ground(s.place["foot"], area=loop(rx + .55, ry + .55))
        s.ground(floors[min(k, len(floors) - 1)], area=loop(rx - .5, ry - .5), bit=0 if within else PAVED)
        line = loop(rx, ry)
        if row.get("open"):   # cut into a slope: no step on the lower side
            line = [p for p in line if p[1] < cy + ry * row["open"]]
        edge(s, line, gaps[k], look, half=1.4, steps=row.get("steps", "stone_steps"))
        for i in range(row.get("posts", 0)):   # what stands on every step at even distances
            a = math.tau * (i + .5 * (k % 2 == 0)) / row["posts"]
            x, y = min(line, key=lambda p: abs(math.remainder(math.atan2((p[1] - cy) / ry, (p[0] - cx) / rx) - a, math.tau)))
            s.put(row["post"], cx + (x - cx) * (1 - 1.3 / rx), cy + (y - cy) * (1 - 1.3 / ry), avoid=STANDING | LANE | START, slack=.3)
    if within:   # rows of seats round the floor, a tent of honour above and below
        for off in (1.9, 3.3):
            ring = loop(wide + off, high + off)
            for (x, y), (nx, ny) in list(zip(ring, normals(ring)))[::3]:
                if 1 < x < w - 1 and .8 < y < h - .8:
                    s.put(row["seat"], x, y, rot=math.degrees(math.atan2(ny, nx)) + 90, avoid=STANDING | LANE | DRESS)
        for side in (-1, 1):
            y = cy + side * (high + 2.6)
            pairs(s, s.place["honour"], [(cx, y)], avoid=0, scale=.9)
            pairs(s, "banner", [(cx - 2.6, y), (cx + 2.6, y)], avoid=STANDING)
    if plan["centre"] != "none":
        centre(s, cx, cy, plan["centre"])
    inner = lambda x, y: ((x - cx) / wide) ** 2 + ((y - cy) / high) ** 2 < 1.15
    s.scatter(row["on"], row.get("per", .12), 2.6, inner, STANDING | LANE | START)
    for r in plan["buildings"] if not within else ():
        huts(s)
        break
    if within:
        for theme in plan["clutter"]:
            spot = s.open_spot(1.5, cx + rng.uniform(-.5, .5) * wide, cy + rng.uniform(-.6, .6) * high, BUSY, spread=5)
            if spot:
                corner(s, theme, *spot, 1.8)
    else:
        corners(s, 2 + w // 20)
    lamps(s, s.lanes[:2], 6, s.place.get("lamp", "stone_lantern"), 1.8)
    s.mark_area(loop(wide + .6, high + .6), ROOM)   # nothing grows within
    grow(s, 1.)


# -- a stage ----------------------------------------------------------------------------------------------------------
def stage(s):
    """A stage at the head of the room, seats in blocks before it, boxes along the back."""
    rng, w, h, plan = s.rng, s.w, s.h, s.plan
    indoors, look = s.place.get("indoors"), s.pick(s.place["walls"])
    deep = 6 if h < 28 else 8 if h < 38 else 10
    back = 5 if h < 28 else 6 if h < 38 else 7
    x0, x1 = round(w * .27), w - round(w * .27)
    front, rear = deep + 2.2, h - back - 1.9
    s.starts, s.middle = [(4.6, (front + rear) / 2), (w - 4.6, (front + rear) / 2)], (w / 2, deep / 2 + .5)
    for y in (front, rear):
        s.lane(smooth([s.starts[0], (x0 - 1, y), (x1 + 1, y), s.starts[1]]), 2.6)
    s.lane([(w / 2, front), (w / 2, rear)], 2.2)
    for x in (x0 + 2, x1 - 2):
        s.lane([(x, deep - 2), (x, front)], 2.2)
    s.begin(3.2)
    s.measure()
    s.ground(s.pick(s.place["court"]), area=rectangle(-1, -1, w + 1, h + 1))
    s.ground("carpet", area=rectangle(w / 2 - 1.1, deep + .8, w / 2 + 1.1, h))
    if indoors:
        shell(s, look, [round(s.starts[0][1])])
    # The stage: a raised floor of boards, open to the front, steps at both ends, the players' rooms beside it.
    s.ground(s.pick(s.place["trim"]), area=rectangle(x0 - .4, 0, x1 + .4, deep + .4))
    s.ground(s.place["boards"], area=rectangle(x0, 0, x1, deep), bit=PAVED)
    s.ground("carpet", area=rectangle(x0 + 2, 2, x1 - 2, deep - 1.4))
    edge(s, [(x / 2, deep + .5) for x in range(2 * x0 + 1, 2 * x1)], [(x0 + 2, deep + .5), (x1 - 2, deep + .5)], s.pick(s.place["edge"]), 3, 1.2, "wooden_steps")
    kinds = [r["kind"] for r in plan["buildings"] for _ in range(r["count"])] or ["store"]
    for k, (a, b, side) in enumerate(((.5, x0 - .5, "e"), (x1 + .5, w - .5, "w"))):
        inner = b if side == "e" else a
        if b - a < 4:
            continue
        s.wall([(a, deep + .5), (b, deep + .5)], look)
        s.wall([(inner, .5), (inner, 2)], look)
        s.wall([(inner, 4), (inner, deep + .5)], look)
        s.mark_rect(inner - 1.6, 1.8, inner + 1.6, 4.2, LANE)
        s.ground(s.pick(s.place["floors"]), area=rectangle(a, .5, b, deep + .3), bit=PAVED)
        furnish(s, a + .5, 1, b - a - 1, deep - 1.1, kinds[k % len(kinds)], side)
    if not indoors:
        s.wall([(x0 - .5, .5), (x1 + .5, .5)], look)
    pairs(s, "stage_curtain", [(x, 1.5) for x in range(x0 + 3, x1 - 1, 4)], avoid=0)
    pairs(s, s.place["pillars"], [(x0 + .5, deep - .5), (x1 - .5, deep - .5)])
    pairs(s, s.place["stage_things"], [(x0 + 2.2, 3), (x1 - 2.2, 3)])
    if plan["centre"] != "none":
        centre(s, *s.middle, plan["centre"])
    if indoors:
        hazards(s)
    # Seats in blocks, a way between them.
    seat = s.place["seats"]
    dx, dy = seat["step"]
    for a, b in ((2, w / 2 - 1.6), (w / 2 + 1.6, w - 2)):
        across, rows_ = int((b - a) // dx), int((rear - front - 2.6) // dy)
        for i in range(across):
            for j in range(rows_):
                x, y = (a + b) / 2 + (i - (across - 1) / 2) * dx, (front + rear) / 2 + (j - (rows_ - 1) / 2) * dy
                if s.put(seat["prop"], x, y, rot=0, scale=seat.get("scale", 1), avoid=STANDING | LANE | START) and "stool" in seat:
                    for u, v in ((-1, .1), (1, .1), (0, 1)):
                        s.put(seat["stool"], x + u, y + v, avoid=STANDING | LANE)
    # Boxes along the back, parted by screens; under the open sky the stalls stand there.
    low = h - back - .5
    if indoors:
        n = max(3, round((w - 2) / 8))
        cuts = [round(.5 + (w - 1) * k / n) for k in range(n + 1)]
        for k, (a, b) in enumerate(zip(cuts, cuts[1:])):
            s.ground(s.pick(s.place["floors"]), area=rectangle(a + .5, low, b + .5, h - .5))
            if k:
                s.wall([(a + .5, low + .5), (a + .5, h - .5)], s.place["screen"], 8)
            pairs(s, s.place["pillars"], [(a + .5, low)] if k else [], avoid=LANE)
            furnish(s, a + .9, low + 1, b - a - 1, back - 1.6, s.place["box"], None)
    else:
        for x in range(4, w - 3, 5):
            corner(s, rng.choice(plan["clutter"] or ["storage"]), x + rng.uniform(-.5, .5), h - back / 2, 1.8)
        grow(s, .8)
    for y in (deep + 1.2, low - .7):
        pairs(s, s.place["along"], [(x, y) for x in (1.6, w - 1.6)])
    if plan["lights"] != "none":
        pairs(s, s.place["lamp"], [(x, y) for x in range(x0 - 2, x1 + 3, 5) for y in (deep + 1.1, low - .6)])
        s.light(w / 2, deep / 2, 25, "#ffd9a0")
    heaps(s, s.place["litter"], w // 7)


# -- canals -----------------------------------------------------------------------------------------------------------
def canals(s):
    """Straight water between stone quays: channels across and along, a bridge for every way, houses on the blocks."""
    rng, w, h, plan, row = s.rng, s.w, s.h, s.plan, s.place["canals"]
    n = 0 if w < 40 else 1 if w < 56 else 2
    across, along, half = row["across"][n], row["along"][n], row["wide"] / 2
    xs = [w * (k + 1) / (across + 1) + rng.uniform(-1, 1) * (across > 1) for k in range(across)]
    ys = [h * t + rng.uniform(-.6, .6) for t in ((), (rng.choice((.32, .68)),), (.25, .75))[along]]
    lines = [0, *ys, h]
    home = max(range(len(lines) - 1), key=lambda k: lines[k + 1] - lines[k])
    mid = [(a + b) / 2 for a, b in zip(lines, lines[1:])]
    s.starts, s.middle = [(4.5, mid[home]), (w - 4.5, mid[home])], (w / 2, mid[home])
    bridges, big = [], lines[home + 1] - lines[home] > 14   # a wide row of blocks has two streets
    streets = [(k, y) for k, y in enumerate(mid) if k != home or not big] + ([(home, mid[home] + side * (lines[home + 1] - lines[home]) * .27) for side in (-1, 1)] if big else [])
    for k, y in streets:
        s.lane(smooth([s.starts[0], (9, y), (w - 9, y), s.starts[1]], 1.) if k == home else [(3, y), (w - 3, y)], 2.6)
        bridges += [((x, y), 0) for x in xs]
    blocks = [0, *xs, w]
    for y in ys:
        for a, b in zip(blocks, blocks[1:]):
            x = (a + b) / 2 + rng.uniform(-.15, .15) * (b - a)
            bridges.append(((x, y), 90))
            near = [v for _, v in streets if abs(v - y) < 14]
            s.lane([(x, max([v for v in near if v < y], default=2)), (x, min([v for v in near if v > y], default=h - 2))], 2.4)
    s.begin(3.2)
    patches(s, 6 + w // 6)
    s.measure()
    beds = [rectangle(x - half, -1, x + half, h + 1) for x in xs] + [rectangle(-1, y - half, w + 1, y + half) for y in ys]
    grown = lambda area, by: [(x + (by if i in (1, 2) else -by), y + (by if i in (2, 3) else -by)) for i, (x, y) in enumerate(area)]
    for name, by in ((s.place["path"], 2.4), (s.place["bank"], .5)):
        for bed in beds:
            s.ground(name, area=grown(bed, by), bit=0)
    for bed in beds:
        s.ground(s.place["deep"], area=bed, terrain="WATER", bit=WATER)
    for _, y in streets:
        road(s, [(x, y) for x in range(-1, w + 2)], 2.2, s.place["road"], 0)
    for (x, y), turn in bridges:
        long, flat = 2 * half + 1.6, not turn
        a, b = ((x - long / 2, y), (x + long / 2, y)) if flat else ((x, y - long / 2), (x, y + long / 2))
        planks(s, a, b, 2.5, s.place["bridge"], LANE | PAVED)
        if row["bridge"] == "boats":   # a row of boats under the planks
            for t in range(1, int(long / 1.7)):
                u = a[0] + (b[0] - a[0]) * t * 1.7 / long, a[1] + (b[1] - a[1]) * t * 1.7 / long
                for side in (-1, 1):
                    s.put("sampan", u[0] + (0 if flat else side * 2), u[1] + (side * 2 if flat else 0), rot=90 if flat else 0, scale=.8, avoid=0, mark=DRESS)
            planks(s, a, b, 2.3, s.place["bridge"], LANE | PAVED)
        else:
            s.put(row["bridge"], x, y, rot=turn, scale=max(1.3, long / PROPS[row["bridge"]]["w"]), avoid=0, mark=PAVED)
    if plan["centre"] != "none":
        spot = s.open_spot(DATA["centres"][plan["centre"]]["reach"], *s.middle, STANDING | WATER | START, spread=9)
        if spot:
            centre(s, *spot, plan["centre"])
    huts(s)
    for name in row.get("beside", ()):   # a mill wheel stands in the water by the bank
        for x in xs:
            y = rng.uniform(.15, .85) * h
            if not s.near(x, y, 2.4, LANE):
                s.put(name, x, y, rot=90, avoid=LANE | PAVED | STANDING, scale=row["wide"] / PROPS[name]["h"] * .8)
    if s.place.get("fields"):
        fields(s, s.place["fields"], 1 + w // 16)
    for bed in beds[:across]:   # posts and lanterns along the quays
        for y in range(3, h - 2, 5):
            for x in (bed[0][0] - 1, bed[1][0] + 1):
                s.put(rng.choice(s.place["quay"]), x, y + rng.uniform(-.5, .5), rot=0, avoid=STANDING | LANE | START | WATER)
    corners(s, 3 + w // 10)
    lamps(s, s.lanes, 6, s.place.get("lamp", "stone_lantern"), 1.7)
    shores(s, .5)
    grow(s, .9)


# -- aisles -----------------------------------------------------------------------------------------------------------
def aisles(s):
    """One great room with the same kind of thing in blocks, and ways between the blocks: shelves, basins, cells, stoves."""
    rng, w, h, plan, row = s.rng, s.w, s.h, s.plan, s.place["aisles"]
    look, ways_ = s.pick(s.place["walls"]), row.get("gap", 2.6)
    s.middle = (w / 2, h / 2)
    uw, uh = row["block"]
    across, down = max(1, int((w - 6 + ways_) // (uw + ways_))), max(2, int((h - 5 + ways_) // (uh + ways_)))
    wide, high = across * (uw + ways_) - ways_, down * (uh + ways_) - ways_
    left, top = round((w - wide) / 2), round((h - high) / 2)
    s.starts = [(4.6, h / 2), (w - 4.6, h / 2)]
    boxes = [(i, j, left + i * (uw + ways_), top + j * (uh + ways_)) for i in range(across) for j in range(down)]
    boxes = [box for box in boxes if all(math.hypot(max(0, abs(box[2] + uw / 2 - x) - uw / 2), max(0, abs(box[3] + uh / 2 - y) - uh / 2)) > 3.1 for x, y in s.starts)]
    ys = [top + j * (uh + ways_) - ways_ / 2 for j in range(down + 1)]
    for y in ys:
        s.lane([(max(2.6, left - 1.2), y), (min(w - 2.6, left + wide + 1.2), y)], 2)
    for i in range(across + 1):
        x = min(w - 2.6, max(2.6, left + i * (uw + ways_) - ways_ / 2))
        s.lane([(x, ys[0]), (x, ys[-1])], 2)
    s.begin(3.1)
    s.measure()
    s.ground(s.pick(s.place["trim"]), area=rectangle(-1, -1, w + 1, h + 1))
    s.ground(s.pick(s.place["court"]), area=rectangle(1.6, 1.6, w - 1.6, h - 1.6))
    shell(s, look, [round(h / 2)])
    kinds = [r["kind"] for r in plan["buildings"] for _ in range(r["count"])] or [row.get("room", "store")]
    hazards(s)
    reach = DATA["centres"][plan["centre"]]["reach"]
    heart = plan["centre"] != "none" and [box for box in boxes if math.dist((box[2] + uw / 2, box[3] + uh / 2), s.middle) < max(uw, uh) * .62 + (reach > 2.2)]
    for i, j, x, y in boxes:
        cx, cy = x + uw / 2, y + uh / 2
        if heart and (i, j, x, y) in heart:
            continue
        if row["what"] == "rows":   # shelves, stacks, vats: standing side by side, back to back
            flat, name = uw >= uh, s.pick(row["things"])
            scale = row.get("scale", 1)
            long, deep = PROPS[name]["w"] * scale * .97, PROPS[name]["h"] * scale
            lines, count = max(1, round(min(uw, uh) / max(1, deep * 1.05))), int(max(uw, uh) // long)
            s.ground(s.pick(s.place["floors"]), area=rectangle(x - .3, y - .3, x + uw + .3, y + uh + .3))
            for a in range(count):
                for b in range(lines):
                    u, v = (a - (count - 1) / 2) * long, (b - (lines - 1) / 2) * max(1, deep * 1.05)
                    if rng.random() < row.get("full", .92):
                        s.put(name, cx + (u if flat else v), cy + (v if flat else u), rot=(0 if flat else 90) + 180 * (b % 2), scale=scale, avoid=LANE | START, slack=.7)
        elif row["what"] == "basin":
            s.ground(s.pick(s.place["trim"]), area=rectangle(x, y, x + uw, y + uh))
            s.ground(s.place["bank"], area=rectangle(x + .45, y + .45, x + uw - .45, y + uh - .45))
            s.ground(row["liquid"], area=rectangle(x + .7, y + .7, x + uw - .7, y + uh - .7), terrain="DIFFICULT", bit=WATER)
            for u, v in ((x + .4, y + .4), (x + uw - .4, y + .4), (x + .4, y + uh - .4), (x + uw - .4, y + uh - .4)):
                s.put(s.pick(row["things"]), u, v, rot=0, avoid=STANDING | START)
            s.cluster(row["afloat"], cx, cy, min(uw, uh) * .35, 3, STANDING)
        elif row["what"] == "cells":
            fence, side = row["fence"], "s" if j < down / 2 else "n"
            x0, y0, x1, y1 = x + .5, y + .5, x + uw - .5, y + uh - .5
            door = int(cx) + .5
            s.ground(s.pick(s.place["floors"]), area=rectangle(x0, y0, x1, y1))
            for a, b in (((x0, y0), (x0, y1)), ((x1, y0), (x1, y1)), ((x0, y0 if side == "s" else y1), (x1, y0 if side == "s" else y1))):
                s.wall([a, b], row.get("sides", fence), row.get("ft", 10))
            v = y1 if side == "s" else y0
            open_ = rng.random() < row.get("open", .5)
            for a, b in ((x0, door - .5), (door + .5, x1)):
                s.wall([(a, v), (b, v)], fence, row.get("ft", 10))
            if not open_:
                s.objects.append({"kind": "door", "x": int(door), "y": int(v), "mount_axis": "h", "mount_line": round(v * 100), "interaction": "simple_door", "door_open": 0, "door_locked": 0, "door_jammed": 0})
            s.mark_rect(int(door), v - 1.8, int(door) + 1, v + 1.8, LANE)
            furnish(s, x0 + .4, y0 + .4, uw - 1.8, uh - 1.8, kinds[(i + j * across) % len(kinds)], side, light=False)
        else:   # one great thing with its tools around it
            s.put("square_dais", cx, cy, rot=0, scale=min(uw, uh) / 3.6, avoid=START, mark=DRESS)
            s.put(s.pick(row["things"]), cx, cy, rot=0, scale=row.get("scale", 1), avoid=LANE | START)
            for u, v in ((x + .4, y + .4), (x + uw - .4, y + .4), (x + .4, y + uh - .4), (x + uw - .4, y + uh - .4)):
                s.put(s.pick(row["around"]), u, v, rot=0, avoid=STANDING | START)
    if heart:
        centre(s, *s.middle, plan["centre"])
    names = list(s.place["along"])
    for k, x in enumerate(range(2, w - 1, 3)):   # along the long walls
        for y in (1.5, h - 1.5):
            s.put(names[k % len(names)], x + .5, y, rot=0 if y < 2 else 180, avoid=STANDING | START | LANE)
    for x in (1.5, w - 1.5):
        for y in (h * .18, h * .3, h * .7, h * .82):
            s.put(s.pick(s.place["along"]), x, y, rot=90 if x < 2 else 270, avoid=STANDING | LANE)
    pairs(s, s.place["pillars"], [(int(x) + .5, int(y) + .5) for x in (left - 1.5, left + wide + 1.5) for y in (h * .25, h * .75)], STANDING | START)
    if plan["lights"] != "none":
        pairs(s, s.place["lamp"], [(left + i * (uw + ways_) - ways_ / 2, y) for i in range(across + 1) for y in (2, h - 2)], STANDING | START)
        for x in range(6, w, 9):
            s.light(x, h / 2, 20, "#ffc27a")
    corners(s, 2 + w // 24)
    heaps(s, s.place["litter"], w // 6)


# -- walkways over a drop ---------------------------------------------------------------------------------------------
def ledges(s):
    """A deep drop with footholds in it: rims of rock or wooden platforms on a cliff, joined by hanging walkways."""
    rng, plan, noise, w, h, row = s.rng, s.plan, s.noise, s.w, s.h, s.place["ledges"]
    spots, links, rows = chambers(s, .5)
    wall = h * .2 if row["cliff"] else 0
    if row["cliff"]:   # everything hangs below the cliff
        for spot in spots:
            spot[1] = wall + (spot[1] / h) * (h - wall)
            spot[2:] = spot[2] * .84, spot[3] * (.64 if rows[2] else .8)
        for k in rows[0]:
            spots[k][1] = wall + spots[k][3] * .8
        for k in rows[1]:
            spots[k][1] = h - 1.4 - spots[k][3]
        for k in rows[2]:
            spots[k][1] = (wall + h) / 2
    else:
        for k in (0, 1):
            spots[k][2:] = [w * .17, h * .9]
        for spot in spots[2:]:
            spot[2:] = spot[2] * .72, spot[3] * .8
    for i in (0, 1):
        s.starts[i] = tuple(spots[i][:2])
    s.middle = tuple(max((spots[k] for k in rows[2] or rows[0]), key=lambda c: c[2] * c[3])[:2])
    decks = {k for k in range(2, len(spots)) if row["cliff"] and k in rows[0] or rng.random() < row["decks"]}
    side = {k: 1 if k in rows[0] else -1 if k in rows[1] else 0 for k in decks}   # the open side, a house stands on the other
    foot = lambda k: (spots[k][0], spots[k][1] + side.get(k, 0) * (spots[k][3] - 1.8))
    walk = []
    for a, b in links:
        p, q = foot(a), foot(b)
        if not row["cliff"]:   # straight across from rim to rock, level with the rock
            p, q = ((p[0], q[1]) if a < 2 else p), ((q[0], p[1]) if b < 2 else q)
        walk.append([(p[0] + (q[0] - p[0]) * t / 20, p[1] + (q[1] - p[1]) * t / 20) for t in range(21)])
        s.lane(walk[-1], 2.6)
    if not row["cliff"]:
        for i in (0, 1):
            ends = [line[0] if links[k][0] == i else line[-1] for k, line in enumerate(walk) if i in links[k]]
            s.lane([(spots[i][0], min(y for _, y in ends)), (spots[i][0], max(y for _, y in ends))], 2.6)
    s.begin(2.6)
    rock = lambda x, y: max([(1 - math.hypot((x - u) / a, (y - v) / b)) * min(a, b) for k, (u, v, a, b) in enumerate(spots) if k not in decks and (k > 1 or row["cliff"])]
                            + ([w * .24 - min(x, w - x)] if not row["cliff"] else [])) + (noise.at(x, y, 4) - .5) * 3
    s.ground(s.floor, area=rectangle(-1, -1, w + 1, h + 1), terrain=s.under, bit=WATER)
    land = s.pick(s.place["land"])
    for loop, hole in trace(lambda x, y: rock(x, y) + .7, w, h):
        if not hole:
            s.ground(s.place["foot"], area=loop)
            s.mark_area(loop, WATER, on=False)
    for loop, hole in trace(lambda x, y: rock(x, y) - .5, w, h, 1.4):
        if not hole:
            s.ground(land, area=loop)
    for _ in range(4 + w // 10 if s.place["patches"] else 0):
        x, y, a, b = rng.choice([c for k, c in enumerate(spots) if k not in decks])
        s.ground(s.pick(s.place["patches"]), area=blob(x + rng.uniform(-.4, .4) * a, y + rng.uniform(-.4, .4) * b, a * .3, min(3, b * .3), rng, .35))
    s.measure()
    for line in walk:   # the hanging part of each way
        run = []
        for p in [*line, None]:
            if p and s.near(*p, .5, WATER) and not any(inside(rectangle(u - a, v - b, u + a, v + b), *p) for k, (u, v, a, b) in enumerate(spots) if k in decks):
                run.append(p)
                continue
            if len(run) > 1:
                walkway(s, run[0], run[-1])
            run = []
    if not rows[2]:   # nothing to stand on in the middle: a needle of rock rises there and parts the view
        top, low = max(spots[k][1] + spots[k][3] for k in rows[0]), min(spots[k][1] - spots[k][3] for k in rows[1])
        s.cliff(blob(w / 2, (top + low) / 2, 2, max(1, (low - top) / 2 - 1.2), rng, .3), 30)
    if row["cliff"]:   # the face of the mountain along the top
        face = [(x, wall * (.75 + .5 * noise.at(x, 3, 6)) - .6) for x in range(-1, w + 2)]
        s.cliff([(-1, -1), *face, (w + 1, -1)], 30)
        for x, y in face[::2]:
            s.put(s.pick(s.place["trees"]), x, y - rng.uniform(1, 2.5), scale=rng.uniform(.6, .9), avoid=ROOM, mark=DRESS)
    kinds = [r for r in plan["buildings"] for _ in range(r["count"])]
    for k in sorted(decks, key=lambda k: -spots[k][2] * spots[k][3]):   # platforms on beams, a rail around, a small house on the larger ones
        x, y, a, b = spots[k]
        box = rectangle(x - a, y - b, x + a, y + b)
        s.ground("dark_wood", area=rectangle(x - a - .3, y - b - .3, x + a + .3, y + b + .5))
        s.ground(s.place["bridge"], area=box, bit=0)
        s.mark_area(box, WATER, on=False)
        ring = smooth([p for i, c in enumerate(box) for p in [tuple(c[z] + (box[(i + 1) % 4][z] - c[z]) * t / 6 for z in (0, 1)) for t in range(6)]], .5, closed=True)
        gates = [min(ring, key=lambda c, part=part: away(part, *c)) for line in walk for part in zip(line, line[1:]) if inside(box, *part[0]) != inside(box, *part[1])]
        edge(s, ring, gates, "ship_rail", 3, 1.9)   # open for every way across it, also one that only passes over
        wide, high = int(2 * a - 3), int(2 * b - 3.6)
        if kinds and wide >= 5 and high >= 4 and side[k] and tuple(spots[k][:2]) != s.middle:
            r = kinds.pop()
            house(s, round(x - min(8, wide) / 2), round(y - b + .6 if side[k] > 0 else y + b - .6 - high), min(8, wide), high, "s" if side[k] > 0 else "n", r["kind"], ruined=r["ruined"])
        else:
            pairs(s, s.place["along"], [(x - a + 1, y - b + 1), (x + a - 1, y - b + 1)])
    if plan["centre"] != "none":
        centre(s, *s.middle, plan["centre"])
    for start in s.starts:   # something to stand behind on either side
        for k in range(6):
            spot = s.open_spot(.7, *start, STANDING | LANE | WATER | START, spread=7)
            if spot:
                s.put(s.pick(DATA["cover"]["tall" if k % 3 == 2 else "low"]["ledges"]), *spot, avoid=STANDING)
    if kinds:
        huts(s)
    corners(s, 2 + w // 20)
    lamps(s, s.lanes, 8, s.place.get("lamp", "stone_lantern"), 1.6)
    shores(s)
    for x, y, a, b in (spots[k] for k in decks):   # nothing grows on boards
        s.mark_rect(x - a, y - b, x + a, y + b, PAVED)
    grow(s, 1.2)


# -- a tower's floors --------------------------------------------------------------------------------------------------
def floors(s):
    """The floors of a tower side by side, the lowest in the west: walls of lattice, two flights of steps from each to the
    next, and around them the tiled eaves, where one can walk too."""
    rng, w, h, plan = s.rng, s.w, s.h, s.plan
    count, gap = (2, 3) if w < 40 else (3, 3)
    wide, high = (w - 5 - gap * (count - 1)) // count, h - (6 if h < 28 else 8 if h < 38 else 12)
    left, top = (w - count * wide - gap * (count - 1)) // 2, (h - high) // 2
    look, mid = s.pick(s.place["walls"]), h / 2
    boxes = [(left + k * (wide + gap), top, wide, high) for k in range(count)]
    s.starts = [(boxes[0][0] + 3.4, mid), (boxes[-1][0] + wide - 3.4, mid)]
    s.middle = (w / 2, mid)
    stairs = [round(top + high * t) for t in (.24, .76)]
    for y in stairs:
        s.lane(smooth([s.starts[0], (boxes[0][0] + wide - 1, y), *[(b[0] + wide / 2, y) for b in boxes[1:-1]], (boxes[-1][0] + 1, y), s.starts[1]]), 2.4)
    for x, y, a, b in boxes:   # out onto the eaves
        for v in (y - 1.4, y + b + .4):
            s.lane([(x + a / 2, v), (x + a / 2, v + 1)], 2.2)
    s.begin(3)
    s.measure()
    eaves = s.pick(s.place["roof_ground"])
    s.ground(eaves, area=rectangle(-1, -1, w + 1, h + 1), terrain="DIFFICULT")
    kinds = [r["kind"] for r in plan["buildings"] for _ in range(r["count"])] or ["library", "shrine_hall", "treasure"]
    for k, (x, y, a, b) in enumerate(boxes):
        s.ground(s.pick(s.place["trim"]), area=rectangle(x - .5, y - .5, x + a + .5, y + b + .5))
        s.ground(s.pick(s.place["floors"]), area=rectangle(x + .5, y + .5, x + a - .5, y + b - .5))
        s.ground(s.pick(s.place["court"]), area=rectangle(x + 2, y + 2, x + a - 2, y + b - 2))
        door = x + a / 2
        for v in (y + .5, y + b - .5):
            for u0, u1 in ((x + .5, int(door) - 1 + .5), (int(door) + 1.5, x + a - .5)):
                s.wall([(u0, v), (u1, v)], look)
        for side, u in ((0, x + .5), (1, x + a - .5)):
            holes = stairs if 0 < k + side < count else []
            lo = y + .5
            for v in (*holes, None):
                s.wall([(u, lo), (u, v - 1 if v else y + b - .5)], look)
                lo = v and v + 1
        pairs(s, s.place["pillars"], [(x + 2.5, y + 2.5), (x + a - 2.5, y + 2.5), (x + 2.5, y + b - 2.5), (x + a - 2.5, y + b - 2.5)], STANDING | START)
        for u in (x + a * .36, x + a * .64):   # vessels and stands in two rows, a way between them
            for v in range(round(y + 5), round(y + b - 4), 3):
                s.put(s.pick(s.place["along"]), u, v, rot=0, avoid=STANDING | START | LANE)
        if k == count // 2 and count > 2 and plan["centre"] != "none":
            centre(s, x + a / 2, mid, plan["centre"])
        furnish(s, x + 1.1, y + 1.1, a - 2.2, b - 2.2, kinds[k % len(kinds)])
        spot = plan["clutter"] and s.open_spot(1.2, x + a / 2, mid, spread=a / 2 - 2)
        if spot:
            corner(s, plan["clutter"][k % len(plan["clutter"])], *spot, 1.4)
    hazards(s)
    for one, two in zip(boxes, boxes[1:]):
        for y in stairs:
            s.ground(s.place["boards"], area=rectangle(one[0] + wide - .5, y - 1, two[0] + .5, y + 1), bit=PAVED)
            s.put("marble_steps", (one[0] + wide + two[0]) / 2, y, rot=90, scale=.9, avoid=0, mark=DRESS)
    lamps(s, s.lanes, 7, s.place["lamp"], 1.6)
    s.cluster(s.place["litter"], w / 2, top / 2, w * .4, w // 8, STANDING)
    heaps(s, s.place["litter"], w // 5)
