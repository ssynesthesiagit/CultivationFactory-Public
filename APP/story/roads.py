"""The far places: days away from home, and each of them as hard as it is, whoever comes.

What lives there has a level of its own, and nothing out there fits itself to the character. Every move is a roll against the place, a
failed one draws blood if the place is beyond them, and what they can bring back is of the place's grade. So a new disciple may walk
into a place of the next realm. Hardly any of them comes home, and whoever does has something that nobody at home has ever seen.

A road is an errand (standing.py) with days before and after it, open to everybody who has the trial behind them. The places,
whoever keeps them and what may be wrong there are in ``regions/*_roads.md``, and how far they are follows from the map (atlas.py).
The world's own people walk them too (days.py).
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import atlas, manuals, mortal, treasures
from .world import DAY

EVEN, LEVEL, REALM = 13, 2, 5  # what a move is rolled against by somebody of the place's own level, and how much harder every level and every realm above them makes it
WORTH = 200  # attainment points for coming through, times the level of the place
LONE = "ON NO MAP, but {name} knows where they are, with the days as well: {names}."
MOUTH = "{name} STANDS BEFORE {title}. How deep it goes nobody here can say, and what one sees is the only warning. Nobody gets in within a passage: whoever wants to go in says so, and then the game takes them in. One of the four choices is to go in."
SHUT = "{name} has come through it, and it has closed for good. Nobody finds the mouth any more"
FAR = "FAR PLACES that people here speak of, and nobody goes there without need, with the days on horses and boats and the days on foot: {names}. Nobody gets there within a passage. Whoever wants to go says so, and then the game takes them there."
MANY = 8  # as many of them do people speak of


@lru_cache(maxsize=8)
def every(region: str) -> dict[str, dict]:
    return {title: _errand(road) for title, road in atlas.read(region, "roads").items()}


def _errand(road: dict) -> dict:
    return {**road, "place": road["title"], "hours": 12, "danger": 3, "who": "", "wrongs": road["lines"]}


def found(scene) -> dict[str, dict]:
    """The places on no map (hidden.py), once somebody has stumbled on them: gone into like a far place."""
    return {title: _errand(road) for title, road in atlas.found(scene).items()}


def alone(scene) -> dict[str, dict]:
    """Those of them that the character knows of, nobody has come through, and nobody is in."""
    taken = {row["title"] for row in scene.world.rows("SELECT json_extract(data,'$.errand.title') title FROM thing WHERE kind='player' AND state='' AND json_extract(data,'$.errand') IS NOT NULL")}
    knows = {row["name"] for row in scene.world.rows("SELECT name FROM thing WHERE kind='place' AND id IN (SELECT thing FROM knows WHERE who=?)", scene.actor["id"])}
    return {title: road for title, road in found(scene).items() if title in knows - taken and "shut" not in road}


def marked(scene, road: dict, **more) -> None:
    """What this world has to know of a place on no map: what is "left" there, once somebody has gone in, and who has "shut" it."""
    now = scene.world.setting("found")
    scene.world.set("found", now | {road["title"]: now[road["title"]] | more})


def kept(world, region: str, name: str, about: str, keeper: str, own: dict) -> dict:
    """A place days away in this world, with whoever keeps it. Both have been there all along, and a passage may have named the place before anybody came."""
    found = world.things("kind='place' AND region=? AND name=?", region, name)
    place = found[0] if found else world.thing(world.add("place", name, region=region))
    if "keeper" not in place["data"]:
        who, looks, hidden = keeper.split(" | ")
        world.change(place["id"], about=about, place=None, data={"keeper": world.add("person", who, looks, hidden=hidden, place=place["id"], region=region, data=own | {"keeps": place["id"]})})
    return world.thing(place["id"])


def there(world, region: str, road: dict) -> dict:
    return kept(world, region, road["title"], road["about"], road["keeper"], {"level": road["level"]})


def hard(level: int, one: dict) -> int:
    """What every move is rolled against in a place of this level."""
    own = one["body"]["level"]
    return max(5, EVEN + LEVEL * (level - own) + REALM * (treasures.carried(level) - treasures.carried(own)))


def harm(level: int, one: dict) -> str:
    """What a failed move costs there, if the place is beyond them."""
    beyond = level - one["body"]["level"]
    return f"{beyond}d4" if beyond > 0 else ""


def wrong(world, road: dict) -> str:
    """What is wrong there this time: something that nobody has ever walked into."""
    return world.fresh.unheard(road["wrongs"]) or f"{mortal.any_of('Strange')}, and {mortal.any_of('Turns')}"


def grade(road: dict) -> int:
    return min(4, treasures.carried(road["level"]) + ("teaches" in road))


def prize(scene, road: dict, place: dict) -> int:
    """What can be found there: what somebody has left who never came back, a map that they have none of yet, or something of the place's own grade.
    In a place on no map it is a grade better, and mostly what a master has left there, and nobody gets at it before the end of the way."""
    new = lambda: treasures.draw(mortal.chance, grade(road), taken=treasures.there(scene.world))
    if "teaches" in road:
        dead = None if "left" in road else manuals.legacy(scene, grade(road))
        return road.get("left") or treasures.lay(scene.world, treasures.made(dead[0], **dead[1]) if dead else new(), None, scene.land["key"])
    if left := treasures.unknown(scene, treasures.among(scene.items(place["id"]))):
        return left[0]["id"]
    land = atlas.lost(scene, road["title"])
    return treasures.lay(scene.world, treasures.made({"kind": "map", "land": land}) if land else new(), place["id"], scene.land["key"])


def page(scene) -> str:
    if scene.actor["data"].get("errand") or scene.stays:
        return ""
    lone, here = alone(scene), {"name": scene.actor["name"], "title": scene.place["name"]}
    return "\n".join([FAR.format(names=atlas.nearest(scene, every(scene.land["key"]), MANY)), *([LONE.format(**here, names=atlas.nearest(scene, lone, MANY))] if lone else []), *([MOUTH.format(**here)] if here["title"] in lone else [])])


def called(title: str, words: str) -> bool:
    """Have they named this place? With a gate and a bell around every corner, one word of a name does not mean a journey of days."""
    name = _said(title)
    return 2 * len(name & _said(words)) > len(name)


def _said(words: str) -> set[str]:
    return set(re.findall(r"\w{3,}", words.lower())) - {"the", "and", "with", "for", "from", "who", "that", "into", "until", "without"}


def view(scene) -> list[dict]:
    """For the map. How deep a place on no map goes is seen by going in."""
    one = scene.actor
    return [{key: road[key] for key in ("title", "about", "by", "at", "days", "walk", "fare", "poor")} | ({"at": [road["at"][0] + 2, road["at"][1] - 3]} if "teaches" in road else {}) | ({"level": "?"} if "teaches" in road and "left" not in road else {
        "level": road["level"], "rung": mortal.rung(road["level"]), "hard": hard(road["level"], one), "harm": harm(road["level"], one),
        "grade": treasures.GRADES[grade(road)], "walked": road["title"] in one["data"].get("walked", [])}) for road in atlas.known(scene, every(scene.land["key"]) | alone(scene), 2)]
