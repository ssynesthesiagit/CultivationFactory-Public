"""One turn at the table: remember, roll, ask the game master, save.

The model has three jobs a turn, one at a time. It writes a short passage, then, while the player reads, four things to do next
and one record line for each thing in the passage that is new or changed. Those record lines are the only way anything enters the world, and the next turn's prompt is built from the world, so
nothing depends on the model's memory. Most of that prompt is known before the player acts (``page``), and a local model reads it ahead.
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
from functools import cached_property, lru_cache
from itertools import groupby
import json
import random
import re

from . import dead, ages, arts, atlas, bands, beasts, bets, book, calling, cargo, caves, cities, cores, country, courses, creeds, crossing, danger, dao, days, delves, doors, eyes, families, feasts, fight, folds, forbidden, forming, games, great, groves, halls, heaven, heights, herbs, inns, insight, journal, jungle, lanes, libraries, lives, manuals, meets, mind, mortal, mysteries, nearby, pace, papers, peoples, powers, purse, roads, roots, sagas, scars, sect, signs, souls, spirits, springs, standing, stones, tales, tangles, tongues, treasures, vast, veins, views, walkers, walking, walls, webs, writing
from .world import COUNT, DAY, DEEP, GONE, HOUR, World, clock_label, named, plain, recaps, tale, without

SPEECH = """- In the world of cultivation one hears at once who stands above whom. Juniors bow, give way and call themselves "this junior"; seniors are Senior, Elder or Fellow Daoist, or go by the name of their house. They talk of face, of debts of kindness and of blood, of roots, bottlenecks, fortune and years of life, the way farmers talk of weather. The politest sentence can be a threat, and whoever is strong does not have to shout.
- How much of this somebody uses shows who they are, and every land has its own way of it. An elder at a gate speaks in the old forms, a rogue makes fun of them, a village child knows none of them. An arrogant heir is one particular person whom one meets now and then and remembers. No set phrase comes twice from different mouths."""

RULES = """You tell Tianxia, a cultivation world. The player alone decides what their character says, does, wants and thinks. Begin with the result of their move. Carry it through, then stop before the next decision. A question deserves an answer, a journey its arrival. Let time pass with what they do.

HOW TO WRITE
- Write in the second person, present tense. Use everyday words, full sentences and short paragraphs. A speaker gets a new paragraph. Let at most two people speak.
- Give the reader a place to stand. Show what is close enough to use, what gets in the way and how things work. When a person, custom or power is new, show what it means here. What the character knows by trade, training or upbringing, tell them plainly.
- Keep to one thing. Whatever the game brings into a passage, drawn by lot or rolled, is yours to make sense of. Let it grow out of what the character has done, heard or met before, and say that link outright. What was drawn or rolled still holds. Let people remember a debt or a slight. Let a choice change what happens next. When someone uses power, show what it does to an ordinary thing.
- Other people's troubles stay at the edge unless the player takes them up. Leave room to practise or explore alone.
""" + SPEECH + """
- Leave the outcome of the next choice open. Give no advice, menu, list or closing question to the player. Avoid stock phrases, riddles and comparisons.

WHAT IS TRUE
The RECORDS settle the past, possessions and powers. Use known people and places first. A mortal has no qi. A cultivator can do only what their arts allow. Keep secrets until discovered. Other players own their actions and speech. Nobody knows what another player was told.
Power can be cruel. Officials take bribes. Kindness can cost something. Show danger before it counts. Never invent a rescue. The game settles rolls, injury and death. Honor the result without naming the rules. Death lasts. Keep intimacy and speech nonsexual."""

PLAINLY = " Finish this move. Stop before the next choice."

OPENS = """Open in three short paragraphs, about 160 words (145 to 190). {name} is "you". The player knows their slip. Begin with {first} at {place}. Show something within reach worth trying alone. Make one thing they want here tangible and show what stands in the way. Use at most two names for people. Give the reason for anything unusual in the same breath. No errand or interruption. Another person's trouble stays at the edge in one sentence.
"""
EVENING = """ The time is yours. End on something you could try, hear or explore, before you act or speak."""

ARRIVE = OPENS + """This is where candidates stay. At the next {bell} a bell will ring for the trial at the {gate}: {trial}. Explain the test in plain words and say what passing it wins, a place in the {sect}. Show someone doing one thing you could learn there. Show a way to study the course before the bell. The trial only begins when the player chooses to take it.""" + EVENING
SCHOOL = OPENS + """This is the first lesson. {name} already has a place here. There is no trial. The teacher, {host}, shows how a skill can grow into a power. A Way is what a pupil learns to do with that power. Give a short, visible example of each of these two possibilities: {two}
Four answers will help the pupil find a Way that suits them. Leave them free to talk or try things first. End with the teacher's first question, word for word: "{question}" """
SEEKS = OPENS + """{name} wants power without having to obey a {order}. This is why: {against} Show what this power does: {power}. Learning it on your own is forbidden. Here is what {name} has heard: {text} Give just the first lead in plain words, who might help and where. It is up to the player whether to follow it.""" + EVENING
WANDERS = OPENS + """{name} already has a little power and belongs to no {order}. Months ago they got it this way: {text} Give the cause and one effect they can see or feel now. Leave out the names from that day.
Only the player decides what {name} has done with it. They might be someone who {one}, or someone who {other}. A Way is what they can learn to do with their power. Four answers will help them choose one in their own time. End with the first question for the player, word for word: "{question}" """
FIRST = ("a sound", "a smell", "a pair of busy hands", "a small movement", "the weather", "a voice nearby", "something underfoot")
JOINS = """Somebody new comes into the story: {name}, who is "you". Neither {name} nor their player has seen or heard anything of what was told to the others. Write two paragraphs, 145 to 190 words together, and call {name} "you" in both from the first word to the last.
First, in a few sentences, who they are, what they left and why they came to the {sect}. It begins like this: {me}
Then, in a few sentences, how {name} comes into {place} just now: what kind of place it is, and who is there. {text}"""
MOMENT = """Show this in 40 to 70 words from where {name} stands: {text}. Explain who is there and why. Stop before {name} acts."""

PLAYER = """Write distinct first-person goals, 6 to 18 words each. Each move should be worth spending a turn on. One may continue what just happened. Use people still here and names I have read. Keep what I already know and have finished in mind. Use the requested capital word, then | then I and the move."""

AWAKES = """This is {name}'s waking. Show the moment the power opens, what they now sense and what they can do with it. {teller}
The player can read the details beside the story. Use only what matters here:
{powers}
Let the new power move something within reach. {then} End in quiet, without an errand. 130 to 180 words."""
TOLD_BY = """{host} shows {name} two everyday uses of the power and what each costs."""
TOLD_ALONE = """Alone, {name} discovers two everyday uses of the power and what each costs."""

LOOSE = """Record the things the passage actually shows that the player could follow up (PERSON, ITEM or FACT about the place). If something lies behind one, add SECRET | its name | what is really going on, who wants what and why. What you write there is true from now on."""
OWN_TIME = {
    "NEXT": "Finish this commitment, naming the person or place and what I owe: {task}",
    "SOMEBODY": "{company}",
    "WONDER": "Settle an unanswered question or take on a new challenge. Say what I want to find out.",
    "SELF": "Train for a real gain, earn money, or recover strength. Say which.",
    "PLACE": "Go somewhere I can name to do a particular job{home}.",
}

OFFER = """Offer a different goal on each line. A whole undertaking, never a step or gesture. Only one may continue settled business.
{four}
Use 6 to 18 words. Say what I want to achieve. Stay within {purse}."""

SINCE = """What stands before the line with ◇ is over and out of reach. All four are about what is before the character now:
{text}"""

RECORDS = """The passage is told and the player is reading it. Add nothing to it. Now write down what in that passage is new or has changed: one line for each thing, each beginning with one of the capital words below. Whatever is not recorded never happened; what the RECORDS already say needs no new line. Record only what the passage itself shows, and never guess at losses. Use the names in the RECORDS.
TIME | elapsed time including travel and waiting. If the passage ends at a stated time, use until and that time, e.g. until dusk. Otherwise give minutes or hours (always first)
GO | where the player actually arrived, using the name in HERE AND NEARBY even for part of it, or a new name for ordinary scenery | what a visitor sees there | town or place it lies in (never a place merely mentioned or pointed out)
ADMIT | library name from HERE AND NEARBY (only when the acting character is actually given permission to read there, never for an offer, a request, or leave already held)
PERSON | name, or what the passage calls them, such as the lame ferryman | who they are (their trade, or their rank if the passage shows that they cultivate), age, look, manner | what they want or hide | here, or where they are (everyone new who has a name or matters, also those only spoken of)
NAME | what they were called in the RECORDS | their real name (when someone's name comes out)
LEAVES | name | where they went
ITEM | name as already given if it exists | what it is and what it is for | who has it now: a name, or here (a thing they can take with them, including a boat, never a wound; what is only offered still belongs to whoever offers it)
GONE | person, beast or item | what became of it: dead, destroyed, used up (what only changed hands is an ITEM line)
FACT | name of a person, place or item | something learned that will still be true next month; what somebody only claims stays theirs: Li says that the well is dry (no gestures, no moods, nothing that is known to you alone)
SECRET | name | something only you know
FEELS | person | +1 | why (for everyone to whom the character acting has done good or harm in this passage; + or - 1: a kindness or a slight, 2: real help or real harm, 3: what they will not forget as long as they live, such as a life saved, a friend sold)
PROMISE | who gives it to whom, such as Mei to Old Shen | what that giver will do and where, using the real names | when: today dusk, tomorrow noon, in 3 days, no day named (only if a player is party to it. For a trade record each outstanding half against its giver. TWO PROMISE lines if both still owe something)
DONE | words of the promise | kept or broken
HEAL | who | what was done for the wound: a salve, a bandage, a doctor's needle (only for a wound that gets better, once between two nights; a fresh one needs no line, the game has counted it)
REST | short or long (only if the player actually took a rest or slept, never for arriving at a bed or seeing others sleep)
EVENT | one sentence with names: a deed people would talk about | how far word of it will travel: town, region, world, or unseen if nobody saw
HEARD | the number of the news someone mentioned"""

LOOK = """{name} looks around. In 40 to 70 words say where you stand, what you can see or use and what you can tell from experience. Time stands still. No new event, advice or hidden knowledge."""

LOOKS = re.compile(r"(i |let me )?(take|have)?( a)?( good| long| quick| close| careful| proper)* ?look (around|about)( me| here)?|where am i|what (do|can) i (see|know)( here)?|what do i make of (this|it|all this)|(i )?think (it|this) over|take stock", re.I)
ASIDE = """That is said to you, outside the story. Answer it in one to three sentences, as a fair game master talks to a friend at the table. The RECORDS say how things stand now, and the purse holds {purse}: read the answer off them, say whose word it is where it is only somebody's word, and give the answer alone, without sums and without how you found it. If something in it is wrong, tell them how it is. If they have caught a real mistake of yours, begin with "You're right", own it in that one sentence, and put it right with the one record line that does it:
COIN | character | +2 CC | charged twice
ITEM | name | what it is | who has it
GONE | person, beast or item | what became of it
HEAL | who | how
FACT | name | what is true
DONE | words of the promise | kept or broken"""
TODAY = """Somebody comes back to their story after a break, or has followed it with half an eye, and wants to know where they are and what they did. You get how things stand now and what they have read, oldest first, under the time it happened. Tell it to them as "you", for somebody who remembers none of it. Answer in these lines and nothing else:
NOW | where they are and with whom, what they are trying to do there, for whom and why, in two short sentences
DID | the time above it | one thing they did or that befell them, and what came of it
OPEN | one thing that they still have to do, answer or pay, or that somebody owes them
Write one NOW, three to seven DID in the order it happened, and up to three OPEN. The latest things matter most, so most of the DID are about them. Put small things together and leave out what led nowhere.
It is read at a glance: plain words, one short sentence to a line, twenty words at most. The reader has forgotten every name and every thing: say in a few words who or what it is when it first comes up, and what a duty is about. Tell only what the lines tell: no advice, no guess at what lies behind it, and what somebody only claimed stays their claim."""
TODAY_SHAPE = 'root ::= "NOW | " line ("DID | " line)+ ("OPEN | " line)*\nline ::= [^\\n]+ "\\n"'
RECAP = """Write down what a game master must remember from these lines, in at most 90 words of plain past-tense sentences: who did what, what was said or agreed, what is still open. What somebody only claimed stays their claim. Use the names. No commentary."""

COLUMNS = {line.split()[0]: line.count("|") for line in RECORDS.splitlines() if re.match(r"[A-Z]+ \|", line)} | {"KNOT": 3, "KIN": 3, "FED": 1, "LANE": 3, "COIN": 3, "LEFT": 1, "FIGHT": 2, "LIGHT": 1, "BREACH": 2, "MARKET": 1, "HELPED": 2, "PEER": 1, "TANGLE": 2, "SAGA": 1}
OFFERS = (*OWN_TIME, *dao.WAYS, "AWAY", *calling.KINDS)
RECORD = re.compile(rf"^[\s*`>-]*({'|'.join([*COLUMNS, *OFFERS])})\s*\|(.*)$")
HOURS = {"first light": 4, "dawn": 5, "sunrise": 5, "morning": 7, "noon": 12, "midday": 12, "afternoon": 14, "dusk": 18, "evening": 18, "nightfall": 20, "dark": 20, "bedtime": 21, "midnight": 24}
SOME = {"half an": .5, "half a": .5, "quarter of an": .25, "few": 3, "some": 3, "several": 5, "couple of": 2, "another": 1} | COUNT
LATER = {"second": 1, "third": 2, "fourth": 3, "fifth": 4}  # the first is the one that comes next

# Shapes a local model cannot write outside of. The others go by the words alone.
PROSE = """prose ::= part ("\\n\\n" part)*
part ::= ("\\"" [A-Z] [a-z' ] | first) run ([.!?]+ (["]? " " ("\\"" | next) | [^ ".!?|—*\\n]) run)* [.!?]* ["]?
run ::= [^.!?|—*\\n]*
first ::= [A-MP-Z] [a-z' ] | "N" [a-np-z] | "O" [a-jl-z' ]
next ::= [^ "N|—*\\n] | "N" [a-np-z]
cell ::= [^|\\n]+
"""  # a paragraph starts like a sentence, never like a record or with "Okay"; outside of speech no sentence starts with "Not" or "No" (nor "Now": the model writes such a word in pieces)
TOLD = PROSE + "root ::= prose"
ONE = """\none ::= [A-Z] text+ ([.!?] | speech) | speech (" " [a-z] text+ ([.!?] | speech))?\ntext ::= [^".!?|—*\\n] | speech\nspeech ::= "\\"" [^"|—*\\n]+ "\\""\n"""  # a sentence; whatever is said in one go counts as one, and its quotation marks close
ARRIVED = """root ::= one (gap one){4,14} "\\n\\n" {me} (gap one){6,24}
gap ::= " " | "\\n\\n\"""" + ONE
JOINED = """root ::= {me} " " one (" " one)? "\\n\\n" one " {there}" text+ [.!?] (" " one){0,2}""" + ONE  # who comes in, and whom they see there, both by name
ME = "You are {name}, {age}, from {home}."  # stands in the shape word for word: left to the model, home and family now and then ran into each other


def day(told: str) -> dict:
    """What the game master has made of somebody's day, for the page."""
    rows = re.findall(r"^\W*(NOW|DID|OPEN) *\| *(.+)$", told, re.M)
    return {"now": " ".join(text for key, text in rows if key == "NOW"), "did": [[at.strip().removeprefix("Today, ").capitalize(), did.strip()] for key, text in rows if key == "DID" for at, _, did in [text.partition("|")]], "open": [text for key, text in rows if key == "OPEN"]}


def sentences(low: int, high: int) -> str:
    """Give the passage room for whole sentences, with paragraph breaks where people speak."""
    return f'root ::= one (gap one){{{low - 1},{high - 1}}}\ngap ::= " " | "\\n\\n"' + ONE


BRIEF, HAPPENS, OPENING = sentences(2, 4), sentences(4, 6), sentences(8, 8)
CALLED = re.compile(r"\b(young( master| miss)?|(junior |senior )?(brother|sister)|disciple)\b")  # what others put before a player's name
DISCOVERY = """As storyteller, settle a hidden consequence of the deed. Which condition has actually been met, if any? A search must reach the right spot. A glance, a plan or a question is not enough. Answer the code alone or NONE."""


def discovery(scene, words, ask):
    """Only the teller knows what a deed in the ordinary world might uncover."""
    cases = {}
    if find := tales.spot(scene):
        cases["FIND"] = "They search this spot: " + find["spot"]
    if road := folds._before(scene):
        cases["OPEN"] = "They have done this: " + road["entry"]
    if cases:
        question = "\n".join(f"{code}: {rule}" for code, rule in cases.items())
        outcome = ask(DISCOVERY, f"{question}\nDeed: {words}\nAnswer:", 'root ::= "NONE"' + "".join(f' | "{code}"' for code in cases))
        if outcome == "FIND":
            return tales.found(scene, find), None
        if outcome == "OPEN":
            with scene.world.saving():
                folds._opens(scene, road)
            return "", ("errand", road["title"])
    return "", None


PLEDGE = re.compile(r"\b(promis\w*|swear|sworn|vow\w*|oath|(?:my|your) word|owes?|i'll (?:pay|bring|be back|have|return)|by (?:dawn|noon|dusk|tonight|tomorrow))\b", re.I)
MONEY = re.compile(r"\b(coins?|coppers?|silver|taels?|cash|purse|money|CC|ST|GT|pay|pays|paid|payments?|prices?|wages?|fees?|tolls?|buys?|bought|sells?|sold|brib\w*|bets?|merit)\b", re.I)
KINDS = {"CC": r"\b(CC|coins?|coppers?|cash)\b", "ST": r"\b(ST|silver|taels?)\b", "GT": r"\b(GT|gold)\b", "merit": r"\bmerit\b"}  # by which words one knows a coin
COINS = re.compile("|".join(KINDS.values()), re.I)
MERE = re.compile(rf"((some|few|handful|of|the|{'|'.join(COUNT)}|\d+|coins?|coppers?|cash|silver|gold|taels?|CC|ST|GT)\b\W*)+", re.I)  # money, which is no thing to carry
PURSE = "In the purse: {purse}\nHeard before: {heard}\nBefore: {before}\nPassage: {passage}\nAlready written down: {done}\nAnswer:"
PAID = """You read a passage of a story that is told to "you" and keep the purse of "you": which coins has the passage taken out of it or put into it? Say in a few words what for, and then how many: - for what went out, + for what came in. It is 0 as long as a price is only named, offered or owed, when they are other people's coins, and when it is written down already.

""" + "\n\n".join(PURSE.format(purse=purse, heard=heard, before=before, passage=passage, done=done) + " " + answer for purse, heard, before, passage, done, answer in (
    ("6 CC", "nothing", "I ask what the straw hat is", "\"One copper,\" says the hat seller, and goes on plaiting. \"Two with a ribbon. For you, three.\"", "nothing", "nothing as a price was only named | 0"),
    ("6 CC", "\"One copper,\" says the hat seller, and goes on plaiting. \"Two with a ribbon. For you, three.\"", "I take the plain one", "She bites off the last straw without looking and holds out her other hand until the copper is in it. The hat smells of smoke.", "nothing", "paid for a straw hat | -1 CC"),
    ("5 CC", "nothing", "I put it on", "The hat seller holds your copper to the light, and drops it into a jar with a dead wasp in it. \"You look like somebody who has been counted out,\" she says.", "−1 CC for a straw hat", "nothing as this is written down already | 0"),
    ("4 CC", "nothing", "I carry sacks until noon and ask for my wages", "The foreman lays five copper on the plank in front of you, one beside the other, and keeps his thumb on the last until you look at him. \"Tomorrow there's more,\" he says.", "nothing", "got for a morning of carrying sacks | +5 CC"),
    ("9 CC", "nothing", "I slide three copper over to the clerk", "The clerk looks at the coins as if they had crawled there. With the end of his brush he pushes all three back to you. \"The list is closed,\" he says.", "nothing", "nothing as the clerk gave them back | 0"),
    ("1 ST 5 CC", "nothing", "I pay the ferryman", "He takes your silver, goes through his sleeves for a long time, and gives you seven copper and a dried plum. The rope is already off the post.", "nothing", "paid for the ferry | -1 ST +7 CC"),
    ("8 CC", "nothing", "I give the boy four copper for the song about the bride", "He sings half of it and stops. \"The rest is sad,\" he says, and puts one of the coins back into your hand.", "nothing", "paid for half a song | -4 CC +1 CC"),
    ("9 CC", "nothing", "I give the widow three copper for the burial", "She closes her hand over them without looking down. \"He'd have spent it on dice,\" she says, and for the first time that day somebody laughs.", "nothing", "given to a widow | -3 CC"),
    ("1 ST 2 CC", "nothing", "I ask the ferryman about the lights", "\"Lights.\" He spits over the side. \"I count coins, not lights.\" His purse is fat, and he pats it. \"And you still owe me two copper for the plum.\"", "nothing", "nothing as it is only owed | 0"),
    ("1 ST 2 CC", "nothing", "I sell him my lamp", "He shakes the lamp, smells it, and puts four copper into your hand. \"That lamp,\" says the boatman behind you. \"I'd have given you six. Buy me a drink and I'll tell nobody.\"", "nothing", "got for the lamp | +4 CC"),
    ("1 ST 2 CC", "nothing", "I try to get up", "A knee is in your back. Quick fingers go through your sleeve, and your purse is gone, and the feet that go with it are bare and very fast.", "nothing", "lost to a thief | -1 ST -2 CC"),
    ("2 CC", "\"It has a window, and it is two copper a month.\"", "I say yes to the room", "\"Two copper a month,\" says the old man. He turns a coin over in his fingers and puts it back on his own pile. \"The window sticks.\"", "nothing", "nothing as nobody has paid yet | 0"),
    ("2 CC", "nothing", "I look at the dead man's face", "Somebody has closed his eyes and put a coin on each. The carriers look at you, and then at the coins, and one of them pulls the mat up.", "nothing", "nothing as those are other people's coins | 0")))
CHANGE = '''root ::= "nothing as " what " | 0" | ("paid for " | "given to " | "lost to ") what " | -" coin (" " [+-] coin)? | "got for " what " | +" coin (" " [+-] coin)?
what ::= [^|\\n.,:;?()—]+
coin ::= [1-9] [0-9]? [0-9]? " " (%s)'''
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
new disciple: a sect or a clan has taken them in. Their name was read out, they were given its robe, or they live and work there as one of its own.
loose cultivator: it comes out that they have qi, and they belong to no sect or clan.
mortal: anything else. They only hope for it, or have failed; they work for a sect or a clan or sell to it; somebody else is a disciple; or nothing is said of it.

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
PAGES, MORE = 5, 4  # pages of the world book that go with the scene, and those the player's words add


def split(text: str, *, partly: bool = False) -> tuple[str, list[list[str]]]:
    """The passage, and the record lines as lists of parts."""
    prose, records, below = [], [], False
    lines = text.rpartition("</think>")[2].strip().splitlines()
    for number, line in enumerate(lines):
        if found := RECORD.match(line):
            records.append([found[1], *(part.strip(" *`") for part in found[2].split("|"))])
            below = True
        elif re.match(r"^\s*(={3,}|-{3,}|\*{3,}|RECORDS:?)\s*$", line):
            below = True
        elif not below and not (partly and number == len(lines) - 1 and re.match(r"^[=*A-Z |-]{0,9}$", line)):
            prose.append(line)
    return "\n".join(prose).strip(), records


CELL = """cell ::= ([^|\\n.!?(—] | [.!?]+ [0-9"',;])+ [.!?]*"""  # one sentence and nothing aside, or the model argues with itself in the records


def records(scene: Scene, told: str, settled=()) -> tuple[str, str]:
    """The question for the records of what was just said and told, and the shape of its answer: only what can happen here is
    asked for, news and promises are picked from those there are, and where words like a promise or blows fell, the answer says whether it was one."""
    known = {"HEARD": [str(row["id"]) for row in scene.news()], "DONE": [one["about"].partition(" (by ")[0] for one in scene.promises()]}
    if (planned := scene.actor["data"].get("next")) and planned != nearby.steps(scene.before()[1])[1]:
        known["DONE"].append(planned)
    known["ADMIT"] = [lib["title"] for lib in libraries.nearby(scene) if "library" in told.lower() or lib["title"].lower() in told.lower()]
    law = sect.record(scene)
    left_out = ["FIGHT", "LIGHT", "COIN", "TANGLE", "SAGA", *(key for key in settled if key != "TIME"), *(key for key, names in known.items() if not names), *["BREACH"] * (not law)]
    question = "\n".join([line for line in RECORDS.splitlines() if line.split()[0] not in left_out] + [law] * bool(law))
    for key, rule, applies in (("KNOT", jungle.KNOT, "jungle" in mortal.LANDS and scene.land["key"] in (*jungle.BANKS, "jungle")),
                               ("KIN", jungle.KIN, scene.land["key"] == "jungle"), ("FED", jungle.FED, scene.land["key"] == "jungle" and lanes.here(scene) == jungle.SCAR),
                               ("LANE", lanes.RECORD, lanes.every(scene.land["key"])), ("MARKET", meets.RECORD, "market" in scene.party["data"]), ("HELPED", families.RECORD, not scene.leads and families.here(scene)), ("PEER", heights.PEER, "seems" in scene.actor["data"])):
        if applies:
            question += "\n" + rule
        else:
            left_out.append(key)
    must = {}  # what the answer has to speak of, if only to say that there was none
    if "PROMISE" not in settled and PLEDGE.search(told):
        must["PROMISE"] = "PROMISE. If nobody bound themselves to anything new, write PROMISE | none"
    if fight.BLOWS.search(told) and fight.near(scene):
        must["FIGHT"] = fight.RECORD.format(name=scene.actor["name"])
    if "FIGHT" in must or "match" not in scene.party["data"].get("fight", {"match": ""}):
        must["LIGHT"] = fight.LIGHT
    if district := tangles.record(scene):
        must["TANGLE"] = district
    if questions := sagas.record(scene):
        must["SAGA"] = questions
    question += "".join(f"\nThe {nth} record is {what}" for nth, what in zip(("second", "third", "fourth", "fifth", "sixth"), must.values()))
    if scene.away:
        question += f"\nThe {scene.away} days that went by before this passage are counted already. TIME counts only from there on"
    kinds = {key: f'"{key}"' + ' " | " cell' * count for key, count in COLUMNS.items() if key not in ("TIME", *left_out)}
    kinds["LANE"] = '"LANE | " cell " | " cell " | " ("pilot" | "other" | "escort")'
    if district:
        kinds["TANGLE"] = '"TANGLE | " [0-2] " | " [0-3]'
    if questions:
        kinds["SAGA"] = f'"SAGA | " [0-{len(questions.splitlines()) - 1}]'
    kinds["FIGHT"] = fight.SHAPE
    kinds["LIGHT"] = '"LIGHT | " (' + " | ".join(f'"{light}"' for light in fight.LIGHTS) + ")"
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
record ::= "COIN | " {_names(scene)} " | +" [1-9] [0-9]* " " ("CC" | "ST" | "GT") " | " cell | "ITEM | " cell " | " cell " | " cell | "GONE | " cell " | " cell | "HEAL | " cell " | " cell | "FACT | " cell " | " cell | "DONE | " cell " | " ("kept" | "broken")
{CELL}"""


def _names(scene: Scene) -> str:
    return f'({" | ".join(json.dumps(one["name"], ensure_ascii=False) for one in scene.players)})'


def _hour(text: str) -> int | None:
    """The hour of the day that somebody speaks of."""
    word = re.search(rf"\b({'|'.join(HOURS)})\b", text)
    return HOURS[word[1]] if word else None


def minutes(text: str, now: int) -> int:
    """How long "20 minutes", "half an hour", "two nights" or "until the second afternoon" is, and ten minutes if the words tell no time."""
    low = text.lower()
    if count := re.search(rf"\b(\d+(?:\.\d+)?|{'|'.join(SOME)}) (minute|hour|day|night|week|month)", low):
        span = int(float(SOME.get(count[1], count[1])) * {"minute": 1, "hour": HOUR, "day": DAY, "night": DAY, "week": 7 * DAY, "month": 30 * DAY}[count[2]])
        if count[2] == "day" and span >= DAY and (hour := _hour(low.partition("until ")[2])):
            span += hour * HOUR - now % DAY
        return min(span, 60 * DAY)
    until = low.partition("until ")[2]
    if not (hour := _hour(until)):
        return 10
    wait = (hour * HOUR - now % DAY) % DAY
    if later := next((days for word, days in LATER.items() if word in until), 0):
        return wait + later * DAY
    if "tomorrow" in until:
        return wait + DAY * (now % DAY < hour * HOUR)
    return wait if "next" in until or 0 < wait <= 20 * HOUR else 10  # "until dawn" when that dawn has only just been


def due(text: str, now: int) -> int | None:
    """When "in three days", "tonight" or "dawn" is. None if it is no time at all."""
    low = re.sub("|".join(rf"\b{word}\b" for word in SOME), lambda word: str(SOME[word[0]]), text.lower())
    if re.search(r"\d+ *(minute|hour|day|week)", low):
        return now + minutes(low, now)
    if "month" in low:
        return now + 30 * DAY if "next" in low else (now // DAY // 30 + 1) * 30 * DAY
    later = "tomorrow" in low
    if not (hour := _hour(low) or 20 * (later or "tonight" in low or "today" in low)):
        return None
    at = now - now % DAY + later * DAY + hour * HOUR
    return at if at > now else at + DAY


def ago(minutes_past: int) -> str:
    if minutes_past < 2 * HOUR:
        return "just now"
    return f"{minutes_past // HOUR} hours ago" if minutes_past < DAY else f"{(days := minutes_past // DAY)} day{'s' * (days > 1)} ago"


RULER = "WHO RULES THE {sect}: {name}, {title}. What everybody in the land knows of them: {fame} They come into a passage only if the game brings them, or if somebody has gone to where they are. People talk of them at any time."


WALKS = {"Body Refining": "refine the body", "Qi Cultivation": "cultivate qi", "Spirit Awakening": "have awakened their spirit", "Chakra": "turn the Wheels of Chakra"}


def system(land: dict) -> str:
    *others, last = (f"{share} {WALKS[path]}" for path, share in land["walks"].items())
    walks = f"Of a hundred cultivators here {', '.join(others)} and {last}."
    return "\n\n".join([RULES, f"THE LAND: {land['name']}, {land['native']}", *land["primer"], walks, RULER.format(**land["head"], sect=land["sect"]), "Money: " + land["money"]])


@lru_cache(None)
def _titles(books):
    return [(ref, f" {plain(title)} ") for ref in book.pages() for _, key, title in [ref.split(":", 2)] if key in books]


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
        self.listening, self.speech = world.now, self.land["speech"][0]
        self.lines = self._lines()
        lives.elapsed(self)
        hours = (world.now - self.party["data"].get("last", world.now)) // HOUR
        self.away = hours // 24
        self.elapsed = "" if not hours or self.rank == "climbing" else "An hour has passed." if hours == 1 else f"{hours} hours have passed."
        self.back = world.now // purse.SEASON if self.away and "unrecorded" not in self.party["data"] else 0  # the season they are played again in
        self.began = self.place  # where the passage began that is being written down; it may have gone on to another place
        self.moved: dict[int, dict] | None = None  # treasures that the records of a passage have in other hands, for treasures.passed()
        self.sought: int | None = None  # what the errand of this passage leads to, once it has come up, for treasures.passed()
        self.changed_hands = set()
        self.given: set[int] = set()  # what the game itself has handed over since the passage, which knows nothing of it, for treasures.passed()
        self.fell = self.cause = ""  # whether the character has gone down in this turn, "dying" or "dead", and what has killed them
        self.formed: int | None = None  # in whom a Core has formed in this turn: the passage that tells it knows no more of it than they do
        self.texts: dict[str, dict] = {}  # what the player has asked for that stands in a library, and in which
        self.marks: list[dict] = []  # what the dice have cost, for the player to see once it is told
        self.find: dict | None = None  # what they have come upon in this turn, for tales.keeps()
        self.hunts = False  # whether they go after somebody in this turn whom they mean to fight
        self.stopped = ""  # what the game master is told of the search that has stopped them at a gate in this turn
        self.homes: dict[tuple, set[int]] = {}  # the first town of a land and its house, once they have been looked up by name

    @property
    def land(self) -> dict:
        """The land they are in, as it is for whoever belongs to the house of the one who acts."""
        house, here = self.actor["data"]["sect"], self.party["region"]
        return mortal.region(house if house.partition("/")[0] == here else here)

    @property
    def rank(self) -> str:
        return mortal.rank(self.actor, self.land)

    @property
    def ids(self) -> list[int]:
        return [one["id"] for one in self.players]

    def _lines(self) -> list[dict]:
        """What this player has read since their own last summary."""
        one = self.actor
        rows = self.world.rows(f"SELECT * FROM line WHERE {tale(one)} AND id > (SELECT coalesce(max(upto),0) FROM ({recaps(one)})) ORDER BY id")
        return [read for row in rows if (read := eyes.reads(row, one["id"], one["name"]))]

    @property
    def last(self) -> str:
        """The last passage."""
        return next((line["text"] for line in reversed(self.lines) if line["kind"] == "gm"), "")

    def before(self) -> tuple[str, str]:
        """What led to the last passage: the one before it, and what was said or done then."""
        told = [line for line in self.lines if line["kind"] in ("gm", "you")][:-1]
        did = told.pop()["text"] if told and told[-1]["kind"] == "you" else "nothing"
        return next((line["text"] for line in reversed(told) if line["kind"] == "gm"), ""), did

    def people(self, place: dict | None = None) -> list[dict]:
        return self.world.things("kind='person' AND place=? AND state NOT IN ('dead','gone') ORDER BY id DESC", (place or self.place)["id"])

    def in_view(self, words: str = "") -> list[dict]:
        """People here named on this player's pages since arrival, or in the move itself."""
        read, arrived = [words], False
        for line in reversed(self.lines):
            arrived = arrived or (line["data"] or {}).get("type") == "go"
            if line["kind"] in ("gm", "look", "roll"):
                read.append(line["text"])
                if arrived and line["kind"] == "gm":
                    break
        text = " ".join(read)
        return [one for one in self.people() if named(one["name"], text)]

    def beside(self, who: int) -> Scene:
        """The same scene, with another of the players as the one who acts."""
        seen = copy.copy(self)
        seen.actor = next(one for one in self.players if one["id"] == who)
        seen.lines = seen._lines()
        return seen

    def friend(self) -> dict | None:
        """Whoever is there and stands by the character: somebody who trusts them, or whoever else is played here."""
        return next((one for one in self.living if one["id"] != self.actor["id"]), None) or max((one for one in self.people() if self.world.bond(one["id"], self.actor["id"]) >= 2), key=lambda one: self.world.bond(one["id"], self.actor["id"]), default=None)

    @property
    def leads(self) -> dict | None:
        """Whoever has taken on the errand that the party is out on. It takes everybody along."""
        return next((one for one in (self.actor, *self.players) if "errand" in one["data"]), None)

    @contextmanager
    def led(self):
        """What belongs to the errand itself, its pay, its place and its end, is settled as if the turn were the one's who has taken it on."""
        one, self.actor = self.actor, self.leads or self.actor
        try:
            yield self.actor
        finally:
            self.actor = one

    @property
    def far(self) -> int:
        """The level of the far place that they have gone to, if they have."""
        return self.leads["data"]["errand"].get("level", 0) if self.leads else 0

    def hands(self) -> list[dict]:
        """Whoever a thing in a passage can be with, and the places where it can lie."""
        return [self.place, *self.living, *self.people(), *([self.began, *self.people(self.began)] if self.began["id"] != self.place["id"] else [])]

    def elsewhere(self, text: str) -> list[dict]:
        """Whoever a text speaks of, and who is not here by the records. A part of a name is enough for somebody they have met or heard of, and it means whoever is here or has the full name in the text, before anybody else who shares it."""
        there = [one for one in self.world.things("kind='person' AND state='' AND region=? AND place IS NOT ?", self.party["region"], self.place["id"]) if one["name"][0].isupper() and named(one["name"], text)]
        full = [one for one in there if plain(one["name"]) in plain(text)]
        met = {row["thing"] for row in self.world.rows("SELECT thing FROM knows WHERE who=?", self.actor["id"])}
        rest, heard = without([*self.living, *self.people(), *full], text), self.story()
        return [one for one in there if one in full or named(one["name"], rest) and (one["id"] in met or one["name"] in heard)]

    def learns(self, thing: int) -> None:
        """This character saw it on their page."""
        self.world.learns([self.actor["id"]], thing)

    def items(self, holder: int) -> list[dict]:
        return self.world.things("kind='item' AND holder=? AND state='' ORDER BY id", holder)

    def promises(self) -> list[dict]:
        """What is open between them and the people of this land."""
        return self.world.things("kind='promise' AND state='' AND region=? AND holder=? ORDER BY id", self.party["region"], self.actor["id"])

    def offered(self) -> dict:
        """The choices that the one who acts had under the last passage."""
        return next((line["data"] for line in reversed(self.lines) if line["kind"] == "gm" and "ways" in (line["data"] or {})), {})

    def said(self, line: dict) -> str:
        if line["kind"] in ("gm", "look"):
            return line["text"]
        if line["kind"] in ("roll", "mark", "note"):
            return f"({line['text']})"
        return f"> {self.world.thing(line['who'])['name']}: {line['text']}"

    def story(self) -> str:
        """Everything said so far, as the player has read it whose character acts: summaries of the old, the recent word for word."""
        old = self.world.rows(f"SELECT text FROM ({recaps(self.actor)} ORDER BY id DESC LIMIT 8) ORDER BY id")
        parts = ["EARLIER", *(row["text"] for row in old)] if old else []
        recent = [self.said(line) for line in self.lines if line["kind"] not in ("ask", "aside")]
        return "\n\n".join([*parts, "THE STORY SO FAR", *(recent or ["(This is the opening.)"])])

    def today(self) -> str:
        """How things stand for this player and what they have read since the day began. A day that is still young takes in what came before it."""
        one, now, on = self.actor, self.world.now, self.leads and self.leads["data"]["errand"]
        rows = self.world.rows(f"SELECT * FROM (SELECT * FROM line WHERE {tale(one)} AND kind NOT IN ('ask','aside') ORDER BY id DESC LIMIT 400) ORDER BY id")
        lines = [read for row in rows if (read := eyes.reads(row, one["id"], one["name"]))]
        when = lambda at: clock_label(at).replace(f"Day {now // DAY + 1}, ", "Today, ")
        begins = min(now // DAY * DAY, *[line["at"] for line in lines if line["kind"] == "gm"][-8:][:1])
        stands = [f"NOW it is {when(now)}, and {one['name']} is at {self.place['name']}.", *(f"{other['name']} is in the party." for other in self.living if other is not one),
                  *([f"On hand: {on['title']}. {on['is'].get('about', '')}"] if on else []), *(f"Promised, {owed['name']}: {owed['about']}" for owed in self.promises())]
        read = [f"[{at}]\n\n" + "\n\n".join(map(self.said, some)) for at, some in groupby((line for line in lines if line["at"] >= begins), lambda line: when(line["at"]))]
        return "\n".join(stands) + "\n\nWHAT THEY HAVE READ\n\n" + "\n\n".join(read)

    def sheet(self, one: dict, *, secrets=True) -> str:
        data, has, things = one["data"], one["body"], self.items(one["id"])
        scores = " ".join(f"{key} {mortal.signed(mortal.mod(score))}" for key, score in has["scores"].items())
        is_ = f"cultivator at {mortal.rung(has['level'])}, on {self._walks(one)}, {data['aspect']}, by the {has['method']}" if has["level"] else "has had power for months and is finding their Way" if data.get("road") else "a mortal without qi"
        stands = "; ".join([is_, *self.stands(one)]).rstrip(".")
        lines = [f"{one['name']}, {peoples.called(one)} of {data['age']}, {data['background']}, {stands}. "
                 f"{'Dying. ' if data.get('dying') else ''}HP {mortal.hp(one)}/{has['hp']}. {scores}. Trained in {', '.join(mortal.trained(one))}.",
                 *peoples.sheet(one), *roots.settled(one), *data.get("knacks", ()),
                 f"Insight, {data['insight']['name']}: {data['insight']['text']}",
                 f"Balance left after any payment: {mortal.coins(data['coin'])}. Carries: " + ", ".join(item["name"] for item in things if "treasure" not in item["data"])]
        if secrets:
            lines += [f"{item['name']}. Secret: {item['hidden']}" for item in things if item["hidden"]]
        if rare := treasures.among(things):
            lines.append("Treasures, which do what is said here and nothing more: " + treasures.told(rare)
                         + " What they are worth, of which a buyer gives half: " + ", ".join(f"{item['name']} {mortal.coins(treasures.price(item))}" for item in rare) + ".")
        if has["pools"]:
            lines += [*arts.sheet(one), *([f"They have used these up in a fight, and cannot do them again before that: {', '.join(gone)}."] if (gone := arts.used(one, self.world.now)) else [])]
        lines += heights.sheet(one) + scars.sheet(one) + cores.sheet(one) * (one["id"] != self.formed) + forming.sheet(one) + insight.sheet(one)
        if one is not self.actor and "seems" in data:
            lines.append(heights.met(one))
        if data.get("dao"):
            lines.append("What they have understood about themselves, in their own words: " + data["dao"])
        if deeds := data.get("deeds"):
            lines.append("When it counted, they did this: " + "; ".join(deed["text"] for deed in deeds[-3:]))
        if odds := data.get("unrest"):
            lines.append(f"{one['name']} is at odds with themselves, and that shows now and then, unexplained: {dao.ODDS[min(len(odds), len(dao.ODDS) - 1)]}")
        if past := data.get("past"):
            lines.append(f"They have lived before, as {past['name']}, and nobody knows it. What that life came to: {past['dao']}")
        if known := self.world.notes(one["id"], "fact", 8):
            lines.append("Known: " + "; ".join(known))
        return "\n".join(lines)

    def _walks(self, one: dict) -> str:
        """The path of a cultivator, or the paths, with how far they have come on each that lags behind."""
        has = one["body"]
        return f"the path{'s' * (len(has['paths']) > 1)} of " + " and ".join(path + (f" (there only at {mortal.rung(row['level'])})" if row["level"] < has["level"] else "") for path, row in has["paths"].items())

    def stands(self, one: dict) -> list[str]:
        """What somebody is in the eyes of this land, and what it makes of where they come from."""
        data, rank, home = one["data"], mortal.rank(one, self.land), mortal.region(one["data"]["region"])
        out = [f"woken without a sect ({data['way']})"] if "way" in data else [f"one of the {mortal.region(data['sect'])['sect']} at home, which counts for nothing here"] if rank != data["trial"] == "disciple" else []
        if "school" in data:
            out.append("their place at school was paid for and there was no trial")
        if rank == "refused" and "against" in data:
            out.append(f"who has no power, belongs to no {self.land['order']} and wants none over them ({data['against'].rstrip('.')}), and who asks in every town how a body is woken without one")
        elif means := self.land["standing"].get(rank, {}).get("is"):
            out.append(f"{sect.stands(one).get('is', means)}; {data.get('merit', 0)} merit to their name there" if rank == "disciple" else means)
        if "was" in data:
            out.append(f"once of the {data['was']}, and out of it for good")
        out += halls.known(self.world, one) + caves.known(self.world, one)
        out += [f"on the path of {path}. {self.land['paths'][path]}" for path in one["body"]["paths"] if path in self.land["paths"]]
        if self.land["register"] and "aspect" in data:
            way = dao.leads(one)
            out.append(f"If the {way} comes out here: {self.land['register'][way]['says']}")
        if home["speech"] != self.land["speech"] and tongues.known(one).get(self.land["speech"][0], 0) < tongues.STEPS[3]:
            out.append(f"a stranger here, from {home['name']}")
        return out

    def goods(self, one: dict, fully: bool = True) -> str:
        """What somebody has, and what each treasure among it is worth and does. Whoever deals in such things has them for sale."""
        sells, cash = "wares" in one["data"], self.actor["data"]["coin"]
        price = lambda item: purse.asking(self, item) if sells else treasures.price(item)
        dear = lambda item: f", more than {self.actor['name']} has" if sells and price(item) > cash else ""
        items = self.items(one["id"])
        worn = [item for item in items if item["data"].get("outfit") and not sells]
        visible = [item["name"].rsplit(" +", 1)[0] + (f" of {row['material']['name']}" if "material" in (row := treasures.record(item)) else "") for item in worn if "uses" not in item["data"]]
        wears = f" In plain sight: {', '.join(visible)}." if visible else ""
        if not fully:
            return wears
        items = [item for item in items if treasures.tradable(item)]
        if any(item["data"].get("treasure", {}).get("kind") == "slip" for item in items):
            wears += " The claims about jade may be wrong. Do not hint at what is inside."
        has = [item["name"] + (f" ({'' if sells else 'a treasure, worth '}{mortal.coins(price(item))}{dear(item)}: {item['about']})" if "treasure" in item["data"] else "") for item in items if item not in worn]
        return wears + (f" {'For sale at their counter, each to be called by its name, and nothing besides:' if sells else 'Has'} {', '.join(has)}." if has else "")

    def person(self, one: dict, fully: bool, meaning: list[float] | None = None) -> str:
        """How the game master sees somebody. ``meaning`` is that of what is going on, which decides what comes back to them."""
        world = self.world
        text = f"- {one['name']}: {one['about']}"
        level = mind.level(one)
        if one["place"] == self.place["id"]:
            text += heights.meeting(self.actor, one["name"], level)
        if "file" in one["data"]:
            return text + f" Fights at {mortal.rung(level)}. Speak to the keeper."
        if level:
            text += f" A cultivator at {mortal.rung(level)}" + (f", {one['data']['dao']}, on the path of {one['data']['path']}." if "path" in one["data"] else ".")
            text += f" They follow a version of it, {dao.versions()[own]['name']}: {arts.gist(arts.art(own)['text'])}" if "dao" in one["data"] and (own := dao.follows(one)) in dao.versions() else ""
        text += f" One of {one['data']['circle']}." if "circle" in one["data"] else ""
        if fully:
            text += creeds.voice(self, one) + views.voice(self, one)
            row = self.land["register"].get(one["data"].get("dao"))
            if level and row and row["standing"] in ("watched", "sealed", "foreign"):
                text += f" If their Way comes out here: {row['says']}"
        text += spirits.speaks(world, one)
        if one["data"].get("lies", 0) > world.now:
            text += " Was beaten to the ground in a fight today, and can hardly stand."
        if "wants" in one["data"]:
            text += f" On their mind: {one['data']['wants']}"
        if one["hidden"]:
            text += f" Secret: {one['hidden']}"
        text += self.goods(one, fully)
        return text + (self._details(one, meaning) if fully else "")

    def _details(self, one, meaning):
        world, text = self.world, ""
        if high := heights.seen(mind.level(one)):
            text += f" What people make of somebody who has come so far: {high}"
        if facts := world.notes(one["id"], "fact", 6):
            text += " Known: " + "; ".join(facts) + "."
        for bond in world.rows("SELECT b.*, t.name FROM bond b JOIN thing t ON t.id=b.toward WHERE person=? AND (t.kind='person' OR t.id IN (SELECT value FROM json_each(?))) ORDER BY t.kind='player' DESC, abs(score) DESC LIMIT 4", one["id"], str(self.ids)):
            text += f" Toward {bond['name']} {mortal.signed(bond['score'])}: {bond['why']}."
        if older := one["data"].get("older"):
            text += " Their life so far, which only you know: " + " ".join(older[-3:])
            text += f" What drives them, which shows in what they do and is never said: {dao.every()[one['data']['dao']]['shadow' if one['data']['wrong'] else 'principle']}"
        if past := mind.recalls(self, one, meaning, self.lines[0]["at"]) if self.lines else []:  # what came later stands in the story
            text += " Remembers: " + " ".join(f"{row['text']} ({ago(world.now - row['at'])})" for row in past)
        return text

    def left(self, promise: dict) -> str:
        """How long there is to keep it."""
        if not (at := promise["data"].get("due")):
            return ""
        time = at - self.world.now
        return f". {'Its time was up' if time <= 0 else 'Time left:'} {ago(-time) if time <= 0 else f'{time // HOUR} hours' if time < 2 * DAY else f'{time // DAY} days'}"

    def arrival(self) -> str:
        """The slip, the place and one person to meet, before the player has gone looking for anything."""
        one, place = self.actor, self.place
        out = ["RECORDS\n" + self.sheet(one, secrets=False),
               f"WHERE AND WHEN\n{clock_label(self.world.now)}. {place['name']}: {place['about']}"]
        if "born" in one["data"]:
            out.extend(self.pages([book.ref(self.books[-1], "The peoples here")], 1).values())
        if "school" not in one["data"] and (here := self.people()):
            out.append(f"HERE\n{here[0]['name']}: {here[0]['about']}")
        return "\n\n".join(out) + "\n\n"

    def page(self, meaning, action=None, about=None) -> str:
        """The storyteller's page, with the present moment closest to the player's move."""
        world, place = self.world, self.place
        spoken = " ".join(line["text"] if line["kind"] == "gm" else line["text"].title() for line in self.lines[-6:])
        present = self.people()
        with_them = [one for one in present if named(one["name"], self.last)]
        self.apart = [one for one in present if one not in with_them][:8]  # they have no part in it so far

        reborn, born, life = "past" in self.actor["data"], "born" in self.actor["data"], self.land["standing"].get(self.rank, {}).get("page")
        sure = [book.ref(self.books[-1], name) for name in (place["name"], *[one["name"] for one in with_them][:2], life, born and "The peoples here") if name] + [book.ref("everywhere", "Reincarnation")] * reborn
        pages = self.pages([*sure, *world.recall(self.last, meaning, self.books)], PAGES)
        out = ["FROM THE WORLD BOOK: what is true in this land. The RECORDS outrank it. Use what the moment calls for, in your own words. "
               "Rumours are no facts: someone may say one aloud, and you never state one yourself. Whatever follows Secret: is yours alone; nobody says it, and at most a sign of it shows. "
               "What follows On their mind: is this person's own business of these days. They speak of it when it matters to them and hold back what would get them into trouble. Somebody who looks for work, news or a quarrel finds the people in the RECORDS and their business first. Once it is dealt with, it is over.\n" + "\n".join(pages.values())]
        ruined = self.city.get("title") in world.setting("ruins", [])
        if not self.far and not ruined and not vast.here(self) and not delves.here(self) and "site" not in place["data"]:
            out.append("ONLY IF THE PLAYER GOES SOMEWHERE NEW\n" + "\n".join(f"- {seed}" for seed in self.corners()))
        if not ruined and not vast.here(self) and not delves.here(self) and "site" not in place["data"]:
            out.append("ONLY IF THE PLAYER SEEKS A STRANGER\n" + "\n".join(f"- {seed}" for seed in self.strangers()))
        if language := tongues.page(self):
            out.append(language)
        if action and journal.ASKS.search(action) and (news := self.news()):
            out.append("If asked for news, let someone tell one of these, as they see it.\n"
                       + "\n".join(f"- {row['id']}: {courses.news(self, row)} ({ago(world.now - row['at'])}, {world.thing(row['place'])['name']})" for row in news))

        out.append("RECORDS\n\nTHE CHARACTER ACTING\n" + self.sheet(self.actor))
        out += [f"Also here: {one['name']}, wearing {one['data']['wears']}." for one in self.living if one["id"] != self.actor["id"]]
        if reborn:
            out.append(souls.page(self))
        if not vast.here(self) and not delves.here(self):
            out += filter(None, (tales.page(self), bands.page(self), sect.page(self), great.page(self), mysteries.page(self), powers.page(self), bets.page(self), caves.page(self), manuals.page(self), writing.page(self), journal.page(self), stones.page(self), roads.page(self), springs.page(self), groves.page(self), veins.page(self), beasts.page(self), herbs.page(self), halls.page(self), doors.page(self), walls.page(self), jungle.page(self), crossing.page(self)))
        out += filter(None, (families.page(self), meets.page(self), cargo.page(self), heaven.page(self)))
        if note := self.actor["data"].get("last_bill"):
            out.append(f"{note}. Mention it only in passing, already settled.")
        if kept := world.things("pinned=1 AND id IN (SELECT thing FROM knows WHERE who=?)", self.actor["id"]):
            out.append("THE PLAYER KEEPS IN MIND\n" + "\n".join(f"- {one['name']}: {one['about']} {' '.join(world.notes(one['id'], 'fact', 4))}" for one in kept))
        if dead := [one for one in world.things("kind='person' AND state='dead'") if named(one["name"], spoken)]:
            out.append("DEAD, and nobody meets them any more\n" + "\n".join(f"- {one['name']}: {one['about']} {' '.join(world.notes(one['id'], 'change', 1))}" for one in dead))
        inside = world.thing(place["place"]) if place["place"] else None
        today = days.season(self.land, world.now, world)
        here = [f"{today['name']}. {today['about']} The sky today: {today['sky']}.",
                f"{clock_label(world.now)}, in the reign called {world.reign}. {place['name']}{', in ' + inside['name'] if inside else ''}: {place['about']}", signs.shape(self)]
        if not vast.here(self) and not delves.here(self):
            here += filter(None, [tangles.page(self), walking.page(self), atlas.camp(self)])
        here += filter(None, [sagas.here(self), sagas.page(self), webs.page(self), lives.page(self), walkers.page(self), feasts.page(self), games.page(self)])
        here += ["This stays posted on the wall for anyone to read: " + papers.first(papers.every()[name]) for name in papers.posted(self)]
        here += [f"- {fact}" for fact in world.notes(place["id"], "fact", 6)]
        if self.away:
            here.append(f"{self.away} days have passed since this character was last seen. Say in a sentence how they got by, then go on.")
        elif self.elapsed:
            here.append(self.elapsed)
        if pace.called(self):
            here.append(f"The trial bell at the {self.land['gate'].removeprefix('The ')} rings at {pace.hour(self)}, in about {minutes('until the next ' + pace.hour(self), world.now) // HOUR} hours. "
                        f"The trial itself is no part of this scene: {self.actor['name']} has not begun it yet, and does not before the player says so.")
        out.append("WHERE AND WHEN\n" + "\n".join(here))
        lying = world.things("kind='item' AND holder=? AND state='' ORDER BY id DESC LIMIT 12", place["id"])
        hidden = treasures.unknown(self, treasures.among(lying))
        out.append("HERE\n" + ("\n".join([*(self.person(one, False) for one in self.apart), *(self.person(one, True, meaning) for one in with_them)]) or "- nobody known by name")
                   + (("\nLying here: " + ", ".join(item["name"] for item in lying if item not in hidden)) if len(lying) > len(hidden) else "")
                   + ("\nHidden here, and known to you alone until you are told that it is found: " + treasures.told(hidden) if hidden else ""))
        if custom := views.manners(self, present):
            out.append(custom)
        self.shown = {one["id"] for one in (*with_them, *self.apart, *dead, *kept, place, *self.players)}, pages
        page = "\n\n".join([*out, self.story()]) + "\n\n"
        return page + (self.brought(action, about) if action else "") + nearby.Picture(self).page(teller=True) + "\n\n"

    def seen(self, picture=None) -> str:
        """The player's own pages and belongings, without a stranger's records or whereabouts."""
        one, place = self.actor, self.place
        carries = ", ".join(item["name"] for item in self.items(one["id"]))
        if self.rank == "climbing" and "down" not in one["data"]["climb"]:
            last = next((row["id"] for row in reversed(self.lines) if row["kind"] == "gm"), 0)
            sights = [row["text"] for row in self.lines if (row["data"] or {}).get("type") == "sight" and row["id"] > last]
            return f"{one['name']} carries: {carries}. {mortal.coins(one['data']['coin'])}.\n" + "\n".join(sights[-1:]) + "\n"
        picture = picture or nearby.Picture(self)
        stronger = [p["name"] for p in self.in_view() if mind.level(p) > one["body"]["level"]]
        warning = f"\nDanger. {', '.join(stronger)} outrank me in cultivation. Offer a way out. No casual challenges." if stronger else ""
        return (f"{one['name']}, {one['data']['background']}. {clock_label(self.world.now)}. {place['name']}: {place['about']}\n"
                f"{picture.personal()}\n{picture.choices()}\n\nHere now: {self.last}{warning}\n\n")

    @cached_property
    def secrets(self):
        return list(self.world.rows("SELECT name,hidden FROM thing JOIN knows ON thing.id=knows.thing WHERE knows.who=? AND hidden!='' AND kind IN ('person','item','place','rumour') ORDER BY length(name) DESC", self.actor["id"]))

    def secret(self, words: str) -> str:
        """Prefer the whole name of what they go after to a name somebody else shares."""
        text = plain(words)
        for row in self.secrets:
            if plain(row["name"]) in text:
                return row["hidden"]
        return next((row["hidden"] for row in self.secrets if named(row["name"], words)), "")

    def brought(self, action: str, meaning) -> str:
        """What the player's words bring up that the page does not have: older records, and more of the world book."""
        shown, pages = self.shown
        if title := delves.here(self):
            return delves.Crawl(self, title).page() + "\n\n"
        if vast.here(self):
            return vast.page(self, action) + "\n\n"
        out = [f"- {one['name']}:{more}" for one in self.apart if named(one["name"], action) and (more := self._details(one, meaning))]
        if truth := self.secret(action):
            out.append(f"What lies behind what they turn to, known to you alone: {truth}")
        out += [f"- {text}" for text in self._older(action, meaning, shown)] + list(self.pages([ref for ref in self.asked(action, meaning) if ref not in pages], MORE).values())
        if roads_here := lanes.page(self, action):
            out.append(roads_here)
        out += filter(None, (creeds.voice(self, one) for one in self.apart if named(one["name"], action)))
        out += families.asked(self, action)
        out += courses.here(self, action)
        for cave in delves.nearby(self):
            out.append(f"{cave['title']}. {cave['Told']} The mouth of it: {cave['Mouth']}")
            out.extend(f"{who}. {words}" for who, words in delves.Crawl(self, cave["title"]).offers())
        out.append(forbidden.page(self, self.last + " " + action))
        if local := vast.page(self, action):
            out.append(local)
        return "MORE RECORDS AND PAGES THAT MAY MATTER NOW\n" + "\n".join(out) + "\n\n" if out else ""

    def _older(self, action: str, meaning, shown: set[int]) -> list[str]:
        """Records brought back because they resemble what is going on now, each of them once and with what is known of it that does."""
        world, found, known, talk = self.world, {}, {}, {row["id"] for row in self.news(60)}
        # Places are in the local list. A named or remembered neighbour can add their own business.
        roots = cities.roots(self, cities.here(self))
        busy = {f"w{one['id']}": one for one in world.things("kind='person' AND state='' AND json_type(data,'$.wants')='text' AND place IN (SELECT id FROM thing WHERE ? IN (id,place) OR ? IN (id,place))", *roots) if one["id"] not in shown}
        told = [ref for ref, one in busy.items() if named(one["name"], f"{self.last} {action}")]
        recalled = world.recall(action, meaning, limit=3, among=list(busy)) if busy else []
        for ref in list(dict.fromkeys([*told, *recalled]))[:3]:
            one = busy[ref]
            shown.add(one["id"])
            found[one["id"]] = f"Nearby, at {world.thing(one['place'])['name']}: {self.person(one, False)}"
        for ref in world.recall(action, meaning):
            kind, number = ref[0], int(ref[1:])
            if kind in "tn":
                fact = world.one("SELECT thing,text FROM note WHERE id=?", number) if kind == "n" else {"thing": number}
                row = world.thing(fact["thing"])
                where = world.thing(row["place"] or row["holder"])
                if row["id"] in shown or row["kind"] in ("party", "promise", "cache", "player") or row["kind"] == "item" and not where and not row["state"] or row["holder"] and where["kind"] == "player":
                    continue  # what a player's character carries stands on their own sheet, and what lies nowhere yet is still to be found
                if (where or row)["region"] not in (None, self.party["region"]) and not named(row["name"], action):
                    continue  # in another land, unless they speak of it
                state = f", {row['state']}" if row["state"] else f", with {where['name']}" if row["holder"] else f", at {where['name']}" if where else ""
                found[row["id"]] = f"{row['name']} ({'beast' if 'beast' in row['data'] else row['kind']}{state}): {row['about']}{self.goods(row) if row['kind'] == 'person' else ''}"
                known.setdefault(row["id"], []).extend([fact["text"]] if kind == "n" else world.notes(number, "fact", 3))
            elif kind == "e":
                row = world.one("SELECT * FROM event WHERE id=?", number)
                if number not in talk and not world.one("SELECT 1 FROM part WHERE event=? AND thing=? UNION SELECT 1 FROM heard WHERE event=? AND who=?",
                                                        number, self.actor["id"], number, self.actor["id"]):
                    continue  # word of it has not come this far
                found[ref] = f"{row['text']} ({ago(world.now - row['at'])}, {world.thing(row['place'])['name']})"
            elif kind == "s":
                mine = world.rows(recaps(self.actor) + " ORDER BY id DESC")
                found |= {ref: one["text"] for one in mine[8:] if one["id"] == number}
            if len(found) == 5:
                break
        return [text + (f" Known: {'; '.join(dict.fromkeys(known[key]))}." if known.get(key) else "") for key, text in found.items()]

    @property
    def books(self) -> tuple[str, ...]:
        return book.books(self.party["region"])

    def asked(self, text: str, meaning) -> list[str]:
        """The pages of the world book for a player's words: first whatever they call by its name, then what is closest."""
        said = f" {plain(text)} "
        return [ref for ref, title in _titles(self.books) if title in said] + self.world.recall(text, meaning, self.books)

    def pages(self, refs: list[str], most: int) -> dict[str, str]:
        """These pages of the world book, with what is true about them in this world."""
        pages, truths = book.pages(), self.world.setting("truths")
        ruins = {book.ref(self.land["key"], name) for name in self.world.setting("ruins", [])}
        return {ref: f"- {ref.split(':', 2)[2]}. {heaven.RUIN}" if ref in ruins else f"- {pages[ref]}" + (f"{'' if 'Secret:' in pages[ref] else ' Secret:'} {truths[ref]}" if ref in truths and ref != heaven.PAGE else "")
                for ref in [ref for ref in dict.fromkeys(refs) if ref in pages][:most]}

    @property
    def city(self) -> dict:
        """The city they have travelled to, if they are in one."""
        return atlas.here(self)

    @property
    def stays(self) -> str:
        """Why nobody takes those who are here along on a journey of days: a friend is in the middle of something."""
        if "game" in self.party["data"]:
            return "Finish the game or concede before setting out."
        if vast.here(self) or delves.here(self):
            return "First find a way out."
        if "passage" in self.party["data"]:
            return "First deal with the danger ahead." if self.land["key"] in ("desert", "jungle") else "First steer through the danger ahead."
        if "market" in self.party["data"]:
            return "First leave the night market."
        friend = next((one for one in self.living if one is not self.actor and ({"sale", "ring"} & self.party["data"].keys() or {"errand", *great.STEPS} & one["data"].keys())), None)
        return friend and f"{friend['name']} is in the middle of something here. The journey waits until that is over, or somebody goes on alone."

    @property
    def out(self) -> bool:
        """Is this outside the land's towns and its sect, on the road or beyond it?"""
        ends = self.land["start"], self.land["sect"]
        if ends not in self.homes:
            self.homes[ends] = {self.world.town(self.world.named(name, "place")["id"]) for name in ends}
        return not self.city and self.world.town(self.place["id"]) not in self.homes[ends]

    def news(self, limit: int = 2) -> list[dict]:
        if not tongues.follows(self):
            return []
        town, school = cities.roots(self, cities.here(self))
        towns = [town, school] if school else [town]
        if site := self.world.thing(town)["data"].get("site"):
            name = country._one(self.world, self.land["key"], tuple(site))["town"]
            if near := self.world.one("SELECT id FROM thing WHERE kind='place' AND region=? AND name=?", self.land["key"], name):
                towns.append(near["id"])
        return self.world.news(self.actor, limit, towns)

    def nearby(self) -> list[dict]:
        """A day's selection from both the school and the town, including streets still to explore."""
        world, here = self.world, self.place["id"]
        if not (city := cities.here(self)):
            return world.things("kind='place' AND place=? AND id!=? ORDER BY id LIMIT 14", world.town(here), here)
        spots = world.things("kind='place' AND state='' AND place IN (?,?) ORDER BY id", *cities.roots(self, city))
        draw = random.Random(f"{self.actor['id']} {world.now // DAY}")
        draw.shuffle(spots)
        known = {row["thing"] for row in world.rows("SELECT thing FROM knows WHERE who=?", self.actor["id"])}
        near, rest = [], []
        for local in (False, True):
            group = [spot for spot in spots if spot["id"] != here and (spot["name"] in city["places"]) == local]
            if all(spot["id"] in known for spot in group[:7]):
                group.sort(key=lambda spot: spot["id"] in known)
            near.extend(group[:7])
            rest.extend(group[7:])
        return (near + rest)[:14]

    def corners(self) -> list[str]:
        """Places nobody has been to yet, as long as there are any, and what is going on there."""
        draw, world = random.Random(self.lines[-1]["id"] if self.lines else self.party["id"]), self.world
        local = []
        if city := cities.here(self):
            town, school = cities.roots(self, city)
            spots = [row for row in world.things("kind='place' AND place=? AND state=''", town) if row["name"] in city["places"] and row["id"] != self.place["id"]]
            many = min(len(spots), 1 if school else 2)
            local = [f"{spot['name']}: {spot['about']} {going}" for spot, going in zip(draw.sample(spots, many), draw.sample(city["goings"], many))]
            if len(local) == 2:
                return local
        every = [spot.rstrip(".") for spot in self.city["lines"]] if self.city else self.land["wayside" if self.out else "corners"]
        unused = set(world.unused((spot.partition(":")[0] for spot in every), "place"))
        spots = [spot for spot in every if spot.partition(":")[0] in unused] or every
        if self.out:  # what goes on there is said with each of them
            return [f"{spot}." for spot in draw.sample(spots, min(len(spots), 2))]
        many = min(len(spots), 2 - len(local))
        local += [f"{spot}. Right now {going}." for spot, going in zip(draw.sample(spots, many), draw.sample(self.land["goings"] + mortal.tables()["Goings"], many))]
        return local[::-1] if city and draw.randrange(2) else local

    def strangers(self, many: int = 3) -> list[str]:
        taken = [row["name"] for row in self.world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")]
        out, draw = [], random.Random(self.lines[-1]["id"] if self.lines else self.party["id"])  # the same three until something is said
        town = self.world.thing(self.world.town(self.place["id"]))["name"]
        for _ in range(many):
            name, words = mortal.stranger(draw, self.land, taken, draw.choice((17, 19, 24, 31, 38, 46, 55, 63, 74)), town)
            taken.append(name)
            out.append(f"{name}, {words}")
        return out

    def system(self) -> str:
        return system(self.land)

    # Saving what the game master recorded

    def _who(self, name: str) -> dict | None:
        """A character in the party by their name or a part of it, or "you". Whoever shares only a family name with them is somebody else."""
        words = set(CALLED.sub("", plain(name)).split())
        called = {"you", "me", "player", "character"}
        if words & called and words <= {*called, "both", "all", "of", *plain(self.actor["name"]).split()}:  # a puppet player is somebody else, and so is The Beast That Walks Behind You
            return self.actor
        return next((one for one in self.players if words and (words <= (own := set(plain(one["name"]).split())) or own <= words)), None)

    def write(self, records: list[list[str]]) -> list[dict]:
        """Write the records into the world. Returns what the player should be told."""
        marks: list[dict] = []
        order = {"GO": 0, "TIME": 1, "NAME": 2, "PERSON": 3, "ITEM": 4, "SECRET": 6}
        picture = None
        for key, *parts in sorted(records, key=lambda row: order.get(row[0], 5)):
            if key == "GO" and parts:
                parts[0] = nearby.Picture(self).place(parts[0])
            if key == "ITEM" and parts:
                picture = picture or nearby.Picture(self)
                parts[0] = picture.item(parts[0])
            if any(parts) and hasattr(self, "on_" + key.lower()):  # the others are no records
                getattr(self, "on_" + key.lower())(marks, *(parts + ["", "", ""])[:4])
        return marks

    def save(self, records: list[list[str]], settled: list[str]) -> list[dict]:
        """Write a passage's records, but for what the game has settled already, and let its time pass."""
        self.moved = {}
        start = self.place
        answer = next((row[1] for row in records if row[0] == "SAGA" and row[1] not in ("none", "0")), None)
        story = answer and sagas.nearest(self)
        marks = self.write([row for row in records if row[0] not in settled])
        if "TIME" not in settled and not any(row[0] in ("TIME", "REST") for row in records):
            self.on_time(marks, "10 minutes")
        if story:
            sagas.settle(self, story, int(answer))
        if answer := next((row for row in records if row[0] == "TANGLE" and row[1] != "none"), None):
            tangles.settle(self, start, int(answer[1]), int(answer[2]))
        if delves.here(self) and self.world.now > self.listening:
            delves.elapsed(self, self.listening)
        self.party["data"]["last"] = self.world.now
        return marks

    @property
    def has_time(self) -> bool:
        """Whether the game itself lets the time pass here, and not the records of the passage that is being written down."""
        return "TIME" in self.party["data"].get("unrecorded", {}).get("settled", ["TIME"])

    def keep(self, due: bool = False) -> None:
        """Write the characters and the party back as they stand now. A season that is over is ``due`` once the game itself has let the time pass: in the middle of a matter the player still reckons with what they have been told."""
        tongues.elapsed(self)
        for one in self.living:
            purse.season(self, one, due)
        for one in self.players:
            if bands.of(one) and bands.heads(self.world, bands.of(one))["boss"] == one["id"]:
                one["data"]["crew"]["rank"] = "boss"  # their boss may have died in this very passage
            if "project" in one["data"]:
                self.world.bodies.bears(one, treasures.among(self.items(one["id"])))
        for key in self.changed_hands:
            one = self.world.thing(key)
            if not one["state"] and "project" in one["data"]:
                self.world.bodies.bears(one, treasures.among(self.items(key)))
                self.world.change(key, data=one["data"])
        self.changed_hands.clear()
        for one in (*self.players, self.party):
            if one["state"] == "dead" and ("entered" in one["data"] or "died_below" in one["data"]):
                self.world.change(one["id"], data=one["data"])
            else:
                self.world.change(one["id"], data=one["data"], place=self.place["id"], region=self.party["region"])
        for one in self.world.things("kind='person' AND state='' AND json_extract(data,'$.bound') IN (SELECT value FROM json_each(?))", str(self.ids)):  # a bonded spirit is where its friend is
            self.world.change(one["id"], place=self.place["id"], region=self.party["region"])

    def passes(self, until: int) -> None:
        """Days go by for everybody here on their way somewhere."""
        nights = max(1, (until - self.world.now) // DAY)
        self.world.set("clock", until)
        self.party["data"]["last"] = until
        for one in self.living * nights:
            mortal.rest(one, True)

    def check(self, skill, dc, edge="", target=None, words=""):
        return mortal.check(self.actor, skill, dc + (4 if delves.here(self) and not delves.lamps(self) else 0) + tongues.harder(self, skill, target, words), edge)

    def wound(self, one: dict, dice: str) -> str:
        """Hurt a character. Returns how it left them. It counts once the turn is saved."""
        amount, _ = mortal.roll(dice)
        self.fell = end = mortal.hurt(one, amount)
        if end == "dying":
            insight.dying(one, self.place["name"])
        return f"{one['name']} takes {amount} damage and " + {
            "": f"has {mortal.hp(one)} of {one['body']['hp']} HP left", "dying": "is down, dying", "dead": "is killed"}[end]

    def on_time(self, marks, much, *_) -> None:
        if self.leads and "inside" in self.leads["data"]["errand"]["is"]:
            return  # a fold has a clock of its own, and the errand moves the one outside (standing.after)
        self.world.set("clock", self.world.now + max(1, minutes(much, self.world.now)))

    def on_go(self, marks, name, about="", inside="", *_) -> None:
        world = self.world
        name, inside = (one[:1].upper() + one[1:] for one in (name.partition(",")[0], inside))  # the town it lies in has a cell of its own
        found = inns.room(self, name) or self._known(name, "place")
        if vast.here(self) or delves.here(self) or found and ("vast" in found["data"] or "delve" in found["data"]) or feasts.shut(self, name):
            return
        heard = found and found["kind"] == "rumour"  # nobody has said yet where it lies
        town = world.thing(world.town(found["id"]))["name"] if found and not heard else inside
        closed = town and powers.shut(world, self.land["key"], town) and town != world.thing(world.town(self.place["id"]))["name"]
        if closed and not webs.kept(self.actor).get("pass"):
            return
        for destination in (name, town):
            if self.land["key"] == "jungle" and destination in atlas.towns("jungle") and jungle.barred(self, destination):
                return
            if "Hidden" in lanes.every(self.land["key"]).get(destination, {}) and not lanes.guide(self, destination) and lanes.here(self) != destination:
                return
        if name in veins.every(self.land["key"]) and name not in veins.known(self):
            return
        if found and found["data"].get("spring") and (name not in springs.known(self) or not springs.open_to(self, springs.known(self)[name])):
            return
        entering = atlas.before(self)
        if not walls.lets(self, marks, town):
            return
        if closed:
            webs.kept(self.actor).pop("pass", None)
        if not found or heard:
            around, towns = world.town(self.place["id"]), atlas.towns(self.land["key"])
            parent = self._known(inside, "place") if inside else None
            if inside and (not parent or parent["kind"] == "rumour"):
                parent = {"id": self._lies(parent, inside, "", None if inside in towns else around)}
            found = world.thing(self._lies(found, name, about, None if name in towns else parent["id"] if parent else around))
            treasures.perhaps(world, treasures.LIES, int(not self.city and world.town(found["id"]) != world.town(world.named(self.land["start"], "place")["id"])), found["id"], self.party["region"])  # what lies about in a town is mortal
        elif about and not found["about"]:
            world.change(found["id"], about=about)
        if found["id"] != self.place["id"]:
            self.place = found
            for one in sum((self.party["data"].get("fight") or {"sides": []})["sides"], []) if not great.waits(self) else ():  # whoever is about to fight there is there as well
                if one not in self.ids:
                    world.change(one, place=found["id"])
            marks.append({"type": "go", "text": found["name"]})
        if town := atlas.here(self):
            if entering and entering["title"] == town["title"] and not walls.shut(walls.gate(entering), world.now):
                self.stopped = cargo.entry(self)
            self.actor["data"]["been"] = list({*self.actor["data"].get("been", []), town["title"]})
        self.learns(found["id"])
        if "site" in found["data"]:
            ages.observe(self, marks, country.here(self))
            tangles.visit(self, found)
        if not self.stopped and re.search(r"\bmagistrate\b", found["name"], re.I):
            self.stopped = cargo.search_jade(self, "before the magistrate")
        libraries.arrived(self, marks)

    def _lies(self, heard: dict | None, name: str, about: str, where: int | None) -> int:
        """A new place, or one only heard of until now. Without the place that it lies in, whoever goes there would be back at home on the map."""
        if not heard:
            return self.world.add("place", name, about, place=where, region=self.party["region"])
        self.world.change(heard["id"], about=about or heard["about"], place=where)
        return heard["id"]

    def _known(self, name: str, kind: str) -> dict | None:
        """The record of this kind with this name; something only heard of until now becomes one."""
        world = self.world
        found = world.named(name, kind, near=self.place["id"], land=self.land["key"])
        if not found and (found := next((row for row in world.things("kind='rumour'") if plain(row["name"]) == plain(name)), None)):  # Cai Mo's lane is not Cai Mo
            world.change(found["id"], kind=kind)
        return found

    def on_person(self, marks, name, about="", hidden="", where="", *_) -> None:
        world, name = self.world, re.sub(r"^(an? )?unnamed ", "the ", name).partition(",")[0]  # "the boy" is what the next passage calls him
        if self._who(name) or world.named(name, "player"):
            return
        away = where and not re.search(r"\bhere\b", where.lower())
        spot = world.named(where, "place", land=self.land["key"]) if away else self.place
        if spot and world.thing(world.town(spot["id"]))["state"] == "ruin":
            return
        families.met(self, name)
        if resident := next(filter(None, (kind.resident(self, name) for kind in (lives, walkers, webs, games))), None):
            self.learns(resident["id"])
            return
        found = self._known(name, "person")
        if found and "great" in found["data"].get("beast", {}):
            self.learns(found["id"])
            return
        if found:
            fields = {"place": spot["id"] if spot else found["place"]}
            if not found["about"]:
                fields["about"] = about
            if not found["hidden"]:
                fields["hidden"] = hidden
            world.change(found["id"], **fields)
        elif spot and (key := dead.role(self, about) or dead.called(self, name)):
            found = dead.raise_one(world, dead.court(self), key, spot["id"], name if not dead.called(self, name) else "", about)
        elif spot and powers.hosts(self.land["key"]) and (host := powers.host(self.land["key"], f"{name} {about}", world.thing(world.town(spot["id"]))["name"])):
            found = days.stranger(world, self.land, about or name, 0, 0, spot["id"], host=host, name=name, hidden=hidden)
        else:
            found = {"id": world.add("person", name, about, hidden=hidden, place=spot and spot["id"], region=self.party["region"])}
        self.learns(found["id"])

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
            for one in [*self.people(), *self.elsewhere(passage)]:
                if one["name"][0].isupper() and named(one["name"], without(self.living, passage)) and not mind.level(one):
                    if "mortal" not in (rank := ask(RANKED, f"Who: {one['name']}\nPassage: {passage}\nAnswer:", RANKS)):
                        with self.world.saving():
                            self.world.change(one["id"], f"By now a {rank}", about=f"{rank.capitalize()}. {one['about']}")

    def paid(self, passage: str, ask) -> list[dict]:
        """What the passage has taken out of the purse of whoever is acting, or put into it. ``ask`` puts that question by itself."""
        if jungle.inside(self):
            return []
        marks, one, (heard, before), passage = [], self.actor, self.before(), passage.partition("\n\n◇")[0]  # where the story has gone on, money is only spoken of
        heard = " ".join(part for part in re.split(r'(?<=[.!?])["”]? +|\n+', heard) if COINS.search(part))
        purse, merit = mortal.coins(one["data"]["coin"]), self.rank == "disciple" and "merit" in f"{before} {passage}".lower()
        said = f"{heard} {before} {passage}" + f" {purse}" * bool(re.search(r"\b(purse|everything|all)\b", passage, re.I))
        kinds = [kind for kind, words in KINDS.items() if re.search(words, said, re.I) and (merit or kind != "merit")]
        if kinds and MONEY.search(f"{before} {passage}"):  # no other kind of coin can have changed hands
            since = ([0, 0] + [line["id"] for line in self.lines if line["kind"] == "gm"])[-3]  # the last two passages, however long they took
            done = "; ".join(line["text"] for line in self.lines if line["kind"] == "note" and re.match(r"\S+ (CC|ST|GT|merit)", line["text"]) and line["id"] > since)
            what, _, much = ask(PAID, PURSE.format(purse=f"{one['data'].get('merit', 0)} merit, " * merit + purse, heard=heard or "nothing", before=before, passage=passage, done=done or "nothing"),
                                CHANGE % " | ".join(f'"{kind}"' for kind in kinds)).partition(" | ")
            for settle in (self.on_coin, self.on_merit):
                settle(marks, one["name"], much, what.removeprefix("paid ").removeprefix("got "))
        return marks

    def on_leaves(self, marks, name, where="", *_) -> None:
        if found := self.world.named(name, "person", near=self.place["id"]):
            if walkers.sent(self, found, where):
                return
            spot = self.world.named(where, "place", land=self.land["key"]) if where else None
            if delves.here(self) and (key := found["data"].get("patrol")):
                cave = delves.Crawl(self, delves.here(self))
                cave.state["moved"][key] = where
                self.world.set(cave.key, cave.state)
            self.world.change(found["id"], f"Left {self.place['name']}: {where}", place=spot["id"] if spot else None)

    def _holder(self, who: str) -> dict:
        return self._who(who) or self.world.named(who, "person", near=self.place["id"]) or self.place

    def _item(self, name: str) -> dict | None:
        """The thing in reach with this name; "knife" is the work knife if there is only one knife."""
        reach = {*self.ids, *(one["id"] for one in self.hands())}
        near = [one for one in self.world.things("kind='item' AND state='' ORDER BY id") if one["holder"] in reach]
        close = [one for one in near if set(plain(name).split()) <= set(plain(one["name"]).split())]
        return next((one for one in near if plain(one["name"]) == plain(name)), close[0] if len(close) == 1 else None)

    def on_knot(self, marks, guest, host, town, *_) -> None:
        jungle.knot(self, marks, guest, host, town)

    def on_kin(self, marks, name, town, claim, *_) -> None:
        if town == lanes.here(self) and town in jungle.TEACHES and claim in ("adopted", "owed") and (one := self._who(name)):
            one["data"].setdefault("kinship", {})[town] = claim
            marks.append({"type": "done", "text": f"{town} will teach {one['name']} the {jungle.TEACHES[town]} Wheel."})

    def on_fed(self, marks, cook, *_) -> None:
        if lanes.here(self) == jungle.SCAR:
            jungle.feed(self.world)
            marks.append({"type": "done", "text": f"{cook} has fed the buried camp."})

    def on_lane(self, marks, title, pupil="", source="", *_) -> None:
        lanes.taught(self, marks, title, pupil, source)

    def on_item(self, marks, name, about="", who="", *_) -> None:
        if MERE.fullmatch(name):
            return
        world, holder = self.world, self._holder(who)
        if "market" in self.party["data"] and holder["id"] == self.actor["id"]:
            if item := next((item for item in meets.stock(self) if plain(item["name"]) == plain(name)), None):
                meets.take(self, marks, item)
                return
        found = self._item(name)
        if not found:
            if (real := standing.shelved(self, name)) and holder["id"] == self.actor["id"]:
                sect.caught(self, marks, name)
            real = real or great.snatched(self, name)
            found = world.thing(treasures.lay(world, real, holder["id"], self.party["region"]) if real else world.add("item", name, about, holder=holder["id"], region=self.party["region"]))
            self.learns(found["id"])
            if holder["id"] in self.ids:
                marks.append({"type": "got", "text": f"{holder['name']} now carries: {name}"})
        elif found["holder"] != holder["id"]:
            if "treasure" in found["data"] and self.moved is not None:
                self.moved[found["id"]] = holder
            else:
                self.hand(marks, found, holder)

    def hand(self, marks, item: dict, holder: dict) -> None:
        """This is somebody else's now, or lies there."""
        before = self.world.thing(item["holder"])
        self.world.change(item["id"], f"Passed from {before['name']} to {holder['name']}", holder=holder["id"])
        self.changed_hands.update(one["id"] for one in (before, holder) if one["kind"] == "person")
        if holder["id"] in self.ids and (who := item["data"].get("taken", {}).get("who")):
            foe = self.world.thing(who)
            if before["id"] in (who, self.place["id"]) and foe["data"].get("lies", 0) > self.world.now:
                standing.robbed(self.beside(holder["id"]), marks, foe)
        self.learns(item["id"])
        self.given.add(item["id"])
        if item["holder"] in self.ids:
            marks.append({"type": "gave", "text": f"{item['name']} went to {holder['name']}"})
        if holder["id"] in self.ids:
            marks.append({"type": "got", "text": f"{holder['name']} now carries: {item['name']}"})

    def on_gone(self, marks, name, why="", *_) -> None:
        world, killed = self.world, re.search(r"dead|died|kill|slain|drown|execut", why.lower())
        spared = self.party["data"].get("unrecorded", {}).get("mercy") or ()
        if played := self._who(name):  # a player character dies only by the dice, or by the hand of another player's who has beaten them
            if killed and played["id"] in spared and played is not self.actor and not played["state"]:
                self.dies(played, why)
            return
        found = world.named(name, "person", near=self.place["id"]) or self._item(name)
        if found and "great" in found["data"].get("beast", {}) and (not killed or found["place"] != self.place["id"]):
            return
        if found and found["state"] not in GONE and "uses" not in found["data"]:  # those the game counts by itself
            dead = found["kind"] == "person" and killed
            world.change(found["id"], why or "gone", state="dead" if dead else "gone", data={**found["data"], **({"lies": world.now + DAY} if dead else {})})
            if dead or found["holder"] in self.ids:
                marks.append({"type": "gone", "text": f"{found['name']}: {why or 'gone'}"})
            if dead:
                if delves.here(self) and (key := found["data"].get("patrol")):
                    cave = delves.Crawl(self, delves.here(self))
                    cave.state["dead"][key] = found["place"]
                    cave.progress()
                    world.set(cave.key, cave.state)
                if found["data"].get("visitor"):
                    heaven.killed(world)
                world.bodies.end(found)
                if "beast" in found["data"]:
                    beasts.falls(self, marks, found)
                    if not self.leads and "patrol" not in found["data"]:  # it came at them before they had gone in after it
                        marks += standing.rid(self, beasts.on(self, found))
                elif found["id"] in spared or named(self.actor["name"], why) or re.search(r"\byou\b", why):
                    danger.avenged(self, found)
                else:
                    for one in self.living:
                        if world.bond(found["id"], one["id"]) >= DEEP:
                            marks += insight.keeps(one, f"loss {found['id']}", f"lost {found['name']}", 1)
                for item in self.items(found["id"]):  # what they had is there for whoever takes it
                    world.change(item["id"], f"{found['name']} died with it", holder=(self.began if found["place"] == self.began["id"] else self.place)["id"])

    def on_market(self, marks, what, *_) -> None:
        if what in ("shown", "guarded") and "market" in self.party["data"]:
            self.party["data"]["market"][what] = True

    def on_helped(self, marks, title, how="", *_) -> None:
        if how and not self.leads and any(one["title"] == title for one in families.here(self)):
            families.changed(self, title, how)

    def on_breach(self, marks, whose, what="", *_) -> None:
        if what.strip(" .").lower() not in ("", "none", "nothing", "no breach"):
            sect.breach(self, marks, whose, what)

    def on_fight(self, marks, who, whom="", kind="", *_) -> None:
        if kind:
            fight.comes(self, who, whom, kind)

    def on_light(self, marks, light, *_) -> None:
        if (now := self.party["data"].get("fight")) and light in fight.LIGHTS:
            now["light"] = light

    def stranger(self, what: str, level: int, age: int, home: int | None = None, **more) -> dict:
        """Somebody new, who stays in the world from now on."""
        return days.stranger(self.world, self.land, what, level, age, home or self.place["id"], **more)

    def _about(self, name: str) -> dict | None:
        return self._who(name) or self.world.named(name, near=self.place["id"], land=self.land["key"])

    def on_fact(self, marks, name, text="", *_) -> None:
        found = self._about(name) or {"id": self.world.add("rumour", name, region=self.party["region"])}
        known = set(plain(" ".join([found.get("about", ""), *self.world.notes(found["id"], "fact", 40)])).split())
        if (words := set(plain(text).split())) and len(words - known) > len(words) / 4:  # the model likes to write down again what it was shown
            self.world.note(found["id"], text.rstrip("."))
            self.learns(found["id"])

    def on_secret(self, marks, name, text="", *_) -> None:
        if (found := self._about(name)) and text:
            self.world.change(found["id"], hidden=f"{found['hidden']} {text}".strip())

    def on_feels(self, marks, name, change="", why="", *_) -> None:
        found = self.world.named(name, "person", near=self.place["id"])
        number = re.findall(r"[+-]?\d", change)
        if found and number:
            self.world.feels(found["id"], self.actor["id"], int(number[-1]), why)

    def on_admit(self, marks, title, *_) -> None:
        if lib := next((lib for lib in libraries.nearby(self) if lib["title"] == title), None):
            libraries.admit(self, marks, lib)

    def on_promise(self, marks, who, what="", when="", *_) -> None:
        if what:
            giver, _, receiver = who.partition(" to ")
            mine = self._who(giver) or self._who(receiver)
            if not mine:
                return
            at = due(when, self.world.now)
            self.world.add("promise", who, what + (f" (by {clock_label(at)})" if at else ""), holder=mine["id"], region=self.party["region"], data={"due": at} if at else {})
            marks.append({"type": "promise", "text": f"{who}: {what}"})

    def on_done(self, marks, words, how="kept", *_) -> None:
        if words == self.actor["data"].get("next"):
            del self.actor["data"]["next"]
            return
        wanted = set(plain(words).split())
        near = lambda one: len(wanted & set(plain(one["name"] + " " + one["about"]).split()))
        if (owed := [row for row in self.promises() if "library" not in row["data"]]) and near(best := max(owed, key=near)):
            state = "broken" if "brok" in how.lower() else "kept"
            days.settled(self.world, best, state)
            marks.append({"type": "done", "text": f"Promise {state}: {best['about']}"})
            if state == "kept" and "else" in best["data"]:  # it was given to somebody dead (manuals.py)
                marks += insight.keeps(self.beside(best["holder"]).actor, f"promise {best['id']}", f"kept a promise to {best['name']}, who was dead", 1)

    def _whose(self, one: dict) -> str:
        """Friends see each other's marks, so there they say whose purse it is."""
        return f"{one['name']}: " if len(self.players) > 1 else ""

    def on_coin(self, marks, who, much="", why="", *_) -> None:
        one = self._who(who)
        amount = round(sum(float(number.replace(" ", "")) * mortal.COINS[unit.upper()] for number, unit in re.findall(r"([+-]?\s*[\d.]+)\s*(CC|ST|GT)", much, re.I)))
        if one and amount:
            if jungle.inside(self):
                if amount > 0:
                    jungle.share(self, marks, one, why)
                else:
                    self.on_promise(marks, one["name"], f"work a day {why}")
                return
            if amount > 0:  # a reward on coming home cannot have lain idle on the road
                purse.season(self, one, self.has_time)
            if one["data"]["coin"] + amount < 0:
                marks.append({"type": "coin", "text": f"{one['name']} cannot pay {mortal.coins(-amount)} {why}", "told": True})
            else:
                one["data"]["coin"] += amount
                marks.append({"type": "coin", "text": self._whose(one) + (mortal.coins(amount) if amount < 0 else "+" + mortal.coins(amount)) + (f" {why}" if why else "")})

    def on_merit(self, marks, who, much="", why="", *_) -> None:
        one = self._who(who)
        if one and (change := max(sum(map(int, re.findall(r"([+-]\d+) merit", much))), -one["data"].get("merit", 0))):
            one["data"]["merit"] = one["data"].get("merit", 0) + change
            marks.append({"type": "coin", "text": self._whose(one) + f"{change:+d} merit".replace("-", "−") + (f" {why}" if why else "")})

    def dies(self, one: dict, what: str) -> None:
        one["state"] = "dead"
        self.world.change(one["id"], f"Died: {what}", state="dead", place=self.place["id"])
        self.world.happened(f"{one['name']} died at {self.place['name']}: {what}.", place=self.place["id"], region=self.party["region"],
                            reach="town", about=[*self.ids, *(person["id"] for person in self.people())])
        if one["id"] in (game := self.party["data"].get("game", {"players": ()}))["players"]:
            games.finish(self, self.marks, game, 1 - game["players"].index(one["id"]))
        writing.inherit(self, one)
        if delves.here(self):
            one["data"]["died_below"] = self.place["id"]
        forbidden.lost(self, one)
        standing.alone(self, one)

    def on_heal(self, marks, who, *_) -> None:
        """Hands and herbs do a little for a wound, once until the next night. Whoever is dying they bring back each time."""
        one = self._who(who)
        if one and one["state"] != "dead" and (one["data"].get("dying") or one["data"].get("hurt") and not one["data"].get("tended")):
            amount, _ = mortal.roll("1d4")
            mortal.heal(one, amount)
            one["data"]["tended"] = True
            marks.append({"type": "heal", "text": f"{one['name']} recovers {amount}: {mortal.hp(one)} of {one['body']['hp']} HP"})

    def on_rest(self, marks, length="short", *_) -> None:
        long, now = "long" in length.lower(), self.world.now
        night = (4 * HOUR - now) % DAY  # up before the bell if a night's sleep fits or they mean to stay till then, otherwise eight hours
        slept = HOUR if not long else night if 6 * HOUR <= night and (night <= 12 * HOUR or "morning" in length) else 8 * HOUR
        if long and self.actor["data"].get("school", 0) > now // DAY:
            slept = night = minutes("until the next morning", now)
        sits = long and any(map(mortal.drained, self.living))
        self.world.set("clock", now + slept + 2 * HOUR * sits)
        for one in self.living:
            mortal.rest(one, long)
            astray = dao.night(one) if long else []
            marks += astray + (scars.leave(one, "unrest") if astray else []) + (scars.owes(self.world, one) if long else [])
        if long and self.land["key"] == "jungle":
            jungle.night(self, marks)
        place = self.place["data"]
        if long and self.land["key"] == "desert" and (place.get("camp") or "site" in place and not place["country"]["souls"]):
            marks.append({"type": "odds", "text": lanes.water(self, marks, 1, 0, atlas.WALKS).rstrip(".")})
        marks.append({"type": "heal", "text": "Rested " + ("an hour" if not long else ("through the night" if slept == night else "eight hours") + ", and meditated for two hours" * sits)})

    def on_event(self, marks, text, reach="", *_) -> None:
        reach = next((word for word in ("world", "region") if word in reach.lower()), "here" if "unseen" in reach.lower() else "town")
        here = [one["id"] for one in self.people()]
        named = [row["id"] for row in self.world.rows("SELECT id,name FROM thing WHERE kind IN ('person','faction','place','item') AND length(name)>3")
                 if row["name"].lower() in text.lower()]
        if text:
            self.world.happened(text, place=self.place["id"], region=self.party["region"], reach=reach, about={self.actor["id"], *here, *named})

    def overheard(self) -> list[dict]:
        """Only someone speaking here can pass on a public event they know about."""
        if not pace.free(self) or self.out or not tongues.follows(self):
            return []
        present = {p["id"]: p for p in self.people() if named(p["name"], self.last) and "beast" not in p["data"]}
        if not present:
            return []
        news = self.news(12)
        involved = {(r["event"], r["thing"]) for r in self.world.rows(
            f"SELECT event,thing FROM part WHERE event IN ({','.join('?' for _ in news)})", *(row["id"] for row in news))}
        for row in news:
            speaker = next((p for key, p in present.items() if (row["id"], key) in involved or row["place"] == self.place["id"]), None)
            if speaker:
                self.on_heard([], str(row["id"]))
                where = self.world.thing(row["place"])["name"]
                name, words = speaker["name"], row["text"]
                told = f'{name} describes what happened at {where}. “{words}”' if (row["id"], speaker["id"]) in involved else f'“{words}” {name} points out the spot.'
                return [{"type": "talk", "text": told, "event": row["id"], "where": where}]
        return []

    def on_heard(self, marks, number, *_) -> None:
        if (found := re.search(r"\d+", number)) and tongues.follows(self):
            self.world.db.execute("INSERT OR IGNORE INTO heard SELECT ?, id FROM event WHERE id=?", (self.actor["id"], int(found[0])))
