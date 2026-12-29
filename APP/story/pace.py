"""The pace of free play: short scenes that settle something, and the time that goes by between them.

Left alone, the game master writes one small moment after another, two minutes apart, and nothing ever ends. So the game keeps
the count, as it does in the sect's trial. A matter lies before the character: what they do about it gets its full answer, then it
turns, then it is settled for good, and the story goes on hours or days later with the next one. Who brings that, how they go
about it and what lies between two people come from the world: its people, their minds and bonds, its great days and the promises
that are open. Whoever walks away from a matter begins one of their own.

Half of the matters ask nothing of the character. They go on between other people a few steps away, and some of those have grown out
of what a player's character did days ago, this one or another. Whether there is anything in it for them is for the player to see, and to make. Behind each
matter lies something that nobody says. It comes out when the matter turns, or before, to whoever has looked for it and found it.

``party["data"]["scene"]`` is how many more moves the matter before the player has; at 0 their next words begin one.
Players who go together have as many for each of them, and what they say to each other costs none.
"""
from __future__ import annotations

import re
from itertools import takewhile

from . import atlas, bands, book, cargo, cities, danger, dao, days, fight, forbidden, forming, great, hidden, inns, jungle, mind, mortal, mysteries, peoples, purse, roads, sagas, sect, signs, standing, tales, walls
from .world import COUNT, DAY, HOUR, named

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
NIGHT = re.compile(r"\b(sleep|bed|bunk|nap|(?:rest|wait|stay|lie|sit|meditate|cultivate|rooms?)\b.*?\b(?:until|till|for the (?:bell|morning|night|dawn)))\b", re.I)
MORNING = re.compile(r"\b(?:(?P<stays>for|until|till) (?:the |next )*(?:morning|night|dawn)|in the morning|next (?:morning|day)|at (?:dawn|first light)|tomorrow)\b", re.I)
SLEEPS = """You read what somebody in a story does next and answer one question: do they spend the night with it, asleep or only waiting for the morning, YES or NO? Whoever works or stands guard through the night does neither.

""" + "\n\n".join(f"What they do: {does}\nAnswer: {answer}" for does, answer in (
    ("I sleep until the bell", "YES"), ("I ask her where I can sleep tonight", "NO"), ("I take the bunk by the wall and close my eyes, with my knife under the blanket", "YES"),
    ("I pretend to sleep and listen to the two of them", "NO"), ("I wait on the steps until it is light", "YES"), ("I give the boy my bed", "NO"), ("I put my bundle on the bunk and go down again", "NO"),
    ("I have had enough for today and go to bed", "YES"), ("I wait until the clerk is alone", "NO"), ("I tell him that I sleep badly", "NO"), ("I take the job and keep watch on the boat till dawn", "NO"),
    ("I take the best room in the inn for the night", "YES"), ("In the morning I look for the carter", "YES"), ("I tell her that I will come back in the morning", "NO")))
SEEKS = """You read what somebody in a story does next and answer one question: do they go now to the other one, who is somewhere else in the same town, YES or NO?

""" + "\n\n".join(f"The other one: {other}\nWhat they do: {does}\nAnswer: {answer}" for other, does, answer in (
    ("Lin Hua", "I go and find Lin Hua", "YES"), ("Bao Ren", "I ask the porter where Bao Ren is", "NO"), ("Sun Ai", "I look for Sun Ai in the dormitory and sit down beside them", "YES"), ("Lin Hua", "I write to Lin Hua that I need help", "NO"),
    ("Goro", "I tell the clerk what Goro said", "NO"), ("Bao Ren", "I run to Bao Ren as fast as I can and shout that they are coming", "YES"), ("Sun Ai", "I wait at the gate for Sun Ai", "NO"), ("Goro", "I wash the blood off at the well and think of Goro", "NO"),
    ("Lin Hua", "I meet Lin Hua at the river", "YES"), ("Goro", "I follow the man who asked about Goro", "NO"), ("Bao Ren", "I challenge Bao Ren to a bout", "YES"), ("Sun Ai", "I ask Sun Ai to come along to the ferry", "YES")))
SITS = re.compile(r"\b(meditat|cultivat|circulat|gather)\w*\b", re.I)
WORKS = re.compile(r"[^.!?]*\b(hours?|day|night|practi[cs]e|cultivat\w*)\b[^.!?]*[.!?]*", re.I)  # a Wheel turns at work, so all that they say of it is the practice
MEDITATES = """You read what somebody in a story does next and answer one question: do they sit down now and cultivate or meditate, for an hour or longer, YES or NO?

""" + "\n\n".join(f"What they do: {does}\nAnswer: {answer}" for does, answer in (
    ("I meditate for two hours", "YES"), ("I ask her how she meditates", "NO"), ("I find a quiet spot behind the wall and cultivate until my qi is back", "YES"), ("I sit down beside the monk and pretend to meditate, and listen", "NO"),
    ("Go meditate under a tree for a few hours", "YES"), ("I gather my qi in my fist and hit the door", "NO"), ("I tell him that I have cultivated for six years", "NO"), ("I sit and circulate my qi for a while", "YES"), ("I close my eyes and gather myself for a breath", "NO"),
    ("I look for somewhere quiet where I could meditate tonight", "NO"), ("I spend the whole day cultivating", "YES"), ("I sit down for six hours and turn over how I beat him while my qi gathers", "YES"), ("I offer to cultivate beside her tomorrow", "NO")))
TRIES = "The trial: {is_}\nWhat goes on: {goes}\nWhat they do: {does}\nAnswer:"
BELL, SHEET = "The bell has been struck. Whoever keeps the gate asks you: now, or tomorrow with the next ones?", "A washerwoman holds out one end of a wet sheet to you and asks you to wring it with her."
LOFT, HORSE = "The innkeeper says that the loft is full, and that somebody up there has a knife.", "Two grooms want to know which of their horses limps, and ask you to sit on one after the other."
STARTS = """Somebody has come to take a sect's trial and has not begun it yet. You read what the trial is, what goes on around them and what they do next. Answer with one word: BEGINS if they go into the trial itself with it. BEFORE if they only go to see the place, ask about it, get ready or wait for it. ELSE if it has to do with the people and things around them, even if they climb, stand, step or sit for that as one does in the trial.

""" + "\n\n".join(f"{TRIES.format(is_=is_, goes=goes, does=does)} {answer}" for is_, goes, does, answer in (
    ("a climb up a long stair", BELL, "I climb", "BEGINS"), ("a climb up a long stair", LOFT, "I climb to the loft and tell the one with the knife that there is room for two", "ELSE"),
    ("a climb up a long stair", LOFT, "I go to the foot of the stair to see who climbs it before dawn", "BEFORE"), ("a day's ride on a strange horse", HORSE, "I sit on the first horse and ride it once around the well", "ELSE"),
    ("a day's ride on a strange horse", HORSE, "I leave the grooms to it, take the horse that nobody wants and ride out with the first of them", "BEGINS"),
    ("a day's ride on a strange horse", LOFT, "I sleep by the fire and go out to the horses with the first of them when the bell is struck", "BEGINS"),
    ("a day and a night on a square of sand", BELL, "I step over the rope beside the girl with the burnt hand", "BEGINS"), ("a day and a night on a square of sand", BELL, "I ask what becomes of those who step off it, and say that tomorrow is soon enough", "BEFORE"),
    ("questions that are asked in a river", SHEET, "I step into the water beside her and take the other end", "ELSE"), ("questions that are asked in a river", SHEET, "I wring it with her, then I walk down into the water and take my place in the row", "BEGINS"),
    ("questions that are asked in a river", SHEET, "I pay her for what they ask down there", "BEFORE")))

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

START = """With this {name} begins something of their own. Leave out the way there. Begin with {name} in the middle of it; where this is and what is going on there comes in by the way. Then how far they get with it and with what result, and whom it brings them up against: somebody who wants something for it, or wants the same thing, and says so outright. By the end it is plain what {name} stands to win here and what it may cost. 130 to 180 words, in short paragraphs."""
ANSWERED = """What {name} just did is done in this passage, all of it and with its result, however long it takes; leave out the way there, the waiting and the small talk. Whoever is asked something says it outright, or lies, or refuses. By the end something stands differently from before: it is known, got, lost, agreed or refused, and somebody acts on it. Whatever is new in it is explained as it comes. 110 to 160 words, in short paragraphs."""
TURN = """Here the matter turns, and this is a moment that counts: {turn}. First, in a sentence or two, what comes of what {name} just did. Then the turn, close up, with all the room it needs, in what people do and say, and in plain words how it hangs together with what came before, as far as {name} can see it. Stop where it is for {name} to act and where every way on costs them something, which nobody there puts into words. 150 to 200 words, in short paragraphs."""
SETTLED = """This is the end of the matter, and a moment that counts. What {name} just did decides it, for good or ill. Write it close up and to its end: who goes away with what, who is hurt or ruined by it, what it has cost {name}, and why it has come out like this. Whatever was wanted of {name} here is answered by the end: nobody there wants anything more of them, or sends them on to somebody else. 100 to 150 words, in short paragraphs. Stop there; you will be asked for what comes next."""
BESIDE = """{name} has turned to {other}, and {other}'s own player answers that. 50 to 70 words, in one paragraph: what {name} does, how it looks to the people around them, and what goes on there meanwhile. Stop before {other} has answered."""
OTHERS = """ {other} is there as well and belongs to somebody else at this table: tell where {other} stands and what happens to them, and leave it to their player what {other} says, does, wants or decides."""
WILL = "{who} has wanted something in this all along, and now they {how}"
SEES = ("Investigation", "Perception", "Insight")
FOUND = " By that {name} finds out what is behind it all, with their own eyes and wits and before anybody tells them: {behind} Show what gives it away, and then say in plain words what {name} knows by it. Nobody there suspects that they know."
KNOWS = "what is behind it decides it now: {behind}. {name} has found that out by themselves and nobody there suspects it, so for once they know more than everybody they have before them"
HIDDEN = " What {name} does not know: {behind} Keep it back in this passage, unless they go looking for it themselves."
TESTED = "it puts to the test what {name} is, which nobody there knows of: {said}. What is easy here, and pays, is the very opposite: somebody who {other}. If they stay true to themselves now, it costs them something dear"
BEHIND = "what is behind it comes out, by what somebody says or by what {name} gets to see, so plainly that nobody could miss it: {behind}. If {name} knows that already, somebody acts on it now"

NEXT = """That matter is over and stays behind. The story goes on {when}: {place}. {about}{today} One sentence tells how {name} has passed the time until then, with sleep, chores, a walk or a long wait, and what brings them here; it speaks of no money and no deed, for the player had no say in it.{dream} {hand}"""
HAND = """Then a new matter is at hand, and it cannot wait: {matter} Tell it for somebody who has never heard of any of it, in short paragraphs, 160 to 210 words together. Begin with it breaking in on {name}: what somebody does or says to them. As soon as it has begun, tell outright who these people are, what they are to each other and what has led up to this. Then let it come to a head. By the end {name} can see for themselves who wants what of them, what is in it for {name}, what it might cost, and why it has to be now. Nobody there recites terms or puts a choice into words. Stop before {name}, who is "you", answers.
{record}"""
AUDIENCE = """Then comes something that {name} will remember: since they have risen in the {sect}, whoever rules it wants to see them, for the first time. It happens like this, and you leave nothing of it out: {matter}
What everybody there knows of {who}: {fame}
Tell it for somebody who has never heard of any of it, in short paragraphs, 230 to 300 words together. First how {name} is sent for, what the others do when they hear it, and who {who} is: one deed of theirs that everybody knows, told outright. Then what {who} is doing when {name} comes in, and what it is like to be looked at by them. Then the matter: {who} says outright and in plain words what has happened, what is to be decided and why, and what follows either way. All that {who} says above is said by {who} and by nobody else. Stop before {name}, who is "you", answers.
{record}"""
WANTS = "{matter} Let it be just as it stands there. If it does not go their way, {who} would sooner {how}. {whose}"
REMEMBERS = """Write how {name}, who is "you", remembers that waking, out on the road and months later, and what they have learned to do with it since. 100 to 140 words, in short paragraphs. It is over and lies behind them; stop in the present, on the road."""
PAST, OWN = "Their own past", "It is about {name}'s own past: take that from their home, their reason and their family in the RECORDS, and from nowhere else."
NEW = "It has nothing to do with {name}'s home and family, or with anything that has come up before."
FORCE = " {who} is {is_}, and will take it by force. Whoever refused them before has paid for it with blood, and {name} sees or hears that now, and how strong they are. Nobody strikes yet."
HUNTED = "{who}, {is_}, has come for {name}. This lies between them: {why}. They want no money and no apology for it.{more} Nobody here will step in between, and it is plain how strong they are. Nobody strikes yet."
BRINGS = " This time they have brought somebody: {new}, {is_}."
UNASKED, ECHOES, SINCE = 1 / 2, 1 / 3, 5 * DAY  # how often a matter goes on without {name}, how often one of those has grown out of something that a player's character did, and how long ago that was
SEEN = """Then {name} comes upon something that goes on without them: {matter} It lies between {who} and {other}, and neither of the two has noticed {name}. Tell it for somebody who has never heard of any of it, in short paragraphs, 150 to 200 words together. Begin in the middle of it, as it looks and sounds from a few steps away: what the two do, and what they say to each other, outright and loudly. As soon as it has begun, tell outright who they are, what they are to each other and what has led up to this, as anybody standing there would soon gather. Last, how it stands between them now, and what either has to lose. One small thing there does not fit in, because of something that {name} does not know: {behind} Let {name} see or hear that small thing in passing, without a word about what it means. Nobody turns to {name}, needs them, or says what somebody could gain by this. Stop while it is still open between the two; {name}, who is "you", has done nothing yet.
{record}"""
ECHO = """{ago} days ago this happened: {event} It has gone on since then without {doer}. Somebody has lost by it, or lives on it, or has done the same after them, and out of that has come one thing that {who} wants of {other} right now. Make it something definite, with a price for {other} on either side. Neither of the two says where it comes from."""
ROOTS = "it goes back to something that {doer} was in {ago} days ago. {event}"
STEPS_IN = """Nobody there has asked for {name} or waits for them. So the lines are ways of {name}'s own to step in between, to make use of what they have seen, or to get something out of it. No line says what there is to gain."""
BETWEEN = "{deal} Now one of the two turns to {name}, who can take a side, or a profit."
OWED = "the time is up for a promise. {promise}. {who} has come about it, and they {how}."
LATER = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six"}  # days

BELL = """That matter is over. The time passes in a sentence. Then the {gate}, a little before {bell}, where {name} stands among the others who have come for the trial, {trial}. {about} Show them in two or three sentences, and one of them close up, who says something to {name} that shows what they would do to get through: {other}. Then the bell is struck, and the first ones start. 90 to 130 words, in short paragraphs. {name} is "you" and has not moved yet; stop there."""
LAST = """That is over as well. The others have gone ahead, and it is quiet. Whoever keeps the {gate} has a hand on it and asks {name}, before everybody who is still there: now, or tomorrow with the next ones? 60 to 80 words, in one paragraph. Stop before {name}, who is "you", answers."""
ANSWERS = """It is {name}'s turn now, whose player reads this too: "I" is {name} in all four lines. {asker} has just turned to {name}: "{words}" Every line is what {name} says or does back to {asker} about just that, and says it outright: the truth, a lie, a refusal, a price for it, or a hand on their arm."""
OFFER = "The bell has been struck. The first line, whatever it is called, is that they begin the trial, {is_}, and it says so."

AFTER = {"homeward": 0, "open": 3, "sleep": 3, "gate": 3, "cross": 3, "travel": 3, "walk": 3, "fathom": 3, "track": 3, "roam": 3, "camp": 3, "leave": 3, "challenge": 0, "gather": 3, "eat": 1, "fight": 1, **dict.fromkeys(("errand", "climb", "vow", "bouts", "sale", "war", "yard", "stone", "hall", "sign", "cave", "door", "trace"), 0), **dict.fromkeys(("accuse", "side", "chore", "pupil", "petition"), 1), "hearing": 2, "quit": 3}  # moves that are left after a passage of this kind; the others leave the matter as it is


def called(scene) -> bool:
    """Whether the bell of the trial is still to be struck for them. From another town it is out of reach."""
    return scene.rank == "waiting" and not atlas.where(scene)


def climbs(scene, words: str, ask) -> tuple[str, str] | None:
    """Whether the player's own words begin the trial. Whoever has companions leaves them by the button at the gate, and from another town it is out of reach."""
    if not atlas.where(scene) and (scene.rank == "waiting" or scene.rank == "refused" and "against" in scene.actor["data"]) and len(scene.living) == 1 and re.search(rf"\b(trial|{scene.land['trial']['words']})\b", words, re.I) and ask(STARTS, TRIES.format(is_=scene.land["trial"]["is"], goes=" ".join(scene.last.split()[-60:]), does=words), 'root ::= "BEGINS" | "BEFORE" | "ELSE"') == "BEGINS":
        return "climb", ""


def sleeps(scene, words: str, ask) -> tuple[str, str] | None:
    """Whether the player's own words end the day, as the button does. On a duty the night is part of the work."""
    if not scene.leads and (NIGHT.search(words) or MORNING.search(words) and not 4 * HOUR <= scene.world.now % DAY < 10 * HOUR) and ask(SLEEPS, f"What they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES":
        bed = "Quiet chamber" if re.search(r"quiet|chamber|undisturbed", words, re.I) else "Private room" if re.search(r"room|inn", words, re.I) else "Common floor" if "floor" in words.lower() else ""
        inn = next((name for name, row in inns.near(scene).items() if row["kind"] == "inns" and roads.called(name, words)), "")
        dawn = list(MORNING.finditer(words))
        return "sleep", f"{bed} | {inn} | {'then' * any(not one['stays'] for one in dawn) or 'until' * bool(dawn)}"


def seeks(friend: dict, words: str, ask) -> bool:
    """Whether the player's own words take them to another player's character, as the button does."""
    return named(friend["name"], words) and ask(SEEKS, f"The other one: {friend['name']}\nWhat they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES"


def meditates(scene, words: str, ask) -> tuple[str, str] | None:
    """Whether the player's own words are hours of cultivation, and how many: two if they do not say. They turn over what their words are about, or else whatever they were at."""
    if (scene.leads and not forbidden.inside(scene)) or standing.left(scene.actor) <= 0:
        return
    wheel = ""
    if work := jungle.practices(scene, scene.actor):
        if not WORKS.search(words):
            return
        choices = "\n".join(f"{key}: {what}" for key, what in work.items())
        wheel = ask(jungle.WORK, f"{choices}\nWhat they do: {words}\nAnswer:", 'root ::= "NONE" | ' + " | ".join(f'"{key}"' for key in work))
        if wheel == "NONE":
            return
    if wheel or SITS.search(words) and ask(MEDITATES, f"What they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES":
        said = re.search(rf"\b(\d+|{'|'.join(COUNT)}) hours?\b", words.lower())
        about, mulls = {*re.findall(r"\w{4,}", words.lower())}, scene.actor["data"].get("mulls", [])
        turns = max(mulls, key=lambda one: len(about & {*re.findall(r"\w{4,}", one["what"].lower())}), default={"key": ""})
        return "cultivate", f"{standing.SITS if re.search(r"\b(all|whole|spend the) day\b", words.lower()) else max(1, int(COUNT.get(said[1], said[1]))) if said else 2} | {turns['key']}" + (f" |  | {wheel}" if wheel else "")


def rests(scene, words: str, ask, done) -> list:
    """The night or the hours of meditation in what the player says, whichever comes first, between what they say before it and what after it. A night comes once in a turn, and so does meditation."""
    found = []
    if "sleep" not in done and (deed := sleeps(scene, words, ask)):
        spot = NIGHT.search(words) or MORNING.search(words)
        found.append((spot.start(), next((dawn.end() for dawn in MORNING.finditer(words, spot.start()) if not dawn["stays"]), spot.end()), deed))
    if "cultivate" not in done and (deed := meditates(scene, words, ask)):
        found.append((*(SITS.search(words) or WORKS.search(words)).span(), deed))
    if not found:
        return [words]
    start, end, deed = min(found, key=lambda one: one[0])
    return [part for part in (words[:start], deed, words[end:]) if part == deed or " " in part.strip()]


def talk(scene, words: str, ask) -> dict:
    """What this passage is if they turn to another player's character. What the players have to say to each other is theirs, and as long as they like."""
    other = _turned(scene, words, ask)
    return other and {"order": BESIDE.format(name=scene.actor["name"], other=other["name"]), "left": scene.party["data"].get("scene", 0), "next": other["id"]} or {}


def beat(scene, words: str, ask) -> dict:
    """What this passage is to its scene: what the game master is asked for, the moves that are left after it, and whether the matter ends with it and the story goes ``onward``."""
    left, name = scene.party["data"].get("scene", 0), scene.actor["name"]
    if "prey" in scene.party["data"] or scene.city.get("title") in scene.world.setting("ruins", []):
        return {"order": ANSWERED.format(name=name), "left": 0}
    if left and (scene.offered().get("ways", {}).get(words) == "AWAY" or WALKS.search(words) and ask(LEAVES, f"What goes on: {scene.last.rpartition(chr(10))[2]}\nWhat they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES"):
        left = 0
    if left == 1 and not (ASKS.search(words) and words not in scene.offered().get("choices", [])):  # whoever has a question of their own gets their answer first
        end = {"order": SETTLED.format(name=name) + signs.end(scene), "ends": True}
        return end | ({"left": 0} if {"spring", "grove", "vein", "site", "vast"} & scene.place["data"].keys() else {"onward": True})
    if left == 2:
        return {"order": TURN.format(name=name, turn=_turn(scene, words)), "left": 1}
    if not left:  # what they left behind has no more to do with them
        scene.party["data"]["behind"] = ""
    return {"order": ANSWERED.format(name=name) if left else START.format(name=name), "left": left - 1 if left > 2 else left or 2 * len(scene.living), "ends": not left, "acts": mind.acts(scene, words)}


def secret(scene, beat: dict, rolls: list[dict]) -> str:
    """What the game master is told of the thing behind the matter, before it turns: whoever has looked, with the dice on their side, finds it by themselves, and from everybody else it is kept back."""
    data, name = scene.party["data"], scene.actor["name"]
    if not (behind := data.get("behind")) or data.get("known") or "left" not in beat or "next" in beat:
        return ""
    if rolls and rolls[0]["passed"] and rolls[0]["skill"] in SEES:
        data["known"] = scene.actor["id"]
        return FOUND.format(name=name, behind=behind)
    return HIDDEN.format(name=name, behind=behind)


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
    who = " ".join(f"{one['name']}, {peoples.called(one)} of {one['data']['age']}, {one['data']['background']}. {one['data'].get('who', '')}".strip() for one in there)
    whom = ask(TURNS_TO, MEANT.format(there=who, stands=stands, does=words), "root ::= [a-zA-Z] [a-zA-Z' -]{1,60}")
    return next((one for one in there if named(one["name"], whom)), None)


def _turn(scene, words: str) -> str:
    """What the matter turns on: what is behind it, the character's own nature on a day that has its opposite in it, what somebody there is like, or nothing but the hour of the day. That gives each of them its shape."""
    way = signs.turn(scene)
    if behind := scene.party["data"].pop("behind", ""):
        found = scene.party["data"].get("known")
        return f"{(KNOWS if found else BEHIND).format(name=scene.world.thing(found or scene.actor['id'])['name'], behind=behind.rstrip('.'))}, and {way}"  # the sentence it stands in has its own full stop
    if other := dao.tried(scene):
        said = scene.actor["data"].get("dao", "").rstrip(".") or f"somebody who, whenever it counted, {dao.WAYS[dao.nature(scene.actor)][1]}"
        return f"{TESTED.format(name=scene.actor['name'], said=said, other=dao.WAYS[other][1])}, and {way}"
    if (around := mind.around(scene, words)) and mortal.chance.random() < 2 / 3:
        one = mortal.chance.choice(around)
        if (how := mind.will(scene, one, words)) == mind.HOW[0]:
            scene.party["data"].setdefault("threat", {"who": one["id"]})
        return f"{WILL.format(who=one['name'], how=how)}, and {way}"
    return way


# From one matter to the next

def drawn(world, key: str, name: str, who: str, *parts: str, way: str = "", town: str = "", near: set | None = None) -> dict:
    """A matter from one of these parts that has not happened in any world yet, and what is behind it. One that is told of a town happens ``near`` it."""
    local = cities.get(key.partition("/")[0], town).get("matters")
    if local and hidden.falls(1 / 2) and (text := world.fresh.unheard(list(local))):
        part, ways = "A town", local[text]
    else:
        if key.partition("/")[0] == "ocean" and "The road" in parts:
            parts += ("The wild",)  # between two harbours there is nothing but the sea
        fits = lambda row: near is None or row[0] not in ("A town", "The road", "The wild") or atlas.fits(key.partition("/")[0], row[1], near)
        part, text, ways = world.fresh.take(key, mortal.chance.choice([row[0] for row in book.matters(key) if row[0] in parts and fits(row)]), fits)
    told, behind = (words.format(who=who, name=name, way=way) for words in (text, mortal.chance.choice(ways)))
    return {"text": told[0].upper() + told[1:], "own": part == PAST, "behind": behind}


def whispered(scene) -> dict:
    """The first evening of somebody who wants no sect: somebody there knows how one wakes without, and wants something."""
    way, new, name = standing.board(scene)[0], mortal.chance.choice(scene.strangers()).rpartition(", ")[0], scene.actor["name"]
    first = drawn(scene.world, scene.land["house"], name, new.partition(",")[0], "Another way", way=f"{way['title']}, at {way['place']}{', with ' * bool(way['who'])}{way['who']}. {way['about']}")
    return {**first, "text": f"{first['text']} {name} has never seen them before: {new}."}


def audience(scene) -> tuple[str, dict, dict] | None:
    """Whoever rules the house sends for somebody who has risen in it: as in ``_matter``."""
    if not (ruler := sect.sent_for(scene)):
        return None
    head, name = scene.land["head"], scene.actor["name"]
    return (AUDIENCE.format(name=name, sect=scene.land["sect"], who=head["name"], fame=head["fame"], matter=head["matter"].format(name=name), record=scene.person(ruler, True)), scene.world.thing(ruler["place"]),
            {"behind": mortal.chance.choice(head["behind"]).format(name=name), "who": ruler["id"], "seen": True})


def begins(scene, more: dict) -> list[dict]:
    """A new matter lies before the character: keep that it has been told, what is behind it, whether anybody has asked for them, and what lies between two people. Returns what the player should be told."""
    world = scene.world
    cargo.gone_by(scene)
    scene.party["data"].update(behind=more.get("behind", ""), known=0, unasked="unasked" in more)
    scene.party["data"].pop("threat", None)
    scene.party["data"].pop("hand", None)
    if "hand" in more:
        scene.party["data"]["hand"] = more["hand"]
        scene.actor["data"]["asked_for"] = world.now // purse.SEASON
        scene.actor["data"].pop("recognised", None)
    if more.get("returned"):
        scene.actor["data"]["later"].remove(more["returned"])
    if "threat" in more:
        scene.party["data"]["threat"] = danger.comes(scene, more["threat"])
    if "who" in more:  # they are there with it
        world.change(more["who"], place=scene.place["id"])
    if "saga" in more:
        sagas.remember(scene, more)
    if "crew" in more:
        crews = world.setting("crews")
        crews[more["crew"]]["told"] = True
        world.set("crews", crews)
    if "seen" in more:
        sect.of(scene.actor)["seen"] = True
        world.happened(f"{scene.land['head']['name']} has sent for {scene.actor['name']} and spoken with them.", place=scene.place["id"], region=scene.party["region"], reach="town", about=[scene.actor["id"], more["who"]])
    if "deal" in more:
        days.happens(world, more["deal"], world.now, scene.ids)
    return [forming.shows(scene.actor, more["form"])] if "form" in more else []


def _crew(scene):
    if more := bands.brews(scene):
        return HAND.format(matter=more["text"], name=scene.actor["name"], record=bands.page(scene)), scene.world.thing(scene.world.town(scene.place["id"])), more


def onward(scene, told: str) -> dict:
    """How many moves the next matter has, and the way to it: when and where it is, and what the game master is asked for. Whoever the last one was ``told`` about has had their turn."""
    if called(scene) and not 6 <= scene.world.now % DAY // HOUR < 18:
        return {"leap": bell(scene)}
    if walls.barred(scene):
        return {"left": 0, "leap": walls.dawn(scene)}
    (at, when), now = _when(scene), scene.world.now
    text, place, more = _crew(scene) or audience(scene) or hidden.corner(scene) or _matter(scene, told, at)
    day, name = great.coming(scene), scene.actor["name"]
    today = f" Today is {day['name']}, at {day['at']}: {day['about']}" if day and day["left"] == at // DAY - now // DAY else ""
    night = (now - 5 * HOUR) // DAY < (at - 5 * HOUR) // DAY
    dream = tales.dreams(scene) if night else None
    ask = NEXT.format(when=when[0].lower() + when[1:], place=place["name"], about=place["about"], today=today, name=name, dream=dream["ask"] if dream else "", hand=text) + " " + signs.shape(scene, at)
    return {"left": mortal.chance.choice((2, 3, 3)) * len(scene.living), "leap": {"at": at, "night": night, "dream": dream, "place": place, "head": (f"{dream['told']}\n\n" if dream else "") + f"◇ {when}, {place['name']}", "ask": ask, **more}}


def sets_out(scene) -> dict:
    """Somebody whose story begins on the road looks back at how they woke, and then the first thing comes along."""
    return {"order": REMEMBERS.format(name=scene.actor["name"]), "onward": True}


def hour(scene):
    return "dusk" if scene.land["trial"]["stages"][0]["hour"] == "dusk" else "dawn"


def bell(scene) -> dict:
    """The way to the bell of the trial: the others who take it, and then the last chance to join them."""
    now, name, gate = scene.world.now, scene.actor["name"], scene.world.named(scene.land["gate"], "place")
    start = 18 if hour(scene) == "dusk" else 5
    if scene.place["id"] == gate["id"] and now % DAY // HOUR == start:
        return {"at": now + HOUR, "night": False, "place": gate, "head": "", "ask": LAST.format(name=name, gate=gate["name"].removeprefix("The "))}
    at = now - now % DAY + start * HOUR
    return {"at": at + DAY * (at <= now), "night": at <= now or start == 5, "place": gate, "head": f"◇ At {hour(scene)}, {gate['name']}", "ask": BELL.format(bell=hour(scene), name=name, gate=gate["name"].removeprefix("The "), about=gate["about"], trial=scene.land["trial"]["is"], other=mortal.chance.choice(scene.strangers()))}


def _when(scene) -> tuple[int, str]:
    """When the story goes on. Nobody sleeps through a great day or the hour of a promise."""
    now, dice = scene.world.now, mortal.chance
    day, hour = now - now % DAY, now % DAY // HOUR
    evening, morning, count = (day + 20 * HOUR, "That evening"), (day + 8 * HOUR + DAY * (hour >= 5), "The next morning"), dice.randint(2, 6)
    if called(scene):
        return evening
    at, when = dice.choices((evening, morning, (day + count * DAY + dice.choice((9, 14, 19)) * HOUR, f"{LATER[count]} days later")), (2 * (5 <= hour < 17), 4, 4))[0]
    if (coming := great.coming(scene)) and coming["left"] and day + coming["left"] * DAY < at:
        at, when = day + coming["left"] * DAY + 9 * HOUR, "The next morning" if coming["left"] == 1 else f"{LATER.get(coming['left'], 'Some')} days later"
    if soon := _due(scene, at):
        at = soon["data"]["due"]
        when = "Later that day" if at // DAY == now // DAY else "The next day" if at // DAY == now // DAY + 1 else f"{LATER.get(at // DAY - now // DAY, 'Some')} days later"
    return at, when


def _due(scene, at: int) -> dict | None:
    """The first promise whose time is up by then, and somebody waits for it."""
    return min((one for one in scene.promises() if "else" not in one["data"] and scene.world.now < one["data"].get("due", 0) <= at), key=lambda one: one["data"]["due"], default=None)


def _echo(scene, who: str, other: str) -> dict | None:
    """Something that this character or another player's did days ago, and what has come of it since."""
    world, used = scene.world, scene.actor["data"].setdefault("echoes", [])
    old = [row for row in world.rows("SELECT e.id,e.at,e.text,t.name doer FROM event e JOIN part p ON p.event=e.id JOIN thing t ON t.id=p.thing WHERE t.kind='player' AND e.region=? AND e.at<? AND instr(e.text,t.name)", scene.party["region"], world.now - SINCE) if row["id"] not in used]
    if not old:
        return None
    was = max(mortal.chance.sample(old, min(4, len(old))), key=lambda row: len(row["text"]))  # the longest tells of a deed, and the shortest only that they came or went
    used.append(was["id"])
    told = {"doer": was["doer"], "who": who, "other": other, "ago": LATER.get(ago := (world.now - was["at"]) // DAY, str(ago)), "event": was["text"].rstrip(".") + "."}
    return {"text": ECHO.format(**told), "own": False, "behind": ROOTS.format(**{**told, "ago": told["ago"].lower()})}


def _matter(scene, told: str, at: int) -> tuple[str, dict, dict]:
    """What comes up then: the text for the game master, the place, and what else the world has to keep of it."""
    world, dice, one, data = scene.world, mortal.chance, scene.actor, scene.party["data"]
    name, promise = one["name"], _due(scene, at)
    corner, _, about = scene.corners()[0].partition(": ")
    spot = {"name": corner, "about": about} if about else {"name": world.thing(world.town(scene.place["id"]))["name"], "about": corner}  # what a city is known for has no name of its own
    if hunter := danger.hunts(scene):
        foe, new = hunter["who"], hunter["new"]
        text = HUNTED.format(who=foe["name"], is_=danger.stands(fight.level(foe)), name=name, why=foe["why"].rstrip("."), more="".join(BRINGS.format(new=line, is_=danger.stands(level)) for line, level in new))
        return HAND.format(matter=text, name=name, record=scene.person(foe, True)), spot, {"threat": {**hunter, "who": foe["id"]}}
    if not promise and (form := forming.stirs(one, world.bodies)):
        return forming.told(one, form), spot, {"form": form}
    if not promise and not scene.out and (hand := purse.drawn(scene, at)):
        return hand["text"], spot, hand
    who = promise and days.between(world, promise)
    city = cities.here(scene)
    roots, met = cities.roots(scene, city), {row["thing"] for row in world.rows("SELECT thing FROM knows WHERE who=?", one["id"])}
    there = [each for each in days.people(world, scene.land) if each["data"].get("age", 0) >= 15 and "being" in each["data"] and each["place"] != scene.place["id"] and world.town(each["place"]) in roots
             and not named(each["name"], f"{scene.last} {told}")]
    first = not promise and mysteries.brings(scene)
    if first:
        who = first[0]
    elif not (who and "being" in who["data"]):
        promise = None
        known = [(1 + 2 * abs(world.bond(each["id"], one["id"])) + 2 * (each["id"] in met)) * (days.SELDOM if "spirit" in each["data"] else 1) for each in there]  # whoever has had to do with the character comes back
        who = dice.choices(there, known)[0] if there and dice.random() < min(4, len(there)) / 5 else None
    new = "" if who else dice.choice(scene.strangers()).rpartition(", ")[0]  # what they want is written
    called = who["name"] if who else new.partition(",")[0]
    here = "The wild" if atlas.where(scene).get("wild") else "The road" if scene.out else "The sect" if world.thing(world.town(scene.place["id"]))["name"] == scene.land["sect"] else "A town"
    place = city.get("name", "")
    past = () if scene.land["key"] == "ocean" != one["data"]["region"] else (PAST,)  # what comes back at sea goes back to the wreck, and whoever came on a ship has none behind them
    parts = (here,) if scene.out else ("Anywhere", *past, here)
    if not promise and not first and hidden.falls(1 / 4) and (meeting := sagas.meet(scene, called, at)):
        more, person = meeting
        who = person or who
        record = scene.person(who, True) if who else f"{name} has never seen them before: {new}"
        if who:
            more["who"] = who["id"]
        return HAND.format(matter=more["text"], name=name, record=record), spot, more
    if not promise and not first and hidden.falls(UNASKED):  # the same matter, with somebody else in the character's place
        other = next(row for row in scene.strangers() if row.partition(",")[0] != called).rpartition(", ")[0]
        whom = other.partition(",")[0]
        more = hidden.falls(ECHOES) and _echo(scene, called, whom) or drawn(world, scene.land["house"], whom, called, *([here] if scene.out else ["Anywhere", here]), town=place, near=atlas.near(scene))
        people = [scene.person(who, True) if who else f"- {new}", f"- {other}"]
        return SEEN.format(name=name, matter=more["text"], who=called, other=whom, behind=more["behind"], record="\n".join(people)), who and world.thing(who["place"]) or spot, {**more, "unasked": True, **({"who": who["id"]} if who else {})}
    others = [each for each in there if who and each["id"] != who["id"]]
    deal = not promise and not first and others and dice.random() < 1 / 3
    more = first[1] if first else {} if promise or deal else drawn(world, scene.land["house"], name, called, *parts, town=place, near=atlas.near(scene))
    wants = lambda how: WANTS.format(matter=more["text"], who=called, how=how, whose=(OWN if more["own"] else NEW).format(name=name))
    did = mind.toward(scene, who)
    how, level = mind.HOW[did], fight.level(who) if who else dice.choices(*danger.FORCED)[0]
    force = FORCE.format(who=called, is_=danger.stands(level), name=name) * (did == 0)
    if not who:
        if force:
            more["threat"] = {"new": [[new, level]], "wants": more["text"]}
        return HAND.format(matter=wants(how) + force, name=name, record=f"{name} has never seen them before: {new}"), spot, more
    record = scene.person(who, True)
    if promise:
        more = {"promise": promise["id"]}
        matter = OWED.format(promise=f"{promise['name']}: {promise['about']}", who=who["name"], how=how) + force
    elif deal:
        more = {"deal": (deal := days.deal(world, who, dice.choice(others)))}
        matter, record = BETWEEN.format(deal=deal["text"], name=name), f"{record}\n{scene.person(deal['other'], True)}"
    else:
        matter = wants(how) + force
    if force and "deal" not in more:
        more["threat"] = {"who": who["id"], "wants": f"{promise['name']}: {promise['about']}" if promise else more["text"]}
    return HAND.format(matter=matter, name=name, record=record), world.thing(who["place"]) or spot, {**more, "who": who["id"]}


def go(scene, leap: dict) -> list[dict]:
    """Let the time go by and be there. Returns what the player should be told."""
    world, marks = scene.world, []
    at = max(leap["at"], world.now)  # what went wrong may have cost more hours than were to go by
    if leap["night"]:
        scene.on_rest(marks, "long")
    world.set("clock", at)
    if "hidden" in leap:
        hidden.lies(scene, leap["hidden"], atlas.spot(scene), near=True)
    town = "" if scene.out or scene.city else world.thing(world.town(world.named(scene.land["start"], "place")["id"]))["name"]  # on the road the next thing lies further along it, and in a city it is somewhere in that city
    scene.on_go(gone := [], leap["place"]["name"], leap["place"]["about"], town)
    marks += [mark for mark in gone if mark["type"] != "go"]  # where they are stands over the passage
    if "search" not in scene.party["data"].get("threat", {}):
        marks += begins(scene, leap)
    tales.dreamt(scene, leap.get("dream"))
    if "promise" in leap:
        promise = world.thing(leap["promise"])
        world.change(promise["id"], data={**promise["data"], "called": world.now})
    return marks


def wakes(scene, marks: list[dict], dawn: str = "") -> str:
    """What the morning brings to whoever has slept. Whoever has said what they do in the morning has begun the day already."""
    if scene.city.get("title") in scene.world.setting("ruins", []):
        return "They wake among the ruins. The streets are still empty."
    if {"spring", "grove", "vast", "vein"} & scene.place["data"].keys():
        return "They are still here. Show what has changed overnight."
    if scene.actor["data"].get("school") == scene.world.now // DAY:
        return f"It is the first morning at school. Show the other new pupils getting ready, and let one of them tell {scene.actor['name']} where they are all going for the first lesson, which has not begun yet."
    called = _crew(scene) or audience(scene)
    if not called and dawn == "then":
        return "Then they do what they have said they would do in the morning."
    text, place, more = called or _matter(scene, "", scene.world.now)
    if "seen" in more:
        scene.on_go(marks, place["name"])
    marks += begins(scene, more)
    return text


def left(scene, kind: str, told: dict, leapt: bool, comes: str) -> int:
    """The moves that are left after a passage. ``comes`` is what the world has brought in the middle of it. At the gate, once the bell has been struck, everybody has one, and an end that a fight or a wound has cut short is still to come."""
    if comes:
        scene.party["data"].pop("behind", None)
        return 0 if great.busy(scene) or scene.leads else 2
    if "onward" in told and not leapt or "left" not in told and rung(scene):
        return 1
    return AFTER[kind] * len(scene.living) or int("threat" in scene.party["data"]) if kind in AFTER and not leapt else told.get("left", scene.party["data"].get("scene", 0))


def rung(scene) -> bool:
    """Whether the bell of the trial has been struck, and the character stands before the gate."""
    return scene.rank == "waiting" and scene.place["name"] == scene.land["gate"] and scene.world.now % DAY // HOUR in ((18, 19) if hour(scene) == "dusk" else (5, 6))
