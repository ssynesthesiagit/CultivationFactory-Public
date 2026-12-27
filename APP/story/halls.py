"""The schools with a signboard, days away from home: whoever has qi may walk in and ask for the board over the door.

There are two bouts, the first with the best pupil and the second with the master, each of them as strong as they are, whoever comes.
Whoever loses goes home with a bar cut into the arm, and may ask again once they have come a level further. Whoever wins may carry the
board off, and then there is no school any more, or hand it back, and is shown something for it. The bouts are fought like any other
(fight.py). Which schools there are stands in the land's file, ``regions/*_halls.md``; a land without one has none.
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import atlas, great, mortal, roads, standing
from .world import DAY, HOUR, clock_label, listed

WORTH = {"take": 200, "hand": 100}  # attainment points, times the level of the master
DONE = 99  # the level from which one may ask again, once one has won
PAGE = "SCHOOLS WITH A SIGNBOARD that people here speak of: {names}. Whoever has qi may ask there for the board over the door, and it takes two bouts: with the best pupil and then with the master. Nobody gets there within a passage. Whoever wants to go says so, and then the game takes them there."
GOES = """({name} has gone to {hall}, {away} {by}, to ask for its signboard. {how} {about} Over the door hangs {board}. {master} keeps the school: {looks} It is {clock}. By custom nobody here may refuse, and it takes two bouts: the first with the best pupil, {pupil} ({known}), the second with {master}.
Tell the way there in one or two sentences. Then how {name} comes in and says what they have come for, who looks up, and how {pupil} gets ready. No blow falls yet.)"""
NEXT = " With that the best pupil is out of it. {between}. {name} has an hour to get their breath back. Then {master} stands up, and the passage ends as {name} and {master} face each other. No blow of theirs falls yet."
WINS = " With that {hall} is beaten, and everybody there has seen it. {master} takes down the signboard of {hall}, {board}, and holds it out to {name} with both hands. By custom {name} may carry it off, and then there is no school here any more, or hand it back. Stop there, before {name} has said or done anything about it: the signboard is still {master}'s."
LOSES = " With that {name} has no claim to the signboard. {master} says one sentence about how {name} fights, and it is true. Then {name} holds out the left arm, as the custom is, and {master} cuts a short bar into it that everybody can read. {way}"
WAY = "Then comes the way home, {days}, in two sentences. The passage ends at {home}, where it is {clock}."
STANDS = "({foe} stands in {hall} and waits for {name}. Nobody strikes in this passage; the bout begins when {name} steps in.)"
HOLDS = "({master} stands before {name}, holds out the signboard of {hall} with both hands, and waits. The pupils kneel along the wall. In this passage nobody takes it and nobody hangs it up again: that is for {name} to say.)"
TAKES = "({name} takes the signboard of {hall}: {board}. From now on they have it, and there is no school there any more. {master} may not refuse, and will not forgive it. Show what the pupils do, what is left over the door, and how people come out and read the thing as {name} carries it through the villages. {way})"
BACK = "({name} hands the signboard of {hall} back. {master} hangs it up again and says nothing for a while. Then they cut a notch into their own left arm: they owe {name} something from now on, and anybody can read it. {name} stays until the evening and is shown what no guest is shown: {lesson}. Show that closely, and how it feels in the body when it comes right for the first time. {way})"


@lru_cache(maxsize=None)
def every(region: str) -> dict[str, dict]:
    file = mortal.REGIONS / f"{region}_halls.md"
    keys = ("title", "level", "left", "top", "dao", "by", "keeper", "master", "looks", "pupil", "about", "board", "between", "lesson")
    found = re.findall(r"^## (.+)\n(\d+) \| ([\d.]+) ([\d.]+) \| (.+?) \| (.+)\n((.+?) \| (.+?) \| .+)\n(.+)\n(.+)\nBoard: (.+)\nBetween: (.+)\nLesson: (.+)", file.read_text(encoding="utf-8"), re.M) if file.exists() else []
    return {row[0]: dict(zip(keys, row)) | {"level": int(row[1]), "at": [float(row[2]), float(row[3])]} for row in found}


def _shut(scene, hall: dict) -> str:
    """Why the character cannot ask for this board, if so."""
    world, one = scene.world, scene.actor
    asked, level = one["data"].get("halls", {}).get(hall["title"], 0), one["body"]["level"]
    if taker := world.setting("boards", {}).get(hall["title"]):
        return "You have its signboard." if taker == one["name"] else f"Its signboard is gone. {taker} has it."
    if world.things("kind='person' AND region=? AND name=? AND state!=''", scene.land["key"], hall["master"]):
        return "The master is dead, and the door is nailed up."
    if asked == DONE:
        return "You handed the signboard back. They owe you something there, and nobody asks twice."
    if asked and asked >= level:
        return "You lost there. You may ask again once you have come a level further."
    if mortal.realm(hall["level"]) > mortal.realm(level):
        return "It is a whole realm above you. They would give you tea and send you home."
    return scene.stays or (great.FIRST if great.waits(scene) else "")


def _there(scene, hall: dict) -> dict:
    """The school in this world, with its master and the best pupil. They have been there all along."""
    world, region, name, own = scene.world, scene.land["key"], hall["title"], {"level": hall["level"], "dao": hall["dao"]}
    place = roads.kept(world, region, name, hall["about"], hall["keeper"], own)
    if "board" not in place["data"]:
        place["data"]["board"] = world.add("item", f"The signboard of {name}", hall["board"], holder=place["data"]["keeper"], region=region)
    if not (pupil := world.thing(place["data"].get("pupil"))) or pupil["state"]:
        pupil = scene.stranger(hall["pupil"], max(1, hall["level"] - 1), mortal.chance.randrange(17, 30), place["id"])
        world.change(pupil["id"], data=own | pupil["data"] | {"keeps": place["id"]})
        world.change(place["id"], data=place["data"] | {"pupil": pupil["id"]})
    return world.thing(place["id"])


def _faces(scene, foe: int) -> None:
    scene.party["data"]["fight"] = {"who": scene.actor["id"], "sides": [[scene.actor["id"]], [foe]], "bout": True, "hall": True}


def _words(scene, one: dict) -> dict:
    hall = every(scene.land["key"])[one["data"]["hall"]["event"]]
    return hall | {"name": one["name"], "hall": hall["title"], "board": hall["board"][0].lower() + hall["board"][1:]}


def goes(scene, marks: list[dict], title: str) -> str:
    """The character goes there and asks for the board."""
    title, foot = atlas.how(title)
    world, one, hall = scene.world, scene.actor, every(scene.land["key"])[title]
    place, home = _there(scene, hall), standing.base(scene)
    far, by, how = atlas.sets_out(scene, marks, hall, foot, 2)
    master, pupil = (world.thing(place["data"][who]) for who in ("keeper", "pupil"))
    scene.passes(world.now + far * DAY)
    scene.on_go(marks, title)
    for each in (master, pupil):
        world.change(each["id"], place=place["id"])
        world.learns(scene.ids, each["id"])
    one["data"]["hall"] = {"event": title, "at": place["id"], "until": world.now + DAY, "round": 0, "days": far, "home": home}
    _faces(scene, pupil["id"])
    return GOES.format(**_words(scene, one) | {"pupil": pupil["name"], "known": pupil["about"].rstrip("."), "away": atlas.label(far), "by": by, "how": how, "clock": clock_label(world.now)})


def fought(scene, marks: list[dict], won: bool) -> str:
    """After a bout: on to the master, to the board, or home."""
    world, one, words = scene.world, scene.actor, _words(scene, scene.actor)
    now = one["data"]["hall"]
    if not won:
        one["data"]["halls"] = one["data"].get("halls", {}) | {now["event"]: one["body"]["level"]}
        scene.on_fact(marks, one["name"], f"has a short bar cut into the left arm, for {now['event']}, where they asked for the signboard and lost")
        return LOSES.format(**words, way=leaves(scene, marks))
    now["round"] += 1
    if now["round"] == 2:
        return WINS.format(**words)
    mortal.rest(one, False)
    world.set("clock", world.now + HOUR)
    _faces(scene, world.thing(now["at"])["data"]["keeper"])
    return NEXT.format(**words)


def leaves(scene, marks: list[dict]) -> str:
    """It is over, and everybody goes home."""
    world, on = scene.world, scene.actor["data"].pop("hall")
    if scene.party["data"].get("fight", {}).get("hall"):
        del scene.party["data"]["fight"]
    scene.passes(world.now + on["days"] * DAY)
    scene.on_go(marks, on["home"])
    return WAY.format(days=atlas.label(on["days"]), home=on["home"], clock=clock_label(world.now))


def decides(scene, marks: list[dict], how: str) -> str:
    """The board goes with the character, or back over the door."""
    world, one, data, words = scene.world, scene.actor, scene.actor["data"], _words(scene, scene.actor)
    how, title, place = how.split()[0].lower(), words["title"], world.thing(data["hall"]["at"])
    data["halls"] = data.get("halls", {}) | {title: DONE}
    marks += standing.gain(one, WORTH[how] * words["level"])
    board, holder = world.thing(place["data"]["board"]), one if how == "take" else world.thing(place["data"]["keeper"])
    if board["holder"] != holder["id"]:
        scene.hand(marks, board, holder)
    if how == "take":
        world.set("boards", world.setting("boards", {}) | {title: one["name"]})
        did, feels, why = f"took the signboard of {title}, and there is no school there any more", -3, "took the signboard of the school"
        great.envies(scene, world.thing(place["data"]["pupil"]), f"signboard of {title}")
    else:
        data["lesson"] = words["lesson"]
        did, feels, why = f"handed the signboard of {title} back", 3, "won the signboard of the school and handed it back"
        world.note(place["data"]["keeper"], f"owes {one['name']} a favour, and has cut it into their own left arm")
    world.feels(place["data"]["keeper"], one["id"], feels, why)
    world.happened(f"{one['name']} beat {words['master']} and {did}.", place=place["id"], region=scene.land["key"], reach="region", about=(*scene.ids, place["data"]["keeper"]))
    return (TAKES if how == "take" else BACK).format(**words, way=leaves(scene, marks))


def meant(scene, words: str) -> dict[str, tuple[str, str, str]]:
    """What the player's own words may do about it: its name, the kind of turn it is, by which words one knows it, and what it takes."""
    if now := scene.actor["data"].get("hall"):
        return {"Take the signboard": ("sign", "take signboard board carry keep mine", "the school is gone then"), "Hand the signboard back": ("sign", "hand give signboard board back hang return leave", "the school goes on")} if now["round"] == 2 else {}
    return {title + atlas.walks(words): ("hall", title, f"to fight for its signboard, {atlas.long(atlas.away(scene, hall))}") for title, hall in every(scene.land["key"]).items() if roads.called(title, words) and standing.of(scene) and not great.busy(scene) and not _shut(scene, hall)}


def now(scene, one: dict) -> str:
    """What the game master has to know while the player does something else there."""
    if one["data"]["hall"]["round"] == 2:
        return HOLDS.format(**_words(scene, one))
    return STANDS.format(**_words(scene, one), foe=scene.world.thing(scene.party["data"]["fight"]["sides"][1][0])["name"])


def page(scene) -> str:
    """The schools that people speak of, for the game master."""
    names = atlas.nearest(scene, every(scene.land["key"]), 10)
    return PAGE.format(names=names) if names and not scene.leads and "hall" not in scene.actor["data"] else ""


def known(world, one: dict) -> list[str]:
    """What everybody has heard of somebody who has carried signboards off."""
    taken = [{"name": title} for title, who in world.setting("boards", {}).items() if who == one["name"]]
    return [f"known in the whole land for having carried off the signboard{'s' * (len(taken) > 1)} of {listed(taken)}"] if taken else []


def view(scene) -> list[dict]:
    """For the map, and for the player who is there."""
    here = scene.actor["data"].get("hall", {})
    return [{key: hall[key] for key in ("title", "about", "by", "level", "days", "walk", "fare", "poor", "at", "dao", "master", "board")} | {
        "rung": mortal.rung(hall["level"]), "shut": _shut(scene, hall), "now": hall["title"] == here.get("event") and here["round"] + 1} for hall in atlas.known(scene, every(scene.land["key"]), 2)]
