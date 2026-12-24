"""One turn at the table: remember, ask the game master, roll, save.

The model has three jobs a turn, one at a time. It writes a short passage, then, while the player reads, four things to do next
and one record line for each thing in the passage that is new or changed. Those record lines are the only way anything enters the world, and the next turn's prompt is built from the world, so
nothing depends on the model's memory. Most of that prompt is known before the player acts (``page``), and a local model reads it ahead.
"""
from __future__ import annotations

import json
import random
import re

from . import arts, book, days, fight, great, mind, mortal, souls, standing, treasures
from .world import DAY, HOUR, World, clock_label, named, plain

RULES = """You are the game master of Tianxia, a cultivation world played at a table. The player decides what their character does and says. You decide everything else: the place, its people, the weather, what follows. Nothing is planned in advance. Events grow out of what the player does and what the people around them want.

THE WORLD is ancient, corrupt and mostly dark. Power takes, officials are bought, a kindness costs whoever shows it, and what is done stays done. Never rescue the character, soften a blow or hand out luck. People lie, want things and act on them without waiting for the player. It can be funny, in the dry way of people who have to live there. Nothing exists that an ancient empire could not make by hand or by qi.

HOW TO WRITE
- Second person, present tense, two or three paragraphs. Write whole sentences that are a pleasure to read, some long enough to carry a movement through to its end, some short. Never write in clipped notes such as "Kitchen to the left, one cook." The player wants to act, so stop at a point where they can.
- Give what a person standing there would see, hear or smell, then let someone or something move. People speak in their own voices, in quotation marks, and mean something definite by it: they answer, refuse, haggle, complain, boast or lie. Riddles and wise sayings are rare.
- The player knows of this world only what THE STORY SO FAR has told them. The first time a place, a power, an office or a custom comes up there, say in passing and in plain words what it is. When the character comes somewhere new, show the place and what goes on in it before anything else.
- Choose few things and give each its due: how it looks up close, how it sounds, what is odd about it. Leave the rest of the room unsaid; they will ask. When the player takes an interest in a person or thing, go deeper into that one: a habit, a want, a history, an opinion.
- Leave the player's words, choices, thoughts and feelings to the player. Go straight to what happens; do not retell their action.
- When the player waits, rests, sleeps or travels, let the time pass in a sentence: go to where they arrive or the hour they wake, or to what stops them on the way.
- End on something happening or someone speaking. Never end on a question from you, a list of options or a summing-up.
- Say each thing once, plainly, as what it is, in sentences that make sense when read aloud: who does what, and with what. One comparison in a passage is enough. A gesture, an image or a turn of phrase that THE STORY SO FAR already has is used up; find another. Banned: "No X. No Y. Just Z.", "not X but Y", em dashes, groups of three by habit, "a testament to", "seems to hang in the air", "you feel".
- The world is hard and fair. People refuse, cheat, leave and die. Let danger show before it lands, then let it land. Death is permanent.
- The RECORDS are true. Never contradict them. Whoever is dead stays dead, whatever is lost stays lost. Use the people and places in them before you invent new ones.
- Secrets in the records are for you. Let them shape what people do; reveal one only when the player earns it.
- A mortal has no qi and no arts, only wits, hands and a little training. A cultivator has the arts written down for them, which do what is said there, up close and in the flesh; anything else they try with qi stays a warmth under the skin.

DICE
The game rolls all dice, never you. If the player tries something that could fail and failing would matter, or danger comes at them, answer with this one line and nothing else:
CHECK | skill | difficulty number | what is at stake | plain, advantage or disadvantage | harm if it fails
Skills: Athletics, Acrobatics, Sleight of Hand, Stealth, Arcana, History, Investigation, Nature, Religion, Animal Handling, Insight, Medicine, Perception, Survival, Deception, Intimidation, Performance, Persuasion; Cultivation for an art of qi used against somebody or on something that resists; or a bare ability (STR for a brawl, CON to endure).
Difficulty: 10 easy, 13 fair, 16 hard, 19 very hard. Harm is dice or none: 1d4 a fist or a fall, 1d6 a knife, 1d8 a sword, 2d6 worse. Nobody is hurt without a CHECK. Ordinary talk, looking around and safe work need no check. When you are given a roll, write what it leads to; a failure must cost something.

EXAMPLE of a passage
The ferryman bites the coin, looks at it, and bites it again. "This one's been to a funeral," he says, and hands it back wet. He is an old man with a turtle's neck, and he has tied up his boat with three ropes where everyone else along the landing makes do with one.

Out on the river the tow rope has started to hum, a low note that comes up through the planks before it reaches the ear. The two goats in the bow stop chewing and turn their heads toward the far bank together, and one after another the porters on the landing find a reason to carry their loads somewhere else. The ferryman watches them go. "You want to cross now," he says, "or you want to cross tomorrow with whoever that is?\""""

# Said last, right before it writes: what it falls into most, and copies from its own older passages.
PLAINLY = """ Say what people do and never what they do not do. No sentence has "the way a man", "the way someone" or "the way it does" in it."""

ARRIVE = """Open the story, for a player who has never heard of this world. {name} is "you" and comes here for the first time. Write three paragraphs, 160 words at most together. Whatever has a name of its own is explained in plain words the first time it is named.
First, in two or three sentences, the town as {name} walks into it: what kind of town it is, who lives off it, and what a newcomer sees, hears and smells first. Only plain facts, nothing that is just talk.
Then, in three or four, who {name} is, what they left and why they came; and what they came for, the trial of the {sect}: what that is, what it gives those who pass, that the climb begins at the {gate} when the bell is struck at dawn, and that most who climb fail.
Last, in two or three, {place}, where {name} waits for the bell: how big and how loud it is, what it smells of, who fills it and what they are doing.
Nobody speaks to {name} yet, and nothing happens yet."""
MOMENT = """Now the first thing that happens there, as {name} sees and hears it, in three to five sentences, 70 words at most: {text} {name} is a stranger and can only follow what is said above or now, so say outright who these people are, what has happened and why it matters here."""

OFFER = """The passage is told and the player is reading it. What could the character do next? Answer with these four lines and nothing else, each with one thing:
{four}
Each has 4 to 12 words and is concrete to this moment: someone to speak to, a thing to touch, a way to go. Make the four differ in kind, such as careful, bold, kind, greedy or strange. Never hint which is wise, and never offer what was just done."""

RECORDS = """The passage is told and the player is reading it. Add nothing to it. Now write down what in that passage is new or has changed: one line for each thing, each beginning with one of the capital words below. Whatever is not recorded never happened; what the RECORDS already say needs no new line. Record only what the passage itself shows, and never guess at losses. Use the names in the RECORDS.
TIME | how long the passage took, such as 10 minutes, 2 hours, until dawn (always the first record)
COIN | character | -2 CC | what for (when coins change hands in the passage: minus when the character pays, plus when they gain; a price, an offer or a debt is no payment, and what the story already shows as paid is not paid again)
MERIT | character | -3 | what for (when merit in the sect's ledger changes hands: a bribe, a share taken, a gift; a finished duty is written down by the game)
GO | place name | what a visitor sees there | the town or place it lies in (only if the characters moved)
PERSON | name, or what the passage calls them, such as the lame ferryman | who they are (their trade, or their rank if the passage shows that they cultivate), age, look, manner | what they want or hide | here, or where they are (everyone new who has a name or matters, also those only spoken of)
NAME | what they were called in the RECORDS | their real name (when someone's name comes out)
LEAVES | name | where they went
ITEM | name | what it is | who has it now: a name, or here (a thing that fits in the hands; what is only offered still belongs to whoever offers it)
GONE | person or item | what became of it: dead, destroyed, used up (what only changed hands is an ITEM line)
FACT | name of a person, place or item | something learned that will still be true next month (no gestures, no moods)
SECRET | name | something only you know
FEELS | person | +1 | why, toward the character acting (from -3 to +3, only if it changed)
PROMISE | who gives it to whom, such as Mei to Old Shen | what they will do | when: today dusk, tomorrow noon, in 3 days, no day named
DONE | words of the promise | kept or broken
HEAL | who | 1d4 | how
REST | short or long
EVENT | one sentence with names: a deed people would talk about | how far word of it will travel: town, region, world, or unseen if nobody saw
HEARD | the number of the news someone mentioned"""

ASIDE = """That is said to you, outside the story. Answer it in one to three sentences, as a fair game master talks to a friend at the table. The RECORDS say how things stand now, and the purse holds {purse}: read the answer off them, and give the answer alone, without sums and without how you found it. If something in it is wrong, tell them how it is. If they have caught a real mistake of yours, begin with "You're right", own it in that one sentence, and put it right with the one record line that does it:
COIN | character | +2 CC | charged twice
ITEM | name | what it is | who has it
GONE | person or item | what became of it
HEAL | who | 1d4 | how
FACT | name | what is true
DONE | words of the promise | kept or broken"""
RECAP = """Write down what a game master must remember from these lines, in at most 90 words of plain past-tense sentences: who did what, what was said or agreed, what is still open. Use the names. No commentary."""

COLUMNS = {line.split()[0]: line.count("|") for line in RECORDS.splitlines() if re.match(r"[A-Z]+ \|", line)} | {"REFUSED": 1, "LEFT": 1, "FIGHT": 2}
OFFERS = ("CHOICE", "DAO", "SHADOW")
RECORD = re.compile(rf"^[\s*`>-]*({'|'.join([*COLUMNS, *OFFERS, 'CHECK'])})\s*\|(.*)$")
HOURS = {"dawn": 5, "sunrise": 5, "morning": 7, "noon": 12, "midday": 12, "afternoon": 14, "dusk": 18, "evening": 18, "nightfall": 20, "midnight": 24}
COUNT = {word: number for number, word in enumerate("one two three four five six seven eight nine ten".split(), 1)} | {"an": 1, "a": 1}

# Shapes a local model cannot write outside of. The account models go by the words alone.
PROSE = """prose ::= part ("\\n\\n" part)*
part ::= ("\\"" [A-Z] [a-z' ] | first) run ([.!?]+ (["]? " " ("\\"" | next) | [^ ".!?|—*\\n]) run)* [.!?]* ["]?
run ::= [^.!?|—*\\n]*
first ::= [A-MO-Z] [a-z' ] | "N" [a-np-z]
next ::= [^ "N|—*\\n] | "N" [a-np-z]
cell ::= [^|\\n]+
"""  # a paragraph starts like a sentence, never like a CHECK; outside of speech no sentence starts with "Not" or "No" (nor "Now": the model writes such a word in pieces)
TOLD = PROSE + "root ::= prose"
ONE = """\none ::= [A-Z] text+ ([.!?] | speech) | speech (" " [a-z] text+ ([.!?] | speech))?\ntext ::= [^".!?|—*\\n] | speech\nspeech ::= "\\"" [^"|—*\\n]+ "\\""\n"""  # a sentence; whatever is said in one go counts as one, and its quotation marks close
ARRIVED = """root ::= one " " one (" " one)? "\\n\\n" one " " one " " one (" " one)? "\\n\\n" one " " one (" " one)?""" + ONE
HAPPENS = """root ::= one " " one " " one (" " one)? (" " one)?""" + ONE
TOLD_OR_CHECK = PROSE + 'root ::= prose | "CHECK | " skill " | " [1-2] [0-9] " | " cell " | " ("plain" | "advantage" | "disadvantage") " | " ("none" | [1-4] "d" ("4" | "6" | "8"))\nskill ::= ' + " | ".join(f'"{name}"' for name in (*mortal.SKILLS, "Cultivation", "Strength", "Dexterity", "Constitution", "Intelligence", "Wisdom", "Charisma"))
CALLED = re.compile(r"\b(young( master| miss)?|(junior |senior )?(brother|sister)|disciple)\b")  # what others put before a player's name
PLEDGE = re.compile(r"\b(promis\w*|swear|sworn|vow\w*|oath|(?:my|your) word|owes?|i'll (?:pay|bring|be back|have|return)|by (?:dawn|noon|dusk|tonight|tomorrow))\b", re.I)
MONEY = re.compile(r"\b(coins?|coppers?|silver|taels?|cash|purse|money|CC|ST|GT|pay|pays|paid|payments?|prices?|wages?|fees?|tolls?|buys?|bought|sells?|sold|brib\w*|bets?)\b", re.I)
PRESENT = """You read a passage of a story that is told to "you" and answer one question about somebody who is named in it: are they with you when it ends, YES or NO?

""" + "\n\n".join(f"Who: {who}\nPassage: {passage}\nAnswer: {answer}" for who, passage, answer in (
    ("Hu Lan", "Behind the mill, Hu Lan stands with her back to you and counts sacks. She does not turn round.", "YES"),
    ("Hu Lan", "\"Hu Lan would know,\" says the boy. \"She buys from everybody.\"", "NO"),
    ("Hu Lan", "Hu Ting laughs and pours for you both.", "NO"),
    ("Deng", "Deng takes the lamp and goes down the stair. You hear the door, and then you are alone with the smell of oil.", "NO"),
    ("Deng", "You turn round. \"You are late,\" says Deng from the doorway.", "YES"),
    ("Mu Qing", "Mu Qing's bowl is still on the shelf, with her name scratched into it.", "NO"),
    ("Mu Qing", "The yard is full of steam. Two women wring out a sheet, and one of them is Mu Qing.", "YES")))
YES = 'root ::= "YES" | "NO"'
RANKED = """You read a passage of a story and answer one question about somebody in it who was a mortal until now: what are they when it ends?
new disciple: a sect has taken them in. Their name was read out, they were given its robe, or they live and work there as one of its own.
loose cultivator: it comes out that they have qi, and they belong to no sect.
mortal: anything else. They only hope for it, or have failed; they work for a sect or sell to it; somebody else is a disciple; or nothing is said of it.

""" + "\n\n".join(f"Who: {who}\nPassage: {passage}\nAnswer: {answer}" for who, passage, answer in (
    ("Hu Lan", "Hu Lan counts the coppers twice. \"Your disciples drink on credit,\" she says, \"and the sect pays when it likes.\"", "mortal"),
    ("Deng", "The deacon calls the names. \"Deng.\" The boy beside you makes a small sound and steps forward, and somebody hangs a grey robe over his arm.", "new disciple"),
    ("Deng", "\"Tomorrow I will be a disciple,\" says Deng, and falls asleep with his boots on.", "mortal"),
    ("Old Fei", "The lamp goes out, and Old Fei lights it again without a flint. He looks at his finger, and then at you. \"You saw nothing,\" he says.", "loose cultivator"),
    ("Mu Qing", "Mu Qing comes down the stair with one shoe. \"They sent me home at the third gate,\" she says.", "mortal"),
    ("Mu Qing", "You ask after Mu Qing. \"In the dye house,\" says the brother at the desk, \"with the other new ones. She snores.\"", "new disciple")))
RANKS = 'root ::= "mortal" | "new disciple" | "loose cultivator"'
TAKEN = re.compile(r"\b(disciples?|dormitor\w+|cultivat\w+|qi|robes?|took|taken|accepted|passed)\b", re.I)
KEEP, ENOUGH = 12, 24  # lines kept word for word; summarise once this many are waiting
PAGES, MORE = 5, 2  # pages of the world book that go with the scene, and those the player's words add


def split(text: str, *, partly: bool = False) -> tuple[str, list[list[str]]]:
    """The passage, and the record lines as lists of parts."""
    prose, records, below = [], [], False
    lines = text.rpartition("</think>")[2].strip().splitlines()
    for number, line in enumerate(lines):
        if found := RECORD.match(line):
            records.append([found[1], *(part.strip(" *`") for part in found[2].split("|"))])
            below = found[1] != "CHECK"  # after a roll the model may repeat the call before its passage
        elif re.match(r"^\s*(={3,}|-{3,}|\*{3,}|RECORDS:?)\s*$", line):
            below = True
        elif not below and not (partly and number == len(lines) - 1 and re.match(r"^[=*A-Z |-]{0,9}$", line)):
            prose.append(line)
    return "\n".join(prose).strip(), records


CELL = """cell ::= ([^|\\n.!?(—] | [.!?]+ [0-9"',;])+ [.!?]*"""  # one sentence and nothing aside, or the model argues with itself in the records


def records(scene: Scene, told: str) -> tuple[str, str]:
    """The question for the records of what was just said and told, and the shape of its answer: only what can happen here is
    asked for, news and promises are picked from those there are, and where words like a promise, money or blows fell, the answer says whether it was one."""
    known = {"HEARD": [str(row["id"]) for row in scene.world.news(scene.actor)], "DONE": [one["about"].partition(" (by ")[0] for one in scene.promises()]}
    paid = bool(MONEY.search(told))
    left_out = ["FIGHT", *(key for key, names in known.items() if not names)] + ["MERIT"] * (scene.actor["data"]["trial"] != "disciple") + ["COIN"] * (not paid)
    question = "\n".join(line for line in RECORDS.splitlines() if line.split()[0] not in left_out)
    must = {}  # what the answer has to speak of, if only to say that there was none
    if PLEDGE.search(told):
        must["PROMISE"] = "PROMISE. If nobody bound themselves to anything new, write PROMISE | none"
    if paid:
        must["COIN"] = "COIN. If no coin changed hands in the passage itself, write COIN | none"
        if done := [line["text"] for line in scene.lines if line["kind"] == "note" and re.match(r"\S+ (CC|ST|GT)", line["text"]) and line["at"] > scene.world.now - HOUR]:
            must["COIN"] += f'. Already written down and paid: "{'", "'.join(done)}". If the passage only shows that same coin handed over, write COIN | none'
    if fight.BLOWS.search(told) and fight.may(scene):
        must["FIGHT"] = fight.RECORD.format(name=scene.actor["name"])
    question += "".join(f"\nThe {nth} record is {what}" for nth, what in zip(("second", "third", "fourth"), must.values()))
    kinds = {key: f'"{key}"' + ' " | " cell' * count for key, count in COLUMNS.items() if key not in ("TIME", *left_out)}
    kinds["COIN"] = f'"COIN | " {_names(scene)} " | " [+-] [1-9] [0-9]* " " ("CC" | "ST" | "GT") " | " cell'
    kinds["FIGHT"] = fight.SHAPE
    kinds["MERIT"] = '"MERIT | " cell " | " [+-] [1-9] [0-9]? " | " cell'
    kinds["FEELS"] = '"FEELS | " cell " | " [+-] [1-3] " | " cell'
    kinds["PROMISE"] = '"PROMISE | " cell " to " cell " | " cell " | " ("no day named" | "in " [1-9] [0-9]? " " ("hours" | "days" | "weeks") | ("today " | "tomorrow ") hour)'
    for key, names in known.items():
        if names:
            kinds[key] = f'"{key} | " (' + " | ".join(json.dumps(name, ensure_ascii=False) for name in names) + ")" + (' " | " ("kept" | "broken")' if key == "DONE" else "")
    return question, (f"""root ::= "TIME | " time {"".join(f'"\\n" ("{key} | none" | {key.lower()}) ' for key in must)}("\\n" record)*
time ::= [1-9] [0-9]? " " ("minutes" | "hours" | "days") | "until " hour
hour ::= {" | ".join(f'"{word}"' for word in HOURS)}
{"\n".join(f"{key.lower()} ::= {kinds[key]}" for key in must)}
record ::= {" | ".join(kind for key, kind in kinds.items() if key not in left_out)}
{CELL}""")


def answer(scene: Scene) -> str:
    """The shape of an answer outside the story: up to three sentences, or a mistake owned and the one record that puts it right."""
    return f"""root ::= ([^Y.!?\\n|] | "Yes" | "You " | "Your ") rest more | "You're right" rest "\\n" record
more ::= (" " [^.!?\\n|] rest)? (" " [^.!?\\n|] rest)?
rest ::= [^.!?\\n|]* [.!?]+ ["”*)]*
record ::= "COIN | " {_names(scene)} " | +" [1-9] [0-9]* " " ("CC" | "ST" | "GT") " | " cell | "ITEM | " cell " | " cell " | " cell | "GONE | " cell " | " cell | "HEAL | " cell " | " [1-4] "d" [468] " | " cell | "FACT | " cell " | " cell | "DONE | " cell " | " ("kept" | "broken")
{CELL}"""


def _names(scene: Scene) -> str:
    return f'({" | ".join(json.dumps(one["name"], ensure_ascii=False) for one in scene.players)})'


def minutes(text: str, now: int) -> int:
    """How long "20 minutes", "2 hours" or "until dusk" is."""
    if count := re.search(r"(\d+(?:\.\d+)?)\s*(minute|hour|day|week)", text.lower()):
        return min(int(float(count[1]) * {"minute": 1, "hour": HOUR, "day": DAY, "week": 7 * DAY}[count[2]]), 60 * DAY)
    if hour := next((HOURS[word] for word in HOURS if "until " + word in text.lower()), None):
        return (hour * HOUR - now % DAY) % DAY or DAY
    return 10


def due(text: str, now: int) -> int | None:
    """When "in three days", "tonight" or "dawn" is. None if it is no time at all."""
    low = re.sub("|".join(rf"\b{word}\b" for word in COUNT), lambda word: str(COUNT[word[0]]), text.lower())
    if re.search(r"\d+ *(minute|hour|day|week)", low):
        return now + minutes(low, now)
    if "month" in low:
        return now + 30 * DAY if "next" in low else (now // DAY // 30 + 1) * 30 * DAY
    later = "tomorrow" in low
    hour = next((HOURS[word] for word in HOURS if word in low), 20 if later or "tonight" in low or "today" in low else None)
    if hour is None:
        return None
    at = now - now % DAY + later * DAY + hour * HOUR
    return at if at > now else at + DAY


def ago(minutes_past: int) -> str:
    if minutes_past < 2 * HOUR:
        return "just now"
    return f"{minutes_past // HOUR} hours ago" if minutes_past < DAY else f"{minutes_past // DAY} days ago"


def system(land: dict) -> str:
    return "\n\n".join([RULES, f"THE LAND: {land['name']}, {land['native']}", *land["primer"], "Money: " + land["money"]])


class Scene:
    """What the game master needs to know this turn, read from the world."""

    def __init__(self, world: World, party_id: int, actor_id: int | None = None):
        self.world = world
        self.party = world.thing(party_id)
        self.players = world.things("kind='player' AND state!='gone' AND json_extract(data,'$.party')=? ORDER BY id", party_id)
        for one in self.players:
            one["body"] = world.bodies.of(one)
        self.living = [one for one in self.players if one["state"] != "dead"]
        self.actor = next((one for one in self.players if one["id"] == actor_id), (self.living or self.players)[0])
        self.place = world.thing(self.party["place"])
        self.land = mortal.region(self.party["region"])
        self.lines = self._lines()
        self.moved: dict[int, dict] | None = None  # treasures that the records of a passage have in other hands, for treasures.passed()

    @property
    def ids(self) -> list[int]:
        return [one["id"] for one in self.players]

    def _lines(self) -> list[dict]:
        done = self.world.one("SELECT max(upto) AS upto FROM summary WHERE party=?", self.party["id"])["upto"] or 0
        return self.world.rows("SELECT * FROM line WHERE party=? AND id>? ORDER BY id", self.party["id"], done)

    @property
    def last(self) -> str:
        """The last passage."""
        return next((line["text"] for line in reversed(self.lines) if line["kind"] == "gm"), "")

    def people(self) -> list[dict]:
        return self.world.things("kind='person' AND place=? AND state NOT IN ('dead','gone') ORDER BY id DESC", self.place["id"])

    def elsewhere(self, text: str) -> list[dict]:
        """Whoever a text names, and who is not here by the records."""
        return [one for one in self.world.things("kind='person' AND state='' AND region=? AND place IS NOT ?", self.party["region"], self.place["id"]) if one["name"][0].isupper() and named(one["name"], text)]

    def items(self, holder: int) -> list[dict]:
        return self.world.things("kind='item' AND holder=? AND state='' ORDER BY id", holder)

    def promises(self) -> list[dict]:
        ids = ",".join(map(str, self.ids))
        return self.world.things(f"kind='promise' AND state='' AND holder IN ({ids}) ORDER BY id")

    def offered(self) -> dict:
        """The choices under the last passage."""
        return next((json.loads(line["data"]) for line in reversed(self.lines) if line["kind"] == "gm" and line["data"]), {})

    def said(self, line: dict) -> str:
        if line["kind"] == "gm":
            return line["text"]
        if line["kind"] in ("roll", "mark", "note"):
            return f"({line['text']})"
        who = next((one["name"] for one in self.players if one["id"] == line["who"]), "Player")
        return f"> {who}: {line['text']}"

    def story(self) -> str:
        """Everything said so far: summaries of the old, the recent word for word."""
        old = self.world.rows("SELECT text FROM (SELECT id,text FROM summary WHERE party=? ORDER BY id DESC LIMIT 8) ORDER BY id", self.party["id"])
        parts = ["EARLIER", *(row["text"] for row in old)] if old else []
        recent = [self.said(line) for line in self.lines if line["kind"] not in ("ask", "aside")]
        return "\n\n".join([*parts, "THE STORY SO FAR", *(recent or ["(This is the opening.)"])])

    def sheet(self, one: dict) -> str:
        data, has, things = one["data"], one["body"], self.items(one["id"])
        scores = " ".join(f"{key} {mortal.signed(mortal.mod(score))}" for key, score in has["scores"].items())
        belongs = f"woken without a sect ({data['way']}), an untaxed root with no papers for it" if "way" in data else f"{data.get('merit', 0)} merit in the sect's ledger"
        stands = (f"cultivator at {mortal.rung(has['level'])}, on the path of {data['path']}, {data['aspect']}, by the {has['method']}; {belongs}" if has["level"] else "a mortal without qi")
        lines = [f"{one['name']}, {'woman' if data['lean'] == 'f' else 'man'} of {data['age']}, {data['background']}, {stands}. "
                 f"{'Dying. ' if data.get('dying') else ''}HP {mortal.hp(one)}/{has['hp']}. {scores}. Trained in {', '.join(mortal.trained(one))}.",
                 f"From {data['home']}. {data['reason']}",
                 *([f"In the player's own words, which are true wherever the lines above say otherwise: {data['who']}"] if data.get("who") else []),
                 f"Insight, {data['insight']['name']}: {data['insight']['text']}",
                 f"Carries {mortal.coins(data['coin'])}; " + ", ".join(item["name"] for item in things if "treasure" not in item["data"])]
        if rare := treasures.among(things):
            lines.append("Treasures, which do what is said here and nothing more; if one gives Advantage on something, a CHECK for that is at advantage: " + treasures.told(rare))
        if has["pool"]:
            lines += arts.sheet(one)
        if data.get("dao"):
            lines.append("Their Dao, in one sentence: " + data["dao"])
        if past := data.get("past"):
            lines.append(f"They have lived before, as {past['name']}, and nobody knows it. The Dao of that life was: {past['dao']}")
        if known := self.world.notes(one["id"], "fact", 8):
            lines.append("Known: " + "; ".join(known))
        return "\n".join(lines)

    def goods(self, one: dict) -> str:
        """What somebody has, and what each treasure among it is worth and does. Whoever deals in such things has them for sale."""
        sells = "wares" in one["data"]
        has = [item["name"] + (f" ({'' if sells else 'a treasure, worth '}{mortal.coins(treasures.price(item))}: {item['about']})" if "treasure" in item["data"] else "") for item in self.items(one["id"])]
        return f" {'For sale at their counter, each to be called by its name, and nothing besides:' if sells else 'Has'} {', '.join(has)}." if has else ""

    def person(self, one: dict, fully: bool) -> str:
        world = self.world
        text = f"- {one['name']}: {one['about']}"
        if not fully:
            return text
        if level := mind.level(one):
            text += f" A cultivator at {mortal.rung(level)}" + (f", {one['data']['dao']}, on the path of {one['data']['path']}." if "path" in one["data"] else ".")
        if one["hidden"]:
            text += f" Secret: {one['hidden']}"
        if facts := world.notes(one["id"], "fact", 6):
            text += " Known: " + "; ".join(facts) + "."
        for bond in world.rows("SELECT b.*, t.name FROM bond b JOIN thing t ON t.id=b.toward WHERE person=? AND (t.kind='person' OR t.id IN (SELECT value FROM json_each(?))) ORDER BY t.kind='player' DESC, abs(score) DESC LIMIT 4", one["id"], str(self.ids)):
            text += f" Toward {bond['name']} {mortal.signed(bond['score'])}: {bond['why']}."
        text += self.goods(one)
        if older := one["data"].get("older"):
            text += " Their life so far, which only you know: " + " ".join(older)
        if past := world.remembers(one["id"]):
            text += " Remembers: " + " ".join(f"{row['text']} ({ago(world.now - row['at'])})" for row in past)
        return text

    def left(self, promise: dict) -> str:
        """How long there is to keep it."""
        if not (at := promise["data"].get("due")):
            return ""
        time = at - self.world.now
        return f". {'Its time was up' if time <= 0 else 'Time left:'} {ago(-time) if time <= 0 else f'{time // HOUR} hours' if time < 2 * DAY else f'{time // DAY} days'}"

    def page(self, meaning) -> str:
        """All there is to know before the player says a word, so that it can be read ahead. It comes out the same until
        something happens. ``meaning`` is that of the last passage."""
        world, place, out = self.world, self.place, []
        spoken = " ".join(line["text"] if line["kind"] == "gm" else line["text"].title() for line in self.lines[-6:])
        out.append("THE CHARACTER ACTING\n" + self.sheet(self.actor))
        for one in self.living:
            if one["id"] != self.actor["id"]:
                out.append("ALSO IN THE PARTY, played by someone else\n" + self.sheet(one))

        if reborn := "past" in self.actor["data"]:
            out.append(souls.page(self))
        inside = world.thing(place["place"]) if place["place"] else None
        today = days.season(self.land, world.now)
        here = [f"{today['name']}. {today['about']} The sky today: {today['sky']}.",
                f"{clock_label(world.now)}, in the reign called {world.reign}. {place['name']}{', in ' + inside['name'] if inside else ''}: {place['about']}"]
        here += [f"- {fact}" for fact in world.notes(place["id"], "fact", 6)]
        away = world.now - self.party["data"].get("last", world.now)
        if away > DAY:
            here.append(f"{away // DAY} days have passed since this character was last seen. Say in a sentence how they got by, then go on.")
        if self.actor["data"]["trial"] == "waiting":
            here.append(f"The trial bell at the {self.land['gate']} rings at dawn, in about {minutes('until dawn', world.now) // HOUR} hours. "
                        "The trial itself is no part of this scene, and nobody climbs before the player says so.")
        out.append("WHERE AND WHEN\n" + "\n".join(here))

        people = self.people()
        people.sort(key=lambda one: not named(one["name"], spoken))
        talked = [one["name"] for one in people if named(one["name"], spoken)]
        lying = self.world.things("kind='item' AND holder=? AND state='' ORDER BY id DESC LIMIT 12", place["id"])
        hidden = treasures.unknown(self, treasures.among(lying))
        shown = {one["id"] for one in people} | {place["id"], *self.ids}
        out.append("HERE\n" + ("\n".join(self.person(one, number < 5) for number, one in enumerate(people[:12])) or "- nobody known by name")
                   + (("\nLying here: " + ", ".join(item["name"] for item in lying if item not in hidden)) if len(lying) > len(hidden) else "")
                   + ("\nHidden here, and known to you alone until you are told that it is found: " + treasures.told(hidden) if hidden else ""))
        if dead := [one for one in world.things("kind='person' AND state='dead'") if named(one["name"], spoken)]:
            shown |= {one["id"] for one in dead}
            out.append("DEAD, and nobody meets them any more\n" + "\n".join(f"- {one['name']}: {one['about']} {' '.join(world.notes(one['id'], 'change', 1))}" for one in dead))
        town = world.town(place["id"])
        near = world.things("kind='place' AND place=? AND id!=? ORDER BY id LIMIT 14", town, place["id"])
        out.append("NEARBY\n" + "\n".join(
            f"- {spot['name']}" + (f" ({', '.join(one['name'] for one in found)})" if (found := world.things(
                "kind='person' AND place=? AND state='' LIMIT 4", spot["id"])) else "") for spot in near))
        out += filter(None, (standing.offers(self), great.page(self)))
        if owed := self.promises():
            out.append("OPEN PROMISES\n" + "\n".join(f"- {one['name']}: {one['about']}{self.left(one)}" for one in owed))
        if kept := world.things("pinned=1 AND id IN (SELECT thing FROM knows WHERE who=?)", self.actor["id"]):
            out.append("THE PLAYER KEEPS IN MIND\n" + "\n".join(f"- {one['name']}: {one['about']} {' '.join(world.notes(one['id'], 'fact', 4))}" for one in kept))
            shown |= {one["id"] for one in kept}
        if others := world.things("kind='player' AND state='' AND region=? AND id NOT IN (SELECT value FROM json_each(?))", self.party["region"], str(self.ids)):
            out.append("PLAYED BY SOMEONE ELSE, elsewhere right now: " + ", ".join(one["name"] for one in others)
                       + ". People may talk about them. They never appear, speak or act in this story.")
        if news := world.news(self.actor):
            out.append("NEWS OTHERS CAUSED, talked about here by now. Let someone mention it if it fits, and record HEARD with its number.\n"
                       + "\n".join(f"- {row['id']}: {row['text']} ({ago(world.now - row['at'])}, {world.thing(row['place'])['name']})" for row in news))
        life = self.land["standing"].get(self.actor["data"]["trial"], {}).get("page")
        sure = [book.ref(self.books[-1], name) for name in (place["name"], *talked[:2], life) if name] + [book.ref("everywhere", "Reincarnation")] * reborn
        self.shown = shown, self.pages([*sure, *world.recall(self.last, meaning, self.books)], PAGES)
        out.append("FROM THE WORLD BOOK: what is true in this land. The records above outrank it. Use what the moment calls for, in your own words. "
                   "Rumours are no facts: someone may say one aloud, and you never state one yourself. Whatever follows Secret: is yours alone; nobody says it, and at most a sign of it shows.\n" + "\n".join(self.shown[1].values()))
        out.append("IF YOU NEED SOMEONE NEW, take one of these\n" + "\n".join(f"- {seed}" for seed in self._strangers()))
        out.append("IF THE STORY GOES SOMEWHERE NEW, take one of these\n" + "\n".join(f"- {seed}" for seed in self._corners()))
        return f"{self.story()}\n\nRECORDS\n\n" + "\n\n".join(out) + "\n\n"

    def brought(self, action: str, meaning) -> str:
        """What the player's words bring up that the page does not have: older records, and more of the world book."""
        shown, pages = self.shown
        out = [f"- {text}" for text in self._older(action, meaning, shown)] + list(self.pages([ref for ref in self.world.recall(action, meaning, self.books) if ref not in pages], MORE).values())
        return "MORE RECORDS AND PAGES THAT MAY MATTER NOW\n" + "\n".join(out) + "\n\n" if out else ""

    def _older(self, action: str, meaning, shown: set[int]) -> list[str]:
        """Records brought back because they resemble what is going on now."""
        world, found = self.world, []
        for ref in world.recall(action, meaning):
            kind, number = ref[0], int(ref[1:])
            if kind == "t":
                row = world.thing(number)
                if row["kind"] in ("player", "party", "promise", "cache") or number in shown:
                    continue
                shown.add(number)
                where = world.thing(row["place"] or row["holder"])
                state = f", {row['state']}" if row["state"] else f", with {where['name']}" if where and row["holder"] else f", at {where['name']}" if where else ""
                found.append(f"{row['name']} ({row['kind']}{state}): {row['about']} {' '.join(world.notes(number, 'fact', 3))}{self.goods(row) if row['kind'] == 'person' else ''}".strip())
            elif kind == "n":
                note = world.one("SELECT * FROM note WHERE id=?", number)
                if note["thing"] not in shown:
                    found.append(f"{world.thing(note['thing'])['name']}: {note['text']}")
            elif kind == "e":
                row = world.one("SELECT * FROM event WHERE id=?", number)
                if not world.one("SELECT 1 FROM part WHERE event=? AND thing=? UNION SELECT 1 FROM heard WHERE event=? AND who=?",
                                 number, self.actor["id"], number, self.actor["id"]):
                    continue  # word of it has not come this far; news() brings it when it does
                found.append(f"{row['text']} ({ago(world.now - row['at'])}, {world.thing(row['place'])['name']})")
            elif kind == "s":
                row = world.one("SELECT * FROM summary WHERE id=?", number)
                if row["party"] == self.party["id"] and row["id"] not in {one["id"] for one in world.rows(
                        "SELECT id FROM summary WHERE party=? ORDER BY id DESC LIMIT 8", self.party["id"])}:
                    found.append(row["text"])
            if len(found) == 5:
                break
        return found

    @property
    def books(self) -> tuple[str, ...]:
        return book.books(self.party["region"])

    def pages(self, refs: list[str], most: int) -> dict[str, str]:
        """These pages of the world book, with what is true about them in this world."""
        pages, truths = book.pages(), self.world.setting("truths")
        return {ref: f"- {pages[ref]}" + (f"{'' if 'Secret:' in pages[ref] else ' Secret:'} {truths[ref]}" if ref in truths else "")
                for ref in [ref for ref in dict.fromkeys(refs) if ref in pages][:most]}

    def _corners(self) -> list[str]:
        """Places nobody has been to yet, and what is going on there."""
        draw, world = random.Random(self.lines[-1]["id"] if self.lines else self.party["id"]), self.world
        spots = [spot for spot in self.land["corners"] if not world.named(spot.partition(":")[0], "place")]
        return [f"{spot}. Right now {going}." for spot, going in zip(draw.sample(spots, min(len(spots), 2)), draw.sample(self.land["goings"], 2))]

    def _strangers(self) -> list[str]:
        taken = [row["name"] for row in self.world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")]
        out, draw = [], random.Random(self.lines[-1]["id"] if self.lines else self.party["id"])  # the same three until something is said
        for _ in range(3):
            name, words = mortal.stranger(draw, self.land, taken, draw.choice((17, 19, 24, 31, 38, 46, 55, 63, 74)))
            taken.append(name)
            out.append(f"{name}, {words}")
        return out

    def system(self) -> str:
        return system(self.land)

    # Saving what the game master recorded

    def _who(self, name: str) -> dict | None:
        """A character in the party by their name or a part of it, or "you". Whoever shares only a family name with them is somebody else."""
        words = set(CALLED.sub("", plain(name)).split())
        if words & {"you", "player", "character", "me"}:
            return self.actor
        return next((one for one in self.players if words and (words <= (own := set(plain(one["name"]).split())) or own <= words)), None)

    def write(self, records: list[list[str]]) -> list[dict]:
        """Write the records into the world. Returns what the player should be told."""
        marks: list[dict] = []
        order = {"GO": 0, "TIME": 1, "NAME": 2, "PERSON": 3, "ITEM": 4}
        for key, *parts in sorted(records, key=lambda row: order.get(row[0], 5)):
            if any(parts) and hasattr(self, "on_" + key.lower()):  # the others are no records
                getattr(self, "on_" + key.lower())(marks, *(parts + ["", "", ""])[:4])
        return marks

    def save(self, records: list[list[str]]) -> list[dict]:
        """Write a passage's records, and let its time pass."""
        self.moved = {}
        marks = self.write(records)
        if not any(row[0] in ("TIME", "REST") for row in records):
            self.on_time(marks, "10 minutes")
        self.party["data"]["last"] = self.world.now
        return marks

    def keep(self) -> None:
        """Write the characters and the party back as they stand now."""
        for one in self.players:
            if "project" in one["data"]:
                self.world.bodies.bears(one, treasures.among(self.items(one["id"])))
        for one in (*self.players, self.party):
            self.world.change(one["id"], data=one["data"], place=self.place["id"])

    def wound(self, one: dict, dice: str) -> tuple[str, str]:
        """Hurt a character. Returns how it left them, in a word and in a sentence. It counts once the turn is saved."""
        amount, _ = mortal.roll(dice)
        end = mortal.hurt(one, amount)
        return end, f"{one['name']} takes {amount} damage and " + {
            "": f"has {mortal.hp(one)} of {one['body']['hp']} HP left", "dying": "is down, dying", "dead": "is killed"}[end]

    def on_time(self, marks, much, *_) -> None:
        self.world.set("clock", self.world.now + max(1, minutes(much, self.world.now)))

    def on_go(self, marks, name, about="", inside="", *_) -> None:
        world = self.world
        name = name.partition(",")[0]  # the town it lies in has a cell of its own
        found = self._known(name, "place")
        if not found:
            parent = world.named(inside, "place") if inside else None
            if not parent and inside:
                parent = world.thing(world.add("place", inside, region=self.party["region"]))
            parent_id = parent["id"] if parent else world.town(self.place["id"])
            found = world.thing(world.add("place", name, about, place=parent_id, region=self.party["region"]))
            treasures.perhaps(world, treasures.LIES, self.actor["body"]["level"], found["id"], self.party["region"])
        elif about and not found["about"]:
            world.change(found["id"], about=about)
        if found["id"] != self.place["id"]:
            self.place = found
            if fought := self.party["data"].get("fight"):  # whoever they are about to fight is there as well
                world.change(fought["foe"], place=found["id"])
            marks.append({"type": "go", "text": found["name"]})
        world.learns(self.ids, found["id"])

    def _known(self, name: str, kind: str) -> dict | None:
        """The record of this kind with this name; something only heard of until now becomes one."""
        world = self.world
        found = world.named(name, kind, near=self.place["id"])
        if not found and (found := next((row for row in world.things("kind='rumour'") if plain(row["name"]) == plain(name)), None)):  # Cai Mo's lane is not Cai Mo
            world.change(found["id"], kind=kind)
        return found

    def on_person(self, marks, name, about="", hidden="", where="", *_) -> None:
        world = self.world
        if self._who(name) or world.named(name, "player"):
            return
        away = where and not re.search(r"\bhere\b", where.lower())
        spot = world.named(where, "place") if away else self.place
        found = self._known(name, "person")
        if found:
            fields = {"place": spot["id"] if spot else found["place"]}
            if not found["about"]:
                fields["about"] = about
            if not found["hidden"]:
                fields["hidden"] = hidden
            world.change(found["id"], **fields)
        else:
            found = {"id": world.add("person", name, about, hidden=hidden, place=spot and spot["id"], region=self.party["region"])}
        world.learns(self.ids, found["id"])

    def on_name(self, marks, before, name="", *_) -> None:
        if name and (found := self.world.named(before, "person", near=self.place["id"])):
            self.world.change(found["id"], f"Known at first as {before}", name=name)

    def present(self, passage: str, ask) -> None:
        """Whoever the passage has standing here is here, also if no record says so. ``ask`` puts the question by itself."""
        for one in self.elsewhere(passage):
            if ask(PRESENT, f"Who: {one['name']}\nPassage: {passage}\nAnswer:", YES) == "YES":
                with self.world.saving():
                    self.on_person([], one["name"])

    def ranks(self, passage: str, ask) -> None:
        """A mortal in the passage may have been taken in by a sect by now, or turn out to have qi. ``ask`` puts that question by itself."""
        if TAKEN.search(passage):
            for one in self.world.things("kind='person' AND state='' AND region=?", self.party["region"]):
                if one["name"][0].isupper() and named(one["name"], passage) and not mind.level(one):
                    if "mortal" not in (rank := ask(RANKED, f"Who: {one['name']}\nPassage: {passage}\nAnswer:", RANKS)):
                        with self.world.saving():
                            self.world.change(one["id"], f"By now a {rank}", about=f"{rank.capitalize()}. {one['about']}")

    def on_leaves(self, marks, name, where="", *_) -> None:
        if found := self.world.named(name, "person", near=self.place["id"]):
            spot = self.world.named(where, "place") if where else None
            self.world.change(found["id"], f"Left {self.place['name']}: {where}", place=spot["id"] if spot else None)

    def _holder(self, who: str) -> dict:
        return self._who(who) or self.world.named(who, "person", near=self.place["id"]) or self.place

    def _item(self, name: str) -> dict | None:
        """The thing in reach with this name; "knife" is the work knife if there is only one knife."""
        reach = {self.place["id"], *self.ids, *(one["id"] for one in self.people())}
        near = [one for one in self.world.things("kind='item' AND state='' ORDER BY id") if one["holder"] in reach]
        close = [one for one in near if set(plain(name).split()) <= set(plain(one["name"]).split())]
        return next((one for one in near if plain(one["name"]) == plain(name)), close[0] if len(close) == 1 else None)

    def on_item(self, marks, name, about="", who="", *_) -> None:
        world, holder = self.world, self._holder(who)
        found = self._item(name)
        if not found:
            real = standing.shelved(self, name) or great.snatched(self, name)
            found = world.thing(treasures.lay(world, real, holder["id"], self.party["region"]) if real else world.add("item", name, about, holder=holder["id"], region=self.party["region"]))
            world.learns(self.ids, found["id"])
            if holder["id"] in self.ids:
                marks.append({"type": "got", "text": f"{holder['name']} now carries: {name}"})
        elif found["holder"] != holder["id"]:
            if "treasure" in found["data"] and self.moved is not None:
                self.moved[found["id"]] = holder
            else:
                self.hand(marks, found, holder)

    def hand(self, marks, item: dict, holder: dict) -> None:
        """This is somebody else's now, or lies there."""
        self.world.change(item["id"], f"Passed from {self.world.thing(item['holder'])['name']} to {holder['name']}", holder=holder["id"])
        self.world.learns(self.ids, item["id"])
        if item["holder"] in self.ids:
            marks.append({"type": "gave", "text": f"{item['name']} went to {holder['name']}"})
        if holder["id"] in self.ids:
            marks.append({"type": "got", "text": f"{holder['name']} now carries: {item['name']}"})

    def on_gone(self, marks, name, why="", *_) -> None:
        world = self.world
        if self._who(name):
            return  # a player character dies only by the dice
        found = world.named(name, "person", near=self.place["id"]) or self._item(name)
        if found and "uses" not in found["data"]:  # those the game counts by itself
            dead = found["kind"] == "person" and re.search(r"dead|died|kill|slain|drown|execut", why.lower())
            world.change(found["id"], why or "gone", state="dead" if dead else "gone")
            if dead or found["holder"] in self.ids:
                marks.append({"type": "gone", "text": f"{found['name']}: {why or 'gone'}"})
            if dead:
                world.bodies.end(found)
                for item in self.items(found["id"]):  # what they had is there for whoever takes it
                    world.change(item["id"], f"{found['name']} died with it", holder=self.place["id"])

    def on_fight(self, marks, who, kind="", *_) -> None:
        if kind:
            fight.begins(self, who, kind)

    def _about(self, name: str) -> dict | None:
        return self._who(name) or self.world.named(name, near=self.place["id"])

    def on_fact(self, marks, name, text="", *_) -> None:
        found = self._about(name) or {"id": self.world.add("rumour", name, region=self.party["region"])}
        known = set(plain(" ".join([found.get("about", ""), *self.world.notes(found["id"], "fact", 40)])).split())
        if (words := set(plain(text).split())) and len(words - known) > len(words) / 4:  # the model likes to write down again what it was shown
            self.world.note(found["id"], text.rstrip("."))
            self.world.learns(self.ids, found["id"])

    def on_secret(self, marks, name, text="", *_) -> None:
        if (found := self._about(name)) and text:
            self.world.change(found["id"], hidden=f"{found['hidden']} {text}".strip())

    def on_feels(self, marks, name, change="", why="", *_) -> None:
        found = self.world.named(name, "person", near=self.place["id"])
        number = re.findall(r"[+-]?\d", change)
        if found and number:
            self.world.feels(found["id"], self.actor["id"], int(number[-1]), why)

    def on_promise(self, marks, who, what="", when="", *_) -> None:
        if what:
            mine = next((one for one in self.players if any(word in plain(who).split() for word in plain(one["name"]).split())), self.actor)
            at = due(when, self.world.now)
            self.world.add("promise", who, what + (f" (by {clock_label(at)})" if at else ""), holder=mine["id"], region=self.party["region"], data={"due": at} if at else {})
            marks.append({"type": "promise", "text": f"{who}: {what}"})

    def on_done(self, marks, words, how="kept", *_) -> None:
        wanted = set(plain(words).split())
        near = lambda one: len(wanted & set(plain(one["name"] + " " + one["about"]).split()))
        if (owed := self.promises()) and near(best := max(owed, key=near)):
            state = "broken" if "brok" in how.lower() else "kept"
            days.settled(self.world, best, state)
            marks.append({"type": "done", "text": f"Promise {state}: {best['about']}"})

    def on_coin(self, marks, who, much="", why="", *_) -> None:
        one = self._who(who)
        amount = round(sum(float(number.replace(" ", "")) * mortal.COINS[unit.upper()] for number, unit in re.findall(r"([+-]?\s*[\d.]+)\s*(CC|ST|GT)", much, re.I)))
        if one and amount:
            if one["data"]["coin"] + amount < 0:
                marks.append({"type": "coin", "text": f"{one['name']} cannot pay {mortal.coins(-amount)} for {why}", "told": True})
            else:
                one["data"]["coin"] += amount
                marks.append({"type": "coin", "text": f"{mortal.coins(amount) if amount < 0 else '+' + mortal.coins(amount)}" + (f" for {why}" if why else "")})

    def on_merit(self, marks, who, much="", why="", *_) -> None:
        one, number = self._who(who), re.search(r"[+-]?\d+", much)
        if one and number and (change := max(int(number[0]), -one["data"].get("merit", 0))):
            one["data"]["merit"] = one["data"].get("merit", 0) + change
            marks.append({"type": "coin", "text": f"{change:+d} merit".replace("-", "−") + (f" for {why}" if why else "")})

    def dies(self, one: dict, what: str) -> None:
        one["state"] = "dead"
        self.world.change(one["id"], f"Died: {what}", state="dead", place=self.place["id"])
        self.world.happened(f"{one['name']} died at {self.place['name']}: {what}.", place=self.place["id"], region=self.party["region"],
                            reach="town", about=[*self.ids, *(person["id"] for person in self.people())])

    def on_heal(self, marks, who, much="", how="", *_) -> None:
        one = self._who(who)
        if one and (dice := mortal.dice(much)) and one["state"] != "dead":
            amount, _ = mortal.roll(dice)
            mortal.heal(one, amount)
            marks.append({"type": "heal", "text": f"{one['name']} recovers {amount}: {mortal.hp(one)} of {one['body']['hp']} HP"})

    def on_rest(self, marks, length="short", *_) -> None:
        long, now = "long" in length.lower(), self.world.now
        night = (4 * HOUR - now) % DAY  # up before the bell if a night's sleep fits, otherwise eight hours
        sits = long and any(one["body"]["pool"] in ("Qi", "Resonance") for one in self.living)  # sleep alone brings back only half of these
        slept = HOUR if not long else night if 6 * HOUR <= night <= 12 * HOUR else 8 * HOUR
        self.world.set("clock", now + slept + 2 * HOUR * sits)
        for one in self.living:
            mortal.rest(one, long)
        marks.append({"type": "heal", "text": "Rested " + ("an hour" if not long else ("through the night" if slept == night else "eight hours") + ", and cultivated for two hours" * sits)})

    def on_event(self, marks, text, reach="", *_) -> None:
        reach = next((word for word in ("world", "region") if word in reach.lower()), "here" if "unseen" in reach.lower() else "town")
        here = [one["id"] for one in self.people()]
        named = [row["id"] for row in self.world.rows("SELECT id,name FROM thing WHERE kind IN ('person','faction','place','item') AND length(name)>3")
                 if row["name"].lower() in text.lower()]
        if text:
            self.world.happened(text, place=self.place["id"], region=self.party["region"], reach=reach, about={*self.ids, *here, *named})

    def on_heard(self, marks, number, *_) -> None:
        if found := re.search(r"\d+", number):
            self.world.db.executemany("INSERT OR IGNORE INTO heard SELECT ?, id FROM event WHERE id=?", [(one, int(found[0])) for one in self.ids])
