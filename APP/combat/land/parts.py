"""What the layouts have in common: water, ways, small scenes, and what grows and lies about."""
from __future__ import annotations

import functools
import math
import random

from ..tabletop import PROPS
from .rooms import house
from .shapes import away, blob, inside, normals, ribbon, smooth, trace
from .site import CLIFF, DATA, DRESS, LANE, PAVED, ROOM, SOLID, STANDING, START, WATER

BUSY = STANDING | WATER | LANE | START


def patches(s, count, size=(2.5, 6)):
    for _ in range(count if s.place["patches"] else 0):
        s.ground(s.pick(s.place["patches"]), area=blob(s.rng.uniform(0, s.w), s.rng.uniform(0, s.h), s.rng.uniform(*size), s.rng.uniform(*size), s.rng, .35))


def water(s, line, half, lanes):
    """A river or stream along the line: wet bank, shallows, deep middle. Where a way crosses it there is a bridge or
    a ford, so deep water never cuts the map in two."""
    rng, n = s.rng, len(line)
    side = lambda extra, seed: [half * (.7 + .7 * s.noise.at(x + seed, y - seed, 7)) + extra for x, y in line]
    left, right = side(0, 0), side(0, 50)
    s.river = line
    grow = lambda by: ([a + by for a in left], [b + by for b in right])
    s.ground(s.place["bank"], area=ribbon(line, *grow(1.1)))
    s.ground("stream", area=ribbon(line, left, right), terrain="DIFFICULT", bit=WATER)
    fords, want = [], s.plan["crossing"]
    for lane in lanes:
        i = min(range(1, n - 1), key=lambda k: away(lane, *line[k]))
        if all(abs(i - j) > 5 for j, _ in fords):
            fords.append((i, "ford" if fords or want == "ford" else want))
    if half > 1.4:
        dry = {k for i, kind in fords if kind == "ford" for k in range(i - 2, i + 3)}
        run = []
        for k in range(n + 1):
            if k < n and k not in dry:
                run.append(k)
            elif len(run) > 2:
                pinch = [min(1, .35 + .5 * min(m if run[0] else 9, len(run) - 1 - m if run[-1] < n - 1 else 9)) for m in range(len(run))]
                s.ground("deep_water" if half > 2 else "stream", area=ribbon([line[m] for m in run], [max(.3, left[m] - .8) * p for m, p in zip(run, pinch)], [max(.3, right[m] - .8) * p for m, p in zip(run, pinch)]), terrain="WATER")
                run = []
            else:
                run = []
    for i, kind in fords:
        (x, y), (nx, ny) = line[i], normals(line)[i]
        x, y = x + nx * (left[i] - right[i]) / 2, y + ny * (left[i] - right[i]) / 2
        long, turn = left[i] + right[i] + 2, math.degrees(math.atan2(ny, nx))
        a, b = (x - nx * long / 2, y - ny * long / 2), (x + nx * long / 2, y + ny * long / 2)
        if kind == "ford":
            s.mark_line([a, b], 3, LANE)
            for _ in range(7):
                t, o = rng.uniform(-.45, .45) * long, rng.uniform(-2, 2)
                s.put(rng.choice(("stones", "mossy_stone", "pebbles")), x + nx * t - ny * o, y + ny * t + nx * o, avoid=STANDING, mark=DRESS)
        elif kind == "bridge":
            scale = max(1.1, long / PROPS["arched_bridge"]["w"])
            planks(s, a, b, 1.75 * scale, bit=LANE | PAVED)
            s.put("arched_bridge", x, y, rot=turn, scale=scale, avoid=0, mark=PAVED)
        else:
            m = .3 * long
            planks(s, a, (a[0] + nx * m, a[1] + ny * m), 1.8)
            planks(s, b, (b[0] - nx * m, b[1] - ny * m), 1.8)
            s.put("broken_pier", x, y, rot=turn, scale=long / PROPS["broken_pier"]["w"], avoid=0, mark=PAVED)
        s.crossings.append((x, y))


def lake(s, field, liquid="water", rim=.8, keep=6):
    """Fills everywhere `field` is above 0 (it falls away by about 1 a square): bank, shallows, deep middle. Lava and
    ice lie the same way; those are ground the rules know by name."""
    field = functools.cache(field)   # every rim is traced on the same grid
    outlines = trace(field, s.w, s.h)
    loops = [loop for loop, hole in outlines if not hole][:keep]
    holes = [loop for loop, hole in outlines if hole and len(loop) > 5][:3]
    outer = lambda by: [loop for loop, hole in trace(lambda x, y: field(x, y) + by, s.w, s.h) if not hole][:keep]
    if liquid != "water":
        row = DATA["hazards"][liquid]
        for loop in outer(rim):
            s.ground(row["rim"], area=loop)
        cells = [(x, y) for x in range(s.w) for y in range(s.h) if field(x + .5, y + .5) > (0 if liquid == "lava" else .5)]
        for loop in loops:
            s.ground(row["lake"], area=loop, bit=WATER if liquid == "lava" else PAVED)
        s.materials.append({"material": f"terrain:{row['lake_terrain']}", "cells": [list(c) for c in cells]})
        if "glow" in row:
            for x, y in cells[::23]:
                s.light(x, y, *row["glow"])
        return loops
    for loop in outer(rim):
        s.ground(s.place["bank"], area=loop)
    for loop in loops:
        s.ground("stream", area=loop, terrain="DIFFICULT", bit=WATER)
    for loop in outer(-1.1):
        s.ground(s.place.get("deep", "stream"), area=loop, terrain="WATER")
    for loop in holes:
        s.ground(s.floor, area=loop)
        s.mark_area(loop, WATER, on=False)
    return loops


def pond(s, x, y, rx, ry, liquid="water"):
    edge = lambda u, v: (1 - math.hypot((u - x) / rx, (v - y) / ry)) * min(rx, ry) + (s.noise.at(u, v, 3) - .5) * 1.4
    lake(s, edge, liquid, keep=1)
    s.ponds.append((x, y, max(rx, ry)))


def dig(s, rx, ry, x=None, y=None, bits=BUSY, spread=None):
    """A pond near (x, y), bank and all on free ground: this big, or as big as there is room for."""
    for k in (1, .8, .65, .5):
        spot = s.open_spot(max(rx, ry) * k + 1.2, x, y, bits, 120, spread)
        if spot:
            return pond(s, *spot, rx * k, ry * k)


def boards(s, line, width=2.3, floor=None):
    """Boards along a way wherever it leads over water."""
    run = []
    for p in [*line, None]:
        if p and s.near(*p, .8, WATER):
            run.append(p)
            continue
        if len(run) > 1 and s.place.get("hanging"):
            walkway(s, run[0], run[-1])
        elif len(run) > 1:
            s.ground(floor or s.place["bridge"], area=ribbon(run, [width / 2] * len(run), [width / 2] * len(run)), bit=PAVED)
            for (x, y), (nx, ny) in ((run[0], normals(run)[0]), (run[-1], normals(run)[-1])):
                for side in (-1, 1):
                    s.put(s.place["bridge_posts"], x + nx * side * width * .62, y + ny * side * width * .62, rot=0, avoid=STANDING)
        run = []


def heaps(s, table, count, reach=1.1, where=None):
    """Small things as they gather: a few of one kind, with one or two others, against a wall, a rock or a tree. The
    ways and the open ground between stay clear. What the file calls alone lies there by itself."""
    names = [name for name in table if name not in DATA["alone"]]
    for _ in range(count if table else 0):
        for _ in range(60):
            x, y = s.rng.uniform(.6, s.w - .6), s.rng.uniform(.6, s.h - .6)
            if not s.near(x, y, .9, BUSY | DRESS) and s.near(x, y, 1.9, STANDING) and (not where or where(x, y)):
                break
        else:
            continue
        main = s.pick(table)
        heap, few = ({main: 1}, 1) if main in DATA["alone"] else ({main: 5, s.rng.choice(names): 1, s.rng.choice(names): 1}, s.rng.randint(2, 5))
        s.cluster(heap, x, y, reach, few, STANDING | WATER | LANE | DRESS, (.65, 1))


def planks(s, a, b, width, floor="deck", bit=PAVED):
    """A straight piece of boards from a to b; whatever lies beneath no longer matters to feet."""
    long = math.dist(a, b)
    x, y = -(b[1] - a[1]) / long * width / 2, (b[0] - a[0]) / long * width / 2
    s.ground(floor, area=[(a[0] + x, a[1] + y), (b[0] + x, b[1] + y), (b[0] - x, b[1] - y), (a[0] - x, a[1] - y)], bit=bit)


def walkway(s, a, b):
    """Boards on ropes from a to b, hanging over the drop."""
    long = math.dist(a, b)
    planks(s, a, b, 2.2, s.floor, LANE | PAVED)   # beneath the ropes the drop shows
    wide = 2.3 / PROPS["rope_bridge"]["h"]
    n = max(1, round(long / PROPS["rope_bridge"]["w"] / wide))
    for i in range(n):
        t = (i + .5) / n
        s.put("rope_bridge", a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, rot=math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])), scale=max(wide, long / n / PROPS["rope_bridge"]["w"] * 1.02), avoid=0, mark=PAVED)


def road(s, line, width, floor, bit=PAVED):
    """A paved or trodden way; it stops at the water and goes on behind it."""
    run = []
    for p in [*line, None]:
        if p and not s.has(*p, WATER):
            run.append(p)
            continue
        if len(run) > 1:
            s.ground(floor, path=run, width=width, bit=bit)
        run = []


def centre(s, x, y, kind):
    """What stands in the middle of the place."""
    row = DATA["centres"][kind]
    for name, dx, dy, scale, *turn in row["pieces"]:
        solid = PROPS[name]["solid"]
        s.put(name, x + dx, y + dy, rot=turn[0] if turn else 0, scale=scale, avoid=0, mark=SOLID if solid else DRESS)
    if kind not in ("arch", "platform", "none"):
        s.mark_line([(x - .1, y), (x + .1, y)], row["reach"] * 1.2, SOLID)
    name, count, reach = row["ring"]
    turn = math.pi / 4 if count == 4 else s.rng.random() * 6 if count != 2 else 0
    for i in range(count):
        a = turn + math.tau * i / count
        facing = (round(math.degrees(a)) + 90) % 360 if count > 2 and PROPS[name]["w"] > 1.4 * PROPS[name]["h"] else 0
        s.put(name, x + math.cos(a) * reach, y + math.sin(a) * reach, rot=facing, avoid=STANDING)


def corner(s, theme, x, y, reach=2.6):
    """A little scene: one or two big things, a heart, small things around."""
    row = DATA["clutter"][theme]
    if "heart" in row:
        s.put(row["heart"], x, y, avoid=BUSY)
    s.cluster({name: 1 for name in row["big"]}, x, y, reach, s.rng.randint(1, 2), BUSY | PAVED | DRESS, (.95, 1.05), square=theme in ("market", "food", "storage", "training", "ship"))
    s.cluster(row["table"], x, y, reach + .6, s.rng.randint(5, 9), STANDING | WATER | DRESS)


def corners(s, count):
    """The plan's little scenes, beside the ways."""
    for k in range(count if s.plan["clutter"] else 0):
        spot = s.open_spot(1.7, bits=STANDING | WATER | LANE | START | PAVED | DRESS, tries=120)   # DRESS: not on the crops
        if spot:
            corner(s, s.plan["clutter"][k % len(s.plan["clutter"])], *spot)


def ways(s, count, reach=0., width=None):
    """The ways between both sides: one near the middle, the others swinging wide above and below."""
    (ax, ay), (bx, by) = s.starts
    mx, my = s.middle
    width = width or {"open": 4.2, "mixed": 3.2, "tight": 2.7}[s.plan["space"]]
    wide = s.h * .33
    offs = [0 if not reach else s.rng.choice((-1, 1)) * (reach + width / 2)] + [side * s.rng.uniform(.8, 1.05) * wide for side in s.rng.sample((-1, 1), 2)]
    for off in offs[:count]:
        y = max(3, min(s.h - 3, my + off))
        bend = lambda: s.rng.uniform(-1.6, 1.6)
        pts = [(ax, ay), (ax + (mx - ax) * .5, ay + (y - ay) * .7 + bend()), (mx + bend(), y), (bx - (bx - mx) * .5, by + (y - by) * .7 + bend()), (bx, by)]
        s.lane(smooth(pts), width)


def tracks(s):
    """Prints and wheel ruts that follow the ways."""
    for line in s.lanes:
        for a, b in zip(line[::3], line[3::3]):
            for name, share in s.place.get("tracks", {}).items():
                if s.rng.random() < share * .1:
                    s.put(name, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, rot=math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) + 90, avoid=STANDING | WATER | PAVED, mark=0)


def grow(s, share=1., box=None):
    """Trees in groves, rocks in groups, undergrowth in and around the groves, small things in heaps."""
    hazards(s)
    tracks(s)
    place, plan, noise = s.place, s.plan, s.noise
    thick = {"bare": .25, "some": 1, "thick": 1.7}[plan["growth"]] * place["growth"] * share
    ramp = lambda v: max(0., min(1., v))
    grove = lambda x, y: ramp((noise.at(x, y, 8) - .5 + .13 * min(2.5, thick)) * 5)
    if place["trees"] and thick:
        s.scatter(place["trees"], .5 * min(1.6, thick), place["tree_gap"] * (1 if thick > .8 else 1.25), lambda x, y: grove(x, y) * ramp((s.off(x, y) - 1.5) / 2.5),
                  STANDING | WATER | LANE | PAVED | START, tuple(place["tree_scale"]), box=box)
    for _ in range(round(s.w * s.h * .011 * share) if place["rocks"] else 0):   # one big rock with its broken pieces around it
        spot = s.open_spot(.9, bits=BUSY | PAVED | DRESS, tries=40)
        if spot and s.rng.random() < ramp((s.off(*spot) - 1) / 2.5):
            s.cluster(place["rocks"], *spot, 1.5, s.rng.choice((1, 2, 3, 3, 4)), BUSY | PAVED | DRESS, (.65, 1.25))
    if place["under"]:
        s.scatter(place["under"], 1.1 * min(1.5, .4 + thick) * share, .75, lambda x, y: ramp(grove(x, y) * .7 + (noise.at(x, y + 70, 4) - .56) * 3.2) * ramp(.03 + s.off(x, y) / 3.5),
                  STANDING | WATER | PAVED, (.6, 1.05), DRESS, 4, box=box)
    heaps(s, place["litter"], round(s.w * s.h / 70 * share))


def shores(s, boats=.05):
    """Reeds, stones and lotus along the water's edge; what floats on the water, that thick."""
    edge = lambda x, y: s.near(x, y, .8, WATER) if not s.has(x, y, WATER) else s.has(x, y, WATER) and not s.near(x, y, .4, LANE) and sum(s.has(x + dx, y + dy, WATER) for dx, dy in ((.9, 0), (-.9, 0), (0, .9), (0, -.9))) < 4
    if s.place["banks"]:
        s.scatter(s.place["banks"], 2, .6, lambda x, y: edge(x, y) and min(1, max(0, (s.noise.at(x - 30, y, 4) - .47) * 7)), STANDING | LANE | PAVED, (.6, 1.05), DRESS, 5)
    for x, y, r in s.ponds:
        s.cluster({"lotus": 2, "lily_pads": 2, "great_lily_pads": 1}, x, y, r * .75, int(r * 2.5), STANDING | LANE, (.6, 1))
    if s.place.get("afloat"):
        s.scatter(s.place["afloat"], boats, 3.6, lambda x, y: s.has(x, y, WATER) and not s.near(x, y, 1.4, LANE | SOLID | PAVED), STANDING | LANE, (.8, 1.1), DRESS)


def feet(s, area, table, every=1.1):
    """Boulders and scree along the foot of a cliff."""
    edge = smooth(area, every, closed=True)
    for x, y in edge:
        if s.rng.random() < (s.noise.at(x, y + 40, 5) - .38) * 4 and .3 < x < s.w - .3 and .3 < y < s.h - .3:
            off = s.rng.uniform(.1, 1.2)
            a = s.rng.random() * math.tau
            s.put(s.pick(table), x + math.cos(a) * off, y + math.sin(a) * off, scale=s.rng.uniform(.6, 1.15), avoid=CLIFF | SOLID | ROOM | LANE | WATER)


def lamps(s, lines, every=6., name="stone_lantern", side=1.9):
    """Lights along the ways."""
    if s.plan["lights"] == "none":
        return
    every = every * (1.7 if s.plan["lights"] == "few" else 1)
    for line in lines:
        gone = every / 2
        for (a, b), (nx, ny) in zip(zip(line, line[1:]), normals(line)):
            gone += math.dist(a, b)
            if gone > every:
                turn = s.rng.choice((-1, 1))
                if s.put(name, a[0] + nx * side * turn, a[1] + ny * side * turn, rot=0, avoid=STANDING | WATER | START):
                    gone = 0


def hazards(s, **near):
    """The plan's dangerous ground: a few patches beside the ways, never across them; what lies in ruins burns first.
    near: x, y, spread, where on the map they keep to."""
    if s.plan["hazard"] == "none":
        return
    row = DATA["hazards"][s.plan["hazard"]]
    ruins = [(x + .5, y + .5) for x, y in s.unroofed if "glow" in row]
    for _ in range(2 + s.w * s.h // 700 + len(ruins)):
        for r in (s.rng.uniform(1.6, 2.6), 1.2):
            if ruins:
                spot = ruins.pop()
                break
            spot = s.open_spot(r, **near)
            if spot:
                break
        else:
            continue
        area = blob(*spot, r, r * s.rng.uniform(.7, 1), s.rng, .25, 8)
        s.ground(row["floor"], area=area, bit=PAVED)
        s.cluster(row["pieces"], *spot, r * .7, s.rng.randint(2, 4), STANDING | WATER, (.6, .9))
        if "glow" in row:
            s.light(*spot, *row["glow"])
        s.materials.append({"material": f"terrain:{row['terrain']}", "cells": [[x, y] for x in range(s.w) for y in range(s.h) if inside(area, x + .5, y + .5)]})


def outcrops(s, count):
    """Lone crags with boulders at their feet."""
    for _ in range(count):
        r = s.rng.uniform(1.7, 3)
        spot = s.open_spot(r + .6)
        if spot:
            area = blob(*spot, r, r * s.rng.uniform(.6, .9), s.rng, .22, 8)
            s.cliff(area, s.rng.choice((10, 15, 20)))
            feet(s, area, s.place["rocks"])


def plots(s, w, h, bits=BUSY):
    """Every place where a building of this size finds free ground."""
    free = [[not s.has(x, y, bits) for x in range(s.w + 1)] for y in range(s.h + 1)]
    wide = [[all(row[x:x + w + 1]) for x in range(1, s.w - w)] for row in free]
    return [(x + 1, y) for y in range(1, s.h - h) for x in range(s.w - w - 1) if all(wide[v][x] for v in range(y, y + h + 1))]


def huts(s, yards=False):
    """The plan's buildings beside the ways, each with its door towards the nearest one."""
    rng = s.rng
    for row in s.plan["buildings"]:
        for _ in range(row["count"]):
            for w, h in ((rng.randint(6, 9), rng.randint(6, 8)), (6, 6), (5, 5)):
                best = None
                for x, y in plots(s, w, h, BUSY | PAVED | DRESS):
                    doors = {"n": (x + w / 2, y - 1), "s": (x + w / 2, y + h + 1), "w": (x - 1, y + h / 2), "e": (x + w + 1, y + h / 2)}
                    side = min(doors, key=lambda k: s.off(*doors[k]))
                    far = s.off(*doors[side])
                    if far < 7 and (best is None or far + rng.random() * 4 < best[0]):
                        best = far, x, y, side, doors[side]
                if best:
                    break
            else:
                continue
            _, x, y, side, door = best
            (ax, ay), (bx, by) = door, min((p for line in s.lanes for p in line), key=lambda p: math.dist(p, door))
            road(s, [(ax + (bx - ax) * i / 12, ay + (by - ay) * i / 12) for i in range(13)], 1.2, s.place["path"], 0)
            house(s, x, y, w, h, side, row["kind"], ruined=row["ruined"])
            if yards and side in "ns":
                yard(s, x, y if side == "s" else y + h, w, -1 if side == "s" else 1)
                wares(s, x, y + h if side == "s" else y, w, 1 if side == "s" else -1, row["kind"])


def yard(s, x, y, w, out):
    """The patch behind a house: a kitchen garden, washing, hens, wood, or nothing much."""
    rng = s.rng
    if rng.random() < .75:
        for dx in range(1, w, 2):
            s.put(s.place["hedge"], x + dx, y + out * 2.6, rot=0, avoid=BUSY, mark=DRESS)
    for name in rng.sample(("vegetable_rows", "washing_line", "chicken_coop", "firewood", "water_vat", "herb_bed", "hay_bales", "wheelbarrow", "beehives", "crate_stack", "washtub", "log_pile", "planter", "cart", "pumpkins", "drying_mats", "manger", "plough", "gourd_trellis", "plank_stack", "cut_bamboo", "brick_stack"), 4):
        for _ in range(4):
            if s.put(name, rng.uniform(x + 1, x + w - 1), y + out * rng.uniform(.8, 1.9), rot=rng.choice((0, 180)) + rng.randint(-8, 8), scale=.9, avoid=BUSY | DRESS):
                break


def wares(s, x, front, w, out, kind):
    """What a house puts out before its door."""
    table = DATA["rooms"][kind].get("front", {"potted_plant": 2, "basket": 2, "bench": 1})
    for _ in range(s.rng.randint(3, 6)):
        s.put(s.pick(table), s.rng.uniform(x + .5, x + w - .5), front + out * s.rng.uniform(.45, .9), rot=s.rng.choice((0, 0, 90)) + s.rng.randint(-10, 10), avoid=BUSY)


def fields(s, kinds, count):
    """Rows of crops, paddies under water, or rows of graves, laid straight and fenced or banked."""
    rng = s.rng
    for k in range(count):
        row = DATA["fields"][kinds[k % len(kinds)]]
        for w, h in ((rng.randint(*row["wide"]), rng.randint(*row["high"])), (row["wide"][0], row["high"][0])):
            spots = plots(s, w, h, BUSY | PAVED | DRESS)
            if spots:
                break
        else:
            continue
        x, y = rng.choice(spots)
        s.mark_rect(x, y, x + w, y + h, DRESS | WATER if row.get("wet") else DRESS)
        edge = lambda by: [(x - by, y - by), (x + w + by, y - by), (x + w + by, y + h + by), (x - by, y + h + by)]
        s.ground(row["rim"], area=edge(.5))
        beds = [(x, y, w, h)] if not row.get("beds") else [(x + i * w / 2, y, w / 2 - .6 * (i == 0), h) for i in (0, 1)]
        for bx, by, bw, bh in beds:
            s.ground(row["floor"], area=[(bx, by), (bx + bw, by), (bx + bw, by + bh), (bx, by + bh)], **({"terrain": "DIFFICULT"} if row.get("wet") else {}))
            dx, dy = row["step"]
            for i in range(int((bw - .4) / dx)):
                for j in range(int((bh - .4) / dy)):
                    if rng.random() < row.get("full", .93):
                        s.put(s.pick(row["plants"]), bx + .3 + (i + .5) * dx, by + .3 + (j + .5) * dy, rot=rng.randint(-4, 4) if row.get("straight") else None, scale=row["scale"] * rng.uniform(.9, 1.08), avoid=STANDING, mark=DRESS)
        if row.get("fence"):
            for v in (y - .4, y + h + .4):
                for u in range(x + 1, x + w, 2):
                    if rng.random() < .85:
                        s.put(row["fence"], u, v, rot=0, avoid=STANDING | LANE, mark=DRESS)
        if "extra" in row:
            s.put(s.pick(row["extra"]), x + w * rng.uniform(.3, .7), y + h * rng.uniform(.3, .7), rot=0, avoid=STANDING)


def solid(open_cells, width, height):
    """All squares that are not open, as few rectangles."""
    left, out = {(x, y) for x in range(width) for y in range(height)} - open_cells, []
    while left:
        x, y = min(left, key=lambda c: (c[1], c[0]))
        w = 1
        while (x + w, y) in left:
            w += 1
        h = 1
        while all((u, y + h) in left for u in range(x, x + w)):
            h += 1
        left -= {(u, v) for u in range(x, x + w) for v in range(y, y + h)}
        out.append((x, y, w, h))
    return out
