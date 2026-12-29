"""What has never happened before. A land's books (regions/*.md) hold a few dozen events of each kind, and with them alone a second life would soon meet what the first one has met.

So new ones are written while the player reads (Table._write). The game rolls what each of them is made of: some lines of fresh.md, often a page of the
world book. The game master reads three from the books for their form and writes them out, and they lie on a shelf until something of their kind is due.
All the worlds on this computer have one shelf together. What has been taken from it or out of the books has happened, and happens nowhere again.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import lru_cache
import json
from pathlib import Path
import re
from threading import Lock
from typing import NamedTuple

from .houses import blocks as _blocks
from . import atlas, bands, book, mortal, powers, trial, war

LOW, MANY = 4, 4  # when fewer than so many of a kind are waiting, so many are written
NAME = 80  # so many letters of a text tell it from every other
LOCK = Lock()
PAST = "Their own past"

WRITER = """You write events for a game that is told as a story. It plays in {name}, a land of Tianxia, where cultivators grow strong on qi and everybody else pays for it.

{primer}

How you write: easy and gripping, in British English, in everyday words and in whole sentences, with a dark sense of humour. Somebody who hears it once, and knows nothing of this world, can say afterwards who wants what, why, and what it will cost. Somebody is always in trouble, and something can be won. Whatever nobody could know is explained in the same breath by what it does to people. Never a riddle. Every sentence says something that one could see, count, buy or be hurt by. Say what is there, never what is not there and never what it is like in general. Nobody whispers, nothing glows or pulses or hums, and nothing is ancient or forgotten. No proverbs, no morals, no questions to the reader. The tools are those of an ancient world: no guns, no machines, no weekdays, no names of months, no birthdays. Nothing sexual. No gods and no real people of history."""
ASK = """{what}

These have happened already. Learn from them the form, the length, and how much is at stake in so few words. Everything else about them has been used up.

{shown}

Write {many} new ones, in exactly the same form, each beginning with ##, with nothing between them and nothing else before or after. Each one grows out of what stands behind its own number here, and out of nothing behind the others. Take from that whatever fits together, make one single thing of it that could really happen in this land, and say it in words of your own.

{rolled}{marks}"""
MATTER = """A matter is something that comes to a character in the story, and they have to decide about it: {where}.
First comes the matter in one paragraph of 60 to 95 words: who wants what of {{name}}, what {{name}} would get for it, and what happens soon if {{name}} will not. It must be a real decision with a price on either side, and it ends before {{name}} has done or said anything. Write {{name}} for the character, in curly brackets, and nothing about them that could be wrong: the game knows who they are.{who}
Below it stand two lines. Each is a secret that may be behind the matter and turns it over, and the two exclude each other. Only the game master reads them, so they say plainly who did what and why."""
WHO = " Write {who} for the person who comes with it, and say \"they\" of them, with no word about their looks, age or trade: the game knows that as well. Everybody else is called by what they are, without a name."
WAY = " Where they tell it, write {way}, which stands for a whole sentence about where and how."
MATTERS = {
    "The first evening": ("the evening before {{name}} takes the trial of the {sect}, in {start} ({house}), where {{name}} has just come in from far away, knows nobody and has next to nothing", ""),
    "Anywhere": ("it may happen anywhere in this land, in a town as well as beside a road, so it names no place", WHO),
    PAST: ("something out of {{name}}'s own past has caught up with them. It has to be true of anybody, whatever home and family they come from, so leave open what cannot be known", WHO),
    "A town": ("it happens in a town of this land. It may be any of them, so the town has no name", WHO),
    "The sect": ("it happens inside the {sect}, where {{name}} is one of the lowest and has to work, bow and compete", WHO),
    "The road": ("it happens on a road of this land, days away from any town", WHO),
    "The wild": ("it happens out in the wild country of this land, far from any road or town", WHO),
    "Ashore": ("it is the first hour of {{name}} in this land. They come from another land, and do not know how anything is done here", WHO),
    "In a stone": ("{{name}} has bought a rough stone and had it sawn open in front of people, and this is what has come out of it, alive or as good as alive", WHO),
    "Another way": ("{{who}} knows of a way to wake a body to power that needs no sect, and {{name}} is looking for one", WHO + WAY)}
ERRAND = """An errand is a piece of work that somebody can take on for an evening or a day: {where}.
The first line is what is to be done, as an order of three to seven words. Below it stands what people say of it: two or three sentences, 50 words at most. They say who needs this and why, what is to be done there, and the one thing that makes people hesitate. Whoever reads it knows what they would be letting themselves in for. It names no pay.
Then come three lines. Each is one thing that may be wrong with it, which nobody has been told, 15 to 35 words, and each would make it another story: something that is there, and what it wants of whoever has taken the work."""
CREW = "a job for {title}, a crew of {kind}. {known} Their law: {law}"
ERRANDS = {
    "duties": "a duty of the {sect}, which its lowest are given for merit",
    "jobs": "a job for people with a little qi and no papers, paid in gold and never spoken of",
    "town": "a job in some town of this land for a stranger with a little qi. It may be any of the towns, so the town has no name",
    "openings": "something that opens or can be reached for a single day and then for nobody again, and everybody with qi and a rope is on the way there"}
EVENT = """An event is what this part of the trial puts in front of a candidate, called {{name}}, in 45 to 75 words. The place comes first: the event could happen nowhere else, and uses what is there and what the place does to people. Somebody or something in it wants one thing of {{name}}, now, and a listener could say at once who wants what, what it costs {{name}} to give it, and who pays if {{name}} does not. It can be met in very different ways, each at its own price, so that it shows who they are. It ends before {{name}} has done anything. Write {{name}} for the candidate, in curly brackets, and nothing about them that could be wrong."""
TRIAL = """The trial of the {sect} is {is_}. This is about one part of it: {place}. {about} {work}
""" + EVENT
PART = """The trial of the {sect} is {is_}. It begins at {place}: {about}
What comes later is another place for everybody who takes the trial, and you write such places. Behind each number stands what the place is; build it as this land would, and so that it lies on the way of this trial. When the candidates come to it, it is {hour}. Whoever is in it is another candidate, serves there or lives there.
First its name as on a map: The, and one to three more words.
Then one line of 25 to 45 words: what one sees, hears and feels on coming in.
Then one line of 40 to 70 words that only the game master reads, as plain as house rules: what everybody has to do there and for how long, what happens there to whoever lies, owes, helps somebody or is afraid, and what can be lost in it for good. Nobody from the sect explains it or helps.
Then three lines with a dash, each of them an event. """ + EVENT + """ The third of them begins with "OWN PAST:" and brings up something of {{name}}'s own life; leave open what it is, for the game knows."""
ALONG = """The trial of the {sect} is {is_}. One thing goes with a candidate, called {{name}}, through all of it, and this is how the game master reads of it, with what you write in the place of {{along}}: {along}
What you write is one line of 10 to 35 words that can stand there. It gives the game master something to play with in every part of the trial, and it can be a help and a trouble."""
OWN = " Those marked OWN PAST bring up something of {name}'s own life, and leave open what it is: the game knows."
HIDDEN = """There are places on no map. Somebody stumbles on one on a long way, and nobody has ever spoken of it. One can go in, and what lives in there may be far beyond whoever does.
First its name, three to six words, plain and odd. Then in one line how one gets in, as a piece of a sentence that begins with a small letter. Then who keeps the place, in three parts with | between them: the name that is given, what one sees of them, and what only the game master knows about them. Then what one sees at the mouth of it, in two or three sentences, which tell the truth about how deep it goes. Then three lines, each one thing that may be wrong there. At last a line that begins with "Left there: to" and says what somebody has left in there to be learnt, a thing that no master teaches, in at most ten words."""

MYSTERY = """A mystery is a crime in a town that nobody there can explain. It has one simple true answer, and a reader who pays attention can find it. It may be any of the towns of this land, so the town has no name. Three people are suspected. Write {did} for the one who did it and {second} and {third} for the other two, in curly brackets, wherever they are named: the game gives them their names, and rolls whether each is a man or a woman, how old they are and how strong.
First its name, three to six words.
Then the truth, in one line of 60 to 90 words, as one tells it to a child who asks "and then?" after every sentence: what {did} wants and why, what {did} got hold of for it, what {did} did with it, step by step, and how that led to exactly what people have found. Behind each number here stand two ways and two reasons. Take the ones that suit the crime, and forget the others. There is one way, one reason, nothing that is not needed, and nothing that stays unexplained.
Then what everybody has seen, in one line of 30 to 55 words: only the last step, as it looks to people who know nothing of the others. It looks impossible and has cost lives or a lot of money, and it is told without any guess.
Then three lines, for {did}, {second} and {third}, each in five parts with | between them: the name, what they do in the town, the two things that are known of them, and one sentence why people suspect them, such as what they have gained by it, said before it or could have done. The first four parts stand behind the number here, and you copy them as they are. {did} looks no more guilty than the other two.
Then four lines with a dash, for what can be found out one after the other. Each has three parts with | between them: what it shows, then the place where that is, named as on a map, such as a room, a yard, a shop or a stretch of road, and then in 25 to 50 words what is there, as something that one can see, touch, smell, read or be told. The first shows how it was done: the tool itself, or what it has left behind. The second and the third begin with one of the two things that are known of {did}, and each is a trace that only somebody can have left of whom that is true. They lie at two places where {did} has been according to the truth. The fourth shows why it was done, and fits only what {did} does in the town. None of the four says what it means: whoever reads it has to draw the conclusion. None of them names {did}, {second} or {third}, and the first three do not mention what any of the three does in the town, or show one of them: they say "somebody" and "they" of whoever did it.
Then one line that begins with "If nobody finds out:": what people tell each other when it has come to its end and nobody has been caught. It names none of the three."""
WAR = """A war in this land is one night or one morning in which some dozens of people, or whatever else it is, come to one place in or near {start}, and everybody who can stand goes out to meet them. Everybody knows that they are coming.
First its name, two to five words.
Then one line with two parts and | between them: what one of those who come is, and what the one who leads them is. Each says what one sees of them and what they fight with, in 6 to 16 words, without a name, a number or a rank of cultivation.
Then one line that begins with "Before:", 20 to 40 words: what people have been saying for days, what has been seen of them, and what this side does about it.
Then one line of 45 to 75 words, on the day itself: who has come and how, what they want of exactly this place, why nobody can let them have it, and who has called everybody out.
Then three lines with a dash, 15 to 35 words each: what may really be behind it. Each of them turns the war over, they exclude each other, and they say plainly who did what and why.
Then one line that begins with "Held:" and one that begins with "Lost:", 15 to 30 words each: what is said everywhere after a fight in which many have died on both sides, if this side has held the place, and if it has lost it. Whatever these say has to be true whichever of the three was behind it."""
PLOT = """A scheme is what one powerful {tribe} does to another behind everybody's back, in a town that belongs to the other. It may be any two {tribe}s and any town of this land. Write the {one} for the {tribe} that is behind it, the {other} for the one at which it is aimed, and {town} for the town, in curly brackets; the game puts the names there. You may also write {home} for the town of the {one}, and the {under} for the criminals of {town}. Everybody else is called by what they are, without a name, and no town has a sea or a mountain that it might not have.
It takes three weeks, and nobody is told of it. Most people never notice more than something odd.
First what people in the street call it, three to six words, as a harmless curiosity or a complaint.
Then the line that stands behind the number, with its size and with what comes of it, copied as it is. "none" means that nothing is different afterwards but what the last line says. "friends": the two {tribe}s are bound to each other then, and "foes": they are enemies. "war": they go to war. "serves": the {other} have to serve the {one}. "head": whoever rules the {other} is gone, and somebody else sits there. "office" and a job: the {one} have taken over this job of the state in {town}.
Then the truth in one line of 50 to 80 words, plainly and in the order in which it happens: what the {one} want and why, whom they use for it, what these people do step by step, and what has happened in the end. It is one idea that a clever person would really try, and it may even be good for the town.
Then three lines with a dash, 15 to 32 words each: what anybody in the town can see of three steps of it, one after the other. Each looks like chance, bad service or gossip. They name neither {tribe}, and nobody in them guesses anything. Whoever has read the truth sees at once why it had to happen.
Then three lines that begin with "> ", for somebody who asks and digs: a place, two to five words as on a map, then | and 25 to 48 words on what can be seen, touched, read or heard there. The first shows that it is no accident. The second leads to whoever does it with their own hands. The third leads from there to the {one}, and names them. None of them explains itself.
Then one line that begins with "Done:", what people say when it has worked, and one that begins with "Failed:", what they say when it has gone wrong, 18 to 40 words each.
Then one line that begins with "Since:", 8 to 25 words: what is different in {town} from now on, if it has worked."""

SEX = re.compile(r"\b(s?he|his|hers?|him|\w*woman|\w*man|wife|widow|\w*daughter|son|\w*mother|brother|sister|lady|lord|bride|beauty|nun|monk|priest|boy|girl|child|twins|couple)\b")  # what the game rolls
DEEP = ("What lives there could be got the better of by a beginner with courage", "What lives there kills most of those who go in", "What lives there has killed strong cultivators, and what they carried lies about at the mouth",
        "What lives there could empty a province, and everything around the mouth has already given way to it",
        "What lives there has outlived the people who gave it its name, and nobody has sent an army against it since", "What lives there is lord of all that lies within a day's walk, down to the wind, and lets travellers pass when it is in the mood",
        "What lives there has said one sentence in a thousand years, and three thrones have kept to it", "What lives there was there before the land was, and the land has grown round it like bark round a nail")


class Kind(NamedTuple):
    ask: str  # what one of them is, for whoever writes it
    marks: set  # the words in curly brackets that stand in each
    books: list  # those in the books
    shows: Callable[[object], str]  # one of them as it is written down
    rolls: Callable[[], dict]  # what the next one is made of
    reads: Callable[[dict, str, list[str], list[str]], object]  # out of that, its first line, the other lines and those with a dash: what the game keeps, or None if it is not what was asked for
    form: list = []  # others in the books that show the form, where there are too few of its own


roll = mortal.any_of


def _page(land: str) -> str:
    """Now and then something that people know in this land comes into it."""
    if mortal.chance.random() < 1 / 2:
        return ""
    text = mortal.chance.choice([text for ref, text in book.pages().items() if ref.split(":")[1] in mortal.lands(land)])
    return f"; {' '.join(re.split(r'(?<=[.!?]) ', text.partition('Secret:')[0].strip())[:3]).rstrip('.')}"


def _holds(words: str, needs: set[str], may: set[str] = frozenset()) -> bool:
    """Do these stand in it in curly brackets, and nothing else that is none of those which may?"""
    return needs <= set(re.findall(r"\{(.*?)\}", words)) <= needs | may


def _runs(text: str) -> set[tuple[str, ...]]:
    """Every five words that stand in a row."""
    words = re.findall(r"[\w']+", text.lower())
    return set(zip(*(words[at:] for at in range(5))))


def _mystery(rolled: dict, head: str, rows: list[str], ways: list[str]) -> dict | None:
    who, clues = [row.rstrip(".").split(" | ") for row in rows[2:5]], [way.split(" | ") for way in ways]
    if len(rows) != 6 or [each[0] for each in who] != ["{did}", "{second}", "{third}"] or any(len(each) != 5 for each in who) or len(clues) != 4 or any(len(clue) != 3 for clue in clues) or not rows[5].startswith("If nobody finds out: "):
        return None
    end, of, (did, second, third) = rows[5].partition(": ")[2], {"did", "second", "third"}, who
    if not (_holds(" ".join((head, rows[1], end, *(part for clue in clues for part in clue[1:]))), set()) and _holds(rows[0], {"did"}, of) and _holds(" ".join(each[4] for each in who), set(), of)):
        return None
    if (did[2], did[3], second[3]) != (second[2], third[2], third[3]) or len({did[2], did[3], second[3]}) < 3 or [clue[0] for clue in clues[1:3]] != did[2:4]:  # it could not be solved, or it could without looking
        return None
    trades = [found[1] for each in who if (found := re.match(r"(?:(?:an?|the) )?(?:[\w'-]+ )*?([\w-]+)(?= who| with| whose| of| in| from| at| for| by|,|$)", each[1]))]
    if re.search(rf"\b({'|'.join(trades)})\b", " ".join(part for clue in clues[:3] for part in clue[1:]), re.I) or re.search(r"\b(he|she|him|his|hers?)\b", " ".join(each[4] for each in who)) or re.search(r"\b(?:wo)?man (who|whose|with|had)\b", " ".join(clue[2] for clue in clues[:3])):  # it would give one of them away, or say what the game rolls
        return None
    return {"title": head, "truth": rows[0], "about": rows[1], "who": {each[0][1:-1]: each[1:] for each in who}, "clues": clues, "end": end}


def _dashed(rows: list[str]) -> str:
    return "\n".join(f"- {row}" for row in rows)


@lru_cache(maxsize=None)
def kinds(key: str) -> dict[str, Kind]:
    """Everything of which a land needs new ones, what is used up first at the top, and of a house only what it does not share with its land."""
    land, out, chance = mortal.region(key), {}, mortal.chance
    about = {row["name"]: row["about"] for row in land["places"]}
    said = {"sect": land["sect"], "start": land["start"], "house": about[land["start"]].rstrip(".")}

    def matter(part: str, where: str, who: str) -> Kind:
        needs = {"name", *["who"] * bool(who), *["way"] * (WAY in who)}
        return Kind(MATTER.format(where=where.format(**said), who=who), needs, [row for row in book.matters(key) if row[0] == part],
                    lambda row: f"## {row[1]}\n{_dashed(row[2])}",
                    lambda: {"made": f"{roll('Troubles', *([] if who else ['People']), chance.choice(('Things', 'People', 'Strange')))}{_page(key)}. Behind it: {roll('Turns')}, or: {roll('Turns')}"},
                    lambda rolled, head, rows, ways: [part, head, ways] if len(ways) == 2 and _holds(head, needs) and _holds(" ".join(ways), set(), needs) else None)

    def errand(kind: str, where: str, crew: dict | None = None) -> Kind:
        spots = [f"{name}: {what}" for name, what in about.items() if name != land["start"] and any(row["name"] == name and row.get("in") in ((land["sect"],) if kind == "duties" else (land["map"]["town"],)) for row in land["places"])]

        if crew:
            spots = [one["place"] for one in crew["jobs"].values()]

        def rolls() -> dict:
            spot = chance.choice(mortal.tables()["Spots"] if kind == "town" else spots)
            return {"place": spot.partition(":")[0] if kind != "town" else f"{spot[0].upper()}{spot[1:]} of {{town}}", "hours": chance.randint(2, 9), "danger": 3 if kind == "openings" else chance.choice((1, 1, 2, 2, 3)),
                    "made": f"At {spot}. {roll(chance.choice(('Troubles', 'Strange')) if kind != 'openings' else 'Strange', *[chance.choice(('Things', 'People'))] * chance.randint(0, 1))}{_page(key)}. One of the things that may be wrong: {roll('Turns')}"}

        return Kind(ERRAND.format(where=where.format(**said)), set(), list(crew["jobs"].values()) if crew else list(book.errands("town" if kind == "town" else key, "jobs" if kind == "town" else kind).values()),
                    lambda one: f"## {one['title']}\n{one['about']}\n{_dashed(one['wrongs'])}", rolls,
                    lambda rolled, head, rows, ways: {"title": head.rstrip("."), **{part: rolled[part] for part in ("place", "hours", "danger")}, "who": "", "about": " ".join(rows), "wrongs": ways}
                    if rows and len(ways) == 3 and "{" not in " ".join((head, *rows, *ways)) else None)

    def event(stage: dict) -> Kind:
        lot = trial.events(key)[stage.get("lot", stage["place"])]
        return Kind(TRIAL.format(is_=land["trial"]["is"], **said, **{part: stage[part] for part in ("place", "about", "work")}) + (OWN if any(mark == "+" for mark, _ in lot) else ""), {"name"}, lot,
                    lambda one: f"## {'OWN PAST: ' * (one[0] == '+')}{one[1]}",
                    lambda: (own := any(mark == "+" for mark, _ in lot) and chance.random() < 1 / 3) and {"mark": "+", "made": f"OWN PAST: {roll('Troubles')}"} or {"mark": "-", "made": roll(*chance.sample(("Troubles", "Strange", "People", "Things", "Turns"), 2))},
                    lambda rolled, head, rows, ways: [rolled["mark"], text] if _holds(text := head.removeprefix("OWN PAST:").strip(), {"name"}) else None)

    def room(stage: dict) -> Kind:
        """A whole place of the trial, with what happens in it."""
        own = lambda spot: {"place": spot["place"], "about": spot["about"], "work": spot["work"], "lot": trial.events(key)[spot["place"]]}
        events = lambda lot: sorted(lot, key=lambda one: one[0] == "+")

        def reads(rolled: dict, head: str, rows: list[str], ways: list[str]) -> dict | None:
            lot = [["+" if way.startswith("OWN PAST:") else "-", way.removeprefix("OWN PAST:").strip()] for way in ways]
            if len(rows) != 2 or len(lot) != 3 or not _holds(" ".join((head, *rows)), set()) or not _holds(" ".join(text for _, text in lot), {"name"}):
                return None
            return {"place": head, "about": rows[0], "work": rows[1], "lot": lot}

        return Kind(PART.format(is_=land["trial"]["is"], **said, hour=stage["hour"], **{part: stages[0][part] for part in ("place", "about")}), {"name"}, [own(stage)],
                    lambda one: "\n".join((f"## {one['place']}", one["about"], one["work"], _dashed([f"{'OWN PAST: ' * (mark == '+')}{text}" for mark, text in (*events(one["lot"])[:2], events(one["lot"])[-1])]))),
                    lambda: {"made": f"{roll('Places')}. What comes to light there: {roll('Trials')}. Somebody whom one meets there: {roll('People')}"}, reads, [own(spot) for spot in stages if "changes" in spot])

    def goes_along() -> Kind:
        along = land["trial"]["along"]
        lot = trial.events(key)[along["lot"]]
        people = "man}" in lot[0][1]
        return Kind(ALONG.format(is_=land["trial"]["is"], sect=land["sect"], along=along["is"]) + " Write {man} or {woman} for who they are, in curly brackets, and nothing else for a name." * people, set(), lot, lambda one: f"## {one[1]}",
                    lambda: {"made": roll(*(("People", "Quirks") if people else ("Turns", "Motives") if "question" in along["is"] else ("Quirks", "Strange")))},
                    lambda rolled, head, rows, ways: ["-", head] if _holds(head, set(), {"name", "man", "woman"}) and ("man}" in head) == people else None)

    def place() -> Kind:
        def rolls() -> dict:
            level, lean = atlas.deep(), chance.choice("fm")
            called = mortal.called(land, chance, lean)["name"]
            return {"level": level, "made": f"{DEEP[(level - 1) // 5]}. {roll('Strange', 'Things')}. It is kept by {called}, {'she' if lean == 'f' else 'he'}, {roll('Motives')}. One of the things that may be wrong: {roll('Turns')}"}

        def reads(rolled: dict, head: str, rows: list[str], ways: list[str]) -> dict | None:
            if len(rows) < 4 or len(ways) != 3 or rows[1].count(" | ") != 2 or not rows[-1].startswith("Left there: to ") or "{" in " ".join((*rows, *ways)):
                return None
            return {"title": head, "level": rolled["level"], "by": rows[0], "keeper": rows[1], "about": " ".join(rows[2:-1]), "lines": ways, "teaches": rows[-1].removeprefix("Left there: ").rstrip(".")}

        return Kind(HIDDEN, set(), list(atlas.read(key, "hidden").values()), lambda one: f"## {one['title']}\n{one['by']}\n{one['keeper']}\n{one['about']}\n{_dashed(one['lines'])}\nLeft there: {one['teaches']}", rolls, reads)

    def riddle() -> Kind:
        def rolls() -> dict:
            ways, reasons, who, (a, b, c) = (chance.sample(some, many) for some, many in ((mortal.tables()["Means"], 2), (mortal.tables()["Motives"], 2), ([one for one in mortal.tables()["People"] if not SEX.search(one)], 3), (mortal.tables()["Traits"], 3)))
            lines = [" | ".join((f"{{{name}}}", *what)) for name, *what in (("did", who[0], a, b), ("second", who[1], a, c), ("third", who[2], b, c))]
            return {"made": f"The crime: {roll('Crimes')}. The way: {ways[0]}, or {ways[1]}. The reason: {reasons[0]}, or {reasons[1]}. So its lines begin:\n" + "\n".join((*(line + " |" for line in lines), "- how |", f"- {a} |", f"- {b} |", "- why |"))}

        def reads(*what) -> dict | None:
            """A trace that is told like one in the books, but is of something else, would lead to nobody."""
            one = _mystery(*what)
            return None if one and any(_runs(text) & _runs(old) for of, _, text in one["clues"][1:3] for known in books for its, _, old in known["clues"] if its != of) else one

        books = [_mystery({}, *block) for block in _blocks((book.REGIONS / "everywhere_mysteries.md").read_text(encoding="utf-8"))]
        return Kind(MYSTERY, {"did", "second", "third"}, books,
                    lambda one: "\n".join([f"## {one['title']}", one["truth"], one["about"], *(" | ".join((f"{{{name}}}", *what)) for name, what in one["who"].items()), _dashed([" | ".join(clue) for clue in one["clues"]]), f"If nobody finds out: {one['end']}"]),
                    rolls, reads)

    def plot() -> Kind:
        books = powers.plots("everywhere", land["tribe"]) + powers.plots(key, land["tribe"])

        def rolls() -> dict:
            size, effect = chance.choice([(one["size"], one["effect"]) for one in books])
            return {"size": size, "effect": effect, "made": f"{size} | {effect}\nHow it is done: {roll('Schemes')}, or: {roll('Schemes')}. What is behind it: {roll('Motives')}{_page(key)}"}

        def reads(rolled: dict, head: str, rows: list[str], ways: list[str]) -> dict | None:
            one = powers.scheme(head, rows[:1] and [f"{rolled['size']} | {rolled['effect']}", *rows[1:]], ways)
            return one if one and _holds(" ".join((one["truth"], *(text for clue in one["clues"] for text in clue))), {"one", "other", "town"}, {"home", "under"}) and _holds(" ".join((head, *ways)), set(), {"town"}) and _holds(" ".join((one["done"], one["failed"], one["since"])), set(), {"one", "other", "town", "home"}) else None

        return Kind(PLOT.replace("{tribe}", land["tribe"]), {"one", "other", "town"}, books, lambda one: "\n".join((f"## {one['title']}", f"{one['size']} | {one['effect']}", one["truth"], _dashed(one["signs"]), *(f"> {' | '.join(clue)}" for clue in one["clues"]), f"Done: {one['done']}", f"Failed: {one['failed']}", f"Since: {one['since']}")), rolls, reads)

    def battle() -> Kind:
        def rolls() -> dict:
            place, ours = chance.choice([name for name in about if name not in (land["start"], land["sect"])]), chance.randint(9, 15) * 5
            theirs = ours + chance.randint(0, 4) * 5
            return {"place": place, "hour": chance.randint(4, 23), "strong": [ours, theirs], "made": f"At {place}: {about[place]} It is they who come, {theirs} of them: {roll('Hosts')}. What may be behind it: {roll('Turns')}, or: {roll('Motives')}"}

        def reads(rolled: dict, head: str, rows: list[str], ways: list[str]) -> dict | None:
            if len(rows) != 5 or len(ways) != 3 or rows[0].count(" | ") != 1 or [rows[at].split(" ")[0] for at in (1, 3, 4)] != ["Before:", "Held:", "Lost:"] or "{" in " ".join((head, *rows, *ways)):
                return None
            kind, leads = rows[0].rstrip(".").split(" | ")
            before, held, lost = (rows[at].partition(": ")[2] for at in (1, 3, 4))
            return {"event": head, **{part: rolled[part] for part in ("place", "hour", "strong")}, "kind": kind, "leads": leads, "about": rows[2], "whys": ways, "before": before, "ends": [lost, held]}

        return Kind(WAR.format(**said), set(), war.wars(key), lambda one: "\n".join((f"## {one['event']}", f"{one['kind']} | {one['leads']}", f"Before: {one['before']}", one["about"], _dashed(one["whys"]), f"Held: {one['ends'][1]}", f"Lost: {one['ends'][0]}")), rolls, reads)

    stages = land["trial"]["stages"]
    for stage in (spot for spot in stages if "changes" in spot):
        out[f"place at {stage['hour']}"] = room(stage)
    for stage in (spot for spot in stages if "changes" not in spot):
        out[f"trial {stage.get('lot', stage['place'])}"] = event(stage)
    if "along" in land["trial"]:
        out[f"trial {land['trial']['along']['lot']}"] = goes_along()
    for part, (where, who) in MATTERS.items():
        if (part in book.OWN or "/" not in key) and any(row[0] == part for row in book.matters(key)) and (part != "In a stone" or "stones" in land):
            out[part] = matter(part, where, who)
    if "/" in key:
        return out | {"duties": errand("duties", ERRANDS["duties"])}
    out |= {"mystery": riddle(), "plot": plot(), "war": battle()}
    for kind, where in ERRANDS.items():
        out[kind] = errand(kind, where)
    for title, crew in bands.every(key).items():
        out[title] = errand(title, CREW.format(**crew), crew)
    return out | {"hidden": place()}


def name(one) -> str:
    return one.get("title") or one.get("event") or one["place"] if isinstance(one, dict) else one[1][:NAME]


class Shelf:
    def __init__(self, folder: Path):
        self.file = folder / "fresh.json"

    def _read(self) -> dict:
        return json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {"waiting": {}, "told": []}

    def _keep(self, now: dict) -> None:
        self.file.write_text(json.dumps(now, ensure_ascii=False), encoding="utf-8")

    def take(self, key: str, kind: str, fits=lambda one: True):
        """One that has not happened in any world and that ``fits``, as often out of the books as new. The last of the books are kept for when nothing new is there, and after that they begin again."""
        key = key if kind in kinds(key) else key.partition("/")[0]
        with LOCK:
            now, books = self._read(), kinds(key)[kind].books
            waiting, left = ([one for one in some if fits(one)] for some in (now["waiting"].get(f"{key} {kind}", []), [one for one in books if name(one) not in now["told"]]))
            if waiting and (len(left) < len(waiting) or mortal.chance.random() < 1 / 2):
                now["waiting"][f"{key} {kind}"].remove(one := waiting[0])
            else:
                one = mortal.chance.choice(left or [one for one in books if fits(one)])
            now["told"].append(name(one))
            self._keep(now)
        return one

    def unheard(self, lines: list[str]) -> str:
        """One of these lines that has not come up in any world, or nothing."""
        with LOCK:
            now = self._read()
            if left := [one for one in lines if one not in now["told"]]:
                now["told"].append(one := mortal.chance.choice(left))
                self._keep(now)
                return one
        return ""

    def lacks(self, key: str, crews=()) -> list[str]:
        """The kinds of which this land needs new ones."""
        waiting = self._read()["waiting"]
        skip = bands.every(key).keys() - set(crews) if "/" not in key else set()
        return [kind for kind in kinds(key) if kind not in skip and len(waiting.get(f"{key} {kind}", ())) < LOW]

    def write(self, key: str, kind: str, ask) -> None:
        """Have some more of them written. ``ask`` gets what the writer is and what is asked for, and returns the answer."""
        new, land = list(made(key, kind, ask)), f"{key} {kind}"
        with LOCK:
            now = self._read()
            now["waiting"][land] = now["waiting"].get(land, []) + [one for one in new if name(one) not in now["told"]]
            self._keep(now)


def made(key: str, kind: str, ask) -> Iterator:
    this, land = kinds(key)[kind], mortal.region(key)
    rolled = [this.rolls() for _ in range(MANY)]
    whole = [text for one in this.form or this.books if this.marks <= set(re.findall(r"\{(.*?)\}", text := this.shows(one)))]  # what the examples leave out, the writer leaves out
    shown = "\n\n".join(mortal.chance.sample(whole, min(3, len(whole))))
    answer = ask(WRITER.format(name=land["name"], primer="\n".join(land["primer"][:4 + ("/" in key)])), ASK.format(what=this.ask, shown=shown, many=MANY, marks=this.marks and f"\n\nIn each of the {MANY} stands, letter for letter and with its brackets: {' and '.join('{' + mark + '}' for mark in sorted(this.marks))}. The game puts the names there." or "", rolled="\n".join(f"{number}. {one['made']}" for number, one in enumerate(rolled, 1))))
    for one, block in zip(rolled, _blocks(answer)):
        if new := this.reads(one, *block):
            yield new
