"""Books that teach, and people who do: finished techniques, an art, a whole Way, a version of one or a scripture, out of somebody's hands or from what they have left behind.

A book is a treasure (treasures.py), and its ``treasure`` says what it teaches and in what state it is: whole, torn or false. Nobody sees that
from outside. Whoever looks through it may find out, and whoever learns from it does. The missing leaves of a torn one lie in some city, and a
false one leaves something in the body. What the dead have left (``dead.md``) lies in the places on no map. It is whole, and it brings a debt.

What an art or a scripture does is the Bible's, and so is how one is learned: an art of a Way that is one's own is practised like any other, one
of another Way is had exactly as the book gives it, and that Way stands open from then on (journal.py), a Way is opened with its first art, and a scripture takes
the place of the last one. What describes a version of a Way only has to be read: it can be taken up with the next level.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import random
import re

from canonical_catalog.service import CanonicalCatalogAuthorityService
from character_creation import feature_choices
from combat import aspect_versions, manuals as library
from factory_authoring import path_access
from path_keys import BY_NAME
from . import arts, atlas, dao, insight, mind, mortal, scars, sect, treasures
from .world import DAY, DEEP, clock_label

HERE = Path(__file__).parent
STATES = {"whole": 5, "torn": 3, "false": 2}
KINDS = {"techniques": 9, "method": 2, "way": 1, "art": 3, "version": 1}
LEFT = {"techniques": 6, "method": 1, "way": 2, "art": 2, "version": 1}  # what the dead leave
VALUE = {"techniques": (0, 75, 300, 1500, 7500), "method": (40, 200, 800, 4000, 40000), "way": (0, 160, 640, 2500, 12000), "art": (0, 60, 240, 1200, 6000), "version": (0, 100, 400, 1800, 9000)}  # gold taels for a whole one that is known to be whole, by its grade
UNREAD, WORTH = 1 / 2, {"whole": 1, "torn": 1 / 3, "false": 1 / 10}
LEVELS = {1: (1, 11), 5: (2, 22), 10: (3, 24), 15: (4, 26)}  # the least level of an art: its grade, and what it is rolled against by whoever has not opened its Way
TORN = 4  # so much harder with leaves missing
LOOKS, SEEKS = ("Cultivation", "History", "Investigation"), ("Investigation", "Persuasion")
FINDS = 12  # against this, where the missing leaves are
OWES = 60 * DAY  # so long the dead wait
TEACHES = 3  # arts that somebody offers to teach
PORES = 2  # days with a version of a Way, until it is understood
SHARED = 1 / 3  # how often a sect has copied a version of one of their Ways for its disciples
FAIR = "A fair copy, made for whoever has paid. {What} stands in it in the same hand from the first leaf to the last, and inside the cover are the names of all who had it before and gave it back."
UNKNOWN = "Nobody here knows whether it is whole and true."

LOOKED = "({name} goes through {book} leaf by leaf for two hours. {came} It is {when}. Write what the leaves look like, whose hands have been on them, {ends}.)"
MENDED = "({name} asks for the missing leaves of {book} in {city}, for three hours. {came} It is {when}. Write whom they ask and what is said, {ends}.)"
READ = "({name} has spent {days} with {book} open before them, in the hours nobody else wanted. {came}{state} It is {when}. {ends})"
TAUGHT = "({teacher} has spent {days} teaching {name} {what}. {came} It is {when}. Write the days in passing, how {teacher} teaches and what they will not say twice, {ends}.)"
CAME = {True: "It comes when they call it now: {does}", False: "It will not come yet. What it would do: {does}"}
ENDS = {True: "and then the first time it comes right", False: "and then the best attempt, and how near it was"}
PASSES = {True: "Write the days in passing, what the practice did to the body and who complained of it, and then the first time it comes right.",
          False: "Write the days in passing, what the practice did to the body and who has been watching, and then the best attempt, and how near it was."}
OPENED = "What they understand now is another way to walk the {of}, {name}, and where it leaves the road that everybody takes: {does} They do not walk it yet. It can be taken up when the body next gives way, with a new level."
READS = "Write the days in passing, what they say under their breath by now, and then the moment in which they see how it goes."
BREAKS = "Write the days in passing, how sure of it they were by the second evening, and then the last leaf."
TURNED = {True: "The body has let go of the {old} and is carried by the {new} now. How that one goes: {says} It does this: {holds}.", False: "The body has gone back to the {old} every night, and is worn out by it. The {new} has to wait for a week."}
WOKE = {True: "On the last morning the body opens. For the first time a heat in {name} moves when told; it hurts, and nobody could mistake it.", False: "The body stays shut, and is worn out."}
SEEN = "On the last day but one the body balks at a line and will not do it. The line is wrong, and so is everything that follows from it: the book is false, and {name} has seen it in time. Nothing in it can be learned."
FALSE = "They have it by heart now, and it is false. {harm} That stays in the body."


# What there is to learn

@lru_cache(maxsize=1)
def teachable() -> dict[str, dict]:
    """Every art that can stand in a book: whoever has come far enough can do it, and it asks nothing of them."""
    ways, asks = {way["record"]: way for way in dao.every().values()}, {row["acquisition"].get("talent_id") for row in feature_choices.contracts().values() if row.get("acquisition")}
    rows = [row for row in CanonicalCatalogAuthorityService(mortal.APP).list_talents()["records"] if not row.get("automatic_grant") and not row.get("background_only") and row["selection_disposition"] == "ORDINARY"
            and {each["kind"] for each in row["typed_constraints"] or []} <= {"minimum_cl", "owning_aspect"} and row["canonical_talent_id"] not in asks and row["owning_canonical_aspect_id"] in ways]
    return {row["canonical_talent_id"]: {"name": arts.titled(row["display_name"]), "level": (least := row["minimum_cl"] or 1), "aspect": (way := ways[row["owning_canonical_aspect_id"]])["record"],
                                         "grade": max(_step(least)[0], way["grade"] * (way["grade"] > 1)), "dc": _step(least)[1], "of": way["name"]} for row in rows}


def _step(level: int) -> tuple[int, int]:
    return LEVELS[max(least for least in LEVELS if least <= max(1, level))]


def kind_of(key: str) -> str:
    return "techniques" if key.startswith("manual.") else "version" if key.startswith("version.") else "way" if key.startswith("tianxia.aspect.") else "art"


@lru_cache(maxsize=1)
def _ways():
    return {row["record"]: row for row in dao.every().values()}


def describe(book):
    ways = [_ways()[key] for key in library.ways(book)]
    grade, dc = _step(book["cl"])
    names = [row["name"] for row in book["techniques"]]
    titles = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]
    by = f" By {book['by']}." if "by" in book else ""
    words = f"On this sheet, {titles}." if book.get("form") == "paper" else f"It teaches {titles}, and asks for level {book['cl']}."
    return {**book, "of": " and the ".join(row["name"] for row in ways), "level": book["cl"],
            "grade": max(grade, *(way["grade"] for way in ways)), "dc": dc,
            "says": f"{book['about']}{by} {words} {book.get('fights', '')}".strip()}


def teaching(spec):
    return describe(spec["book"]) if "book" in spec else subject(spec["teaches"], spec["id"])


def sheet(spec):
    return {"manuals": [spec]} if "book" in spec else None


@lru_cache(maxsize=None)
def subject(kind: str, key: str) -> dict:
    """What a book teaches: its name, how rare it is, the Aspect or the path it belongs to, and a sentence that says so."""
    if kind == "techniques":
        if key in library.techniques():
            move = library.techniques()[key]
            book = subject(kind, move["book"])
            return book | {"name": move["name"], "aspect": move["aspect"], "level": move["cl"], "says": f"{move['says']} It is in {book['name']}."}
        return describe(library.books()[key])
    if kind == "art":
        this = teachable()[key]
        return {**this, "says": f"It teaches {this['name']}, an art of the {this['of']}{f', to whoever has come as far as level {this["level"]}' if this['level'] > 1 else ''}."}
    if kind == "way":
        way = next(way for way in dao.every().values() if way["record"] == key)
        return {"name": f"the {way['name']}", "grade": way["grade"], "aspect": key, "of": way["name"], "says": f"It opens the {way['name']} with a first art of it for whoever walks a path that allows it."}
    if kind == "version":
        this = dao.versions()[key]
        return {**this, "name": f"{this['name']} of the {this['of']}", "says": f"It describes how some walk the {this['of']}, and nobody else does: {arts.art(key)['text']}"}
    method = dao.methods()[key]
    walks, several, (both, rest, times) = " and ".join(method["paths"]), len(method["paths"]) > 1, ("both", "other", "three") if method["takes"] == 3 else ("all three", "others", "five")
    return {"name": f"the {method['name']}", "grade": method["grade"], "paths": method["paths"], "says": f"It is a scripture for {walks}: " + (
        f"a mortal who wakes by it walks {both} from the first day, and whoever walks one already takes up the {rest} with it. Every level takes {times} times as much by it, on each path." if several else "a mortal can wake by it, and whoever walks that path already can go over to it.")}


@lru_cache(maxsize=None)
def _every(kind: str, grade: int) -> list[str]:
    keys = library.books() if kind == "techniques" else teachable() if kind == "art" else [way["record"] for way in dao.every().values()] if kind == "way" else dao.versions() if kind == "version" else dao.methods()
    return [key for key in keys if (row := subject(kind, key))["grade"] == grade and row.get("form") != "slip"]


@lru_cache(maxsize=1)
def _copies() -> dict[str, dict]:
    """The kinds of copies that go from hand to hand: what one looks like, and what is found in it when it is whole, torn or false."""
    rows = re.findall(r"^## (.+)\n(.+)\n- (.+)\n- (.+)\n- (.+)\n- (.+)$", (HERE / "manuals.md").read_text(encoding="utf-8"), re.M)
    return {title: {"about": about, "whole": whole, "torn": torn, "false": false, "harm": harm} for title, about, whole, torn, false, harm in rows}


@lru_cache(maxsize=1)
def _dead() -> dict[str, dict]:
    rows = re.findall(r"^## (.+) \| (.+) \| (.+)\n(.+)\nLeft: (.+)\nVoice: \"(.+)\"\nAsks: (.+)\nElse: (.+)$", (HERE / "dead.md").read_text(encoding="utf-8"), re.M)
    return {name: {"lean": {"she": "f", "he": "m"}.get(says, ""), "land": land, "about": about, "left": left, "voice": voice, "asks": asks, "else": other} for name, says, land, about, left, voice, asks, other in rows}


# A book as a treasure

def written(kind: str, key: str, state: str, **more) -> dict:
    """``copy``: the kind of copy that it is (``manuals.md``), or ``of``: who among the dead has left it."""
    return {"kind": "manual", "teaches": kind, "id": key, "aspect": subject(kind, key).get("aspect"), "state": state, **more}


def of(item: dict) -> dict:
    return teaching(item["data"]["treasure"])


def name(this: dict) -> str:
    what = teaching(this)["name"]
    if "book" in this:
        pages = len(this["book"]["techniques"])
        if this["original"]:
            return f"{what} · Original (Loose Sheet)" if this["copy"] == "Loose Sheet" else f"{what} (Original)"
        return f"{what} · {pages} page{'s' if pages > 1 else ''} ({this['copy']})"
    if "of" in this and teaching(this).get("form") == "paper":
        return f"{what} · From {this['of']} (Loose Sheet)"
    if "work" in this:
        return f"{this['work']}, piece {this['part']}: {what}"
    if this["teaches"] == "techniques" and "copy" in this:
        return f"{what} ({this['copy']})"
    return f"Legacy of {this['of']}: {what[0].upper() + what[1:]}" if "of" in this else f"{this['copy']} of {what}"


def about(data: dict) -> str:
    """What everybody who holds it sees and knows of it."""
    spec = data["treasure"]
    this = teaching(spec)
    if "of" in spec:
        dead = _dead()[spec["of"]]
        return f"{dead['about']} {dead['left'].format(what=this['name'])} {this['says']} It is whole. Whoever learns from it owes {spec['of']} this: {dead['asks'].rstrip('.')}."
    if "book" in spec or spec["copy"] == "Loose Sheet":
        return this["says"] + ("" if data.get("known") else " " + UNKNOWN)
    if spec["copy"] in ("Jade Slip", "Jade Tablet"):
        seal = f" The seal asks for {spec['seal']}." if "seal" in spec else ""
        state = (" It is false." if spec["state"] == "false" else " It is whole and true.") if data.get("known") else " Nobody has tested it."
        return f"Lay the jade against the brow and send qi into it.{seal} {this['says']}{state}"
    if spec["copy"] not in _copies():
        return f"{FAIR.format(What=this['name'][0].upper() + this['name'][1:])} {this['says']}"
    copy = _copies()[spec["copy"]]
    state = f"{copy[spec['state']].format(city=data.get('leaves', 'some city'))} {dict(whole='It is whole and true.', torn='Leaves are missing.', false='It is false.')[spec['state']]}" if data.get("known") else UNKNOWN
    return f"{copy['about'].format(what=this['name'])} {this['says']} {state}"


def price(item: dict) -> int:
    """In copper cash. What nobody has looked through is worth half, and what is known to be torn or false far less."""
    spec = item["data"]["treasure"]
    return round(100 * _worth(spec) * (WORTH[spec["state"]] if item["data"].get("known") else UNREAD))


def _worth(spec: dict) -> float:
    this = teaching(spec)
    value = VALUE[spec["teaches"]][this["grade"]]
    if spec["teaches"] == "techniques":
        return value * len(this["techniques"]) / (2 if this.get("form") == "legacy" else 3)
    return value


# Chances by place, in order of form. A title with no land is at home everywhere.
FORMS = ("paper", "half", "book", "legacy")
WEIGHTS = {"shop": (4, 3, 4, 0.2), "field": (4, 3, 2, 0.5), "ruin": (3, 3, 2, 3),
           "heir": (1, 1, 2, 6), "shelf": (0.1, 0.2, 8, 1), "upper": (0.1, 0.2, 3, 6)}


@lru_cache(maxsize=512)
def _pools(keys, land):
    books = library.books()
    local = [key for key in keys if books[key].get("land") == land]
    common = [key for key in keys if "land" not in books[key]]
    def grouped(pool):
        return [[key for key in pool if books[key].get("form", "book") == form] for form in FORMS]
    home = local or common
    return grouped(home) if home and len(home) < len(keys) else None, grouped(keys)


def choose(dice, keys, land, place, ways=()):
    home, all_books = _pools(tuple(keys), land)
    pools = home if home and dice.random() < .75 else all_books
    available = [pool for pool in pools if pool]
    weights = [weight if pool else 0 for weight, pool in zip(WEIGHTS[place], pools)]
    pool = available[0] if len(available) == 1 else dice.choices(pools, weights)[0]
    if ways:
        own = [key for key in pool if any(_ways()[way]["name"] in ways for way in library.ways(library.books()[key]))]
        if own and dice.random() < .75:
            pool = own
    return dice.choice(pool)


def draw(dice: random.Random, grade: int, land="", place="field") -> dict:
    """Any book of this grade that goes from hand to hand."""
    kind = dice.choices(list(KINDS), KINDS.values())[0] if grade else "method"
    keys = _every(kind, grade)
    return passed_on(dice, kind, choose(dice, keys, land, place) if kind == "techniques" else dice.choice(keys))


def passed_on(dice: random.Random, kind: str, key: str) -> dict:
    """The copy of a book that somebody happens to have."""
    this = subject(kind, key)
    if this.get("form") == "paper":
        return written(kind, key, "whole", copy="Loose Sheet")
    if this["grade"] >= 2 and dice.random() < 2 / 3:
        return copy_of(dice, kind, key, jade=True) | {"state": dice.choice(("whole", "whole", "whole", "false"))}
    state = dice.choices(list(STATES), STATES.values())[0]
    if state == "torn" and kind == "techniques" and len(this["techniques"]) <= 2:
        state = "whole"
    return written(kind, key, state, copy=dice.choice(list(_copies())))


def copy_of(dice, kind, key, family=None, jade=False):
    if subject(kind, key).get("form") == "paper":
        return written(kind, key, "whole", copy="Loose Sheet")
    grade = subject(kind, key)["grade"]
    if not jade and (grade < 2 or dice.random() < 1 / 3):
        return written(kind, key, "whole", copy="Fair Copy")
    spec = written(kind, key, "whole", copy="Jade Slip")
    if dice.random() < 1 / 3:
        spec["seal"] = dice.choice([*dao.PATHS, f"level {(grade - 1) * 5}", *([f"blood of {family}"] if family else [])])
    return spec


def locked(one, spec):
    if spec.get("copy") not in ("Jade Slip", "Jade Tablet"):
        return ""
    if not one["body"]["level"]:
        return "It takes qi to read jade."
    seal = spec.get("seal")
    if not seal or seal in one["body"]["paths"] or name(spec) in one["data"].get("unsealed", []):
        return ""
    if seal.startswith("level ") and one["body"]["level"] >= int(seal.split()[1]) or seal.startswith("blood of ") and seal[9:] in one["data"].get("kin", ""):
        return ""
    return f"The seal asks for {seal}."


def _seal(one, spec):
    maker = dao.every()["Way of Formations"]["record"] in one["body"]["learned"]
    return best(one, ("Cultivation", "Arcana") if maker else ("Cultivation",)), 10 + 3 * (4 if spec.get("forbidden") else subject(spec["teaches"], spec["id"])["grade"])


def attempt(one, spec):
    skill, dc = _seal(one, spec)
    return f"Break the seal · {skill} against {dc}"


def unseal(scene, marks, item):
    spec, one = item["data"]["treasure"], scene.actor
    roll = mortal.staked(mortal.check(one, *_seal(one, spec)), f"to open {item['name']}")
    scene.on_time(marks, "2 hours")
    if roll["passed"]:
        one["data"].setdefault("unsealed", []).append(name(spec))
    return roll, f"({one['name']} held {item['name']} to their brow for two hours. The seal {'opened' if roll['passed'] else 'held'}.)"


def read(scene, marks, item, duration="2 hours"):
    from . import masterworks
    spec, one = item["data"]["treasure"], scene.actor
    if spec.get("book", {}).get("author") == one["id"]:
        return None, "(You wrote this book and know every page.)"
    scene.on_time(marks, duration)
    jade = spec.get("copy") in ("Jade Slip", "Jade Tablet")
    if spec["teaches"] == "techniques":
        scene.world.bodies.studies(one, spec.get("book", spec["id"]))
    elif spec["teaches"] == "method":
        one["data"].setdefault("scriptures", {})[spec["id"]] = scene.place["name"]
    else:
        scene.world.bodies.meets(one, spec["id"], "slip" if jade else "read", item["name"])
    voice = masterworks.study(scene, marks, spec) if "work" in spec else ""
    marks.append({"type": "got", "text": f"Open in the journal: {of(item)['name']}"})
    return None, f"({one['name']} has spent {duration} reading {item['name']}{' with qi at the brow' if jade else ''}. {of(item)['says']} {voice} It stands open in the journal.)"


def _carry(one: dict, keys: list[str], dice: random.Random) -> list[str]:
    """Those of the scriptures that carry somebody on every path they walk, or if there is none, on one of them. Every second time it is one that opens another path to them."""
    walks, goes = {*one["body"]["paths"]}, lambda key: {*dao.methods()[key]["paths"]}
    whole = [key for key in keys if walks <= goes(key)] or [key for key in keys if walks & goes(key)]
    return dice.random() < 1 / 2 and [key for key in whole if goes(key) - walks] or [key for key in whole if walks >= goes(key)] or whole


@lru_cache(maxsize=256)
def _familiar(grade, aspects):
    return [key for key in _every("techniques", grade) if aspects.intersection(library.ways(library.books()[key]))]


def sealed(land: dict, kind: str, key: str, *, watched=True) -> bool:
    """Does it teach a Way that this land, or this house of it, keeps shut away?"""
    closed = land["closed"]
    if not closed:
        return False
    ways = (_ways()[way]["name"] for way in library.ways(library.books()[key])) if kind == "techniques" else (subject(kind, key).get("of"),)
    return any(way in closed and (watched or closed[way] != "watched") for way in ways)


def fair(scene, dice: random.Random) -> list[dict]:
    """The books that a sect has copied for its disciples: a scripture that they can go over to, a Way, an art and a manual of techniques, every second time one of their own, now and then a version of a Way of theirs."""
    has = scene.actor["body"]
    grade = 1 + (has["level"] >= 5 and dice.random() < 1 / 2)
    may = lambda kind, keys: [key for key in keys if not sealed(scene.land, kind, key)]
    available = may("art", [key for key in _every("art", grade) if allows(scene.actor, teachable()[key]["aspect"])])
    own = [key for key in available if teachable()[key]["aspect"] in has["learned"]]
    rows = {"method": _carry(scene.actor, _every("method", 1), dice), "way": may("way", [key for key in _every("way", 1) if allows(scene.actor, key)]), "art": own if own and dice.random() < 1 / 2 else available}
    walks = {way for way in _ways() if allows(scene.actor, way)}
    local, open_books = (may("techniques", _familiar(grade, frozenset(ways))) for ways in (walks.intersection(has["learned"]), walks))
    rows["techniques"] = local if local and dice.random() < .5 else open_books
    if (other := may("version", [key for key in _every("version", 1) if dao.versions()[key]["aspect"] in has["learned"]])) and dice.random() < SHARED:
        rows["version"] = other
    books = [copy_of(dice, kind, choose(dice, keys, scene.land["key"], "shelf") if kind == "techniques" else dice.choice(keys)) for kind, keys in rows.items() if keys]
    return [this for this in books if not _has(scene.actor, this) and name(this) not in {item["name"] for item in scene.items(scene.actor["id"])}]


def legacy(scene, grade: int, of: str = "") -> tuple[dict, dict] | None:
    """What a master of this land has left where nobody has been since, and who that was. They speak in it, as in any jade tablet (souls.py). Of each there is one in a world.
    In a fold it is ``of`` the Way that the fold itself is made of."""
    world, one, dice = scene.world, scene.actor, mortal.chance
    if not (free := [who for who, dead in _dead().items() if dead["land"] == scene.land["key"] and not world.one("SELECT id FROM thing WHERE kind='person' AND name=?", who)]):
        return None
    kind, who = dice.choices(list(LEFT), LEFT.values())[0], dice.choice(free)
    keys = [key for key in _every(kind, grade) if not _has(one, {"teaches": kind, "id": key})]
    keys = _carry(one, keys, dice) if kind == "method" else keys
    if of:
        kind, keys = dice.choice([(kind, own) for kind in ("way", "art", "version", "techniques", "techniques", "techniques") if (own := [key for key in (_every(kind, grade) if kind != "way" else [dao.every()[of]["record"]]) if subject(kind, key)["of"] == of and not _has(one, {"teaches": kind, "id": key})])] or [(kind, keys)])
    keys = keys or _every(kind, grade)
    key = choose(dice, keys, scene.land["key"], "heir") if kind == "techniques" else dice.choice(keys)
    left, dead = written(kind, key, "whole", of=who), _dead()[who]
    by = world.add("person", who, dead["about"], state="dead", region=scene.land["key"], data={"aspect": _ways()[left["aspect"]]["name"] if kind == "techniques" else subject(kind, key).get("of") or dice.choice(list(dao.aspects())), "dao": dead["voice"], "level": 5 * grade, "lean": dead["lean"]})
    return left, {"known": True, "by": by, "read": {}, "owed": True}


def owes(scene, marks: list[dict], item: dict) -> dict:
    """Whoever learns from the dead for the first time has a promise to keep. Returns the book as it is now."""
    if not item["data"].get("owed"):
        return item
    who, one, world = item["data"]["treasure"]["of"], scene.actor, scene.world
    dead = _dead()[who]
    world.change(item["id"], data={**item["data"], "owed": False})
    world.add("promise", who, f"{dead['asks'].rstrip('.')} (by {clock_label(world.now + OWES)})", holder=one["id"], region=scene.party["region"], data={"due": world.now + OWES, "else": dead["else"]})
    marks.append({"type": "promise", "text": f"{who}: {dead['asks'].rstrip('.')}"})
    return world.thing(item["id"])


# Learning from them

def _has(one: dict, spec: dict) -> bool:
    has = one["body"]
    if spec["teaches"] == "techniques":
        return spec.get("book", {}).get("author") == one["id"] or all(move["id"] in arts.held(one) for move in teaching(spec)["techniques"])
    if spec["teaches"] == "version":
        return spec["id"] in arts.held(one) | arts.met(one)
    return spec["id"] in has["arts"] if spec["teaches"] == "art" else spec["id"] in has["learned"] if spec["teaches"] == "way" else dao.methods()[spec["id"]]["name"] == has.get("method")


def books(scene) -> list[dict]:
    return [item for item in scene.items(scene.actor["id"]) if item["data"].get("treasure", {}).get("kind") == "manual"]


def _named(scene, words: str) -> dict:
    """The book that is meant, by its name."""
    return max((item for item in books(scene) if item["name"] in words), key=lambda item: len(item["name"]))


def best(one: dict, skills: tuple) -> str:
    return max(skills, key=lambda skill: mortal.able(one, skill)[2])


def _reveals(scene, item: dict, **now) -> str:
    """What state it is in is known from here on, and if it is torn, where the rest is: in one of the nearest cities they have heard of. Returns what is seen."""
    world, spec = scene.world, item["data"]["treasure"] | now
    data = {**item["data"], "treasure": spec, "known": True}
    if spec["state"] == "torn" and "leaves" not in data:
        here = atlas.here(scene).get("title")
        cities = {title: one for title, one in atlas.cities(scene.land["house"]).items() if title != here}
        near = sorted((atlas.away(scene, one), one["title"]) for one in atlas.known(scene, cities) or cities.values())
        data["leaves"] = mortal.chance.choice(near[:5])[1]
    if "id" in item:
        world.change(item["id"], about=about(data), data=data)
    item["data"], item["about"] = data, about(data)
    return "" if "of" in spec or spec["copy"] not in _copies() else f"{_copies()[spec['copy']][spec['state']].format(city=data.get('leaves', ''))}"


def examine(scene, marks: list[dict], chosen: str) -> tuple[dict | None, str]:
    """Two hours with a book, and a roll whether they find out what is wrong with it, or that nothing is."""
    one, item = scene.actor, _named(scene, chosen)
    if why := locked(one, item["data"]["treasure"]):
        if not one["body"]["level"]:
            return None, f"({why})"
        return unseal(scene, marks, item)
    roll = mortal.check(one, best(one, LOOKS), 10 + 3 * of(item)["grade"])
    scene.on_time(marks, "2 hours")
    if roll["passed"]:
        seen = _reveals(scene, item)
        came = f"They find out how it stands with it. {seen} " + {"whole": "So it is whole and true.", "torn": f"So leaves are missing, and the rest has gone to {item['data'].get('leaves')}.", "false": "So it is false, and whoever learned from it would have come to harm."}[item["data"]["treasure"]["state"]]
    else:
        scene.world.change(item["id"], data={**item["data"], "tried": scene.world.now})
        came = "They cannot tell whether it is whole and true, and you do not say either."
    mortal.staked(roll, f"to see whether {treasures.the(item['name'])} is whole and true")
    if item["data"]["treasure"]["copy"] == "Jade Slip":
        return roll, f"({one['name']} has spent two hours with {item['name']} against the brow, sounding it with qi. {came})"
    return roll, LOOKED.format(name=one["name"], book=treasures.the(item['name']), came=came, when=clock_label(scene.world.now), ends="and then the place where they see it" if roll["passed"] else "and what it is that they cannot decide")


def mend(scene, marks: list[dict], chosen: str) -> tuple[dict, str]:
    """In the city that the rest of a torn book has gone to: a roll whether they find who has it, and a price."""
    one, item, world = scene.actor, _named(scene, chosen), scene.world
    roll, asks = mortal.check(one, best(one, SEEKS), FINDS), _asked(item)
    scene.on_time(marks, "3 hours")
    if roll["passed"]:
        scene.on_coin(marks, one["name"], f"-{asks} CC", f"for the missing leaves of {treasures.the(item['name'])}")
        _reveals(scene, item, state="whole")
        if item["data"]["treasure"]["id"] in one["body"].get("books", {}):
            world.bodies.studies(one, item["data"]["treasure"]["id"])
        marks.append({"type": "got", "text": f"{item['name']}: whole again"})
        came = f"They find who has them, and get them for {mortal.coins(asks)}. The book is whole now."
    else:
        world.change(item["id"], data={**item["data"], "tried": world.now})
        came = "Everybody has heard of them, and nobody has them today."
    mortal.staked(roll, f"to find the missing leaves of {treasures.the(item['name'])}")
    return roll, MENDED.format(name=one["name"], book=treasures.the(item['name']), city=item["data"]["leaves"], came=came, when=clock_label(world.now), ends="and how the leaves fit" if roll["passed"] else "and who has sent them to the next door")


def _asked(item: dict) -> int:
    return round(25 * _worth(item["data"]["treasure"]))


def against(one: dict, kind: str, this: dict) -> tuple[int, int, str]:
    """What it is rolled against, how many sides of a die come on top of that, and whether a whole book or a teacher gives a second roll."""
    has = one["body"]
    if kind == "method":
        return (10 + has["level"] if has["level"] else 13 + 2 * this["grade"]), 0, ""
    if kind == "way":
        return 10 + len(has["learned"]), 4, "advantage"
    if kind == "version":
        return 10, 0, ""  # to see what is wrong with a book on it
    return (10 + has["learned"][this["aspect"]], 0, "advantage") if this["aspect"] in has["learned"] else (this["dc"], 0, "")


def allows(one: dict, aspect: str, taught: bool = False) -> bool:
    """Whether their paths let them learn this Way or an art of it."""
    has = one["body"]
    return aspect in has["learned"] or path_access.can_learn(aspect, (BY_NAME[path] for path in has["paths"]), has["arts"], taught=taught)


def _shut(scene, item: dict) -> str:
    """Why nothing can be learned from it now."""
    one, spec, this = scene.actor, item["data"]["treasure"], of(item)
    has, data, kind = one["body"], one["data"], spec["teaches"]
    if why := locked(one, spec):
        return why
    if item["data"].get("known") and spec["state"] == "false":
        return "Nothing in it can be learned."
    if _has(one, spec):
        return {"techniques": "You know every technique in it.", "art": "You know it already.", "way": "You have opened this Way already.", "version": "You know what stands in it.", "method": "It is the one that carries you now."}[kind]
    if not has["level"]:
        if data["trial"] in ("weighing", "offered"):
            return "First you have to wake."
        return "Only somebody with qi can learn from it." if kind != "method" else "First there is the trial." if data["trial"] != "refused" else "Nobody wakes by it: it makes a body hold less than it has." if "decrease" in dao.methods()[spec["id"]]["holds"] else ""
    if kind == "method":
        return f"It is for {' and '.join(this['paths'])}." if not has["paths"].keys() & {*this["paths"]} else f"Not before {clock_label(data['turns'])}." if data.get("turns", 0) > scene.world.now else scene.world.bodies.refuses(one, spec["id"])
    if kind == "version":
        return aspect_versions.refused(spec["id"], arts.held(one)) or ("The leaves that say how it goes are the missing ones." if item["data"].get("known") and spec["state"] == "torn" else "")
    if kind == "techniques":
        return "It does not go with your path." if not any(allows(one, way) for way in library.ways(this)) else "" if arts.spare(one) > 0 else "Not before your next level: you have learned as much as one level holds."
    if not allows(one, this["aspect"]):
        return "It does not go with your path."
    if has["level"] < this.get("level", 1):
        return f"It asks for level {this['level']}."
    if kind == "art" and this["aspect"] in has["learned"] and spec["id"] not in has["open"]:
        return "It does not go with your path."
    return "" if arts.spare(one) > 0 else "Not before your next level: you have learned as much as one level holds."


def gains(scene, kind: str, this: dict, key: str, first: str, how: str, book: str) -> dict:
    """What has been learned is theirs, and with an art of another Way that Way stands open to them. Returns the art that came of it."""
    one, bodies = scene.actor, scene.world.bodies
    if kind == "way":
        first = first or mortal.chance.choice([*bodies.first(one, key)])
        bodies.opens(one, this["aspect"], first)
        key = first.partition("=")[0]
    elif this["aspect"] in one["body"]["learned"]:
        bodies.learn(one, key)
    else:
        bodies.records(one, key, book)
        bodies.meets(one, this["aspect"], how, book)
    arts.counts(one)
    return arts.art(key, *one["body"]["walks"])


def knows(one: dict, kind: str, this: dict, art: dict) -> dict:
    return {"type": "got", "text": f"{one['name']} {'has opened ' + this['name'] + ' and ' if kind == 'way' else ''}knows how: {art['name']}"}


def shown(kind: str, this: dict, art: dict | None) -> str:
    return f"{this['name'][0].upper() + this['name'][1:]}: {dao.every()[this['of']]['principle']}{f' Its first art, {art["name"]}: {arts.does(art)}' if art else ''}" if kind == "way" else arts.does(art)


def opens(scene, marks: list[dict], key: str, how: str, source: str) -> str:
    """Two days with somebody or something that says how a version of a Way goes. Nothing is rolled: whoever has qi can follow it. Returns what the game master is told of it."""
    this = dao.versions()[key]
    scene.on_time(marks, f"{PORES} days")
    mortal.rest(scene.actor, True)
    scene.world.bodies.meets(scene.actor, key, how, source)
    marks.append({"type": "got", "text": f"In {scene.actor['name']}'s journal: {this['name']}, a version of the {this['of']}"})
    return OPENED.format(**this, does=arts.art(key)["text"])


def train(scene, marks: list[dict], chosen: str, item=None) -> tuple[dict | None, str]:
    """Days with a book. ``chosen`` names it, and after "=" the first art of a new Way."""
    from . import slips
    if item is None:
        for jade in slips.held(scene):
            if chosen in (jade["name"], "Read " + jade["name"], f"jade {jade['id']}"):
                return slips.read(scene, marks, jade)
    asked, _, first = chosen.partition("=")
    if not first and asked.startswith("Study "):
        asked, first = next((book["name"], row["id"]) for book in books(scene) for row in of(book).get("techniques", ()) if asked == f"Study {row['name']}")
    one, world, item = scene.actor, scene.world, item or _named(scene, asked)
    spec, this, data = item["data"]["treasure"], of(item), one["data"]
    kind, state, woken, how = spec["teaches"], spec["state"], one["body"]["level"], "slip" if "of" in spec or spec.get("copy") in ("Jade Slip", "Jade Tablet") else "read"
    if why := locked(one, spec):
        return None, f"({why})"
    if spec.get("forbidden") and not first and spec["part"] not in data.get("fragments", {}).get(spec["work"], []):
        return read(scene, marks, item)
    if kind == "techniques":
        if not first and state == "whole":
            return read(scene, marks, owes(scene, marks, item))
        if why := _shut(scene, item):
            return None, f"({why})"
        move = library.techniques(sheet(spec))[first]
        if why := waits(one, move):
            return None, f"({why})"
        this = _lesson(this, move)
        if state == "torn" and first == this["techniques"][-1]["id"]:
            _reveals(scene, item)
            return None, "(The last technique is on the missing leaves.)"
    item = owes(scene, marks, item)
    if "work" in spec and _has(one, spec):
        return read(scene, marks, item)
    if kind == "version" and state != "false":
        if state == "whole":
            came, ends = opens(scene, marks, spec["id"], how, item["name"]), READS
            _reveals(scene, item)
            marks += insight.keeps(one, f"book {spec['id']}", _read(item), max(0, this["grade"] - 1))
        else:
            scene.on_time(marks, f"{PORES} days")
            mortal.rest(one, True)
            came, ends = f"It leads them up to the place where another way of walking the {this['of']} begins, and there it stops. {_reveals(scene, item)}", BREAKS
        return None, READ.format(name=one["name"], days=f"{PORES} days", book=treasures.the(item['name']), came=came, state="", when=clock_label(world.now), ends=ends)
    dc, die, edge = against(one, kind, this)
    dc += (mortal.roll(f"1d{die}")[0] if die else 0) + TORN * (state == "torn")
    roll, days = arts.trains(scene, marks, spec["id"], dc, edge if state == "whole" else "", 7 * (kind == "method"))
    known, short, ends = item["data"].get("known"), dc - roll["total"], ""
    seen = _reveals(scene, item)
    mortal.staked(roll, f"{item['name']}, after {days}")
    if state == "false":
        came = SEEN.format(name=one["name"]) if roll["passed"] else FALSE.format(harm=_harms(one, marks, item, this["grade"]))
        ends = "Write the days in passing, how sure of it they were, and then that."
    elif kind == "techniques":
        came, ends = CAME[roll["passed"]].format(does=f"{move['name']}. {move['says']}"), PASSES[roll["passed"]]
        if roll["passed"]:
            world.bodies.studies(one, spec.get("book", spec["id"]), first, state == "torn")
            arts.counts(one)
            marks.append(knows(one, kind, this, move))
    elif kind == "method" and woken:
        old, walked = one["body"]["method"], one["body"]["paths"]
        if roll["passed"]:
            world.bodies.turns(one, spec["id"], item["name"])
            marks.append({"type": "got", "text": f"{one['name']} follows the {one['body']['method']} now"})
            new = [path for path in one["body"]["paths"] if path not in walked]
            marks += [{"type": "got", "text": f"{one['name']} has set out on another path: {path}"} for path in new]
        else:
            data.update(worn=data.get("worn", 0) + 1, turns=world.now + 7 * DAY)
        method = dao.methods()[spec["id"]]
        came = TURNED[roll["passed"]].format(old=old, new=method["name"], says=method["text"], holds=f"{method['holds']}; {method['rises']}") + ("".join(f" With it {one['name']} has set out on another path, that of {path}, from its very beginning: show what wakes there that had slept until now." for path in new) if roll["passed"] else "")
        ends = "Write the days in passing, how the old breath and the new one got in each other's way, and then the last night."
    elif kind == "method":
        if roll["passed"]:
            data.update(trial="weighing", way=f"{'what the dead have left' if 'of' in spec else 'a book'}, {treasures.the(item['name'])}", book=spec["id"])
        else:
            data["worn"] = data.get("worn", 0) + 1
        came, ends = WOKE[roll["passed"]].format(name=one["name"]), "Write the days in passing, what they did alone with a book that nobody meant for them, and then that."
    else:
        if state == "whole":
            world.bodies.meets(one, spec["id"], how, item["name"])  # whether it comes yet or not
        art = gains(scene, kind, this, spec["id"], first, how, item["name"]) if roll["passed"] else arts.art(spec["id"], *one["body"]["walks"]) if kind == "art" else None
        came, ends = CAME[roll["passed"]].format(does=shown(kind, this, art)), PASSES[roll["passed"]]
        if roll["passed"]:
            marks.append(knows(one, kind, this, art))
    if spec.get("forbidden") and not roll["passed"]:
        from . import masterworks
        came += " " + masterworks.study(scene, marks, spec)
    if state == "whole" and roll["passed"]:
        if "work" in spec:
            from . import masterworks
            came += " " + masterworks.study(scene, marks, spec)
        marks += insight.keeps(one, f"book {spec['id']}", _read(item), max(0, this["grade"] - 1))
    if state == "torn" and not roll["passed"] and short >= 5:
        came += f" And where the leaves are missing they have made something up. {_harms(one, marks, item, 1)} That stays in the body."
    return roll, READ.format(name=one["name"], days=days, book=treasures.the(item['name']), came=came, state=f" What they know of the book now: {seen}" if seen and not known and state != "false" else "", when=clock_label(world.now), ends=ends)


def _read(item: dict) -> str:
    return f"read {item['name']} to its end"


def _harms(one: dict, marks: list[dict], item: dict, weight: int, harm="") -> str:
    """What comes of learning what is wrong. The rarer the book, the deeper it goes."""
    copy = item["data"]["treasure"].get("copy", "Jade Slip")
    said = harm or ("The voice in the jade goes on speaking whenever they draw qi." if copy == "Jade Slip" else _copies()[copy]["harm"].format(name=one["name"]))
    weight = max(1, min(3, weight))
    marks += scars.leave(one, f"book {item['id']}", weight, name=f"What the {copy} Taught", kind="deviation", path="any", touches=["Cultivation", *["Breakthrough"] * (weight > 1)], flares="-",
                         feels=re.split(r"(?<=[.!?]) ", said)[-1], treats="Unlearn it: go through every line of it backwards, one breath for each, and stop wherever the body wants to go on.", worse="It has got into what was learned after it.")
    return said


# Whoever would teach them

def lessons(scene) -> dict[str, dict]:
    """What somebody there who trusts them, and has come further, would teach: an art of a Way they share, and the version of it that they follow themselves, or else that Way. Each does it once at every level, and a master does it for a pupil in any case."""
    one, out, master = scene.actor, {}, sect.teaches(scene.world, scene.actor)
    has, given = one["body"], one["data"].get("taught", {})
    if not has["level"]:
        return {}
    room = arts.spare(one) > 0
    for who in scene.people():
        if "dao" not in who["data"] or mind.level(who) <= has["level"] or who["id"] != master and scene.world.bond(who["id"], one["id"]) < DEEP or given.get(str(who["id"])) == has["level"]:
            continue
        way, dice = dao.every()[who["data"]["dao"]], random.Random(f"{who['id']} {has['level']}")
        if way["record"] in has["learned"]:
            new = [key for key in has["open"] if key in teachable() and teachable()[key]["aspect"] == way["record"]] if room else []
            out |= {f"Learn {teachable()[key]['name']} from {who['name']}": {"who": who, "kind": "art", "id": key} for key in dice.sample(new, min(TEACHES, len(new)))}
            if (own := dao.follows(who)) and own not in arts.met(one) and not aspect_versions.refused(own, arts.held(one)):
                out[f"Learn {subject('version', own)['name']} from {who['name']}"] = {"who": who, "kind": "version", "id": own}
        elif room and allows(one, way["record"], taught=True) and (firsts := scene.world.bodies.first(one, way["record"])):
            art = dice.choice([*firsts])
            out |= {f"Learn the {way['name']}{form['name'] and ', ' + form['name'] + ','} from {who['name']}": {"who": who, "kind": "way", "id": way["record"], "first": f"{art}={form['id']}"} for form in firsts[art] or [{"id": "", "name": ""}]}
    return out


def taught(scene, marks: list[dict], chosen: str) -> tuple[dict | None, str]:
    """Days with somebody who knows it."""
    one, this = scene.actor, lessons(scene)[chosen]
    who, kind, what = this["who"], this["kind"], subject(this["kind"], this["id"])
    if kind == "version":
        came = opens(scene, marks, this["id"], "taught", who["name"])
        one["data"]["taught"] = {**one["data"].get("taught", {}), str(who["id"]): one["body"]["level"]}
        return None, TAUGHT.format(teacher=who["name"], days=f"{PORES} days", name=one["name"], what=what["name"], came=came, when=clock_label(scene.world.now), ends="and then the moment in which they see how it goes")
    dc, die, edge = against(one, kind, what)
    if who["id"] == sect.teaches(scene.world, one):
        edge = "" if edge == "disadvantage" else "advantage"
    roll, days = arts.trains(scene, marks, this["id"], dc + (mortal.roll(f"1d{die}")[0] if die else 0), edge)
    mortal.staked(roll, f"{what['name']}, after {days} with {who['name']}")
    scene.world.bodies.meets(one, this["id"], "taught", who["name"])
    if roll["passed"]:
        art = gains(scene, kind, what, this["id"], this.get("first", ""), "taught", who["name"])
        one["data"]["taught"] = {**one["data"].get("taught", {}), str(who["id"]): one["body"]["level"]}
        marks += [knows(one, kind, what, art), *insight.keeps(one, f"teacher {who['id']}", f"learned from {who['name']} for days", int(mortal.realm(mind.level(who)) > mortal.realm(one["body"]["level"])))]
    else:
        art = arts.art(this["id"], *one["body"]["walks"]) if kind == "art" else None
    return roll, TAUGHT.format(teacher=who["name"], days=days, name=one["name"], what=what["name"], came=CAME[roll["passed"]].format(does=shown(kind, what, art)), when=clock_label(scene.world.now), ends=ENDS[roll["passed"]])


# What is told and shown

def page(scene) -> str:
    """For the game master: who there would teach them, and what a look into a book does not show."""
    name, offered = scene.actor["name"], "; ".join(said[0].lower() + said[1:] for said in lessons(scene))
    carried = [f"{item['name']}. {of(item)['says']}" for item in books(scene) if of(item).get("fights") or "book" in item["data"]["treasure"]]
    return "\n".join(carried + ([f"BOOKS THAT {name} CARRIES. Leafing through one shows how it is written and whose hands it has been in. Whether it is whole and true, and what it teaches, comes out in hours and days that the player presses a button for, and you are told of it then."] if books(scene) else [])
                     + ([f"WHO HERE WOULD TEACH {name}, and nobody else would today: {offered}. It takes days, and the player decides it."] if offered else []))


def meant(scene) -> dict[str, tuple[str, str, str]]:
    """What the player's own words can take up here: the kind of turn, the words that name it, and what it asks for."""
    from . import slips
    out = slips.meant(scene) | {said: ("taught", said.removeprefix("Learn "), "days, and a roll" if one["kind"] != "version" else f"{PORES} days") for said, one in lessons(scene).items()}
    for item in books(scene):
        now = _view(scene, item)
        if now["study"]:
            out[item["name"]] = ("train", "read listen jade tablet " + item["name"], "two hours")
        words = f"{item['name']} book manual scripture"
        out |= {f"Look through {treasures.the(item['name'])}": ("examine", words, "2 hours, and a roll")} if now["look"] and now["look"]["ready"] else {}
        out |= {f"Find the missing leaves of {treasures.the(item['name'])}": ("mend", f"{words} leaves", f"costs {now['mend']['cost']}")} if now["mend"] and now["mend"]["can"] else {}
        if now["moves"]:
            out |= {f"Study {move['name']}": ("train", f"{move['name']} {words}", "days, and a roll") for move in now["moves"] if not now["shut"] and not move["learned"] and not move["missing"] and not move["wait"]}
            continue
        out |= {f"Learn from {treasures.the(item['name'])}": ("train", words, "days, and a roll" if now["dc"] else f"{PORES} days")} if not now["shut"] else {}
    return out


def shown_dc(one: dict, kind: str, this: dict, more: int = 0) -> tuple[str, bool]:
    if kind == "version":
        return "", False
    dc, die, edge = against(one, kind, this)
    return f"{dc + more + 1} to {dc + more + die}" if die else str(dc + more), bool(edge)


def _lesson(book, move):
    return book | {"aspect": move["aspect"], "dc": _step(move["cl"])[1]}


def waits(one, move):
    if one["body"]["level"] < move["cl"]:
        return f"It asks for level {move['cl']}."
    return "" if allows(one, move["aspect"]) else "It asks for another path."


def moves(one, spec, torn=False):
    book = teaching(spec)
    rows = book.get("techniques", ())
    held = arts.held(one) if rows else set()
    author = spec.get("book", {}).get("author") == one["id"]
    source = sheet(spec)
    return [dict(key=row["id"], name=row["name"], says=row["says"], made=library.made_of(row["id"], source),
                 learned=author or row["id"] in held, missing=torn and row == rows[-1],
                 wait=waits(one, move), dc=shown_dc(one, "techniques", _lesson(book, move), TORN * torn)[0])
            for row in rows for move in [row if source else library.techniques()[row["id"]]]]


def _view(scene, item: dict) -> dict:
    one, world, data, spec, this = scene.actor, scene.world, item["data"], item["data"]["treasure"], of(item)
    ready, shut, here = world.now - data.get("tried", -DAY) >= DAY, _shut(scene, item), atlas.here(scene).get("title")
    torn = bool(data.get("known")) and spec["state"] == "torn"
    dc, twice = ("", False) if shut else shown_dc(one, spec["teaches"], this, TORN * torn)
    if spec["teaches"] == "techniques":
        dc, twice = "", False
    seal = locked(one, spec)
    written = spec.get("book", {})
    newer = written and len(written["techniques"]) > len(one["body"].get("written", {}).get(spec["id"], {}).get("techniques", []))
    return {"pages": len(written.get("techniques", [])), "donate": bool(written and not spec["original"]),
            "moves": moves(one, spec, torn), "read": written.get("author") != one["id"] and spec["teaches"] == "techniques" and data.get("known") and spec["state"] == "whole" and not seal and one["body"]["level"] and (newer or one["body"].get("books", {}).get(spec["id"], True) is not None),
            "seal": attempt(one, spec) if seal and one["body"]["level"] else "", "study": "work" in spec and not seal and (spec.get("forbidden") and spec["part"] not in one["data"].get("fragments", {}).get(spec["work"], []) or _has(one, spec) and spec["part"] not in one["data"].get("tablets", {}).get(spec["work"], [])),
            "look": None if seal or data.get("known") or "of" in spec else {"dc": 10 + 3 * this["grade"], "skill": best(one, LOOKS), "ready": ready},
            "mend": {"city": data["leaves"], "here": here == data["leaves"], "dc": FINDS, "skill": best(one, SEEKS), "cost": mortal.coins(_asked(item)), "ready": ready, "can": here == data["leaves"] and ready and one["data"]["coin"] >= _asked(item)} if torn else None,
            "shut": shut, "kind": spec["teaches"], "method": {key: dao.methods()[spec["id"]][key] for key in ("text", "holds", "rises", "does")} if spec["teaches"] == "method" else None, "dc": dc, "twice": twice and bool(data.get("known")) and not torn, "days": 7 if spec["teaches"] == "method" else PORES if spec["teaches"] == "version" else one["data"].get("halves", {}).get(spec["id"], 0),
            "wakes": not one["body"]["level"], "firsts": [{**{key: each[key] for key in ("key", "name", "cost", "inward", "about")}, "asks": asks} for art, asks in world.bodies.first(one, spec["id"]).items() for each in [arts.art(art, *one["body"]["walks"])]] if spec["teaches"] == "way" and not shut else []}


def view(scene) -> dict:
    """What can be done with each book in hand, and who there would teach what."""
    shown = lambda each: arts.short(arts.art(each["id"])["text"], arts.art(each["id"])["name"]) if each["kind"] == "art" else subject(each["kind"], each["id"])["says"]
    held = books(scene)
    recipients = [dict(id=who["id"], name=who["name"]) for who in [*scene.living, *scene.people()] if who["id"] != scene.actor["id"]] if any("book" in item["data"]["treasure"] for item in held) else []
    return {"recipients": recipients, "books": {item["id"]: _view(scene, item) for item in held}, "teachers": [{"said": said, "about": shown(each), "dc": (dc := shown_dc(scene.actor, each["kind"], subject(each["kind"], each["id"])))[0], "twice": dc[1], "days": PORES} for said, each in lessons(scene).items()]}
