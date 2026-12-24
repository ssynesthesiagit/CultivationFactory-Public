"""The far places: days away from home, and each of them as hard as it is, whoever comes.

What lives there has a level of its own, and nothing out there fits itself to the character. Every move is a roll against the place, a
failed one draws blood if the place is beyond them, and what they can bring back is of the place's grade. So a new disciple may walk
into a place of the next realm. Hardly any of them comes home, and whoever does has something that nobody at home has ever seen.

A road is an errand (standing.py) with days before and after it, open to everybody who has the trial behind them. The places,
whoever keeps them and what may be wrong there are in ``regions/*_roads.md``. The world's own people walk them too (days.py).
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import mortal, treasures
from .world import DAY

EVEN, LEVEL, REALM = 13, 2, 5  # what a move is rolled against by somebody of the place's own level, and how much harder every level and every realm above them makes it
WORTH = 200  # attainment points for coming through, times the level of the place
FAR = "FAR PLACES that people here speak of: {names}. Nobody gets there within a passage. Whoever wants to go says so, and then the game takes them there."


@lru_cache(maxsize=4)
def every(region: str) -> dict[str, dict]:
    text = (mortal.REGIONS / f"{region}_roads.md").read_text(encoding="utf-8")
    return {title: {"title": title, "place": title, "hours": 12, "danger": 3, "who": "", "days": int(days), "level": int(level), "bearing": int(bearing), "by": by, "keeper": keeper, "about": about, "wrongs": re.findall(r"^- (.+)$", wrongs, re.M)}
            for title, days, level, bearing, by, keeper, about, wrongs in re.findall(r"^## (.+)\n(\d+) \| (\d+) \| (\d+) \| (.+)\n(.+)\n(.+)\n((?:- .+\n?)+)", text, re.M)}


def there(world, region: str, road: dict) -> dict:
    """The place in this world, with whoever keeps it. Both have been there all along."""
    if not (found := world.things("kind='place' AND name=?", road["title"])):
        place = world.add("place", road["title"], road["about"], region=region)
        name, about, hidden = road["keeper"].split(" | ")
        world.change(place, data={"keeper": world.add("person", name, about, hidden=hidden, place=place, region=region, data={"level": road["level"], "keeps": place})})
        found = [world.thing(place)]
    return found[0]


def hard(level: int, one: dict) -> int:
    """What every move is rolled against in a place of this level."""
    own = one["body"]["level"]
    return max(5, EVEN + LEVEL * (level - own) + REALM * (treasures.carried(level) - treasures.carried(own)))


def harm(level: int, one: dict) -> str:
    """What a failed move costs there, if the place is beyond them."""
    beyond = level - one["body"]["level"]
    return f"{beyond}d4" if beyond > 0 else ""


def wrong(world, road: dict) -> str:
    """What is wrong there this time: something that nobody in this world has walked into yet, as long as there is any."""
    been = world.setting("walked") or {}
    new = [one for one in road["wrongs"] if one not in been.get(road["title"], [])] or road["wrongs"]
    one = mortal.chance.choice(new)
    world.set("walked", been | {road["title"]: [*(set(road["wrongs"]) - set(new)), one]})
    return one


def prize(scene, road: dict, place: dict) -> int:
    """What can be found there: what somebody has left who never came back, or something of the place's own grade."""
    left = treasures.unknown(scene, treasures.among(scene.items(place["id"])))
    return left[0]["id"] if left else treasures.lay(scene.world, treasures.draw(mortal.chance, treasures.carried(road["level"]), taken=treasures.there(scene.world)), place["id"], scene.land["key"])


def page(scene) -> str:
    return "" if scene.actor["data"].get("errand") else FAR.format(names=", ".join(f"{road['title']} ({away(road)})" for road in every(scene.land["key"]).values()))


def away(road: dict) -> str:
    return "a day" if road["days"] == 1 else f"{road['days']} days"


def view(scene) -> list[dict]:
    """For the map."""
    one = scene.actor
    return [{key: road[key] for key in ("title", "about", "by", "level", "bearing", "days")} | {
        "away": away(road), "rung": mortal.rung(road["level"]), "hard": hard(road["level"], one), "harm": harm(road["level"], one),
        "grade": treasures.GRADES[treasures.carried(road["level"])], "walked": road["title"] in one["data"].get("walked", [])} for road in every(scene.land["key"]).values()]
