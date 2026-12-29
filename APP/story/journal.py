"""The cultivation journal: every Way, version of a Way and art that a cultivator has come across, and how they get further with it.

It fills itself. What somebody has shown them or a true book has told them stands open: they can learn it alone, or take it up with the next level if it is a version of a Way of theirs. What they have only heard
of, or seen in a fight, does not. Out of each fight they can work out one thing by thinking back, which seldom comes to anything. For the rest there may be a manual,
in the library of their sect or with somebody in a city. The journal lies with the character sheet (creation/ways.py), and the player can write in it as well.
"""
from __future__ import annotations

import random
import re

from combat import aspect_versions
from creation.ways import HOW
from . import arts, atlas, courses, dao, manuals, mortal, sect, standing, treasures
from .world import DAY, clock_label, listed

ASKS = re.compile(r"\b(hear|heard|se(?:e|en)|saw|tell|told|news|talk|rumou?rs?|gossip|stor(?:y|ies)|arts?|techniques?)\b", re.I)
FRESH = 7 * DAY  # so long a fight stays before their eyes
SIGHT = 20  # against this, half the level of whoever used it, and 2 more for each step that it is rarer
SHARPER = "Comprehension Through Battle"  # the Insight that gives a second roll
HOLDS, COURT = (0, .6, .3, .1, 0), .15  # how often a library has a manual on something, by its grade, and how much more it shows to whoever stands higher
CITY = 10  # against this, and 2 for each step that it is rarer, they find somebody in a city who has one

TOLD = "(If {name} asks people here what they have seen or heard of, or about arts, then somebody has this to tell: {talk})"
THOUGHT = "({name} has gone through that fight again for an hour, blow by blow, for one thing in it: {what}, as {who} used it. {came} It is {when}. Write where they sit and how they go through it with their hands, {ends}.)"
CAUGHT = "They see now how it is done, and could begin to learn it. What it does: {does} They cannot do it yet: that takes days."
LOST = "It went too fast. They know what it did, and not how."
ALONE = "({name} has worked for {days} at {what}, alone, from what stands in their journal ({source}). {came} It is {when}. {ends})"
ASKED = "({name} has asked in {books} for a manual on {what}, and has told whoever keeps the books there where they came across it. {came} It is {when}. Write whom they ask and how they describe it, {ends}.)"
THERE = {True: "There is one. It is being copied for them, and they can have the copy at {at} for {price}.", False: "There is none, or none that somebody of their standing gets to hear about."}
SOUGHT = "({name} has asked around in {city} for three hours for a manual on {what}. {came} It is {when}. Write whom they ask and what is said, {ends}.)"
BOUGHT = {True: "Somebody has one, and has sold it to them for {price}: the {book}. {about}", False: "People have heard of it. Nobody has one today."}


# What they come across

def in_books(key: str) -> bool:
    """The player can also write down what no book in the Story teaches."""
    return key in {"version": dao.versions(), "art": manuals.teachable(), "way": {way["record"] for way in dao.every().values()}}[manuals.kind_of(key)]


def _subject(key: str) -> dict:
    return manuals.subject(manuals.kind_of(key), key)


def shown(used: list[dict], versions) -> list[str]:
    """What a journal can take from somebody who has used these arts, and walks their Ways in these versions of them. For an art that no book teaches it takes the Way."""
    keys = [art["key"] if art["key"] in manuals.teachable() else art["aspect"] for art in used if art["aspect"]] + [key for key in versions if in_books(key) and _subject(key)["aspect"] in {art["aspect"] for art in used}]
    return [key for key in keys if in_books(key)]


def _awake(scene) -> list[dict]:
    return [one for one in scene.players if not one["state"] and one["body"]["level"]]


def _talk(scene) -> str:
    """One art for the town today, usually of a familiar Way. Once heard, it gives way to no other until tomorrow."""
    if scene.out:
        return ""
    town = scene.city.get("title", scene.land["map"]["town"])
    dice = random.Random(f"{scene.world.reign} {town} {scene.world.now // DAY}")
    if dice.random() < 1 / 2:
        return ""
    mine, met = arts.held(scene.actor), scene.actor["body"]["met"]
    low = {key: art for key, art in manuals.teachable().items() if art["grade"] == 1 and key not in mine}
    near = [key for key, art in low.items() if art["aspect"] in mine or art["aspect"] in met]
    key = dice.choice(near if dice.random() < 2 / 3 and near else list(low))
    return key if key not in met or met[key]["how"] == "heard" and low[key]["name"] in scene.last else ""


def page(scene) -> str:
    """What people here may be talking of today, and where a manual on it may be had."""
    if not (key := _talk(scene)):
        return ""
    this, where = _subject(key), "A manual on it may turn up in a city."
    if _where(scene) == "library":
        where = "The library has a manual on it." if _there(scene, key) else f"The library has none for a disciple of {scene.actor['name']}'s standing."
    talk = "They have just heard of" if key in scene.actor["body"]["met"] else "Somebody here speaks today of"
    return f"{talk} {this['name']}, an art of the {this['of']}. What it does, for you alone: {_does(key)} {where} Let it come up only where people talk, in a boast, a quarrel or a story of somebody it struck. Whoever is asked explains it as one who has seen it or done it. Nobody offers it as a choice."


def asks(scene, words: str) -> str:
    """The talk of the day, when the player's words turn to what people have seen and heard."""
    return TOLD.format(name=scene.actor["name"], talk=talk) if ASKS.search(words) and (talk := page(scene)) else ""


def _noted(one: dict, keys) -> dict:
    return {"type": "got", "text": f"In {one['name']}'s journal: {listed([_subject(key) for key in keys])}"}


def hears(scene, prose: str) -> list[dict]:
    """Ways named in the passage, versions named with them, and the art people speak of here today."""
    named = {way["record"] for name, way in dao.every().items() if name in prose}
    named |= {key for key, row in dao.versions().items() if row["aspect"] in named and row["name"] in prose}
    marks, talk = [], _talk(scene)
    if talk and _subject(talk)["name"] in prose:
        named.add(talk)
    for one in _awake(scene):
        new = named - arts.held(one) - one["body"]["met"].keys()
        for key in new:
            scene.world.bodies.meets(one, key, "heard", scene.place["name"])
        if talk in new:
            marks.append(_noted(one, [talk]))
    return marks


def saw(scene, marks: list[dict], fighters: list[dict], story: str) -> None:
    """What the others have used in a fight goes into the journal of every cultivator who was there, and can be worked out for some days."""
    for one in _awake(scene):
        seen, mine = {}, arts.held(one) | arts.met(one)
        for each in (each for each in fighters if each["id"] != one["id"]):
            keys = shown([art for art in arts.known(each) if art["name"] in story], [row["id"] for row in each["body"]["versions"]])
            seen |= {key: {"who": each["name"], "level": each["body"]["level"], "from": f"{each['name']}, {scene.place['name']}"} for key in keys if key not in mine}
        for key in seen.keys() - one["body"]["met"].keys():
            scene.world.bodies.meets(one, key, "witnessed", seen[key]["from"])
        one["data"]["saw"] = {"until": scene.world.now + FRESH, "of": seen}
        if seen:
            marks.append(_noted(one, seen))


# Getting further with it

def _does(key: str) -> str:
    """What it does, in a sentence or two."""
    return dao.every()[_subject(key)["of"]]["principle"] if manuals.kind_of(key) == "way" else arts.art(key)["text" if manuals.kind_of(key) == "version" else "about"]


def _still(scene) -> dict[str, dict]:
    """What they have before their eyes from the last fight."""
    one = scene.actor
    seen = one["data"].get("saw", {"until": 0})
    return {key: row for key, row in seen["of"].items() if key not in arts.held(one) | arts.met(one)} if seen["until"] > scene.world.now else {}


def _sharper(one: dict) -> bool:
    return any(name == SHARPER for name, _ in one["body"]["insights"])


def hard(key: str, level: int) -> int:
    """What working it out asks for, when somebody of this level has used it."""
    return SIGHT + level // 2 + 2 * (_subject(key)["grade"] - 1)


def with_it(key: str, mine: set[str]) -> set[str]:
    """Whoever has worked out an art of a strange Way could begin on the Way as well."""
    return {key, _subject(key)["aspect"]} - mine if manuals.kind_of(key) == "art" else {key}


def ponder(scene, marks: list[dict], chosen: str) -> tuple[dict, str]:
    """An hour of thinking back on one thing out of the last fight. Each fight gives one such roll."""
    one = scene.actor
    key, row = next((key, row) for key, row in _still(scene).items() if chosen == _thinks(key))
    this = _subject(key)
    roll = mortal.staked(mortal.check(one, "Cultivation", hard(key, row["level"]), "advantage" * _sharper(one)), f"to see how {row['who']} did it: {this['name']}")
    del one["data"]["saw"]
    scene.on_time(marks, "1 hour")
    if roll["passed"]:
        for each in with_it(key, arts.held(one) | arts.met(one)):
            scene.world.bodies.meets(one, each, "seen", row["from"])
        marks.append({"type": "got", "text": f"In {one['name']}'s journal, and open to them now: {this['name']}"})
    return roll, THOUGHT.format(name=one["name"], what=this["name"], who=row["who"], came=CAUGHT.format(does=_does(key)) if roll["passed"] else LOST, when=clock_label(scene.world.now), ends="and then the moment in which they see it" if roll["passed"] else "and where they lose it every time")


def _shut(scene, key: str) -> str:
    """Why they cannot begin to learn this alone now, though it stands open."""
    one, this, kind = scene.actor, _subject(key), manuals.kind_of(key)
    own = this["aspect"] in one["body"]["learned"]
    if kind == "version":
        return (aspect_versions.refused(key, arts.held(one)) or "You can take it up with your next level.") if own else f"It is a version of the {this['of']}, which comes first."
    if own:
        return "It belongs to a Way of yours. Whenever you practise it, you roll twice and keep the better one."
    if one["body"]["level"] < this.get("level", 1):
        return f"It asks for level {this['level']}."
    return "" if arts.spare(one) > 0 else "Not before your next level: you have learned as much as one level holds."


def learn(scene, marks: list[dict], chosen: str) -> tuple[dict, str]:
    """Days alone with a Way that stands open to them, or with an art of a Way that is not theirs. ``chosen`` names it, and after "=" the first art of a new Way."""
    said, _, first = chosen.partition("=")
    one = scene.actor
    key, row = next((key, row) for key, row in _open(one).items() if said == _learns(key))
    this, kind = _subject(key), manuals.kind_of(key)
    dc, die, _ = manuals.against(one, kind, this)
    roll, days = arts.trains(scene, marks, key, dc + (mortal.roll(f"1d{die}")[0] if die else 0))
    mortal.staked(roll, f"{this['name']}, after {days} alone")
    art = manuals.gains(scene, kind, this, key, first, row["how"], row["from"]) if roll["passed"] else arts.art(key, *one["body"]["walks"]) if kind == "art" else None
    if roll["passed"]:
        marks.append(manuals.knows(one, kind, this, art))
    return roll, ALONE.format(name=one["name"], days=days, what=this["name"], source=_came(row), came=manuals.CAME[roll["passed"]].format(does=manuals.shown(kind, this, art)), when=clock_label(scene.world.now), ends=manuals.PASSES[roll["passed"]])


# Asking for a manual

def _where(scene) -> str:
    """Whom they can ask here: the "library" of their sect, or people in a "city". Whoever has no sect also asks where they get their work."""
    unit = (standing.of(scene) or {}).get("unit")
    home = unit and standing.home(scene)
    return "library" if home and unit == "merit" else "city" if home or atlas.here(scene) else ""


def _there(scene, key: str) -> bool:
    """Whether the library has a copy for somebody of their standing."""
    return random.Random(f"{scene.world.reign} {scene.land['key']} {key}").random() < HOLDS[_subject(key)["grade"]] + COURT * sect.of(scene.actor)["court"]


def _costs(key: str, known: bool) -> int:
    """In copper. In a city nobody has looked through it, and the copy that a sect makes is known to be whole."""
    return manuals.price({"data": {"treasure": manuals.written(manuals.kind_of(key), key, "whole"), "known": known}})


def _seeks(scene, key: str) -> dict:
    """What they can do here and now to get a manual on this, or what has come of it already."""
    one, where = scene.actor, _where(scene)
    data, cost = one["data"], _costs(key, False)
    if any(item["data"]["treasure"]["id"] == key for item in manuals.books(scene)):
        return {"note": "You carry a manual on it."}
    if key in data.get("copied", ()):
        return {"note": "The library has had it copied for you. It is for sale where you spend your merit."}
    if not where:
        return {}
    if where == "library":
        return {"note": "The library has nothing on it for somebody of your standing."} if data.get("asked", {}).get(key, -1) >= sect.of(one)["court"] else {"said": _looks(key), "note": "An hour in the library, to ask whether it has a manual on it."}
    if data.get("sought", {}).get(key, -DAY) + DAY > scene.world.now:
        return {"note": "Nobody here has a manual on it today."}
    if data["coin"] < cost:
        return {"note": f"A manual on it would cost you {mortal.coins(cost)} here."}
    return {"said": _looks(key), "note": f"Three hours of asking around, and {manuals.best(one, manuals.SEEKS)} against {_rare(key)}. Whoever has a manual on it wants {mortal.coins(cost)}, and nobody has looked through it."}


def _rare(key: str) -> int:
    return CITY + 2 * _subject(key)["grade"]


def seek(scene, marks: list[dict], chosen: str) -> tuple[dict | None, str]:
    """Ask for a manual: in the library of their sect, which has one or not, or in a city, for a roll and a price."""
    one, world = scene.actor, scene.world
    key = next(key for key in _closed(one) if chosen == _looks(key))
    this, data, kind = _subject(key), one["data"], standing.of(scene)
    if _where(scene) == "library":
        scene.on_go(marks, kind["books"])
        scene.on_time(marks, "1 hour")
        if there := _there(scene, key):
            data["copied"] = [*data.get("copied", []), key]
            marks.append({"type": "got", "text": f"At {kind['at']} now: a fair copy of a manual on {this['name']}"})
        else:
            data["asked"] = {**data.get("asked", {}), key: sect.of(one)["court"]}
        return None, ASKED.format(name=one["name"], books=kind["books"], what=this["name"], when=clock_label(world.now), ends="and what the copy looks like" if there else "and how the answer sounds",
                                  came=THERE[there].format(at=kind["at"], price=standing.says(scene, standing.cost(scene, _costs(key, True)))))
    roll = mortal.staked(mortal.check(one, manuals.best(one, manuals.SEEKS), _rare(key)), f"to find a manual on {this['name']}")
    scene.on_time(marks, "3 hours")
    data["sought"] = {**data.get("sought", {}), key: world.now}
    came = BOUGHT[False]
    if roll["passed"]:
        book, cost = treasures.made(manuals.passed_on(mortal.chance, manuals.kind_of(key), key)), _costs(key, False)
        scene.on_coin(marks, one["name"], f"-{cost} CC", f"for the {book['name']}")
        world.learns([one["id"]], treasures.lay(world, book, one["id"], scene.land["key"]))
        marks.append({"type": "got", "text": f"{one['name']} now carries: {book['name']}"})
        came = BOUGHT[True].format(price=mortal.coins(cost), book=book["name"], about=book["about"])
    return roll, SOUGHT.format(name=one["name"], city=world.thing(world.town(scene.place["id"]))["name"], what=this["name"], came=came, when=clock_label(world.now), ends="and how it changes hands" if roll["passed"] else "and who has sent them to the next door")


# What is shown

def _rows(one: dict) -> dict[str, dict]:
    return {key: row for key, row in one["body"]["met"].items() if in_books(key) and key not in arts.held(one)}


def _open(one: dict) -> dict[str, dict]:
    return {key: row for key, row in _rows(one).items() if key in arts.met(one)}


def _closed(one: dict) -> dict[str, dict]:
    return {key: row for key, row in _rows(one).items() if key not in arts.met(one)}


def _came(row: dict) -> str:
    return ": ".join(filter(None, (HOW[row["how"]], row["from"])))


_thinks, _learns, _looks = (lambda key, said=said: said.format(_subject(key)["name"]) for said in ("Think back on {}", "Learn {} alone", "Look for a manual on {}"))


def view(scene) -> dict | None:
    """The journal, for whoever has qi: their Ways, what stands open, what does not, what can still be worked out from the last fight, and what the player has written."""
    one, still = scene.actor, _still(scene)
    has, walks = one["body"], one["body"]["walks"] if one["body"]["level"] else ()
    if not has["level"]:
        return None
    row = lambda key, each: {"name": (said := _subject(key)["name"])[0].upper() + said[1:], "about": _does(key), "from": _came(each)}

    def ready(key: str) -> dict:
        kind, shut = manuals.kind_of(key), _shut(scene, key)
        return {"shut": shut} if shut else {"shut": "", "said": _learns(key), "dc": manuals.shown_dc(one, kind, _subject(key))[0], "days": one["data"].get("halves", {}).get(key, 0),
                                            "firsts": [arts.art(each, *walks) for each in scene.world.bodies.first(one, key)] if kind == "way" else []}

    return {"ways": [{"name": name, "version": next((each["name"] for each in has["versions"] if each["group"] == name), ""), "open": [each["name"] for each in arts.open_to(one) if each["aspect"] == way["record"]]} for name, way in dao.every().items() if way["record"] in has["learned"]],
            "open": [row(key, each) | ready(key) for key, each in _open(one).items()], "closed": [row(key, each) | _seeks(scene, key) for key, each in _closed(one).items()],
            "fight": [{"said": _thinks(key), "name": _subject(key)["name"], "who": each["who"], "about": _does(key), "dc": hard(key, each["level"])} for key, each in still.items()], "twice": _sharper(one),
            "work": courses.due(one), "notes": scene.world.bodies.notes(one)}


def meant(scene) -> dict[str, tuple[str, str, str]]:
    """What the player's own words can take up of it: the kind of turn, the words that name it, and what it asks for."""
    now = view(scene) or {"fight": [], "open": [], "closed": []}
    return ({one["said"]: ("ponder", f"{one['name']} {one['who']} think back remember fight work out", "1 hour, and a roll") for one in now["fight"]}
            | {one["said"]: ("learn", f"{one['name']} learn practise", "days, and a roll") for one in now["open"] if not one["shut"]}
            | {one["said"]: ("seek", f"{one['name']} library manual book", one["note"]) for one in now["closed"] if "said" in one})
