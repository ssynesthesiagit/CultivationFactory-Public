"""Buildings: four walls on whole squares, a door, a roof, and a room that is furnished for what it is."""
from __future__ import annotations

from ..tabletop import PROPS
from .shapes import blob, rectangle
from .site import DATA, DRESS, LANE, ROOM, SOLID

TURN = {"n": 0, "e": 90, "s": 180, "w": 270}   # the back against that wall, the front into the room
INSIDE = SOLID | LANE


def house(s, x, y, w, h, side, kind, look=None, roof=None, ruined=False):
    """A building on the squares x..x+w, y..y+h with its door on `side`. A ruin has gaps for walls and no roof."""
    rng, look, roof = s.rng, look or s.pick(s.place["walls"]), roof or s.pick(s.place["roofs"])
    x1, y1 = x + w, y + h
    s.mark_rect(x, y, x1, y1, ROOM)
    s.ground(s.pick(s.place["floors"]), area=rectangle(x + .5, y + .5, x1 - .5, y1 - .5))
    along = w if side in "ns" else h
    wide = 2 if kind == "great_hall" else 1
    at = (x if side in "ns" else y) + (along - wide) // 2 + (rng.choice((-1, 0, 1)) if along > 6 and wide == 1 else 0)
    sides = {"n": ((x + .5, y + .5), (x1 - .5, y + .5)), "s": ((x + .5, y1 - .5), (x1 - .5, y1 - .5)),
             "w": ((x + .5, y + .5), (x + .5, y1 - .5)), "e": ((x1 - .5, y + .5), (x1 - .5, y1 - .5))}
    for name, (a, b) in sides.items():
        flat = name in "ns"
        point = lambda t: (t, a[1]) if flat else (a[0], t)
        lo, hi = (a[0], b[0]) if flat else (a[1], b[1])
        if ruined:
            t = lo
            while t < hi:
                end = min(hi, t + rng.randint(2, 4))
                if end - t >= 1 and not (name == side and t < at + 1.5 and end > at - .5):
                    s.wall([point(t), point(end)], "ruined_brick", rng.choice((5, 8, 10)))
                gap = rng.randint(1, 2)
                if rng.random() < .7:
                    s.put("rubble", *point(min(hi, end + gap / 2)), scale=rng.uniform(.6, .9), avoid=0, mark=DRESS)
                t = end + gap
        elif name == side and wide == 2:
            s.wall([point(lo), point(at)], look)
            s.wall([point(at + 2), point(hi)], look)
        else:
            s.wall([a, b], look)
            if name == side:
                s.objects.append({"kind": "door", "x": at if flat else int(a[0]), "y": int(a[1]) if flat else at,
                                  "mount_axis": "h" if flat else "v", "mount_line": round((a[1] if flat else a[0]) * 100),
                                  "interaction": "simple_door", "door_open": 0, "door_locked": 0, "door_jammed": 0})
    # The way in stays free, and so does the square before the door.
    reach = 2.2
    s.mark_rect(*{"n": (at, y - 1, at + wide, y + reach), "s": (at, y1 - reach, at + wide, y1 + 1),
                  "w": (x - 1, at, x + reach, at + wide), "e": (x1 - reach, at, x1 + 1, at + wide)}[side], LANE)
    furnish(s, x + .75, y + .75, w - 1.5, h - 1.5, kind, side)
    if ruined:
        s.ground(s.pick(s.place["patches"]) if s.place["patches"] else "moss", area=blob(x + w * rng.uniform(.3, .7), y + h * rng.uniform(.3, .7), w * .35, h * .35, rng))
        for _ in range(w * h // 9):
            s.put(rng.choice(("rubble", "stones", "broken_table", "weeds", "creeper", "broken_chair")), rng.uniform(x + 1, x1 - 1), rng.uniform(y + 1, y1 - 1), scale=rng.uniform(.6, 1), avoid=SOLID, mark=DRESS)
        s.unroofed.append((x + w // 2, y + h // 2))
    elif not s.place.get("indoors"):
        s.roofs.append({"x": x + w // 2, "y": y + h // 2, "enabled": True, "style": roof, "height_ft": 15 if min(w, h) < 8 else 18})


def furnish(s, x, y, w, h, kind, door=None, light=True):
    """Fill a room by its template: things along the walls and in the corners, a table or an altar, a rug, pillars."""
    rng, room = s.rng, DATA["rooms"][kind]
    cx, cy, far = x + w / 2, y + h / 2, {"n": "s", "s": "n", "e": "w", "w": "e"}.get(door, "n")
    rug = s.pick(room["rug"])
    altar = "altar" in room and max(w, h) >= 4
    if rug:
        s.put(rug, cx, cy, rot=90 if (rug == "long_carpet" and door in ("n", "s")) else 0, scale=min(1.6, .6 * min(w, h) / PROPS[rug]["h"]) if rug != "long_carpet" else 1.1, avoid=SOLID, mark=DRESS)
    if room.get("rows") and min(w, h) >= 5:
        long, short = (w, h) if w >= h else (h, w)
        for i in range(int((long - 1.5) // 3) + 1):
            t = 1.4 + i * (long - 2.8) / max(1, int((long - 1.5) // 3))
            for side in (.2, .8):
                u, v = (x + t, y + short * side) if w >= h else (x + short * side, y + t)
                s.put(room["rows"], int(u) + .5, int(v) + .5, rot=0, scale=.8, avoid=INSIDE)

    def back(name, side, t=None, scale=1.):
        look = PROPS[name]
        wide, deep = look["w"] * scale, look["h"] * scale
        span = w if side in "ns" else h
        if wide > span - .3:
            return False
        t = rng.uniform(wide / 2, span - wide / 2) if t is None else t
        return s.put(name, *{"n": (x + t, y + deep / 2), "s": (x + t, y + h - deep / 2), "w": (x + deep / 2, y + t), "e": (x + w - deep / 2, y + t)}[side],
                     rot=TURN[side] + rng.randint(-2, 2), scale=scale, avoid=INSIDE, slack=.96)

    if altar:
        back(rng.choice(room["altar"]), far, (w if far in "ns" else h) / 2, 1.1)
    if "counter" in room and door:
        u, v = {"n": (cx, y + h * .45), "s": (cx, y + h * .55), "w": (x + w * .45, cy), "e": (x + w * .55, cy)}[door]
        s.put(rng.choice(room["counter"]), u, v, rot=0 if door in "ns" else 90, scale=1.2, avoid=INSIDE)
    across, down = max(1, round(w / 6)), max(1, round(h / 6))
    for k in range(across * down if "table" in room and min(w, h) >= 3 else 0):
        spot = (x + (k % across + .5) * w / across + rng.uniform(-.5, .5), y + (k // across + .5) * h / down + rng.uniform(-.5, .5))
        if s.put(rng.choice(room["table"]), *spot, rot=rng.choice((0, 90)), avoid=INSIDE) and "seat" in room:
            for dx, dy in rng.sample(((0, -1), (0, 1), (-1.1, 0), (1.1, 0)), 3):
                s.put(room["seat"], spot[0] + dx, spot[1] + dy, avoid=INSIDE)
    if "tables" in room:
        across, down = max(1, int(w // 2.7)), max(1, int(h // 2.7))
        for i in range(across):
            for j in range(down):
                spot = (x + (i + .5) * w / across, y + (j + .5) * h / down)
                if rng.random() < .8 and s.put(rng.choice(room["tables"]), *spot, rot=0, avoid=INSIDE) and "seat" in room:
                    for dx, dy in ((0, -.95), (0, .95)):
                        s.put(room["seat"], spot[0] + dx, spot[1] + dy, avoid=INSIDE)
    corners = [(x + .45, y + .45), (x + w - .45, y + .45), (x + .45, y + h - .45), (x + w - .45, y + h - .45)]
    for (u, v), name in zip(rng.sample(corners, 4), rng.sample(room["corner"], len(room["corner"]))):
        look = PROPS[name]
        s.put(name, min(max(u, x + look["w"] / 2), x + w - look["w"] / 2), min(max(v, y + look["h"] / 2), y + h - look["h"] / 2), rot=0, scale=.95, avoid=INSIDE)
    for name in (room["wall"] * 3)[:max(2, int((w + h) / 1.6))]:   # a large room has everything more than once
        any(back(name, rng.choice("nsew")) for _ in range(8))
    for name, count in room.get("loose", {}).items():
        for _ in range(max(1, round(count * w * h / 30))):
            s.put(name, rng.uniform(x + .5, x + w - .5), rng.uniform(y + .5, y + h - .5), scale=rng.uniform(.8, 1), avoid=INSIDE)
    if light and s.plan["lights"] != "none":
        s.light(cx, cy, 15, "#ffc27a")
