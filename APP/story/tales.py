"""Prepared beginnings: a page that somebody has written for a few friends, which the game then plays by its ordinary rules.

Every page is a JSON file in the folder ``tales`` beside the worlds and belongs to whoever plays here, never to the code. It has a ``title`` and a ``line``
for the front page, the house (``land``) that takes the heroes in, and beside that:

``heroes``     who they are, what they choose when they wake (``vow``), the gear they want of what is laid out for them then (``wants``), and what they own that has a name of
               its own (``things``)
``opening``    the first morning, and what lies behind it
``page``       what the game master always knows, and ``truth``, which it gets piece by piece: each has the number of finds it takes
``people``     whoever lives there because of this tale, or lives there anyway and has something else on their mind in it (``wants``), and ``lessons``, one for each
               of the first days
``dreamer``    the hero who dreams: of ``companion`` in the first night, a spirit who is there in the morning and stays, and after that of the ``finds``
``finds``      things that lie hidden in the towns of the world, each with the dream that leads to it
``cards``      a deck that one of them carries: the game draws, and the game master reads

A tale begins in a world where nobody has been born yet, and that world keeps the page and how far it has come.
"""
from __future__ import annotations

import json
from pathlib import Path
import random
import re

from . import atlas, book, courses, mortal, sect
from .world import DAY, HOUR, named

AGAIN, OPEN, NEAR = .4, 3, 6  # how often a night brings a dream, how many may be waiting for an answer, and how far above their level a find may lie before it is seldom dreamt of

OPENING = """Open the story, for players who have never heard of this world. {name} is "you". {others} there as well, played by somebody else at this table: say how they look and what they are busy with, never what they say or think. 330 to 420 words together, in short paragraphs. Whatever has a name of its own is explained in a few plain words the first time it is named.
Begin some time ago, in the life {name} had before, and tell that part in the past tense. First one ordinary day of it: where they slept, what they lived on, who was there, and what they had to be careful of. It begins with {first}. Then the day it was lost, close up, with what somebody said on it. All of this stands in the RECORDS. Take from there the one thread that a stranger can follow and care about, and leave the rest for later.
Then how a place here came to them, and what they have come for.
Then now, in the present: this morning in {place}. Say what kind of place it is, and in two or three sentences how it stands with {there}.
Last, one thing that an older pupil does before their eyes, which no ordinary person can do, and that today is their own first lesson in it."""
DREAM = " In this night {name} dreamt, and the players have read the dream already, word for word: {dream} Go on with the waking. Nobody explains the dream."
LESSON = """This passage is the lesson of today, from its beginning to its end, and nothing else comes into it: {lesson}
Leave out the way there. First, in two or three sentences, where it is held, who teaches it, and who else sits there. Then how it goes, with {name} in the middle of it: what they have to do, and how they get on with it. Last the teacher says outright what there is to understand in it, so plainly that {name} could make use of it tomorrow, and answers what {name} has asked, if they have. Nobody picks a quarrel, and nobody wants anything of {name}. 150 to 200 words, in short paragraphs."""
ATTENDS = """You read what a pupil at a school does and answer one question: are they at the lesson with that, YES or NO?

""" + "\n\n".join(f"What they do: {does}\nAnswer: {answer}" for does, answer in (
    ("I hurry to the morning lesson and sit down at the back.", "YES"), ("After the lesson I ask Hu Tao to eat with me.", "NO"), ("I raise my hand in class and ask why the flame leans.", "YES"),
    ("I skip class and climb the wall.", "NO"), ("We listen to the teacher until the lesson is over.", "YES"), ("I ask Auntie Shi what the lesson was about yesterday.", "NO")))
FOUND = """({actor} finds it, and there is nothing to roll for. It was here: {spot}. What it is, and call it that: {name}. {look} What {actor} finds out by turning it over: {clue} Tell where it was, how it looks up close, and then that, as something seen and felt with the fingers. Say it all outright, and leave what it means to the player.{feeling})"""
FEELING = " The moment {dreamer} holds it, this goes through them, all at once and without a word: {feeling}"
DRAWN = """({holder} draws from the {deck}, and the game has shuffled. This is what comes, in this order: {cards}
Show each card as it is turned, with its picture. What is said to it is what readers take it for: let it be about what has been asked, and about what stands in the RECORDS and is true. The cards never lie and never say all. Nobody explains the whole of it.)"""
REACHES = """Something is hidden in a spot in a town, and nobody has told the character. You read what they do and answer one question: do they come to that very spot and look there, or search for something in just such a place, YES or NO?

""" + "\n\n".join(f"The spot: {spot}\nWhat they do: {does}\nAnswer: {answer}" for spot, does, answer in (
    ("behind the loose tile over the third oven of the bakers' lane", "I feel along the tiles above the ovens for one that gives.", "YES"),
    ("behind the loose tile over the third oven of the bakers' lane", "I buy a loaf in the bakers' lane and ask who bakes at night.", "NO"),
    ("under the lowest step of the river stairs, where the rope has worn a groove", "I dreamt of a groove in wet stone. I go down the river stairs and look at every step.", "YES"),
    ("under the lowest step of the river stairs, where the rope has worn a groove", "I sit down on the river stairs and wait for the boat.", "NO"),
    ("in the drum of the watch tower", "I search the whole tower from top to bottom.", "YES"),
    ("in the drum of the watch tower", "We ask the watchman what he has seen tonight.", "NO")))
SHAPE = 'root ::= "YES" | "NO"'
TURNS = "(draw|pull|turn|lay|read|ask|shuffle|cut|spread|consult|say|tell|show)(s|ing|ting)?"


def every(folder: Path) -> list[dict]:
    """The tales that lie ready, for the front page."""
    return [{"key": path.stem, "title": tale["title"], "line": tale["line"], "heroes": [hero["name"] for hero in tale["heroes"]]}
            for path in sorted((folder / "tales").glob("*.json")) for tale in [json.loads(path.read_text(encoding="utf-8"))]]


def played(world) -> str | None:
    """The tale that somebody alive is in here."""
    own = world.setting("tale")
    return own and any(world.thing(hero)["state"] not in ("dead", "gone") for hero in own["heroes"].values()) and own["key"] or None


def of(world) -> tuple[dict, dict]:
    """The page of the tale in this world, and how far it has come. Both are empty where none is played."""
    own = world.setting("tale")
    return (json.loads((world.folder / "tale.json").read_text(encoding="utf-8")), own) if own else ({}, {})


# Beginning

def take(world, folder: Path, key: str) -> dict:
    """Bring the page of a tale into a world that nobody has been born in, which keeps it from now on."""
    text = (folder / "tales" / f"{key}.json").read_text(encoding="utf-8")
    (world.folder / "tale.json").write_text(text, encoding="utf-8")
    return {**json.loads(text), "key": key}


def life(hero: dict, drawn: dict) -> dict:
    """What the page says of a hero, on a slip like everybody's: the lot has settled the rest."""
    insight, known = mortal.insights()[hero["insight"]], drawn["trained"][:-1]
    return {**drawn, **{key: value for key, value in hero.items() if key not in ("vow", "wants", "things")}, "abilities": {key: score + 2 * (key == hero["rise"]) for key, score in hero["bought"].items()},
            "insight": {"name": insight["name"], "text": insight["text"]}, "trained": [*known, next(one for one in insight["training"] if one not in known)]}


def settles(world, tale: dict, heroes: dict[str, int], region: str) -> None:
    """Whoever is there because of this tale, and the things of the heroes under the names they have for them."""
    for one in tale["people"]:
        own = {key: one[key] for key in ("dao", "level", "path", "wants") if key in one}
        if there := next(iter(world.things("kind='person' AND region=? AND name=?", region, one["name"])), None):
            world.change(there["id"], data=there["data"] | own)
        else:
            world.add("person", one["name"], one["about"], place=world.named(one["at"], "place")["id"], region=region, data=own)
    for hero in tale["heroes"]:
        who = heroes[hero["name"]]
        for thing in hero["things"]:
            old = next((item for item in world.things("kind='item' AND holder=?", who) if item["name"] == thing.get("of")), None)
            if old:
                world.change(old["id"], name=thing["name"], about=thing["about"])
            else:
                world.learns([who], world.add("item", thing["name"], thing["about"], holder=who, region=region))
    world.set("tale", {"key": tale["key"], "began": world.now // DAY, "heroes": heroes, "dreamt": [], "found": [], "met": False})


def opens(scene) -> str:
    """What the first passage of a tale is asked for."""
    tale, own = of(scene.world)
    if scene.last or scene.actor["id"] not in own.get("heroes", {}).values():
        return ""
    there = " and ".join(one["name"] for one in scene.living if one["id"] != scene.actor["id"])
    return OPENING.replace("{others}", f"{there} {'are' if len(scene.living) > 2 else 'is'}").replace("{there}", there)


# What the game master knows

def _town(scene) -> str:
    """The town they are in: a house and the town below it are one."""
    return scene.land["map"]["town"] if sect.home(scene) else scene.world.thing(scene.world.town(scene.place["id"]))["name"]


def morning(scene, day=None) -> str:
    """What the beginners are taught today: each house goes through the lessons in an order of its own, and a tale may have one for the day."""
    if not sect.home(scene):
        return ""
    tale, own = of(scene.world)
    if day is None:
        day = scene.world.now // DAY
    if tale and (at := day - own["began"]) < len(tale["lessons"]):
        lesson = tale["lessons"][at]
        return f"{lesson['name']}, with {lesson['who']}, {lesson['where']}. {lesson['lesson']}"
    lessons = book.lessons().copy()
    turn, at = divmod(day, len(lessons))
    random.Random(f"{scene.world.reign} {scene.land['house']} {turn}").shuffle(lessons)
    name, truth, lesson = lessons[at]
    return f"{name}, with somebody of the house who knows the subject. {lesson} What every pupil has understood at the end of it, because the teacher says it outright, in the words of this world: {truth}"


def afternoon(scene, words: str, ask) -> str:
    """An afternoon class is settled like a turn of duty, before the passage is written."""
    if not re.search(r"\b(lessons?|class)\b", words, re.I) or not (teacher := courses.afternoon(scene)):
        return ""
    if "afternoon" in words.lower() or named(teacher, words.title()) or scene.world.now % DAY >= 13 * HOUR and not re.search(r"morning|common", words, re.I):
        return teacher if ask(ATTENDS, f"What they do: {words}\nAnswer:", SHAPE) == "YES" else ""
    return ""


def attends(scene, words: str, ask) -> dict:
    """What this passage is if they go to the lesson of the day: whatever else goes on has as many moves left as before."""
    if not re.search(r"\b(lessons?|class)\b", words, re.I) or not (lesson := morning(scene)) or ask(ATTENDS, f"What they do: {words}\nAnswer:", SHAPE) != "YES":
        return {}
    return {"order": LESSON.format(name=scene.actor["name"], lesson=lesson), "left": scene.party["data"].get("scene", 0)}


def page(scene) -> str:
    tale, own = of(scene.world)
    lesson = (today := morning(scene)) and f"Today's lesson for the beginners, in the morning, if they go to it or pass by: {today}"
    if not tale:
        return lesson
    out, town = [f"THE TALE THEY ARE IN, for you alone. {tale['page']}"], _town(scene)
    if truth := [text for finds, text in tale["truth"] if finds <= len(own["found"])]:
        out.append("What lies behind it, as far as anybody could have found out by now. There is more, and as long as it does not stand here you do not know it either: say so, if somebody would have to tell it.\n" + "\n".join(f"- {text}" for text in truth))
    if lesson:
        out.append(lesson)
    finds = {find["town"]: find for find in tale["finds"]}
    if waits := [finds[name] for name in own["dreamt"] if name not in own["found"]]:
        out.append(f"Dreams of {tale['dreamer']} that still wait for an answer. Each is about a town. {tale['dreamer']} does not know which, and somebody who has been there knows it again by what is in the dream, if they are told of it:\n"
                   + "\n".join(f"- {find['town']}{'' if find['land'] == scene.land['key'] else f', in {mortal.region(find['land'])['name']}'}: {find['dream']}" for find in waits))
    if (here := finds.get(town)) and town not in own["found"]:
        out.append(f"Hidden in this town, and known to you alone until you are told that it is found: {here['name']}, {here['spot']}. Nobody here knows of it. What lies around it can be seen like anything else, and nobody is led there.")
    if own["found"]:
        out.append("Found so far: " + "; ".join(f"{finds[name]['name']}, in {name} ({finds[name]['clue']})" for name in own["found"]))
    return "\n".join(out)


# Nights

def dreams(scene) -> dict | None:
    """What the dreamer dreams in the night that goes by now, if it is anything: the players read it as it stands on the page, and the game master goes on from there."""
    tale, own = of(scene.world)
    one = next((one for one in scene.living if one["id"] == own.get("heroes", {}).get(tale.get("dreamer"))), None)
    if not one:
        return None
    if not own["met"]:
        dream = {"text": tale["companion"]["dream"]}
    elif mortal.chance.random() < AGAIN and (find := _next(scene, tale, own, one["body"]["level"])):
        dream = {"text": find["dream"], "find": find["town"]}
    else:
        return None
    return {**dream, "who": one["id"], "told": f"◇ {one['name']} dreams\n\n{dream['text']}", "ask": DREAM.format(name=one["name"], dream=dream["text"]) + f" {tale['companion']['wakes']}" * (not own["met"])}


def _next(scene, tale: dict, own: dict, level: int) -> dict | None:
    """A find that nobody has dreamt of yet, most likely one that they could get to; or an old dream again, as long as enough of them are open."""
    waits = [find for find in tale["finds"] if find["town"] in own["dreamt"] and find["town"] not in own["found"]]
    fresh = [find for find in tale["finds"] if find["town"] not in (*own["dreamt"], *own["found"])]
    if len(waits) >= OPEN or not fresh:
        return mortal.chance.choice(waits) if waits else None
    likely = [(5 if find["land"] == scene.land["key"] else 1) * (5 if atlas.read(find["land"], "cities")[find["town"]]["level"] <= level + NEAR else 1) for find in fresh]
    return mortal.chance.choices(fresh, likely)[0]


def dreamt(scene, dream: dict | None) -> None:
    """The night is over: the dream is one of those that wait, and whoever came in the first one is there."""
    if not dream:
        return
    world, (tale, own) = scene.world, of(scene.world)
    if "find" in dream:
        world.set("tale", {**own, "dreamt": list(dict.fromkeys([*own["dreamt"], dream["find"]]))})
        return
    one, who = tale["companion"], own["heroes"][tale["dreamer"]]
    spirit = world.add("person", one["name"], one["about"], hidden=one["hidden"], place=scene.place["id"], region=scene.party["region"], data={"spirit": world.now // DAY, "level": 1, "bound": who})
    world.feels(spirit, who, 2, one["why"])
    world.learns([who], spirit)
    world.set("tale", {**own, "met": True})


# What they find, and what they draw

def reached(scene, words: str, ask) -> str:
    """What lies hidden in this town, if the character's own words come to the spot. It is theirs once it has been told (``keeps``)."""
    tale, own = of(scene.world)
    town = _town(scene)
    find = next((find for find in tale.get("finds", []) if find["town"] == town and town not in own["found"]), None)
    if not find or "YES" not in ask(REACHES, f"The spot: {find['spot']}\nWhat they do: {words}\nAnswer:", SHAPE):
        return ""
    scene.find = find
    feels = any(one["id"] == own["heroes"][tale["dreamer"]] for one in scene.living)
    return FOUND.format(actor=scene.actor["name"], spot=find["spot"], name=find["name"], look=find["look"], clue=find["clue"], feeling=FEELING.format(dreamer=tale["dreamer"], feeling=find["feeling"]) * feels)


def keeps(scene) -> list[dict]:
    """Whoever has found it holds it now."""
    if not (find := scene.find):
        return []
    world, own = scene.world, scene.world.setting("tale")
    world.learns(scene.ids, world.add("item", find["name"], f"{find['look']} {find['clue']}", holder=scene.actor["id"], region=scene.party["region"]))
    world.set("tale", {**own, "found": [*own["found"], find["town"]]})
    return [{"type": "got", "text": f"{scene.actor['name']} now carries: {find['name']}"}]


def draws(scene, words: str) -> str:
    """The cards that come when the player's words turn to the deck: one if they ask for one, else three."""
    tale, _ = of(scene.world)
    deck = tale.get("cards", {})
    if not deck or not re.search(rf"\b{TURNS}\b[^.!?]*\b(cards?|deck|{re.escape(deck['name'])})\b|\b(cards?|deck)\b[^.!?]*\b{TURNS}\b", words, re.I) or not (holder := next((one for one in scene.living if any(item["name"] == deck["name"] for item in scene.items(one["id"]))), None)):
        return ""
    cards = mortal.chance.sample(deck["cards"], 1 if re.search(r"\b(a|one|single) (single )?card\b", words, re.I) else 3)
    scene.marks.append({"type": "done", "text": "Drawn: " + ", ".join(card["name"] for card in cards)})
    return DRAWN.format(holder=holder["name"], deck=deck["name"], cards="".join(f"\n- {card['name']}. On it: {card['picture']} Readers say: {card['says']}" for card in cards))
