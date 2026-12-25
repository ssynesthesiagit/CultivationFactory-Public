"""Where everything in a land lies, how many days away it is, and who knows of it.

The far places stand in ``regions/*_roads.md`` (roads.py), the cities in ``*_cities.md`` (crossing.py) and the schools in ``*_halls.md``
(halls.py), each with its spot on the land's painted map in percent, from the left and from the top. How many days away one is follows
from that and from where the character is. The painted map has to be earned: it is a treasure that somebody sells, or that still lies
where its owner has died. Whoever has none knows of what they have heard, and of what lies around the corner.
"""
from __future__ import annotations

from functools import lru_cache
from math import dist
import re

from . import mortal
from .world import tale

DAY = 34  # as many pixels of the painted map as somebody covers in a day
NEAR = 2  # days: that far around everybody knows the names


@lru_cache(maxsize=None)
def read(region: str, kind: str) -> dict[str, dict]:
    """The "roads" or the "cities" of a land."""
    text = (mortal.REGIONS / f"{region}_{kind}.md").read_text(encoding="utf-8")
    return {title: {"title": title, "level": int(level), "at": [float(left), float(top)], "by": by, "keeper": keeper, "about": about, "lines": re.findall(r"^- (.+)$", lines, re.M)}
            for title, level, left, top, by, keeper, about, lines in re.findall(r"^## (.+)\n(\d+) \| ([\d.]+) ([\d.]+) \| (.+)\n(.+)\n(.+)\n((?:- .+\n?)+)", text, re.M)}


def days(region: str, at: list, start: list | None = None) -> int:
    """How long the way is, from the land's home town if nothing else is said."""
    sheet = mortal.region(region)["map"]
    spot = lambda one: [share * size / 100 for share, size in zip(one, sheet["size"])]
    return max(1, round(dist(spot(at), spot(start or sheet["home"])) / DAY))


def label(many: int) -> str:
    return "a day" if many == 1 else f"{many} days"


def here(scene, kind: str = "cities") -> dict:
    """The city that they are in, if they are in one. The home town is none of them."""
    return read(scene.land["key"], kind).get(scene.world.thing(scene.world.town(scene.place["id"]))["name"], {})


def where(scene) -> dict:
    """The city or the far place that they are in. Around the home town, and on the road there, they are as good as at home."""
    return here(scene) or here(scene, "roads")


def spot(scene) -> list:
    """Where on the map they are."""
    return where(scene).get("at") or scene.land["map"]["home"]


def away(scene, one: dict) -> int:
    return days(scene.land["key"], one["at"], spot(scene))


def nearest(scene, every: dict[str, dict], many: int) -> str:
    """The names of so many of them, with the days, for the game master."""
    rows = sorted((away(scene, one), title) for title, one in every.items() if one is not here(scene))
    return ", ".join(f"{title} ({label(far)})" for far, title in rows[:many])


def maps(scene) -> set[str]:
    """The lands that somebody in the party has a map of. The map of all of them is of the "world"."""
    return {spec["land"] for one in scene.living for item in scene.items(one["id"]) if (spec := item["data"].get("treasure", {})).get("kind") == "map"}


def lost(scene, title: str) -> str:
    """The land whose map lies in this far place, as long as they have none."""
    land = scene.land["map"]["lost"].get(title, "")
    return "" if land in maps(scene) else land


def known(scene, every: dict[str, dict]) -> list[dict]:
    """Those of the places that the character knows of, with the days it takes to get there."""
    charted, world = scene.land["key"] in maps(scene), scene.world
    told = "" if charted else " ".join(row["text"] for row in world.rows(f"SELECT text FROM line WHERE {tale(scene.actor)} AND kind='gm'")).lower()
    rows = [{**one, "days": (far := away(scene, one)), "away": label(far)} for one in every.values()]
    return [one for one in rows if charted or one["days"] <= NEAR or re.search(rf"\b{re.escape(one['title'].lower())}\b", told)]


def pages(region: str) -> list[tuple[str, str]]:
    """The places as pages of the world book, for whoever asks about one."""
    town = mortal.region(region)["map"]["town"]
    way = lambda one: f"It is {label(days(region, one['at']))} from {town}, {one['by']}."
    return [(title, f"{one['about']} {way(one)}") for title, one in read(region, "roads").items()] + [
        (title, f"{one['about']} {way(one)} There: {' '.join(one['lines'])} Whom everybody there knows: {', '.join(one['keeper'].split(' | ')[:2])} Secret: {one['keeper'].split(' | ')[2]}") for title, one in read(region, "cities").items()]


def view(scene) -> dict:
    """For the map."""
    sheet, has = scene.land["map"], maps(scene)
    return {**{key: sheet[key] for key in ("size", "home", "world", "town", "none", "painted")}, "spot": spot(scene), "charted": scene.land["key"] in has, "world_charted": "world" in has, "in": here(scene).get("title", "")}
