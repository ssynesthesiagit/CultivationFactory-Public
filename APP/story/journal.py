"""The cultivation journal: every Way, version of a Way and art that a cultivator has come across, and how they get further with it.

It fills itself. What somebody has shown them or a true book has told them stands open: they can learn it alone, or take it up with the next level if it is a version of a Way of theirs. What they have only heard
of, or seen in a fight, does not. Out of each fight they can work out one thing by thinking back, which seldom comes to anything. For the rest there may be a manual,
in the library of their sect or with somebody in a city. The journal lies with the character sheet (creation/ways.py), and the player can write in it as well.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
import random
import re

from combat import aspect_versions
from creation.ways import HOW
from combat import manuals as library
from . import arts, atlas, courses, dao, families, libraries, manuals, masterworks, mortal, standing, tongues
from .world import DAY, clock_label, listed

ASKS = re.compile(r"\b(hear|heard|se(?:e|en)|saw|tell|told|news|talk|rumou?rs?|gossip|stor(?:y|ies)|arts?|techniques?|books?|reading|library|house|manuals?)\b", re.I)
TEXTS = re.compile(r"\b(arts?|techniques?|books?|texts?|scrolls?|manuals?|tablets?|scriptures?|(?:learn|teach)\w*|taught)\b", re.I)
NAMED = 6  # texts that somebody may know of when they are asked
FRESH = 7 * DAY  # so long a fight stays before their eyes
SIGHT = 20  # against this, half the level of whoever used it, and 2 more for each step that it is rarer
SHARPER = "Comprehension Through Battle"  # the Insight that gives a second roll
CITY = 10  # against this, and 2 for each step that it is rarer, they find somebody in a city who has one

TOLD = "(If {name} asks people here what they have seen or heard of, or about arts, then somebody has this to tell: {talk})"
KEPT = "(If {name} asks for a way to do something or for a book on it: of all the texts that can be had in this land, these come closest.\n{rows}\nWhoever is asked and could know calls the one that fits by its name, says in their own words what people tell of it, and in which library it stands. If none of them does what is asked for, nobody here has heard of a text that does.)"
THOUGHT = "({name} has gone through that fight again for an hour, blow by blow, for one thing in it: {what}, as {who} used it. {came} It is {when}. Write where they sit and how they go through it with their hands, {ends}.)"
CAUGHT = "They see now how it is done, and could begin to learn it. What it does: {does} They cannot do it yet: that takes days."
LOST = "It went too fast. They know what it did, and not how."
ALONE = "({name} has worked for {days} at {what}, alone, from what stands in their journal ({source}). {came} It is {when}. {ends})"
ASKED = "({name} has asked in {books} for a manual on {what}, and has told whoever keeps the books there where they came across it. {came} It is {when}. Write whom they ask and how they describe it, {ends}.)"
SOUGHT = "({name} has asked around in {city} for three hours for a manual on {what}. {came} It is {when}. Write whom they ask and what is said, {ends}.)"


# What they come across

def in_books(key: str) -> bool:
    """The player can also write down what no book in the Story teaches."""
    return key in {"techniques": library.techniques(), "version": dao.versions(), "art": manuals.teachable(), "way": {way["record"] for way in dao.every().values()}}[manuals.kind_of(key)]


def _subject(key: str) -> dict:
    return manuals.subject(manuals.kind_of(key), key)


def shown(used: list[dict], versions) -> list[str]:
    """What a journal can take from somebody who has used these arts, and walks their Ways in these versions of them. For an art that no book teaches it takes the Way."""
    keys = [art["key"] if art["key"] in manuals.teachable() or art["key"] in library.techniques() else art["aspect"] for art in used if art["aspect"]] + [key for key in versions if in_books(key) and _subject(key)["aspect"] in {art["aspect"] for art in used}]
    return [key for key in keys if in_books(key)]


def _awake(scene) -> list[dict]:
    return [one for one in scene.players if not one["state"] and one["body"]["level"]]


def _titles(spec):
    if "book" in spec:
        return []  # a handwritten book opens in the reader’s journal on reading
    if spec["teaches"] == "techniques":
        return [row["id"] for row in library.books()[spec["id"]]["techniques"]]
    return [spec["id"]] if spec["teaches"] == "art" else []


def _talk(scene) -> str:
    """One art for the town today, usually of a familiar Way. Once heard, it gives way to no other until tomorrow."""
    if scene.out or not tongues.follows(scene):
        return ""
    town = scene.city.get("title", scene.land["map"]["town"])
    dice = random.Random(f"{scene.world.reign} {town} {scene.world.now // DAY}")
    if dice.random() < 1 / 2:
        return ""
    mine, met = arts.held(scene.actor), _rows(scene.actor)
    local = [lib for lib in libraries.nearby(scene) if lib["kind"] != "shelf"]
    lib = libraries.here(scene) or (dice.choice(local) if local else dice.choice(list(libraries._houses(scene.land["key"]).values())))
    low = [key for spec in libraries.shelf(scene.world, lib, 1) for key in _titles(spec) if key not in mine]
    if not low:
        return ""
    key = dice.choice(low)
    return key if key not in met or met[key]["how"] == "heard" and _subject(key)["name"] in scene.last else ""


def page(scene) -> str:
    """What people here may be talking of today, and where a manual on it may be had."""
    sign = masterworks.sign(scene) if tongues.follows(scene) else ""
    if not (key := _talk(scene)):
        return sign
    this = _subject(key)
    where = "A keeper can tell them where to find a manual on it."
    talk = "They have just heard of" if key in _rows(scene.actor) else "Somebody here speaks today of"
    return (sign + " " if sign else "") + f"{talk} {this['name']}, an art of the {this['of']}. What it does, for you alone: {_does(key)} {where} Let it come up only where people talk, in a boast, a quarrel or a story of somebody it struck. Whoever is asked explains it as one who has seen it or done it. Nobody offers it as a choice."


def asks(scene, words: str) -> str:
    """The talk of the day, when the player's words turn to what people have seen and heard, and the texts that there are, when they ask for one."""
    if not tongues.follows(scene):
        return ""
    talk = TOLD.format(name=scene.actor["name"], talk=talk) if ASKS.search(words) and (talk := page(scene)) else ""
    scene.texts = _kept(scene, words) if TEXTS.search(words) else {}
    rows = "\n".join(f"- {_subject(key)['name']}, of the {_subject(key)['of']}: {_does(key)} It stands in {lib['title']}, {lib['town']}." for key, lib in scene.texts.items())
    return "\n".join(filter(None, (talk, rows and KEPT.format(name=scene.actor["name"], rows=rows))))


def _stems(text: str) -> set[str]:
    return {word[:5] for word in re.findall(r"[a-z]{4,}", text.lower())}


@lru_cache(maxsize=1)
def _told() -> dict[str, set[str]]:
    return {key: _stems(f"{row['name']} {row['of']} {_does(key)}") for key, row in (manuals.teachable() | {key: _subject(key) for key in library.techniques()}).items()}


@lru_cache(maxsize=1)
def _spread() -> Counter:
    return Counter(stem for stems in _told().values() for stem in stems)


def _kept(scene, words: str) -> dict[str, dict]:
    """Texts that stand on a shelf of this land: first those that speak of what is asked for, then what is kept nearby."""
    town, ruins, sought, spread = families.town(scene), scene.world.setting("ruins", []), _stems(words), _spread()
    mine, most, rows = arts.held(scene.actor), manuals._step(scene.actor["body"]["level"])[0] + 1, {}
    for lib in sorted(libraries.every(scene.land["key"], scene.world.seed).values(), key=lambda lib: lib["town"] != town):
        for floor in range(1, len(lib["floors"]) + 1) if lib["town"] not in ruins else ():
            for spec in libraries.shelf(scene.world, lib, floor):
                for key in _titles(spec):
                    if key not in mine and _subject(key)["grade"] <= most:
                        rows.setdefault(key, lib)
    fits = lambda key: sum(1 / spread[stem] for stem in sought & _told()[key])
    return {key: rows[key] for key in sorted(rows, key=lambda key: (-fits(key), rows[key]["town"] != town))[:NAMED]}


def _noted(one: dict, keys) -> dict:
    return {"type": "got", "text": f"In {one['name']}'s journal: {listed([_subject(key) for key in keys])}"}


def _lead(scene, one, key, how, source):
    # The sheet's Ways journal only takes Aspects, versions and talents.
    if key in library.techniques():
        one["data"].setdefault("heard", {})[key] = {"how": how, "from": source}
    else:
        scene.world.bodies.meets(one, key, how, source)


@lru_cache(maxsize=1)
def _by_word():
    index = {}
    for key, move in library.techniques().items():
        word = max(re.findall(r"\w+", move["name"]), key=len)
        index.setdefault(word, []).append((key, move["name"]))
    return index


def hears(scene, prose: str) -> list[dict]:
    """Ways named in the passage, versions named with them, and the art people speak of here today."""
    named = {way["record"] for name, way in dao.every().items() if name in prose}
    named |= {key for key, row in dao.versions().items() if row["aspect"] in named and row["name"] in prose}
    marks, talk = [], _talk(scene)
    if talk and _subject(talk)["name"] in prose:
        named.add(talk)
    texts = [key for key in scene.texts if _subject(key)["name"] in prose]
    named.update(texts)
    named.update(key for word in set(re.findall(r"\w+", prose)) for key, title in _by_word().get(word, ()) if title in prose)
    for one in _awake(scene):
        if not tongues.follows(scene.beside(one["id"])):
            continue
        new = named - arts.held(one) - _rows(one).keys()
        for key in new:
            _lead(scene, one, key, "heard", scene.place["name"])
        if heard := [key for key in dict.fromkeys((talk, *texts)) if key in new]:
            marks.append(_noted(one, heard))
        for key in texts:
            if scene.texts[key]["title"] in prose:  # and where it stands
                one["data"].setdefault("texts", {}).setdefault(key, libraries.stands(scene, key, scene.texts[key]))
                scene.world.change(one["id"], data=one["data"])
    return marks


def saw(scene, marks: list[dict], fighters: list[dict], story: str) -> None:
    """What the others have used in a fight goes into the journal of every cultivator who was there, and can be worked out for some days."""
    for one in _awake(scene):
        seen, mine = {}, arts.held(one) | arts.met(one)
        for each in (each for each in fighters if each["id"] != one["id"]):
            keys = shown([art for art in arts.known(each) if art["name"] in story], [row["id"] for row in each["body"]["versions"]])
            seen |= {key: {"who": each["name"], "level": each["body"]["level"], "from": f"{each['name']}, {scene.place['name']}"} for key in keys if key not in mine}
        for key in seen.keys() - _rows(one).keys():
            _lead(scene, one, key, "witnessed", seen[key]["from"])
        one["data"]["saw"] = {"until": scene.world.now + FRESH, "of": seen}
        if seen:
            marks.append(_noted(one, seen))


# Getting further with it

def _does(key: str) -> str:
    """What it does, in a sentence or two."""
    if key in library.techniques():
        return _subject(key)["says"]
    return dao.every()[_subject(key)["of"]]["principle"] if manuals.kind_of(key) == "way" else arts.art(key)["text" if manuals.kind_of(key) == "version" else "about"]


def _still(scene) -> dict[str, dict]:
    """What they have before their eyes from the last fight."""
    one = scene.actor
    seen = one["data"].get("saw", {"until": 0})
    return {key: row for key, row in seen["of"].items() if key not in library.techniques() and key not in arts.held(one) | arts.met(one)} if seen["until"] > scene.world.now else {}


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
    if not manuals.allows(one, this["aspect"], taught=one["body"]["met"][key]["how"] == "taught"):
        return "It does not go with your path."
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
    voice = ""
    if roll["passed"]:
        marks.append(manuals.knows(one, kind, this, art))
        for title, read in one["data"].get("fragments", {}).items():
            for part in read:
                spec = masterworks.drawn(scene.world.reign)[title, part]["spec"]
                if spec["id"] == key and manuals.name(spec) == row["from"]:
                    voice = " " + masterworks.study(scene, marks, spec)
    return roll, ALONE.format(name=one["name"], days=days, what=this["name"], source=_came(row), came=manuals.CAME[roll["passed"]].format(does=manuals.shown(kind, this, art)) + voice, when=clock_label(scene.world.now), ends=manuals.PASSES[roll["passed"]])


# Asking for a manual

def _where(scene):
    if libraries.here(scene):
        return "library"
    if atlas.here(scene):
        return "city"
    if standing.of(scene) and standing.home(scene):
        return "library" if scene.rank == "disciple" else "city"
    return ""


def _seeks(scene, key):
    data, where = scene.actor["data"], _where(scene)
    if any(item["data"]["treasure"]["id"] == library.techniques().get(key, {}).get("book", key) for item in manuals.books(scene)):
        return {"note": "You carry a manual on it."}
    if row := data.get("texts", {}).get(key):
        return {"note": row["note"]}
    if not where:
        return {}
    if data.get("sought", {}).get(key, -DAY) + DAY > scene.world.now:
        return {"note": "Nobody could tell you today."}
    return {"said": _looks(key), "note": "An hour with the keeper." if where == "library" else f"Three hours of asking around, {manuals.best(scene.actor, manuals.SEEKS)} against {_rare(key)}."}


def _rare(key: str) -> int:
    return CITY + 2 * _subject(key)["grade"]


def seek(scene, marks: list[dict], chosen: str) -> tuple[dict | None, str]:
    """The keeper knows the shelves. Elsewhere the character needs a lead."""
    one, world = scene.actor, scene.world
    key = next(key for key in _closed(one) if chosen == _looks(key))
    what, data, roll = _subject(key)["name"], one["data"], None
    if _where(scene) == "library":
        if not libraries.here(scene):
            scene.on_go(marks, standing.of(scene)["books"])
        scene.on_time(marks, "1 hour")
        prompt = ASKED
    else:
        roll = mortal.staked(scene.check(manuals.best(one, manuals.SEEKS), _rare(key), words="ask around"), f"to find a manual on {what}")
        scene.on_time(marks, "3 hours")
        prompt = SOUGHT
    came = "Nobody here can tell them today."
    if (not roll or roll["passed"]) and (row := libraries.find(scene, key)):
        data.setdefault("texts", {})[key] = row
        came = row["note"]
        marks.append({"type": "got", "text": f"{what}: {came}"})
    else:
        data.setdefault("sought", {})[key] = world.now
    return roll, prompt.format(name=one["name"], books=scene.place["name"], city=world.thing(world.town(scene.place["id"]))["name"], what=what, came=came, when=clock_label(world.now), ends="and the directions they give" if key in data.get("texts", {}) else "and where the trail runs out")


# What is shown

def _rows(one: dict) -> dict[str, dict]:
    held = arts.held(one)
    return {key: row for key, row in (one["body"]["met"] | one["data"].get("heard", {})).items() if key not in held and in_books(key)}


def _open(one: dict) -> dict[str, dict]:
    return {key: row for key, row in _rows(one).items() if key in arts.met(one)}


def _closed(one: dict) -> dict[str, dict]:
    return {key: row for key, row in _rows(one).items() if key not in arts.met(one)}


def _came(row: dict) -> str:
    return ": ".join(filter(None, (HOW[row["how"]], row["from"])))


_thinks, _learns, _looks = (lambda key, said=said: said.format(_subject(key)["name"]) for said in ("Think back on {}", "Learn {} alone", "Look for a manual on {}"))


def memories(scene):
    rows = [row for party in scene.world.sagas.get("met", {}).values() for row in party if scene.actor["id"] in row["who"]]
    rows.extend(scene.actor["data"].get("webs", {}).get("memories", []))
    return [dict(name=f"Day {row['day']}, {row['place']}", about=row["text"]) for row in sorted(rows, key=lambda row: row["day"])]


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

    read = [manuals.describe(has["written"][key]) if key in has.get("written", {}) else _subject(key) for key in has.get("books", ())]
    return {"books": [{"name": book["name"], "about": book["says"]} for book in read],
            "jade": [{"name": title, "about": note} for title, note in one["data"].get("jade_notes", {}).items()],
            "tablets": masterworks.journal(scene), "scriptures": [{"name": dao.methods()[key]["name"], "about": dao.methods()[key]["text"], "from": place} for key, place in one["data"].get("scriptures", {}).items()],
            "ways": [{"name": name, "version": next((each["name"] for each in has["versions"] if each["group"] == name), ""), "open": [each["name"] for each in arts.open_to(one) if each["aspect"] == way["record"]]} for name, way in dao.every().items() if way["record"] in has["learned"]],
            "open": [row(key, each) | ready(key) for key, each in _open(one).items()], "closed": [row(key, each) | _seeks(scene, key) for key, each in _closed(one).items()],
            "fight": [{"said": _thinks(key), "name": _subject(key)["name"], "who": each["who"], "about": _does(key), "dc": hard(key, each["level"])} for key, each in still.items()], "twice": _sharper(one),
            "work": courses.due(one), "notes": scene.world.bodies.notes(one)}


def meant(scene) -> dict[str, tuple[str, str, str]]:
    """What the player's own words can take up of it: the kind of turn, the words that name it, and what it asks for."""
    now = view(scene) or {"fight": [], "open": [], "closed": []}
    return ({one["said"]: ("ponder", f"{one['name']} {one['who']} think back remember fight work out", "1 hour, and a roll") for one in now["fight"]}
            | {one["said"]: ("learn", f"{one['name']} learn practise", "days, and a roll") for one in now["open"] if not one["shut"]}
            | {one["said"]: ("seek", f"{one['name']} library manual book", one["note"]) for one in now["closed"] if "said" in one})
