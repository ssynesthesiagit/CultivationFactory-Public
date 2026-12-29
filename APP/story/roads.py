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

from . import atlas, cities, days, manuals, mortal, powers, sect, treasures
from .world import DAY

EVEN, LEVEL, REALM = 13, 2, 5  # what a move is rolled against by somebody of the place's own level, and how much harder every level and every realm above them makes it
WORTH = 200  # attainment points for coming through, times the level of the place
LONE = "ON NO MAP, but {name} knows where they are, with the days as well: {names}."
MOUTH = "{name} STANDS BEFORE {title}. How deep it goes nobody here can say, and what one sees is the only warning. Nobody gets in within a passage: whoever wants to go in says so, and then the game takes them in."
LOCKED = "{name} STANDS BEFORE {title}, and it does not let anybody in who has not found out what opens it. Known to you alone: {entry} Whatever else they do leads past it and out behind it, and shows at most one more small true piece."
WITHIN = "This land has a law of its own, and it holds for everybody in it, also for whoever lives there: {law} Let it be seen at work before anybody explains it. How it came to be, and how people live with it: {origin} {custom} Time: {clock} All of it takes them {inside} by the light in there, and the hour in your notes is the one outside. The way out, known to you alone until they find it: {exit} "
SKILLS, RIDDLE, EASIER, WATCH = ("Arcana", "Investigation", "Insight", "Nature"), 16, 3, 6  # what one finds the way into a fold by, against what, how much every try helps the next, and the hours of one
SHUT = "{name} has come through it, and it has closed for good. Nobody finds the mouth any more"
FAR = "FAR PLACES that people here speak of, and nobody goes there without need, with the time it takes: {names}. Nobody gets there within a passage. Whoever wants to go says so, and then the game takes them there."
FIRST = "\nThe first line, whatever it is called, is that they {does}, and it names the place: {title}."
USES = "\nOne of the four turns to their own use what holds for everybody in this place: {law}"
MANY = 8  # as many of them do people speak of


@lru_cache(maxsize=None)
def every(region: str) -> dict[str, dict]:
    return {title: _errand(road) for title, road in atlas.read(region, "roads").items()}


def _errand(road: dict) -> dict:
    return {**road, "place": road["title"], "hours": road.get("hours", 12), "danger": 3, "who": "", "wrongs": road["lines"]}


def found(scene) -> dict[str, dict]:
    """The places on no map (hidden.py), once somebody has stumbled on them: gone into like a far place."""
    return {title: _errand(road) for title, road in atlas.found(scene).items()}


def taken(world) -> set[str]:
    """Where somebody is just now."""
    return {row["title"] for row in world.rows("SELECT json_extract(data,'$.errand.title') title FROM thing WHERE kind='player' AND state='' AND json_extract(data,'$.errand') IS NOT NULL")}


def alone(scene) -> dict[str, dict]:
    """Those of them that the character knows of, nobody has come through, and nobody is in."""
    knows = {row["name"] for row in scene.world.rows("SELECT name FROM thing WHERE kind='place' AND id IN (SELECT thing FROM knows WHERE who=?)", scene.actor["id"])}
    return {title: road for title, road in found(scene).items() if title in knows - taken(scene.world) and "shut" not in road and "welcome" not in road}


def shut(road: dict, one: dict) -> bool:
    """Whether it is a fold (folds.py) and this character does not know what opens it."""
    return "entry" in road and one["id"] not in road.get("knows", [])


def ways(scene) -> dict[str, dict]:
    """Every place that they can set out for and go into."""
    return every(scene.land["key"]) | {title: road for title, road in alone(scene).items() if not shut(road, scene.actor)}


def riddle(road: dict, one: dict) -> dict:
    """What it takes to find out how one gets into a fold."""
    return {"skill": max(SKILLS, key=lambda each: mortal.able(one, each)[2]), "dc": RIDDLE - EASIER * road.get("tried", 0), "hours": WATCH}


def marked(scene, road: dict, **more) -> None:
    """What this world has to know of a place on no map: what is "left" there, once somebody has gone in, and who has "shut" it, and who "knows" what opens it."""
    now = scene.world.setting("found")
    scene.world.set("found", now | {road["title"]: now[road["title"]] | more})


def _same(world, kind: str, region: str, name: str) -> dict | None:
    """Exactly this one: two people may share half a name."""
    return next(iter(world.things("kind=? AND region=? AND name=?", kind, region, name)), None)


def kept(world, region: str, name: str, about: str, keeper: str, own: dict) -> dict:
    """A place days away in this world, with whoever keeps it. Both have been there all along, and a passage may have named the place before anybody came."""
    place = _same(world, "place", region, name) or world.thing(world.add("place", name, region=region))
    if "keeper" not in place["data"]:
        who, looks, hidden = keeper.split(" | ")
        world.change(place["id"], about=about, place=None, data={"keeper": (_same(world, "person", region, who) or {}).get("id") or world.add("person", who, looks, hidden=hidden, place=place["id"], region=region, data=own | {"keeps": place["id"]})})
    return world.thing(place["id"])


def settle(world, key: str) -> None:
    """The standing places, people and factions of a land or of one of its houses, as their file has them today. Whatever happened to them stays."""
    land = mortal.region(key)
    masters, head = sect.texts(key)["masters"], land["head"]
    own = {one["name"]: {"dao": one["way"], "level": one["level"], "sect": key, "rank": "elder"} for one in masters} | {head["name"]: {"dao": masters[0]["way"], "level": head["level"], "sect": key, "rules": True}}
    own |= {one["name"]: {key: one[key] for key in ("dao", "path", "level", "circle")} for one in land["people"] if "circle" in one}
    _settle(world, land["key"], [("place", row, row.get("in")) for row in land["places"]], own)
    settle_city(world, land["key"], land["map"]["town"])
    _settle(world, land["key"], [("person", row, row["at"]) for row in (*land["people"], head)] + [("faction", row, row.get("at")) for row in (*land["factions"], *land.get("circles", ()))], own)
    from . import masterworks
    for row in masterworks.drawn(world.reign).values():
        if row["kind"] in ("person", "ruler") and row["land"] == land["key"] and row["town"] == land["map"]["town"]:
            masterworks.carried(world, land["key"], _same(world, "person", land["key"], row["spot"]))


def sights(land: dict, *towns: str) -> list[str]:
    """What one passes on the way between these towns: a road in wild country has sights of its own in place of the land's."""
    return next((own for town in towns if (own := cities.get(land["key"], town).get("road"))), land["wayside"])


def settle_city(world, region: str, town: str) -> None:
    """The city's page adds to the places and people already there."""
    if town not in world.setting("ruins", []) and (city := cities.get(region, town)):
        rows = [("place", {"name": name, "about": about}, town) for name, about in city["places"].items()]
        _settle(world, region, rows + [("person", row, row["at"]) for row in cities.people(world, region, town)], {})


def _settle(world, region: str, rows: list, own: dict) -> None:
    with world.saving():
        for kind, row, where in rows:
            if not (found := _same(world, kind, region, row["name"])):
                data = {key: row[key] for key in ("wares", "grade", "level", "wants", "is") if key in row} | own.get(row["name"], {})
                made = world.add(kind, row["name"], row["about"], hidden=row.get("hidden", ""), place=where and _same(world, "place", region, where)["id"], region=region, data=data)
                if "grade" in data:
                    days.stock(world, world.thing(made))
                continue
            data, mine = found["data"], own.get(row["name"], {})
            now = data | {key: mine[key] for key in ("sect", "rank") if key in mine} | {key: row[key] for key in ("wants", "is") if key in row and key not in data} | (mine if mine.get("dao") != data.get("dao") else {})  # who teaches a Way walks it
            if now != data or own and found["about"] != row["about"]:
                world.change(found["id"], about=row["about"] if own else found["about"], hidden=found["hidden"].replace(row.get("wants", ""), "").strip(), data=now)


def there(world, region: str, road: dict) -> dict:
    if road["title"] in world.setting("ruins", []):
        return _same(world, "place", region, road["title"])
    if "house" in road:  # a sect or a clan and its town come into a world with the first who go there
        settle(world, road["house"])
    powers.sits(world, region, road["title"])
    place = kept(world, region, road["title"], road["about"], road.get("keeper"), {"level": road["level"]})
    if "breath" in road and "welcome" not in road:
        world.change(place["data"]["keeper"], place=None)  # the host is at the bottom, not at the mouth
    if "house" not in road:
        settle_city(world, region, road["title"])
    return place


def hard(level: int, one: dict) -> int:
    """What every move is rolled against in a place of this level."""
    own, stands = one["body"]["level"], lambda level: mortal.realm(level) + (level > 0)
    return max(5, EVEN + LEVEL * (level - own) + REALM * (stands(level) - stands(own)))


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
    from . import slips
    land = scene.land["key"]
    new = lambda: treasures.draw(mortal.chance, grade(road), taken=treasures.there(scene.world), land=scene.land["key"], place="ruin")
    if "teaches" in road:
        from . import masterworks
        if "left" not in road and (pieces := masterworks.at(scene.world, scene.land["key"], road["title"])):
            return treasures.lay(scene.world, treasures.made(pieces[0], known=True), None, scene.land["key"])
        if "left" not in road and mortal.chance.randrange(10) == 0:
            kind = "deep" if road["title"] in atlas.read(land, "deep") else "hidden"
            if jade := slips.draw(scene.world, mortal.chance, land, kind):
                return treasures.lay(scene.world, jade, None, land)
        dead = None if "left" in road else manuals.legacy(scene, grade(road), road.get("way", ""))
        return road.get("left") or treasures.lay(scene.world, treasures.made(dead[0], **dead[1]) if dead else new(), None, scene.land["key"])
    if left := treasures.unknown(scene, treasures.among(scene.items(place["id"]))):
        return left[0]["id"]
    if "beast" in road:  # what somebody has left there who came for it
        return treasures.perhaps(scene.world, treasures.FOUND[3][0], grade(road), place["id"], scene.land["key"])
    if mortal.chance.randrange(10) == 0 and (jade := slips.draw(scene.world, mortal.chance, land, "ruin")):
        return treasures.lay(scene.world, jade, place["id"], land)
    land = atlas.lost(scene, road["title"])
    return treasures.lay(scene.world, treasures.made({"kind": "map", "land": land}) if land else new(), place["id"], scene.land["key"])


def page(scene) -> str:
    if scene.leads or scene.stays:
        return ""
    lone, here = alone(scene), {"name": scene.actor["name"], "title": scene.place["name"]}
    return "\n".join([FAR.format(names=atlas.nearest(scene, every(scene.land["key"]), MANY)), *([LONE.format(**here, names=atlas.nearest(scene, lone, MANY))] if lone else []), *([(LOCKED if shut(road, scene.actor) else MOUTH).format(**road | here)] if (road := lone.get(here["title"])) else [])])


def offers(scene) -> str:
    """What one of the four choices is before a place on no map, and in a fold as soon as its law has shown itself."""
    on, lies = scene.leads and scene.leads["data"]["errand"], alone(scene).get(scene.place["name"])
    if on or scene.stays or not lies:
        return USES.format(law=on["is"]["law"]) if on and on["part"] > 1 and "inside" in on["is"] else ""
    return FIRST.format(does="sit down before it and find out what opens it" if shut(lies, scene.actor) else "go in", title=lies["title"])


def called(title: str, words: str) -> bool:
    """Have they named this place? With a gate and a bell around every corner, one word of a name does not mean a journey of days."""
    name = _said(title)
    return 2 * len(name & _said(words)) > len(name)


def _said(words: str) -> set[str]:
    return set(re.findall(r"\w{3,}", words.lower())) - {"the", "and", "with", "for", "from", "who", "that", "into", "until", "without"}


def view(scene) -> list[dict]:
    """For the map. How deep a place on no map goes is seen by going in."""
    one = scene.actor
    return [{key: road[key] for key in ("title", "about", "by", "at", "days", "walk", "fare", "poor")} | ({"at": [road["at"][0] + 2, road["at"][1] - 3]} if "teaches" in road else {}) | ({"riddle": riddle(road, one)} if shut(road, one) else {"entry": road["entry"]} if "entry" in road else {}) | ({"level": "?"} if "teaches" in road and "left" not in road else {
        "level": road["level"], "deep": "rooms" in road, "rung": mortal.rung(road["level"]), "hard": hard(road["level"], one), "harm": harm(road["level"], one),
        "grade": treasures.GRADES[grade(road)], "walked": road["title"] in one["data"].get("walked", [])}) for road in atlas.known(scene, every(scene.land["key"]) | alone(scene), 2)]
