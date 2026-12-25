"""Places laid out with a measuring cord: straight walls round a square, and everything inside in rows."""
from __future__ import annotations

import math

from .shapes import rectangle, smooth
from .parts import BUSY, centre, corner, grow, lamps, outcrops, patches, road
from .rooms import house
from .site import DATA, LANE, PAVED, ROOM, SOLID, STANDING, START, WATER


def rampart(s, box, gates, look, ft=10):
    """Straight walls round a square, open at the gates (each a point on a wall and half its width)."""
    x0, y0, x1, y1 = box
    for flat, at, lo, hi in ((True, y0, x0, x1), (True, y1, x0, x1), (False, x0, y0, y1), (False, x1, y0, y1)):
        for u, half in [*sorted((g[0] if flat else g[1], g[2]) for g in gates if (g[1] if flat else g[0]) == at), (hi, 0)]:
            s.wall([(lo, at), (u - half, at)] if flat else [(at, lo), (at, u - half)], look, ft)
            lo = u + half


def ranks(s):
    """A camp as an army builds it: a square rampart with a gate in each side, two streets that cross before the
    commander's tent, tents in straight ranks along them, and a drill ground in one quarter."""
    rng, plan, w, h = s.rng, s.plan, s.w, s.h
    out = rng.choice((-1, 1))   # the side where a way leads round the rampart
    x0, x1 = 8.5, w - 8.5
    y0, y1 = (4.5, h - 1.5) if out < 0 else (1.5, h - 4.5)
    cx, cy = round(w / 2 + rng.uniform(-3, 3)) + .5, round((y0 + y1) / 2) + .5
    s.starts, s.middle = [(4.5, cy), (w - 4.5, cy)], (cx, cy)
    reach = DATA["centres"][plan["centre"]]["reach"] if plan["centre"] != "none" else 0
    far = y0 if out < 0 else y1
    for side in (-1, 1):
        s.lane(smooth([s.starts[0], (x0 + 2, cy), (cx - 3, cy + side * reach * .8), (cx, cy + side * (reach + .8)), (cx + 3, cy + side * reach * .8), (x1 - 2, cy), s.starts[1]]), 2.6)
    s.lane([(cx, y0 - 1), (cx, y1 + 1)], 2.6)
    s.lane(smooth([s.starts[0], (x0 - 1.4, far + out * .4), (x0 + 3, far + out * 2), (x1 - 3, far + out * 2), (x1 + 1.4, far + out * .4), s.starts[1]]), 2.4)
    s.begin(3.2)
    patches(s, 6 + w * h // 260)
    s.ground(s.pick(s.place["court"]), area=rectangle(x0, y0, x1, y1))
    for line in ([(-1, cy), (w + 1, cy)], [(cx, y0 - 1), (cx, y1 + 1)]):
        road(s, [(a + (line[1][0] - a) * k / 30, b + (line[1][1] - b) * k / 30) for a, b in line[:1] for k in range(31)], 2.4, s.place["path"])
    s.measure()
    gates = [(x0, cy, 1.5), (x1, cy, 1.5), (cx, far, 1.5)]
    rampart(s, (x0, y0, x1, y1), gates, s.place["fence"])
    for x in (x0, x1):   # towers on the corners, two at each gate, stakes before the wall
        for y in (y0, cy - 3, cy + 3, y1):
            s.put("watchtower", x, y, rot=0, scale=1.1, avoid=0, mark=SOLID)
        side = -1 if x == x0 else 1
        for k in range(int(y1 - y0) // 2):
            s.put("sharpened_stakes", x + side * 1.5, y0 + 1 + 2 * k, rot=90, avoid=STANDING | LANE | START)
        for side in (-1, 1):
            s.put("banner", x + (1 if x == x0 else -1) * 1.4, cy + side * 2, rot=0, avoid=STANDING | START)
    if plan["centre"] != "none":
        centre(s, cx, cy, plan["centre"])
    quarters = [(a, b) for a in (-1, 1) for b in (-1, 1)]
    drill = quarters.pop(rng.randrange(4))
    span = lambda side, at, lo, hi: (lo + .7, at - 1.9) if side < 0 else (at + 1.9, hi - .7)
    # the halls stand in the far corners, their backs to the rampart
    for row, (a, b) in zip([row for row in plan["buildings"] for _ in range(row["count"])], quarters):
        hw, hh = rng.randint(6, 7), 5
        house(s, int(x0 + 1.5 if a < 0 else x1 - .5 - hw), int(y0 + 1.5 if b < 0 else y1 - .5 - hh), hw, hh, "s" if b < 0 else "n", row["kind"], ruined=row["ruined"])
    for a, b in quarters:   # tents in ranks, all looking to the long street
        (u0, u1), (v0, v1) = span(a, cx, x0, x1), span(b, cy, y0, y1)
        name, gear = s.place["tents"][0], []
        for i in range(int((u1 - u0) // 3.5)):
            for j in range(int((v1 - v0) // 3.7)):
                x, y = (u1 - 1.7 - 3.5 * i if a < 0 else u0 + 1.7 + 3.5 * i), (v1 - 1.6 - 3.7 * j if b < 0 else v0 + 1.6 + 3.7 * j)
                chief = i + j == 0 and (a, b) == quarters[0]
                if s.put("command_tent" if chief else name, x, y, rot=0 if b < 0 else 180, scale=1.25 if chief else 1, avoid=BUSY):
                    gear.append((x + 1.75, y - b * rng.uniform(-.6, 1)))
        for x, y in gear:
            s.put(rng.choice(("crate", "barrel", "weapon_rack", "firewood", "sacks", "army_crate")), x, y, avoid=BUSY)
    (u0, u1), (v0, v1) = span(drill[0], cx, x0, x1), span(drill[1], cy, y0, y1)
    s.ground(s.place["drill"], area=rectangle(u0, v0, u1, v1))
    for i in range(int((u1 - u0) // 2.4)):   # the drill ground: posts in a row, targets at the end, racks along the street
        s.put("training_dummy", u0 + 1.2 + 2.4 * i, (v0 + v1) / 2, rot=0, avoid=BUSY)
        s.put(rng.choice(("weapon_rack", "spear_rack", "archery_target")), u0 + 1.2 + 2.4 * i, v0 + 1 if drill[1] < 0 else v1 - 1, rot=0 if drill[1] < 0 else 180, avoid=BUSY)
    s.put("war_drum", u1 - 1.2 if drill[0] < 0 else u0 + 1.2, v1 - 1.2 if drill[1] < 0 else v0 + 1.2, rot=0, avoid=BUSY)
    for theme in dict.fromkeys(["storage", *plan["clutter"]]):
        spot = s.open_spot(1.6, cx, cy, BUSY, spread=w * .3)
        if spot:
            corner(s, theme, *spot, 1.9)
    lamps(s, s.lanes[:3], 5, "standing_torch", 1.8)
    outcrops(s, {"none": 0, "some": 2, "high": 4}[plan["cliffs"]])
    s.mark_rect(x0, y0, x1, y1, ROOM)   # nothing grows inside
    grow(s, 1.1)


def khan(s):
    """An inn for caravans: one long building round a yard, a room beside a room, each with its door to the yard, a walk
    behind posts before them, wagons in a row and the well in the middle."""
    rng, plan, w, h = s.rng, s.plan, s.w, s.h
    edge, deep = 0, 5 if h < 40 else 6
    top, foot = edge + deep, h - edge - deep
    cy = h // 2 + .5
    s.starts, s.middle = [(5.5, cy), (w - 5.5, cy)], (w / 2, cy)
    reach = DATA["centres"][plan["centre"]]["reach"] if plan["centre"] != "none" else 1
    for side in (-1, 1):
        s.lane(smooth([s.starts[0], (w * .3, cy + side * (reach + .6)), (w * .5, cy + side * (reach + 1.4)), (w * .7, cy + side * (reach + .6)), s.starts[1]]), 2.6)
        s.lane([(4, (top if side < 0 else foot) - side * 1.1), (w - 4, (top if side < 0 else foot) - side * 1.1)], 1.8)
    s.lane([(0, cy), (w, cy)], 2)
    s.begin(3.2)
    patches(s, 6)
    court, trim = s.pick(s.place["court"]), s.pick(s.place["trim"])
    s.ground(trim, area=rectangle(edge, edge, w - edge, h - edge))
    s.ground(court, area=rectangle(edge + 2.2, top + 2.2, w - edge - 2.2, foot - 2.2), bit=PAVED)
    s.ground(trim, path=[(-1, cy), (w + 1, cy)], width=2.4)
    s.measure()
    look, roof = s.pick(s.place["walls"]), s.pick(s.place["roofs"])
    kinds = [row["kind"] for row in plan["buildings"] for _ in range(row["count"])] or ["store"]
    ruined = {row["kind"] for row in plan["buildings"] if row["ruined"]}
    for y, door in ((edge, "s"), (foot, "n")):   # a room beside a room; two share the wall between them
        x, wide = edge, []
        while x < w - edge - 4:
            wide.append(min(rng.choice((6, 7, 7, 8)), w - edge - x))
            if w - edge - x - wide[-1] < 5 and w - edge - x - wide[-1]:
                wide[-1] = w - edge - x
            kind = rng.choice(kinds)
            house(s, x, y, wide[-1], deep, door, kind, look, roof, kind in ruined)
            post = top + 1.9 if door == "s" else foot - 1.9
            for u in (x + .5, x + wide[-1] / 2 + (.5 if wide[-1] % 2 else 0)):
                s.put(s.place["post"], u, post, rot=0, avoid=STANDING | START)
            x += wide[-1] - 1
    for x, side in ((edge + .5, 1), (w - edge - .5, -1)):   # the short walls with their gates, stables beside them
        s.wall([(x, top - .5), (x, cy - 1.5)], look)
        s.wall([(x, cy + 1.5), (x, foot + .5)], look)
        s.put("gate_arch", x, cy, rot=90, scale=1.05, avoid=0, mark=PAVED)
        for y in (cy - 3.5, cy - 5.5, cy + 3.5, cy + 5.5):
            if top + .5 < y < foot - .5:
                s.put(rng.choice(("manger", "water_trough", "saddle_rack", "hay_bales")), x + side * 1.1, y, rot=90, avoid=STANDING)
    if plan["centre"] != "none":
        centre(s, *s.middle, plan["centre"])
    for side in (-1, 1):   # wagons in a row on one side, stalls on the other
        y = cy + side * (foot - top) * .27
        for k in range(int(w * .56 // 3.4)):
            if rng.random() < .75:
                s.put(rng.choice(("covered_wagon", "open_wagon", "covered_wagon", "cargo_bales") if side < 0 else ("cloth_stall", "fruit_stall", "spice_stall", "sacks")), w * .22 + 3.4 * k + 1.7, y, rot=(90 if side < 0 else 180) + rng.randint(-6, 6), avoid=STANDING | START)
    for x in (edge + 4, w - edge - 4):
        for y in (top + 3.2, foot - 3.2):
            s.put(s.pick(s.place["trees"]), x, y, scale=.8, avoid=STANDING | START)
    for k, theme in enumerate(plan["clutter"]):
        spot = s.open_spot(1.5, *s.middle, BUSY, spread=w * .3)
        if spot:
            corner(s, theme, *spot, 2)
    lamps(s, s.lanes[:2], 6, "stone_lantern", 1.8)
    s.unroofed += [(int(w / 2), int(cy) + 4)]
    grow(s, .5)
