"""The pace of free play: short scenes that settle something, and the time that goes by between them.

Left alone, the game master writes one small moment after another, two minutes apart, and nothing ever ends. So the game keeps
the count, as it does in the sect's trial. A matter lies before the character: what they do about it gets its full answer, then it
turns, then it is settled for good, and the story goes on hours or days later with the next one. Who brings that, how they go
about it and what lies between two people come from the world: its people, their minds and bonds, its great days and the promises
that are open. Whoever walks away from a matter begins one of their own.

``party["data"]["scene"]`` is how many more moves the matter before the player has; at 0 their next words begin one.
Players who go together have as many for each of them, and what they say to each other costs none.
"""
from __future__ import annotations

import re
from itertools import takewhile

from . import days, great, mind, mortal
from .world import DAY, HOUR, named

WALKS = re.compile(r"\b(leave|go|goes|walk|head|return|run|ride|look for|set out|find)\b", re.I)
LEAVES = """You read what is going on around somebody in a story and what they do next, and answer one question: do they leave it for something else, YES or NO? NO as long as what they do still has to do with it, even if they go somewhere for it.

""" + "\n\n".join(f"What goes on: {goes}\nWhat they do: {does}\nAnswer: {answer}" for goes, does, answer in (
    ("Hu Lan wants her two silver back before the boats leave, or she goes to the magistrate.", "I go to the pawnshop and sell my lamp to pay her", "NO"),
    ("Hu Lan wants her two silver back before the boats leave, or she goes to the magistrate.", "I leave her standing there and look for a bed for the night", "YES"),
    ("Two porters fight over a jar, and one of them asks you who had it first.", "I walk between them and take the jar", "NO"),
    ("Two porters fight over a jar, and one of them asks you who had it first.", "I go down to the river and ask the boatmen for work", "YES"),
    ("The clerk says that your name is on the list twice, and somebody has already signed for you.", "I go and find whoever signed", "NO"),
    ("The clerk says that your name is on the list twice, and somebody has already signed for you.", "I shrug and go to the market for a knife", "YES")))
ASKS = re.compile(r"\?|\bask", re.I)
CLIMBS = re.compile(r"\b(climb\w*|stairs?|steps?|trial|go up)\b", re.I)
NIGHT = re.compile(r"\b(sleep|bed|bunk|nap|(?:rest|wait|stay|lie|sit)\b.*\b(?:until|till|for the (?:bell|morning|night|dawn)))\b", re.I)
SLEEPS = """You read what somebody in a story does next and answer one question: do they spend the night with it, asleep or waiting for the morning, YES or NO?

""" + "\n\n".join(f"What they do: {does}\nAnswer: {answer}" for does, answer in (
    ("I sleep until the bell", "YES"), ("I ask her where I can sleep tonight", "NO"), ("I take the bunk by the wall and close my eyes, with my knife under the blanket", "YES"),
    ("I pretend to sleep and listen to the two of them", "NO"), ("I wait on the steps until it is light", "YES"), ("I give the boy my bed", "NO"), ("I put my bundle on the bunk and go down again", "NO"),
    ("I have had enough for today and go to bed", "YES"), ("I wait until the clerk is alone", "NO"), ("I tell him that I sleep badly", "NO")))
STARTS = """Somebody has come to take a sect's trial, which is a climb up a long stair. You read what they do and answer one question: do they start the climb with it, YES or NO?

""" + "\n\n".join(f"What they do: {does}\nAnswer: {answer}" for does, answer in (
    ("I climb", "YES"), ("I ask the porter what is at the top of the stair", "NO"), ("I sleep under the wall and go up with the first of them when the bell is struck", "YES"),
    ("I climb onto the wall to see better", "NO"), ("I start up the Stair beside the girl with the burnt hand", "YES"), ("I tell him that nobody comes back from the trial", "NO"),
    ("I set my foot on the first step", "YES"), ("I go up to my bunk and count my money", "NO")))

MEANT = "Also there: {there}\nHow it stands: {stands}\nWhat they do: {does}\nTo whom:"
TEA, LOCK = "Wen Daiyu, woman of 20, Tea Picker. Small and quick, a scarf over her hair.", "Hu Tao, man of 33, Lock Diver. Broad and always wet, a rope over his shoulder."
TURNS_TO = """You read how a story stands and what somebody in it does next. Say to whom they turn with it, by the name or in a word or two: whom they speak to, ask, give something, take something from or lay hands on. It may be somebody who is also there, or somebody else, or nobody.

""" + "\n\n".join(f"{MEANT.format(there=there, stands=stands, does=does)} {whom}" for there, stands, does, whom in (
    (TEA, "The clerk holds out the paper and waits. Wen Daiyu counts her copper behind you.", "I ask her whether it is enough for the two of us", "Wen Daiyu"),
    (TEA, "The clerk holds out the paper and waits. Wen Daiyu counts her copper behind you.", "I take it out of his hand and sign", "the clerk"),
    (TEA, "\"Three copper for the bunk,\" says Auntie Shi. \"Each.\"", "I ask her if five would do for both", "Auntie Shi"),
    (LOCK, "The boatman takes Hu Tao's hand and holds it too long.", "I pay the boatman and get in", "the boatman"),
    (LOCK, "The rain has stopped, and the well is free again.", "I give Tao half of my rice", "Hu Tao"),
    (LOCK, "The boatman wants an answer before the lock opens.", "I tell him that Tao pays for himself", "the boatman"),
    (LOCK, "The boatman takes Hu Tao's hand and holds it too long.", "I ask him if he knows that man", "Hu Tao"),
    (LOCK, "The well is free again, and a boy lets the bucket down.", "I sit down beside the wet man with the rope and ask where he is from", "Hu Tao"),
    (TEA, "The rain has stopped, and the well is free again.", "I take the purse out of Daiyu's sleeve while she sleeps", "Wen Daiyu"),
    (LOCK, "The boatman wants an answer before the lock opens.", "We go on board and look for a dry corner", "nobody"),
    (TEA, "The baker's girl holds out a bun and will not say what is in it.", "I stroke the girl's hair", "the baker's girl"),
    (LOCK, "\"Then swim,\" says the boatman.", "shall we?", "Hu Tao")))

START = """With this {name} begins something of their own. Leave out the way there. Write how far they get with it and with what result, and whom it brings them up against: somebody who wants something for it, or wants the same thing, and says so outright. By the end it is plain what {name} stands to win here and what it may cost. 120 words at most, in two paragraphs."""
ANSWERED = """What {name} just did is done in this passage, all of it and with its result, however long it takes; leave out the way there, the waiting and the small talk. Whoever is asked something says it outright, or lies, or names a price. By the end {name} has something they did not have before, and what it asks of them now is plain. 120 words at most, in two paragraphs."""
TURN = """Here the matter turns, and this is a moment that counts: {turn}. First, in a sentence or two, what comes of what {name} just did. Then the turn, close up, with all the room it needs, in what people do and say. Stop where {name} has to choose and where either way costs them something. 150 words at most, in two or three paragraphs."""
SETTLED = """This is the end of the matter, and a moment that counts. What {name} just did decides it, for good or ill. Write it close up and to its end: who goes away with what, who is hurt or ruined by it, and what it has cost {name}. Whatever was wanted of {name} here is answered by the end: nobody there wants anything more of them, or sends them on to somebody else. 110 words at most, in two paragraphs. Stop there; you will be asked for what comes next."""
BESIDE = """{name} has turned to {other}, and {other}'s own player answers that. 60 words at most, in one paragraph: what {name} does, how it looks to the people around them, and what goes on there meanwhile. Stop before {other} has answered."""
OTHERS = """ {other} is there as well and belongs to somebody else at this table: tell where {other} stands and what happens to them, and leave it to their player what {other} says, does, wants or decides."""
WILL = "{who} has wanted something in this all along, and now they {how}"
TURNS = (
    "somebody who was not meant to hear of it has heard, and stands there", "the price goes up, and it is no longer only about money",
    "it comes out that one of them has lied to {name} from the start", "somebody else wants the same thing, has more to offer, and is already here",
    "somebody with an office takes notice, and asks {name} first", "what {name} was after is not to be had any more, and something dearer is",
    "it has to be now, much sooner than anybody said", "the blame for it falls on {name}, and the others let it",
    "the weakest one there stops giving way", "what it is really about comes out, and it is much older than today",
    "something gives way that everybody trusted: a floor, a rope, a door, somebody's temper", "something is there that only looks like a person, and it has been listening",
    "the weather, the water or the dark gets there first", "a body decides it: somebody bleeds, faints, is sick or strikes out",
    "somebody offers {name} something to look away", "somebody who had nothing to do with it is hurt over it")

NEXT = """That matter is over and stays behind. The story goes on {when}, somewhere else: {place}. {about}{today} One sentence tells how {name} has passed the time until then, with sleep, chores, a walk or a long wait, and what brings them here; it speaks of no money and no deed, for the player had no say in it. {hand}"""
HAND = """Then a new matter is at hand, one of its own, and it cannot wait: {matter}{tie} All of it is said outright, in speech: who wants what, what {name} gets for it, and what happens if they refuse. 100 words at most, in two paragraphs. Stop before {name}, who is "you", answers.
{record}"""
TIES = (" Tie it to something that {name} has done here.", " Tie it to something that {name} carries or can do.", " Tie it to their home and family as they stand in the RECORDS.", *[" It has nothing to do with anything that has happened so far."] * 2)
WANTS = "{who} wants something of {name}. It is about {stake}. Going about it, they {how}."
BETWEEN = "{deal} Now one of the two turns to {name}, who can take a side, or a profit."
OWED = "the time is up for a promise. {promise}. {who} has come about it, and they {how}."
STAKES = (
    "money that somebody owes and cannot pay", "a thing that has gone missing, and {name} was seen near it", "a place, a post or a bed that only one of two can have",
    "something that was done in {name}'s name without their knowing", "a job that pays far too well and has to be done at once", "somebody who has to be hidden, or handed over",
    "a death that nobody will admit to having seen", "a secret that {name} could sell, or keep", "an insult before witnesses that cannot be left standing",
    "something forbidden that is for sale, and cheap", "a cure that two people need, where there is enough for one", "an old wrong between others, from long before {name} came here",
    "a beast that was sold as tame and has just stopped being so", "somebody weak who is made to pay for somebody strong", "a bet that a whole street has its money on",
    "a wedding, an adoption or a burial that one side wants stopped", "something with too many legs that has settled under a floor where children sleep",
    "a hunt that starts within the hour and is one pair of hands short", "a guest whom nobody invited, who throws the wrong shadow and has asked for {name}",
    "a voice in a well, a wall or a stove, which knows something about {name}", "somebody who fed, married or adopted a thing that only looks like a person, and now it wants its due",
    "a door, a cellar or a path that was not there yesterday", "a ruin that lies open until tomorrow, with somebody already inside", "a walk by night to a place where people do not go alone",
    "a root, a mushroom or a flower that opens for one hour, on ground that does not like visitors", "a way to move one's qi that works, and what it has done to somebody who tried it",
    "a contest of strength, nerve or drinking that has got out of hand", "a roof, a boat or a rope that is giving way this minute, with people on it",
    "a fire, a flood or a fever that will be here before any help is", "somebody's heart, which they have lost to {name}, or to the worst possible person",
    "a friend or a brother who has been somebody else since last week", "a feast where the wrong dish, the wrong guest or the wrong toast would ruin a family",
    "a dream that three people had in the same night, with {name} in it")
LATER = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six"}  # days

BELL = """That matter is over. The night goes by in a sentence. Then the {gate}, a little before dawn, where {name} stands among those who have come to climb. {about} Show them in two or three sentences, and one of them close up, who says something to {name} that shows what they would do to get through: {other}. Then the bell is struck, and the first ones start up. 110 words at most, in two paragraphs. {name} is "you" and has not moved yet; stop there."""
LAST = """That is over as well. The others have gone up, and it is quiet. Whoever keeps the {gate} has a hand on it and asks {name}, before everybody who is still there: now, or tomorrow with the next ones? 70 words at most, in one paragraph. Stop before {name}, who is "you", answers."""
ANSWERS = """It is {name}'s turn now, whose player reads this too: "I" is {name} in all four lines. {asker} has just turned to {name}: "{words}" Every line is what {name} says or does back to {asker} about just that, and says it outright: the truth, a lie, a refusal, a price for it, or a hand on their arm."""
OFFER = "The bell has been struck. One of the CHOICE lines is that they start the climb."

AFTER = {"open": 3, "sleep": 3, "fight": 1, **dict.fromkeys(("errand", "climb", "vow", "bouts", "sale", "war"), 0)}  # moves that are left after a passage of this kind; the others leave the matter as it is


def climbs(scene, words: str, ask) -> tuple[str, str] | None:
    """Whether the player's own words start the climb. Whoever has companions leaves them by the button at the gate."""
    if scene.actor["data"]["trial"] == "waiting" and len(scene.living) == 1 and CLIMBS.search(words) and ask(STARTS, f"What they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES":
        return "climb", ""


def sleeps(scene, words: str, ask) -> tuple[str, str] | None:
    """Whether the player's own words end the day, as the button does. On a duty the night is part of the work."""
    if not scene.actor["data"].get("errand") and NIGHT.search(words) and ask(SLEEPS, f"What they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES":
        return "sleep", ""


def beat(scene, words: str, ask) -> dict:
    """What this passage is to its scene: what the game master is asked for, the moves that are left after it, and after the last one, where the story goes on."""
    left, name = scene.party["data"].get("scene", 0), scene.actor["name"]
    if other := _turned(scene, words, ask):  # what the players have to say to each other is theirs, and as long as they like
        return {"order": BESIDE.format(name=name, other=other["name"]), "left": left, "next": other["id"]}
    if left and (words == scene.offered().get("away") or WALKS.search(words) and ask(LEAVES, f"What goes on: {scene.last.rpartition(chr(10))[2]}\nWhat they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES"):
        left = 0
    if left == 1 and not (ASKS.search(words) and words not in scene.offered().get("choices", [])):  # whoever has a question of their own gets their answer first
        return {"order": SETTLED.format(name=name), **_onward(scene, words)}
    if left == 2:
        return {"order": TURN.format(name=name, turn=_turn(scene, words)), "left": 1}
    return {"order": (ANSWERED if left else START).format(name=name), "left": left - 1 if left > 2 else left or 2 * len(scene.living), "acts": mind.acts(scene, words)}


def others(scene) -> list[dict]:
    """The characters of the other players here."""
    return [one for one in scene.living if one["id"] != scene.actor["id"]]


def absent(scene, words: str) -> str:
    """The characters of other players who have just left, or whom these words name although they are somewhere else."""
    since = [line["text"] for line in takewhile(lambda line: line["kind"] != "gm", reversed(scene.lines)) if line["kind"] == "note"]
    where = lambda one: (f"Since that passage {one['name']} has gone, and what they held went with them." if any(text.startswith(one["name"]) for text in since)
                         else f"{one['name']} is not here but at {scene.world.thing(one['place'])['name']}." if named(one["name"], words.title()) else "")
    return "\n".join(f"({text} Tell this passage without them.)" for one in scene.world.things("kind='player' AND state=''") if one["id"] not in scene.ids and (text := where(one)))


def _turned(scene, words: str, ask) -> dict | None:
    """The other player's character that these words are meant for."""
    if not (there := others(scene)):
        return None
    stands, told = next(((line["text"], line["who"]) for line in reversed(scene.lines) if line["kind"] == "gm"), ("", None))
    for one in there:
        if one["id"] == told:
            stands = re.sub(r"\byou(r?)\b", lambda found: one["name"] + "'s" * bool(found[1]), stands, flags=re.I)
    who = " ".join(f"{one['name']}, {'woman' if one['data']['lean'] == 'f' else 'man'} of {one['data']['age']}, {one['data']['background']}. {one['data'].get('who', '')}".strip() for one in there)
    whom = ask(TURNS_TO, MEANT.format(there=who, stands=stands, does=words), "root ::= [a-zA-Z] [a-zA-Z' -]{1,60}")
    return next((one for one in there if named(one["name"], whom)), None)


def _fresh(data: dict, kind: str, every: tuple[str, ...]) -> str:
    """One of these that has not come up lately."""
    past = data.setdefault(kind, [])
    one = mortal.chance.choice([number for number in range(len(every)) if number not in past])
    data[kind] = [*past, one][-(len(every) // 2):]
    return every[one]


def _turn(scene, words: str) -> str:
    """What the matter turns on: what somebody there is like, or something from outside."""
    if (around := mind.around(scene, words)) and mortal.chance.random() < 2 / 3:
        one = mortal.chance.choice(around)
        return WILL.format(who=one["name"], how=mind.will(scene, one, words))
    return _fresh(scene.party["data"], "turns", TURNS).format(name=scene.actor["name"])


# From one matter to the next

def _onward(scene, words: str) -> dict:
    """How many moves the next matter has, and the way to it: when and where it is, and what the game master is asked for."""
    if scene.actor["data"]["trial"] == "waiting" and not 6 <= scene.world.now % DAY // HOUR < 18:
        return {"leap": bell(scene)}
    (at, when), now = _when(scene), scene.world.now
    text, place, more = _matter(scene, words, at)
    day, name = great.coming(scene), scene.actor["name"]
    today = f" Today is {day['name']}, at {day['at']}: {day['about']}" if day and day["left"] == at // DAY - now // DAY else ""
    ask = NEXT.format(when=when[0].lower() + when[1:], place=place["name"], about=place["about"], today=today, name=name, hand=text)
    return {"left": mortal.chance.choice((2, 3, 3)) * len(scene.living), "leap": {"at": at, "night": (now - 5 * HOUR) // DAY < (at - 5 * HOUR) // DAY, "place": place, "head": f"◇ {when}, {place['name']}", "ask": ask, **more}}


def bell(scene) -> dict:
    """The way to the dawn of the trial: the others who climb, and then the last chance to join them."""
    now, name, gate = scene.world.now, scene.actor["name"], scene.world.named(scene.land["gate"], "place")
    if scene.place["id"] == gate["id"] and now % DAY // HOUR == 5:
        return {"at": now + HOUR, "night": False, "place": gate, "head": "", "ask": LAST.format(name=name, gate=gate["name"])}
    at = now - now % DAY + 5 * HOUR
    return {"at": at + DAY * (at <= now), "night": True, "place": gate, "head": f"◇ At dawn, {gate['name']}", "ask": BELL.format(name=name, gate=gate["name"], about=gate["about"], other=mortal.chance.choice(scene.strangers()))}


def _when(scene) -> tuple[int, str]:
    """When the story goes on. Nobody sleeps through a great day or the hour of a promise."""
    now, dice = scene.world.now, mortal.chance
    day, hour = now - now % DAY, now % DAY // HOUR
    evening, morning, count = (day + 20 * HOUR, "That evening"), (day + 8 * HOUR + DAY * (hour >= 5), "The next morning"), dice.randint(2, 6)
    if scene.actor["data"]["trial"] == "waiting":
        return evening
    at, when = dice.choices((evening, morning, (day + count * DAY + dice.choice((9, 14, 19)) * HOUR, f"{LATER[count]} days later")), (2 * (5 <= hour < 17), 4, 4))[0]
    if (coming := great.coming(scene)) and coming["left"] and day + coming["left"] * DAY < at:
        at, when = day + coming["left"] * DAY + 9 * HOUR, "The next morning" if coming["left"] == 1 else f"{LATER.get(coming['left'], 'Some')} days later"
    if soon := _due(scene, at):
        at = soon["data"]["due"]
        when = "Later that day" if at // DAY == now // DAY else "The next day" if at // DAY == now // DAY + 1 else f"{LATER.get(at // DAY - now // DAY, 'Some')} days later"
    return at, when


def _due(scene, at: int) -> dict | None:
    """The first promise whose time is up by then."""
    return min((one for one in scene.promises() if scene.world.now < one["data"].get("due", 0) <= at), key=lambda one: one["data"]["due"], default=None)


def _matter(scene, words: str, at: int) -> tuple[str, dict, dict]:
    """What comes up then: the text for the game master, the place, and what else the world has to keep of it."""
    world, dice, one, data = scene.world, mortal.chance, scene.actor, scene.party["data"]
    name, promise = one["name"], _due(scene, at)
    who = promise and days.between(world, promise)
    town, met = world.town(scene.place["id"]), {row["thing"] for row in world.rows("SELECT thing FROM knows WHERE who=?", one["id"])}
    there = [each for each in days.people(world, scene.land) if each["data"].get("age", 0) >= 15 and "being" in each["data"] and each["place"] != scene.place["id"] and world.town(each["place"]) == town
             and not named(each["name"], f"{scene.last} {words.title()}")]
    if not (who and "being" in who["data"]):
        promise = None
        known = [(1 + 2 * abs(world.bond(each["id"], one["id"])) + 2 * (each["id"] in met)) * (days.SELDOM if "spirit" in each["data"] else 1) for each in there]  # whoever has had to do with the character comes back
        who = dice.choices(there, known)[0] if there and dice.random() < 4 / 5 else None
    if not who:
        place, _, about = scene.corners()[0].partition(": ")
        matter = WANTS.format(who="Somebody new", name=name, stake=_fresh(data, "stakes", STAKES).format(name=name), how=dice.choice(mind.HOW))
        return HAND.format(matter=matter, tie=_tie(name), name=name, record=f"Somebody new could be: {dice.choice(scene.strangers())}"), {"name": place, "about": about}, {}
    how, others = mind.HOW[mind.does(who, "asking", world.bond(who["id"], one["id"]))], [each for each in there if each["id"] != who["id"]]
    record, more = scene.person(who, True), {"who": who["id"]}
    if promise:
        matter, more["promise"] = OWED.format(promise=f"{promise['name']}: {promise['about']}", who=who["name"], how=how), promise["id"]
    elif others and dice.random() < 1 / 3:
        more["deal"] = deal = days.deal(world, who, dice.choice(others))
        matter, record = BETWEEN.format(deal=deal["text"], name=name), f"{record}\n{scene.person(deal['other'], True)}"
    else:
        matter = WANTS.format(who=who["name"], name=name, stake=_fresh(data, "stakes", STAKES).format(name=name), how=how)
    return HAND.format(matter=matter, tie="" if promise else _tie(name), name=name, record=record), world.thing(who["place"]), more


def _tie(name: str) -> str:
    """What the next matter has to do with the character. Often nothing, or a story goes around in circles."""
    return mortal.chance.choice(TIES).format(name=name)


def go(scene, leap: dict) -> list[dict]:
    """Let the time go by and be there. Returns what the player should be told."""
    world, marks = scene.world, []
    if leap["night"]:
        scene.on_rest(marks, "long")
    world.set("clock", leap["at"])
    town = world.thing(world.town(world.named(scene.land["start"], "place")["id"]))
    scene.on_go([], leap["place"]["name"], leap["place"]["about"], town["name"])
    if "deal" in leap:
        days.happens(world, leap["deal"], world.now, scene.ids)
    if "promise" in leap:
        promise = world.thing(leap["promise"])
        world.change(promise["id"], data={**promise["data"], "called": world.now})
    return marks


def wakes(scene) -> str:
    """What the morning brings to whoever has slept."""
    text, _, more = _matter(scene, "", scene.world.now)
    if "who" in more:  # they have come here with it
        scene.world.change(more["who"], place=scene.place["id"])
    if "deal" in more:
        days.happens(scene.world, more["deal"], scene.world.now, scene.ids)
    return text


def left(scene, kind: str, told: dict, leapt: bool, comes: str) -> int:
    """The moves that are left after a passage. ``comes`` is what the world has brought in the middle of it. At the gate, once the bell has been struck, everybody has one, and an end that a fight or a wound has cut short is still to come."""
    if comes:
        return 0 if great.busy(scene) or scene.actor["data"].get("errand") else 2
    if "leap" in told and not leapt or "left" not in told and rung(scene):
        return 1
    return AFTER[kind] * len(scene.living) if kind in AFTER else told.get("left", scene.party["data"].get("scene", 0))


def rung(scene) -> bool:
    """Whether the bell of the trial has been struck, and the character stands before the gate."""
    return scene.actor["data"]["trial"] == "waiting" and scene.place["name"] == scene.land["gate"] and scene.world.now % DAY // HOUR in (5, 6)
