"""Where everything in a land lies, how many days away it is, and who knows of it.

The far places stand in ``regions/*_roads.md`` (roads.py), the cities in ``*_cities.md`` (crossing.py) and the schools in ``*_halls.md``
(halls.py), each with its spot on the land's painted map in percent, from the left and from the top. How many days away one is follows
from that, from where the character is, and from how they go: on foot, or with fresh horses and boats for whoever pays for them. The painted map has to be earned: it is a treasure that somebody sells, or that still lies
where its owner has died. Whoever has none knows of what they have heard, and of what lies around the corner.
"""
from __future__ import annotations

from functools import lru_cache
from math import dist
import re

from . import mortal
from .world import listed, tale

KM, ROAD = 8.05, 1.3  # so many kilometres is a pixel of the painting of all Tianxia, by the bar of miles on it, and so much longer than the line is the road
FOOT, RIDE = 27, 97  # kilometres in a day: fifty li on foot, or six posts of thirty li with fresh horses, and as much by barge and ship
FARE = 20  # copper cash for a day of riding
TIANXIA = [1444, 1076]  # the size of that painting
NEAR = 4  # days of riding: that far around everybody knows the names
WALKS = ", on foot"  # stands behind the name of a place that somebody walks to


@lru_cache(maxsize=None)
def read(region: str, kind: str) -> dict[str, dict]:
    """The "roads" or the "cities" of a land."""
    text = (mortal.REGIONS / f"{region}_{kind}.md").read_text(encoding="utf-8")
    return {title: {"title": title, "level": int(level), "at": [float(left), float(top)], "by": by, "keeper": keeper, "about": about, "lines": re.findall(r"^- (.+)$", lines, re.M)}
            for title, level, left, top, by, keeper, about, lines in re.findall(r"^## (.+)\n(\d+) \| ([\d.]+) ([\d.]+) \| (.+)\n(.+)\n(.+)\n((?:- .+\n?)+)", text, re.M)}


def way(region: str, at: list, start: list | None = None) -> float:
    """How many kilometres of road it is, from the land's home town if nothing else is said."""
    sheet = mortal.region(region)["map"]
    return _road(at, start or sheet["home"], sheet["size"]) / sheet["scale"]


def over(one: str, other: str) -> float:
    """As many from the home town of one land to that of another."""
    return _road(*(mortal.region(region)["map"]["world"] for region in (one, other)), TIANXIA)


def _road(at: list, start: list, size: list) -> float:
    return ROAD * KM * dist(*([share * long / 100 for share, long in zip(one, size)] for one in (at, start)))


def days(far: float, pace: int = RIDE) -> int:
    return max(1, round(far / pace))


def label(many: int) -> str:
    return "a day" if many == 1 else f"{many} days"


def long(far: float) -> str:
    """The days for whoever rides, and for whoever walks."""
    return f"{label(days(far))} for whoever pays for horses and boats, {days(far, FOOT)} on foot"


def here(scene, kind: str = "cities") -> dict:
    """The city that they are in, if they are in one. The home town is none of them."""
    return read(scene.land["key"], kind).get(scene.world.thing(scene.world.town(scene.place["id"]))["name"], {})


def where(scene) -> dict:
    """The city or the far place that they are in. Around the home town, and on the road there, they are as good as at home."""
    return here(scene) or here(scene, "roads")


def spot(scene) -> list:
    """Where on the map they are."""
    return where(scene).get("at") or scene.land["map"]["home"]


def away(scene, one: dict) -> float:
    return way(scene.land["key"], one["at"], spot(scene))


def walks(words: str) -> str:
    """What stands behind the name of a place if somebody says that they walk there."""
    return WALKS if re.search(r"\b(walk|hike|trek|trudge|(on|by) foot\b)", words.lower()) else ""


def how(title: str) -> tuple[str, bool]:
    """The place that somebody sets out for, and whether they walk."""
    return title.removesuffix(WALKS), title.endswith(WALKS)


def told(scene, one: dict, ways: int = 1) -> dict:
    """For the map: how long it takes to one of the places, and what it costs to ride there, or there and back."""
    far = away(scene, one)
    fare = FARE * ways * days(far)
    return {"days": days(far), "walk": days(far, FOOT), "fare": mortal.coins(fare), "poor": any(each["data"]["coin"] < fare for each in scene.living)}


def sets_out(scene, marks: list[dict], one: dict, foot: bool, ways: int = 1) -> tuple[int, str, str]:
    """They ride to one of the places, if they want to and everybody can pay for it, and otherwise they walk. Returns the days on the way, how they go, and what the game master is told of it."""
    far, land = away(scene, one), scene.land["map"]
    fare = FARE * ways * days(far)
    if foot or (poor := [each for each in scene.living if each["data"]["coin"] < fare]):
        return days(far, FOOT), "on foot", f"{'' if foot else f'{listed(poor)} had no money for horses and boats. '}They walked all of it and lived by what they earned on the way: {land['works']}."
    for each in scene.living:
        scene.on_coin(marks, each["name"], f"-{fare} CC", "for the passage")
    return days(far), one["by"], "They paid for fresh horses, carts and boats wherever there were any."


def nearest(scene, every: dict[str, dict], many: int) -> str:
    """The names of so many of them, with the days of whoever rides and of whoever walks, for the game master."""
    rows = sorted((away(scene, one), title) for title, one in every.items() if one is not here(scene))
    return ", ".join(f"{title} ({days(far)} or {days(far, FOOT)})" for far, title in rows[:many])


def maps(scene) -> set[str]:
    """The lands that somebody in the party has a map of. The map of all of them is of the "world"."""
    return {spec["land"] for one in scene.living for item in scene.items(one["id"]) if (spec := item["data"].get("treasure", {})).get("kind") == "map"}


def lost(scene, title: str) -> str:
    """The land whose map lies in this far place, as long as they have none."""
    land = scene.land["map"]["lost"].get(title, "")
    return "" if land in maps(scene) else land


def known(scene, every: dict[str, dict], ways: int = 1) -> list[dict]:
    """Those of the places that the character knows of, with the days it takes to get there."""
    charted, world = scene.land["key"] in maps(scene), scene.world
    heard = "" if charted else " ".join(row["text"] for row in world.rows(f"SELECT text FROM line WHERE {tale(scene.actor)} AND kind='gm'")).lower()
    rows = [one | told(scene, one, ways) for one in every.values()]
    return [one for one in rows if charted or one["days"] <= NEAR or re.search(rf"\b{re.escape(one['title'].lower())}\b", heard)]


def pages(region: str) -> list[tuple[str, str]]:
    """The places as pages of the world book, for whoever asks about one."""
    town = mortal.region(region)["map"]["town"]
    far = lambda one: f"From {town} it is {long(way(region, one['at']))}, {one['by']}."
    return [(title, f"{one['about']} {far(one)}") for title, one in read(region, "roads").items()] + [
        (title, f"{one['about']} {far(one)} There: {' '.join(one['lines'])} Whom everybody there knows: {', '.join(one['keeper'].split(' | ')[:2])} Secret: {one['keeper'].split(' | ')[2]}") for title, one in read(region, "cities").items()]


def view(scene) -> dict:
    """For the map."""
    sheet, has = scene.land["map"], maps(scene)
    return {**{key: sheet[key] for key in ("size", "home", "world", "town", "none", "painted")}, "spot": spot(scene), "charted": scene.land["key"] in has, "world_charted": "world" in has, "in": here(scene).get("title", "")}
