"""One course, one bell. A way through works. Only a gamble needs a roll."""
from __future__ import annotations

from functools import lru_cache
import random
import re

from . import calling, houses, mortal
from .world import DAY, listed

EVENTS = 6
STAY = " Stop there; you will be asked for the rest."
SETTLED = ["TIME", "REST", "GO", "EVENT", "FIGHT"]
STRENGTH = ("Your legs are done.", "Your legs shake.", "Your legs are heavy.", "You are fresh.")
HOURS = ("They are lifting the bell hammer.", "The last bell is close.", "Time is getting short.", "You have time in hand.")

JUDGE = """Judge one move in a sect's trial. Take the move literally. One line.
THROUGH | strength, time, thing, person or nothing | how they get past and what remains, in twelve words. Accept any workable route, including careful steps, fetching, waiting, buying, asking for passage, helping, heartening, detours and supported lies. Charge strength for effort or care, time for delay, thing for an item they actually surrender, person for goodwill, or nothing. Using a tool keeps it. Name a thing spent exactly as carried.
GAMBLE | skill | plain or advantage | deadly or safe | the specific thing at stake. Deadly only for a fall or blow the passage shows could kill. Only if they choose to rely on luck or nerve: a leap, swing, slide, charge, blow, race or bare lie to somebody with reason to doubt. Advantage for real help. Name the risk to their aim, not their health.
REST. They stop to recover strength.
STILL. They are only looking, asking for information, preparing, or trying what cannot work here. Don't invent a missing tool. An attempt with a way through is THROUGH.
OUT. Only if they give up this trial themselves.

""" + "\n".join(f"{before} / {move} → {answer}" for before, move, answer in (
    ("Sleet has iced the stairs.", "I crawl up on hands and knees.", "THROUGH | strength | Both knees of my trousers are worn through."),
    ("A chute spills water in bursts.", "I wait for the break and walk across.", "THROUGH | time | The first few have drawn ahead."),
    ("Flooded hollow. I passed a plank.", "I go back for the plank and lay it across.", "THROUGH | time | The plank spans the hollow."),
    ("I have spare sandals. The wheel won't catch.", "I wedge my sandals under it and go.", "THROUGH | thing | My spare sandals stay under the wheel."),
    ("A boatman holds out his hand for a copper.", "I pay and get aboard.", "THROUGH | thing | The boatman has one of my coppers."),
    ("Two abreast fill the path.", "I ask them to make room and pass.", "THROUGH | nothing | The pair let me by."),
    ("A guard lets only porters by. I have a tally.", "I flash the tally and claim I work here.", "THROUGH | person | The guard will answer for letting me through."),
    ("A clear yard below the landing.", "I jump for the landing.", "GAMBLE | Athletics | plain | safe | my place at the front."),
    ("A wet boom sways above a gorge. A handline runs above it.", "I seize the line and race him across.", "GAMBLE | Acrobatics | advantage | deadly | my lead on him."),
    ("She knows her crew by sight.", "I tell her I'm one of them.", "GAMBLE | Deception | plain | safe | her trust."),
    ("The wind howls.", "I sit down to catch my breath.", "REST."),
    ("A knot of people.", "I ask what the delay is.", "STILL."),
    ("No rope and no qi.", "I fly over.", "STILL."),
    ("A disciple offers a hand down.", "I take it. I've had enough of this trial.", "OUT.")))
SHAPE = ('root ::= "REST." | "STILL." | "OUT." | "THROUGH | " ("strength" | "time" | "thing" | "person" | "nothing") " | " line'
         ' | "GAMBLE | " ("%s") " | " ("plain" | "advantage") " | " ("deadly" | "safe") " | " line\nline ::= word (" " word){0,11} "."\nword ::= [^ .|\\n]+' % '" | "'.join(mortal.SKILLS))

TELL = "Tell the result in plain English, second person, present tense. The crossing is settled. No other event."
FRAME = """THE TRIAL of the {sect}: {course}. {name} is "you". Tell only their own experience. Never speak or act for another player.
The others in it. What they want has brought them here and shows in what they do, each time in a new way:
{others}
What was begun goes on. Whoever {name} has helped, crossed or passed is still in this trial and remembers it.
Earlier: {went}
{along}
"""
FIRST = """This is the very beginning. Show the goal and the effort of the first step. Leave the past and the gear out. """
CAME = """Just passed at {place}, {hour}: {obstacle}
Result: {result}. Begin with the move through to the far side in two or three sentences.
"""
NEXT = """Further on now: {place}, {hour}. {about} {work} One sentence for the way there. Show whoever is beside them in action, with one line to {name} out of their own birth and manners. """
MEETS = """End with this obstacle, which lies ahead of them on the way, in a paragraph of its own. It is as it is now through the doing of {ahead}. Begin with their name and the deed itself, one plain sentence on what they are doing there, or have tried and spoiled, and put them into the obstacle in the place of a nameless person. Then the rest of it, with each thing that lies within reach worked into the scene. 120 words in all.
"""
LAST = """That was the last obstacle. They reach the end: {end}. Let the host ask them this: {question} Stop at the question. Make the arrival count. Three paragraphs, 145 words total."""
FAILED = """Nobody else who is played by a person appears. The trial is over. {result} In 70 words begin with the result. Say outright they have failed and are back at {gate} by {later}, how tired or sore they feel, one thing said to them there and that they may try again at a later bell. Their time is their own."""
ALONG = "Beside {name} here: {along}."
BESIDE = """You have read how somebody, called "you", took the trial of a sect. Say what became of the others who took it.
One line for each candidate whom "you" had to do with on the way: they went side by side, spoke, helped, crossed or passed each other. At most four, those who mattered most. Only candidates whose own name is told: whoever is only called "the shepherd" or "a tall girl" is left out, and so are masters, disciples, porters, beasts and things. If nobody is left, answer with the one word NOBODY.
full name | IN or OUT | who this is | what they want | a number | what was between the two
IN: they reached the end too, or were on a good way there when they were last seen. OUT: they gave up, were brought down, or were stuck, hurt or spent when they were last seen.
Who this is: woman or man, how old in words, between sixteen and twenty-four unless the story says something else, from what home, how they look and by what habit one knows them. 15 to 30 words.
What they want: their own reason for coming, in one sentence.
The number says how they stand to "you" after all this, from -3 to 3. What was between the two: 4 to 12 words that begin with what this one did or what was done to them, and call the other one "them".

For example:
Han Bo | IN | A man of twenty from a cooper's yard, broad and red-haired, who counts under his breath and laughs at his own jokes. | He wants to earn enough to buy his sister out of her contract. | 2 | was pulled out of the ditch by them
Lin Que | OUT | A woman of seventeen, a clerk's daughter with ink on her cuffs, who corrects everybody's grammar. | She wants to read what her father was forbidden to copy. | -1 | lost her place on the ledge to them"""
BESIDES = r'''root ::= "NOBODY" | line ("\n" line){0,3}
line ::= cell " | " ("IN" | "OUT") " | " cell " | " cell " | " "-"? [0-3] " | " cell
cell ::= [^|\n]+'''
OFFER = """Four different ways past this obstacle. Each uses something here or carried and says how I cross. Four lines: BEAR | I use my own hands or feet alone. BEND | I find a way around or use a tool. GIVE | I bargain or work with someone here. DARE | I risk one bold move. Replace the examples with specific acts. Only the last may be a gamble. No advice, prices or outcomes."""


@lru_cache(maxsize=None)
def events(key: str) -> dict[str, list[str]]:
    if "/" in key:
        found = re.findall(r"^## (.+) \| .+\n.+\n.+\n((?:- .+\n)+)", houses.page(key)["Trial"], re.M)
    else:
        found = re.findall(r"^## (.+)\n((?:- .+\n)+)", (mortal.REGIONS / f"{key}_trial.md").read_text(encoding="utf-8"), re.M)
    return {place: re.findall(r"^- (.+)$", body, re.M) for place, body in found}


def begin(world, one: dict, line: int, land: dict, bell: int) -> None:
    """The bell determines the course and rivals. Each climber answers alone."""
    lots, stages, along, others = events(land["house"]), land["trial"]["stages"], land["trial"].get("along"), land["trial"].get("others")
    draw = random.Random(f"{world.seed}/{land['house']}/{bell}")
    if others:
        others = [each.format(name=one["name"], man=mortal.called(land, draw, "m")["name"], woman=mortal.called(land, draw, "f")["name"]) for each in draw.sample(lots[others["lot"]], others["count"])]
    else:
        names = []
        for _ in range(3):
            names.append(mortal.stranger(draw, land, [name for name, _ in names], draw.randrange(16, 25), land["map"]["town"]))
        others = [f"{name}, {words}." for name, words in names]
    one["data"].pop("against", None)
    one["data"].update(trial="climbing", climb={
        "event": 0, "strength": 3, "hours": 3, "went": [], "from": line, "bell": bell, "stages": stages,
        "events": [event for spot in stages for event in draw.sample(lots[spot.get("lot", spot["place"])], spot["events"])],
        "along": draw.choice(lots[along["lot"]]).format(name=one["name"]) if along else "", "others": others})


def stage(climb: dict, number: int) -> dict:
    return [spot for spot in climb["stages"] for _ in range(spot["events"])][number - 1]


def tells(land: dict, climb: dict) -> str:
    held = land["trial"]
    count = held["count"].format(left=held["left"][max(climb["event"] - 1, 0)]) if "left" in held else ""
    return " ".join(filter(None, (STRENGTH[climb["strength"]], HOURS[climb["hours"]], *(line.format(along=climb["along"]) for line in held.get("tells", [])), count)))


def pay(climb: dict, *costs: str) -> bool:
    """When the legs give out they can take longer, and when time runs short they can push harder."""
    for cost in costs:
        if not climb[cost]:
            cost = "hours" if cost == "strength" else "strength"
        if not climb[cost]:
            return False
        climb[cost] -= 1
    return True


def answered(scene, does: str, ask) -> list[dict]:
    """Settle one move. Only crossing the obstacle adds a line to the account of the climb."""
    one, climb = scene.actor, scene.actor["data"]["climb"]
    carries = ", ".join(item["name"] for item in scene.items(one["id"]))
    obstacle = climb["events"][climb["event"] - 1].format(name=one["name"])
    answer, *what = ask(JUDGE, f"{scene.last}\n{obstacle}\nCarrying: {carries}. Purse: {mortal.coins(one['data']['coin'])}.\nWhat they do: {does}\nAnswer:", SHAPE).rstrip(".").split(" | ")
    rolls = []
    if answer == "STILL":
        return rolls
    if answer == "REST":
        if climb["hours"]:
            climb.update(hours=climb["hours"] - 1, strength=min(3, climb["strength"] + 2))
        return rolls
    if answer == "GAMBLE":
        skill, edge, risk, stake = what
        rolls.append(roll := mortal.staked(scene.check(skill, 13, edge), stake))
        if risk == "deadly" and roll["kept"] == 1:
            grip = max(("Athletics", "Acrobatics"), key=lambda skill: mortal.able(one, skill)[2])
            rolls.append(mortal.staked(scene.check(grip, 10), "holding on"))
            if not rolls[-1]["passed"]:
                scene.fell, scene.cause = "dead", f"A fall or blow at {scene.place['name']}"
                return rolls
        if roll["passed"] or pay(climb, "strength", "hours"):
            climb["went"].append(("Kept: " if roll["passed"] else "Lost: ") + stake)
            return rolls
    if answer == "THROUGH":
        cost, left = what
        if cost not in ("strength", "time") or pay(climb, "hours" if cost == "time" else cost):
            climb["went"].append(("Spent: " if cost == "thing" else "") + left)
            return rolls
    climb["down"] = "They gave up the trial." if answer == "OUT" else "Both strength and time have run out. The disciples bring them down."
    return rolls


def failed(rolls: list[dict]) -> int:
    return sum(not roll["passed"] for roll in rolls)


def lost(one: dict, stumbles: int) -> bool:
    return "down" in one["data"]["climb"]


def last(one: dict) -> bool:
    climb = one["data"]["climb"]
    return len(climb["went"]) == len(climb["events"])


def later(climb: dict) -> str:
    spot = stage(climb, climb["event"])
    return next((s["hour"] for s in climb["stages"][climb["stages"].index(spot) + 1:]), "dawn")


def rule(scene, rolls: list[dict]) -> str:
    one, land = scene.actor, scene.land
    climb, held, name = one["data"]["climb"], land["trial"], one["name"]
    at, others = climb["event"], climb["others"]
    beside, ahead = (others[number % len(others)].partition(",")[0] for number in (at, at + 1))  # one goes beside them, and the next one is ahead until they catch up
    along = held.get("others", {}).get("is", ALONG).format(name=name, along=beside)
    if "along" in held:
        along = held["along"]["is"].format(name=name, along=climb["along"]) + "\n" + along
    frame = FRAME.format(sect=land["sect"], name=name, along=along, others="\n".join(others), went="\n".join(climb["went"][:max(0, at - 1)]), course=held["is"])
    if scene.fell:
        return "The fall or blow kills you before a rope can reach you. End the story here in 60 words."
    if lost(one, 0):
        return frame + FAILED.format(result=climb["down"], gate=land["gate"], later=later(climb))
    crossed = climb["events"][at - 1].format(name=name) if at else ""
    if len(climb["went"]) < at:
        return frame + f"Still here: {crossed} Show what they learn, why it cannot work or how they rest. No passage through yet. 40 to 70 words."
    came = CAME.format(**stage(climb, at), obstacle=crossed, result=("Missed, through the hard way. " if failed(rolls) else "") + climb["went"][-1]) if at else FIRST
    if last(one):
        return frame + came + LAST.format(end=held["end"].format(name=name, host=land["host"]), question=calling.QUESTIONS[0])
    return frame + came + NEXT.format(name=name, **stage(climb, at + 1)) + MEETS.format(name=name, ahead=ahead) + climb["events"][at].format(name=name)


def after(scene, stumbles: int) -> list[dict]:
    """A second climber reaching the afternoon cannot move the clock to the next day."""
    data, land, marks, hour = scene.actor["data"], scene.land, [], ""
    climb = data["climb"]
    if lost(scene.actor, stumbles):
        data.update(trial="refused", sect=land["house"])
        scene.on_go(marks, land["gate"])
        hour = later(climb)
        marks.append({"type": "refused", "text": f"Turned away by the {land['sect']}. You can try again at a later bell"})
    elif last(scene.actor):
        data["trial"], hour = "weighing", "dawn"
    elif len(climb["went"]) == climb["event"]:
        before = stage(climb, max(climb["event"], 1))
        climb["event"] += 1
        spot = stage(climb, climb["event"])
        if spot is not before:
            scene.on_go(marks, spot["place"], spot["about"], land["sect"])
            hour = spot["hour"]
    if hour:
        from .gm import minutes
        at = climb["bell"] + (minutes("until the next " + hour, climb["bell"]) or DAY)
        scene.world.set("clock", max(scene.world.now, at))
    return marks


def beside(scene, ask) -> list[tuple[str, ...]] | None:
    """What became of those who took the trial with a character who has passed it, going by their story. It is asked once."""
    one, climb = scene.actor, scene.actor["data"].get("climb", {})
    if one["data"]["trial"] != "disciple" or not climb.get("from") or {"down", "with"} & climb.keys():
        return None
    story = "\n\n".join(("> " if line["kind"] == "you" else "") + line["text"] for line in scene.world.rows(
        "SELECT kind,text FROM line WHERE who=? AND id>? AND kind IN ('you','gm') ORDER BY id LIMIT 40", one["id"], climb["from"]))
    told = "\n".join((climb["along"], *climb.get("others", ())))
    said = ask(BESIDE, f"WHAT THE TELLER WAS GIVEN\n{told}\n\nTHE STORY\n{story}\n\nAnswer:", BESIDES)
    return re.findall(r"^((?!The |An? )[A-Z].+?) \| (IN|OUT) \| (.+?) \| (.+?) \| ([+-]?\d) \| (.+)$", said, re.M)


def stay(scene, others: list[tuple[str, ...]] | None) -> list[dict]:
    """Whoever came through as well lives in the house from now on, with a life of their own, and remembers the climb."""
    if others is None:
        return []
    world, one = scene.world, scene.actor
    land = mortal.region(one["data"]["sect"])
    kind, came = land["standing"]["disciple"], []
    mat = world.named(kind["mat"], "place", land=land["key"])["id"]
    for name, end, about, wants, score, why in others:
        found = world.one("SELECT id,kind FROM thing WHERE name=? AND kind IN ('person','player')", name)
        if end == "OUT" or found and found["kind"] == "player":
            continue
        who = found["id"] if found else world.add("person", name, region=land["key"])
        if "level" not in (data := world.thing(who)["data"]):  # a friend who climbed at the same bell may have brought them already
            rank = kind["is"].partition(",")[0]
            world.change(who, about=f"{about.rstrip('.')}. {rank[0].upper()}{rank[1:]}, taken in after the same trial as {one['name']}.", place=mat,
                         data={**data, "level": 1, "dao": mortal.chance.choice(houses.teachings(land["house"])), "wants": wants})
        world.feels(who, one["id"], int(score), why)
        world.learns([one["id"]], who)
        came.append(world.thing(who))
    one["data"]["climb"]["with"] = [each["name"] for each in came]
    if not came:
        return []
    world.happened(f"{listed(came)} came through the trial of the {land['sect']} beside {one['name']}.", place=mat, region=land["key"], about=[one["id"], *(each["id"] for each in came)])
    return [{"type": "trial", "text": f"Taken in as well: {listed(came)}"}]
