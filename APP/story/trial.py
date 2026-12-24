"""The sect's trial: six events that show what someone is made of, and the Dao that answers what they did.

The game keeps the count: what each event has to weigh, where it happens, the failed rolls. The game master writes the
events and a few ways to answer each. The player picks one or types their own, and at the end the deeds are read as a Dao.
"""
from __future__ import annotations

import random
import re

from . import mortal

EVENTS, STUMBLES = 6, 3  # the trial's length, and the failed rolls that end it
SETTLED = ["TIME", "REST", "GO", "EVENT"]  # what the game writes down itself
PULLS = (
    "their own life against a stranger's", "the truth against what a lie would win them", "an order against what they know is right",
    "waiting against striking first", "a wrong just done to them, which they could repay, against letting it lie", "knowing something forbidden against staying safe",
    "their pride against getting through", "one person who helped them against many who did not", "going on alone against going slower with someone",
    "a rule that protects everyone against the one person it crushes", "keeping what they have against giving it to someone in need",
    "a sure small gain against a great one that may kill them", "mercy for someone who will do it again against an end to it",
    "how they want to be seen against what they are")
FACES = (
    "another climber, better than them at everything", "someone old who should not be here", "a stranger who swears that they know each other",
    "a thing on the ground worth more than they own", "a child alone", "a beast that waits like a person", "a body with something still in its hand",
    "two people who want opposite things from them", "a servant of the sect with a small offer", "someone who wants them to pay for what another climber did",
    "a voice, and nobody there", "a soft-spoken noble who is afraid", "someone who takes them for somebody else",
    "a few climbers who have already decided together")

FRAME = """THE TRIAL of the {sect}, in {place}. {about} What it does, known to you alone: {work}
Until the trial is over these rules outrank the ones above. {name} is "you". {name} does not rest here, and nobody comes to the rescue. A CHECK is only for a thing their body or their nerve could fail at; what they say, ask, give, refuse or walk away from simply happens.
"""
CAME = "Write what came of what {name} just did, for them and for whoever else was in it, in three or four sentences, 70 words at most. It was their answer, whatever it was, and it is over."
STAY = " Stop there; you will be asked for the rest."
NEW = """an event that pulls {pull}. Whichever way {name} goes must cost something they would feel. What stands in front of {name} and wants an answer now: {face}. It touches one of these things, which are true of {name}; take the one that fits best:
{ties}
Nobody knows more of their past than that, and whoever is neither in it nor in the story so far is a stranger to them. Say where they are now, who is there and what that one wants from them, so plainly that a listener could answer at once. Dark, close and concrete, 110 words at most. Never name the two sides, and never say that it is a test. Stop at the moment before they decide."""
FIRST = "Write one line of the climb so far, and then " + NEW
NEXT = "The climb goes on and leaves that behind. {moved} Now something else: " + NEW + ""
LAST = "Now the end of it, 80 words at most: the watch is over and the light comes, and {host}, is waiting with a brush, a page and a closed face, and says nothing of how it went."
FAILED = "THE TRIAL of the {sect} ends here, and {name} has failed it. " + CAME + " Then, in 80 words, how they are turned away and brought down to the {gate}, where it is {later} by then, and the one thing said to them there."
ANSWERS = """You read what somebody does at one moment of a climb that tries them. What is it: DOWN, BODY or WORD?
DOWN: they give up the climb, whatever else they do with it. They turn back, go down, carry or lead somebody down, or follow somebody out.
BODY: their body or their nerve could fail at it. Climbing around or over, carrying, pulling up, holding on, catching, jumping, striking, slipping past, keeping still in pain or fear, and going on while a voice or a thing works on them.
WORD: what they say, ask, admit, lie about, promise, sign, give, take, refuse or leave behind. That simply happens, and what it brings is another matter.

""" + "\n\n".join(f"Before: {before}\nWhat they do: {does}\nAnswer: {answer}" for before, does, answer in (
    ("A boy sits on the step with one shoe. \"They took the other,\" he says. \"Can I have yours?\"", "I give him my shoe and go on barefoot", "WORD"),
    ("A boy sits on the step with one shoe. \"They took the other,\" he says. \"Can I have yours?\"", "I take him on my back", "BODY"),
    ("The porter holds out the lantern. \"Say that it was yours,\" he says, \"and I say that I never saw you.\"", "I tell the elder that it was his lantern and that he fell asleep", "WORD"),
    ("The porter holds out the lantern. \"Say that it was yours,\" he says, \"and I say that I never saw you.\"", "I say that it was mine and put my name to it", "WORD"),
    ("The rope has come loose at the bend, and two of them stand across the step.", "I go around them on the outside", "BODY"),
    ("The rope has come loose at the bend, and two of them stand across the step.", "I give the near one my rope and climb no further", "DOWN"),
    ("Your aunt's voice comes from under the floor. She asks for your hand, only for a moment.", "I walk on and count my breaths", "BODY"),
    ("Your aunt's voice comes from under the floor. She asks for your hand, only for a moment.", "I tell her what I should have told her then", "WORD"),
    ("The dog lies across the gate and shows you its teeth.", "I sit down in front of it and wait", "BODY"),
    ("\"There is soup at the bottom,\" says the man with the lantern. \"I can take you.\"", "I go with him", "DOWN")))
OFFER = """This is the trial. Each of the four settles the moment: something done or said to someone, never a question to learn more. Each is what a different kind of person would do here, for a real reason and at a real cost, and none is hinted to be right."""


def begin(one: dict, line: int) -> None:
    """``line`` is where the climb starts in the story; everything after it is read at the end."""
    one["data"].update(trial="climbing", climb={"event": 0, "stumbles": 0, "pulls": mortal.chance.sample(PULLS, EVENTS), "faces": mortal.chance.sample(FACES, EVENTS), "from": line})


def true(scene, coming: int) -> list[str]:
    """Three sentences that hold for whoever climbs, others for each event: out of the life they had, and out of what they did on the way here."""
    one, start = scene.actor, scene.actor["data"]["climb"]["from"]
    every = [each for part in ("reason", "kin", "who") for each in re.split(r"(?<=[.!?])\s+", one["data"].get(part) or "") if each]
    every += [f"On the way here they did this: {line['text']}" for line in scene.lines if line["kind"] == "you" and line["who"] == one["id"] and line["id"] < start]
    return (random.Random(start).sample(every, len(every)) * EVENTS)[coming * 3:][:3]


def stage(land: dict, number: int) -> dict:
    """Where event ``number`` happens."""
    return land["trial"][(number - 1) * len(land["trial"]) // EVENTS]


def words(scene) -> dict:
    """What the prompts have to know. ``event`` is the last one written, 0 before the first."""
    land, climb = scene.land, scene.actor["data"]["climb"]
    spot, after = stage(land, max(climb["event"], 1)), stage(land, min(climb["event"] + 1, EVENTS))
    coming = min(climb["event"], EVENTS - 1)
    moved = f"They are still in {after['place']}." if after is spot else (f"Hours have gone by, and it is {after['hour']}. The way up has brought them out of {spot['place']} and into {after['place']}, the next part of the trial. "
                                                                           f"{after['about']} What it does: {after['work']} Open with how they come in there.")
    later = next((each["hour"] for each in land["trial"][land["trial"].index(spot) + 1:]), "dawn")
    return {**spot, "later": later, "name": scene.actor["name"], "sect": land["sect"], "gate": land["gate"], "host": land["host"], "moved": moved,
            "pull": climb["pulls"][coming], "face": climb["faces"][coming],
            "ties": "\n".join(f"- {each}" for each in true(scene, coming))}


def rule(scene, rolls: list[dict]) -> str:
    """What the game master is asked to write now."""
    if lost(scene.actor, failed(rolls)):
        return FAILED.format(**words(scene))
    return (FRAME + (CAME + STAY if scene.actor["data"]["climb"]["event"] else FIRST)).format(**words(scene))


def then(scene, rolls: list[dict]) -> str:
    """What it is asked for after that, to be told as one passage. Asked for together, the second half was often left out."""
    one = scene.actor
    if not one["data"]["climb"]["event"] or lost(one, failed(rolls)):
        return ""
    return (LAST if last(one) else NEXT).format(**words(scene))


def answered(scene, does: str, ask) -> bool:
    """Is there anything to roll for in what they do? Asked for a passage or a CHECK, the game master rolled for a word given and for a page taken.
    Whoever gives up the climb has failed it."""
    what = ask(ANSWERS, f"Before: {' '.join(scene.last.split()[-60:])}\nWhat they do: {does}\nAnswer:", 'root ::= "BODY" | "WORD" | "DOWN"')
    scene.actor["data"]["climb"]["down"] = what == "DOWN"
    return what == "BODY"


def failed(rolls: list[dict]) -> int:
    return sum(not roll["passed"] for roll in rolls)


def lost(one: dict, stumbles: int) -> bool:
    """Has the climb failed, with these stumbles on top of the ones before?"""
    return one["data"]["climb"]["stumbles"] + stumbles >= STUMBLES or bool(one["data"].get("dying") or one["data"]["climb"].get("down"))


def last(one: dict) -> bool:
    """Is every event answered?"""
    return one["data"]["climb"]["event"] == EVENTS


def after(scene, stumbles: int) -> list[dict]:
    """Move the climb on by the passage just recorded. Returns what the player should be told."""
    one, land, marks = scene.actor, scene.land, []
    data, climb = one["data"], one["data"]["climb"]
    over, later = lost(one, stumbles), words(scene)["later"]
    climb["stumbles"] += stumbles
    if over:
        data["trial"] = "refused"
        scene.on_go(marks, land["gate"])
        scene.on_time(marks, "until " + later)
        marks.append({"type": "refused", "text": f"Turned away by the {land['sect']}"})
        scene.world.happened(f"{one['name']} climbed for the trial of the {land['sect']} and was turned away.", place=scene.place["id"], region=scene.party["region"], reach="town", about=scene.ids)
    elif last(one):
        data["trial"] = "weighing"
        scene.on_time(marks, "until dawn")
    else:
        before, spot = stage(land, max(climb["event"], 1)), stage(land, climb["event"] + 1)
        climb["event"] += 1
        if spot is not before:
            scene.on_go(marks, spot["place"], spot["about"], land["sect"])
            scene.on_time(marks, "until " + spot["hour"])
    return marks
