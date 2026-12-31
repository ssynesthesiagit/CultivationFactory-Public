"""The map while it is being made: what has been laid down, and what every quarter square is taken by."""
from __future__ import annotations

import json
import math
from pathlib import Path

from ..tabletop import GRID_LIMITS, PROPS
from .shapes import Noise, away

DATA = json.loads(Path(__file__).with_name("places.json").read_text(encoding="utf-8"))
KINDS = {}   # a place of the window: the kinds of it there are, each a place of its own
_on = lambda base, more: {**base, "say": "", **more, "usual": {**base["usual"], **more.get("usual", {})}}
for _name, _place in list(DATA["places"].items()):
    _place.setdefault("say", "")
    if "like" in _place:   # what it does not say itself is as in that other place
        _place = DATA["places"][_name] = _on(DATA["places"][_place["like"]], _place)
    for _kind, _more in _place.pop("kinds", {}).items():
        DATA["places"][_kind] = _on(_place, _more)
        KINDS.setdefault(_name, []).append(_kind)
FINE = 4   # quarter squares
LANE, SOLID, WATER, PAVED, ROOM, CLIFF, DRESS, START = (1 << i for i in range(8))
STANDING = SOLID | CLIFF | ROOM


def battlefield(place, size):
    """Keep the fighting ground its usual width. Open places continue beyond both lines."""
    w, h = size
    margin = 0
    if place["layout"] in ("wild", "rock", "isles", "ledges", "tiers", "camp", "ranks", "basin", "town", "market", "canals", "fortress") and not place.get("indoors"):
        margin = min(12, (GRID_LIMITS["width"][1] - w) // 2)
    return {"size": [w + 2 * margin, h], "margin": margin}


class Site:
    def __init__(self, plan, rng, place):
        self.plan, self.rng, self.place = plan, rng, place
        field = plan if isinstance(plan["size"], list) else battlefield(place, DATA["sizes"][plan["size"]])
        self.w, self.h = field["size"]
        self.margin = field.get("margin", 0)
        self.span = self.w - 2 * self.margin
        self.left = self.margin + 4.5
        self.right = self.w - self.left
        self.noise, self.kinds = Noise(rng), {}
        self.floor = self.pick(self.place.get("below") or self.place["ground"])   # below: the sea or the drop the land stands in
        self.under = "DROP" if self.place.get("drop") else "WATER"
        self.features, self.walls, self.objects, self.props, self.lights, self.lanes, self.materials = [], [], [], [], [], [], []
        self.unroofed, self.roofs, self.crossings, self.ponds, self.river = [], [], [], [], None
        self.fw, self.fh = self.w * FINE, self.h * FINE
        self.grid = [bytearray(self.fw) for _ in range(self.fh)]
        self.starts = [(self.left, self.h / 2), (self.right, self.h / 2)]
        self.middle = (self.w / 2, self.h / 2)

    def pick(self, choice):
        """One of a list, or of a table of weights."""
        if isinstance(choice, dict):
            return self.rng.choices(list(choice), choice.values())[0]
        return self.rng.choice(choice) if isinstance(choice, list) else choice

    # -- what is taken ----------------------------------------------------------------------------------------------
    def _spans(self, xs, j, bit, on):
        row = self.grid[j]
        for a, b in zip(xs[::2], xs[1::2]):
            for i in range(max(0, math.ceil(a * FINE - .5)), min(self.fw, math.ceil(b * FINE - .5))):
                row[i] = row[i] | bit if on else row[i] & ~bit

    def mark_area(self, area, bit, on=True):
        ys = [p[1] for p in area]
        for j in range(max(0, int(min(ys) * FINE)), min(self.fh, int(max(ys) * FINE) + 1)):
            y = (j + .5) / FINE
            self._spans(sorted(ax + (y - ay) * (bx - ax) / (by - ay) for (ax, ay), (bx, by) in zip([area[-1], *area], area) if (ay <= y) != (by <= y)), j, bit, on)

    def mark_line(self, line, width, bit):
        for a, b in zip(line, line[1:]):
            for j, i in self._box(min(a[0], b[0]) - width / 2, min(a[1], b[1]) - width / 2, max(a[0], b[0]) + width / 2, max(a[1], b[1]) + width / 2):
                if away((a, b), (i + .5) / FINE, (j + .5) / FINE) <= width / 2:
                    self.grid[j][i] |= bit

    def mark_rect(self, x0, y0, x1, y1, bit):
        for j, i in self._box(x0, y0, x1, y1):
            self.grid[j][i] |= bit

    def _box(self, x0, y0, x1, y1):
        columns = range(max(0, int(x0 * FINE + .01)), min(self.fw, math.ceil(x1 * FINE - .01)))
        return [(j, i) for j in range(max(0, int(y0 * FINE + .01)), min(self.fh, math.ceil(y1 * FINE - .01))) for i in columns]

    def has(self, x, y, bits) -> bool:
        i, j = int(x * FINE), int(y * FINE)
        return 0 <= i < self.fw and 0 <= j < self.fh and bool(self.grid[j][i] & bits)

    def near(self, x, y, reach, bits) -> bool:
        return any(self.grid[j][i] & bits for j, i in self._box(x - reach, y - reach, x + reach, y + reach)
                   if math.hypot((i + .5) / FINE - x, (j + .5) / FINE - y) <= reach)

    def _under(self, x, y, wide, high, rot):
        """The quarter squares a turned thing lies on; None where it would leave the map."""
        c, s = abs(math.cos(math.radians(rot))), abs(math.sin(math.radians(rot)))
        reach_x, reach_y = (wide * c + high * s) / 2, (wide * s + high * c) / 2
        if x - reach_x < -.3 or y - reach_y < -.3 or x + reach_x > self.w + .3 or y + reach_y > self.h + .3:
            return None
        c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        out = []
        for j, i in self._box(x - reach_x, y - reach_y, x + reach_x, y + reach_y):
            dx, dy = (i + .5) / FINE - x, (j + .5) / FINE - y
            if abs(dx * c + dy * s) <= wide / 2 and abs(dy * c - dx * s) <= high / 2:
                out.append((j, i))
        return out

    # -- laying things down -----------------------------------------------------------------------------------------
    def ground(self, floor, area=None, path=None, width=None, terrain=None, bit=0):
        keep = lambda points: [[round(max(0, min(self.w, x)), 2), round(max(0, min(self.h, y)), 2)] for x, y in points]
        row = {"floor": floor, **({"terrain": terrain} if terrain else {})}
        self.features.append({**row, "area": keep(area)} if area else {**row, "path": keep(path), "width": round(width, 2)})
        if bit:
            self.mark_area(area, bit) if area else self.mark_line(path, width, bit)

    def cliff(self, area, ft=20, look=None):
        self.walls.append({"shape": "area", "points": [[round(max(0, min(self.w, x)), 2), round(max(0, min(self.h, y)), 2)] for x, y in area], "look": look or self.place.get("rock", "rock_cliff"), "height_ft": ft})
        self.mark_area(area, CLIFF)

    def wall(self, points, look, ft=10):
        self.walls.append({"shape": "line", "points": [list(p) for p in points], "look": look, "height_ft": ft})
        self.mark_line(points, .6, SOLID)

    def put(self, name, x, y, rot=None, scale=1., avoid=STANDING, mark=None, slack=.8):
        """Stand a prop there if its place is free of `avoid`."""
        look = PROPS[name]
        rot = self.rng.randrange(360) if rot is None else round(rot) % 360
        if look.get("canopy") or look["kind"] in ("tree", "bamboo"):
            wide = high = max(.7, 2 * look["solid"] * scale) if not isinstance(look["solid"], list) else look["solid"][0]
        else:
            wide, high = look["w"] * scale * slack, look["h"] * scale * slack
            if look["sight"] == "blocks" and look["solid"]:   # a thing that blocks must hold the middle of a square
                reach = max(look["solid"] if isinstance(look["solid"], list) else [look["solid"] * 2]) * scale / 2
                u, v = int(x) + .5, int(y) + .5
                near = min(1, .95 * reach / max(.01, math.hypot(x - u, y - v)))
                x, y = u + (x - u) * near, v + (y - v) * near
        under = self._under(x, y, wide, high, rot)
        if under is None or any(self.grid[j][i] & avoid for j, i in under):
            return False
        for j, i in under:
            self.grid[j][i] |= (SOLID if look["solid"] else DRESS) if mark is None else mark
        same = [p for p in self.props if p["id"] == look["id"]]   # the look whose nearest twin is furthest away
        variant = max(range(len(look["files"])), key=lambda k: min((math.dist((p["x"], p["y"]), (x, y)) for p in same if p["variant"] == k), default=99) + self.rng.random())
        self.props.append({"id": look["id"], "x": round(min(self.w - .01, max(0, x)), 2), "y": round(min(self.h - .01, max(0, y)), 2), "rot": rot, "scale": round(scale, 2),
                           "variant": variant})
        if look["id"] in DATA["glow"]:
            self.light(x, y, *DATA["glow"][look["id"]])
        return True

    def light(self, x, y, bright, color):
        near = 7 if bright <= 5 else 3   # a row of stoves is one light, and of a field of small crystals only some shine
        if any(l["color"] == color and l["bright_ft"] >= bright and math.dist((l["x"], l["y"]), (x, y)) < near for l in self.lights):
            return
        self.lights.append({"x": int(min(self.w - 1, max(0, x))), "y": int(min(self.h - 1, max(0, y))), "bright_ft": bright, "dim_ft": bright * 2, "color": color, "name": "Light"})

    def scatter(self, table, per, gap=0., where=None, avoid=STANDING, size=(.85, 1.15), mark=None, drift=6., box=None):
        """About `per` things a square where `where(x, y)` says so, never closer together than `gap`. A kind keeps to
        its own patches rather than mixing evenly."""
        x0, y0, x1, y1 = box or (0, 0, self.w, self.h)
        names, weights, near, done = list(table), list(table.values()), {}, 0
        for _ in range(int((x1 - x0) * (y1 - y0) * per)):
            x, y = self.rng.uniform(x0, x1), self.rng.uniform(y0, y1)
            if where and self.rng.random() > where(x, y) or self.has(x, y, avoid):
                continue
            cell = int(x // (gap or 1)), int(y // (gap or 1))
            if gap and any(math.dist((x, y), other) < gap for u in (-1, 0, 1) for v in (-1, 0, 1) for other in near.get((cell[0] + u, cell[1] + v), ())):
                continue
            local = [w * (.04 + self.noise.at(x + 40 * k, y - 23 * k, drift) ** 5) for k, w in enumerate(weights)]
            if self.put(self.rng.choices(names, local)[0], x, y, scale=self.rng.uniform(*size), avoid=avoid, mark=mark):
                near.setdefault(cell, []).append((x, y))
                done += 1
        return done

    def cluster(self, table, x, y, reach, count, avoid=STANDING | LANE, size=(.85, 1.1), square=False):
        """A handful of things close together around a place."""
        done = 0
        for _ in range(count * 6):
            if done >= count:
                return
            turn, far = self.rng.random() * math.tau, reach * math.sqrt(self.rng.random())
            done += self.put(self.pick(table), x + math.cos(turn) * far, y + math.sin(turn) * far, avoid=avoid, scale=self.rng.uniform(*size),
                             rot=self.rng.choice((0, 90, 180, 270)) + self.rng.randint(-8, 8) if square else None)

    # -- ways ---------------------------------------------------------------------------------------------------------
    def lane(self, line, width=3.):
        self.lanes.append(line)
        self.mark_line(line, width, LANE)

    def begin(self, reach=3.4):
        """Keep both start areas free."""
        for x, y in self.starts:
            self.mark_line([(x, y - 1), (x, y + 1)], reach * 2, LANE | START)

    def measure(self):
        """How far every square is from the nearest way; call once the ways are drawn."""
        self.far = [[min(away(line, x + .5, y + .5) for line in self.lanes) for x in range(self.w)] for y in range(self.h)]

    def off(self, x, y) -> float:
        return self.far[min(self.h - 1, max(0, int(y)))][min(self.w - 1, max(0, int(x)))]

    def open_spot(self, reach, x=None, y=None, bits=STANDING | WATER | LANE | START, tries=300, spread=None):
        """A free place of that size, near (x, y) if given."""
        for k in range(tries):
            if x is None:
                u, v = self.rng.uniform(reach, self.w - reach), self.rng.uniform(reach, self.h - reach)
            else:
                far, turn = (spread or max(self.w, self.h) / 2) * k / tries, self.rng.random() * math.tau
                u, v = x + math.cos(turn) * far, y + math.sin(turn) * far
            if reach <= u <= self.w - reach and reach <= v <= self.h - reach and not self.near(u, v, reach, bits):
                return u, v
