"""The lesson before the waking. Somebody is asked four things about themselves, hears with every answer what the Ways are, and after the last one those come to them that are closest to who they are.

It is held by whoever is to wake them. Whoever wakes alone turns it over by themselves. They may ask about a Way at any time, or feel one for a breath, and the question waits.
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import dao, houses, mortal

MANY = 4  # the Ways that come to somebody

# What is asked, as the page shows it, and how it is put to them.
QUESTIONS = (("What do you like doing enough to keep practising?", "What does {name} like doing enough to keep practising?"),
             ("When someone is in trouble, what do you do first?", "When someone is in trouble, what does {name} do first?"),
             ("What would you refuse to do, even for good pay?", "What would {name} refuse to do, even for good pay?"),
             ("What do you want to be able to do one day?", "What does {name} want to be able to do one day?"))

LESSON = """({where} {name} says or does this: {text}
Follow that move first. If they turn to someone, let that person answer. If they turn away from the lesson, stay with what interests them here. If they ask about a Way, {answers} If they ask to try one, {tries} Otherwise let the move stand on its own. Only explain a Way when it bears on what they did, with one concrete example.
These are the limits of the Ways open to {name}. A plain skill can grow as far as any other.
{ways}
{others}{passed}Before this, {name} has said: {before}
{next} The player can already see the question. Never answer it for them. No Way is chosen yet.)"""
NEXT = ("The player has other business. The question is on the page and it still stands: {question} Leave it there without asking again.", "That was an answer. The next question for {name} is: {question}")
OPEN = "These Ways have come to {name}, and {name} is still to say which of them it is, or that it is none of them: {came}. At the end that stands open again."
LAST = """({where} {name} says or does this: {text}
That answers the last of the four questions. All that {name} has said, in this order:
{before}

Out of it these come to {name}, the closest first:
{came}
{passed}
{closes} First what {name} has just said is taken up. Then comes, in two or three sentences, what all of it has in common, with one thing in it that they have not noticed themselves. After that the Ways are named, all of them, each in one or two sentences with what one does with it and what in {name}'s own words has called it. A plain skill counts for as much as a power. None of them wakes yet, and nobody says which to take: {name} may take one, or say that none of them is theirs. Stop there.)"""
CLOSES = ("{teacher} has heard enough and says it to {name}'s face, and the others have gone quiet to hear it.", "Nobody is there to say it. It comes to {name} the way one suddenly understands something about oneself, close up and in the body.")
ANSWERED = """Somebody has been asked a question about themselves. You read what they say or do next. Is it an answer to the question, or do they ask or try something first?
ANSWER: they say something about themselves, however short: what they did, do, want, fear or refuse, or which Way is theirs. It need not be polite or fit the question well.
ASK: they only want to know something, or to see, feel or try something, and say nothing about themselves.

Question: What do you like doing enough to keep practising? They: I like working with rope.
Answer: ANSWER
Question: What do you like doing enough to keep practising? They: What can one do with the Way of Chains?
Answer: ASK
Question: When someone is in trouble, what do you do first? They: Run.
Answer: ANSWER
Question: When someone is in trouble, what do you do first? They: I ask the teacher to let me take root in the dirt for one breath.
Answer: ASK
Question: What would you refuse to do, even for good pay? They: None of these. I want something to do with the dead.
Answer: ANSWER
Question: What do you want to be able to do one day? They: How did you get the girl her mouth back?
Answer: ASK"""
CLASS = "{teacher} teaches the new pupils. The others can talk and the lesson can wait."
ALONE = "{name} is finding their own Way. There is no teacher. The questions on the page are for the player, not spoken by people here."
ANSWERS = ("the teacher can show what a beginner can do.", "let them discover how it works through their senses.")
TRIES = ("a pupil can lend them a little power for one breath. Show exactly what they manage in that breath.",
         "show what happens for one breath and where their power runs out.")
OTHERS = "Nobody here opens these in somebody new, and if {name} asks for one of them they are told so, and what people say about it: {others}.\n"
PASSED = "These have come to {name} already, and none of them was it: {passed}.\n"

OFFER = """{name} has been asked: {question} Give four short moves in this order:
TELL | I ...
TELL | I ...
ASK | I ...
ASK | I ...
Each TELL answers that question in everyday words. Give two different answers, a preference or something they would do. No stories about the past.
The first ASK takes up the last thing somebody said or did. The second lets the player do something else here, look around or try something within reach. Both leave the question open. Each move takes 5 to 16 words."""
KINDS = ("TELL", "TELL", "ASK", "ASK")
FOUR = "root ::= " + ' "\\n" '.join(f'"{kind} | I " deed' for kind in KINDS) + "\ndeed ::= [^\\n;:—]+ [.?]"

PICK = f"""Somebody is about to be woken to one of the Ways of this world. You have watched them for a long time, and you know the Ways. You say which {MANY} of them come closest to who this is.
What they have said themselves in the lesson before the waking counts most, and the last thing they said most of all: a Way that they ask for comes first. After that comes what they did when it counted, and then the life that they come from. Go by what a thing means to them. A word that it shares with the name of a Way says nothing.
Whoever wants something that no Way has by name gets the ones that they could do it with. Whoever says that they want nothing strange gets plain skills only, and whoever wants no blade gets none. If they leave it open, there are plain skills and powers among the {MANY}. A Way that they turned down never comes again, unless they have asked for it by name since.
Answer with {MANY} lines and nothing else, the closest first, and every one of them another kind of life:
name of the Way, exactly as in the list | one sentence to them, 12 to 30 words, with "you" in it, that takes up one thing they said, did or lived through and says what it has to do with this Way. It is said the way people talk, without praise and without a riddle."""
ASKED = "{seen}\n{deeds}WHAT THEY SAID BEFORE THE WAKING, THE LAST THING LAST\n{said}\n\n{passed}THE WAYS\n{ways}\n\nWho is it, and which {many} are theirs?"


@lru_cache(maxsize=1)
def told() -> dict[str, dict]:
    """What a Way is, in the words of somebody who explains it to a pupil: its ``kind``, what one ``does`` with it, whom it ``suits`` and how it goes ``wrong``."""
    text = (mortal.REGIONS / "calling_ways.md").read_text(encoding="utf-8")
    return {block.partition("\n")[0].strip(): dict(re.findall(r"^(\w+): (.+)$", block, re.M)) for block in re.split(r"^## ", text, flags=re.M)[1:]}


def ways(scene) -> list[str]:
    """Those that can be opened in somebody here: on a path that is taught in this land, and that the book allows if they have woken by one. A pupil needs a licensed master for a watched or sealed Way. Those who wake outside a house are free of its rules."""
    data = scene.actor["data"]
    walks = {*dao.methods()[data["book"]]["paths"]} if "book" in data else {*dao.PATHS} - (set() if "way" in data else {*scene.land.get("untaught", ())})  # a school takes only those who can walk a path it knows
    shut = () if {"book", "road", "way"} & data.keys() else scene.land["closed"]
    return [name for name, row in scene.world.bodies.offer(data["background"], list(dao.aspects()))["ways"].items() if row.keys() & walks and name not in shut]


@lru_cache(None)
def _whispers(land):
    schools = {}
    for key in (land, *houses.every(land)):
        house = mortal.region(key)
        for way in houses.teachings(key):
            schools.setdefault(way, []).append(house["sect"])
    return {way: " Pupil whispers: " + ", ".join(names) + "." for way, names in schools.items()}


def _others(land, names, pupil):
    if not (register := land["register"]):
        others = [name for name, way in dao.every().items() if name not in names and way["grade"] < 3]
        return OTHERS.format(name=pupil, others=", ".join(others))
    schools = _whispers(land["key"])
    lines = [f"If {pupil} asks about a Way below, the teacher refuses in the words people use here. Only another pupil whispers afterwards where to learn it. The teacher never names a house."]
    lines.extend(f"{way}: {row['says']}{schools.get(way, '')}" for way, row in register.items() if way not in names)
    return "\n".join(lines) + "\n"


def _listed(names: list[str], register=None, *, lesson=False) -> str:
    return "\n".join(f"{name} ({register[name]['phase'] + ', ' if register else ''}{'a plain skill' if (one := told()[name])['kind'] == 'plain' else 'a power'}): {one['does']}"
                     + ("" if lesson else f" It suits {one['suits'][0].lower()}{one['suits'][1:]} When it goes wrong: {one['wrong']}") for name in names)


def two(scene) -> str:
    """The two Ways that a teacher begins the lesson with: a plain skill, and something that nobody would take for one."""
    names, at = ways(scene), scene.actor["id"]
    return " ".join(f"the {(name := (some := [each for each in names if told()[each]['kind'] == kind])[at % len(some)])}: {told()[name]['does']}" for kind in ("plain", "power"))


def asked(data: dict) -> dict:
    """The question before them. When none of the Ways that came was theirs, it is the last one again."""
    number = min(data.get("answered", 0), len(QUESTIONS) - 1) + 1
    return {"number": number, "of": len(QUESTIONS), "text": QUESTIONS[number - 1][0]}


def _passed(data: dict) -> list[str]:
    """The Ways that came to them and were not theirs, once they answer again."""
    return [*data.get("passed", []), *(way["name"] for way in data.get("offer", {"ways": ()})["ways"])]


def hears(scene, text: str, judge, ask) -> tuple[str, bool, list[dict]]:
    """Something said in the lesson, whether it answers the question, and after the last answer the Ways that come."""
    data = scene.actor["data"]
    now = asked(data)
    if (scene.offered().get("ways", {}).get(text) or judge(ANSWERED, f"Question: {now['text']} They: {text}\nAnswer:", 'root ::= "ANSWER" | "ASK"')) == "ASK":
        return text, False, []
    text = f"{now['text']} {text}"
    return text, True, opens(scene, ask, [*data.get("calls", []), text], _passed(data)) if now["number"] == now["of"] else []


def answers(scene, text: str, answered: bool, came: list[dict]) -> str:
    """What the lesson makes of it: the next question, the same one again, or the Ways."""
    one, data, names = scene.actor, scene.actor["data"], ways(scene)
    before = data.get("calls", [])
    data["calls"] = [*before, text]
    if answered:
        data.update(answered=asked(data)["number"], passed=_passed(data), trial="offered" if came else "weighing")
        data.pop("offer", None)
    if came:
        data["offer"] = {"ways": came}
    alone, passed = bool({"book", "road"} & data.keys()), data.get("passed")
    who = {"name": one["name"], "teacher": data.get("teacher") or scene.land["host"]}
    where, turned = (ALONE if alone else CLASS).format(**who), PASSED.format(**who, passed=", ".join(passed)) if passed else ""
    register = scene.land["register"] if not alone else {}
    if register:
        where += " The teacher names the phase of each Way as it comes up and points out any that have none."
    if came:
        return LAST.format(**who, text=text, where=where, before="\n".join(f"- {each}" for each in data["calls"]), passed=turned, closes=CLOSES[alone].format(**who),
                           came="\n".join(f"{_listed([way['name']], register)} It has called them because: {way['why']}" for way in came))
    ends = OPEN.format(**who, came=", ".join(way["name"] for way in data["offer"]["ways"])) if "offer" in data else NEXT[answered].format(**who, question=QUESTIONS[asked(data)["number"] - 1][1].format(**who))
    return LESSON.format(**who, text=text, where=where, answers=ANSWERS[alone].format(**who), tries=TRIES[alone], ways=_listed(names, register, lesson=True), before=" / ".join(before) or "nothing yet", passed=turned, next=ends,
                         others=_others(scene.land, names, one["name"]) if not alone else "")


def opens(scene, ask, said: list[str], passed: list[str]) -> list[dict]:
    """The Ways that come to somebody who wakes, the closest to who they are first, each with ``why``."""
    names, deeds = ways(scene), scene.actor["data"].get("deeds", [])
    question = ASKED.format(seen=scene.story() + "\n\n" + scene.sheet(scene.actor, secrets=False), deeds="WHAT THEY DID WHEN IT COUNTED\n" + "\n".join(f"- {deed['text']}" for deed in deeds) + "\n\n" if deeds else "", said="\n".join(f"- {each}" for each in said),
                            passed=f"WHAT CAME TO THEM AND WAS NOT THEIRS\n{', '.join(passed)}\n\n" if passed else "", ways=_listed(names), many=MANY)
    line = 'line ::= ("' + '" | "'.join(names) + '") " | " [^\\n|]+'
    found = {}
    for name, _, why in (row.partition("|") for row in ask(PICK, question, "root ::= " + ' "\\n" '.join(["line"] * MANY) + "\n" + line).splitlines()):
        if (name := name.strip(" *-")) in names:
            found.setdefault(name, why.strip())
    if not found:
        raise ValueError("nothing has answered yet. Try again.")
    return [{"name": name, "why": why} for name, why in found.items()]
