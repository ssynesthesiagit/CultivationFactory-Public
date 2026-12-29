"""What can go wrong, and what it costs: the game's own, so that whoever tells the story can hold a hand over nobody.

A judge who sees one moment of the story says what kind of roll it takes, if any. How hard it is, what a failure costs and who strikes is
counted here, by how strong people are. Whoever would use force to get their way is a ``threat`` that the party keeps: before the matter is
over they have what they want, or a roll has got the character away from them, or they strike. Those who hate the character come back by themselves.
"""
from __future__ import annotations

import re

from . import beasts, cargo, days, fight, forbidden, lanes, mind, mortal, roads, standing, treasures, walls
from .world import DAY, HOUR, listed, named

EASE = {"fair": 13, "hard": 16, "desperate": 19}
HARM = {"scratch": (1, 4), "wound": (1, 8), "death": (3, 6)}  # how many dice, and which; whoever does it adds one for each of their levels
COSTS = (*HARM, "bout", "money", "time", "name")
BODILY = {"Cultivation", "Strength", "Dexterity", "Constitution", "Animal Handling", "Survival", *(name for name, key in mortal.SKILLS.items() if key in ("STR", "DEX"))}  # in these a stronger body counts for more than a quick tongue
AVENGES = 1 / 2  # how often somebody comes for whoever has killed a beaten one
HUNTS = 1 / 3  # how often a matter is that somebody who hates the character has come for them
FORCED = ((0, 1, 2, 3, 4, 6, 9), (8, 4, 3, 2, 1, 1, .5))  # how strong strangers are who live by force, whoever they meet
STAYS = ("you", "ask", "look", "fight", "open", "join", "again", "part", "cling")  # whatever else the player does with a button turns away from what is before them
AWAY = "I turn away from {foe} and leave it at that."

ASKED = "Who: {who}\nThere: {there}\nBefore: {before}\nWhat they do: {does}\nAnswer:"
JUDGE = """You keep the dice for a story in a hard, corrupt and dangerous world. You read who is there, what has just been told and what somebody does, and answer with NO or with one line for a roll. You are neither kind nor cruel. You say what is so.
NO: it simply happens, and what others make of it is theirs to say. They ask, answer, tell the truth, say what they think, offer, agree, refuse, help, give, pay the price that was named, take what lies there for them, sign, promise, set out for a place, look, listen, wait, eat, rest, or do work that they know.
A roll: they try something that could go wrong here, and it would cost them something if it did. They slip past, hide, steal, climb, jump, run, fight, force, carry or hold on, bear pain or fear, treat a wound, search for what is hidden, read what is hard to read, use qi on what resists it, or bring somebody by a lie, a threat, a plea or haggling to what that one does not want. The line has six parts:
skill | fair, hard or desperate | what a failure costs | who it is done against, or nobody | plain, advantage or disadvantage | what is at stake, in three to ten words
Skills: Athletics, Acrobatics, Sleight of Hand, Stealth, Arcana, History, Investigation, Nature, Religion, Animal Handling, Insight, Medicine, Perception, Survival, Deception, Intimidation, Performance, Persuasion; Cultivation for an art of qi used against somebody or on something that resists; Strength for a brawl, Constitution to endure.
Fair is what somebody trained for it does more often than not, hard is what even they often fail at, and desperate is what nobody would bet on. How strong the other one is does not count here; the game adds that.
What a failure costs is the worst that would really come of it there: scratch (a fist, a burn, a fall from a cart), wound (a knife, a club, a dog, a fall from a roof), death (a sword, several at once, deep water, a cliff, a beast, poison), bout (nothing worse than losing, where they ask for a bout or stand in one that ends as soon as one of the two is down), money (a fine, a theft, a bad bargain), time (hours are gone, and something goes on without them) or name (they are laughed at, despised, or not trusted any more). Whoever goes against people who are armed or violent is wounded at least, also with words. It follows from what was told before: a fall ends on what is told to lie below them, and a blow comes from what somebody there is told to have in their hands. It is death only where what was told before shows plainly what it is that could kill them.
Advantage only for what they really have: a tool made for it, a treasure that gives it, somebody's help, a weakness they know of, a law of the place that they turn to their use. Disadvantage if they are drunk, tied, blind, in the dark, outnumbered or badly placed.

""" + "\n\n".join(ASKED.format(who=who, there=there, before=before, does=does) + " " + answer for who, there, before, does, answer in (
    ("Shen Lan, a mortal", "the hat seller, a mortal", "\"Three copper,\" says the hat seller. \"For you, three.\"", "I pay her and ask who wore it before me", "NO"),
    ("Shen Lan, a mortal", "the hat seller, a mortal", "\"Three copper,\" says the hat seller. \"For you, three.\"", "I tell her that it is worth one, and that everybody on this street knows it", "Persuasion | fair | money | the hat seller | plain | the hat for one copper"),
    ("Shen Lan, a mortal", "Gao Pin, a guard, a mortal", "Gao Pin leans on his spear and yawns. \"Nobody goes in after dark.\"", "I tell him that the captain has sent me for the lamp", "Deception | fair | scratch | Gao Pin | plain | that the guard lets them through"),
    ("Shen Lan, a mortal", "Gao Pin, a guard, a mortal", "Gao Pin leans on his spear and yawns. \"Nobody goes in after dark.\"", "I tell him the truth, that my brother lies in there with a fever", "NO"),
    ("Shen Lan, a mortal", "Gao Pin, a guard, a mortal", "Gao Pin leans on his spear and yawns. \"Nobody goes in after dark.\"", "I look for a place where the wall is lower and climb over", "Athletics | fair | wound | nobody | disadvantage | to get over the wall in the dark"),
    ("Wen Rao, a cultivator, level 2", "Widow Hu, a mortal", "The jar stands on the top shelf, behind the widow's back. She is counting beans.", "I ask what is in the jar", "NO"),
    ("Wen Rao, a cultivator, level 2", "Widow Hu, a mortal", "The jar stands on the top shelf, behind the widow's back. She is counting beans.", "I put the jar under my coat while she counts", "Sleight of Hand | hard | name | Widow Hu | plain | the jar, without her seeing it"),
    ("Wen Rao, a cultivator, level 2", "Deng, a carter, a mortal", "Deng is grey in the face, and the cloth around his leg is black. \"It's nothing,\" he says.", "I sit down beside him and give him the rest of my water", "NO"),
    ("Wen Rao, a cultivator, level 2. Carries Nine-Leaf Salve: advantage on treating wounds", "Deng, a carter, a mortal", "Deng is grey in the face, and the cloth around his leg is black. \"It's nothing,\" he says.", "I cut the cloth off and clean the wound", "Medicine | hard | time | nobody | advantage | Deng's leg"),
    ("Bai Shu, a mortal", "the clerk, a mortal", "\"Either you sign,\" says the clerk, \"or you go home.\" He holds out the brush.", "I refuse, and tell him what I think of his ledger", "NO"),
    ("Bai Shu, a mortal", "the clerk, a mortal", "\"Either you sign,\" says the clerk, \"or you go home.\" He holds out the brush.", "I sign with somebody else's name", "Deception | fair | name | the clerk | plain | that the clerk believes the name"),
    ("Bai Shu, a mortal", "a boy, a mortal", "The letter has been in the water, and half of the ink has run. The boy watches your face.", "I try to make out who wrote it", "Investigation | hard | time | nobody | plain | the name under the letter"),
    ("Bai Shu, a mortal", "a boy, a mortal", "The letter has been in the water, and half of the ink has run. The boy watches your face.", "I tell the boy that his father is dead", "NO"),
    ("Bai Shu, a mortal", "the drummer, a cultivator, level 1", "The drummer spins a stick on her palm. \"Nobody in this yard is any good,\" she says.", "I ask her for one bout, first to fall, and put up my fists", "Strength | fair | bout | the drummer | plain | to stay on their feet against her"),
    ("Mu Qing, a cultivator, level 3", "Elder Brother Tan, a cultivator, level 6", "Tan has laid his sabre across the table, and his sleeve lies on your letter. \"You were saying,\" he says.", "I take the letter from under his sleeve while he drinks", "Sleight of Hand | desperate | death | Elder Brother Tan | plain | the letter from under his sleeve"),
    ("Mu Qing, a cultivator, level 3", "Elder Brother Tan, a cultivator, level 6", "Tan has laid his sabre across the table, and his sleeve lies on your letter. \"You were saying,\" he says.", "I tell him that my master knows where I am tonight, and that he should think about it", "Intimidation | hard | wound | Elder Brother Tan | plain | that Tan lets them go"),
    ("Mu Qing, a cultivator, level 3", "nobody", "Mu Qing carries the buckets up from the river, two at a time.", "I want to try my luck, and go down to the gambling house", "NO"),
    ("Mu Qing, a cultivator, level 3", "nobody", "The bridge is gone. Below, the river goes white between the rocks, and the far side is a long way off.", "I run and jump", "Athletics | desperate | death | nobody | plain | the far side of the gorge"),
    ("Old Fei, a mortal", "Ma the Elder, a mortal; Ma the Younger, a mortal", "The brothers stand in the lane, and the older one has a knife. \"The purse,\" he says.", "I throw the purse over the wall and run", "Athletics | fair | wound | Ma the Elder | disadvantage | to be out of the lane before the knife"),
    ("Old Fei, a mortal", "Ma the Elder, a mortal; Ma the Younger, a mortal", "The brothers stand in the lane, and the older one has a knife. \"The purse,\" he says.", "I give him the purse", "NO"))) + "\n"
ANY = "\nThe dice decide this one in any case: answer with the line, never with NO."
SKILL = '("%s")' % '" | "'.join((*mortal.SKILLS, "Cultivation", "Strength", "Constitution"))
LINE = SKILL + ' " | " ("fair" | "hard" | "desperate") " | " ("%s") " | " cell " | " ("plain" | "advantage" | "disadvantage") " | " cell\ncell ::= [^|\\n]+' % '" | "'.join(COSTS)

GETS = """Somebody in a story wants something from somebody else, and is ready to use force to get it. You read what it is, what has just been told, and what the other one does now. Is there still a reason to use force: YES or NO?
NO: they get what they want now, or have it already, it is promised to them in earnest, somebody has settled it with them, or they have given it up themselves.
YES: anything else. The other one refuses, walks away, runs, bargains, lies, puts it off, strikes, asks for help, or does something else altogether.

""" + "\n\n".join(f"What {who} wants: {wants}\nBefore: {before}\nWhat the other one does: {does}\nAnswer: {answer}" for who, wants, before, does, answer in (
    ("Gao Pin", "Gao Pin wants the letter that the boy has given to Shen Lan, before the magistrate reads it.", "\"The letter,\" says Gao Pin, and his thumb pushes the sword a finger out of its sheath.", "I put it into his hand", "NO"),
    ("Gao Pin", "Gao Pin wants the letter that the boy has given to Shen Lan, before the magistrate reads it.", "\"The letter,\" says Gao Pin, and his thumb pushes the sword a finger out of its sheath.", "I tell him that I have burned it", "YES"),
    ("Gao Pin", "Gao Pin wants the letter that the boy has given to Shen Lan, before the magistrate reads it.", "Gao Pin holds the letter over the lamp until nothing is left, and nods to you. \"I owe you a cup,\" he says.", "I go home", "NO"),
    ("Ma Sanniang", "Ma Sanniang wants forty copper for the use of her bridge.", "\"Forty,\" says Ma Sanniang. Behind her, two men get up from the bench.", "I offer her ten and a song", "YES"),
    ("Ma Sanniang", "Ma Sanniang wants forty copper for the use of her bridge.", "\"Forty,\" says Ma Sanniang. Behind her, two men get up from the bench.", "I count forty into her palm", "NO"),
    ("Ma Sanniang", "Ma Sanniang wants forty copper for the use of her bridge.", "\"Forty,\" says Ma Sanniang. Behind her, two men get up from the bench.", "I turn around and look for a ford", "YES"),
    ("Tan", "Tan wants Mu Qing to say before the elders that she stole the pill.", "\"Tomorrow,\" says Tan, \"when they ask you.\" He has not let go of your wrist.", "I swear to him that I will say it", "NO"),
    ("Tan", "Tan wants Mu Qing to say before the elders that she stole the pill.", "\"Tomorrow,\" says Tan, \"when they ask you.\" He has not let go of your wrist.", "We will see tomorrow, I say, and go to bed", "YES"))) + "\n"


# The roll

def asked(scene, does: str, ask, sure: bool = False) -> list[str] | None:
    """What kind of roll this takes, if any: skill, how hard, what a failure costs, against whom, with what edge, what is at stake, the level of the place that it is rolled against, and whether they do what breaks the beast there. ``sure`` if the dice decide in any case."""
    one = scene.actor
    is_ = lambda each: f"a cultivator, level {fight.level(each)}" if fight.level(each) else "a mortal"
    gives = [item for item in treasures.among(scene.items(one["id"])) if "advantage" in item["about"].lower()]
    question = ASKED.format(who=f"{one['name']}, {is_(one)}" + f". Carries {treasures.told(gives)}" * bool(gives),
                            there=("; ".join(f"{each['name']}, {each['about'].partition(',')[0]}, {is_(each)}" for each in scene.people()[:8]) or "nobody") + (f". The law of this place: {law}" if (law := standing.law(scene, on := scene.leads["data"]["errand"]["is"] if scene.leads else {})) else f". What breaks {on['name']}: {on['breaks']}" if "beast" in on else ""), before=" ".join(" ".join(line["text"] for line in scene.lines if line["kind"] in ("gm", "look")).split()[-260:]), does=does)
    said = ask(JUDGE, question.removesuffix("Answer:") + ANY[1:] + "\nAnswer:" if sure else question, "root ::= " + '"NO" | ' * (not sure) + LINE)
    if said.startswith("NO") and not sure:
        return None
    said = said if "|" in said else "Constitution | fair | scratch | nobody | plain | to get through it unhurt"  # a game master who is not held to the shape may say NO all the same
    eased = beasts.eased(scene, does, ask) if scene.far else "NO"
    return ([part.strip() for part in said.split("|")] + [""] * 6)[:6] + [scene.far if eased == "NO" else 0, eased == "BREAKS"]


def hard(scene, skill: str, ease: str, foe: dict | None, far: int) -> int:
    """What it is rolled against. A far place says so by itself. Against somebody it counts how far they stand above the character, or below them: in what is done with the body
    twice for each level and more for a realm, in what is said once."""
    one, base = scene.actor, EASE.get(ease, EASE["fair"])
    if far:
        return roads.hard(far, one)
    if not foe:
        return base
    return max(5, base - roads.EVEN + roads.hard(fight.level(foe), one) if skill in BODILY else base + fight.level(foe) - one["body"]["level"])


def rolled(scene, kind: list, threat: dict | None = None, does: str = "") -> tuple[dict, str]:
    """The roll, with everything that comes of it, and if somebody strikes now, what the game master is told of that. With a ``threat`` it is about getting away from it.
    Nothing is written into the world before the passage is there; ``booked`` does that."""
    one, name, tried = scene.actor, scene.actor["name"], scene.actor["data"]["trial"] == "climbing"
    skill, ease, cost, whom, edge, stake, far, breaks = kind
    foe = scene.world.thing(threat["who"]) if threat else None if tried or scene.far else next((each for each in scene.people() if named(each["name"], whom)), None)
    stake = stake.rstrip(".") or "how it goes"
    if threat and threat.get("guarded") or forbidden.taught(scene):
        edge = "advantage"
    if foe and (routes := lanes.every(scene.land["key"])):
        road = (threat or {}).get("road")
        words = f"{does} {stake}".lower()
        if not road and re.search(r"\b(chase|flee|escape|pursue|hunt|outrun|catch|lose|get away)\b", words):
            road = next((name for name in routes if name.lower() in words), "")
        if road in routes:
            ours, theirs = bool(lanes.guide(scene, road)), bool(lanes.knows(foe, scene.land["key"], road))
            if ours != theirs:
                edge = "advantage" if ours else "disadvantage"
    roll = mortal.staked(scene.check(skill, hard(scene, skill, ease, foe, far), edge, foe, f"{does} {stake}"), stake)
    if roll["passed"]:
        if breaks:
            roll |= (came := beasts.broken(scene)) | {"text": roll["text"] + came["text"]}
        if threat:
            del scene.party["data"]["threat"]
            roll.update(text=f"{roll['text']}. {foe['name']} does not get hold of {name}", minds=[foe["id"]], why="was left standing by them and got nothing")
        return roll, ""
    if threat and "search" in threat:
        return roll, cargo.caught(scene, roll, threat, foe)
    if threat or cost in HARM and foe and not foe["data"].get("lies", 0) > scene.world.now and fight.wills(scene, foe) == 0:
        roll["text"] += f". {foe['name']} goes for {name}"
        return roll, strikes(scene, roll, foe)
    if cost == "bout" and foe:
        roll["text"] += f". {foe['name']} puts {name} on the ground"
        return roll, f"\n({fight.lost(scene, scene.marks, foe, True)})"
    if cost in HARM or far:
        dice, sides = HARM.get(cost, HARM["scratch"])
        _hurt(scene, roll, far and roads.harm(far, one) or f"{dice + (fight.level(foe) if foe else 0)}d{sides}")
        scene.cause = f"failed at this: {stake}"
    elif tried:
        pass  # there a failed word costs a step towards being turned away, and nothing else
    elif cost == "money" and (coin := one["data"]["coin"]):
        lost = -(-coin * mortal.chance.randint(20, 60) // 100)
        scene.on_coin(scene.marks, name, f"-{lost} CC", "for nothing")
        roll["text"] += f". It costs {name} {mortal.coins(lost)}"
    elif cost == "time":
        roll["hours"] = mortal.chance.randint(2, 6)
        roll["text"] += f". It costs {name} {roll['hours']} hours"
    elif minds := [foe] if foe else [each for each in scene.people() if named(each["name"], scene.last)]:
        roll.update(minds=[each["id"] for each in minds], why=f"saw them fail at this: {stake}")
        roll["text"] += f". {listed(minds)} {'thinks' if len(minds) == 1 else 'think'} less of {name} for it"
    return roll, ""


def leaves(scene, threat: dict, does: str, ask) -> tuple[dict | None, str]:
    """Whoever does something else while somebody there would use force has to get away from them first. The roll, if those still have a reason, and what comes of a failed one."""
    if not comes_to_it(scene, threat, does, True, ask):
        return None, ""
    return rolled(scene, asked(scene, does, ask, sure=True), threat)


def booked(scene, roll: dict) -> None:
    """What a roll has cost, once it is told."""
    walls.holds(scene, roll)
    if "seized" in roll:
        cargo.seized(scene, roll)
    if "gives" in roll:
        scene.marks.append(treasures.gone(scene.world, scene.world.thing(roll["gives"])))
    if "stills" in roll:
        beasts.stills(scene.world, roll["stills"])
    if "hours" in roll:
        scene.world.set("clock", scene.world.now + roll["hours"] * HOUR)
    for one in roll.get("minds", ()):
        scene.world.feels(one, scene.actor["id"], -1, roll["why"])


def _hurt(scene, roll: dict, dice: str) -> None:
    roll["text"] += ". " + scene.wound(scene.actor, dice)


# Whoever uses force

def presses(scene, dropped: dict | None) -> dict | None:
    """Whoever is there and would use force. Whoever types on when somebody has already gone for them has not got away from it by that."""
    data, one, world = scene.party["data"], scene.actor["id"], scene.world
    if dropped and not dropped["bout"] and any(one in side for side in dropped["sides"]):
        ours, foes = sorted(dropped["sides"], key=lambda side: one not in side)
        first = one in dropped["sides"][0]  # it was the character who went at them, and they may let it be
        if not first or not dropped.get("caught") and fight.wills(scene, world.thing(foes[0])) == 0:
            data["threat"] = {"who": foes[0], "with": foes[1:], "now": True, "fight": dropped}
    if (threat := data.get("threat")) and ((foe := world.thing(threat["who"]))["state"] or foe["place"] != scene.place["id"] or foe["data"].get("lies", 0) > world.now):
        data.pop("threat")
        return None
    return threat


def comes_to_it(scene, threat: dict, does: str, ends: bool, ask) -> bool:
    """Is it now that they get their way or strike? Somebody who hates the character wants nothing else from them."""
    if "search" in threat:
        return True
    if not (ends or threat.get("now")):
        return False
    foe = scene.world.thing(threat["who"])
    if scene.world.bond(foe["id"], scene.actor["id"]) > fight.HATE and ask(GETS, f"What {foe['name']} wants: {threat.get('wants') or 'It stands in what was told before.'}\nBefore: {' '.join(scene.last.split()[-90:])}\nWhat the other one does: {does}\nAnswer:", 'root ::= "YES" | "NO"') == "NO":
        del scene.party["data"]["threat"]
        return False
    return True


def strikes(scene, roll: dict, foe: dict) -> str:
    """They go for the character. Returns what the game master is told if the game fights it out, or of how it ends if there is nothing to fight out."""
    world, one, data = scene.world, scene.actor, scene.party["data"]
    if (threat := data.get("threat") or {}).get("who") != foe["id"]:
        threat = {}
        data.pop("threat", None)
    if "fight" in threat:
        data["fight"] = data.pop("threat")["fight"]
        return fight.BEGUN.format(name=one["name"], foe=foe["name"], sprung="", new="")
    lawful = scene.rank == "disciple" and world.thing(world.town(scene.place["id"]))["name"] == scene.land["sect"]  # there nobody may be killed
    before = mortal.hp(one)
    with world.saving():
        told = fight.begins(scene, [[foe], [one]], "bout" if lawful else "blood", told=True)
    if "fight" in data or mortal.hp(one) < before:
        return told
    data.pop("threat", None)
    _hurt(scene, roll, f"{fight.level(foe) + 1 + len(threat.get('with', ()))}d6")  # a mortal is in it, or they have had it out today already
    if scene.fell == "dying":
        return f"\n({fight.lost(scene, scene.marks, foe, lawful)})"
    scene.cause = f"killed by {foe['name']}"
    return ""


# Whoever comes back

def stands(level: int) -> str:
    return f"a cultivator at {mortal.rung(level)}" if level else "a mortal who knows how to hurt people"


def hunts(scene) -> dict | None:
    """Somebody who hates the character and has come for them, if it is time for that. If they have lost before, or would, they bring somebody stronger than themselves."""
    world, one, dice = scene.world, scene.actor, mortal.chance
    if one["data"].get("webs", {}).get("hidden", 0) > world.now:
        return None
    able = lambda each: not ({"keeps", "spirit"} & each["data"].keys()) and not each["data"].get("hunted_heir") and each["data"].get("age", 15) >= 15 and max(each["data"].get("fought", -DAY) + 2 * DAY, each["data"].get("lies", 0), each["data"].get("seeks", 0)) <= world.now
    hate = [each for row in world.rows("SELECT person,why FROM bond WHERE toward=? AND score<=?", one["id"], fight.HATE)
            if (each := world.thing(row["person"]) | {"why": row["why"]})["state"] == "" and each["region"] == scene.party["region"] and each["place"] and able(each) and not days.needed(world, scene.land, each)]
    if not hate or dice.random() >= HUNTS:
        return None
    foe = dice.choice(hate)
    level = fight.level(foe)
    more = [[scene.strangers()[0].rpartition(", ")[0], level + dice.randint(1, 4)]] if level <= one["body"]["level"] else []
    return {"who": foe, "new": more, "now": True}


def comes(scene, threat: dict) -> dict:
    """They stand there now, and stay in the world. Returns what the party keeps of it."""
    world, place = scene.world, scene.place["id"]
    own = {"band": threat["band"]} if "band" in threat else {}
    new = [world.add("person", *line.split(", ", 1), place=place, region=scene.party["region"], data=own | ({"level": level} if level else {})) for line, level in threat.get("new", ())]
    if "who" in threat:
        world.change(threat["who"], place=place)
        foe = world.thing(threat["who"])
        if foe["data"].get("tablet_hunter"):
            world.change(foe["id"], data=foe["data"] | {"hunted_heir": True})
    who, *others = ([threat["who"]] if "who" in threat else []) + new
    return {"who": who, "with": others, **{key: threat[key] for key in ("wants", "now") if key in threat}}


def avenged(scene, dead: dict) -> None:
    """The character has killed somebody. Whoever cared for them hates the character for it, and now and then somebody turns up whom nobody had heard of."""
    world, one, dice = scene.world, scene.actor, mortal.chance
    for row in world.rows("SELECT person FROM bond WHERE toward=? AND score>=3 AND person!=?", dead["id"], one["id"]):
        world.feels(row["person"], one["id"], -5, f"killed {dead['name']}")
    if "file" not in dead["data"] and dice.random() < AVENGES:
        level = fight.level(dead)
        kin = scene.stranger(f"{'cultivator, ' * bool(level)}{dice.choice(('teacher of', 'elder kin of', 'sworn friend of'))} {dead['name']}", level + dice.randint(1, 4) * bool(level), dice.randint(28, 60), world.named(scene.land["start"], "place")["id"])
        world.feels(kin["id"], one["id"], fight.SWORN, f"killed {dead['name']}")
