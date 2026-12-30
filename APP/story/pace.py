"""Time belongs to the players. A matter they take up has two or three moves apiece.
They may let it be at any time. Questions and talk between players cost no moves.
"""
from __future__ import annotations

import re
from itertools import takewhile

from . import atlas, bands, book, cargo, cities, danger, dao, days, fight, forbidden, forming, great, heaven, hidden, inns, jungle, meets, mind, mortal, mysteries, peoples, purse, roads, sagas, sect, signs, standing, tales
from .world import COUNT, DAY, HOUR, named

SKIP = re.compile(r"(?:i )?(?:(?:skip(?: ahead| forward)?(?: in time)?|let time (?:go by|pass))(?: (?:until|till) something happens)?|wait (?:until|till) (?:something happens|the next (?:event|matter)|the bell(?: rings)?|the trial(?: begins)?))", re.I)
TAKES_ON = """You read what somebody does next in a story and answer one question: do they take something on with it: something that can go wrong, or that changes how things stand, YES or NO?
YES: follow a stranger, open what is locked, go after a thing that nobody has explained, look for whoever makes that sound at night, challenge somebody to a real bout, court somebody's favour for something that matters, bargain with a spirit for a bond, steal, stand up to somebody stronger, start a business of their own.
NO: ask somebody how they are, eat, look at the market, try a power out, practise, have the lay of the place explained, a bout in fun, go to bed."""
LEAVES = """You read what is going on around somebody in a story and what they do next, and answer one question: do they let it be and do something else, YES or NO? NO as long as what they do still has to do with it, even if they go somewhere for it.

""" + "\n\n".join(f"What goes on: {goes}\nWhat they do: {does}\nAnswer: {answer}" for goes, does, answer in (
    ("Hu Lan wants her two silver back before the boats leave, or she goes to the magistrate.", "I go to the pawnshop and sell my lamp to pay her", "NO"),
    ("Hu Lan wants her two silver back before the boats leave, or she goes to the magistrate.", "I leave her standing there and look for a bed for the night", "YES"),
    ("A washerwoman asks you to help her wring out a sheet.", "I stay here and try my power on the steam", "YES"),
    ("A washerwoman asks you to help her wring out a sheet.", "I ask the boy beside me what he is reading", "YES"),
    ("A washerwoman asks you to help her wring out a sheet.", "I lie down by the stove", "YES"),
    ("Two porters fight over a jar, and one of them asks you who had it first.", "I walk between them and take the jar", "NO"),
    ("Two porters fight over a jar, and one of them asks you who had it first.", "I go down to the river and ask the boatmen for work", "YES"),
    ("The clerk says that your name is on the list twice, and somebody has already signed for you.", "I go and find whoever signed", "NO"),
    ("The clerk says that your name is on the list twice, and somebody has already signed for you.", "I shrug and go to the market for a knife", "YES")))
ASKS = re.compile(r"\?|\bask", re.I)
NIGHT = re.compile(r"\b(sleep|bed|bunk|nap|(?:rest|wait|stay|lie|sit|meditate|cultivate|rooms?)\b.*?\b(?:until|till|for the (?:bell|morning|night|dawn)))\b", re.I)
DAWN = re.compile(r"\b(?:(?P<stays>for|until|till) (?:the |next )*(?:morning|night|dawn)|in the morning|next (?:morning|day)|at (?:dawn|first light)|tomorrow)\b", re.I)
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

FREE = """This time is {name}'s own, and nobody but them decides what it is for. What they have just set out to do is what the passage is about, and it gets done in it with its result, however long that takes; leave out the way there and the waiting. Whoever they turn to has a life of their own and answers out of it, and something comes to light that one did not know before, about them, about this place or about how things are done here. If {name} tries something out, show close up what happens, what it is like in the body, how far it reaches and what is surprising about it. Nobody sends for them, asks a favour of them or lays anything on them. Let one see the place as well, more of it than before: what is around {name} at this hour, what it looks, smells and sounds like, and what people do there. In it lie two or three things that {name} could turn to by themselves, each so clear that one sees what it is: somebody who is at something of their own, a place one can get to from here, a thing one could pick up or try. Nobody points them out, and nobody says a word about what is in them. By the end {name} knows, has, can or is known for something that was not so before, however small. The passage ends with {name} still there, with time on their hands. 170 to 240 words, in short paragraphs."""
HOME = """ {name} has never yet seen the place where they will sleep from now on: {mat}. {about} If they are there in this passage, that is what it is about, and it may have 260 to 340 words: first the place itself, as it opens before somebody who sees it for the first time; their own bed and what they have of their own; two of those who live there, close up, in the middle of what they do there at this hour, and one of the two talks with {name}, out of curiosity and as one does with somebody who will sleep in the next bed; and in what they say, how one lives here: {custom}. These live there:
{people}"""
MORNING = """{name} wakes, and the day is their own. Show the place as it is at this hour, 140 to 200 words in short paragraphs: how they have slept, what is there to eat, who else is up and what those are about to do, and by one or two of them what goes on here today that one could go to, look at or stay away from: {today} Nobody waits for {name} or sends for them."""
UNFOLDS = """{name} has taken this on, nobody has sent them, and it opens up under their hands. Tell what they do and what comes of it at once, with its result. Then the first real piece of what is behind it comes to light, and it goes further than one could see from outside. If somebody is in it, they have something to lose by it, and act now, each after their own kind: they strike a deal, run, lie, hit out, or are glad that somebody has come at last. By the end {name} stands in the middle of it, one sees plainly how things stand and what is in the way, and there are several ways on. 160 to 220 words, in short paragraphs."""
ANSWERED = """What {name} just did is done in this passage, all of it and with its result, however long it takes; leave out the way there, the waiting and the small talk. Whoever is asked something says it outright, or lies, or refuses. By the end something stands differently from before: it is known, got, lost, agreed or refused, and somebody acts on it. Whatever is new in it is explained as it comes. 110 to 160 words, in short paragraphs."""
TURN = """Here the matter turns, and this is a moment that counts: {turn}. First, in a sentence or two, what comes of what {name} just did. Then the turn, close up, with all the room it needs, in what people do and say, and in plain words how it hangs together with what came before, as far as {name} can see it. Stop where it is for {name} to act and where every way on costs them something, which nobody there puts into words. 150 to 200 words, in short paragraphs."""
SETTLED = """This is the end of the matter, and a moment that counts. What {name} just did decides it, for good or ill. Write it close up and to its end: who goes away with what, who is hurt or ruined by it, what it has cost {name} or put into their hands, and why it has come out like this. Nobody there wants anything more of them, or sends them on to somebody else. One last sentence says where {name} is now and what hour it is; from here on their time is their own. 110 to 160 words, in short paragraphs."""
BESIDE = """{name} has turned to {other}, and {other}'s own player answers that. 50 to 70 words, in one paragraph: what {name} does, how it looks to the people around them, and what goes on there meanwhile. Stop before {other} has answered."""
OTHERS = """ {other} is there as well and belongs to somebody else at this table: tell where {other} stands and what happens to them, and leave it to their player what {other} says, does, wants or decides."""
WILL = "{who} has wanted something in this all along, and now they {how}"
SEES = ("Investigation", "Perception", "Insight")
FOUND = " By that {name} finds out what is behind it all, with their own eyes and wits and before anybody tells them: {behind} Show what gives it away, and then say in plain words what {name} knows by it. Nobody there suspects that they know."
KNOWS = "what is behind it decides it now: {behind}. {name} has found that out by themselves and nobody there suspects it, so for once they know more than everybody they have before them"
HIDDEN = " What {name} does not know: {behind} Keep it back in this passage, unless they go looking for it themselves."
TESTED = "it puts to the test what {name} is, which nobody there knows of: {said}. What is easy here, and pays, is the very opposite: somebody who {other}. If they stay true to themselves now, it costs them something dear"
BEHIND = "what is behind it comes out, by what somebody says or by what {name} gets to see, so plainly that nobody could miss it: {behind}. If {name} knows that already, somebody acts on it now"

NEXT = """The story goes on {when}: {place}. {about}{today} One sentence tells how {name} has passed the time until then, with sleep, chores, a walk or a long wait, and what brings them here; it speaks of no money and no deed, for the player had no say in it.{dream} {hand}"""
COMES_WITH = """Somebody comes to {name} with something: {matter} Tell it for somebody who has never heard of any of it, in short paragraphs, 150 to 200 words together. Begin with what {name} is in the middle of, and with who comes. Tell outright who that is, what they are to {name}, what has happened to them and what they would like of {name}. They ask as one asks somebody who may say no, and they would take a no. Stop before {name}, who is "you", answers.
{record}"""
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

BELL = """The time passes in a sentence. Then the {gate}, a little before {bell}, where {name} stands among the others who have come for the trial, {trial}. {about} Show them in two or three sentences, and one of them close up, who says something to {name} that shows what they would do to get through: {other}. Then the bell is struck, and the first ones start. 90 to 130 words, in short paragraphs. {name} is "you" and has not moved yet; stop there."""
LAST = """That is over as well. The others have gone ahead, and it is quiet. Whoever keeps the {gate} has a hand on it and asks {name}, before everybody who is still there: now, or tomorrow with the next ones? 60 to 80 words, in one paragraph. Stop before {name}, who is "you", answers."""
ANSWERS = """It is {name}'s turn now, whose player reads this too: "I" is {name} in all four lines. {asker} has just turned to {name}: "{words}" Every line is what {name} says or does back to {asker} about just that, and says it outright: the truth, a lie, a refusal, a price for it, or a hand on their arm."""
OFFER = "The bell has been struck. The first line, whatever it is called, is that they begin the trial, {is_}, and it says so."

ARRIVALS = {"homeward", "sleep", "gate", "cross", "travel", "walk", "fathom", "track", "roam", "camp", "leave", "gather", "quit", "part"}
FINISHED = ARRIVALS | {"eat", "fight", "challenge", "errand", "climb", "vow", "bouts", "sale", "war", "yard", "stone", "hall", "sign", "cave", "door", "trace", "accuse", "side", "chore", "pupil", "petition", "hearing", "cut", "deal"}


def free(scene) -> bool:
    """Whether everybody here can let the time go by."""
    return not (scene.actor["state"] == "dead" or scene.party["data"].get("scene") or scene.leads or scene.stays or great.busy(scene)
                or {"fight", "threat", "mercy", "prey"} & scene.party["data"].keys()
                or any(one["data"]["trial"] in ("climbing", "weighing", "offered") or {"storm", "dying", "open"} & one["data"].keys() for one in scene.living))


def mat(scene) -> dict | None:
    """Where the new pupil sleeps, until they have seen it for themselves."""
    if sect.home(scene) and not sect.of(scene.actor).get("home"):
        return scene.world.named(scene.land["standing"]["disciple"]["mat"], "place")


def home(scene) -> str:
    if not (place := mat(scene)):
        return ""
    house, one = standing.of(scene), scene.actor
    due = purse.first(one) * purse.SEASON // DAY - scene.world.now // DAY
    share = purse.DUES + sect.of(one)["court"] * purse.RANK
    lesson = tales.morning(scene, max(scene.world.now // DAY, one["data"].get("school", 0)))
    custom = (f"up before dawn, the morning lesson is open to them ({lesson}); books at {house['books']}; "
              f"{house['errands']} from {house['clerk']} at {house['at']}, paid in {house['unit']}, {sect.OWED} services in {sect.MONTH} days; "
              f"each {purse.SEASON // DAY} days, living costs, care of gear and {share:.0%} of earnings for the house, first due in {due} days")
    return HOME.format(name=one["name"], mat=place["name"], about=place["about"], custom=custom,
                       people="\n".join(scene.person(person, True) for person in scene.people(place)))


def called(scene) -> bool:
    """Whether the bell of the trial is still to be struck for them. From another town it is out of reach."""
    return scene.rank == "waiting" and not atlas.where(scene)


def climbs(scene, words: str, ask) -> tuple[str, str] | None:
    """Whether the player's own words begin the trial. Whoever has companions leaves them by the button at the gate, and from another town it is out of reach."""
    if not atlas.where(scene) and (scene.rank == "waiting" or scene.rank == "refused" and "against" in scene.actor["data"]) and len(scene.living) == 1 and re.search(rf"\b(trial|{scene.land['trial']['words']})\b", words, re.I) and ask(STARTS, TRIES.format(is_=scene.land["trial"]["is"], goes=" ".join(scene.last.split()[-60:]), does=words), 'root ::= "BEGINS" | "BEFORE" | "ELSE"') == "BEGINS":
        return "climb", ""


def sleeps(scene, words: str, ask) -> tuple[str, str] | None:
    """Whether the player's own words end the day, as the button does. On a duty the night is part of the work."""
    if not scene.leads and (NIGHT.search(words) or DAWN.search(words) and not 4 * HOUR <= scene.world.now % DAY < 10 * HOUR) and ask(SLEEPS, f"What they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES":
        bed = "Quiet chamber" if re.search(r"quiet|chamber|undisturbed", words, re.I) else "Private room" if re.search(r"room|inn", words, re.I) else "Common floor" if "floor" in words.lower() else ""
        inn = next((name for name, row in inns.near(scene).items() if row["kind"] == "inns" and roads.called(name, words)), "")
        dawn = list(DAWN.finditer(words))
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
        spot = NIGHT.search(words) or DAWN.search(words)
        found.append((spot.start(), next((dawn.end() for dawn in DAWN.finditer(words, spot.start()) if not dawn["stays"]), spot.end()), deed))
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


def moves(scene) -> int:
    return mortal.chance.choice((2, 3, 3)) * len(scene.living)


def clear(scene):
    data = scene.party["data"]
    data["scene"] = 0
    for key in ("behind", "known", "hand", "unasked"):
        data.pop(key, None)


def beat(scene, words: str, ask) -> dict:
    """A question costs no move. Only a player who takes something on begins a matter."""
    data, name = scene.party["data"], scene.actor["name"]
    if "prey" in data or scene.city.get("title") in scene.world.setting("ruins", []):
        return {"order": ANSWERED.format(name=name), "left": 0}
    left, offered = data.get("scene", 0), scene.offered()
    choice = offered.get("ways", {}).get(words)
    question = f"What goes on: {' '.join(scene.last.split()[-100:])}\nWhat they do: {words}\nAnswer:"
    yes = lambda judge: ask(judge, question, 'root ::= "YES" | "NO"') == "YES"
    if left:
        if choice == "AWAY" or yes(LEAVES):
            clear(scene)
        elif not choice and ASKS.search(words):
            return {"order": ANSWERED.format(name=name), "left": left, "acts": mind.acts(scene, words)}
        elif left == 1:
            clear(scene)
            return {"order": SETTLED.format(name=name) + signs.end(scene), "left": 0, "ends": True}
        elif left == 2:
            return {"order": TURN.format(name=name, turn=_turn(scene, words)), "left": 1}
        else:
            return {"order": ANSWERED.format(name=name), "left": left - 1, "acts": mind.acts(scene, words)}
    elif choice == "WONDER" or yes(TAKES_ON):
        data.update(behind=scene.secret(words), known=0)
        return {"order": UNFOLDS.format(name=name), "unfolds": True, "left": moves(scene), "acts": mind.acts(scene, words)}
    return {"order": FREE.format(name=name) + home(scene), "left": 0, "loose": True, "acts": mind.acts(scene, words)}


def secret(scene, beat: dict, rolls: list[dict]) -> str:
    """What the game master is told of the thing behind the matter, before it turns: whoever has looked, with the dice on their side, finds it by themselves, and from everybody else it is kept back."""
    data, name = scene.party["data"], scene.actor["name"]
    if beat.get("unfolds") or not (behind := data.get("behind")) or data.get("known") or "left" not in beat or "next" in beat:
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


def whispered(scene) -> str:
    """What is said in the land's towns of a way to wake without a sect: the first on the board."""
    way = standing.board(scene)[0]
    return f"{way['title']}, at {way['place']}{', with ' * bool(way['who'])}{way['who']}. {way['about']}"


def evening(scene) -> tuple[str, dict]:
    """The first matter that comes to somebody who has not begun yet, written for just that: the evening before the trial, or somebody who knows how one wakes without a sect."""
    name, seeks = scene.actor["name"], scene.rank == "refused"
    new = mortal.chance.choice(scene.strangers()).rpartition(", ")[0]
    more = drawn(scene.world, scene.land["house"], name, new.partition(",")[0], "Another way" if seeks else "The first evening", way=whispered(scene) if seeks else "")
    return COMES_WITH.format(matter=more["text"], name=name, record=f"{name} has never seen them before: {new}" * seeks), more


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
    clear(scene)
    scene.party["data"].pop("threat", None)
    if more:
        scene.party["data"].update(scene=moves(scene), behind=more.get("behind", ""), known=0, unasked="unasked" in more)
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
    if "sight" in more:
        heaven.remember(scene, more["sight"], "")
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


def onward(scene) -> dict:
    """The player lets time pass until the bell or the next matter."""
    if called(scene):
        return bell(scene)
    (at, when), now = _when(scene), scene.world.now
    text, place, more = _crew(scene) or audience(scene) or hidden.corner(scene) or _matter(scene, "", at)
    day, name = great.coming(scene), scene.actor["name"]
    today = f" Today is {day['name']}, at {day['at']}: {day['about']}" if day and day["left"] == at // DAY - now // DAY else ""
    night = (now - 5 * HOUR) // DAY < (at - 5 * HOUR) // DAY
    dream = tales.dreams(scene) if night else None
    ask = NEXT.format(when=when[0].lower() + when[1:], place=place["name"], about=place["about"], today=today, name=name, dream=dream["ask"] if dream else "", hand=text) + " " + signs.shape(scene, at)
    return {"at": at, "night": night, "dream": dream, "place": place, "head": (f"{dream['told']}\n\n" if dream else "") + f"◇ {when}, {place['name']}", "ask": ask, **more}


def sets_out(scene) -> dict:
    return {"order": REMEMBERS.format(name=scene.actor["name"]), "left": 0}


def hour(scene):
    return "dusk" if scene.land["trial"]["stages"][0]["hour"] == "dusk" else "dawn"


def bell(scene) -> dict:
    """The way to the bell of the trial: the others who take it, and then the last chance to join them."""
    now, name, gate = scene.world.now, scene.actor["name"], scene.world.named(scene.land["gate"], "place")
    start = 18 if hour(scene) == "dusk" else 5
    if scene.place["id"] == gate["id"] and now % DAY // HOUR == start:
        return {"bell": True, "at": now + HOUR, "night": False, "place": gate, "head": "", "ask": LAST.format(name=name, gate=gate["name"].removeprefix("The "))}
    at = now - now % DAY + start * HOUR
    return {"bell": True, "at": at + DAY * (at <= now), "night": at <= now or start == 5, "place": gate, "head": f"◇ At {hour(scene)}, {gate['name']}", "ask": BELL.format(bell=hour(scene), name=name, gate=gate["name"].removeprefix("The "), about=gate["about"], trial=scene.land["trial"]["is"], other=mortal.chance.choice(scene.strangers()))}


def _when(scene) -> tuple[int, str]:
    """When the story goes on. Nobody sleeps through a great day or the hour of a promise."""
    now, dice = scene.world.now, mortal.chance
    day, hour = now - now % DAY, now % DAY // HOUR
    evening, morning, count = (day + 20 * HOUR, "That evening"), (day + 8 * HOUR + DAY * (hour >= 5), "The next morning"), dice.randint(2, 6)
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


def _matter(scene, told: str, at: int, strangers: bool = True) -> tuple[str, dict, dict] | None:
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
    if not promise and one["data"].pop("evening", 0) and scene.rank in ("waiting", "refused"):
        text, more = evening(scene)
        return text, spot, more
    if not promise and not scene.out and (hand := purse.drawn(scene, at, strangers)):
        text = hand["text"]
        if "hand" in hand:
            text = COMES_WITH.format(name=name, matter=text, record="")
        return text, spot, hand
    if not strangers and not promise:
        return None
    if not promise and (sight := heaven.passage(scene, strangers=True)):
        return sight, scene.place, {"sight": sight}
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
        return COMES_WITH.format(matter=more["text"], name=name, record=record), spot, more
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
    if not did and not promise and not scene.out and (not who or world.bond(who["id"], one["id"]) >= 0):
        did = dice.randrange(1, len(mind.HOW))
    how, level = mind.HOW[did], fight.level(who) if who else dice.choices(*danger.FORCED)[0]
    force = FORCE.format(who=called, is_=danger.stands(level), name=name) * (did == 0)
    if not who:
        if force:
            more["threat"] = {"new": [[new, level]], "wants": more["text"]}
        return (HAND if force else COMES_WITH).format(matter=wants(how) + force, name=name, record=f"{name} has never seen them before: {new}"), spot, more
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
    return (HAND if promise or "threat" in more else COMES_WITH).format(matter=matter, name=name, record=record), world.thing(who["place"]) or spot, {**more, "who": who["id"]}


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
        marks += begins(scene, {} if leap.get("bell") else leap)
    tales.dreamt(scene, leap.get("dream"))
    if "promise" in leap:
        promise = world.thing(leap["promise"])
        world.change(promise["id"], data={**promise["data"], "called": world.now})
    return marks


def wakes(scene, marks: list[dict], dawn: str = "", *, arrival=False) -> str:
    """A stranger may bring something on arrival, or one morning in three after the first two."""
    if scene.city.get("title") in scene.world.setting("ruins", []):
        return "They wake among the ruins. The streets are still empty."
    if {"spring", "grove", "vast", "vein"} & scene.place["data"].keys():
        return "They are still here. Show what has changed overnight."
    one, day = scene.actor, scene.world.now // DAY
    called = _crew(scene) or audience(scene)
    if not called and dawn == "then":
        return "Then they do what they have said they would do in the morning."
    strangers = arrival or day > one["at"] // DAY + 2 and hidden.falls(1 / 3)
    if matter := called or _matter(scene, "", scene.world.now, strangers):
        text, place, more = matter
        if "seen" in more:
            scene.on_go(marks, place["name"])
        marks += begins(scene, more)
        return text
    today = ["It is the first morning at school." if one["data"].get("school") == day else "",
             tales.morning(scene), great.page(scene), meets.page(scene), *(row["text"] for row in scene.news()), *scene.corners()]
    return MORNING.format(name=one["name"], today=" ".join(filter(None, today))) + home(scene)


def left(scene, kind: str, told: dict, comes: str) -> int:
    """Only an actual matter or a threat gives an arrival moves of its own."""
    data = scene.party["data"]
    if comes:
        clear(scene)
        return 0 if great.busy(scene) or scene.leads else moves(scene)
    if kind == "open":
        return 3 * len(scene.living) if data.get("scene") else 0
    return told.get("left", data.get("scene", 0)) or (moves(scene) if "threat" in data else 0)


def rung(scene) -> bool:
    """Whether the bell of the trial has been struck, and the character stands before the gate."""
    return scene.rank == "waiting" and scene.place["name"] == scene.land["gate"] and scene.world.now % DAY // HOUR in ((18, 19) if hour(scene) == "dusk" else (5, 6))
