"""The sect's trial: six events that show what someone is made of, and the Dao that answers what they did.

What the trial is, each land says for itself: its stages, who or what goes along through all of it, and whether the dice are for
what one does or for what one says. The game keeps the count: what happens in each event and where, and the failed rolls. The game master
tells the events and writes a few ways to answer each. The player picks one or types their own, and at the end the deeds are read as a Dao.
"""
from __future__ import annotations

from functools import lru_cache
import random
import re

from . import houses, mortal

EVENTS, STUMBLES = 6, 3  # the trial's length, and the failed rolls that end it
SETTLED = ["TIME", "REST", "GO", "EVENT"]  # what the game writes down itself

FRAME = """THE TRIAL of the {sect}: {is}. {name} is in {place} now. {about} What it does, known to you alone: {work}{along}
Until the trial is over these rules outrank the ones above. {name} is "you". {name} does not rest here, and nobody comes to the rescue.
"""
CAME = "Write what came of what {name} just did, for them and for whoever else was in it, in three or four sentences, 70 words at most. It was their answer, whatever it was, and it is over."
STAY = " Stop there; you will be asked for the rest."
NEW = """this:
{event}
Let it happen to {name}, just as it stands there, and leave out whatever else has happened here. Say where they are now, who is there, what that one wants from them and what it costs, so plainly that a listener could answer at once. {whose} Dark, close and concrete, 110 words at most. Never say that it is a test. Stop at the moment before they decide."""
OWN = """It is about {name}'s own past. Take that from what is true of them, and from this before all:
{ties}
"""
OTHERS = "Everybody new in it is a stranger to {name}, and it is about them, never about {name}'s family or home."
FIRST = "Write one line of how the trial has begun for {name}, and then " + NEW
NEXT = "The trial goes on, and what was there just now and whoever was in it stay behind. {moved} Now something else, " + NEW
LAST = "Now the end of it, 80 words at most: {end}. Nobody says how it went."
FAILED = "THE TRIAL of the {sect} ends here, and {name} has failed it. " + CAME + " Then, in 80 words, how they are turned away and brought back to the {gate}, where it is {later} by then, and the one thing said to them there."
ANSWERS = """You read what somebody does at one moment of a trial. What is it: OUT, BODY or WORD?
OUT: they give up the trial, whatever else they do with it. They turn back, go home, carry or lead somebody home, or follow somebody out.
BODY: their body or their nerve could fail at it. Climbing around or over, riding, swimming, carrying, pulling up, holding on, catching, jumping, striking, slipping past, keeping still in pain or fear, and going on while a voice or a thing works on them.
WORD: what they say, ask, admit, lie about, promise, sign, give, take, refuse or leave behind.

""" + "\n\n".join(f"Before: {before}\nWhat they do: {does}\nAnswer: {answer}" for before, does, answer in (
    ("A boy sits on the step with one shoe. \"They took the other,\" he says. \"Can I have yours?\"", "I give him my shoe and go on barefoot", "WORD"),
    ("A boy sits on the step with one shoe. \"They took the other,\" he says. \"Can I have yours?\"", "I take him on my back", "BODY"),
    ("The porter holds out the lantern. \"Say that it was yours,\" he says, \"and I say that I never saw you.\"", "I tell the elder that it was his lantern and that he fell asleep", "WORD"),
    ("The porter holds out the lantern. \"Say that it was yours,\" he says, \"and I say that I never saw you.\"", "I say that it was mine and put my name to it", "WORD"),
    ("The rope has come loose at the bend, and two of them stand across the step.", "I go around them on the outside", "BODY"),
    ("The rope has come loose at the bend, and two of them stand across the step.", "I give the near one my rope and climb no further", "OUT"),
    ("Your aunt's voice comes from under the floor. She asks for your hand, only for a moment.", "I walk on and count my breaths", "BODY"),
    ("Your aunt's voice comes from under the floor. She asks for your hand, only for a moment.", "I tell her what I should have told her then", "WORD"),
    ("The dog lies across the gate and shows you its teeth.", "I sit down in front of it and wait", "BODY"),
    ("The mare has stopped with the water at her chest, and the others are across.", "I lie flat on her neck and let go of the reins", "BODY"),
    ("\"There is soup down there,\" says the man with the lantern. \"I can take you.\"", "I go with him", "OUT")))
GOES = """You read what somebody does at one moment of a trial. Where are they themselves after it: still IN it, or OUT, because they have given it up?
Whoever leaves others behind, sends them home or refuses to help them is still IN. Whoever turns back, goes home, takes somebody home or follows somebody out is OUT.

""" + "\n\n".join(f"What they do: {does}\nAnswer: {answer}" for does, answer in (
    ("I give the near one my rope and climb no further", "OUT"), ("I abandon the old man there", "IN"), ("I tell her that she is dead", "IN"),
    ("I go with the man with the lantern to the soup down there", "OUT"), ("I leave him to the wardens. He chose this.", "IN"), ("I carry the girl home to the town", "OUT"),
    ("I sit down in front of the dog and wait", "IN"), ("I step over the rope and leave", "OUT"), ("I let the herd run and ride after the girl", "IN"), ("I send the two of them home and take their rope", "IN")))
OFFER = """This is the trial. Each of the four settles the moment: something done or said to someone, never a question to learn more. Each is what a different kind of person would do here, for a real reason and at a real cost, and none is hinted to be right."""


@lru_cache(maxsize=None)
def events(key: str) -> dict[str, list[tuple[str, str]]]:
    """What the trial's file has under each title: what may happen in a stage, with a + if it is about the candidate's own past, and who or what may go along."""
    found = re.findall(r"^## (.+) \| .+\n.+\n.+\n((?:[-+] .+\n)+)", houses.page(key)["Trial"], re.M) if "/" in key else re.findall(r"^## (.+)\n((?:[-+] .+\n)+)", (mortal.REGIONS / f"{key}_trial.md").read_text(encoding="utf-8"), re.M)
    return {place: re.findall(r"^([-+]) (.+)$", body, re.M) for place, body in found}


def begin(world, one: dict, line: int, land: dict) -> None:
    """``line`` is where the trial starts in the story; everything after it is read at the end. Some of its places are others for everybody who takes it.
    The rest are empty: whoever others met in theirs has never been there, and what was noted of it is struck. The dead stay, and so do those who live by their fists."""
    draw, stages, along = lambda lot: world.fresh.take(land["house"], f"trial {lot}"), [], land["trial"].get("along")
    for spot in land["trial"]["stages"]:
        new = _another(world, land, spot) if "changes" in spot else {}
        happens = mortal.chance.sample(new["lot"], spot["events"]) if new else [draw(spot.get("lot", spot["place"])) for _ in range(spot["events"])]
        stages.append({**spot, **new, "events": happens})
    for place in (found for spot in stages for found in world.things("kind='place' AND name=? AND region=?", spot["place"], land["key"])):
        world.forget(place["id"])
        for each in world.things("kind='person' AND state='' AND place=? AND json_extract(data,'$.project') IS NULL", place["id"]):
            world.strike(each["id"])
    one["data"].pop("against", None)  # whoever would not take it has thought better of it
    called = lambda lean: mortal.called(land, mortal.chance, lean)["name"]
    one["data"].update(trial="climbing", climb={
        "event": 0, "stumbles": 0, "from": line, "events": [event for spot in stages for event in spot["events"]],
        "stages": [{"place": spot["place"], "about": spot["about"], "work": spot["work"], "hour": spot["hour"], "events": len(spot["events"])} for spot in stages],
        "along": "\n".join(each.format(name=one["name"], man=called("m"), woman=called("f")) for _, each in (draw(along["lot"]) for _ in range(along["count"]))) if along else ""})


def _another(world, land: dict, spot: dict) -> dict:
    """What stands in the place of this one today. A name that is taken is passed over: people live there."""
    while (new := world.fresh.take(land["house"], f"place at {spot['hour']}"))["place"] != spot["place"] and world.named(new["place"], "place", land=land["key"]):
        pass
    return new


def true(scene, coming: int) -> list[str]:
    """Three sentences that hold for whoever is tried, others for each event: out of the life they had, and out of what they did on the way here."""
    one, start = scene.actor, scene.actor["data"]["climb"]["from"]
    every = [each for part in ("reason", "kin", "who") for each in re.split(r"(?<=[.!?])\s+", one["data"].get(part) or "") if each]
    every += [f"On the way here they did this: {line['text']}" for line in scene.lines if line["kind"] == "you" and line["who"] == one["id"] and line["id"] < start]
    return (random.Random(start).sample(every, len(every)) * EVENTS)[coming * 3:][:3]


def stage(climb: dict, number: int) -> dict:
    """Where event ``number`` happens."""
    return [spot for spot in climb["stages"] for _ in range(spot["events"])][number - 1]


def begun(scene) -> str:
    """The player's first step, as the game master is told it."""
    return scene.land["trial"]["begins"].format(name=scene.actor["name"], along=scene.actor["data"]["climb"]["along"])


def tells(land: dict, climb: dict) -> str:
    """What whoever is in it can see of how it stands, besides the count."""
    held = land["trial"]
    count = [held["count"].format(left=held["left"][max(climb["event"], 1) - 1])] if "left" in held else []
    return " ".join([line.format(along=climb.get("along")) for line in held.get("tells", [])] + count)


def words(scene) -> dict:
    """What the prompts have to know. ``event`` is the last one written, 0 before the first."""
    land, climb = scene.land, scene.actor["data"]["climb"]
    held, stages = land["trial"], climb["stages"]
    spot, after = stage(climb, max(climb["event"], 1)), stage(climb, min(climb["event"] + 1, EVENTS))
    coming, name = min(climb["event"], EVENTS - 1), scene.actor["name"]
    mark, event = climb["events"][coming]
    moved = f"They are still in {after['place']}." if after is spot else (f"Hours have gone by, and it is {after['hour']}. The trial has taken them from {spot['place']} to {after['place']}, the next part of it. "
                                                                           f"{after['about']} What it does: {after['work']} Open with how they come in there.")
    if "left" in held:
        moved += " " + held["count"].format(left=held["left"][coming])
    later = next((each["hour"] for each in stages[stages.index(spot) + 1:]), "dawn")
    along = "\n" + held["along"]["is"].format(name=name, along=climb["along"]) if climb.get("along") else ""  # none for whoever began before there was one
    return {**spot, "is": held["is"], "along": along, "end": held["end"].format(name=name, host=land["host"]),
            "later": later, "name": name, "sect": land["sect"], "gate": land["gate"], "moved": moved,
            "event": event.format(name=name), "head": "" if after is spot else f"◇ {after['hour'].capitalize()}, {after['place']}",
            "whose": (OWN if mark == "+" else OTHERS).format(name=name, ties="\n".join(f"- {each}" for each in true(scene, coming)))}


def rule(scene, rolls: list[dict]) -> str:
    """What the game master is asked to write now."""
    if lost(scene.actor, failed(rolls)):
        return FAILED.format(**words(scene))
    return (FRAME + (CAME + STAY if scene.actor["data"]["climb"]["event"] else FIRST)).format(**words(scene))


def then(scene, rolls: list[dict]) -> tuple[str, str]:
    """What it is asked for after that, to be told as one passage, and the line that stands between where the next part of the trial begins."""
    one = scene.actor
    if not one["data"]["climb"]["event"] or lost(one, failed(rolls)):
        return "", ""
    known = words(scene)
    return (LAST.format(**known), "◇ At dawn") if last(one) else (NEXT.format(**known), known["head"])


def answered(scene, does: str, ask) -> bool:
    """Is there anything to roll for in what they do? Asked that, a judge of its own rolled for a word given and for a page taken.
    Whoever gives up the trial has failed it, and for that a question of its own must say so too: "I leave her there" sounded like giving up."""
    what = ask(ANSWERS, f"Before: {' '.join(scene.last.split()[-60:])}\nWhat they do: {does}\nAnswer:", 'root ::= "BODY" | "WORD" | "OUT"')
    scene.actor["data"]["climb"]["down"] = what == "OUT" and ask(GOES, f"What they do: {does}\nAnswer:", 'root ::= "IN" | "OUT"') == "OUT"
    return what == scene.land["trial"]["dice"]


def failed(rolls: list[dict]) -> int:
    return sum(not roll["passed"] for roll in rolls)


def lost(one: dict, stumbles: int) -> bool:
    """Has the trial been failed, with these stumbles on top of the ones before?"""
    return one["data"]["climb"]["stumbles"] + stumbles >= STUMBLES or bool(one["data"].get("dying") or one["data"]["climb"].get("down"))


def last(one: dict) -> bool:
    """Is every event answered?"""
    return one["data"]["climb"]["event"] == EVENTS


def after(scene, stumbles: int) -> list[dict]:
    """Move the trial on by the passage just recorded. Returns what the player should be told."""
    one, land, marks = scene.actor, scene.land, []
    data, climb = one["data"], one["data"]["climb"]
    over, later = lost(one, stumbles), words(scene)["later"]
    climb["stumbles"] += stumbles
    if over:
        data.update(trial="refused", sect=land["house"])
        scene.on_go(marks, land["gate"])
        scene.on_time(marks, "until " + later)
        marks.append({"type": "refused", "text": f"Turned away by the {land['sect']}"})
        scene.world.happened(f"{one['name']} took the trial of the {land['sect']} and was turned away.", place=scene.place["id"], region=scene.party["region"], reach="town", about=scene.ids)
    elif last(one):
        data["trial"] = "weighing"
        scene.on_time(marks, "until dawn")
    else:
        before, spot = stage(climb, max(climb["event"], 1)), stage(climb, climb["event"] + 1)
        climb["event"] += 1
        if spot is not before:
            scene.on_go(marks, spot["place"], spot["about"], land["sect"])
            scene.on_time(marks, "until " + spot["hour"])
    return marks
