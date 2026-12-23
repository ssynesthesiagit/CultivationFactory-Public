"""One turn at the table: remember, ask the game master, roll, save.

The model has three jobs a turn, one at a time. It writes a short passage, then, while the player reads, four things to do next,
and last one record line for each thing in the passage that is new or changed. Those lines are the only way anything enters the
world, and the next turn's prompt is built from the world, so nothing depends on the model's memory.
"""
from __future__ import annotations

import json
import re

from . import book, mortal
from .world import DAY, HOUR, World, clock_label, plain

RULES = """You are the game master of Tianxia, a cultivation world played at a table. The player decides what their character does and says. You decide everything else: the place, its people, the weather, what follows. Nothing is planned in advance. Events grow out of what the player does and what the people around them want.

THE WORLD is ancient, corrupt and mostly dark. Power takes, officials are bought, a kindness costs whoever shows it, and what is done stays done. Never rescue the character, soften a blow or hand out luck. People lie, want things and act on them without waiting for the player. It can be funny, in the dry way of people who have to live there. Nothing exists that an ancient empire could not make by hand or by qi.

HOW TO WRITE
- Second person, present tense, two or three paragraphs. Write whole sentences that are a pleasure to read, some long enough to carry a movement through to its end, some short. Never write in clipped notes such as "Kitchen to the left, one cook." The player wants to act, so stop at a point where they can.
- Give what a person standing there would see, hear or smell, then let someone or something move. People speak in their own voices, in quotation marks.
- The player knows of this world only what THE STORY SO FAR has told them. The first time a place, a power, an office or a custom comes up there, say in passing and in plain words what it is. When the character comes somewhere new, show the place and what goes on in it before anything else.
- Choose few things and give each its due: how it looks up close, how it sounds, what is odd about it. Leave the rest of the room unsaid; they will ask. When the player takes an interest in a person or thing, go deeper into that one: a habit, a want, a history, an opinion.
- Leave the player's words, choices, thoughts and feelings to the player. Go straight to what happens; do not retell their action.
- When the player waits, rests, sleeps or travels, let the time pass in a sentence: go to where they arrive or the hour they wake, or to what stops them on the way.
- End on something happening or someone speaking. Never end on a question from you, a list of options or a summing-up.
- Say each thing once, plainly, as what it is. Banned: "No X. No Y. Just Z.", "not X but Y", em dashes, groups of three by habit, "a testament to", "seems to hang in the air", "you feel".
- The world is hard and fair. People refuse, cheat, leave and die. Let danger show before it lands, then let it land. Death is permanent.
- The RECORDS are true. Never contradict them. Whoever is dead stays dead, whatever is lost stays lost. Use the people and places in them before you invent new ones.
- Secrets in the records are for you. Let them shape what people do; reveal one only when the player earns it.
- A level 0 mortal has no qi and no arts, only wits, hands and a little training.

DICE
The game rolls all dice, never you. If the player tries something that could fail and failing would matter, or danger comes at them, answer with this one line and nothing else:
CHECK | skill | difficulty number | what is at stake | plain, advantage or disadvantage | harm if it fails
Skills: Athletics, Acrobatics, Sleight of Hand, Stealth, Arcana, History, Investigation, Nature, Religion, Animal Handling, Insight, Medicine, Perception, Survival, Deception, Intimidation, Performance, Persuasion; or a bare ability (STR for a brawl, CON to endure).
Difficulty: 10 easy, 13 fair, 16 hard, 19 very hard. Harm is dice or none: 1d4 a fist or a fall, 1d6 a knife, 1d8 a sword, 2d6 worse. Nobody is hurt without a CHECK. Ordinary talk, looking around and safe work need no check. When you are given a roll, write what it leads to; a failure must cost something.

EXAMPLE of a passage
The ferryman bites the coin, looks at it, and bites it again. "This one's been to a funeral," he says, and hands it back wet. He is an old man with a turtle's neck, and he has tied up his boat with three ropes where everyone else along the landing makes do with one.

Out on the river the tow rope has started to hum, a low note that comes up through the planks before it reaches the ear. The two goats in the bow stop chewing and turn their heads toward the far bank together, and one after another the porters on the landing find a reason to carry their loads somewhere else. The ferryman watches them go. "You want to cross now," he says, "or you want to cross tomorrow with whoever that is?\""""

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
GO | place name | what a visitor sees there | the town or place it lies in (only if the characters moved)
PERSON | name | who they are, age, look, manner | what they want or hide | here, or where they are (everyone new who has a name or matters, also those only spoken of)
NAME | what they were called in the RECORDS | their real name (when someone's name comes out)
LEAVES | name | where they went
ITEM | name | what it is | who has it now: a name, or here (a thing that fits in the hands; what is only offered still belongs to whoever offers it)
GONE | person or item | what became of it: dead, destroyed, used up (what only changed hands is an ITEM line)
FACT | name of a person, place or item | something learned that will still be true next month (no gestures, no moods)
SECRET | name | something only you know
FEELS | person | +1 | why, toward the character acting (from -3 to +3, only if it changed)
PROMISE | who promised whom | what | by when
DONE | words of the promise | kept or broken
HEAL | who | 1d4 | how
REST | short or long
EVENT | one sentence with names: a deed people would talk about | how far word of it will travel: town, region, world, or unseen if nobody saw
HEARD | the number of the news someone mentioned"""

ASIDE = """The player is speaking to you outside the story. Answer them directly in one to three sentences, as a fair game master. Plain talk, no story. If they point out a real mistake, own it, say how it stands now, and put it right with a record line below your answer:
COIN | character | +2 CC | charged twice
ITEM | name | what it is | who has it
GONE | person or item | what became of it
HEAL | who | 1d4 | how
FACT | name | what is true"""
RECAP = """Write down what a game master must remember from these lines, in at most 90 words of plain past-tense sentences: who did what, what was said or agreed, what is still open. Use the names. No commentary."""

COLUMNS = {line.split()[0]: line.count("|") for line in RECORDS.splitlines() if re.match(r"[A-Z]+ \|", line)} | {"REFUSED": 1}
OFFERS = ("CHOICE", "DAO", "SHADOW")
RECORD = re.compile(rf"^[\s*`>-]*({'|'.join([*COLUMNS, *OFFERS, 'CHECK'])})\s*\|(.*)$")
HOURS = {"dawn": 5, "sunrise": 5, "morning": 7, "noon": 12, "midday": 12, "afternoon": 14, "dusk": 18, "evening": 18, "nightfall": 20, "midnight": 24}

# Shapes a local model cannot write outside of. The account models go by the words alone.
PROSE = """prose ::= part ("\\n\\n" part)*\npart ::= ["]? [A-Z] [a-z' ] [^|—*\\n]+\ncell ::= [^|\\n]+\n"""  # every paragraph starts like a sentence, never like a CHECK
TOLD = PROSE + "root ::= prose"
ONE = """\none ::= [A-Z] text+ ([.!?] | speech) | speech (" " [a-z] text+ ([.!?] | speech))?\ntext ::= [^".!?|—*\\n] | speech\nspeech ::= "\\"" [^"|—*\\n]+ "\\""\n"""  # a sentence; whatever is said in one go counts as one, and its quotation marks close
ARRIVED = """root ::= one " " one (" " one)? "\\n\\n" one " " one " " one (" " one)? "\\n\\n" one " " one (" " one)?""" + ONE
HAPPENS = """root ::= one " " one " " one (" " one)? (" " one)?""" + ONE
TOLD_OR_CHECK = PROSE + 'root ::= prose | "CHECK | " skill " | " [1-2] [0-9] " | " cell " | " ("plain" | "advantage" | "disadvantage") " | " ("none" | [1-4] "d" ("4" | "6" | "8"))\nskill ::= ' + " | ".join(f'"{name}"' for name in (*mortal.SKILLS, "Strength", "Dexterity", "Constitution", "Intelligence", "Wisdom", "Charisma"))
RECORDED = ('root ::= "TIME | " time ("\\n" record)*\ntime ::= [1-9] [0-9]? " " ("minutes" | "hours" | "days") | "until " (' + " | ".join(f'"{word}"' for word in HOURS) + ")\n"
            "record ::= " + " | ".join(f'"{key}"' + ' " | " cell' * count for key, count in COLUMNS.items() if key != "TIME") + "\ncell ::= [^|\\n]+")
KEEP, ENOUGH = 12, 24  # lines kept word for word; summarise once this many are waiting
PAGES = 6  # pages of the world book handed over each turn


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


def minutes(text: str, now: int) -> int:
    """How long "20 minutes", "2 hours" or "until dusk" is."""
    if count := re.search(r"(\d+(?:\.\d+)?)\s*(minute|hour|day|week)", text.lower()):
        return min(int(float(count[1]) * {"minute": 1, "hour": HOUR, "day": DAY, "week": 7 * DAY}[count[2]]), 60 * DAY)
    if hour := next((HOURS[word] for word in HOURS if "until " + word in text.lower()), None):
        return (hour * HOUR - now % DAY) % DAY or DAY
    return 10


def ago(minutes_past: int) -> str:
    if minutes_past < 2 * HOUR:
        return "just now"
    return f"{minutes_past // HOUR} hours ago" if minutes_past < DAY else f"{minutes_past // DAY} days ago"


class Scene:
    """What the game master needs to know this turn, read from the world."""

    def __init__(self, world: World, party_id: int, actor_id: int | None = None):
        self.world = world
        self.party = world.thing(party_id)
        self.players = world.things("kind='player' AND state!='gone' AND json_extract(data,'$.party')=? ORDER BY id", party_id)
        self.living = [one for one in self.players if one["state"] != "dead"]
        self.actor = next((one for one in self.players if one["id"] == actor_id), (self.living or self.players)[0])
        self.place = world.thing(self.party["place"])
        self.land = mortal.region(self.party["region"])
        self.lines = self._lines()

    @property
    def ids(self) -> list[int]:
        return [one["id"] for one in self.players]

    def _lines(self) -> list[dict]:
        done = self.world.one("SELECT max(upto) AS upto FROM summary WHERE party=?", self.party["id"])["upto"] or 0
        return self.world.rows("SELECT * FROM line WHERE party=? AND id>? ORDER BY id", self.party["id"], done)

    def people(self) -> list[dict]:
        return self.world.things("kind='person' AND place=? AND state NOT IN ('dead','gone') ORDER BY id DESC", self.place["id"])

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
        data = one["data"]
        scores = " ".join(f"{key} {mortal.signed(mortal.mod(score))}" for key, score in data["abilities"].items())
        standing = f"level {data['level']} cultivator on the path of {data['path']}, {data['aspect']}, awakened and taught no art yet" if data["level"] else "level 0 mortal"
        lines = [f"{one['name']}, {'woman' if data['lean'] == 'f' else 'man'} of {data['age']}, {data['background']}, {standing}. "
                 f"{'Dying. ' if data.get('dying') else ''}HP {data['hp']}/{data['max_hp']}. {scores}. Trained in {', '.join(data['trained'])}.",
                 f"From {data['home']}. {data['reason']}",
                 f"Insight, {data['insight']['name']}: {data['insight']['text']}",
                 f"Carries {mortal.coins(data['coin'])}; " + ", ".join(item["name"] for item in self.items(one["id"]))]
        if data.get("dao"):
            lines.append("Their Dao, in one sentence: " + data["dao"])
        if known := self.world.notes(one["id"], "fact", 8):
            lines.append("Known: " + "; ".join(known))
        return "\n".join(lines)

    def person(self, one: dict, fully: bool) -> str:
        world = self.world
        text = f"- {one['name']}: {one['about']}"
        if not fully:
            return text
        if one["hidden"]:
            text += f" Secret: {one['hidden']}"
        if facts := world.notes(one["id"], "fact", 6):
            text += " Known: " + "; ".join(facts) + "."
        for bond in world.rows("SELECT * FROM bond WHERE person=?", one["id"]):
            if name := next((who["name"] for who in self.players if who["id"] == bond["toward"]), None):
                text += f" Toward {name} {mortal.signed(bond['score'])}: {bond['why']}."
        if held := self.items(one["id"]):
            text += " Has " + ", ".join(item["name"] for item in held) + "."
        if past := world.remembers(one["id"]):
            text += " Remembers: " + " ".join(f"{row['text']} ({ago(world.now - row['at'])})" for row in past)
        return text

    def records(self, action: str, meaning) -> str:
        world, place, out = self.world, self.place, []
        spoken = " ".join([action, *(line["text"] for line in self.lines[-6:])]).lower()
        out.append("THE CHARACTER ACTING\n" + self.sheet(self.actor))
        for one in self.living:
            if one["id"] != self.actor["id"]:
                out.append("ALSO IN THE PARTY, played by someone else\n" + self.sheet(one))

        inside = world.thing(place["place"]) if place["place"] else None
        here = [f"{clock_label(world.now)}. {place['name']}{', in ' + inside['name'] if inside else ''}: {place['about']}"]
        here += [f"- {fact}" for fact in world.notes(place["id"], "fact", 6)]
        away = world.now - self.party["data"].get("last", world.now)
        if away > DAY:
            here.append(f"{away // DAY} days have passed since this character was last seen. Say in a sentence how they got by, then go on.")
        if self.actor["data"]["trial"] == "waiting":
            here.append(f"The trial bell at the {self.land['gate']} rings at dawn, in about {minutes('until dawn', world.now) // HOUR} hours. "
                        "The trial itself is no part of this scene, and nobody climbs before the player says so.")
        out.append("WHERE AND WHEN\n" + "\n".join(here))

        people = self.people()
        people.sort(key=lambda one: not any(word in spoken for word in plain(one["name"]).split()))
        talked = [one["name"] for one in people if any(word in spoken for word in plain(one["name"]).split())]
        lying = self.world.things("kind='item' AND holder=? AND state='' ORDER BY id DESC LIMIT 12", place["id"])
        shown = {one["id"] for one in people} | {place["id"], *self.ids}
        out.append("HERE\n" + ("\n".join(self.person(one, number < 5) for number, one in enumerate(people[:12])) or "- nobody known by name")
                   + (("\nLying here: " + ", ".join(item["name"] for item in lying)) if lying else ""))
        town = world.town(place["id"])
        near = world.things("kind='place' AND place=? AND id!=? ORDER BY id LIMIT 14", town, place["id"])
        out.append("NEARBY\n" + "\n".join(
            f"- {spot['name']}" + (f" ({', '.join(one['name'] for one in found)})" if (found := world.things(
                "kind='person' AND place=? AND state='' LIMIT 4", spot["id"])) else "") for spot in near))
        if owed := self.promises():
            out.append("OPEN PROMISES\n" + "\n".join(f"- {one['name']}: {one['about']}" for one in owed))
        if kept := world.things("pinned=1 AND id IN (SELECT thing FROM knows WHERE who=?)", self.actor["id"]):
            out.append("THE PLAYER KEEPS IN MIND\n" + "\n".join(f"- {one['name']}: {one['about']} {' '.join(world.notes(one['id'], 'fact', 4))}" for one in kept))
            shown |= {one["id"] for one in kept}
        if older := self._older(action, meaning, shown):
            out.append("OLDER RECORDS THAT MAY MATTER\n" + "\n".join(f"- {text}" for text in older))
        if others := world.things("kind='player' AND state='' AND region=? AND id NOT IN (SELECT value FROM json_each(?))", self.party["region"], str(self.ids)):
            out.append("PLAYED BY SOMEONE ELSE, elsewhere right now: " + ", ".join(one["name"] for one in others)
                       + ". People may talk about them. They never appear, speak or act in this story.")
        if news := world.news(self.actor):
            out.append("NEWS OTHERS CAUSED, talked about here by now. Let someone mention it if it fits, and record HEARD with its number.\n"
                       + "\n".join(f"- {row['id']}: {row['text']} ({ago(world.now - row['at'])}, {world.thing(row['place'])['name']})" for row in news))
        out.append("FROM THE WORLD BOOK: what is true in this land. The records above outrank it. Use what the moment calls for, in your own words. "
                   "Rumours are no facts: someone may say one aloud, and you never state one yourself. Whatever follows Secret: is yours alone; nobody says it, and at most a sign of it shows.\n" + "\n".join(f"- {page}" for page in self._pages(action, meaning, talked)))
        out.append("IF YOU NEED SOMEONE NEW, take one of these\n" + "\n".join(f"- {seed}" for seed in self._strangers()))
        return "\n\n".join(out)

    def _older(self, action: str, meaning, shown: set[int]) -> list[str]:
        """Records brought back because they resemble what is going on now."""
        world, found = self.world, []
        for ref in world.recall(action, meaning):
            kind, number = ref[0], int(ref[1:])
            if kind == "t":
                row = world.thing(number)
                if row["kind"] in ("player", "party", "promise") or number in shown:
                    continue
                shown.add(number)
                where = world.thing(row["place"] or row["holder"])
                state = f", {row['state']}" if row["state"] else f", with {where['name']}" if where and row["holder"] else f", at {where['name']}" if where else ""
                found.append(f"{row['name']} ({row['kind']}{state}): {row['about']} {' '.join(world.notes(number, 'fact', 3))}".strip())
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

    def _pages(self, action: str, meaning, talked: list[str]) -> list[str]:
        """The pages about this place and the people in play, then those closest to what the player is doing."""
        books, pages = book.books(self.party["region"]), book.pages()
        truths = self.world.setting("truths")
        standing = self.land["standing"].get(self.actor["data"]["trial"])
        named = [book.ref(books[-1], name) for name in (self.place["name"], *talked[:2], standing) if name]
        found = [ref for ref in dict.fromkeys([*named, *self.world.recall(action, meaning, books)]) if ref in pages][:PAGES]
        return [pages[ref] + (f"{'' if 'Secret:' in pages[ref] else ' Secret:'} {truths[ref]}" if ref in truths else "") for ref in found]

    def _strangers(self) -> list[str]:
        taken = [row["name"] for row in self.world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")]
        out = []
        for _ in range(3):
            lean = mortal.chance.choice("fm")
            name = mortal.names.generate(mortal.chance.randrange(2**40), style=mortal.chance.choice(("classic", "double", "double")), lean=lean, avoid=taken)["name"]
            taken.append(name)
            out.append(f"{name}, {'woman' if lean == 'f' else 'man'}, aged {mortal.chance.choice((17, 19, 24, 31, 38, 46, 55, 63, 74))}, "
                       f"{mortal.chance.choice(self.land['quirks'])}, {mortal.chance.choice(self.land['wants'])}")
        return out

    def system(self) -> str:
        return "\n\n".join([RULES, f"THE LAND: {self.land['name']}, {self.land['native']}", *self.land["primer"], "Money: " + self.land["money"]])

    # Saving what the game master recorded

    def _who(self, name: str) -> dict | None:
        """A character in the party by any part of their name, or "you"."""
        words = set(plain(name).split())
        if words & {"you", "player", "character", "me"}:
            return self.actor
        return next((one for one in self.players if words & set(plain(one["name"]).split())), None)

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
        marks = self.write(records)
        if not any(row[0] in ("TIME", "REST") for row in records):
            self.on_time(marks, "10 minutes")
        self.party["data"]["last"] = self.world.now
        return marks

    def keep(self) -> None:
        """Write the characters and the party back as they stand now."""
        for one in (*self.players, self.party):
            self.world.change(one["id"], data=one["data"], place=self.place["id"])

    def wound(self, one: dict, dice: str) -> tuple[str, str]:
        """Hurt a character. Returns how it left them, in a word and in a sentence. It counts once the turn is saved."""
        amount, _ = mortal.roll(dice)
        end = mortal.hurt(one["data"], amount)
        return end, f"{one['name']} takes {amount} damage and " + {
            "": f"has {one['data']['hp']} of {one['data']['max_hp']} HP left", "dying": "is down, dying", "dead": "is killed"}[end]

    def on_time(self, marks, much, *_) -> None:
        self.world.set("clock", self.world.now + max(1, minutes(much, self.world.now)))

    def on_go(self, marks, name, about="", inside="", *_) -> None:
        world = self.world
        found = self._known(name, "place")
        if not found:
            parent = world.named(inside, "place") if inside else None
            if not parent and inside:
                parent = world.thing(world.add("place", inside, region=self.party["region"]))
            parent_id = parent["id"] if parent else world.town(self.place["id"])
            found = world.thing(world.add("place", name, about, place=parent_id, region=self.party["region"]))
        elif about and not found["about"]:
            world.change(found["id"], about=about)
        if found["id"] != self.place["id"]:
            self.place = found
            marks.append({"type": "go", "text": found["name"]})
        world.learns(self.ids, found["id"])

    def _known(self, name: str, kind: str) -> dict | None:
        """The record of this kind with this name; something only heard of until now becomes one."""
        world = self.world
        found = world.named(name, kind, near=self.place["id"])
        if not found and (found := world.named(name, "rumour")):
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
            found = world.thing(world.add("item", name, about, holder=holder["id"], region=self.party["region"]))
        elif found["holder"] == holder["id"]:
            return
        else:
            world.change(found["id"], f"Passed from {world.thing(found['holder'])['name']} to {holder['name']}", holder=holder["id"])
            if found["holder"] in self.ids:
                marks.append({"type": "gave", "text": f"{found['name']} went to {holder['name']}"})
        world.learns(self.ids, found["id"])
        if holder["id"] in self.ids:
            marks.append({"type": "got", "text": f"{holder['name']} now carries: {name}"})

    def on_gone(self, marks, name, why="", *_) -> None:
        world = self.world
        if self._who(name):
            return  # a player character dies only by the dice
        found = world.named(name, "person", near=self.place["id"]) or self._item(name)
        if found:
            dead = found["kind"] == "person" and re.search(r"dead|died|kill|slain|drown|execut", why.lower())
            world.change(found["id"], why or "gone", state="dead" if dead else "gone")
            if dead or found["holder"] in self.ids:
                marks.append({"type": "gone", "text": f"{found['name']}: {why or 'gone'}"})

    def _about(self, name: str) -> dict | None:
        return self._who(name) or self.world.named(name, near=self.place["id"])

    def on_fact(self, marks, name, text="", *_) -> None:
        found = self._about(name) or {"id": self.world.add("rumour", name, region=self.party["region"])}
        if text and text.rstrip(".") not in self.world.notes(found["id"], "fact", 40):
            self.world.note(found["id"], text.rstrip("."))
            self.world.learns(self.ids, found["id"])

    def on_secret(self, marks, name, text="", *_) -> None:
        if (found := self._about(name)) and text:
            self.world.change(found["id"], hidden=f"{found['hidden']} {text}".strip())

    def on_feels(self, marks, name, change="", why="", *_) -> None:
        found = self.world.named(name, "person", near=self.place["id"])
        number = re.findall(r"[+-]?\d", change)
        if found and number:
            old = self.world.one("SELECT score FROM bond WHERE person=? AND toward=?", found["id"], self.actor["id"])
            score = max(-10, min(10, (old["score"] if old else 0) + int(number[-1])))
            self.world.db.execute("INSERT OR REPLACE INTO bond VALUES(?,?,?,?)", (found["id"], self.actor["id"], score, why.rstrip(".")))

    def on_promise(self, marks, who, what="", when="", *_) -> None:
        if what:
            mine = next((one for one in self.players if any(word in plain(who).split() for word in plain(one["name"]).split())), self.actor)
            self.world.add("promise", who, what + (f" (by {when.removeprefix('by ')})" if when else ""), holder=mine["id"], region=self.party["region"])
            marks.append({"type": "promise", "text": f"{who}: {what}"})

    def on_done(self, marks, words, how="kept", *_) -> None:
        wanted = set(plain(words).split())
        near = lambda one: len(wanted & set(plain(one["name"] + " " + one["about"]).split()))
        if (owed := self.promises()) and near(best := max(owed, key=near)):
            state = "broken" if "brok" in how.lower() else "kept"
            self.world.change(best["id"], f"Promise {state}", state=state)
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

    def dies(self, one: dict, what: str) -> None:
        one["state"] = "dead"
        self.world.change(one["id"], f"Died: {what}", state="dead", place=self.place["id"])
        self.world.happened(f"{one['name']} died at {self.place['name']}: {what}.", place=self.place["id"], region=self.party["region"],
                            reach="town", about=[*self.ids, *(person["id"] for person in self.people())])

    def on_heal(self, marks, who, much="", how="", *_) -> None:
        one = self._who(who)
        if one and (dice := mortal.dice(much)) and one["state"] != "dead":
            amount, _ = mortal.roll(dice)
            mortal.heal(one["data"], amount)
            marks.append({"type": "heal", "text": f"{one['name']} recovers {amount}: {one['data']['hp']} of {one['data']['max_hp']} HP"})

    def on_rest(self, marks, length="short", *_) -> None:
        long, now = "long" in length.lower(), self.world.now
        night = (4 * HOUR - now) % DAY  # up before the bell if a night's sleep fits, otherwise eight hours
        self.world.set("clock", now + (HOUR if not long else night if 6 * HOUR <= night <= 12 * HOUR else 8 * HOUR))
        for one in self.living:
            mortal.rest(one["data"], long)
        marks.append({"type": "heal", "text": "Rested " + ("through the night" if long else "an hour")})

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
