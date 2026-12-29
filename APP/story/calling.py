"""The lesson before the waking. Somebody hears what the Ways are, says what has never let them go, asks about a Way or tries one for a breath, and then those come to them that are closest to who they are.

It is held by whoever is to wake them. Whoever wakes alone turns it over by themselves.
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import dao, mortal

MANY, KEPT = 4, 10  # the Ways that come to somebody, and how much of what they have said is remembered

LESSON = """({where} {name} says or does this: {text}
{answers} If {name} asks about a Way, one hears and sees what it is like: what somebody can do with it in the first weeks, what it asks of them every day, and what became of one who walked it badly. If {name} tells something about themselves, that very thing is taken up, and one or two Ways are held against it by name, with what they have to do with it; whenever it fits as well, one of the two is a plain skill. If {name} wants to feel or try one, {tries}
All the Ways that can be opened in {name} are in this list, and nothing can be done with any of them but what stands there. A plain one is a skill of the hands, the body or the wits, which anybody can begin and which goes on, with a power behind it, to where nobody can explain it any more. It counts for as much as any other.
{ways}
{others}{passed}Before this, {name} has said: {before}
Tell it the way people talk, with one Way or two and never a list. No Way wakes for good here, none is chosen, and nobody tells {name} which to take. Stop at a question that only {name} can answer, or at something that they can try with their own hands.)"""
CLASS = "This is the lesson before the waking, and {teacher} holds it. Whoever is to be woken learns first what they are asking for. The others wait, listen and have opinions of their own, and nobody hurries {name}."
ALONE = "Something in {name} is awake or about to wake, and nobody is there to ask about it. They turn it over alone."
ANSWERS = ("{teacher} answers {name}, and nobody else gets so much of that voice this evening.", "What answers {name} is what they have seen and heard themselves: somebody they once watched who walked such a Way, close up, and what their own body does when they think of it.")
TRIES = ("somebody there who walks it lays a hand on them and lends them a thread of their own power for the length of one breath. Say what that is like in the body, what they can do for that one breath, and whether it sits in them like something they have always had or like somebody else's shoes.",
         "they try, and for the length of one breath something comes of it. Say what that is like in the body, and whether it sits in them like something they have always had or like somebody else's shoes.")
OTHERS = "Nobody here opens these in somebody new, and if {name} asks for one of them they are told so, and what people say about it: {others}.\n"
PASSED = "These have come to {name} already, and none of them was it: {passed}.\n"

OFFER = """The passage is told and the player is reading it. {name} is about to be woken to a Way, and may still say, ask or try something first. What could that be? Answer with these four lines and nothing else, each with one thing:
TELL | I ...
TELL | I ...
ASK | I ...
TRY | I ...
TELL says one true thing about {name} that has never let them go: what they did, made or lost, what they could always do, or what they could never stand by and watch. It comes out of what stands above and names something that one can see. The two are as unlike each other as can be. The first is about something that hands, legs or wits can do, the second about something that nobody can explain.
ASK goes to one Way that the story has named, or to something that somebody there can do, and wants to know one hard thing about it. TRY takes hold of something with their own hands, or asks to feel one Way for the length of a breath.
Each has 6 to 25 words, plain and concrete, as {name} would say it. Never hint which is wise, and never offer what was just done."""
KINDS = ("TELL", "TELL", "ASK", "TRY")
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
    """Those that can be opened in somebody here: on a path that is taught in this land, and that the book allows if they have woken by one."""
    data = scene.actor["data"]
    walks = {*dao.methods()[data["book"]]["paths"]} if "book" in data else {*dao.PATHS} - (set() if "way" in data else {*scene.land.get("untaught", ())})  # a school takes only those who can walk a path it knows
    return [name for name, row in scene.world.bodies.offer(data["background"], list(dao.aspects()))["ways"].items() if row.keys() & walks]


def _listed(names: list[str]) -> str:
    return "\n".join(f"{name} ({'a plain skill' if (one := told()[name])['kind'] == 'plain' else 'a power'}): {one['does']} It suits {one['suits'][0].lower()}{one['suits'][1:]} When it goes wrong: {one['wrong']}" for name in names)


def two(scene) -> str:
    """The two Ways that a teacher begins the lesson with: a plain skill, and something that nobody would take for one."""
    names, at = ways(scene), scene.actor["id"]
    return " ".join(f"the {(name := (some := [each for each in names if told()[each]['kind'] == kind])[at % len(some)])}: {told()[name]['does']}" for kind in ("plain", "power"))


def answers(scene, text: str) -> str:
    """What somebody says, asks or tries before they wake. Whoever has been offered their Ways and finds that none of them is theirs goes back to this."""
    one, data = scene.actor, scene.actor["data"]
    if data["trial"] == "offered":
        data.update(trial="weighing", passed=[*data.get("passed", []), *(way["name"] for way in data.pop("offer")["ways"])])
    names, before = ways(scene), data.get("calls", [])
    data["calls"] = [*before, text][-KEPT:]
    alone = bool({"book", "road"} & data.keys())
    who = {"name": one["name"], "teacher": data.get("teacher") or scene.land["host"]}
    others = [name for name, way in dao.every().items() if name not in names and way["grade"] < 3]
    return LESSON.format(**who, text=text, where=(ALONE if alone else CLASS).format(**who), answers=ANSWERS[alone].format(**who), tries=TRIES[alone], ways=_listed(names), before=" / ".join(before) or "nothing yet",
                         others=OTHERS.format(**who, others=", ".join(others)) if others and not alone else "", passed=PASSED.format(**who, passed=", ".join(data["passed"])) if data.get("passed") else "")


def opens(scene, ask) -> list[dict]:
    """The Ways that come to somebody who wakes, the closest to who they are first, each with ``why``."""
    data, names = scene.actor["data"], ways(scene)
    deeds, said, passed = data.get("deeds", []), data.get("calls", []), data.get("passed", [])
    question = ASKED.format(seen=scene.seen(), deeds="WHAT THEY DID WHEN IT COUNTED\n" + "\n".join(f"- {deed['text']}" for deed in deeds) + "\n\n" if deeds else "", said="\n".join(f"- {each}" for each in said) or "Nothing.",
                            passed=f"WHAT CAME TO THEM AND WAS NOT THEIRS\n{', '.join(passed)}\n\n" if passed else "", ways=_listed(names), many=MANY)
    line = 'line ::= ("' + '" | "'.join(names) + '") " | " [^\\n|]+'
    found = {}
    for name, _, why in (row.partition("|") for row in ask(PICK, question, "root ::= " + ' "\\n" '.join(["line"] * MANY) + "\n" + line).splitlines()):
        if (name := name.strip(" *-")) in names:
            found.setdefault(name, why.strip())
    if not found:
        raise ValueError("nothing has answered yet. Try again.")
    return [{"name": name, "why": why} for name, why in found.items()]
