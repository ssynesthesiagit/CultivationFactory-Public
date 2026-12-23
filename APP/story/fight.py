"""Fights between cultivators, on the game's own board and with everybody's own sheet.

The game master only says that blows are about to fall, with whom, and whether it is a bout or in earnest: before the passage if
the player strikes first, after it if somebody else does. From there on the game has it: the player fights on the board or has it
played out, whoever they fight gets a character sheet made like a player's own (body.py), and the game master is given the fight
blow by blow to tell. What it leaves behind is settled here.
"""
from __future__ import annotations

import json
import re

from . import arts, mind, mortal, standing
from .world import DAY

BLOWS = re.compile(r"\b(fight\w*|fought|duels?|bouts?|spar(?:ring|s)?|attack\w*|strik\w+|struck|hit|stab\w*|slash\w*|punch\w*|kick\w*|sw[iu]ng\w*|lung\w+|blades?|swords?|sabres?|spears?|kni(?:fe|ves)|daggers?|fists?|blows?|stances?|draw(?:s|n)?|go(?:es)? (?:at|for))\b", re.I)
BOUT = re.compile(r"\b(bouts?|spar(?:ring|s)?|duels?|friendly)\b", re.I)
LINE = "FIGHT | who | bout or blood. A bout is agreed on and ends when one is down; anything else is blood."
ASKED = """(Before anything is told: do {name}'s own words start a fight now, by going at one of these cultivators with a weapon, with blows or with an art that harms? {foes}. If they do, write FIGHT | who | blood, or bout in place of blood if the two have agreed on one. If they only talk of it, or go at somebody or something else, write NO.)"""
RULE = " If another disciple or cultivator goes at {name}, write up to the moment before the first blow lands and stop there: the game fights it out."
BEGUN = "\n(It comes to blows between {name} and {foe}, and the game fights that out. Nothing of it has happened yet. Write up to the moment before the first blow lands and stop there.)"
FAR = "\n({foe} stands a whole realm above {name}. It takes {foe} one movement, and {name} is on the ground, hardly able to stand, and alive because {foe} let it be so. Write that.)"
SPENT = "\n({name} and {foe} have had it out today already, and it does not come to blows again. Write what keeps them apart.)"
RECORD = """
The {nth} record is FIGHT. If the passage stops where {name} and another disciple or cultivator go at each other with blows or arts, write """ + LINE + """ If nobody fights, or it is a mortal or a crowd, write FIGHT | none"""
SHAPE = '"FIGHT | " cell " | " ("bout" | "blood")'
TOLD = """({name} and {foe} have fought, and this is exactly how it went. The numbers are for you alone.

{story}

What these arts are: {used}

{end})"""
ORDER = """Now tell that fight as {name} went through it, 220 words at most, in three or four paragraphs of full sentences: who did what, with which art, what it looked like and what it did to a body. {name} is "you". It starts with the first blow of ROUND 1 and ends as it says under "How it ended"; whatever hung in the air before it is over. No number and no round is ever mentioned, and nothing happens that is not written there."""
MIDDLE = 8  # rounds that are told one by one; of a longer fight, the first two and the last three
QUIET = re.compile(r"^Spent|\bmark\b|\bmark\.|Unconscious|Prone|saving throws")  # what the board notes and nobody would tell
WON = {True: -1, False: -2}  # what the beaten feel, after a bout and after blood
HATE = -3  # how somebody feels about the character who may well come to blows with them
WEEK = 7 * DAY
GAIN = {"rival": 150, "fight": 50, "mercy": 25}  # attainment points by the Bible, times the level


def may(scene) -> bool:
    """Can the character get into a fight at all? A mortal has only the dice."""
    data = scene.actor["data"]
    return bool(scene.actor["body"]["level"]) and scene.actor["state"] == "" and not data.get("dying") and "storm" not in data and "fight" not in scene.party["data"]


def asked(scene, words: str) -> tuple[str, str] | None:
    """Do the player's own words start a fight? That is a question of its own, and only if they could."""
    foes = [one["name"] for one in scene.people() if mind.level(one)]
    if not foes or not may(scene) or not (BLOWS.search(words) or arts.harms(scene.actor, words)):
        return None
    return (ASKED.format(name=scene.actor["name"], foes=", ".join(foes)),
            f'root ::= "NO" | "FIGHT | " ({" | ".join(json.dumps(name, ensure_ascii=False) for name in foes)}) " | " ("bout" | "blood")')


def begins(scene, who: str, kind: str, first: bool = False) -> str:
    """Blows are about to fall. Whoever is met again after a week has not been idle in between.
    Returns what the game master is told if the player struck ``first``."""
    world, one = scene.world, scene.actor
    scene.on_person([], who)
    foe = world.named(who, "person", near=scene.place["id"])
    if not foe or foe["state"] or (since := world.now - foe["data"].get("fought", world.now - DAY)) < DAY:
        return SPENT.format(name=one["name"], foe=who)
    level = max(1, mind.level(foe), one["body"]["level"] if since >= WEEK else 0)
    if level // 5 > one["body"]["level"] // 5:
        if first:
            one["data"]["hurt"] = one["body"]["hp"] - 1
        return FAR.format(name=one["name"], foe=foe["name"])
    foe["data"]["level"] = level
    world.change(foe["id"], data=foe["data"])
    scene.party["data"]["fight"] = {"who": one["id"], "foe": foe["id"], "bout": kind == "bout"}
    return BEGUN.format(name=one["name"], foe=foe["name"])


def ahead(scene) -> tuple[dict, int] | None:
    """Whose sheet is needed, and up to which level: whoever is about to be fought, or else whoever hates the character most and has none.
    It takes a while to make, and blows may fall any day."""
    world, now = scene.world, scene.party["data"].get("fight")
    if now:
        foe = world.thing(now["foe"])
        return foe, foe["data"]["level"]
    if not scene.actor["body"]["level"]:
        return None
    hates = world.rows("SELECT person FROM bond JOIN thing ON id=person WHERE toward=? AND score<=? AND state='' AND json_extract(data,'$.dao') NOT NULL "
                      "AND json_extract(data,'$.project') IS NULL AND json_extract(data,'$.spirit') IS NULL ORDER BY score LIMIT 5", scene.actor["id"], HATE)
    return next(((foe, max(1, level)) for foe in (world.thing(row["person"]) for row in hates) if (level := mind.level(foe)) <= standing.TOP), None)


def story(events: list[dict]) -> str:
    """The board's own log, turn by turn, without what only a board needs."""
    rounds: list[list[str]] = []
    for event in events:
        brief = event.get("brief") or {}
        text = re.sub(r" \(DC \d+\)", "", brief.get("text") or "")
        if event["event_type"] == "ROUND_STARTED":
            rounds.append([f"ROUND {len(rounds) + 1}"])
        elif not rounds or QUIET.search(text):
            continue
        elif brief.get("kind") == "turn":
            rounds[-1].append((whose := text.partition(" · ")[2].removesuffix("'s turn")) + ":")
        elif brief.get("kind") == "head":
            rounds[-1].append(f"  {brief['ability'].removeprefix('Willing Creature + ')}" + (f" at {brief['targets']}" if brief["targets"] else "") + ".")
        elif brief.get("kind") == "clause" and len(rounds[-1]) > 1:
            rounds[-1][-1] += " " + text.removeprefix(whose + " ")
    told = [re.sub(r"(?: moved \d+ ft\.)+", " moved.", "\n".join(lines)) for lines in rounds]
    return "\n".join(told if len(told) <= MIDDLE else [*told[:2], f"(ROUNDS 3 TO {len(told) - 3} went back and forth in the same way.)", *told[-3:]])


def after(scene, marks: list[dict], foe: dict, bout: bool, fought: dict) -> str:
    """What the fight leaves behind, for both of them. Returns what the game master is told."""
    one, world, place = scene.actor, scene.world, scene.place
    data, has, level, name = one["data"], one["body"], foe["data"]["level"], one["name"]
    bond = world.bond(foe["id"], one["id"])
    data.update(hurt=has["hp"] - fought["hp"], spent=has["most"] - fought["left"])
    foe["data"]["fought"] = world.now
    world.change(foe["id"], data=foe["data"])
    what = "a bout" if bout else "a fight"
    result = {True: f"{name} beat {foe['name']}", False: f"{foe['name']} beat {name}", None: f"{name} and {foe['name']} fought and neither could beat the other"}[fought["won"]]
    world.happened(f"{result} in {what} at {place['name']}.", place=place["id"], region=scene.party["region"], reach="town", about=[*scene.ids, *(each["id"] for each in scene.people()), foe["id"]])
    marks.append({"type": "got" if fought["won"] else "gone", "text": f"{result} in {fought['rounds']} rounds"})
    if fought["won"]:
        world.feels(foe["id"], one["id"], WON[bout], f"was beaten by them in {what}")
        marks += standing.gain(one, GAIN["rival" if bond <= HATE else "fight"] * level)
        if bout:
            end = f"{foe['name']} is down and the bout is over. They will live, and everybody has seen it."
        else:
            data["mercy"] = foe["id"]
            end = f"{foe['name']} is down, bleeding and helpless, and alive. What becomes of them is for {name} to decide: stop before that."
    elif fought["won"] is None:
        end = "Both are spent and still on their feet. They have let go of each other, and nothing is settled."
    else:
        if "errand" in data:
            data["errand"]["failed"] += 1
        end = _lost(scene, marks, foe, bout, bond)
    story, used = fought["story"], {each["name"]: each["about"] for each in (*arts.known(one), *arts.known(foe), *arts.form(one), *arts.form(foe))}
    return TOLD.format(name=name, foe=foe["name"], story=story, end="How it ended: " + end, used=" ".join(f"{art}: {about}" for art, about in used.items() if art in story) or "none but their hands and weapons.")


def _lost(scene, marks: list[dict], foe: dict, bout: bool, bond: int) -> str:
    """The player is down. After a bout they get up again; otherwise whoever beat them does with them what they are like."""
    one, them, name = scene.actor, foe["name"], scene.actor["name"]
    if bout:
        one["data"]["hurt"] = one["body"]["hp"] - 1
        return f"{name} is down and the bout is over. They come to a few breaths later, hardly able to stand, and everybody has seen it."
    one["data"]["dying"] = {"good": 0, "bad": 0}
    did = mind.does(foe, "weaker", bond)
    if did == 0:
        if mortal.hurt(one, mortal.roll("1d8")[0]) == "dead":
            scene.dies(one, f"killed by {them}")
            return f"{them} does not stop when {name} is down, and kills them. Write how, and who is left standing."
        return f"{name} is down and dying, and {them} gives them one more blow before turning away."
    if did == 1:
        mortal.heal(one, 1)
        return f"{name} is down, and {them} kneels, stops the bleeding and leaves them alive, hardly able to stand. Show why somebody like {them} would."
    if did == 2 and (coin := one["data"]["coin"]):
        scene.on_coin(marks, name, f"-{coin} CC", f"what {them} took off them")
        return f"{name} is down and dying. {them} finds the purse in their clothes, with everything {name} had, and is gone with it. The rest of what they carry stays on them."
    return f"{name} is down and dying. {them} looks at them once and walks away."


def spared(scene, foe_id: int) -> list[dict]:
    """Somebody lay at the character's mercy, and a passage later they are still alive."""
    foe = scene.world.thing(foe_id)
    if foe["state"]:
        return []
    scene.world.feels(foe_id, scene.actor["id"], 3, "let them live when they lay beaten")
    return standing.gain(scene.actor, GAIN["mercy"] * foe["data"]["level"])


def view(scene) -> dict | None:
    """What the page shows while a fight is open."""
    now = scene.party["data"].get("fight")
    if not now or now["who"] != scene.actor["id"]:
        return None
    foe, match = scene.world.thing(now["foe"]), now.get("match")
    return {"foe": foe["name"], "level": foe["data"]["level"], "bout": now["bout"], "match": match, "actor": match and scene.world.bodies.actor(scene.actor), "over": bool(match) and scene.world.bodies.over(match)}
