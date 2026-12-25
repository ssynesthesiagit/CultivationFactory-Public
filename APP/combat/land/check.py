"""Is a finished map fit for a fight? Looks at it the way the fight will, and mends what is wrong by moving things."""
from __future__ import annotations

import heapq
import math

from ..tabletop import PROPS, _props, normalize_map, rasterize
from .site import DATA

AROUND = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))
REACH = 7     # squares around a start that count for its cover
SPOTS = 12


class Study:
    """The squares of a map: what is solid, deep, covered, and which props make it so."""

    def __init__(self, doc):
        self.doc, self.w, self.h = doc, doc["width_squares"], doc["height_squares"]
        fixed = {**doc, "walls": [w for w in doc["walls"] if not w.get("from_props")], "trees": [t for t in doc["trees"] if not t.get("from_props")]}
        self.fixed = rasterize(fixed)[0]
        self.over = self.fixed - rasterize({**fixed, "walls": [w for w in fixed["walls"] if w["height_ft"] > 4]})[0]   # one sees over a low wall
        self.deep = {tuple(c) for row in doc["terrain"] if row["type"] in ("WATER", "DROP") for c in row["cells"]}
        self.lava = {tuple(c) for row in doc["materials"] if row["material"] == "terrain:lava lake" for c in row["cells"]}
        self.deep |= self.lava
        self.slow = {tuple(c) for row in doc["terrain"] if row["type"] in ("DIFFICULT", "QI_HAZARD") for c in row["cells"]}
        self.stands, self.covers = {}, {}
        for i, prop in enumerate(doc["props"]):
            look = PROPS[prop["id"]]
            if look["solid"] and (look["kind"] in ("tree", "bamboo") or look["sight"] != "none"):
                rows = _props([prop], self.w, self.h)[1]
                solid = rasterize({**doc, "walls": [{"id": "", **row} for row in rows["walls"]], "trees": rows["trees"], "materials": [], "objects": []})[0]
                (self.stands if solid else self.covers)[i] = solid or {tuple(c) for row in rows["terrain"] for c in row["cells"]}
        self.count()

    def count(self):
        self.by = {}
        for i, cells in self.stands.items():
            for c in cells:
                self.by.setdefault(c, []).append(i)
        self.shut = self.fixed | set(self.by)
        self.high = self.shut - self.over
        self.low = {c for cells in self.covers.values() for c in cells}

    def lose(self, props):
        for i in props:
            self.stands.pop(i, None), self.covers.pop(i, None)
        self.count()

    def free(self, x, y):
        """Room for a Large creature with its corner here, on dry or shallow ground."""
        return all(0 <= u < self.w and 0 <= v < self.h and (u, v) not in self.shut and (u, v) not in self.deep for u in (x, x + 1) for v in (y, y + 1))

    def flood(self, start, big=False, wet=True):
        ok = self.free if big else lambda x, y: 0 <= x < self.w and 0 <= y < self.h and (x, y) not in self.shut and (wet or (x, y) not in self.deep)
        far, line = {start: 0}, [start]
        for c in line:
            for dx, dy in AROUND:
                n = c[0] + dx, c[1] + dy
                if n not in far and ok(*n) and (not dx or not dy or big or ok(c[0] + dx, c[1]) or ok(c[0], c[1] + dy)):
                    far[n] = far[c] + 1
                    line.append(n)
        return far

    def way(self, a, b, shun=frozenset()):
        """The cheapest way for a Large creature, through movable things if need be: (squares, what is in its way)."""
        def cost(x, y):
            total = 1 + 9 * ((x, y) in shun)
            for c in ((x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)):
                if not (0 <= c[0] < self.w and 0 <= c[1] < self.h):
                    return None
                total += 500 if c in self.fixed else 30 if c in self.deep else 4 if c in self.by else 0
            return total
        best, back, heap = {a: 0}, {}, [(0, a)]
        while heap:
            d, c = heapq.heappop(heap)
            if c == b:
                break
            if d > best[c]:
                continue
            for dx, dy in AROUND:
                n = c[0] + dx, c[1] + dy
                step = cost(*n)
                if step is not None and d + step < best.get(n, 1e9):
                    best[n], back[n] = d + step, c
                    heapq.heappush(heap, (d + step, n))
        path = [b]
        while path[-1] in back:
            path.append(back[path[-1]])
        return path, {(x + dx, y + dy) for x, y in path for dx in (0, 1) for dy in (0, 1)}

    def sees(self, a, b):
        n = max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        return not any((round(a[0] + (b[0] - a[0]) * k / n), round(a[1] + (b[1] - a[1]) * k / n)) in self.high for k in range(1, n))


def spots(study, start):
    """Up to twelve places for a side, two squares apart, near its start and joined to it."""
    x, y = round(start[0] - .5), round(start[1] - .5)
    home = min(((u, v) for u in range(study.w) for v in range(study.h) if study.free(u, v)), key=lambda c: math.dist(c, (x, y)))
    reach = study.flood(home, big=True)
    order = sorted((c for c, far in reach.items() if far < 14 and all((c[0] + dx, c[1] + dy) not in study.low | study.slow for dx in (0, 1) for dy in (0, 1))),
                   key=lambda c: (math.dist(c, home), c))
    out = []
    for c in order:
        if len(out) < SPOTS and all(max(abs(c[0] - o[0]), abs(c[1] - o[1])) >= 2 for o in out):
            out.append(c)
    return home, out


def report(study, homes, sides, rng):
    """Every rule of a fair battlefield, and by how much it is met."""
    a, b = homes
    one, room = study.way(a, b)
    hard = room & (study.shut | study.deep)
    middle = [c for c in one if math.dist(c, a) > 6 and math.dist(c, b) > 6]
    two, room2 = study.way(a, b, frozenset((x + dx, y + dy) for x, y in middle for dx in range(-2, 3) for dy in range(-2, 3)))
    hard2 = room2 & (study.shut | study.deep)
    own = {(x, y) for x, y in two if math.dist((x, y), a) > 6 and math.dist((x, y), b) > 6}
    shared = sum(1 for c in own if c in set(middle)) / max(1, len(own))
    dry = study.flood(a)
    lost = {(x, y) for x in range(study.w) for y in range(study.h)} - study.shut - study.deep - set(dry)   # the sea beyond a ship's rail is no pocket
    # cover on the side that faces the enemy counts, wherever one could duck behind it
    cover = [sum(1 for c in study.low | study.shut if math.dist(c, home) <= REACH and 0 <= c[0] < study.w and any((c[0] + dx, c[1] + dy) in dry for dx, dy in AROUND)) for home in homes]
    ground = [c for c in dry if c not in study.deep]
    seen = pairs = 0
    for _ in range(400):
        p, q = rng.choice(ground), rng.choice(ground)
        if 5 <= math.dist(p, q) <= 24:
            pairs += 1
            seen += study.sees(p, q)
    # how far each side walks, on average, to the squares halfway between them
    halfway = [c for c in dry if abs(c[0] - (a[0] + b[0]) / 2) <= 1 and c not in study.deep]
    walk = []
    for far in (dry, study.flood(b)):
        steps = [far[c] for c in halfway if c in far]
        walk.append(round(sum(steps) / max(1, len(steps))))
    return {"way": not hard, "second_way": not hard2 and shared < .35, "pockets": len(lost), "cover": cover, "seen": round(seen / max(1, pairs), 2),
            "walk": walk, "spots": [len(side) for side in sides], "_hard": hard | hard2, "_lost": lost, "_ground": ground, "_ways": room | room2}


def faults(r):
    out = []
    if not r["way"]:
        out.append("no way for a Large creature")
    if not r["second_way"]:
        out.append("no second way")
    if r["pockets"]:
        out.append("sealed pocket")
    if min(r["cover"]) < 6:
        out.append("no cover near a start")
    if not .1 <= r["seen"] <= .9:
        out.append("sight lines too open" if r["seen"] > .5 else "sight lines too blocked")
    if max(r["walk"]) > 1.45 * min(r["walk"]) + 2 or max(r["cover"]) > 4 * min(r["cover"]) + 8:
        out.append("one side is better off")
    if min(r["spots"]) < 6:
        out.append("no room for a side")
    return out


def mend(doc, starts, rng, place, rounds=6):
    """The map with its faults moved out of the way: (map, report, what is still wrong)."""
    moved = 0
    for turn in range(rounds):
        doc = normalize_map(doc)
        study = Study(doc)
        found = [spots(study, start) for start in starts]
        homes, sides = [f[0] for f in found], [f[1] for f in found]
        r = report(study, homes, sides, rng)
        wrong = faults(r)
        doc["starts"] = {"team1": [list(c) for c in sides[0]], "team2": [list(c) for c in sides[1]]}
        r = {**{k: v for k, v in r.items() if k[0] != "_"}, "moved": moved, "rounds": turn, "_": r}
        if not wrong or turn == rounds - 1:
            break
        away = {i for c in r["_"]["_hard"] for i in study.by.get(c, ())}
        ford = [c for c in r["_"]["_hard"] if c in study.deep - study.lava]
        cooled = {c for c in r["_"]["_hard"] if c in study.lava}
        for row in doc["materials"]:
            if cooled and row["material"] == "terrain:lava lake":
                row["cells"] = [c for c in row["cells"] if tuple(c) not in cooled]
        for x, y in ford:
            doc["features"].append({"floor": "stream", "terrain": "DIFFICULT", "area": [[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1]]})
        # a pocket opens where one movable thing parts it from the rest; what only rock or walls enclose becomes rock
        lost, ground = set(r["_"]["_lost"]), set(r["_"]["_ground"])
        beside = lambda cells: {(x + dx, y + dy) for x, y in cells for dx, dy in AROUND}
        while lost:
            pocket = {min(lost)}
            while more := beside(pocket) & lost - pocket:
                pocket |= more
            lost -= pocket
            doors = sorted({i for c in beside(pocket) for i in study.by.get(c, ())}, key=lambda i: not beside(study.stands[i]) & ground)
            if doors:
                away.add(doors[0])
            elif len(doc["walls"]) + len(pocket) < 380:
                look = "rock_cliff" if place["layout"] in ("rock", "wild", "tiers", "ledges") else place["walls"][0]
                doc["walls"] += [{"shape": "rect", "points": [[x, y], [x + 1, y + 1]], "filled": True, "look": look, "height_ft": 10} for x, y in sorted(pocket)]
        if "sight lines too blocked" in wrong:
            away.update(i for i in study.stands if rng.random() < .2)
        extra = []
        shut = study.shut | study.deep | r["_"]["_ways"]
        if "sight lines too open" in wrong:
            extra += [("tall", rng.choice(r["_"]["_ground"])) for _ in range(study.w * study.h // 90)]
        for k, count in enumerate(r["cover"]):
            if count < 6 or count * 4 + 8 < max(r["cover"]):
                x, y = homes[k]
                room = [(u, v) for u in range(1, study.w - 1) for v in range(1, study.h - 1) if (u, v) not in shut and 3 <= max(abs(u - x), abs(v - y)) and math.dist((u, v), (x, y)) <= REACH - 1]
                extra += [("low", c) for c in rng.sample(room, min(5, len(room)))]
        doc["props"] = [p for i, p in enumerate(doc["props"]) if i not in away]
        moved += len(away)
        walked = {tuple(c) for side in sides for c in side}
        for kind, (x, y) in extra:
            c = int(x), int(y)
            if not (1 <= x < study.w - 1 and 1 <= y < study.h - 1) or c in shut or any(max(abs(c[0] - u), abs(c[1] - v)) < 3 for u, v in ([] if kind == "low" else walked)):
                continue
            name = rng.choice(place.get("cover", {}).get(kind) or DATA["cover"][kind].get(place["layout"], DATA["cover"][kind]["wild"]))
            doc["props"].append({"id": name, "x": c[0] + .5, "y": c[1] + .5, "rot": rng.choice((0, 90, 180, 270)), "scale": 1, "variant": rng.randrange(9)})
            moved += 1
    for row in doc["materials"]:   # no ice or lava under the rocks and posts that stand in it
        if row["material"].startswith("terrain:"):
            row["cells"] = [c for c in row["cells"] if tuple(c) not in study.shut]
    r.pop("_")
    return doc, r, wrong
