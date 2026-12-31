"""Time belongs to the players. A matter they take up has two or three moves apiece.
They may let it be at any time. Questions and talk between players cost no moves.
"""
from __future__ import annotations

import re
from itertools import takewhile

from . import atlas, bands, book, cargo, cities, danger, dao, days, eyes, fight, forbidden, forming, great, heaven, hidden, inns, jungle, meets, mind, mortal, purse, roads, sagas, sect, signs, standing, tales
from .world import COUNT, DAY, HOUR, named

SKIP = re.compile(r"(?:i )?(?:(?:skip(?: ahead| forward)?(?: in time)?|let time (?:go by|pass))(?: (?:until|till) something happens)?|wait (?:until|till) (?:something happens|the next (?:event|matter)|the bell(?: rings)?|the trial(?: begins)?))", re.I)
ASKS = re.compile(r"\?|\bask", re.I)
NIGHT = re.compile(r"\b(sleep|bed|bunk|nap|(?:rest|wait|stay|lie|sit|meditate|cultivate|rooms?)\b.*?\b(?:until|till|for the (?:bell|morning|night|dawn)))\b", re.I)
DAWN = re.compile(r"\b(?:(?P<stays>for|until|till) (?:the |next )*(?:morning|night|dawn|first light)|in the morning|next (?:morning|day)|at (?:dawn|first light)|tomorrow)\b", re.I)
SITS = re.compile(r"\b(meditat|cultivat|circulat|gather)\w*\b", re.I)
WORKS = re.compile(r"[^.!?]*\b(hours?|day|night|practi[cs]e|cultivat\w*)\b[^.!?]*[.!?]*", re.I)  # a Wheel turns at work, so all that they say of it is the practice
DRILL = re.compile(r"^(?:I )?(?:(?:practi[cs]e|train|work on|drill|spend .*? practi[cs]ing)\b.*?\b(?:breath\w*|qi|sword\w*|guard|footwork|stances?|blade|forms?|meditation|balance|body)|use qi sensing)\b", re.I)
DAILY = re.compile(r"^(?:I )?(?:(write|finish|draft) (?:a |my |the )?letter\b|(?:eat|have|share|take|make|cook|finish) (?:a |my |the |some )?(?:breakfast|lunch|dinner|supper|meal|tea|porridge|rice|gruel)\b)", re.I)
FREE = """Finish what {name} set out to do. Show the result and one usable detail. If they ask how, give that as much attention as they ask for. {length}."""
HOME = """ {name} has never yet seen the place where they will sleep from now on: {mat}. {about} If they arrive here, show them their bed. Daily life here: {custom}."""
MORNING = """{name} wakes, and the day is their own. Show where they are and one thing worth doing here, alone if they wish. Nobody sends for them. 70 to 120 words. Today: {today}"""
UNFOLDS = """{name} has chosen to take this on. First what they do and what comes of it. Let one thing they do or learn here open the way further. Stay with that act and the people involved. 70 to 120 words."""
ANSWERED = """What {name} just did is done in this passage, all of it and with its result. A look, reply or handover takes 40 to 70 words. An ordinary move takes 70 to 120. Tell what changes and why."""
TURN = """Here the matter turns. First show what comes of what {name} just did and why. From that alone, {turn}. Stay with the people and things already here. 70 to 120 words."""
SETTLED = """This is the end of the matter. Show how what {name} just did decides it, who gains or loses by it, and why. Leave {name} free. 70 to 120 words, up to 180 for a lasting change."""
BESIDE = """{name} has turned to {other}, and {other}'s own player answers that. 40 to 70 words, in one paragraph: what {name} does, how it looks to the people around them, and what goes on there meanwhile. Stop before {other} has answered."""
OTHERS = """ {other} is here. Show only their last visible action or words already spoken. Always leave it to their player what {other} says or does next."""
WILL = "{who} answers what was just done: they {how}"
SEES = ("Investigation", "Perception", "Insight")
FOUND = " By that {name} finds out what is behind it all, with their own eyes and wits and before anybody tells them: {behind} Show what gives it away, and then say in plain words what {name} knows by it. Nobody there suspects that they know."
KNOWS = "what is behind it decides it now: {behind}. {name} has found that out by themselves and nobody there suspects it, so for once they know more than everybody they have before them"
HIDDEN = " What {name} does not know: {behind} Keep it back in this passage, unless they go looking for it themselves."
TESTED = "it puts to the test what {name} is, which nobody there knows of: {said}. What is easy here, and pays, is the very opposite: somebody who {other}. If they stay true to themselves now, it costs them something dear"
BEHIND = "what is behind it comes out, by what somebody says or by what {name} gets to see, so plainly that nobody could miss it: {behind}. If {name} knows that already, somebody acts on it now"

NEXT = """The story goes on {when}: {place}. {about}{today} One sentence tells how {name} has passed the time until then, with sleep, chores, a walk or a long wait, and what brings them here; it speaks of no money and no deed, for the player had no say in it.{dream} {hand}"""
COMES_WITH = """First finish what brought {name} here. Show why they meet this on the way they chose: {matter} Leave the choice to stop or pass by to them. 70 to 120 words.
{record}"""
HAND = """Begin with the deed or tie that brings this to {name} now, and say what comes of it: {matter} Let them answer for themselves. 70 to 120 words.
{record}"""
AUDIENCE = """Then comes something that {name} will remember: since they have risen in the {sect}, whoever rules it wants to see them, for the first time. It happens like this, and you leave nothing of it out: {matter}
What everybody there knows of {who}: {fame}
Tell it for somebody who has never heard of any of it, in short paragraphs, 130 to 180 words together. First how {name} is sent for, what the others do when they hear it, and who {who} is: one deed of theirs that everybody knows, told outright. Then what {who} is doing when {name} comes in, and what it is like to be looked at by them. Then the matter: {who} says outright and in plain words what has happened, what is to be decided and why, and what follows either way. All that {who} says above is said by {who} and by nobody else. Stop before {name}, who is "you", answers.
{record}"""
REMEMBERS = """Write how {name}, who is "you", remembers that waking, out on the road and months later, and what they have learned to do with it since. 70 to 120 words, in short paragraphs. It is over and lies behind them; stop in the present, on the road."""
HUNTED = "{who}, {is_}, has come for {name}. This lies between them: {why}. They want no money and no apology for it.{more} Nobody here will step in between, and it is plain how strong they are. Nobody strikes yet."
BRINGS = " This time they have brought somebody: {new}, {is_}."
ECHOES, SINCE = 1 / 3, 5 * DAY
SEEN = """Show {name} where they are and one thing they can do here alone. Then this comes up nearby: {matter}{tie} They can take it up or walk past, and nobody presses them. 70 to 120 words in all.
{record}"""
TIE = " It has come about because of something in {name}'s own life: {own} Say in one plain sentence how the one has led to the other."
ECHO = """{ago} days ago this happened: {event} It has gone on since then without {doer}. Somebody has lost by it, or lives on it, or has done the same after them, and out of that has come one thing that {who} wants of {other} right now. Make it something definite, with a price for {other} on either side. Show the link with that deed."""
ROOTS = "it goes back to something that {doer} was in {ago} days ago. {event}"
OWED = "the time is up for a promise. {promise}. {who} has come about it, and they {how}."
LATER = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six"}  # days

BELL = """The time passes in a sentence. Then the {gate}, a little before {bell}, where {name} stands among the others who have come for the trial, {trial}. {about} Show them in two or three sentences, and one of them close up, who says something to {name} that shows what they would do to get through: {other}. Then the bell is struck, and the first ones start. 70 to 120 words, in short paragraphs. {name} is "you" and has not moved yet; stop there."""
LAST = """That is over as well. The others have gone ahead, and it is quiet. Whoever keeps the {gate} has a hand on it and asks {name}, before everybody who is still there: now, or tomorrow with the next ones? 40 to 70 words, in one paragraph. Stop before {name}, who is "you", answers."""
ANSWERS = """It is {name}'s turn now, whose player reads this too: "I" is {name} in all four lines. {asker} has just turned to {name}: "{words}" Every line is what {name} says or does back to {asker} about just that, and says it outright: the truth, a lie, a refusal, a price for it, or a hand on their arm."""
BEGIN = "I go to the gate and take the trial."

ARRIVALS = {"homeward", "sleep", "gate", "cross", "travel", "walk", "fathom", "track", "roam", "camp", "leave", "gather", "quit", "part"}
FINISHED = ARRIVALS | {"spar", "course", "homework", "work", "routine", "cultivate", "visit", "rest", "buy", "sell", "read", "practise", "eat", "fight", "challenge", "errand", "climb", "vow", "bouts", "sale", "war", "yard", "stone", "hall", "sign", "cave", "door", "trace", "accuse", "side", "chore", "pupil", "petition", "hearing", "cut", "deal"}


def free(scene) -> bool:
    """Whether everybody here can let the time go by."""
    return not (scene.actor["state"] == "dead" or scene.party["data"].get("scene") or scene.leads or scene.stays or great.busy(scene)
                or {"fight", "threat", "mercy", "prey"} & scene.party["data"].keys()
                or any(one["data"]["trial"] in ("climbing", "weighing", "offered") or {"storm", "dying", "open"} & one["data"].keys() for one in scene.living))


def mat(scene) -> dict | None:
    """Where the new pupil sleeps, until they have seen it for themselves."""
    if sect.home(scene) and not sect.of(scene.actor).get("home"):
        return scene.world.named(scene.land["standing"]["disciple"]["mat"], "place")


def home(scene, words: str) -> str:
    if not (place := mat(scene)) or not (place["name"].lower() in words.lower() or re.search(r"\b(bed|bunk|dormitory|lodgings?|quarters|sleep)\b", words, re.I)):
        return ""
    house, one = standing.of(scene), scene.actor
    due = purse.first(one) * purse.SEASON // DAY - scene.world.now // DAY
    share = purse.DUES + sect.of(one)["court"] * purse.RANK
    lesson = tales.morning(scene, max(scene.world.now // DAY, one["data"].get("school", 0)))
    custom = (f"up before dawn, the morning lesson is open to them ({lesson}); books at {house['books']}; "
              f"{house['errands']} from {house['clerk']} at {house['at']}, paid in {house['unit']}, {sect.OWED} services in {sect.MONTH} days; "
              f"each {purse.SEASON // DAY} days, living costs, care of gear and {share:.0%} of earnings for the house, first due in {due} days")
    return HOME.format(name=one["name"], mat=place["name"], about=place["about"], custom=custom)


def called(scene) -> bool:
    """Whether the bell of the trial is still to be struck for them. From another town it is out of reach."""
    return scene.rank == "waiting" and not atlas.where(scene)


def eligible(scene) -> bool:
    """A candidate can come back for another bell."""
    return scene.rank in ("waiting", "refused") and not atlas.where(scene)


def entries(scene, words):
    """Rest, a night's lodging, or an actual period of cultivation."""
    from .nearby import Entry
    if not scene.leads and (NIGHT.search(words) or DAWN.search(words) and not 4 * HOUR <= scene.world.now % DAY < 10 * HOUR):
        bed = "Quiet chamber" if re.search(r"quiet|chamber|undisturbed", words, re.I) else "Private room" if re.search(r"room|inn", words, re.I) else "Common floor" if "floor" in words.lower() else ""
        inn = next((name for name, row in inns.near(scene).items() if row["kind"] == "inns" and roads.called(name, words)), "")
        dawn = list(DAWN.finditer(words))
        when = "then" if any(not one["stays"] for one in dawn) else "until" if dawn else ""
        yield Entry("sleep", "Spend the night", terms=bed, place=inn, value=f"{bed} | {inn} | {when}", code="SLEEP",
                    direct=bool(re.fullmatch(r"(?:i )?(?:(?:go|head|return)(?: back)? (?:to|for) (?:my |the )?(?:room|bed|bunk|mat|lodgings|dormitory) and )?(?:go to )?sleep(?: (?:until|till) (?:dawn|morning))?", words.strip(" .!"), re.I)))
    if scene.leads and not forbidden.inside(scene):
        return
    work = jungle.practices(scene, scene.actor)
    drill = DRILL.search(words) and not (work or scene.leads or ASKS.search(words) or scene.out)
    if not work and not scene.leads and (drill and not fight.level(scene.actor) or DAILY.search(words)):
        yield Entry("routine", words, direct=True)
        return
    if not drill and not (WORKS if work else SITS).search(words):
        return
    said = re.search(rf"\b(\d+|{'|'.join(COUNT)}) hours?\b", words.lower())
    hours = standing.SITS if re.search(r"\b(all|whole|spend the) day\b", words.lower()) else max(1, int(COUNT.get(said[1], said[1]))) if said else 2
    about, mulls = {*re.findall(r"\w{4,}", words.lower())}, scene.actor["data"].get("mulls", [])
    turns = max(mulls, key=lambda one: len(about & {*re.findall(r"\w{4,}", one["what"].lower())}), default={"key": ""})
    for wheel, name in (work or {"": "Cultivate or meditate now"}).items():
        yield Entry("cultivate", name, terms=f"{hours} hours", closed="no hours left today" if standing.left(scene.actor) <= 0 else "",
                    code=wheel or "SIT", direct=bool(drill), value=f"{hours} | {turns['key']}" + (f" |  | {wheel}" if wheel else ""))


def spar(scene, marks, _):
    """Go to the yard by choice. Nobody comes looking for the player."""
    one, world = scene.actor, scene.world
    yard = standing.of(scene)["bouts"]["at"]
    scene.on_go(marks, yard)
    partners = standing.company(scene, [fight.level(one)], pupils=True)
    if not partners:
        return None, f"({one['name']} asks for a friendly bout at {yard}. Nobody of their level takes it up.)"
    peer, = partners
    scene.learns(peer["id"])
    world.change(peer["id"], place=scene.place["id"])
    scene.on_time(marks, "1 hour")
    return None, f"(An hour on the practice floor against {peer['name']}. A friendly bout. Stop before the first blow.) " + fight.begins(scene, [[one], [peer]], "bout", told=True)


def inquire(scene, marks, event):
    """Trace a public story here. A visit to its source is a separate choice."""
    world = scene.world
    row = world.one("SELECT text,place FROM event WHERE id=?", event)
    people = world.rows("SELECT id,name FROM thing JOIN part ON thing.id=part.thing WHERE event=? AND kind='person' AND state=''", event)
    witness = next((p for p in people if named(p["name"], row["text"])), None)
    where = world.thing(row["place"])["name"]
    world.learns([scene.actor["id"]], row["place"])
    scene.on_time(marks, "20 minutes")
    if witness:
        world.learns([scene.actor["id"]], witness["id"])
    lead = f"{witness['name']} was there." if witness else f"Ask at {where} for someone who saw it."
    scene.account = f"At {scene.place['name']} you spend twenty minutes tracing the story. “{row['text']}”\n\n{lead}"
    return None, scene.account


def routine(scene, marks, words):
    meal = DAILY.search(words)
    result = "Practice finished" if not meal else "Letter ready to send" if meal[1] else "A full meal"
    scene.on_time(marks, "1 hour")
    if meal and meal[1]:
        scene.on_item(marks, "Letter", words, scene.actor["name"])
    marks.append({"type": "done", "text": result + " · 1 hour"})
    return None, f"(One hour later. {result}. Show it finished in one short paragraph.)"


def talk(scene, other):
    return {"order": BESIDE.format(name=scene.actor["name"], other=other["name"]), "left": scene.party["data"].get("scene", 0), "next": other["id"]}


def moves(scene) -> int:
    return mortal.chance.choice((2, 3, 3)) * len(scene.living)


def clear(scene):
    data = scene.party["data"]
    data["scene"] = 0
    for key in ("behind", "known", "hand"):
        data.pop(key, None)


def beat(scene, words: str, turns: bool) -> dict:
    """A question costs no move. Only a player who takes something on begins a matter."""
    data, name = scene.party["data"], scene.actor["name"]
    if "prey" in data or scene.city.get("title") in scene.world.setting("ruins", []):
        return {"order": ANSWERED.format(name=name), "left": 0}
    left, offered = data.get("scene", 0), scene.offered()
    choice = offered.get("ways", {}).get(words)
    if left:
        if choice == "AWAY" or turns:
            clear(scene)
        elif not choice and ASKS.search(words):
            return {"order": ANSWERED.format(name=name), "left": left, "brief": True, "acts": mind.acts(scene, words)}
        elif left == 1:
            clear(scene)
            return {"order": SETTLED.format(name=name) + signs.end(scene), "left": 0, "ends": True}
        elif left == 2:
            return {"order": TURN.format(name=name, turn=_turn(scene, words)), "left": 1}
        else:
            return {"order": ANSWERED.format(name=name), "left": left - 1, "acts": mind.acts(scene, words)}
    elif turns or choice == "WONDER" and scene.secret(words):
        data.update(behind=scene.secret(words) or data.get("behind", ""), known=0)
        return {"order": UNFOLDS.format(name=name), "unfolds": True, "left": moves(scene), "acts": mind.acts(scene, words)}
    data.pop("behind", None)
    brief = bool(ASKS.search(words) or re.match(r"(I )?(look|glance|watch|listen|inspect|examine|say|tell|reply|hand|give)\b", words, re.I))
    length = "One short paragraph, 40 to 70 words"
    return {"order": FREE.format(name=name, length=length) + home(scene, words), "left": 0, "loose": True, "brief": brief, "acts": mind.acts(scene, words)}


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
    since = [line["text"] for line in takewhile(lambda line: line["kind"] != "gm", reversed(scene.lines)) if line["kind"] == "note" and (line["data"] or {}).get("type") == "go"]
    where = lambda one: (f"Since that passage {one['name']} has gone, and what they held went with them." if any(text.startswith(one["name"]) for text in since)
                         else f"{one['name']} is not here." if named(one["name"], words.title()) and not eyes.together(scene.actor, one) else "")
    return "\n".join(f"({text} Tell this passage without them.)" for one in scene.world.things("kind='player' AND state=''") if one["id"] not in scene.ids and (text := where(one)))


def _turn(scene, words: str) -> str:
    """The thing they pursued, the way they have lived or the person they addressed."""
    if behind := scene.party["data"].pop("behind", ""):
        found = scene.party["data"].get("known")
        return (KNOWS if found else BEHIND).format(name=scene.world.thing(found or scene.actor["id"])["name"], behind=behind.rstrip("."))
    if other := dao.tried(scene):
        said = scene.actor["data"].get("dao", "").rstrip(".") or f"somebody who, whenever it counted, {dao.WAYS[dao.nature(scene.actor)][1]}"
        return TESTED.format(name=scene.actor["name"], said=said, other=dao.WAYS[other][1])
    for one in mind.around(scene, words):
        if named(one["name"], words.title()):
            how = mind.will(scene, one, words)
            if how == mind.HOW[0]:
                scene.party["data"].setdefault("threat", {"who": one["id"]})
            return WILL.format(who=one["name"], how=how)
    return "show what has changed and what that makes possible"


# From one matter to the next

def drawn(world, key: str, name: str, who: str, *parts: str, town: str = "", near: set | None = None) -> dict:
    """A matter from one of these parts that has not happened in any world yet, and what is behind it. One that is told of a town happens ``near`` it."""
    local = cities.get(key.partition("/")[0], town).get("matters")
    if local and hidden.falls(1 / 2) and (text := world.fresh.unheard(list(local))):
        ways = local[text]
    else:
        if key.partition("/")[0] == "ocean" and "The road" in parts:
            parts += ("The wild",)  # between two harbours there is nothing but the sea
        fits = lambda row: near is None or row[0] not in ("A town", "The road", "The wild") or atlas.fits(key.partition("/")[0], row[1], near)
        _, text, ways = world.fresh.take(key, mortal.chance.choice([row[0] for row in book.matters(key) if row[0] in parts and fits(row)]), fits)
    told, behind = (words.format(who=who, name=name) for words in (text, mortal.chance.choice(ways)))
    return {"text": told[0].upper() + told[1:], "behind": behind}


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
        scene.party["data"].update(scene=0 if more.get("unasked") else moves(scene), behind=more.get("behind", ""), known=0)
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
    return [forming.shows(scene.actor, more["form"])] if "form" in more else []


def _crew(scene):
    if more := bands.brews(scene):
        return HAND.format(matter=more["text"], name=scene.actor["name"], record=bands.page(scene)), scene.place, more


def onward(scene) -> dict:
    """The player lets time pass until the bell or the next matter."""
    if called(scene):
        return bell(scene)
    (at, when), now = _when(scene), scene.world.now
    text, place, more = _crew(scene) or audience(scene) or hidden.corner(scene) or _matter(scene, at)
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


def at_bell(scene) -> int:
    """The stroke itself, common to everyone who comes within the hour."""
    now, start = scene.world.now, 18 if hour(scene) == "dusk" else 5
    at = now - now % DAY + start * HOUR
    return at + DAY * (now >= at + 2 * HOUR or scene.rank == "refused" and now >= at)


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


def _own(scene) -> str:
    """Something of this character's own that a matter drawn by lot can come from: a late deed, somebody who remembers them, or what sent them here."""
    world, one = scene.world, scene.actor
    deeds = world.rows("SELECT e.text FROM event e JOIN part p ON p.event=e.id WHERE p.thing=? ORDER BY e.at DESC LIMIT 3", one["id"])
    minds = world.rows("SELECT t.name || ' remembers: ' || b.why text FROM bond b JOIN thing t ON t.id=b.person WHERE b.toward=? AND t.kind='person' AND t.state='' ORDER BY b.rowid DESC LIMIT 3", one["id"])
    return mortal.chance.choice([*(row["text"] for row in (*deeds, *minds)), one["data"]["reason"]]).rstrip(".") + "."


def _echo(scene, who: str, other: str) -> dict | None:
    """Something this character did days ago, and what has come of it since."""
    world, used = scene.world, scene.actor["data"].setdefault("echoes", [])
    old = [row for row in world.rows("SELECT e.id,e.at,e.text,t.name doer FROM event e JOIN part p ON p.event=e.id JOIN thing t ON t.id=p.thing WHERE t.id=? AND e.region=? AND e.at<? AND instr(e.text,t.name)", scene.actor["id"], scene.party["region"], world.now - SINCE) if row["id"] not in used]
    if not old:
        return None
    was = max(mortal.chance.sample(old, min(4, len(old))), key=lambda row: len(row["text"]))  # the longest tells of a deed, and the shortest only that they came or went
    used.append(was["id"])
    told = {"doer": was["doer"], "who": who, "other": other, "ago": LATER.get(ago := (world.now - was["at"]) // DAY, str(ago)), "event": was["text"].rstrip(".") + "."}
    return {"text": ECHO.format(**told), "behind": ROOTS.format(**{**told, "ago": told["ago"].lower()})}


def _matter(scene, at: int, strangers: bool = True) -> tuple[str, dict, dict] | None:
    """A consequence of this character's deeds, or something they can walk past."""
    world, one, spot = scene.world, scene.actor, scene.place
    name = one["name"]
    if hunter := danger.hunts(scene):
        foe, new = hunter["who"], hunter["new"]
        text = HUNTED.format(who=foe["name"], is_=danger.stands(fight.level(foe)), name=name, why=foe["why"].rstrip("."), more="".join(BRINGS.format(new=line, is_=danger.stands(level)) for line, level in new))
        return HAND.format(matter=text, name=name, record=scene.person(foe, True)), spot, {"threat": {**hunter, "who": foe["id"]}}
    if (promise := _due(scene, at)) and (who := days.between(world, promise)) and "being" in who["data"]:
        how = mind.HOW[mind.toward(scene, who, "asking")]
        matter = OWED.format(promise=f"{promise['name']}: {promise['about']}", who=who["name"], how=how)
        return HAND.format(matter=matter, name=name, record=scene.person(who, True)), spot, {"promise": promise["id"], "who": who["id"]}
    if form := forming.stirs(one, world.bodies):
        return forming.told(one, form), spot, {"form": form, "unasked": True}
    if not scene.out and (hand := purse.drawn(scene, at, strangers)):
        return HAND.format(name=name, matter=hand["text"], record=""), spot, hand
    if not strangers:
        return None
    if sight := heaven.passage(scene, strangers=True):
        return sight, spot, {"sight": sight, "unasked": True}
    first, second = scene.strangers(2)
    called, other = first.partition(",")[0], second.partition(",")[0]
    tie = TIE.format(name=name, own=_own(scene))
    if hidden.falls(1 / 4) and (meeting := sagas.meet(scene, called, at)):
        more, person = meeting
        if person:
            more["who"] = person["id"]
        record = scene.person(person, True) if person else first
    else:
        here = "The wild" if atlas.where(scene).get("wild") else "The road" if scene.out else "The sect" if world.thing(world.town(spot["id"]))["name"] == scene.land["sect"] else "A town"
        if more := hidden.falls(ECHOES) and _echo(scene, called, other):
            tie = ""  # that is a deed of theirs already
        more = more or drawn(world, scene.land["house"], other, called, here, town=cities.here(scene).get("name", ""), near=atlas.near(scene))
        record = f"{first}\n{second}"
    return SEEN.format(name=name, matter=more["text"], tie=tie, record=record), spot, {**more, "unasked": True}


def go(scene, leap: dict) -> list[dict]:
    """Let the time go by and be there. Returns what the player should be told."""
    world, marks = scene.world, []
    at = max(leap["at"], world.now)  # what went wrong may have cost more hours than were to go by
    if leap["night"]:
        scene.on_rest(marks, "long")
    world.set("clock", at)
    if "hidden" in leap:
        scene.learns(hidden.lies(scene, leap["hidden"], atlas.spot(scene), near=True))
    if leap["place"] != scene.place:
        scene.on_go(gone := [], leap["place"]["name"], leap["place"]["about"])
        marks += [mark for mark in gone if mark["type"] != "go"]
    if "search" not in scene.party["data"].get("threat", {}):
        marks += begins(scene, {} if leap.get("bell") else leap)
    tales.dreamt(scene, leap.get("dream"))
    if "promise" in leap:
        promise = world.thing(leap["promise"])
        world.change(promise["id"], data={**promise["data"], "called": world.now})
    return marks


def wakes(scene, marks: list[dict], dawn: str = "", *, arrival=False) -> str:
    """Keep an arrival or a new day free unless something already on foot has come due."""
    if scene.city.get("title") in scene.world.setting("ruins", []):
        return "They wake among the ruins. The streets are still empty."
    if {"spring", "grove", "vast", "vein"} & scene.place["data"].keys():
        return "They are still here. Show what has changed overnight."
    one, day = scene.actor, scene.world.now // DAY
    called = _crew(scene) or audience(scene)
    if not called and dawn == "then":
        return "Then they do what they have said they would do in the morning."
    if matter := called or _matter(scene, scene.world.now, arrival):
        text, place, more = matter
        if "seen" in more:
            scene.on_go(marks, place["name"])
        marks += begins(scene, more)
        return text
    today = ["It is the first morning at school." if one["data"].get("school") == day else "",
             tales.morning(scene), great.page(scene), meets.page(scene), *scene.corners()]
    return MORNING.format(name=one["name"], today=" ".join(filter(None, today)))


def left(scene, kind: str, told: dict, comes: str) -> int:
    """Only an actual matter or a threat gives an arrival moves of its own."""
    data = scene.party["data"]
    if comes:
        clear(scene)
        return 0 if great.busy(scene) or scene.leads else moves(scene)
    if kind == "open":
        return 3 * len(scene.living) if data.get("scene") else 0
    return told.get("left", data.get("scene", 0)) or (moves(scene) if "threat" in data else 0)
