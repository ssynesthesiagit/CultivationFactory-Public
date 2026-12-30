"""Life in the house that has taken a character in: its ranks, its months, its masters, and the day on which it calls somebody to account.

A disciple owes the house three services in every month: turns of duty, work from the board, or what their master asks. Whoever has done
them is paid when the month is over. Whoever has not, or gives a duty up, or is caught with what stood on a shelf, or breaks the law of
the house before others, is called to account sooner or later, and what comes of that goes from a fine to the gate. A master is won by
work under their eyes, teaches a pupil at every level, asks for something in every season, forbids one thing, and speaks for the pupil.
The texts are in ``regions/*_sect.md``. The game settles all of it, and the game master tells it.
"""
from __future__ import annotations

from functools import lru_cache
import random
import re

from . import book, courses, dao, houses, mortal, scars
from .world import DAY, clock_label, counted, named

MONTH, OWED = 30, 3  # days, and how many services a disciple owes in them
COSTS = {"pill": 25, "reading": 5, "chamber": 25}  # in merit, where a house asks nothing else
STIPEND, CHAMBER, DIE = (10, 50, 150), (1, .6, .2), (6, 8, 10)  # by rank: what a month brings, how much of the price a night in the chamber costs, and how much weight a petition has
RAISED = ((3, 8), (7, 25))  # what it takes to be tried for the next rank: a level, and services
SURE = 5  # who has come this far without the services is tried as well
AGAIN, WAITS, CALLS, ASKS_IN = 15, 15, 5, 10  # days until one may be tried or may ask a master again, until a master asks for something else, until when one has to answer, and between two petitions
CALLED = 2  # so much has to be written down against somebody before they are called
FINE, WORK = 25, 5  # merit, and days
HARD = {"argue": ("Persuasion", 10), "lie": ("Deception", 12)}  # what it is rolled with, and against what: 2 more for everything that is written down
STEPS = ("", "fine", "work", "pain", "shame", "out")
PLEAS = {"own": ("Own up", "owns up to all of it, and says nothing for themselves"), "argue": ("Argue", "says how it came about, and what speaks for them"), "lie": ("Lie", "says that it was not so")}
ASKED = {"medicine": "to be seen by the physician", "leave": "for leave", "backup": "for help with the next duty", "archive": "to be let in to the books"}

CALL = "Word has come from the {sect}, by whoever carries such things there, and it is said so that others hear it: {name} is to stand before {judge} within {days} days and answer for this: {what}. How such a thing ends is told in low voices."
GONE = "Word has come from the {sect}. {judge} has waited for {name}, and has settled it without them. {out} {name} is one of theirs no longer, and people here already know it."
LOST = "{master} is no longer {name}'s master. {leaves}"
CHORE = """({name} has done a turn of duty: {title}, at {place}, {hours} hours of it. {about} {came}{seen} It is {when}. Write the work in two or three sentences, what it does to the hands or the back, and then this one thing close up. 100 to 160 words.)"""
SEEN = (" {who} has seen it and thinks the worse of {name} for it.", " {who} has seen how {name} works, and thinks the better of them for it.")
HEARING = """({name} stands before {judge}, at {at}, to answer for this: {what}. How it is done there: {how} {name} {plea}{held}.{speaks} So it ends: {ends} It is {when}. Write all of it, with who has come to look on, what {judge} says, and how it ends. 160 to 240 words.)"""
FREE = "{judge} lets {name} go, and what was written down is struck out."
PUPIL = """({name} has gone to {master}, at {place}, and has asked to be taken as a pupil. Whom {master} takes: {takes} {came} It is {when}. Write how it was asked, what {master} looked at before they answered, and the answer.)"""
TAKEN = "{master} takes them. In {master}'s own words: \"{says}\" A pupil of {master} may never do this, and {name} is told so to their face: {forbids}"
NOT_TAKEN = "{master} does not take them, and says why in one sentence that {name} will still hear tonight."
PETITION = """({name} has handed in a petition at {at}, {asked}, and has waited an hour for the answer. {came} It is {when}. Write who read it and how long they took over it, and what the answer was. 100 to 140 words.)"""
QUIT = """({name} has given back what belongs to the {sect} and has walked out by its gate for good. From now on they stand alone, and whoever cultivates alone is hunted. It is {when}. Write what they had to lay on the table, who saw them go, what one of them said, and the road outside.)"""
PAGE = """{name} IN THE {sect}: {rank}. What goes with it: {rights} Ranks, stipends, masters, hearings and who is put out are settled by the game when the player asks for it by a button. Until then people talk of them, and nobody grants, takes or promises any."""
BREACH = """BREACH | {who} | what they did, as in: struck a cook (only if {name} did something in this passage, before somebody who will say so, for which a disciple has to answer: struck or robbed one of their own, or broke its one law, "{law}"{or_})"""

FITS = """You know what a master looks for in a pupil, and what somebody has done when it counted. Say whether the master would see it in them.
FITS: one of the deeds at least is of that kind, in its spirit, though it happened elsewhere and to other people.
AGAINST: the deeds show the opposite of it.
NEITHER: they say nothing about it.

""" + "\n\n".join(f"What the master looks for: {takes}\nWhat the other has done: {deeds}\nAnswer: {verdict}" for takes, deeds, verdict in (
    ("Somebody who puts the ladder back where it was.", "stayed behind to sweep up the glass; told the miller that the sack had a hole", "FITS"),
    ("Somebody who puts the ladder back where it was.", "ran off with the boat before anybody was awake; let the porter take the blame", "AGAINST"),
    ("Somebody who puts the ladder back where it was.", "jumped the wall first; asked the widow about her son", "NEITHER"),
    ("Whoever laughs when the kettle boils over on them.", "made a joke of the broken wrist so that the child stopped crying", "FITS"),
    ("Whoever laughs when the kettle boils over on them.", "nothing yet", "NEITHER"),
    ("A pupil who will not drink before the horses have.", "gave the last of the water to a dog; paid for the cart themselves", "FITS"),
    ("A pupil who will not drink before the horses have.", "took the bread out of the boy's hand", "AGAINST")))
VERDICT = 'root ::= "FITS" | "AGAINST" | "NEITHER"'
EASIER = {"FITS": 4, "AGAINST": -4, "NEITHER": 0}


@lru_cache(maxsize=None)
def texts(key: str) -> dict:
    """What the file of a land says about its house, or a house's own page."""
    parts = houses.page(key)
    rows = lambda part: [(title, *text.strip().split("\n")) for title, text in re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", parts[part], re.M | re.S)]
    said = lambda lines: {key: text for key, _, text in (line.removeprefix("- ").partition(": ") for line in lines)}
    masters, (court, how, *steps) = [], rows("Called to account")[0]
    for name, where, about, *lines in rows("Masters"):
        place, way, level = where.split(" | ")
        masters.append({"name": name, "place": place, "way": way, "level": int(level), "about": about, "course": courses.read(key).get(name), **{key.lower(): text for key, text in said(lines).items()}})
    turns = []
    for title, where, about, good, bad in rows("Turns"):
        place, hours, skill = where.split(" | ")
        turns.append({"title": title, "place": place, "hours": int(hours), "skill": skill, "about": about, "came": (bad.removeprefix("- "), good.removeprefix("- "))})
    return {"ranks": [dict(zip(("name", "wears", "rights", "raised"), row)) for row in rows("Ranks")], "masters": masters, "turns": turns,
            "tests": list(book.work(parts["Tests"]).values()), "asks": list(book.work(parts["Asks"]).values()),
            "court": {**dict(zip(("name", "judge", "they"), court.split(" | "))), "how": how, **said(steps)}}


def gates() -> list[dict]:
    """For the front page: the lands where one can be born, and in each the houses whose trial one can take, its own first."""
    gate = lambda land: {**{key: land[key] for key in ("house", "sect", "order", "size", "known", "entry", "creed", "law")}, "town": land["map"]["town"], "trial": land["starts"]["trial"], "head": {key: land["head"][key] for key in ("name", "title", "fame")},
                         "ways": [each["way"].removeprefix("Way of ") for each in texts(land["house"])["masters"]]}
    return [{**{key: mortal.region(land)[key] for key in ("key", "name", "native", "hanzi", "line", "tribe", "tribes", "starts")}, "houses": [gate(mortal.region(each)) for each in (land, *houses.every(land))]} for land in mortal.LANDS]


# What a disciple is

def enters(world) -> dict:
    """The place that somebody has in the house from the day on which it takes them in."""
    return {"joined": world.now // DAY, "court": 0, "services": 0, "month": [world.now // DAY + MONTH, 0], "turns": [0, []], "faults": [], "judged": 0, "called": 0, "tested": 0, "asked": 0, "reads": 0, "eased": 0, "master": None, "refused": {}}


def of(one: dict) -> dict | None:
    """The place that a character has in a house, wherever they are."""
    return one["data"].get("house")


def _texts(one: dict) -> dict:
    return texts(one["data"]["sect"])


def rank(one: dict) -> dict:
    return _texts(one)["ranks"][of(one)["court"]]


def stands(one: dict) -> dict:
    """What is different about a disciple who has been raised: what they are called and what they wear, and what things cost them."""
    has, land = of(one), mortal.region(one["data"]["sect"])
    costs = land["standing"]["disciple"].get("costs", COSTS)
    grown = {"is": f"{rank(one)['name']} of the {land['sect']}, in {rank(one)['wears']}", "wears": rank(one)["wears"]} if has["court"] or "school" in one["data"] else {}
    return grown | {"costs": costs | {"chamber": round(costs["chamber"] * CHAMBER[has["court"]])} | ({"reading": 0} if has["reads"] else {})}


def home(scene, one: dict | None = None) -> bool:
    """Whether they are in the house they belong to, or in the town below it."""
    world, land = scene.world, scene.land
    return mortal.rank(one or scene.actor, land) == "disciple" and world.town(scene.place["id"]) in {world.town(world.named(place, "place")["id"]) for place in (land["standing"]["disciple"]["at"], land["start"])}


def serves(one: dict) -> None:
    """They have done something for the house."""
    has = of(one)
    has["services"] += 1
    has["month"][1] += 1


# What is written down against somebody

def fault(one: dict, marks: list[dict], what: str, weight: int = 1) -> None:
    of(one)["faults"].append([what, weight])
    marks.append({"type": "odds", "text": f"It is written down against {one['name']}: {what}"})


def breach(scene, marks: list[dict], whose: str, what: str) -> None:
    """The passage has shown the character breaking a law of the house, or doing what their master forbids."""
    one, what = scene.actor, what.removeprefix(scene.actor["name"]).strip(" .")
    if (master := _master(scene.world, one)) and set(whose.split()) & set(master["name"].split()):
        scene.world.feels(master["id"], one["id"], -2, f"did what a pupil of theirs may never do: {what}")
        marks.append({"type": "odds", "text": f"{master['name']} will hear of it: {what}"})
    else:
        fault(one, marks, what[:1].lower() + what[1:])


def caught(scene, marks: list[dict], name: str) -> None:
    """Something has gone from the shelf of the house without being paid for, and every second time somebody has seen who had it."""
    if home(scene) and mortal.chance.random() < 1 / 2:
        fault(scene.actor, marks, f"took this from the shelf without paying: {name}", 3)


def _step(has: dict, more: int = 0) -> int:
    """How far it goes with them, if nothing they say changes it."""
    return min(5, sum(weight for _, weight in has["faults"]) - 1 + has["judged"] + more)


def _what(has: dict) -> str:
    return "; ".join(what for what, _ in has["faults"])


def _judge(scene, one: dict) -> str:
    judge = _texts(one)["court"]["judge"]
    return f"whoever has taken over from {judge}" if (scene.world.named(judge, "person") or {"state": ""})["state"] else judge


def _news(one: dict, text: str) -> None:
    """Something that the next passage has to tell."""
    one["data"]["word"] = [*one["data"].get("word", []), text]


def tells(scene) -> str:
    """What has come for the character since the last passage, for the game master."""
    return f"({' '.join(word)} Bring it into this passage, close and concrete, and stop before {scene.actor['name']} answers.)" if (word := scene.actor["data"].pop("word", None)) else ""


def goes_on(scene) -> list[dict]:
    """What the days bring for whoever belongs to a house: the end of a month, a master who waits for something or has had enough, and a call to account.
    Nothing of it comes in the middle of an errand, and nobody is called who is far from the house. Returns what each of them should be told."""
    today, out = scene.world.now // DAY, []
    for one in scene.living:
        if not (has := of(one)) or scene.leads or {"storm", "dying"} & one["data"].keys():
            continue
        marks, short = [], []
        while today >= has["month"][0]:
            until, done = has["month"]
            has["month"] = [until + MONTH, 0]
            if done >= OWED:
                has["judged"] = max(0, has["judged"] - 1)
                scene.on_merit(marks, one["name"], f"+{STIPEND[has['court']]} merit", "for a month of service")
            else:
                short.append(done)
        for done in dict.fromkeys(short):  # whoever was away for long hears it once
            months = short.count(done)
            fault(one, marks, f"did {('none', 'one', 'two')[done]} of the three services owed in a month" + (f", {counted(months)} months in a row" if months > 1 else ""), months)
        if has["master"]:
            _waits(scene, marks, one, today)
        late = has["called"] and today >= has["called"]
        if late:
            fault(one, marks, "did not come when called", 2)
            has["called"] = 0
        if late and _step(has) >= 5:
            _news(one, GONE.format(sect=mortal.region(one["data"]["sect"])["sect"], judge=_judge(scene, one), name=one["name"], out=_texts(one)["court"]["out"]))
            _out(scene, marks, one)
        elif not has["called"] and sum(weight for _, weight in has["faults"]) >= CALLED and home(scene, one):
            has["called"] = today + CALLS
            _news(one, CALL.format(sect=mortal.region(one["data"]["sect"])["sect"], name=one["name"], judge=_judge(scene, one), days=CALLS, what=_what(has)))
            marks.append({"type": "odds", "text": f"{one['name']} is called before {_judge(scene, one)}, and has {CALLS} days to come"})
        out += [{**mark, "who": one["id"]} for mark in marks]
    return out


def _out(scene, marks: list[dict], one: dict) -> None:
    """From now on they belong to no house. Their name there, their merit and their room are gone, and people talk."""
    world, data, house = scene.world, one["data"], mortal.region(one["data"]["sect"])
    sect, land = house["sect"], house["key"]
    if master := _master(world, one):
        world.feels(master["id"], one["id"], -2, f"was put out of the {sect}")
    del data["house"]
    data.update(trial="sectless", sect=land, merit=0, was=sect, left=[*data.get("left", []), house["house"]], heat={**data.get("heat", {}), land: data.get("heat", {}).get(land, 0) + 3})
    world.set("caves", {title: row for title, row in world.setting("caves", {}).items() if row["who"] != one["id"]})
    world.happened(f"{one['name']} does not belong to the {sect} any more.", place=scene.place["id"], region=land, reach="region", about=[one["id"]])
    marks.append({"type": "gone", "text": f"{one['name']} does not belong to the {sect} any more"})


def _here(scene) -> str:
    return scene.land["standing"]["disciple"]["at"]


def hearing(scene, marks: list[dict], chosen: str) -> tuple[dict | None, str]:
    """They stand up and answer. Whoever owns up is let off one step, whoever argues can win more and lose more, and a lie that is found out costs the most."""
    one, world, how = scene.actor, scene.world, chosen.split()[0].lower()
    has, court, judge, name = of(one), _texts(one)["court"], _judge(scene, one), one["name"]
    weight, what, stands_at, roll, held, speaks = sum(weight for _, weight in has["faults"]), _what(has), _step(has), None, "", ""
    scene.on_go(marks, _here(scene))
    scene.on_time(marks, "2 hours")
    if how == "own":
        step = max(1, stands_at - 1)
    else:
        if (master := _master(world, one)) and world.bond(master["id"], one["id"]) > 0:
            speaks = f" {master['name']}, whose pupil {name} is, has come and says a word for them."
        roll = mortal.staked(scene.check(HARD[how][0], HARD[how][1] + 2 * weight, "advantage" if speaks else ""), f"what {judge} makes of it")
        step = (max(0, stands_at - 2), min(5, stands_at + 1)) if how == "argue" else (0, min(5, stands_at + 2))
        step, held = step[not roll["passed"]], f", and {judge} {'believes them' if roll['passed'] else 'does not believe a word of it'}"
    has.update(faults=[], called=0, judged=has["judged"] + (step > 0))
    one["data"].pop("word", None)
    if step == 1:
        scene.on_merit(marks, name, f"-{min(FINE, one['data'].get('merit', 0))} merit", "as a fine")
    elif step == 2:
        scene.passes(world.now + WORK * DAY)
        one["data"]["worn"] = one["data"].get("worn", 0) + 1
    elif step == 3:
        marks.append({"type": "odds", "text": scene.wound(one, "2d6")})
        marks += scars.leave(one, "blows")
    elif step == 4:
        fell, has["court"] = has["court"] > 0, max(0, has["court"] - 1)
        for other in _others(scene)[:2]:
            world.feels(other["id"], one["id"], -1, f"had to stand up and be shamed for this: {what}")
        marks.append({"type": "gone", "text": f"{name} is {rank(one)['name']} again" if fell else f"{name} is shamed before everybody"})
    ends = court[STEPS[step]] if step else FREE.format(judge=judge, name=name)
    told = HEARING.format(name=name, judge=judge, at=_here(scene), what=what, how=court["how"], plea=PLEAS[how][1], held=held, speaks=speaks, ends=ends, when=clock_label(world.now))
    if step == 5:
        _out(scene, marks, one)
    return roll, told


def _others(scene) -> list[dict]:
    """Those of the house who are where the character is, a master who works there first."""
    works = {master["name"] for master in _texts(scene.actor)["masters"] if master["place"] == scene.place["name"]}
    return sorted((one for one in scene.people() if "being" in one["data"] and "spirit" not in one["data"]), key=lambda one: (one["name"] not in works, mortal.chance.random()))


# Turns of duty

def roster(scene) -> list[dict]:
    """The turns that are the character's this week and that they have not done yet."""
    one, week = scene.actor, scene.world.now // DAY // 7
    since, done = of(one)["turns"]
    return [turn for turn in random.Random(f"{scene.world.reign} {one['id']} {week}").sample(_texts(one)["turns"], 3) if since != week or turn["title"] not in done]


def _pays(turn: dict) -> int:
    return 1 + (turn["hours"] >= 5)


def chore(scene, marks: list[dict], title: str) -> tuple[dict, str]:
    """Hours of work that somebody has to do. It counts as a service, pays next to nothing, and is done where others see it."""
    one, world, has = scene.actor, scene.world, of(scene.actor)
    turn, week = next(turn for turn in roster(scene) if turn["title"] == title), world.now // DAY // 7
    has["turns"] = [week, [*(has["turns"][1] if has["turns"][0] == week else []), title]]
    scene.on_go(marks, turn["place"])
    scene.on_time(marks, f"{turn['hours']} hours")
    roll = mortal.staked(scene.check(turn["skill"], 12), f"to do it well: {title}")
    serves(one)
    if roll["passed"]:
        scene.on_merit(marks, one["name"], f"+{_pays(turn)} merit", f"for {title}")
    if who := next(iter(_others(scene)), None):
        world.feels(who["id"], one["id"], 1 if roll["passed"] else -1, f"{'did it well' if roll['passed'] else 'made a mess of it'}: {title}")
        world.learns([one["id"]], who["id"])
    return roll, CHORE.format(name=one["name"], title=title, place=turn["place"], hours=turn["hours"], about=turn["about"], came=turn["came"][roll["passed"]].format(name=one["name"]),
                              seen=SEEN[roll["passed"]].format(who=who["name"], name=one["name"]) if who else "", when=clock_label(world.now))


# The next rank

def _lacks(one: dict) -> list[str]:
    """What is still missing before they can be tried for the next rank."""
    has, level = of(one), one["body"]["level"]
    need, services = RAISED[has["court"]]
    return [f"level {need}"] * (level < need) + [f"{(left := services - has['services'])} more service{'s' * (left > 1)}{f', or level {SURE}' if not has['court'] else ''}"] * (has["services"] < services and (has["court"] or level < SURE)) + ["a master"] * (has["court"] == 1 and not has["master"])


def tests(scene) -> dict[str, dict]:
    """The errand in which the house tries the character for the next rank. Which one it is, the house decides, and after a failure it is another."""
    one = scene.actor
    has = of(one) if home(scene) else None
    if not has or has["court"] >= len(RAISED) or has["called"] or scene.world.now // DAY < has["tested"] or _lacks(one):
        return {}
    test = random.Random(f"{scene.world.reign} {one['id']} {has['court']} {has['tested']}").choice([test for test in _texts(one)["tests"] if test["danger"] == has["court"] + 2])
    ahead = _texts(one)["ranks"][has["court"] + 1]
    return {test["title"]: {**test, "own": "rank", "what": ahead["name"], "how": ahead["raised"].replace("{name}", one["name"]), "back": _here(scene)}}


def raised(scene, name: str, done: bool) -> list[dict]:
    """The test is over."""
    one, has = scene.actor, of(scene.actor)
    if not done:
        has["tested"] = scene.world.now // DAY + AGAIN
        return [{"type": "gone", "text": f"Not raised to {name}. They try nobody twice within {AGAIN} days"}]
    has.update(court=has["court"] + 1, judged=0)
    serves(one)
    scene.world.happened(f"{one['name']} is {name} of the {scene.land['sect']} now.", place=scene.place["id"], region=scene.party["region"], reach="town", about=scene.ids)
    return [{"type": "got", "text": f"{one['name']} is {name} now: {STIPEND[has['court']]} merit a month, and more on the shelf"}]


def sent_for(scene) -> dict | None:
    """Whoever rules the house, if they still have to see the character: everybody who has risen in it is sent for, once."""
    has = of(scene.actor)
    ruler = scene.world.named(scene.land["head"]["name"], "person") if has and has["court"] and "seen" not in has and home(scene) else None
    return ruler if ruler and not ruler["state"] else None


# A master

def _master(world, one: dict) -> dict | None:
    has = of(one)
    return world.thing(has["master"]["id"]) if has and has["master"] else None


def teaches(world, one: dict) -> int:
    """The one who teaches the character because they are their pupil."""
    return master["id"] if (master := _master(world, one)) else 0


def _own(one: dict, name: str) -> dict:
    return next(master for master in _texts(one)["masters"] if master["name"] == name)


def masters(scene) -> list[dict]:
    """Those of the house who take pupils, are alive, and are known to the character."""
    one, world = scene.actor, scene.world
    return [{**master, "id": who["id"]} for master in _texts(one)["masters"] if (who := world.named(master["name"], "person")) and not who["state"] and world.one("SELECT 1 FROM knows WHERE who=? AND thing=?", one["id"], who["id"])]


def _asking(one: dict, master: dict, bond: int) -> tuple[int, str, str]:
    """What it takes to be taken by this master, before they have weighed what somebody has done."""
    return 18 - 2 * bond, max(("Cultivation", "Persuasion"), key=lambda skill: mortal.able(one, skill)[2]), "advantage" if dao.every()[master["way"]]["record"] in one["body"]["learned"] else ""


def claim(scene, chosen: str) -> str:
    """The question whether a master would see in the character what they look for."""
    return f"What the master looks for: {_wanted(scene, chosen)['takes']}\nWhat the other has done: {'; '.join(deed['text'] for deed in scene.actor['data'].get('deeds', [])[-6:]) or 'nothing yet'}\nAnswer:"


def _wanted(scene, chosen: str) -> dict:
    return next(master for master in masters(scene) if master["name"] in chosen)


def _free(scene, master: dict) -> bool:
    """Whether they can be asked: they have to think something of the character, and nobody asks twice within a while."""
    has, world = of(scene.actor), scene.world
    return not has["master"] and world.bond(master["id"], scene.actor["id"]) >= 2 and world.now // DAY >= has["refused"].get(str(master["id"]), 0)


def pupil(scene, marks: list[dict], chosen: str) -> tuple[dict, str]:
    """They ask to be taken as a pupil (``chosen`` begins with what the master sees in them)."""
    one, world, (verdict, asked) = scene.actor, scene.world, chosen.split(" ", 1)
    master, name = _wanted(scene, asked), one["name"]
    dc, skill, edge = _asking(one, master, world.bond(master["id"], one["id"]))
    scene.on_go(marks, master["place"])
    scene.on_time(marks, "1 hour")
    roll = mortal.staked(scene.check(skill, dc - EASIER.get(verdict, 0), edge), f"to be taken as a pupil by {master['name']}")
    if roll["passed"]:
        of(one)["master"] = {"id": master["id"], "ask": 0, "past": 0, "until": world.now // DAY + WAITS}
        world.feels(master["id"], one["id"], 1, "took them as a pupil")
        marks.append({"type": "got", "text": f"{name} is a pupil of {master['name']} now, and may never do this: {master['forbids']}"})
        came = TAKEN.format(master=master["name"], says=master["says"].strip('"'), name=name, forbids=master["forbids"])
    else:
        of(one)["refused"][str(master["id"])] = world.now // DAY + AGAIN
        came = NOT_TAKEN.format(master=master["name"], name=name)
    return roll, PUPIL.format(name=name, master=master["name"], place=master["place"], takes=master["takes"], came=came, when=clock_label(world.now))


def _waits(scene, marks: list[dict], one: dict, today: int) -> None:
    """A master asks for something new in every season and does not forget what was left undone. Whoever is dead or has had enough of a pupil has none."""
    world, this, master = scene.world, of(one)["master"], _master(scene.world, one)
    while today >= this["until"]:
        if this["ask"] is not None:
            world.feels(master["id"], one["id"], -1, "was asked for something and left it undone")
            marks.append({"type": "odds", "text": f"{master['name']} has waited in vain for what they had asked"})
        this.update(past=this["past"] + 1, ask=this["past"] + 1, until=this["until"] + WAITS)
    if master["state"] or world.bond(master["id"], one["id"]) < 0:
        of(one)["master"] = None
        marks.append({"type": "gone", "text": f"{master['name']} is no longer the master of {one['name']}"})
        _news(one, LOST.format(master=master["name"], name=one["name"], leaves=f"{master['name']} is {master['state']}." if master["state"] else _own(one, master["name"])["leaves"]))


def asks(scene) -> dict[str, dict]:
    """The errand that the character's master has for them this season."""
    one = scene.actor
    if not home(scene) or not (master := _master(scene.world, one)) or (this := of(one)["master"])["ask"] is None:
        return {}
    every = random.Random(f"{scene.world.reign} {one['id']} {master['id']}").sample(_texts(one)["asks"], len(_texts(one)["asks"]))
    ask, said = every[this["ask"] % len(every)], lambda text: text.replace("{master}", master["name"])
    return {ask["title"]: {**ask, "about": said(ask["about"]), "wrongs": [said(wrong) for wrong in ask["wrongs"]], "own": "master", "what": master["name"], "back": _own(one, master["name"])["place"]}}


def pleased(scene, name: str, done: bool) -> list[dict]:
    """What the master asked for is done, or it went wrong."""
    one, world, this = scene.actor, scene.world, of(scene.actor)["master"]
    this["ask"] = None
    if not done:
        world.feels(this["id"], one["id"], -1, "was asked for something and it went wrong")
        return [{"type": "gone", "text": f"{name} has to do without it"}]
    world.feels(this["id"], one["id"], 1, "did what was asked of a pupil")
    serves(one)
    return [{"type": "got", "text": f"{name} is content with {one['name']}"}]


# Petitions, and the way out

def petition(scene, marks: list[dict], chosen: str) -> str:
    """What a disciple may ask of the house every ten days. How much comes of it is a throw, and the more somebody is there, the better it falls."""
    one, world, what = scene.actor, scene.world, chosen.split()[-1].lower()
    has, data, name = of(one), one["data"], one["name"]
    has["asked"] = world.now // DAY + ASKS_IN
    scene.on_go(marks, _here(scene))
    scene.on_time(marks, "1 hour")
    much = min(2, (mortal.roll(f"1d{DIE[has['court']]}")[0] - 1) // 2)
    if what == "medicine":
        worst = max(data.get("marks", []), key=lambda mark: mark["weight"], default=None)
        mortal.rest(one, True)
        if much:
            data["worn"] = 0
        lighter = scars.eases(one, worst) if much == 2 and worst else []
        marks += [{"type": "heal", "text": f"{name} has been seen to{', and is rested' if much else ''}"}, *lighter]
        came = ("The youngest in the sickroom does what can be done in an hour.", "The physician sees to them in person, and sends them to sleep in a bed with a sheet.", "The physician keeps them until everything has been looked at, also what is old.")[much]
    elif what == "leave":
        has["month"][0] += MONTH * (much + 1)
        if has["master"]:
            has["master"]["until"] += MONTH * (much + 1)
        if much:
            scene.on_coin(marks, name, f"+{5 * much} GT", "for the road")
        marks.append({"type": "done", "text": f"{MONTH * (much + 1)} days of leave, in which nothing is owed"})
        came = f"They have leave for {MONTH * (much + 1)} days, in which they owe no services{f', and {5 * much} gold taels for the road' if much else ', and not a copper for the road'}."
    elif what == "backup":
        has["eased"] = much
        if much:
            marks.append({"type": "done", "text": f"On the next duty {('one failed roll is', 'two failed rolls are')[much - 1]} made good"})
        else:
            scene.on_merit(marks, name, "+5 merit", "in place of help")
        came = ("Nobody can be spared. They get five merit and a kind word.", "On the next duty somebody will walk behind them who can put one thing right.", "On the next duty somebody will walk behind them who has done this for thirty years.")[much]
    else:
        has["reads"] += much + 1
        marks.append({"type": "done", "text": f"{('One free visit', 'Two free visits', 'Three free visits')[much]} to {scene.land['standing']['disciple']['books']}"})
        came = f"They are let in to {scene.land['standing']['disciple']['books']} without paying, {('once', 'twice', 'three times')[much]}."
    return PETITION.format(name=name, at=_here(scene), asked=ASKED[what], came=came, when=clock_label(world.now))


def quits(scene, marks: list[dict], what: str) -> str:
    """They leave their master, or the house."""
    one, world = scene.actor, scene.world
    if what == "master":
        master = _master(world, one)
        of(one)["master"] = None
        world.feels(master["id"], one["id"], -3, "was their pupil and left them")
        marks.append({"type": "gone", "text": f"{master['name']} is no longer the master of {one['name']}"})
        return f"({one['name']} has told {master['name']} that they will not be their pupil any longer. Write how it was said, and what {master['name']} did then. 80 to 120 words.)"
    scene.on_time(marks, "2 hours")
    told = QUIT.format(name=one["name"], sect=scene.land["sect"], when=clock_label(world.now))
    _out(scene, marks, one)
    return told


# What is told and shown

def _circles(scene) -> str:
    """The circles among the pupils by name, and all there is to know of one that meets here or has somebody in this scene."""
    if not (circles := scene.land.get("circles")) or not home(scene):
        return ""
    there = {one["data"].get("circle") for one in scene.people() if named(one["name"], scene.last)}
    near = [one for one in circles if one["at"] == scene.place["name"] or one["name"] in there or one["name"] in scene.last]
    return "\n".join(["Many of the pupils keep together in circles, which quarrel, trade and need one another. Whoever is new is looked over by all of them: " + "; ".join(f"{one['name']}, at {one['at']}" for one in circles) + ".",
                      *(f"{one['name']}: {one['about']} Among them: {', '.join(who['name'] for who in one['people'])}." for one in near[:2])])


def page(scene) -> str:
    """What the game master has to know of the character's place in the house."""
    if scene.rank != "disciple":
        return ""
    one, has, name = scene.actor, of(scene.actor), scene.actor["name"]
    out = [PAGE.format(name=name, sect=scene.land["sect"], rank=rank(one)["name"], rights=rank(one)["rights"])]
    if master := _master(scene.world, one):
        out.append(f"Their master is {master['name']}, who works at {_own(one, master['name'])['place']} and forbids a pupil this: {_own(one, master['name'])['forbids']}")
    if teacher := courses.afternoon(scene):
        out.append(f"This afternoon {teacher} teaches at {_own(one, teacher)['place']}.")
    for this in (tests(scene) | asks(scene)).values():
        out.append(f"{'Whenever they like, they may be tried for the next rank' if this['own'] == 'rank' else this['what'] + ' has asked something of them'}: {this['title']}, at {this['place']}.")
    if has["called"]:
        out.append(f"{name} has been called before {_judge(scene, one)}, at {_here(scene)}, and has {max(1, has['called'] - scene.world.now // DAY)} days left to come. It is about this: {_what(has)}.")
    return "\n".join(filter(None, (" ".join(out), _circles(scene))))


def record(scene) -> str:
    """The line in which the game master writes down what a disciple will have to answer for."""
    if not home(scene):
        return ""
    one, master = scene.actor, _master(scene.world, scene.actor)
    return BREACH.format(law=scene.land["law"].rstrip("."), who=f"the {scene.land['tribe']}, or {master['name']}" if master else f"the {scene.land['tribe']}", name=one["name"], or_=f"; or did what {master['name']} forbids a pupil: {_own(one, master['name'])['forbids'].rstrip('.')}" if master else "")


def meant(scene, words: str) -> dict[str, tuple[str, str, str]]:
    """What the player's own words can mean by all this (standing.meant)."""
    if not home(scene):
        return {}
    from . import roads  # it reads this module while it loads
    one, today = scene.actor, scene.world.now // DAY
    has = of(one)
    out = {turn["title"]: ("chore", f"{turn['title'] * roads.called(turn['title'], words)} turn duty chore work", f"pays {_pays(turn)} merit") for turn in roster(scene)}
    out |= {row["about"]: ("homework", f"{row['name']} {row['about']} homework assignment", f"work set by {row['name']}") for row in courses.due(one) if not row["done"]}
    out |= {title: ("errand", f"{title} {test['place']} test rank raised {test['what']}", f"the test for {test['what']}") for title, test in tests(scene).items()}
    out |= {title: ("errand", f"{title} {ask['place']} {ask['what']} asks", f"for {ask['what']}") for title, ask in asks(scene).items()}
    out |= {f"Ask {master['name']} to take you as a pupil": ("pupil", f"{master['name']} pupil master teach apprentice", "a roll") for master in masters(scene) if _free(scene, master)}
    if today >= has["asked"]:
        out |= {f"Petition for {what}": ("petition", f"petition {what}", "an hour") for what in ASKED}
    if has["called"]:
        out |= {f"{said} before {_judge(scene, one)}": ("hearing", f"{said} {_judge(scene, one)} answer hearing called", "the hearing") for said, _ in PLEAS.values()}
    return out


def view(scene) -> dict | None:
    """What the player sees of it."""
    one, world, today = scene.actor, scene.world, scene.world.now // DAY
    if not (has := of(one)):
        return None
    here, mine, lacks = home(scene), _master(world, one), has["court"] < len(RAISED) and _lacks(one)
    errand = lambda row: {key: row[key] for key in ("title", "place", "hours", "danger")} | {"about": row["about"].format(name=one["name"], mate="whoever comes along")}
    shown = lambda master: {key: master[key] for key in ("id", "name", "place", "way", "level", "takes")}
    weight, land = sum(weight for _, weight in has["faults"]), mortal.region(one["data"]["sect"])
    return {**{key: land[key] for key in ("order", "size", "creed", "law")}, "name": land["sect"], "head": f"{land['head']['name']}, {land['head']['title']}", "home": here, "rank": rank(one)["name"], "wears": rank(one)["wears"], "rights": rank(one)["rights"], "stipend": STIPEND[has["court"]],
            "month": {"days": max(1, has["month"][0] - today), "done": has["month"][1], "owed": OWED},
            "next": has["court"] < len(RAISED) and {"name": _texts(one)["ranks"][has["court"] + 1]["name"], "lacks": lacks, "wait": max(0, has["tested"] - today), "test": next(map(errand, tests(scene).values()), None)},
            "turns": [{key: turn[key] for key in ("title", "about", "place", "hours", "skill")} | {"pays": _pays(turn)} for turn in roster(scene)] if here else [],
            "faults": [what for what, _ in has["faults"]],
            "called": bool(has["called"]) and {"days": max(1, has["called"] - today), "judge": _judge(scene, one), "at": land["standing"]["disciple"]["at"], "ends": [STEPS[max(1, _step(has) - 1)], STEPS[max(1, _step(has))]],
                                                    "rolls": {how: {"skill": skill, "dc": dc + 2 * weight} for how, (skill, dc) in HARD.items()}},
            "master": mine and {**shown({**_own(one, mine["name"]), "id": mine["id"]}), "forbids": _own(one, mine["name"])["forbids"], "days": max(1, has["master"]["until"] - today), "ask": next(map(errand, asks(scene).values()), None)},
            "courses": courses.cards(one, _texts(one)["masters"]), "afternoon": courses.afternoon(scene),
            "masters": [] if mine else [shown(master) | {"free": _free(scene, master), "wait": max(0, has["refused"].get(str(master["id"]), 0) - today), "likes": world.bond(master["id"], one["id"]), **dict(zip(("dc", "skill", "edge"), _asking(one, master, world.bond(master["id"], one["id"]))))} for master in masters(scene)],
            "petition": {"wait": max(0, has["asked"] - today), "die": DIE[has["court"]]}, "eased": has["eased"], "reads": has["reads"]}
