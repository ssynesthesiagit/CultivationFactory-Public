"""Where everything in a land lies, how many days away it is, and who knows of it.

The far places stand in ``regions/*_roads.md`` (roads.py), the cities in ``*_cities.md`` (crossing.py) and the schools in ``*_halls.md``
(halls.py), each with its spot on the land's painted map in percent, from the left and from the top. A town that lives by a sect or a
clan stands on the page of that house (houses.py), and is a city to everybody who does not belong there. How many days away one is follows
from that, from where the character is, and from how they go: on foot, or with fresh horses and boats for whoever pays for them. The painted map has to be earned: it is a treasure that somebody sells, or that still lies
where its owner has died. Whoever has none knows of what they have heard, and of what lies around the corner. What is in ``*_hidden.md``
(hidden.py) is on no map, and has its spot from where somebody stumbled on it. On the Steppe the towns are camps: such a one has two spots,
its winter grounds and its summer grounds, and goes round between them once a year.
"""
from __future__ import annotations

from functools import lru_cache
from math import ceil, cos, dist, pi, sin
from random import Random
import re

from . import houses, jungle, lanes, mortal
from .world import DAY, listed, tale

KM, ROAD = 8.05, 1.3  # so many kilometres is a pixel of the painting of all Tianxia, by the bar of miles on it, and so much longer than the line is the road
FOOT, RIDE = 27, 97  # kilometres in a day: fifty li on foot, or six posts of thirty li with fresh horses, and as much by barge and ship
FARE = 20  # copper cash for a day of riding
TIANXIA = [1444, 1076]  # the size of that painting
WILD = (130, 230)  # kilometres from a town to where a plant grows that people go out for
SEASON, YEAR, COLDEST = 15, 24, 21  # days in a season, seasons in a year, and the one in which the camps lie on their winter grounds
WIDE = .18  # so far beside the straight line a camp goes out in spring, and on the other side of it home in autumn, as a share of that line
NEAR = 4  # days of riding: that far around everybody knows the names
OUTSIDE = "Before the Gate of "  # and then the name of the city: a place of its own, outside the wall
WALKS, CARAVAN, ACROSS = ", on foot", ", with a caravan", ", straight through the wild"
# What stands behind the title, how one says it, days, fare, danger and the chance of a hidden place.
WAYS = {
    ACROSS: ("Straight through the wild", r"off (the )?road|across country|cross.country|through the wilds?|cut straight", lambda far: days(far / ROAD, FOOT), 0, 4, 7),
    CARAVAN: ("With a caravan", r"caravan", lambda far: ceil(days(far) * 5 / 4), 1.5, .25, 1),
    WALKS: ("On foot", r"walk\w*|hik\w*|trek\w*|trudg\w*|(on|by) foot", lambda far: days(far, FOOT), 0, 1, 1),
    "": ("Riding", r"ride|riding", lambda far: days(far), 1, 1, 1)}
RIVERS = {WALKS: WAYS[WALKS], "": ("On foot and by dugout", r"dugout|canoe|paddle", lambda far: days(far, 48) + bool(far), 0, 1, 1)}
CAMEL, TRAIN = 64, 42
DUNES = {
    CARAVAN: ("With a caravan", r"caravan|train", lambda far: days(far, TRAIN), 1.5, .25, 1),
    WALKS: WAYS[WALKS],
    "": ("By camel", r"camel|ride|riding", lambda far: days(far, CAMEL), 1, 1, 1)}
BOAT, CONVOY, OPEN = ", in our own boat", ", in convoy", ", over open water"
SEA = {
    OPEN: ("Over open water", r"open (water|sea)|off (the )?sea road|straight across", lambda far: days(far / ROAD, 48), 0, 4, 7),
    CONVOY: ("In convoy", r"convoy|escort", lambda far: days(far, 72), 2, .2, 1),
    BOAT: ("In your own boat", r"(my|our|own|small|the) (little )?boat|row|at the oar|by (the )?verse", lambda far: days(far, 48), 0, 1, 1),
    "": ("Aboard a ship", r"ship|sail|passage", lambda far: days(far), 1, 1, 1)}
CAMP = "{town} is a camp, with everything that is in it. Every fifteen days it strikes its tents at dawn, and within a few days it stands on fresh ground with everybody beside the same neighbour as before; {last}. It has come to its {quarter} grounds now. {text}"
DRIFT = "{town} floats. It follows the same circuit each year. It shifts moorings every fifteen days and {last}. {text}"
RULES = "It is ruled by the {house}, {kind}, and at their head stands {head}, {rung}. {how}"


@lru_cache(maxsize=None)
def read(region: str, kind: str) -> dict[str, dict]:
    """The roads, cities and places on no map of a land."""
    file = mortal.REGIONS / f"{region}_{kind}.md"
    if kind in ("deep", "springs") and not file.exists():
        return {}
    places = _read(file.read_text(encoding="utf-8"))
    if region == "jungle" and kind == "cities":
        for title, place in places.items():
            place["wanders"] = title in jungle.grounds()
    return places


def _read(text: str) -> dict[str, dict]:
    out = {}
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        head, *rooms = re.split(r"^### ", block, flags=re.M)
        title, way, keeper, about, *more = head.splitlines()
        level, *spot, by = way.split(" | ")
        notes = dict(line.split(": ", 1) for line in more if line and not line.startswith("- "))
        one = {"title": title, "level": int(level), "by": by, "keeper": keeper, "about": about, "lines": [line[2:] for line in more if line.startswith("- ")], "gate": notes.get("Gate", ""), "grounds": notes.get("Grounds", "")}
        out[title] = one | ({"at": [*map(float, spot[0].split())]} if spot else {"teaches": notes["Left there"]})
        if "Breath" in notes:
            out[title].update(breath=notes["Breath"].split(" | "), peace=notes["Peace"], grows=notes["Grows"], found=notes["Found"])
        if rooms:
            out[title].update(whose=notes["Who"], rule=notes["Rule"], fight=notes.get("Fight"), sign=notes.get("Sign"), rooms=[])
            for room in rooms:
                name, *rows = room.strip().splitlines()
                out[title]["rooms"].append({"title": name} | {key.lower(): value for key, value in (row.split(": ", 1) for row in rows if row)})
    return out


def stands(at: list, now: int) -> list:
    """Where on the map a place is on this day: a camp goes out to its summer grounds by one way, and back to its winter grounds by another."""
    if len(at) == 2:
        return at
    left, top, across, down = *at[:2], at[2] - at[0], at[3] - at[1]
    turn = 2 * pi * (now // DAY // SEASON - COLDEST) / YEAR
    out, side = (1 - cos(turn)) / 2, WIDE * sin(turn)
    return [round(left + out * across + side * down, 1), round(top + out * down - side * across, 1)]


@lru_cache(maxsize=None)
def seats(key: str) -> dict[str, dict]:
    """The towns of a land that live by a house, its home town before all the others."""
    land = mortal.region(key)
    sheet, out = land["map"], {}
    about, clerk = (next(row for row in land[kind] if row["name"] == name) for kind, name in (("places", sheet["town"]), ("people", land["standing"]["sectless"]["clerk"])))
    home = {"title": sheet["town"], "level": 1, "by": sheet["by"], "keeper": f"{clerk['name']} | {clerk['about']} | {clerk['hidden']}", "about": about["about"], "lines": land["corners"][:3], "gate": "", "grounds": sheet.get("grounds", ""), "at": sheet["home"]}
    for house, town in ((land, home),
                        *((mortal.region(each), *_read(houses.seat(each)).values()) for each in houses.every(key))):
        if key == "jungle":
            town["wanders"] = True
        out[town["title"]] = town | {key: house[key] for key in ("house", "sect", "order", "size", "known")}
    return out


@lru_cache(maxsize=None)
def towns(region: str) -> dict[str, dict]:
    """Who has the say in every town, what people live by there, who its criminals are, and with whom it is on good and on bad terms (powers.py)."""
    places, out = read(region, "cities") | seats(region), {}
    for title, rows in re.findall(r"^## (.+)\n((?:.+\n?)+)", (mortal.REGIONS / f"{region}_powers.md").read_text(encoding="utf-8"), re.M):
        said, spot = dict(row.split(": ", 1) for row in rows.splitlines()), places[title]
        if "house" in spot:
            head = houses.head(spot["house"])
            rule = {"house": spot["sect"], "kind": f"a {spot['size']} {spot['order']}", "head": f"{head['name']}, {head['title'][0].lower()}{head['title'][1:]}", "level": head["level"], "how": "", "wants": "", "page": spot["house"]}
        else:
            house, kind, head, level, how = said["Rule"].split(" | ")
            rule = {"house": house.removeprefix("The "), "kind": kind[0].lower() + kind[1:], "head": head, "level": int(level), "how": how, "wants": said["Wants"], "page": ""}
        under, crimes, behind = said["Under"].split(" | ")
        out[title] = rule | {"title": title, "at": spot["at"], "wanders": spot.get("wanders", False), "lives": said["Lives"], "under": under.removeprefix("The "), "crimes": crimes, "behind": behind, "office": said.get("Office", "").split(" | "), **{kind.lower(): said[kind].split(" | ") for kind in ("Friend", "Foe")}}
    return out


@lru_cache(maxsize=None)
def cities(house: str) -> dict[str, dict]:
    """Every town of a land but the one at the foot of this house."""
    land = house.partition("/")[0]
    return {title: town for title, town in (read(land, "cities") | seats(land)).items() if town.get("house") != house}


@lru_cache(maxsize=None)
def plants(region: str) -> dict[str, dict]:
    """The plants of a land that hold qi (herbs.py), each by the name of the ground that it grows on."""
    text, towns, out = (mortal.REGIONS / f"{region}_plants.md").read_text(encoding="utf-8"), read(region, "cities") | seats(region), {}
    for name, level, town, gift, about, takes, gives in re.findall(r"^## (.+)\n(\d+) \| (.+) \| (\w+)\n(.+)\n(.+)\n(.+)", text, re.M):
        title = f"Where {name} Grows"
        out[title] = {"title": title, "plant": name, "level": int(level), "town": town, "gift": gift, "by": towns[town]["by"], "at": beside(region, towns[town]["at"], Random(name), WILD), "about": about, "takes": takes, "gives": gives}
    return out


def beside(region: str, at: list, dice, span: tuple[int, int], out: bool = False, away: bool = False) -> list:
    """A spot so many kilometres outside a town, on the way to one of the next towns, where there is sure to be land, or ``out`` along the coast."""
    size = mortal.region(region)["map"]["size"]
    far = lambda other: way(region, other, at)
    other = dice.choice(sorted((one["at"] for one in read(region, "cities").values() if far(one["at"])), key=far)[:3])
    part = dice.uniform(*span) / far(other)
    part = -part if away else min(1 / 2, part) * (-1 / 2 if out else 1)
    turn = dice.uniform(-pi / 8, pi / 8)
    across, down = ((other[side] - at[side]) * size[side] * part for side in (0, 1))
    # On a small chart, turn along the edge rather than shorten the way into forbidden country.
    for step in range(16):
        angle = turn + step * pi / 8
        spot = (at[0] + (across * cos(angle) - down * sin(angle)) / size[0], at[1] + (across * sin(angle) + down * cos(angle)) / size[1])
        if not away or not lanes.every(region) or all(2 <= value <= 98 for value in spot):
            break
    return [round(min(98, max(2, one)), 1) for one in spot]


def way(region: str, at: list, start: list | None = None) -> float:
    """How many kilometres of road it is, from the land's home town if nothing else is said."""
    sheet = mortal.region(region)["map"]
    return _road(at, start or sheet["home"], sheet["size"]) / scale(region)


def scale(region: str) -> float:
    """How much larger the land's own map is than the land on the painting of all Tianxia."""
    return mortal.region(region)["map"]["scale"]


def over(one: str, other: str) -> float:
    """As many from the home town of one land to that of another."""
    return _road(*(mortal.region(region)["map"]["world"] for region in (one, other)), TIANXIA)


def _road(at: list, start: list, size: list) -> float:
    return ROAD * KM * dist(*([share * long / 100 for share, long in zip(one, size)] for one in (at, start)))


def days(far: float, pace: int = RIDE) -> int:
    return max(1, round(far / pace)) if far else 0


def label(many: int) -> str:
    return "a day" if many == 1 else f"{many} days"


def long(far: float, region: str = "") -> str:
    """The days by the ordinary ways in this land."""
    if region == "jungle" and far:
        return f"{label(days(far, 48) + 1)} by dugout and trail, including a day on the pole, {label(days(far, FOOT))} on foot"
    if region == "desert" and far:
        return f"{label(days(far, CAMEL))} by camel, {label(days(far, TRAIN))} with a caravan, {label(days(far, FOOT))} on foot"
    if region == "ocean" and far:
        return f"{label(days(far))} by ship, {label(days(far, 48))} in a small boat"
    return "right here" if not far else f"{label(days(far))} for whoever pays for horses and boats, {days(far, FOOT)} on foot"


@lru_cache(maxsize=4096)
def called(house: str, name: str) -> dict:
    """The city of this name, seen from this house. The seat of another house is one with its town."""
    return (every := cities(house)).get(name) or next((town for town in every.values() if town.get("sect") == name), {})


def here(scene, kind: str = "cities") -> dict:
    """The city that they are in, if they are in one. The home town is none of them."""
    name = scene.world.thing(scene.world.town(scene.place["id"]))["name"]
    return called(scene.land["house"], name) if kind == "cities" else read(scene.land["key"], kind).get(name, {})


def before(scene) -> dict:
    """The walled city before whose gate they are, outside (walls.py)."""
    name = scene.world.thing(scene.world.town(scene.place["id"]))["name"]
    return _gate(scene.land["house"], name)


def _gate(house: str, name: str) -> dict:
    return cities(house).get(name.removeprefix(OUTSIDE), {}) if name.startswith(OUTSIDE) else {}


def deep(most: int = 40) -> int:
    """How deep a place on no map goes. It has nothing to do with whoever finds it, and the deeper, the rarer."""
    return mortal.chance.choices(range(1, most + 1), [*range(40, 0, -2), *[1] * 20][:most])[0]


def found(scene) -> dict[str, dict]:
    """The places on no map that somebody in this world has stumbled on so far, with the spot where that was, and what else ``roads.marked`` has kept."""
    return {title: one for title, one in scene.world.setting("found", {}).items() if one["land"] == scene.land["key"]}


def where(scene) -> dict:
    """The city, the far place, the place on no map, the ground of a beast (beasts.py) or of a plant that they are at. Around the home town, and on the road there, they are as good as at home."""
    place = scene.world.thing(scene.world.town(scene.place["id"]))
    name, house = place["name"], scene.land["house"]
    if there := called(house, name) or _gate(house, name) or read(scene.land["key"], "roads").get(name):
        return there
    there = (found(scene) | scene.world.setting("beasts", {}) | plants(scene.land["key"])).get(place["name"])
    if there:
        return there | {"by": scene.land["map"]["by"]}
    return place["data"] | {"title": place["name"]} if "at" in place["data"] else {}


def spot(scene) -> list:
    """Where on the map they are."""
    return position(scene.world, where(scene) or seats(scene.land["key"])[scene.land["map"]["town"]])


def position(world, town, now=None):
    now = world.now if now is None else now
    if town.get("title") == jungle.SCAR:
        return jungle.scar(world, now)
    if town.get("wanders"):
        return jungle.stay(town["title"], now // DAY).ground.at
    return stands(town["at"], now)


@lru_cache(maxsize=None)
def _titles(region: str):
    return re.compile(rf"\b(?:{'|'.join(map(re.escape, towns(region)))})\b")


def fits(region: str, text: str, near: set[str]) -> bool:
    """Whether something told of a spot can be there: it names no town, or one that is ``near``."""
    named = set(_titles(region).findall(text))
    return not named or bool(named & near)


def near(scene, at: list | None = None) -> set[str]:
    """The town they are in, or on the road every town less than a day's walk or half a day's sail from there."""
    if not at and not scene.out:
        return {where(scene).get("title") or scene.land["map"]["town"]}
    key, at = scene.land["key"], at or spot(scene)
    return {title for title, town in towns(key).items() if way(key, at, position(scene.world, town)) <= RIDE / 2}


def camp(scene) -> str:
    """What the game master is told in a town that goes from place to place: since when it stands here, and what these grounds are."""
    town, day = where(scene) or seats(scene.land["key"]).get(scene.land["map"]["town"], {}), scene.world.now // DAY
    if scene.land["key"] == "jungle":
        return jungle.camp(scene, town["title"], day)
    if not town.get("grounds"):
        return ""
    season = day // SEASON % YEAR
    quarter = season // (YEAR // 4)
    return (DRIFT if scene.land["key"] == "ocean" else CAMP).format(town=town["title"], last=f"the last time was {label(day % SEASON)} ago" if day % SEASON else "today is such a day",
                       quarter=("spring", "summer", "autumn", "winter")[quarter], text=dict(zip((3, 0, 1, 2), town["grounds"].split(" | ")))[quarter])

def away(scene, one: dict) -> float:
    return way(scene.land["key"], position(scene.world, one), spot(scene))


def ways(region: str) -> dict:
    return RIVERS if region == "jungle" else SEA if region == "ocean" else DUNES if region == "desert" else WAYS


def walks(words: str, region: str = "") -> str:
    return next((how for how, (_, said, *_) in ways(region).items() if re.search(rf"\b({said})\b", words.lower())), "")


def how(title: str) -> tuple[str, str]:
    way = next((word for word in (*WAYS, *SEA) if word and title.endswith(word)), "")
    return title.removesuffix(way), way


def fare(scene, days):
    from . import sagas
    return sagas.prices(scene)("passage", int(FARE * days))


def passage(far: float, how: str, times: int = 1, region: str = "", scene=None) -> tuple[int, int]:
    _, _, takes, price, *_ = ways(region)[how]
    many = takes(far)
    cost = times * (many if region == "desert" else days(far)) * price
    return many, fare(scene, cost) if scene else int(FARE * cost)


def told(scene, one: dict, ways: int = 1) -> dict:
    """For the map: how long it takes to one of the places, and what it costs to ride there, or there and back."""
    return _told(scene, away(scene, one), ways)


def _told(scene, far: float, ways: int) -> dict:
    many, fare = passage(far, "", ways, scene.land["key"], scene)
    return {"days": many, "walk": days(far, 48 if scene.land["key"] == "ocean" else FOOT), "fare": "a day on the pole" if scene.land["key"] == "jungle" else mortal.coins(fare), "poor": any(each["data"]["coin"] < fare for each in scene.living)}


def sets_out(scene, marks: list[dict], one: dict, how: str, ways: int = 1, planned: int = 0) -> tuple[int, str, str]:
    """Days, way and what the game master is told. Whoever cannot pay walks and earns their keep."""
    far, land = away(scene, one), scene.land["map"]
    many, fare = passage(far, how, ways, scene.land["key"], scene)
    poor = [each for each in scene.living if each["data"]["coin"] < fare]
    if scene.land["key"] == "jungle":
        work = "They worked a day on the pole for the use of the boat. " if many and not how else ""
        return many, RIVERS[how][0].lower(), work + (jungle.RAIN if jungle.wet(scene.world) else jungle.DRY)
    if scene.land["key"] == "ocean":
        if how in (OPEN, BOAT):
            return many, SEA[how][0].lower().replace("your", "their"), "They took the oars themselves."
        for each in scene.living:
            if each not in poor:
                scene.on_coin(marks, each["name"], f"-{fare} CC", "for the passage")
        return many, SEA[how][0].lower(), f"{listed(poor)} worked for the fare: {land['works']}." if poor else "The fare is paid."
    if scene.land["key"] == "desert":
        if poor:
            how, many, fare = WALKS, days(far, FOOT), 0
        for each in scene.living:
            scene.on_coin(marks, each["name"], f"-{fare} CC", "for the passage")
        wait = mortal.chance.randint(1, 4) if how == CARAVAN else 0
        if wait:
            scene.passes(scene.world.now + wait * DAY)
        return many, DUNES[how][0].lower(), (f"They waited {label(wait)} for the guards. " if wait else "") + lanes.water(scene, marks, many * ways, planned, how)
    if how == ACROSS:
        return many, "straight through the wild", "They went on foot and kept off the road."
    if not fare or poor:
        return days(far, FOOT), "on foot", f"{f'{listed(poor)} had no money for horses and boats. ' if poor else ''}They walked all of it and lived by what they earned on the way: {land['works']}."
    for each in scene.living:
        scene.on_coin(marks, each["name"], f"-{fare} CC", "for the passage")
    if how == CARAVAN:
        wait = mortal.chance.randint(1, 4)
        scene.passes(scene.world.now + wait * DAY)
        return many, "with a caravan", f"They waited {label(wait)} for it to leave. It has guards of its own."
    return many, one["by"], "They paid for fresh horses, carts and boats wherever there were any."


def nearest(scene, every: dict[str, dict], many: int) -> str:
    """The names of so many of them, with the days of whoever rides and of whoever walks, for the game master."""
    city, at, now = here(scene), spot(scene), scene.world.now
    rows = sorted((way(scene.land["key"], position(scene.world, one, now), at), title) for title, one in every.items() if one is not city)
    if scene.land["key"] in ("ocean", "desert", "jungle"):
        return ", ".join(f"{title} ({long(far, scene.land['key'])})" + (" " + every[title]["report"] if "report" in every[title] else "") for far, title in rows[:many])
    return ", ".join(f"{title} ({f'{days(far)} or {days(far, FOOT)}' if far else 'right here'})" for far, title in rows[:many])


def maps(scene) -> set[str]:
    """The lands that somebody in the party has a map of. The map of all of them is of the "world"."""
    return {spec["land"] for one in scene.living for item in scene.items(one["id"]) if (spec := item["data"].get("treasure", {})).get("kind") == "map"}


def lost(scene, title: str) -> str:
    """The land whose map lies in this far place, as long as they have none."""
    land = scene.land["map"]["lost"].get(title, "")
    return "" if land in maps(scene) else land


def known(scene, every: dict[str, dict], ways: int = 1) -> list[dict]:
    """Those of the places that the character knows of, with the days it takes to get there. Of the largest houses everybody has heard."""
    charted, been, world = scene.land["key"] in maps(scene), scene.actor["data"].get("been", []), scene.world
    routes = lanes.every(scene.land["key"])
    heard = "" if charted and not routes else " ".join(row["text"] for row in world.rows(f"SELECT text FROM line WHERE {tale(scene.actor)} AND kind='gm'")).lower()
    at, now = spot(scene), world.now
    if scene.land["key"] == "jungle":
        here = lanes.here(scene)
        every = {name: jungle.sight(scene, town, here) for name, town in every.items()}
    rows = [one | _told(scene, way(scene.land["key"], position(scene.world, one, now), at), ways) for one in every.values()]
    told_of = lambda one: any(re.search(rf"\b{re.escape(name.lower())}\b", heard) for name in (one["title"], one.get("sect", one["title"])))
    def known_here(one):
        if scene.land["key"] == "jungle" and jungle.guide(scene, one["title"]):
            return True
        if any(row["land"] == scene.land["key"] and row["town"] == one["title"] for row in scene.actor["data"].get("texts", {}).values()):
            return True
        if routes.get(one["title"], {}).get("Hidden"):
            return one["title"] in been or lanes.guide(scene, one["title"]) or re.search(rf"\b{re.escape(one['title'].lower())}\b", heard)
        return charted or one["title"] in been or one["days"] <= NEAR or "teaches" in one or one.get("size") in ("great", "vast") or told_of(one)
    return [one for one in rows if known_here(one)]


def pages(region: str) -> list[tuple[str, str]]:
    """The places as pages of the world book, for whoever asks about one."""
    sheet = mortal.region(region)["map"]
    home = "the winter grounds of " * (len(sheet["home"]) > 2) + sheet["town"]
    far = lambda one: f"From {home} {'to its own ' * (len(one['at']) > 2)}it is {long(way(region, one['at']), region)}, {one['by']}."

    def seat(town: dict) -> str:
        """What everybody knows of the house that a town lives by."""
        if "house" not in town:
            return ""
        land = mortal.region(town["house"])
        return f" It lives by the {land['sect']}, a {land['size']} {land['order']}. {land['known']} What it tells everybody who asks to come in: {land['creed']} Their one law: {land['law']} At its head: {land['head']['name']}, {land['head']['title']}. {land['head']['fame']}"

    def rule(town: str) -> str:
        """What everybody knows of the house that has the say there, and of the neighbours."""
        one = towns(region)[town]
        who = "" if one["page"] else f" {RULES.format(**one, rung=mortal.rung(one['level']))}"
        return f"{who} It lives by this: {one['lives']} On bad terms with {one['foe'][0]}: {one['foe'][1]} On good terms with {one['friend'][0]}: {one['friend'][1]}"

    def goes(town: dict) -> str:
        """What a camp does in the course of the year."""
        seasons = ("winter", "spring", "summer", "autumn")
        return "".join(f" In {quarter}: {text}" for quarter, text in zip(seasons, town["grounds"].split(" | "))) if town["grounds"] else ""

    return [(title, f"{one['about']} {far(one)}") for title, one in read(region, "roads").items()] + [
        (title, f"{one['about']}{seat(one)} {far(one)} There: {' '.join(one['lines'])}{goes(one)} Whom everybody there knows: {', '.join(one['keeper'].split(' | ')[:2])}{rule(title)} Secret: {one['keeper'].split(' | ')[2]}") for title, one in cities(region).items()]


def view(scene) -> dict:
    """For the map."""
    sheet, has = scene.land["map"], maps(scene)
    return {**{key: sheet[key] for key in ("size", "world", "town", "none", "painted")}, "spot": spot(scene), "charted": scene.land["key"] in has, "world_charted": "world" in has, "in": here(scene).get("title", "")}
