"""Places nature made. Each layout draws the ways between both sides first, then the big shapes around them."""
from __future__ import annotations

import math

from .parts import (
    BUSY, boards, centre, corner, corners, dig, feet, fields, grow, huts, lake, lamps, outcrops, patches, pond, road, shores, water,
    ways)
from .shapes import away, blob, smooth, trace, wander
from .site import CLIFF, DATA, DRESS, LANE, PAVED, ROOM, SOLID, STANDING, START, WATER


def wild(s):
    rng, plan = s.rng, s.plan
    s.starts = [(s.left, s.h * rng.uniform(.35, .65)), (s.right, s.h * rng.uniform(.35, .65))]
    river = plan["water"] in ("river", "stream")
    reach = DATA["centres"][plan["centre"]]["reach"]
    s.middle = (s.w / 2 + (rng.choice((-1, 1)) * s.span * .13 if river else rng.uniform(-2, 2)), s.h / 2 + rng.uniform(-.1, .1) * s.h)
    if plan["water"] == "none" and rng.random() < s.place.get("trails", 0):
        trails(s, reach)
    else:
        ways(s, 2 if plan["space"] == "tight" or s.place.get("settlement") and s.w < 40 else 3, reach)
    s.begin()
    patches(s, 5 + s.w * s.h // 260)
    if river:
        x = s.w - s.middle[0] + rng.uniform(-1.5, 1.5) + (s.w * .03 if s.middle[0] < s.w / 2 else -s.w * .03)
        ends = [(x + rng.uniform(-4, 4), -1.5), (x + rng.uniform(-4, 4), s.h + 1.5)]
        water(s, wander(*ends, 2.6, rng, step=1.), 2.3 if plan["water"] == "river" else .8, s.lanes)
    s.measure()
    pools(s)
    if plan["road"] != "none":
        (_, ay), (_, by) = s.starts
        road(s, [(-1, ay), (2, ay), *s.lanes[0], (s.w - 2, by), (s.w + 1, by)], 1.7 if plan["road"] == "path" else 2.6, s.place[plan["road"]])
        for line in s.lanes[1:2]:
            road(s, line, 1.1, s.place["path"])
    if plan["centre"] != "none":
        centre(s, *s.middle, plan["centre"])
    if plan["water"] == "pond":
        dig(s, rng.uniform(3, 4.6), rng.uniform(2.4, 3.6), *s.middle)
    rows = s.place.get("fields", [])
    if s.w >= 40:   # the first field before the houses take the room
        fields(s, rows, len(rows[:1]))
    huts(s, s.place.get("settlement"))
    if rows:
        fields(s, rows, 1 + s.w * s.h // 330)
    outcrops(s, {"none": 0, "some": 4, "high": 7}[plan["cliffs"]])
    corners(s, 2 + s.w // 30)
    if plan["lights"] != "none":
        lamps(s, s.lanes[:None if plan["lights"] == "many" else 1], 7)
    shores(s)
    grow(s)


def pools(s):
    """Standing water, lava or ice over a share of the map, in many pools or in one lake; boards lead the ways across."""
    if "pools" not in s.place:
        return
    row, noise = s.place["pools"], s.noise
    liquid, size = row.get("of", "water"), row["size"]
    clear = lambda x, y: min(math.dist((x, y), start) for start in s.starts) - 5.2
    if row.get("one"):
        (mx, my), wide, high = s.middle, s.w * size, s.h * size * 1.2
        field = lambda x, y: min(clear(x, y), (1 - math.hypot((x - mx) / wide, (y - my) / high)) * high + (noise.at(x, y, 6) - .5) * 7)
    else:
        level = sorted(noise.at(x + .5, y + .5, size) for x in range(s.w) for y in range(s.h))[int(s.w * s.h * (1 - row["share"]))]
        reach = DATA["centres"][s.plan["centre"]]["reach"]
        dry = s.lanes[:row.get("dry", 1)] if liquid == "water" else s.lanes
        field = lambda x, y: min(clear(x, y), (noise.at(x, y, size) - level) * size * 2.2, min((away(line, x, y) for line in dry), default=99) - 2.2, math.dist((x, y), s.middle) - reach - 1.5)
    lake(s, field, liquid)
    if liquid == "water":
        for line in s.lanes:
            boards(s, line)


def rock(s):
    """A gorge between two cliffs, open at both ends."""
    rng, plan = s.rng, s.plan
    along = plan["water"] in ("river", "stream")
    half = max({"open": .33, "mixed": .27, "tight": .22}[plan["space"]] * s.h, 7 if along else 0)   # room for a way on both banks
    a, b = (-2, s.h * rng.uniform(.4, .6)), (s.w + 2, s.h * rng.uniform(.4, .6))
    line = wander(a, b, s.h * .11, rng, 3 + s.w // 24)
    shape = lambda seed: [half * (.72 + .75 * s.noise.at(x + seed, y, 9)) for x, y in line]
    up, down = shape(200), shape(320)
    jag = lambda points: [(x + rng.uniform(-.2, .2), y + rng.uniform(-.5, .5)) for x, y in points]
    top, low = jag([(x, y - u) for (x, y), u in zip(line, up)]), jag([(x, y + d) for (x, y), d in zip(line, down)])
    tops, lows = [(-1, -1), *top, (s.w + 1, -1)], [(-1, s.h + 1), *low, (s.w + 1, s.h + 1)]
    pos = lambda t, off: (lambda i: (line[i][0], line[i][1] + (down[i] if off > 0 else up[i]) * off))(max(0, min(len(line) - 1, round(t * (len(line) - 1)))))
    west = (s.margin + 5.2 + s.span * .02) / s.w
    s.starts = [pos(west, -.25 if along else 0), pos(1 - west, .25 if along else 0)]
    s.starts = [(max(s.margin + 4.3, min(s.w - s.margin - 4.3, x)), y) for x, y in s.starts]
    s.middle = pos(.5, 0)
    way = lambda off: smooth([s.starts[0], *(pos(t, off * rng.uniform(.8, 1.1)) for t in (.27, .42, .58, .73)), s.starts[1]])
    width = {"open": 3.4, "mixed": 3., "tight": 2.7}[plan["space"]]
    for off in (-.6, .6):
        s.lane(way(off), width)
    s.begin(3.1)
    if s.place.get("foot"):
        s.ground(s.place["foot"], area=[(x, y + 1.3) if 0 < y < s.h else (x, y) for x, y in tops])
        s.ground(s.place["foot"], area=[(x, y - 1.3) if 0 < y < s.h else (x, y) for x, y in lows])
    patches(s, 4 + s.w * s.h // 300, (2, 4.5))
    if along:
        course = [(x, y + rng.uniform(-.6, .6)) for x, y in line[::3]] + [line[-1]]
        crossing = [[pos(t, -.9), pos(t, .9)] for t in ((.3, .52, .74) if s.w > 40 else (.36, .68))]
        for lane in crossing:
            s.lane(smooth(lane), width)
        rng.shuffle(crossing)
        water(s, smooth(course, 1.), min(half * .3, 2.2) if plan["water"] == "river" else .7, crossing)
    s.cliff(tops, 30)
    s.cliff(lows, 30)
    if plan["road"] != "none":
        road(s, s.lanes[0], 1.6, s.place[plan["road"]])
    s.measure()
    if not along:   # rock left standing in the wide places parts the ways
        reach = DATA["centres"][plan["centre"]]["reach"]
        if reach:
            centre(s, *s.middle, plan["centre"])
        for t in (.3, .7) if reach else (.28, .5, .72):
            i = round(t * (len(line) - 1))
            if math.dist(pos(t, 0), s.middle) < reach + 4.5:
                continue
            room = (up[i] + down[i]) * .5 - width * 1.2 - .8
            if room > .8:
                x, y = pos(t, 0)
                area = blob(x, y, rng.uniform(1.6, 3.2), min(room, 2.6), rng, .2, 8)
                s.cliff(area, 20)
                feet(s, area, s.place["rocks"])
    elif plan["centre"] != "none":
        spot = s.open_spot(DATA["centres"][plan["centre"]]["reach"], *s.middle)
        if spot:
            centre(s, *spot, plan["centre"])
    huts(s)
    if plan["water"] == "pond":
        dig(s, rng.uniform(2, 3), rng.uniform(1.6, 2.4), *s.middle, STANDING | START)
    feet(s, tops, s.place["rocks"], .9)
    feet(s, lows, s.place["rocks"], .9)
    corners(s, 2 + s.w // 24)
    if plan["lights"] == "many":
        lamps(s, s.lanes[:2], 8, "standing_torch", 1.6)
    shores(s)
    grow(s)
    above = lambda x, y: .8 * s.has(x, y, CLIFF) * (not s.near(x, y, .7, ROOM | LANE | PAVED))   # pines and scrub on top of the cliffs
    s.scatter(s.place["trees"], .16, 2.2, above, SOLID, (.6, .95))
    s.scatter({**s.place["under"], "stones": 3, "pebbles": 2}, .5, 1, above, SOLID | DRESS, (.7, 1.1), DRESS)


def chambers(s, gap=0.):
    """Rooms or islands and what joins them: one at either end, a row above, a row below, and some between.
    (places as [x, y, rx, ry], ways as [from, to], the numbers of the two rows and of those between)"""
    rng, space = s.rng, s.plan["space"]
    swell = {"open": 1.12, "mixed": 1, "tight": .84}[space] * s.place.get("swell", 1)
    columns = 1 if s.span < 40 else 2 if s.span < 56 else 3
    rx, ry = min(s.span * .15, 7.5) * swell, min(s.h * (.2 if s.h > 28 else .19), 7.2) * swell
    size = lambda: (rx * rng.uniform(.85, 1.15), ry * rng.uniform(.88, 1.1))
    spots = []
    for x in (0, 1):
        u, v = max(5.4, rx), max(5.2, ry * 1.1)
        at = s.margin + 1.2 + u + gap
        spots.append([s.w - at if x else at, s.h * rng.uniform(.42, .58), u, v])
    rows = ([], [], [])
    for k in range(columns):
        x = spots[0][0] + (spots[1][0] - spots[0][0]) * (k + 1) / (columns + 1)
        for row in (0, 1, 2):
            u, v = size()
            if row == 2 and (s.h < 30 or rng.random() > {"open": .95, "mixed": .75, "tight": .5}[space] and (rows[2] or k < columns - 1)):
                continue
            y = (1.2 + v + gap + rng.uniform(0, s.h * .04), s.h - 1.2 - v - gap - rng.uniform(0, s.h * .04), s.h / 2 + rng.uniform(-1.5, 1.5))[row]
            rows[row].append(len(spots))
            spots.append([x + rng.uniform(-1, 1) * (2 if row < 2 else 1), y, u, v * (1 if row < 2 else .85)])
    links = [pair for row in rows[:2] for pair in zip([0, *row], [*row, 1])]
    for k in rows[2]:
        near = sorted((j for j in rows[0] + rows[1] + [0, 1]), key=lambda j: math.dist(spots[j][:2], spots[k][:2]))
        links += [(k, j) for j in near[:rng.choice((1, 2, 2, 3))]]
    return spots, links, rows


def galleries(s):
    """A mine: two long galleries, the hall of the shaft between them, and straight cross cuts. As `chambers` gives them."""
    rng, w, h = s.rng, s.w, s.h
    count, small = {32: 2, 44: 3}.get(w, 4), lambda: rng.uniform(1.4, 1.8)
    spots = [[5.8, h * rng.uniform(.44, .56), 4.4, 3.6], [w - 5.8, h * rng.uniform(.44, .56), 4.4, 3.6]]
    rows = ([], [], [])
    for row, y in ((0, max(3.6, h * .14)), (1, h - max(3.6, h * .14))):
        for k in range(count):
            rows[row].append(len(spots))
            spots.append([w * (.22 + .56 * k / (count - 1)) + rng.uniform(-1.5, 1.5), y + rng.uniform(-.5, .5), small(), small()])
    links = [pair for row in rows[:2] for pair in zip([0, *row], [*row, 1])]
    rows[2].append(len(spots))
    spots.append([w / 2 + rng.uniform(-2, 2), h / 2, *(max(3.4, side * rng.uniform(.11, .13)) for side in (w, h * 1.2))])
    links += [(rows[2][0], j) for j in (rng.choice(rows[0]), rng.choice(rows[1]), 0, 1)]
    if count > 2:   # cross cuts from one gallery to the other
        links += [(rows[0][k], rows[1][k]) for k in (0, -1)]
    return spots, links, rows


def trails(s, reach):
    """Ways that do not simply go round the middle: two that cross in a clearing, or one that winds and one that cuts
    through. The heart of the place lies in a clearing of its own beside them."""
    rng, side = s.rng, s.rng.choice((-1, 1))
    at = lambda t, off: (s.margin + s.span * t + rng.uniform(-1, 1), s.h * (.5 + side * off) + rng.uniform(-.8, .8))
    if s.w < 40 or rng.random() < .5:
        lines = [[(.3, -.3), (.5, 0), (.7, .3)], [(.3, .3), (.5, 0), (.7, -.3)]]
        glade, heart = (.5, 0), (.5, -.34)
    else:
        lines = [[(.25, -.32), (.42, .28), (.6, -.3), (.78, .3)], [(.3, .06), (.5, -.02), (.7, .04)]]
        glade, heart = (.51, .02), (.6, .3)
    for line in lines:
        s.lane(smooth([s.starts[0], *(at(*p) for p in line), s.starts[1]], 1.), 2.6)
    x, y = at(*glade)
    s.lane([(x - 2, y), (x + 2, y)], 5)
    s.middle = at(*heart)
    s.lane([s.middle, (x, y)], 2.2)
    if reach:
        s.lane([(s.middle[0] - 1, s.middle[1]), (s.middle[0] + 1, s.middle[1])], 2 * reach + 1)


def between(s, a, b, sway=1.6):
    """A bent way from one place to the next."""
    mid = [(a[k] + b[k]) / 2 + s.rng.uniform(-sway, sway) for k in (0, 1)]
    return smooth([tuple(a[:2]), tuple(mid), tuple(b[:2])], 2.)


def cave(s):
    """Chambers joined by passages; the rock around them is one mass that ends where the map ends."""
    rng, plan, noise = s.rng, s.plan, s.noise
    spots, links, rows = galleries(s) if s.place.get("rails") else chambers(s)
    width, sway, uneven = s.place.get("tunnels", ((2., 2.7), 1.6, 2.4))
    liquid = s.place.get("liquid", "water")
    great = s.h > 28 and rng.random() < s.place.get("lake", 0)   # one wide cavern with a lake, the ways lead round it
    for i in (0, 1):
        s.starts[i] = tuple(spots[i][:2])
    s.middle = (s.w / 2, s.h / 2)
    tunnels = []
    for a, b in links:
        if not great or a not in rows[2]:
            line = between(s, spots[a], spots[b], sway)
            tunnels.append((line, rng.uniform(*width)))
            if a in rows[2]:   # a chamber may hold what it likes, the passage to it stays free
                line = [p for p in line if math.dist(p, spots[a][:2]) > max(spots[a][2:])]
            if len(line) > 1:
                s.lane(line, 2.8)
    s.begin(3.1)
    if great:
        spots = [spot for i, spot in enumerate(spots) if i not in rows[2]] + [[*s.middle, s.w * .27, s.h * .3]]
    solid_at = lambda x, y: max([(1 - math.hypot((x - u) / a, (y - v) / b)) * min(a, b) for u, v, a, b in spots] + [half - away(line, x, y) for line, half in tunnels])
    for _ in range(s.w // 9):   # where much rock is left, a side chamber
        gaps = [(solid_at(x, y), x, y) for x, y in ((rng.uniform(4, s.w - 4), rng.uniform(4, s.h - 4)) for _ in range(50))]
        deep, x, y = min(gaps)
        if -deep > 3.2:
            r = min(3.4, -deep - .6)
            tunnels.append((between(s, (x, y), min(spots, key=lambda c: math.dist(c[:2], (x, y))), .8), 1.7))
            spots.append([x, y, r, r * rng.uniform(.8, 1)])
    flowing = plan["water"] in ("river", "stream") and not great
    if flowing:   # a river comes out of the rock above and goes into the rock below
        x = s.w / 2 if s.w < 40 or 40 <= s.w < 56 else (spots[rows[0][0]][0] + spots[rows[0][1]][0]) / 2
        half = 1.9 if plan["water"] == "river" else .8
        course = wander((x + rng.uniform(-3, 3), -2), (x + rng.uniform(-3, 3), s.h + 2), 2.4, rng, step=1.)
        tunnels.append(([p for p in course if 3.5 < p[1] < s.h - 3.5], half + 1.5))
    rough = lambda x, y: (noise.at(x, y, 3.2) - .5) * uneven
    edge = lambda x, y: min(x - .7, s.w - .7 - x, y - .7, s.h - .7 - y, solid_at(x, y) + rough(x, y))
    loops = trace(edge, s.w, s.h, 1.)
    hall, isles = loops[0][0], [loop for loop, hole in loops if hole and len(loop) > 5]
    west = min(range(len(hall)), key=lambda i: hall[i][0])
    hall = hall[west:] + hall[:west]
    mouth = (-.1, hall[0][1])
    ring = [mouth, (-.1, -.1), (s.w + .1, -.1), (s.w + .1, s.h + .1), (-.1, s.h + .1), mouth, *hall, hall[0]]   # the line from the edge to the hall and back is no edge itself
    if s.place.get("foot"):
        s.ground(s.place["foot"], area=[(-1, -1), (s.w + 1, -1), (s.w + 1, s.h + 1), (-1, s.h + 1)])
        s.ground(s.floor, area=trace(lambda x, y: edge(x, y) - 1.5, s.w, s.h, 1.6)[0][0])
    patches(s, 5 + s.w // 8, (2, 4.5))
    s.measure()
    if flowing:
        water(s, course, half, s.lanes)
    s.cliff(ring, 30)
    for loop in isles:
        s.cliff(loop, 20)
    kept = [spot for i, spot in enumerate(spots) if i > 1 and i not in rows[0] + rows[1]] if not great else []
    kept.sort(key=lambda c: -c[2] * c[3])
    if great:
        pond(s, *s.middle, s.w * .19, s.h * .2, liquid)
        if liquid == "water":
            x, y = s.middle
            boards(s, [(x, y - s.h * .3 + k * .7) for k in range(int(s.h * .22 / .7))])
    if plan["centre"] != "none" and kept and not great:
        x, y = kept.pop(0)[:2]
        if not s.near(x, y, 1.6, LANE | CLIFF | WATER):
            s.middle = (x, y)
            centre(s, x, y, plan["centre"])
    if (plan["water"] == "pond" or liquid != "water") and not great:
        for x, y, u, v in ([kept.pop(0)] if kept else []) + ([spots[rng.choice(rows[0] + rows[1])]] if liquid != "water" or not kept else []):
            pond(s, x, y + (0 if (x, y) in kept else rng.choice((-1, 1)) * v * .45), u * .55, v * .45, liquid)
    for k, (x, y, u, v) in enumerate((spots[2:] if great else kept)[:6] if plan["clutter"] else ()):   # every side chamber holds something
        spot = s.open_spot(1.2, x, y, BUSY, 60, max(u, v))
        if spot:
            corner(s, plan["clutter"][k % len(plan["clutter"])], *spot, 1.8)
    if s.place.get("rails"):
        for line in s.lanes[:len(rows[0]) + 1] + s.lanes[-1:]:
            track(s, line)
    for loop in [hall, *isles]:
        feet(s, loop, s.place["rocks"], .8)
    corners(s, 2 + s.w // 16)
    lamps(s, s.lanes, 9, s.place.get("lamp", "standing_torch"), 1.7)
    shores(s)
    grow(s)


def track(s, line):
    """Rails for the ore carts, with props that hold the roof up over them."""
    fine = smooth(line, 1.9)
    for k, (a, b) in enumerate(zip(fine, fine[1:])):
        x, y, turn = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        s.put("rails", x, y, rot=turn, avoid=0, mark=PAVED)
        if k % 4 == 2:
            s.put("mine_support", x, y, rot=turn + 90, scale=1.3, avoid=SOLID | CLIFF, mark=DRESS)


def extend_banks(s, spots):
    """Grow the two home islands outwards, keeping their inner shores and bridgeheads."""
    for i, direction in enumerate((-1, 1)):
        spots[i][0] += direction * s.margin / 2
        spots[i][2] += s.margin / 2


def isles(s):
    """Islands in a wide water or a sea of cloud, joined by bridges."""
    rng, plan, noise = s.rng, s.plan, s.noise
    spots, links, rows = chambers(s, .6)
    for i in (0, 1):
        s.starts[i] = tuple(spots[i][:2])
    s.middle = tuple(spots[rows[2][0]][:2]) if rows[2] else (s.w / 2, s.h / 2)
    if not rows[2]:
        spots.append([*s.middle, 3.6, 3.2])
        links += [(len(spots) - 1, rows[0][0])]
    ends = lambda a, b: smooth([tuple(spots[a][:2]), tuple(spots[b][:2])], 1.)
    for a, b in links:
        s.lane(ends(a, b), 2.8)
    s.begin(3.1)
    extend_banks(s, spots)
    land = lambda x, y: max((1 - math.hypot((x - u) / a, (y - v) / b)) * min(a, b) for u, v, a, b in spots) + (noise.at(x, y, 4) - .5) * 3.4
    for _ in range(s.w // 12):   # small ones where there is much water
        deep, x, y = min((land(x, y), x, y) for x, y in ((rng.uniform(3, s.w - 3), rng.uniform(3, s.h - 3)) for _ in range(40)))
        if -deep > 2.6:
            spots.append([x, y, min(2.6, -deep - .8), min(2.2, -deep - .8)])
    sea = s.floor
    s.ground(sea, area=[(0, 0), (s.w, 0), (s.w, s.h), (0, s.h)], terrain=s.under, bit=WATER)
    if s.place.get("shallow"):
        for loop, hole in trace(lambda x, y: land(x, y) + 1.5, s.w, s.h, 1.4):
            if not hole:
                s.ground(s.place["shallow"], area=loop, terrain="DIFFICULT")
    shore = [loop for loop, hole in trace(land, s.w, s.h) if not hole]
    for loop in shore:
        s.ground(s.place["bank"], area=loop)
        s.mark_area(loop, WATER, on=False)
    s.floor = s.pick(s.place["land"])
    for loop, hole in trace(lambda x, y: land(x, y) - .9, s.w, s.h, 1.4):
        if not hole:
            s.ground(s.floor, area=loop)
    for _ in range(4 + s.w // 12 if s.place["patches"] else 0):
        x, y, a, b = rng.choice(spots)
        s.ground(s.pick(s.place["patches"]), area=blob(x + rng.uniform(-.4, .4) * a, y + rng.uniform(-.4, .4) * b, a * .35, b * .35, rng, .35))
    s.floor = sea
    s.measure()
    for line in s.lanes:
        boards(s, line, 2.4)
    if plan["centre"] != "none":
        s.middle = (s.middle[0], s.middle[1])
        centre(s, *s.middle, plan["centre"])
    huts(s)
    outcrops(s, {"none": 0, "some": 2, "high": 4}[plan["cliffs"]])
    corners(s, 2 + s.w // 24)
    lamps(s, s.lanes, 9, s.place.get("lamp", "stone_lantern"), 1.8)
    shores(s)
    grow(s, 1.3)
