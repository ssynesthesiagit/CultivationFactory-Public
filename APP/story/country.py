"""The land between the towns. Only a visit or a change gives a site a row in the world."""
from __future__ import annotations

from functools import lru_cache
from math import ceil, hypot
from random import Random
import re

from . import ages, atlas, bands, beasts, dao, mortal, powers, treasures, wilds
from .world import DAY, counted

GROUND = dict(zip("~=.fhm^sgjx", ("open water", "water's edge", "plain", "forest", "hills", "mountains", "snow", "sand", "grass", "thick forest", "beyond the border")))
TIES = ("water rights", "marriage ties", "a common shrine", "a blood feud", "a joint debt", "upkeep of the road")
SEA_TIES = ("fresh water", "marriage ties", "a common shrine", "a blood feud", "a joint debt", "patrol of the passage")
CARD = """{sight} {title} ({kind}). {meeting} {trouble}. {strange}.
{living}{rule} Local rule: {local}.
Old ties: {links}. For you alone: danger {danger}/5.{nearby}"""


@lru_cache(None)
def ground(land):
    return (mortal.REGIONS / f"{land}_ground.txt").read_text(encoding="utf-8").splitlines()


@lru_cache(None)
def size(land):
    return tuple(n * atlas.KM / atlas.scale(land) / 100 for n in mortal.region(land)["map"]["size"])


def cell(land, at):
    rows = ground(land)
    return int(at[0] * len(rows[0]) // 100), int(at[1] * len(rows) // 100)


def terrain(land, i, j):
    rows = ground(land)
    return rows[j][i] if 0 <= j < len(rows) and 0 <= i < len(rows[0]) else "x"


def km(land, a, b):
    w, h = size(land)
    return hypot((a[0] - b[0]) * w, (a[1] - b[1]) * h)


def blocks(land, kind):
    path = mortal.REGIONS / f"{land}_{kind}.md"
    if path.exists():
        for block in re.split("^## ", path.read_text(encoding="utf-8"), flags=re.M)[1:]:
            yield block.strip().splitlines()


@lru_cache(None)
def kinds(land):
    out = []
    for title, line, *body in blocks(land, "country"):
        where, many, souls, near, bad = [part.split(": ")[1] for part in line.split(" | ")]
        parts = {key.lower(): [s.strip() for s in text.split("," if key in ("Under", "Names") else ";")]
                 for key, text in (row.split(": ", 1) for row in body if row)}
        out.append(dict(kind=title, ground=where, many=int(many), souls=list(map(int, souls.split())), near=near, bad=int(bad), **parts))
    return out


@lru_cache(None)
def routes(land):
    """The ordinary roads run between neighbouring towns, on the same lines as wilds.meets."""
    towns = {name: cell(land, one["at"]) for name, one in atlas.towns(land).items()}
    line = set()
    for i, j in towns.values():
        for a, b in sorted(towns.values(), key=lambda p: hypot(p[0]-i, p[1]-j))[1:5]:
            steps = max(abs(a-i), abs(b-j))
            for n in range(steps):
                line.add((round(i + (a-i)*n/steps), round(j + (b-j)*n/steps)))
    close = {(i+x, j+y) for i, j in towns.values() for x in range(-2, 3) for y in range(-2, 3) if x*x+y*y <= 5}
    return line, close


def _habitat(land, i, j):
    soil = terrain(land, i, j)
    if soil == "=" and land != "ocean" and any(terrain(land, i+x, j+y) == "~" for x, y in ((0,1),(0,-1),(-1,0),(1,0))) and any("~" in row["ground"] for row in kinds(land)):
        return "~"
    return soil


@lru_cache(100000)
def _spots(seed, land, i, j):
    soil = terrain(land, i, j)
    if soil == "x" or soil == "~" and land != "ocean" or not kinds(land):
        return ()
    if not _choices(land, _habitat(land, i, j), False, False, False)[0]:
        return ()
    line, close = routes(land)
    weight = 1.5 if (i, j) in close else .93 if (i, j) in line else .65 if soil == "=" else .29 if soil == "~" else .018 if soil in "s^m" else .12
    dice = Random(f"{seed} {land} {i} {j}")
    rows = ground(land)
    return tuple(((i, j, k), [100 * (i + dice.uniform(.08, .92)) / len(rows[0]), 100 * (j + dice.uniform(.08, .92)) / len(rows)])
                 for k in range(sum(dice.random() < weight / 3 for _ in range(3))))


def _around(seed, land, at, radius):
    i, j = cell(land, at)
    for y in range(j-radius, j+radius+1):
        for x in range(i-radius, i+radius+1):
            for key, spot in _spots(seed, land, x, y):
                yield km(land, at, spot), key, spot


@lru_cache(None)
def _choices(land, soil, road, town, empty):
    rows = [row for row in kinds(land) if soil in row["ground"]]
    if soil == "~" and land == "ocean":
        rows = [row for row in rows if row["near"] != "coast"]
    some = [row for row in rows if (row["souls"][1] == 0) == empty] or rows
    return some, [row["many"] * (4 if row["near"] in ("road" if road else "", "town" if town else "", "river" if soil == "=" else "") else 1) for row in some]


@lru_cache(None)
def _words(seed, land):
    page = (mortal.REGIONS / f"{land}_country.md").read_text(encoding="utf-8")
    first, last = (pool.split(", ") for pool in re.search(r"^Words: (.+)$", page, re.M)[1].split(" | "))
    words = list(dict.fromkeys(a + (" " if b[0].isupper() else "") + b for a in first for b in last))
    Random(f"{seed} {land}").shuffle(words)
    return words


@lru_cache(30000)
def _pattern(seed, land, key):
    i, j, k = key
    line, close = routes(land)
    dice = Random(f"{seed} {land} {key}")
    some, weights = _choices(land, _habitat(land, i, j), (i, j) in line, (i, j) in close, dice.random() < .3)
    row = dice.choices(some, weights)[0]
    name = dice.choice(row["names"])
    pattern = name if "{word}" in name else name + " of {word}"
    return row, pattern.replace("{number}", counted(dice.randint(2, 12)).title()), name


@lru_cache(None)
def _grounds(land, pattern):
    return set("".join(row["ground"] for row in kinds(land) if pattern in row["names"]))


@lru_cache(30000)
def _title(seed, land, key):
    """Only earlier slots dealt the same word can share a title. Each subsequent round has its own second word."""
    words, rows = _words(seed, land), ground(land)
    i, j, k = key
    slot = (j * len(rows[0]) + i) * 3 + k
    turn, index = divmod(slot, len(words))
    _, pattern, template = _pattern(seed, land, key)
    possible = _grounds(land, template)
    title = pattern.format(word=words[index])
    for earlier in range(index, slot, len(words)):
        y, column = divmod(earlier, 3 * len(rows[0]))
        x, n = divmod(column, 3)
        if _habitat(land, x, y) not in possible:
            continue
        if n < len(_spots(seed, land, x, y)) and _pattern(seed, land, (x, y, n))[1] == pattern:
            return f"{title} by {words[(index + turn) % len(words)]}"
    return title


@lru_cache(20000)
def _base(seed, land, key, kind=""):
    i, j, k = key
    soil, road = terrain(land, i, j), (i, j) in routes(land)[0]
    row = _pattern(seed, land, key)[0]
    if kind:
        row = next((other for other in kinds(land) if other["kind"] == kind), row)
    dice = Random(f"{seed} {land} {key} people and work")
    realm = mortal.region(land)
    head = mortal.called(realm, dice, dice.choice("fm"))["name"]
    at = _spots(seed, land, i, j)[k][1]
    souls = dice.randint(*row["souls"])
    walks = realm["walks"]
    level = min(dice.randrange(1, 13), dice.randrange(1, 13)) if dice.random() < .18 else 0
    chief = dict(name=head, age=dice.randint(22, 82), level=level, path=dice.choices(list(walks), walks.values())[0] if level else "")
    under = dice.sample(row["under"], 1 + int(len(row["under"]) > 1 and dice.random() < .25))
    return dict(site=list(key), land=land, at=at, kind=kind or row["kind"], ground=soil, road=road, souls=souls, head=chief if souls else {},
                under=under, bad=row["bad"], **{field: dice.choice(row[field]).rstrip(".") for field in ("lives", "looks", "lacks", "rule", "strange", "trouble")})


@lru_cache(20000)
def _ties(seed, land, key):
    at = _base(seed, land, key)["at"]
    radius = 1
    while True:
        others = sorted((d, other) for d, other, _ in _around(seed, land, at, radius) if other != key)
        if len(others) >= 2 and others[1][0] < radius * 28 or radius >= max(len(ground(land)), len(ground(land)[0])):
            break
        radius *= 2
    ties = SEA_TIES if land == "ocean" else TIES
    return [{"site": list(other), "title": _title(seed, land, other), "tie": Random(f"{seed} {land} {sorted((key, other))}").choice(ties)}
            for _, other in others[:2]]


def _today(world, land):
    """Keep the moving camps, surviving crews and changed places together until the world changes."""
    if world.country.get("stamp") != (land, world.db.total_changes):
        now, crews = world.now, world.setting("crews", {})
        ruins = set(world.setting("ruins", []))
        towns = [(name, atlas.stands(one["at"], now)) for name, one in atlas.towns(land).items() if name not in ruins]
        threats = [one for one in bands.every(land).values() if one["force"] and (one["title"] not in crews or crews[one["title"]]["boss"])]
        threats += [one for one in beasts.every(world, land).values() if "friend" not in one and not beasts.dead(world, one)]
        kept = {tuple(p["data"]["site"]): p for p in world.things("kind='place' AND region=? AND json_type(data,'$.site')='array'", land)}
        from . import tangles
        seats = {tuple(key): (tangles.book(land)[title]["kinds"][seat], d["town"]) for title, d in tangles.districts(world, land).items() for seat, key in d["seats"].items()}
        districts = {}
        for row in (*threats, *wilds.every(land).values()):
            i, j = cell(land, row["at"])
            districts.setdefault((i//3, j//3), []).append(row)
        changed = world.setting(f"country {land}", {})
        world.country = dict(rules={}, changed=changed, stamp=(land, world.db.total_changes), towns=towns, districts=districts, seats=seats, kept=kept, lords=powers._turned(world, land)["lords"], cards={})
    return world.country


def base(world, land, key):
    today = _today(world, land)
    if place := today["kept"].get(key):
        return place["data"]["country"]
    kind, _ = today["seats"].get(key, ("", ""))
    return _base(world.seed, land, key, kind) | {"title": _title(world.seed, land, key)} | today["changed"].get(str(key), {})


def _one(world, land, key):
    today = _today(world, land)
    if key in today["cards"]:
        return today["cards"][key]
    seed = world.seed
    place = today["kept"].get(key)
    one = base(world, land, key).copy()
    at = one["at"]
    w, h = size(land)
    ((far, town), (next_far, other)) = sorted((hypot((at[0]-spot[0])*w, (at[1]-spot[1])*h), name) for name, spot in today["towns"])[:2]

    def rules(city):
        seat = today["lords"].get(city, city)
        if seat not in today["rules"]:
            today["rules"][seat] = powers.ruler(world, land, seat)
        return today["rules"][seat]

    if key in today["seats"]:
        town = today["seats"][key][1]
    ruler = rules(town)
    house = one.get("ruler", ruler["house"])
    border = rules(other)["house"] if next_far - far < 30 else ""
    i, j, _ = key
    close = [row for x in range(i//3-1, i//3+2) for y in range(j//3-1, j//3+2) for row in today["districts"].get((x,y), ())
             if km(land, at, row["at"]) <= (80 if "force" in row else 60)]
    wild = [row for row in close if "bad" in row]
    bad = max(1, int(far / 130) + 2 - one["road"], *(row["bad"] for row in wild))
    danger = min(5, bad + one["bad"] + one.get("beasts", 0) + len(close) - len(wild))
    if house != ruler["house"]:
        ruler = next((row for row in atlas.towns(land).values() if row["house"] == house), ruler)
    dues = ruler["how"] or mortal.region(ruler["page"])["law"]
    ties = _ties(seed, land, key)
    one.update(town=town, ruler=house, border=border if border != house else "", dues=dues, danger=danger,
               nearby=[row.get("name", row["title"]) for row in close], ties=ties)
    one["ages"] = ages.layers(seed, one)
    if "ended" in one and world.now // DAY - one["ended"] < atlas.SEASON * atlas.YEAR:
        one["aftermath"] = one["outcome"]
    if one.get("burnt") or one.get("empty"):
        one.update(looks="Burnt to the ground" if one.get("burnt") else "Nobody lives here", rule="No dues come in", trouble="The families have gone", lives="")
    for field in ("looks", "lives", "lacks", "rule", "strange", "trouble"):
        if "{" in one[field]:
            one[field] = one[field].format(house=house, town=town, foe=atlas.towns(land)[ruler["foe"][0]]["house"], age=one["ages"][0]["name"] if one["ages"] else "the old kingdom")
    if place:
        one["id"] = place["id"]
    today["cards"][key] = one
    return one


def sites(world, land, i, j):
    """All the places in a cell, from west to east by i and north to south by j."""
    return [_one(world, land, key) for key, _ in _spots(world.seed, land, i, j)]


def _within(world, land, at, km):
    return (key for d, key, _ in sorted(_around(world.seed, land, at, ceil(km / 28))) if d <= km)


def near(world, land, at, km):
    return [_one(world, land, key) for key in _within(world, land, at, km)]


def sights(world, land, at):
    """From a day's walk away we need only the view, not the history and neighbours of each site."""
    today = _today(world, land)
    for key in _within(world, land, at, atlas.FOOT):
        if key in today["kept"] or key in today["seats"] or str(key) in today["changed"]:
            yield _one(world, land, key)
        else:
            yield _base(world.seed, land, key)


def changes(world, land, i, j, k, what):
    """Only a visit needs a place. Until then keep just what has changed at these coordinates."""
    key = i, j, k
    today = _today(world, land)
    place = today["kept"].get(key)
    if isinstance(what, str):
        what = {what: True}
    if place and not what:
        return place
    if what.get("burnt") or what.get("empty"):
        what = what | dict(souls=0, head={})
    changed = today["changed"]
    if not place and what:
        changed.setdefault(str(key), {}).update(what)
        world.set(f"country {land}", changed)
        today["cards"].pop(key, None)
        today["stamp"] = (land, world.db.total_changes)
        return
    row = base(world, land, key) | what
    if not place and changed.pop(str(key), None):
        world.set(f"country {land}", changed)
    looks = row["looks"]
    about = f"{row['kind']}. {looks}." if row["souls"] else f"Nobody lives here. {'Burnt to the ground.' if row.get('burnt') else looks + '.'}"
    if not place:
        spot = world.add("place", row["title"], about, region=land)
        data = dict(site=list(key), at=row["at"], by="on foot")
    else:
        data, spot = place["data"], place["id"]
    if not place and row["souls"]:
        one = _one(world, land, key)
        data["residents"] = []
        chief = row["head"]
        dice = Random(f"{world.seed} {land} {key} people")
        for n in range(1 + int(row["souls"] >= 30) + int(row["souls"] >= 200)):
            name = chief["name"] if not n else mortal.called(mortal.region(land), dice, dice.choice("fm"))["name"]
            job = f"Has the say here, aged {chief['age']}" if not n else f"Works here, aged {dice.randint(18, 75)}"
            own = {"level": 0} if n else {"level": chief["level"], "keeps": spot}
            if own["level"]:
                own.update(path=chief["path"], dao=dice.choice(list(dao.aspects())))
            data["residents"].append(world.add("person", name, f"{job}. Lives by {one['lives']}.", region=land, place=spot, data=own))
        data["keeper"] = data["residents"][0]
        goods = treasures.draw(dice, 0, "consumable", luck=0)
        data["goods"] = treasures.lay(world, goods, data["keeper"], land)
    if not row["souls"]:
        for person in data.get("residents", []):
            if world.thing(person)["place"] == spot:
                world.change(person, place=None)
    world.change(spot, about=about, data=data | {"country": row})
    today["kept"][key] = world.thing(spot)
    today["cards"].pop(key, None)
    today["stamp"] = (land, world.db.total_changes)
    return today["kept"][key]


def here(scene):
    place = scene.world.thing(scene.world.town(scene.place["id"]))
    return _one(scene.world, scene.land["key"], tuple(place["data"]["site"])) if "site" in place["data"] else {}


def card(one, speaker=None):
    sight = one["looks"][:1].upper() + one["looks"][1:].rstrip(".") + "."
    if one["souls"]:
        who = one["head"]["name"] if speaker is None else speaker
        meeting = f"{who} speaks for the {one['souls']} people here and asks the travellers for advice." if who else f"Population {one['souls']}. Nobody comes out."
        work = "The work is done." if one.get("helped") else f"Paid work: help them get {one['lacks']}."
        living = f"They live by {one['lives']}. There is a bed here. {work} "
    else:
        meeting = "Nobody lives here." if not one.get("empty") and not one.get("burnt") else "No one answers."
        living = ""
    rule = f"The {one['ruler'].removeprefix('The ')} rule from {one['town']}."
    if one["border"]:
        rule += f" The {one['border'].removeprefix('The ')} also claim it."
    links = ", ".join(f"{tie['tie']} with {tie['title']}" for tie in one["ties"])
    nearby = " Nearby: " + ", ".join(one["nearby"]) + "." if one["nearby"] else ""
    if one.get("shut"):
        nearby += " The road is shut."
    for ware, times in one.get("price", {}).items():
        nearby += f" {ware.capitalize()} costs {times} times the old price."
    if "aftermath" in one:
        nearby += " " + one["aftermath"]
    return CARD.format(**(one | dict(sight=sight, meeting=meeting, living=living, rule=rule, local=one["rule"], links=links, nearby=nearby)))
