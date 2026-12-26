"""The caves of a mountain sect: each has one who holds it, for as long as nobody takes it from them.

A cave breathes. Its wind comes out of the depth of the mountain, and whoever sleeps in it comes on by that, more in a deep cave than in a
shallow one. Something else lives in each as well, and lets the room under a rule of its own. Whoever wants a cave sticks their spade into the
ground before its mouth, and then there is one bout with whoever holds it, who is as strong as they are, whoever comes. In the same way others
come for the character's own. After a bout nobody may set a spade there for a season. Which caves there are stands in the land's file,
``regions/*_caves.md``; a land without one has none. The bouts are fought like any other (fight.py).
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import days, great, mortal, roads, standing
from .world import DAY

WARMTH = 20  # attainment points for a night in a cave, times its level
COMES = 1 / 8  # how likely it is on a night that somebody has set a spade before the character's cave
PAGE = """THE CAVES of the {sect}, and who holds them: {names}. Whoever wants one sets their spade before its mouth and fights its holder for it, once in a season. Nobody comes by a cave in any other way. {own}"""
NONE = "{name} has none, and sleeps where all the new ones sleep, in {mat}."
OWN = "{name} holds {cave}: {about} In it lives {lives}"
GOES = """({name} has stuck their spade into the ground before {cave} and asks for it, as the custom is. {about} {foe} ({known}) has held it until now, and comes out. {lives} Whoever is left standing in one bout has the cave.
Tell how {name} comes there, what the breath of the mouth is like up close, how {foe} looks at the spade and then at {name}, and who else has stopped to watch. No blow falls yet.)"""
STANDS = "({foe} stands before {cave} and waits for {name}, with the spade stuck in the ground between them. Nobody strikes in this passage; the bout begins when {name} steps in.)"
WINS = " With that {cave} belongs to {name}. {foe} carries their things out past them, a load at a time. Then {name} goes in for the first time. {about} In it lives {lives} It shows itself now, looks the new one over, and says the rule."
LOSES = " With that {cave} stays with {foe}, who pulls the spade out of the ground and hands it back to {name}, handle first. {name} may ask again when a season has gone by."
KEEPS = " With that {name} keeps {cave}. {foe} takes the spade out of the ground and goes. Nobody may set another one there for a season."
LOST = " With that {cave} belongs to {foe}, who begins to carry things in. {name} takes theirs out, and has only a place in {mat} again."
SLEPT = " They have slept in their own cave, {cave}. {about} In it lives {lives}"
CALLED = "This passage begins with a knock on stone. Before {cave} a spade is stuck in the ground, and beside it stands {foe} ({known}), who wants the cave and says so, politely or not. By custom it is settled now, in one bout, and whoever walks off has lost it. Tell how {name} comes out to them. No blow falls yet."


@lru_cache(maxsize=8)
def every(region: str) -> dict[str, dict]:
    file = mortal.REGIONS / f"{region}_caves.md"
    keys = ("title", "level", "dao", "keeper", "holder", "about", "lives")
    found = re.findall(r"^## (.+)\n(\d+) \| (.+)\n((.+?) \| .+)\n(.+)\nIn it lives (.+)", file.read_text(encoding="utf-8"), re.M) if file.exists() else []
    return {row[0]: dict(zip(keys, row)) | {"level": int(row[1])} for row in found}


def _taken(world) -> dict[str, dict]:
    """The caves that have been fought over: who has each now, and since which day."""
    return world.setting("caves", {})


def held(world, one: dict) -> str:
    """The cave that this character holds."""
    return next((title for title, row in _taken(world).items() if row["who"] == one["id"]), "")


def _holder(scene, cave: dict) -> dict:
    """Whoever has the cave. The first of them have been there all along, and nobody leaves the cave of a dead one empty."""
    world, own = scene.world, {"level": cave["level"], "dao": cave["dao"]}
    place = roads.kept(world, scene.land["key"], cave["title"], cave["about"], cave["keeper"], own)
    if not place["place"]:
        world.change(place["id"], place=world.named(scene.land["sect"], "place")["id"])
    who = world.thing(_taken(world).get(cave["title"], {"who": place["data"]["keeper"]})["who"])
    if who["state"]:
        who = _comer(scene, cave["level"])
        world.change(who["id"], data=own | who["data"], place=place["id"])
        _passes(world, cave["title"], who)
    return who


def _comer(scene, level: int) -> dict:
    return scene.stranger(standing.of(scene)["bouts"]["comer"], level, mortal.chance.randrange(17, 20 + 6 * level))


def _passes(world, title: str, who: dict) -> None:
    world.set("caves", _taken(world) | {title: {"who": who["id"], "since": world.now // DAY}})


def _rest(world, title: str) -> int:
    """How many days nobody may set a spade there."""
    return max(0, _taken(world)[title]["since"] + days.SEASON - world.now // DAY) if title in _taken(world) else 0


def _shut(scene, cave: dict) -> str:
    """Why the character cannot ask for this cave, if so."""
    world, one = scene.world, scene.actor
    asked = one["data"].get("asked", {}).get(cave["title"], -days.SEASON) + days.SEASON - world.now // DAY
    who = _taken(world).get(cave["title"], {}).get("who")
    if who and world.thing(who)["kind"] == "player" and not world.thing(who)["state"]:
        return "It is yours." if who == one["id"] else f"{world.thing(who)['name']} holds it."
    if held(world, one):
        return "Nobody holds two caves."
    if (left := max(asked, _rest(world, cave["title"]))) > 0:
        return f"Nobody may set a spade there for another {left} day{'s' * (left > 1)}."
    if mortal.realm(cave["level"]) > mortal.realm(one["body"]["level"]):
        return "Whoever holds it is a whole realm above you, and would step over your spade."
    return great.FIRST if great.waits(scene) else ""


def _open(scene) -> dict[str, dict]:
    """The caves, for whoever belongs to the sect and is there."""
    return every(scene.land["key"]) if scene.rank == "disciple" and standing.home(scene) else {}


def _words(scene, title: str) -> dict:
    return every(scene.land["key"])[title] | {"name": scene.actor["name"], "cave": title, "mat": standing.of(scene)["mat"]}


def _faces(scene, title: str, place: int, foe: dict, mine: bool) -> None:
    scene.actor["data"]["cave"] = {"event": title, "at": place, "until": scene.world.now + DAY, "mine": mine}
    scene.party["data"]["fight"] = {"who": scene.actor["id"], "sides": [[scene.actor["id"]], [foe["id"]]], "bout": True}
    scene.world.learns(scene.ids, foe["id"])


def goes(scene, marks: list[dict], title: str) -> str:
    """The character sets their spade before the mouth and asks for the cave."""
    world, foe = scene.world, _holder(scene, every(scene.land["key"])[title])
    scene.on_go(marks, title)
    world.change(foe["id"], place=scene.place["id"])
    _faces(scene, title, scene.place["id"], foe, False)
    return GOES.format(**_words(scene, title) | {"foe": foe["name"], "known": foe["about"].rstrip(".")})


def fought(scene, marks: list[dict], foe: dict, won: bool) -> str:
    """After the bout: whose the cave is now."""
    world, one, now = scene.world, scene.actor, scene.actor["data"].pop("cave")
    title, words = now["event"], _words(scene, now["event"]) | {"foe": foe["name"]}
    if now["mine"]:
        if won:
            _passes(world, title, one)
        else:
            marks.append(_lost(scene, now, foe))
        return (KEEPS if won else LOST).format(**words)
    if not won:
        one["data"]["asked"] = one["data"].get("asked", {}) | {title: world.now // DAY}
        return LOSES.format(**words)
    _passes(world, title, one)
    marks.append({"type": "got", "text": f"{title} is yours"})
    world.happened(f"{one['name']} took {title} from {foe['name']}.", place=now["at"], region=scene.land["key"], reach="town", about=(*scene.ids, foe["id"]))
    great.envies(scene, foe, f"cave called {title}")
    return WINS.format(**words)


def _lost(scene, now: dict, foe: dict) -> dict:
    """The character's own cave is somebody else's."""
    title = now["event"]
    _passes(scene.world, title, foe)
    scene.world.happened(f"{foe['name']} took {title} from {scene.actor['name']}.", place=now["at"], region=scene.land["key"], reach="town", about=(*scene.ids, foe["id"]))
    return {"type": "gone", "text": f"{title} belongs to {foe['name']} now"}


def leaves(scene) -> dict:
    """Whoever walks off from a spade has lost."""
    one, now = scene.actor, scene.actor["data"].pop("cave")
    foe = scene.world.thing(scene.party["data"].pop("fight")["sides"][1][0])
    if now["mine"]:
        return _lost(scene, now, foe)
    one["data"]["asked"] = one["data"].get("asked", {}) | {now["event"]: scene.world.now // DAY}
    return {"type": "gone", "text": f"{foe['name']} keeps {now['event']}"}


def slept(scene, marks: list[dict]) -> str:
    """A night in one's own cave, for whoever has one and is near it."""
    if not (title := held(scene.world, scene.actor)) or not _open(scene):
        return ""
    scene.on_go(marks, title)
    marks += standing.gain(scene.actor, WARMTH * every(scene.land["key"])[title]["level"])
    return SLEPT.format(**_words(scene, title))


def called(scene) -> str:
    """Now and then somebody else wants the cave that the character has woken in."""
    title = held(scene.world, scene.actor)
    if scene.place["name"] != title or great.busy(scene) or great.waits(scene) or _rest(scene.world, title) or mortal.chance.random() >= COMES:
        return ""
    foe = _comer(scene, max(1, every(scene.land["key"])[title]["level"] + mortal.chance.choice((-1, 0, 0, 1))))
    _faces(scene, title, scene.place["id"], foe, True)
    return CALLED.format(**_words(scene, title) | {"foe": foe["name"], "known": foe["about"].rstrip(".")})


def meant(scene, words: str) -> dict[str, tuple[str, str, str]]:
    """What the player's own words may ask for."""
    return {} if great.busy(scene) else {title: ("cave", title, "to set a spade before it and fight for it") for title, cave in _open(scene).items() if roads.called(title, words) and not _shut(scene, cave)}


def now(scene, one: dict) -> str:
    """What the game master has to know while the player does something else there."""
    (foe,) = scene.party["data"]["fight"]["sides"][1]
    return STANDS.format(name=one["name"], cave=one["data"]["cave"]["event"], foe=scene.world.thing(foe)["name"])


def page(scene) -> str:
    """The caves and who holds them, for the game master."""
    if not (caves := view(scene)):
        return ""
    title, name = held(scene.world, scene.actor), scene.actor["name"]
    return PAGE.format(sect=scene.land["sect"], names=", ".join(f"{one['title']} ({one['holder']}, {one['rung']})" for one in caves),
                       own=OWN.format(**_words(scene, title)) if title else NONE.format(name=name, mat=standing.of(scene)["mat"]))


def known(world, one: dict) -> list[str]:
    return [f"holds the cave called {title}"] if (title := held(world, one)) else []


def view(scene) -> list[dict]:
    """For the page of the sect."""
    world, taken, own = scene.world, _taken(scene.world), held(scene.world, scene.actor)
    who = lambda cave: world.thing(taken[cave["title"]]["who"]) if cave["title"] in taken else {"name": cave["holder"]}
    return [{key: cave[key] for key in ("title", "level", "about")} | {"holder": who(cave)["name"], "rung": mortal.rung(cave["level"]), "gives": WARMTH * cave["level"], "mine": cave["title"] == own, "lives": cave["lives"] if cave["title"] == own else "",
             "shut": _shut(scene, cave)} for cave in _open(scene).values()]
