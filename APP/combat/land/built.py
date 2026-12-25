"""Places people built. Each layout draws the ways between both sides first, then the big shapes around them."""
from __future__ import annotations

import math

from ..tabletop import PROPS
from .parts import (
    BUSY, centre, corner, corners, dig, feet, grow, hazards, heaps, lamps, outcrops, patches, planks, plots, road, shores, solid,
    wares, water, yard)
from .nature import pools
from .rooms import furnish, house
from .shapes import away, blob, inside, rectangle, smooth
from .site import CLIFF, DATA, DRESS, LANE, PAVED, ROOM, SOLID, STANDING, START, WATER


def town(s):
    rng, plan = s.rng, s.plan
    street = min({"open": 9, "mixed": 7, "tight": 5}[plan["space"]], s.h * .3)
    back = 3 if s.h > 24 else 2
    mid = s.h // 2 + rng.randint(-1, 1)
    step = rng.choice((-2, -1, 1, 2)) if s.w > 40 else 0   # the street has a kink, so it is never one straight line
    bend = s.w * rng.uniform(.4, .6)
    level = lambda x: mid + (step if x > bend else 0)
    s.starts = [(4.2, level(0)), (s.w - 4.2, level(s.w))]
    s.middle = (s.w / 2 + rng.uniform(-3, 3), mid + step / 2)
    line = smooth([(0, level(0)), (bend - 5, level(0)), (bend + 5, level(s.w)), (s.w, level(s.w))])
    s.lane(line, street - 2.4)
    s.begin(min(2.9, street / 2 - 1))
    river = plan["water"] in ("river", "stream")
    canal = s.w * rng.choice((.36, .64)) if river else None
    plots, alleys = fronts(s, lambda x: level(x) - street / 2, lambda x: level(x) + street / 2, back, canal)
    for y in (1.6, s.h - 1.6):   # the back lanes
        s.lane(smooth([(1.6, level(0)), (1.4, y + (2 if y < s.h / 2 else -2)), (4, y), (s.w - 4, y), (s.w - 1.4, y + (2 if y < s.h / 2 else -2)), (s.w - 1.6, level(s.w))]), 2.6)
    patches(s, 8, (2, 4))
    passages(s, alleys, level)
    s.ground(s.place["road"], path=line, width=street - .6, bit=PAVED)
    if river:
        course = smooth([(canal + rng.uniform(-1, 1), -1), (canal, level(canal) - 5), (canal, level(canal) + 5), (canal + rng.uniform(-1, 1), s.h + 1)], 1.)
        water(s, course, 1.9 if plan["water"] == "river" else .9, [[(canal - 6, level(canal)), (canal + 6, level(canal))], s.lanes[1], s.lanes[2]])
    s.measure()
    rng.shuffle(plots)
    square = min(plots, key=lambda p: abs(p[0] + p[2] / 2 - s.middle[0])) if plots and plan["centre"] not in ("none", "arch") and plan["space"] != "tight" else None
    settle(s, [plot for plot in plots if plot is not square])
    if square:   # one plot stays free: a little square with something at its centre
        x, y, w, h, side = square
        s.ground(rng.choice(("flagstones", "herringbone", "patterned_brick")), area=rectangle(x, y, x + w, y + h), bit=PAVED)
        s.mark_rect(x, y, x + w, y + h, DRESS)
        centre(s, x + w / 2, y + h / 2, plan["centre"])
        for u in (x + .8, x + w - .8):
            s.put(s.pick(s.place["trees"]), u, y + (.9 if side == "s" else h - .9), scale=.7, avoid=SOLID)
    elif plan["centre"] == "arch":
        centre(s, s.middle[0], level(s.middle[0]), "arch")
    if plan["water"] == "pond":
        dig(s, 2.4, 2)
    stalls = trades(s)
    for x, side in [(x + rng.uniform(-1, 1), side) for side in (-1, 1) for x in range(7, s.w - 6, 4) if rng.random() < .7] if stalls else ():   # stalls stand in the street itself, back to the houses
        name = rng.choice(stalls)
        y = level(x) + side * (street / 2 - PROPS[name]["h"] / 2 - .25)
        if s.put(name, x, y, rot=(180 if side > 0 else 0) + rng.randint(-5, 5), avoid=STANDING | START | WATER):
            around(s, x, y, -side)
    for _ in range(3):
        x = rng.uniform(8, s.w - 8)
        s.put(rng.choice(CARTS), x, level(x) + rng.uniform(-street / 4, street / 4), rot=rng.choice((0, 180)) + rng.randint(-20, 20), avoid=STANDING | START | WATER)
    corners(s, 5)
    shores(s)
    grow(s)


CARTS = ("cart", "produce_cart", "covered_wagon", "open_wagon", "palanquin")


def fronts(s, upper, lower, back, canal=None):
    """Plots side by side along both sides of a street whose edges run at upper(x) and lower(x), and the alleys between."""
    rng, alleys, plots = s.rng, [], []
    for north in (True, False):
        x = rng.randint(1, 3)
        while x < s.w - 5:
            w = rng.randint(6, 9)
            if x + w > s.w - 1:
                w = s.w - 1 - x
            if w < 5:
                break
            if canal and x < canal + 4 and x + w > canal - 4:
                x = math.ceil(canal + 4)
                continue
            edge = [(upper if north else lower)(x + k) for k in range(w + 1)]
            front = min(edge) if north else max(edge)
            room = int(front - back) if north else int(s.h - back - front)
            h = min(rng.randint(6, 9), room - rng.randint(0, 1))
            if h >= 5:
                y = math.floor(front) - h if north else math.ceil(front)
                plots.append((x, y, w, h, "s" if north else "n"))
            gap = rng.choice((0, 1, 1, 2, 3))
            alleys += [x + w + gap / 2] if gap >= 2 else []
            x += w + gap
    return plots, alleys


def passages(s, alleys, level):
    for x in alleys:
        s.ground(s.place["road"] if s.rng.random() < .3 else "gravel", path=[(x, 1), (x + s.rng.uniform(-.3, .3), level(x)), (x, s.h - 1)], width=1.6)
        s.mark_line([(x, 0), (x, s.h)], 1.6, LANE)


def settle(s, plots):
    """The plan's buildings on those plots, each with its yard behind and its wares and lantern before the door."""
    kinds = [row["kind"] for row in s.plan["buildings"] for _ in range(row["count"])] or ["home"]
    ruined = {row["kind"] for row in s.plan["buildings"] if row["ruined"]}
    for i, (x, y, w, h, side) in enumerate(plots):
        if any(s.has(u, v, START | WATER) for u in range(x, x + w + 1) for v in range(y, y + h + 1)):
            continue
        kind = kinds[i % len(kinds)]
        house(s, x, y, w, h, side, kind, ruined=kind in ruined)
        front, out = (y + h, 1) if side == "s" else (y, -1)
        yard(s, x, y if side == "s" else y + h, w, -out)
        if "front" in DATA["rooms"][kind]:
            wares(s, x, front, w, out, kind)
        if s.plan["lights"] != "none":
            s.put("lantern_post", x + .3, front + out * .5, rot=0, avoid=SOLID | START)


def trades(s):
    """The stalls the plan's little scenes bring to a street."""
    return [name for theme in s.plan["clutter"] if DATA["clutter"][theme].get("street") for name in DATA["clutter"][theme]["big"]]


def around(s, x, y, out):
    """What stands about a stall, whose front looks to `out`."""
    s.cluster({"crate": 1, "basket": 2, "apple_basket": 1, "stool": 1, "cabbage_basket": 1, "sacks": 1}, x, y, 1.8, s.rng.randint(2, 4), STANDING | START | WATER)
    if s.rng.random() < .3:
        s.put(s.rng.choice(("red_parasol", "blue_parasol", "yellow_parasol")), x + s.rng.choice((-2, 2)), y + out * .6, avoid=STANDING | START)


def market(s):
    """A street that widens into a market place and closes again: houses along both curved sides, rows of stalls back to
    back down the middle, and a way between every two rows."""
    rng, plan, w, h = s.rng, s.plan, s.w, s.h
    mid, narrow = h / 2 + rng.uniform(-1, 1), 5.4
    wide = h * {"open": .62, "mixed": .56, "tight": .48}[plan["space"]]
    rise = lambda t: max(0, min(1, t)) ** 2 * (3 - 2 * max(0, min(1, t)))
    half = lambda x: (narrow + (wide - narrow) * rise((x / w - .1) / .22) * rise((.9 - x / w) / .22)) / 2
    s.starts, s.middle = [(4.2, mid), (w - 4.2, mid)], (w / 2 + rng.uniform(-1.5, 1.5), mid)
    rows = max(1, int((wide - 2.6) / 5.8))
    apart = (wide - 1) / (rows + 1)
    for k in range(rows + 1):   # the ways between the rows of stalls
        off = (k - rows / 2) * apart
        s.lane([(x, mid + off * (half(x) * 2 - narrow) / (wide - narrow)) for x in range(4, w - 3)], 2.6)
    s.begin(2.4)
    canal = w * rng.choice((.17, .83)) if plan["water"] in ("river", "stream") else None
    plots, alleys = fronts(s, lambda x: mid - half(x), lambda x: mid + half(x), 1 if h < 30 else 2, canal)
    patches(s, 8, (2, 4))
    passages(s, alleys, lambda x: mid)
    edge = [x * w / 30 for x in range(31)]
    lens = lambda by: [(x, mid - half(x) - by) for x in edge] + [(x, mid + half(x) + by) for x in reversed(edge)]
    s.ground(s.place["road"], area=lens(.1), bit=PAVED)
    s.ground(rng.choice(("flagstones", "herringbone", "patterned_brick")), area=[(x, y) for x, y in lens(-1.6) if .2 < x / w < .8])
    if canal:
        water(s, smooth([(canal + rng.uniform(-1, 1), -1), (canal, mid - 5), (canal, mid + 5), (canal + rng.uniform(-1, 1), h + 1)], 1.), 1.9 if plan["water"] == "river" else .9, s.lanes[:1])
    s.measure()
    if plan["centre"] == "arch":   # the gate stands where the street opens
        centre(s, w * rng.choice((.17, .83)) if not canal else w - canal, mid, "arch")
    elif plan["centre"] != "none":
        centre(s, s.middle[0], mid + (rows % 2 - 1) * apart / 2, plan["centre"])
    if plan["water"] == "pond":
        dig(s, 2.2, 1.8)
    settle(s, plots)
    stalls = DATA["clutter"]["market"]["big"] + DATA["clutter"]["wares"]["big"] + trades(s)
    for k in range(rows):
        y, name = mid + (k - (rows - 1) / 2) * apart, None
        for x in range(round(w * .25), round(w * .77), 3):
            if rng.random() < .15:   # a gap to slip through
                continue
            for side in (-1, 1):
                name = name if name and rng.random() < .35 else rng.choice(stalls)
                if s.put(name, x + rng.uniform(-.3, .3), y + side * (PROPS[name]["h"] / 2 + .1), rot=(0 if side > 0 else 180) + rng.randint(-3, 3), avoid=STANDING | START | WATER):
                    around(s, x, y + side * .8, side)
    for _ in range(2 + w // 30):
        x = rng.uniform(w * .1, w * .9)
        s.put(rng.choice(CARTS), x, mid + rng.uniform(-.8, .8) * half(x), rot=rng.choice((0, 180)) + rng.randint(-20, 20), avoid=STANDING | START | WATER | LANE)
    corners(s, 4)
    shores(s)
    grow(s)


def compound(s):
    rng, plan = s.rng, s.plan
    edge = 3 if s.w > 36 else 2
    x0, y0, x1, y1 = edge, edge - 1, s.w - edge, s.h - edge
    look, roof = s.pick(s.place["walls"]), s.pick(s.place["roofs"])
    halls = [row["kind"] for row in plan["buildings"] for _ in range(row["count"])] or ["great_hall"]
    ruined = {row["kind"] for row in plan["buildings"] if row["ruined"]}
    great = halls.index("great_hall") if "great_hall" in halls else 0
    halls.insert(0, halls.pop(great))
    deep, wide = min(9, s.h // 4 + 1), min(18, s.w // 3 + 2) // 2 * 2
    top = y0 + 1
    cx = s.w // 2
    patio = (y0 + deep + 3, y1 - 3)
    cy = (patio[0] + patio[1]) / 2 + .5
    s.middle, gate = (cx, cy), round(cy)
    s.starts = [(x0 + 4.6, cy), (x1 - 4.6, cy)]
    reach = DATA["centres"][plan["centre"]]["reach"]
    for off in (-1, 1):
        s.lane(smooth([s.starts[0], (cx - 9, cy + off * (reach + 1)), (cx, cy + off * (reach + 2.4)), (cx + 9, cy + off * (reach + 1)), s.starts[1]]), 3)
    s.lane([(cx, y0 + deep + 1), (cx, s.h)], 3)
    s.begin(3.2)
    patches(s, 8, (2, 5))
    court = s.pick(s.place["court"])
    # Paving with a trimmed edge; the corners stay garden.
    ax, bx = x0 + 2.5, x1 - 2.5
    ay, by = y0 + deep + 1.2, y1 - 2.2
    cut = rng.uniform(1.5, 3.5)
    ring = lambda by_: [(ax + cut - by_, ay - by_), (bx - cut + by_, ay - by_), (bx + by_, ay + cut - by_), (bx + by_, by - cut + by_), (bx - cut + by_, by + by_), (ax + cut - by_, by + by_), (ax - by_, by - cut + by_), (ax - by_, ay + cut - by_)]
    s.ground(s.pick(s.place["trim"]), area=ring(.45), bit=PAVED)
    s.ground(court, area=ring(0))
    s.ground(s.pick(s.place["trim"]), area=rectangle(cx - 1.5, ay - 1, cx + 1.5, s.h))
    s.ground(court, area=rectangle(cx - 1.1, ay - 1, cx + 1.1, s.h), bit=PAVED)
    # The wall around, with gates to the south, west and east.
    for a, b, holes in (((x0 + .5, y0 + .5), (x1 - .5, y0 + .5), ()), ((x0 + .5, y1 - .5), (x1 - .5, y1 - .5), ((cx - 1.5, cx + 1.5),)),
                        ((x0 + .5, y0 + .5), (x0 + .5, y1 - .5), ((gate - 1, gate + 2),)), ((x1 - .5, y0 + .5), (x1 - .5, y1 - .5), ((gate - 1, gate + 2),))):
        flat = a[1] == b[1]
        lo = a[0] if flat else a[1]
        for h0, h1 in (*holes, (None, None)):
            hi = h0 if h0 is not None else (b[0] if flat else b[1])
            s.wall([(lo, a[1]), (hi, a[1])] if flat else [(a[0], lo), (a[0], hi)], look)
            lo = h1
    for x, y, turn in ((cx, y1 - .5, 0), (x0 + .5, gate + .5, 90), (x1 - .5, gate + .5, 90)):
        s.put("gate_arch", x, y, rot=turn, scale=1.05, avoid=0, mark=DRESS)
    s.measure()
    # The great hall at the head of the court, the others along its sides.
    house(s, cx - wide // 2, top, wide, deep, "s", halls[0], look, roof, halls[0] in ruined)
    s.put("marble_steps", cx, top + deep + .35, rot=0, avoid=0, mark=DRESS)
    for side in (-1, 1):
        s.put(rng.choice(("guardian_lion", "guardian_lion", "statue", "bronze_ding")) if side < 0 else s.props[-1]["id"], cx + side * 3.2, top + deep + 1, rot=0, avoid=STANDING)
    room = (cx - wide // 2) - (x0 + 1) - 1
    spots = [(x0 + 1, top, min(9, room), deep - 1, "s"), (x1 - 1 - min(9, room), top, min(9, room), deep - 1, "s")]
    if s.h >= 40:
        spots += [(x0 + 1, y1 - 9, 8, 8, "e"), (x1 - 9, y1 - 9, 8, 8, "w")]
    for kind, (x, y, w, h, side) in zip(halls[1:], spots):
        if w >= 5:
            house(s, x, y, w, h, side, kind, look, roof, kind in ruined)
    if plan["centre"] != "none":
        centre(s, cx, cy, plan["centre"])
    # A court is laid out alike on both sides of its axis.
    pair = lambda name, dx, y, **more: [s.put(name, cx + side * dx, y, rot=0, avoid=STANDING | START | LANE, **more) for side in (-1, 1)]
    lamp = "stone_lantern" if plan["lights"] != "none" else "potted_plant"
    for y in (ay + .8, by - .8):
        for dx in range(5, int((bx - ax) / 2) - 1, 4):
            pair(lamp if dx % 8 == 5 else rng.choice(("planter", "bonsai", "lotus_vat", "topiary")), dx, y)
    tree = s.pick(s.place["trees"])
    for dx in range(4, int((x1 - x0) / 2) - 1, 5):
        pair(tree, dx, by + 1.1, scale=.75)
    pair("banner", 2.4, by + 1.2)
    pair(rng.choice(("dragon_pillar", "jade_dragon_pillar", "crane_statue", "turtle_statue")), reach + 4, cy, scale=1.1)
    dx, up = (bx - ax) * .3, (by - ay) * .3
    for y in (ay + up, by - up) if s.h > (40 if plan["space"] == "open" else 26) else ():   # beds of green, each with its tree
        flower = rng.choice(("blue_flowers", "white_flowers", "broad_bush", "orange_flowers", "azalea", "camellia", "hydrangea"))
        for side in (-1, 1):
            x = cx + side * dx
            if s.near(x, y, 1.3, STANDING | LANE | START):
                continue
            s.ground(s.pick(s.place["trim"]), area=rectangle(x - 2.3, y - 1.5, x + 2.3, y + 1.5))
            s.ground("grass", area=rectangle(x - 2, y - 1.2, x + 2, y + 1.2))
            s.put(tree, x, y, scale=.8, avoid=STANDING)
            for u, v in ((-1.5, -.7), (1.5, .7), (-1.5, .7), (1.5, -.7)):
                s.put(flower, x + u, y + v, scale=.7, avoid=STANDING, mark=DRESS)
    if plan["water"] == "pond":
        dig(s, 2.8, 2, cx + rng.choice((-1, 1)) * (bx - ax) * .33, by - 3, spread=6)
    for k, theme in enumerate(plan["clutter"][:3]):
        spot = s.open_spot(1.5, cx + (-1) ** k * (bx - ax) * .36, ay + 2.5 if k < 2 else by - 2, BUSY, spread=6)
        if spot:
            corner(s, theme, *spot, 2.2)
    shores(s)
    grow(s, 1., None)
    s.unroofed += [(cx, int(by) - 1)]


def rooms(s):
    """Chambers cut into the ground, joined by passages; all the rest is solid."""
    rng, plan = s.rng, s.plan
    even = lambda v: 2 * round(v / 2)   # everything on double squares, so that no wall between two rooms is a mere sliver
    columns, lines = (3, 3) if s.w < 40 else (4, 3) if s.w < 56 else (5, 3)
    cw, ch = s.w / columns, s.h / lines
    open_cells, chambers = set(), {}
    mid = columns // 2
    for i in range(columns):
        for j in range(lines):
            w, h = even(rng.uniform(5, cw - 1.5)), even(rng.uniform(5, ch - 1.5))
            if j == 1 and i in (0, columns - 1):
                w, h = max(w, even(cw - 3)), max(h, 8)
            if j == 1 and i == mid:
                w, h = even(cw), even(ch)
            x = min(s.w - w - 2, max(2, even(i * cw + (cw - w) / 2 + rng.uniform(-1.5, 1.5))))
            y = min(s.h - h - 2, max(2, even(j * ch + (ch - h) / 2 + rng.uniform(-1.5, 1.5))))
            chambers[i, j] = (x, y, w, h)
    _, gappy = rng.sample((0, 2), 2)   # one outer row always leads all the way round; the other may lack chambers
    if plan["space"] != "open":
        for i in rng.sample([i for i in range(columns) if i != mid], columns - 3 + (plan["space"] == "tight")):
            del chambers[i, gappy]
    fill = lambda x, y, w, h: open_cells.update((u, v) for u in range(x, x + w) for v in range(y, y + h))
    for box in chambers.values():
        fill(*box)
    wide = {"open": 4, "mixed": 4, "tight": 2}[plan["space"]]
    middle = lambda k: (chambers[k][0] + chambers[k][2] // 2, chambers[k][1] + chambers[k][3] // 2)
    links = []
    for i, j in chambers:
        for other in ((i + 1, j), (i, j + 1)):
            if other in chambers and (other[1] != j or j != gappy or rng.random() < .75):
                links.append(((i, j), other))
    passages = []
    for one, other in links:
        (ax, ay), (bx, by) = middle(one), middle(other)
        broad = wide if one[1] == other[1] == 1 else 2
        if one[1] == other[1]:
            lo, hi = max(chambers[one][1], chambers[other][1]), min(chambers[one][1] + chambers[one][3], chambers[other][1] + chambers[other][3]) - broad
            y = even(rng.uniform(lo, max(lo, hi)))
            passages.append((ax, y, bx - ax, broad))
        else:
            lo, hi = max(chambers[one][0], chambers[other][0]), min(chambers[one][0] + chambers[one][2], chambers[other][0] + chambers[other][2]) - broad
            x = even(rng.uniform(lo, max(lo, hi)))
            passages.append((x, ay, broad, by - ay))
        fill(*passages[-1])
        x, y, w, h = passages[-1]
        s.lane([(x, y + h / 2), (x + w, y + h / 2)] if one[1] == other[1] else [(x + w / 2, y), (x + w / 2, y + h)], 2)
    s.starts = [tuple(c + .5 for c in middle((0, 1))), tuple(c + .5 for c in middle((columns - 1, 1)))]
    s.middle = tuple(c + .5 for c in middle((mid, 1)))
    s.begin(2.6)
    look = s.pick(s.place["walls"])
    for x, y, w, h in solid(open_cells, s.w, s.h):
        s.walls.append({"shape": "rect", "points": [[x, y], [x + w, y + h]], "filled": True, "look": look, "height_ft": 15})
        s.mark_rect(x, y, x + w, y + h, CLIFF)
    patches(s, 6 + s.w // 10, (1.5, 4))
    for (i, j), (x, y, w, h) in chambers.items():
        if (i, j) == (mid, 1) or (i, j) not in ((0, 1), (columns - 1, 1)) and rng.random() < .6:
            s.ground(s.pick(s.place["floors"]), area=rectangle(x + .5, y + .5, x + w - .5, y + h - .5))
    for x, y, w, h in passages:
        if rng.random() < .5:
            s.ground(s.place["path"], area=rectangle(x, y, x + w, y + h))
    s.measure()
    pools(s)
    kinds = [row["kind"] for row in plan["buildings"] for _ in range(row["count"])] or ["burial"]
    rng.shuffle(kinds)
    n = 0
    for (i, j), (x, y, w, h) in chambers.items():
        if (i, j) == (mid, 1):
            for u in (x + 1.5, x + w - 1.5):
                for v in range(int(y + 1), int(y + h), 3):
                    s.put(rng.choice(("pillar", "pillar", "fallen_column")), u, v + .5, rot=0, avoid=SOLID | CLIFF)
            if plan["centre"] != "none":
                centre(s, *s.middle, plan["centre"])
            continue
        if (i, j) in ((0, 1), (columns - 1, 1)):
            for u, v in ((x + .6, y + .6), (x + w - .6, y + .6), (x + .6, y + h - .6), (x + w - .6, y + h - .6)):
                s.put(rng.choice(("standing_torch", "pillar", "rubble", "stele")), u, v, rot=0, avoid=STANDING)
            continue
        furnish(s, x + .1, y + .1, w - .2, h - .2, kinds[n % len(kinds)], light=rng.random() < .7)
        n += 1
    if plan["water"] == "pond":
        dig(s, 2, 1.7)
    corners(s, 3)
    lamps(s, s.lanes, 7, "standing_torch", 1)
    grow(s, 1.3)


def brim(ring, x):
    """The upper and the lower edge of an outline at x."""
    ys = [y + (v - y) * (x - u) / (w - u) for (u, y), (w, v) in zip(ring, ring[1:] + ring[:1]) if u != w and min(u, w) <= x <= max(u, w)]
    return min(ys), max(ys)


def deck(s):
    """A great junk at sea; on a larger map a second ship lies alongside, joined by boarding planks."""
    rng, plan = s.rng, s.plan
    two = plan["size"] != "small" and plan["space"] != "open"
    s.ground(s.floor, area=rectangle(0, 0, s.w, s.h), terrain="WATER", bit=WATER)
    beam = (s.h - 7) / 2 if two else min(s.h - 6, s.w * .42)
    beam = min(beam, 14)
    gap = rng.uniform(1.6, 2.4)
    ships = [(s.h / 2 - beam / 2 - gap / 2, 1), (s.h / 2 + beam / 2 + gap / 2, rng.choice((-1, 1)))] if two else [(s.h / 2, 1)]
    hulls = []
    for y, way in ships:
        half, a, b = beam / 2 * rng.uniform(.9, 1), rng.uniform(1.5, 3.5), s.w - rng.uniform(1.5, 3.5)
        long = b - a
        shape = [(0, .5), (.03, .78), (.1, .9), (.3, 1), (.55, 1), (.72, .9), (.84, .7), (.93, .4), (1, 0)]
        side = [((a + t * long) if way > 0 else (b - t * long), v * half) for t, v in shape]
        ring = [(x, y - v) for x, v in side] + [(x, y + v) for x, v in side[::-1][1:]]
        hulls.append((ring, y, half, way, a, b))
        # The hull shows as a dark rim round the planks.
        s.ground("dark_wood", area=ring, bit=0)
        s.ground("deck", area=ring)
        for j in range(s.fh):
            for i in range(s.fw):
                if s.grid[j][i] & WATER and inside(ring, (i + .5) / 4, (j + .5) / 4):
                    s.grid[j][i] ^= WATER
    boards = []
    if two:
        for t in (.22, .5, .78):
            x = round(s.w * t + rng.uniform(-2, 2))   # two whole squares wide, so that a Large creature gets across
            top = min(brim(hulls[0][0], u)[1] for u in (x - 1, x + 1))
            low = max(brim(hulls[1][0], u)[0] for u in (x - 1, x + 1))
            boards.append((x, top - 1.2, low + 1.2))
    for ring, y, half, way, a, b in hulls:   # rails all round, open where planks lie
        run = []
        cut = [((x, y0), (x, y1)) for x, y0, y1 in boards]
        fine = smooth(ring, .5, closed=True)
        for p in [*fine, fine[0]]:
            if any(away(c, *p) < 1.5 for c in cut):
                if len(run) > 1:
                    rail(s, run)
                run = []
            else:
                run.append(p)
        if len(run) > 1:
            rail(s, run)
    first, last = hulls[0], hulls[-1]
    spot = lambda hull, t: ((hull[4] + t * (hull[5] - hull[4])), hull[1])
    s.starts = [spot(first, .24), spot(last, .76)] if two else [spot(first, .2), spot(first, .74)]
    s.middle = (s.w / 2, s.h / 2)
    for k, (ring, y, half, way, a, b) in enumerate(hulls):
        for off in (-.7, .7):
            s.lane([(a + 5, y + off * half), (b - 5, y + off * half)], 1.8)
    for x, y0, y1 in boards:
        planks(s, (x, y0), (x, y1), 1.9, "dark_wood", LANE)
        s.put("pier", x, (y0 + y1) / 2, rot=90, scale=1.7, avoid=0, mark=DRESS)
        s.lane([(x, y0 - 1.5), (x, y1 + 1.5)], 2.4)
    s.begin(2.6)
    s.measure()
    cabins = [row for row in plan["buildings"] for _ in range(row["count"])]
    for k, (ring, y, half, way, a, b) in enumerate(hulls):
        at = lambda t: a + t * (b - a) if way > 0 else b - t * (b - a)
        for t in (.36, .65):
            s.put("mast", int(at(t)) + .5, int(y) + .5, rot=rng.randint(-15, 15), scale=1.7, avoid=STANDING | START)
        if cabins and half > 3.4:   # the cabin stands amidships or aft, wherever nobody starts
            row = cabins[k % len(cabins)]
            w, h = rng.randint(6, 8), 5 if half < 5.2 else 6
            for t in (.5, .47, .53, .42, .6, .68):
                x, top = round(at(t) - w / 2), round(y - h / 2)
                if not any(s.has(u, v, START | SOLID | ROOM) for u in range(x, x + w + 1) for v in range(top, top + h + 1)) and all(abs(px - x - w / 2) > w / 2 - 1 or half > 4 for px, _, _ in boards):
                    house(s, x, top, w, h, "w" if at(1) < x else "e", row["kind"])   # a cabin keeps its roof, whatever befell the ship
                    break
        s.put("ship_wheel", at(.09), y, rot=90, scale=1.2, avoid=STANDING)
        s.put("capstan", at(.86), y, scale=1, avoid=STANDING | START)
        any(s.put("cargo_hatch", at(t), y, rot=0, scale=1.9, avoid=STANDING | START, mark=SOLID) for t in (.5, .3, .72, .42, .58))
        s.put("anchor", at(.91), y - .6, rot=30, avoid=STANDING | START)
        theme = ["ship"] + [t for t in plan["clutter"] if t != "ship"]
        for t in rng.sample((.14, .24, .34, .46, .58, .7, .79), 5):   # gear lies in heaps along the rail; the way down the middle stays clear
            side, table = rng.choice((-1, 1)), DATA["clutter"][rng.choice(theme)]["table"]
            v = y + side * half * .68
            s.put(rng.choice(("crate_stack", "barrel_stack")), at(t), v + side * .3, rot=rng.randint(-6, 6), avoid=STANDING | WATER | START)
            main = s.pick(table)
            s.cluster({main: 4, **{name: .25 for name in table if name != main}}, at(t) + rng.uniform(-1, 1), v, 1.5, rng.randint(3, 6), STANDING | WATER | START, square=True)
        if plan["lights"] != "none":
            for t in (.06, .4, .7):
                s.put("wooden_lantern", at(t), y + rng.choice((-1, 1)) * half * .7, avoid=SOLID | WATER)
    hazards(s, x=(hulls[-1][4] + hulls[-1][5]) / 2, y=hulls[-1][1], spread=s.w * .42)   # of two ships only one burns
    heaps(s, s.place["litter"], s.w // 5)
    for x, y in ((rng.uniform(4, s.w - 4), 1.3), (rng.uniform(4, s.w - 4), s.h - 1.3)):   # a boat in the water
        if rng.random() < .7:
            s.put("long_boat", x, y, rot=rng.randint(-14, 14), avoid=STANDING, scale=.9, mark=DRESS)


def rail(s, run):
    line = [run[0], *(p for i, p in enumerate(run[1:-1]) if i % 3 == 2), run[-1]]
    s.wall([(round(min(s.w, max(0, x)), 2), round(min(s.h, max(0, y)), 2)) for x, y in line], "ship_rail", 3)


def hall(s):
    """The inside of a great building: a nave with rows of pillars, rooms along both sides, screens across the nave."""
    rng, plan = s.rng, s.plan
    look, w, h = s.pick(s.place["walls"]), s.w, s.h
    deep = 5 if h < 28 else 6 if h < 38 else 8
    top, low, mid = deep + 1, h - deep - 1, h / 2   # the nave lies between
    s.starts = [(4.6, mid), (w - 4.6, mid)]
    s.middle = (w / 2, mid)
    reach = DATA["centres"][plan["centre"]]["reach"]
    aisle = (low - top) / 2 - 2.2
    for off in (-1, 1):
        s.lane(smooth([s.starts[0], (w * .28, mid + off * aisle * .8), (w / 2, mid + off * aisle), (w * .72, mid + off * aisle * .8), s.starts[1]]), 2.6)
    s.begin(3)
    s.measure()
    # Floors: a border, the nave, a carpet down its length.
    s.ground(s.pick(s.place["trim"]), area=rectangle(1, top, w - 1, low))
    s.ground(s.pick(s.place["court"]), area=rectangle(2, top + 1, w - 2, low - 1))
    s.ground("carpet", area=rectangle(2, mid - 1.4, w - 2, mid + 1.4))
    for a, b in (((.5, .5), (w - .5, .5)), ((.5, h - .5), (w - .5, h - .5))):
        s.wall([a, b], look, 20)
    for x in (.5, w - .5):   # the great doors at either end
        s.wall([(x, .5), (x, int(mid) - 1)], look, 20)
        s.wall([(x, int(mid) + 1), (x, h - .5)], look, 20)
        for y in (int(mid) - 1, int(mid) + 1):
            s.put("red_pillar", x + (1 if x < 1 else -1), y, rot=0, avoid=0)
    kinds = [row["kind"] for row in plan["buildings"] for _ in range(row["count"])] or ["library"]
    rng.shuffle(kinds)
    n = 0
    for y0, y1, wall, side in ((0, top, top - .5, "s"), (low, h, low + .5, "n")):
        cuts = [0]
        while w - cuts[-1] > 13:
            cuts.append(cuts[-1] + rng.randint(7, 10))
        cuts.append(w)
        for a, b in zip(cuts, cuts[1:]):
            if b < w:
                s.wall([(b + .5, y0 + .5), (b + .5, y1 - .5)], look)
            x0, x1 = a + (.5 if a else .5), b + (.5 if b < w else -.5)
            room = (x0 + .4, y0 + (.9 if y0 == 0 else .4), x1 - x0 - .8, y1 - y0 - 1.4)
            s.ground(s.pick(s.place["floors"]), area=rectangle(x0, y0 + .5, x1, y1 - .5))
            if rng.random() < .3:   # an open bay instead of a room
                for x in (x0 + 1.5, x1 - 1.5):
                    s.put("red_pillar", int(x) + .5, wall, rot=0, avoid=0)
                s.mark_rect(x0 + 2, wall - 2, x1 - 2, wall + 2, LANE)
                furnish(s, *room, kinds[n % len(kinds)], side)
            else:
                door = round((x0 + x1) / 2) + rng.choice((-1, 0, 1))
                s.wall([(x0, wall), (x1, wall)], look)
                s.objects.append({"kind": "door", "x": door, "y": int(wall), "mount_axis": "h", "mount_line": round(wall * 100), "interaction": "simple_door", "door_open": int(rng.random() < .4), "door_locked": 0, "door_jammed": 0})
                s.mark_rect(door, wall - 2.2, door + 1, wall + 2.2, LANE)
                furnish(s, *room, kinds[n % len(kinds)], side)
            n += 1
    for x in range(5, int(w / 2) + 1, 4):   # pillars in pairs, alike on both sides of the middle
        for u in {x + .5, w - x - .5}:
            for v in (top + 2.5, low - 2.5):
                s.put(s.place["pillars"], int(u) + .5, int(v) + .5, rot=0, avoid=SOLID | START)
    if plan["centre"] != "none":
        centre(s, *s.middle, plan["centre"])
    for x in (w * .32, w * .68) if w > 36 else ():   # screens part the nave into three halls
        for v0, v1 in ((top + 3.5, mid - 2.5), (mid + 2.5, low - 3.5)):
            if v1 - v0 >= 1:
                s.wall([(round(x) + .5, v0), (round(x) + .5, v1)], s.place["screen"], 10)
    hazards(s)
    row = s.place["rows"]
    for x in [t * w for t in ((.2, .26, .4, .6, .74, .8) if w > 36 else (.3, .7))]:   # what stands or lies in rows before the altar
        for v in (3.1, 4.4) if low - top > 15 else (2.6,):
            for side in (-1, 1):
                s.put(row["prop"], x, mid + side * v, rot=row.get("rot", 0), scale=row.get("scale", 1), avoid=STANDING | START)
    for x in (w * .12, w * .88, w * .4, w * .6):
        for v in (top + .8, low - .8):
            s.put(s.pick(s.place["along"]), x, v, rot=0, avoid=STANDING | START | LANE)
    if plan["lights"] != "none":
        for x in range(6, w - 4, 7):
            for v in (mid - 1.9, mid + 1.9):
                s.put(s.place["lamp"], x, v, rot=0, avoid=STANDING | START)
    heaps(s, s.place["litter"], w // 7)
    if any(row["ruined"] for row in plan["buildings"]):
        s.cluster({"rubble": 3, "fallen_column": 2, "stones": 2}, w * rng.uniform(.3, .7), top + 2, 4, 9, STANDING | START)


def fortress(s):
    """A great wall across the map with a gate and breaches: the camp of the besiegers before it, the yard behind it."""
    rng, plan = s.rng, s.plan
    w, h, mid = s.w, s.h, s.h / 2 + rng.uniform(-2, 2)
    x = w * .5 + rng.uniform(-1, 1)
    lean = rng.uniform(-2.5, 2.5)
    at = lambda y: x + lean * (y / h - .5) * 2
    s.starts = [(4.6, mid), (w - 4.6, mid)]
    s.middle = (x, mid)
    holes = [(mid, 2.1)] + [(h * t + rng.uniform(-1.5, 1.5), rng.uniform(1.9, 2.4)) for t in ((.17, .83) if plan["space"] != "tight" and h > 28 else (rng.choice((.15, .85)),))]
    for y, _ in holes:
        s.lane(smooth([s.starts[0], (x * .55, mid + (y - mid) * .8), (at(y) - 4, y), (at(y) + 4, y), (x + (w - x) * .45, mid + (y - mid) * .8), s.starts[1]]), 3)
    s.begin(3.3)
    patches(s, 6 + w * h // 300)
    yard_x = x + 2
    s.ground(s.pick(s.place["court"]), area=[(at(0) , -1), (w + 1, -1), (w + 1, h + 1), (at(h), h + 1)])
    for _ in range(4):
        s.ground(s.pick(s.place["patches"]), area=blob(rng.uniform(yard_x + 3, w), rng.uniform(0, h), rng.uniform(1.5, 3), rng.uniform(1.5, 3), rng, .35))
    moat = plan["water"] in ("river", "stream")
    if moat:
        water(s, smooth([(at(-2) - 5.5, -2), (at(h * .3) - 6 + rng.uniform(-1, 1), h * .3), (at(h * .7) - 6 + rng.uniform(-1, 1), h * .7), (at(h + 2) - 5.5, h + 2)], 1.), 1.5 if plan["water"] == "river" else .8, s.lanes)
    road(s, [(-1, mid), (2, mid), *s.lanes[0], (w - 2, mid), (w + 1, mid)], 2.4, s.place["road"])
    look, thick = s.pick(s.place["walls"]), 1.25
    edges = sorted(holes)
    y0 = -.1
    for y, half in [*edges, (h + .1, 0)]:
        y1 = y - half
        s.walls.append({"shape": "area", "points": [[round(min(w, max(0, u)), 2), round(min(h, max(0, v)), 2)] for u, v in ((at(y0) - thick, y0), (at(y0) + thick, y0), (at(y1) + thick, y1), (at(y1) - thick, y1))], "look": look, "height_ft": 20})
        s.mark_area([(at(y0) - thick, y0), (at(y0) + thick, y0), (at(y1) + thick, y1), (at(y1) - thick, y1)], CLIFF)
        y0 = y + half
    for y, half in [(mid - 3.6, 0), (mid + 3.6, 0), (1.6, 0), (h - 1.6, 0)]:   # towers by the gate and at the ends
        r = 1.9
        area = [(at(y) - r, y - r + .4), (at(y) + r, y - r + .4), (at(y) + r, y + r - .4), (at(y) - r, y + r - .4)]
        if not any(s.has(u, v, LANE) for u, v in area) and 0 < y < h:
            s.cliff([(min(w, max(0, u)), min(h, max(0, v))) for u, v in area], 30, look)
            s.put("brazier" if plan["lights"] != "none" else "banner", at(y), y, rot=0, avoid=0, mark=DRESS)
    s.put("great_gate_arch", at(mid), mid, rot=90, scale=.8, avoid=0, mark=DRESS)
    s.measure()
    for y, half in holes[1:]:   # the breaches: the wall lies there in pieces
        for _ in range(16):
            u, v = at(y) + rng.gauss(0, 2), y + rng.uniform(-half - 1.4, half + 1.4)
            s.put(rng.choice(("rubble", "stones", "rubble", "boulder_field", "wall_block")), u, v, scale=rng.uniform(.6, 1), avoid=CLIFF | SOLID | LANE if rng.random() < .5 else CLIFF | SOLID, mark=DRESS) if abs(v - y) < half - .3 or rng.random() < .6 else None
    # Before the wall: engines, ladders, stakes, craters, tents.
    west, siege = lambda lo, hi: (rng.uniform(lo, hi) * x, rng.uniform(2, h - 2)), s.place["siege"]
    if siege:
        for name in ("catapult", "catapult", "ballista"):
            spot = s.open_spot(1.7, *west(.4, .62), bits=BUSY, tries=80, spread=8)
            if spot:
                s.put(name, *spot, rot=90, scale=1.15, avoid=STANDING)
                s.cluster({"stones": 2, "crate": 1, "rope": 1, "army_crate": 1}, *spot, 2, 4)
        s.put("battering_ram", at(mid) - 4.6, mid + 1.2, rot=90, avoid=STANDING | WATER)
        for _ in range(4):
            y = rng.uniform(3, h - 3)
            s.put("siege_ladder", at(y) - 2.2, y, rot=90 + rng.randint(-12, 12), avoid=STANDING | WATER, mark=DRESS)
        for _ in range(5):
            u, v = west(.5, .85)
            for k in range(3):
                s.put("sharpened_stakes", u + rng.uniform(-.2, .2), v + k * 1.9, rot=90, avoid=BUSY | PAVED)
        for _ in range(9):
            u, v = west(.3, .95)
            s.put("crater", u, v, scale=rng.uniform(.6, 1.1), avoid=STANDING | WATER, mark=DRESS)
        for k in range(3 + h // 12):
            spot = s.open_spot(1.9, w * rng.uniform(.04, .16), rng.uniform(3, h - 3), BUSY, 60, 9)
            if spot:
                corner(s, "camp" if k % 2 else "battle", *spot, 2.2)
    # Behind it: houses along the edge of the yard, the garrison's gear.
    kinds = [row for row in plan["buildings"] for _ in range(row["count"])]
    y = 1
    for k, row in enumerate(kinds):
        hw, hh = rng.randint(7, 9), rng.randint(6, 7)
        for _ in range(60):
            u, v = rng.randint(int(x) + 6, max(int(x) + 6, w - hw - 1)), rng.choice((1, h - hh - 1)) if k < 4 else rng.randint(1, h - hh - 1)
            if not any(s.has(a, b, BUSY) for a in range(u, u + hw + 1) for b in range(v, v + hh + 1)):
                house(s, u, v, hw, hh, "s" if v < h / 2 else "n", row["kind"], ruined=row["ruined"])
                break
    for y in (h * .3, h * .7):
        s.put("ballista", at(y) + 3.4, y, rot=270, scale=1.1, avoid=BUSY)
        s.cluster({"arrows": 2, "crate": 2, "barrel": 1}, at(y) + 3.4, y, 2, 4)
    if plan["centre"] != "none":
        spot = s.open_spot(DATA["centres"][plan["centre"]]["reach"], x + (w - x) * .5, h / 2, spread=9)
        if spot:
            centre(s, *spot, plan["centre"])
    for theme in ("training", "storage", *plan["clutter"][:1]):
        spot = s.open_spot(1.6, x + (w - x) * .5, rng.uniform(4, h - 4), BUSY, spread=10)
        if spot:
            corner(s, theme, *spot, 2)
    for y in (mid - 2.6, mid + 2.6):
        for u in (at(mid) + 4, w - 7):
            s.put("banner", u, y, rot=0, avoid=STANDING | START)
    lamps(s, s.lanes[:1], 7, "brazier", 2.2)
    shores(s)
    grow(s, .8)


def camp(s):
    """A camp behind a palisade: three gates, tents in a ring round the fire, the chief's hall, watchtowers."""
    rng, plan = s.rng, s.plan
    w, h = s.w, s.h
    s.starts, s.middle = [(4.5, h / 2), (w - 4.5, h / 2)], (w / 2, h / 2)
    cx, cy = s.middle
    rx, ry = w * .5 - 7.6, h * .5 - 3.4
    third = rng.choice((-1, 1))
    gates = [(cx - rx, cy), (cx + rx, cy), (cx + rng.uniform(-3, 3), cy + third * ry)]
    reach = max(2.5, DATA["centres"][plan["centre"]]["reach"])
    for off in (-1, 1):
        s.lane(smooth([s.starts[0], gates[0], (cx - rx * .5, cy + off * reach), (cx, cy + off * (reach + .7)), (cx + rx * .5, cy + off * reach), gates[1], s.starts[1]]), 2.8)
    s.lane([gates[2], (gates[2][0], cy + third * reach)], 2.6)
    cliff = s.place.get("against") == "cliff"
    outside = third if cliff else -third
    s.lane(   # round the outside, along the side without a gate, or before the gate when a cliff shuts the other side
        smooth([s.starts[0], (cx - rx, cy + outside * (ry - 1)), (cx, cy + outside * (h / 2 - 1.8)), (cx + rx, cy + outside * (ry - 1)), s.starts[1]]), 2.6)
    s.begin()
    patches(s, 6 + w * h // 260)
    ring = [(cx + math.copysign(abs(math.cos(a)) ** .62, math.cos(a)) * rx, cy + math.copysign(abs(math.sin(a)) ** .62, math.sin(a)) * ry) for a in (math.tau * k / 28 for k in range(28))]
    s.ground(s.pick(s.place["court"]), area=ring)
    road(s, [(-1, cy), (2, cy), *s.lanes[0], (w - 2, cy), (w + 1, cy)], 2, s.place["path"])
    s.measure()
    if cliff:
        foot = [(x, cy - third * (ry - .4 + 1.6 * s.noise.at(x, 7, 5) + 3 * abs((x - cx) / w) ** 2)) for x in range(-1, w + 2)]
        out = cy - third * (h / 2 + 1)
        s.cliff([(-1, out), *foot, (w + 1, out)], 30)
        feet(s, foot, s.place["rocks"])
    broken = [p for p in ring if rng.random() < s.place.get("broken", 0)]   # where an old wall has fallen
    run = []
    fine = smooth(ring, .8, closed=True)
    start = min(range(len(fine)), key=lambda i: math.dist(fine[i], gates[0]))
    for p in [*fine[start:], *fine[:start + 1]]:
        if any(math.dist(p, gate) < 2.1 for gate in gates) or any(math.dist(p, gap) < 1.2 for gap in broken) or cliff and s.has(*p, CLIFF):
            if len(run) > 2:
                s.wall([(round(u, 2), round(v, 2)) for u, v in (*run[:-1:4], run[-1])], s.place["fence"], 10)
            run = []
        else:
            run.append(p)
    if len(run) > 2:
        s.wall([(round(u, 2), round(v, 2)) for u, v in (*run[:-1:4], run[-1])], s.place["fence"], 10)
    for k, (gx, gy) in enumerate(gates):   # each gate: a tower on one side, a torch on the other, stakes before it
        if k < 2:
            out = -1 if k == 0 else 1
            s.put("watchtower", gx - out * 1.6, gy - 3.6, rot=0, scale=1.2, avoid=0, mark=SOLID)
            s.put("standing_torch", gx + out * .6, gy + 2.6, rot=0, avoid=STANDING)
            for dy in (-4.4, 4.4):
                s.put("sharpened_stakes", gx + out * 1.6, gy + dy, rot=90, avoid=STANDING | LANE)
    if plan["centre"] != "none":
        centre(s, cx, cy, plan["centre"])
    for row in plan["buildings"]:   # the chief's hall and the stores stand against the palisade
        for _ in range(row["count"]):
            for hw, hh in ((rng.randint(7, 9), 6), (7, 5), (6, 4)):
                room = [(u, v) for u, v in plots(s, hw, hh) if all(abs((a - cx) / rx) ** 3.2 + abs((b - cy) / ry) ** 3.2 < .93 for a in (u, u + hw) for b in (v, v + hh))]
                if room:
                    break
            if room:
                u, v = max(room, key=lambda p: math.dist((p[0] + hw / 2, p[1] + hh / 2), s.middle) + rng.random() * 3)
                house(s, u, v, hw, hh, "s" if v < cy else "n", row["kind"], ruined=row["ruined"])
    within = lambda x, y: abs((x - cx) / rx) ** 3.2 + abs((y - cy) / ry) ** 3.2 < .8
    bare = [(x, y) for x in range(2, w - 1) for y in range(2, h - 1) if within(x, y)]
    for _ in range(5 + w // 9):   # tents, their backs to the palisade
        room = [p for p in bare if not s.near(*p, 1.5, BUSY)]
        if not room:
            break
        x, y = max(room, key=lambda p: ((p[0] - cx) / rx) ** 2 + ((p[1] - cy) / ry) ** 2 + rng.random() * .3)
        s.put(rng.choice(s.place["tents"]), x, y, rot=math.degrees(math.atan2((y - cy) / ry, (x - cx) / rx)) + 90, avoid=BUSY)
        s.cluster({"crate": 2, "sacks": 1, "barrel": 1, "weapon_rack": 1, "firewood": 1, "wolf_pelt": 1}, x + (cx - x) * .3, y + (cy - y) * .3, 1.6, 3)
    for theme in dict.fromkeys(["storage", "beasts" if s.place.get("cages") else "training", *plan["clutter"]]):
        for _ in range(30):
            x, y = cx + rng.uniform(-.7, .7) * rx, cy + rng.uniform(-.7, .7) * ry
            if within(x, y) and not s.near(x, y, 1.5, BUSY):
                corner(s, theme, x, y, 1.9)
                break
    if s.place.get("cages"):
        for _ in range(3):
            x, y = cx + rng.uniform(-.7, .7) * rx, cy + rng.uniform(-.7, .7) * ry
            s.put("beast_cage", x, y, rot=rng.choice((0, 90)), avoid=BUSY)
    lamps(s, s.lanes[:2], 6, "standing_torch", 1.8)
    outcrops(s, {"none": 0, "some": 2, "high": 4}[plan["cliffs"]])
    s.mark_area(ring, ROOM)   # nothing grows inside
    grow(s, 1.1)
