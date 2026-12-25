"""What goes on in the world by itself while time passes. None of it costs the game master a word.

The year turns: seasons of 15 days, each with its customs and its skies, from the land's file. Every day some people have
to do with each other (days.md); each does what they are like (mind.py), and both keep what they make of it. What is secretly
true begins to show: an answer in the world book may carry signs, which come out one by one as news. A promise whose time
is up brings whoever is waiting for it. And every season has its great days: a sale, a run of bouts or a war, and something that
opens for one day. Whatever no player takes part in there (great.py) is settled here among the people of the land.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from pathlib import Path
import random
import re

from . import book, mind, mortal, mysteries, roads, spirits, treasures, war
from .world import DAY, HOUR, World, plain

SEASON = 15  # days
PAST = 30  # days that a new world has had to itself before anybody is born in it
MEETINGS = 3  # a day, in the whole land
SELDOM = 1 / 4  # how often a spirit has to do with somebody, next to a person
GRUDGE = -6  # from here on, force means a killing
GRACE = 3 * DAY  # how long a promise may be late before it is broken
GREAT = {3: "sale", 8: "bouts", 13: "opening", 18: "sale", 23: "war", 28: "opening"}  # the days of two seasons on which something is held, or opens, or breaks out
GROWS = 1 / 20  # how often on a day somebody in the land comes a level further
WALKS = 1 / 12  # and how often somebody sets out for one of the far places
SIGNS, AT_ONCE = 1 / 2, 4  # how often on a day something secret shows itself, and how many secrets do so at a time
COMES = 1 / 10  # how often somebody moves in, as long as a town has fewer people than it began with

MIDST = re.compile(r"(?<=[a-z,;] )The (?=[A-Z])")  # somebody called "The Ash Scholar", in the middle of a sentence

DUE = "(The time is up for a promise. {who}: {what}. {name} has come about it, or has sent someone, and they {how}. Show that in this passage.\n{record})"


def season(land: dict, at: int) -> dict:
    """The time of the year and today's weather."""
    now = land["year"][at // DAY // SEASON % len(land["year"])]
    sky, _, weather = random.Random(at // DAY).choice(now["skies"]).partition(" | ")
    return {**now, "sky": sky, "weather": weather or "clear"}


def great(at: int) -> str:
    """What this day is, if it is a great one."""
    return GREAT.get(at // DAY % (2 * SEASON), "")


@lru_cache(maxsize=1)
def cases() -> list[tuple[str, str, list[str]]]:
    """Who stands before the one who decides (and which of the two is a spirit), what it is about, and the four ways it can go."""
    return book.cases(Path(__file__).with_name("days.md"))


def begin(world: World, land: dict) -> None:
    """A new world begins on some afternoon of the year, and its people have had a month to themselves."""
    today = PAST + mortal.chance.randrange(SEASON * len(land["year"]))
    world.set("clock", today * DAY + 16 * HOUR)


def born(world: World, everybody: list[dict], embed) -> None:
    """Whoever is new among them gets a life of their own, and now and then a treasure that they carry."""
    new, others = [one for one in everybody if "being" not in one["data"]], mind.lived(world)
    for one in new:
        mind.begin(one, embed, others)
    with world.saving():
        for one in new:
            world.change(one["id"], data=one["data"])
            treasures.perhaps(world, treasures.OWNED[mind.level(one) > 0], treasures.carried(mind.level(one)), one["id"], one["region"])


def go_on(world: World, land: dict, embed) -> dict[int, list[str]]:
    """Let every day happen that has gone by since the last time. Returns who has lived through what, for ripens."""
    today, lives = world.now // DAY, f"lived {land['key']}"
    if (lived := world.setting(lives, today - PAST)) == today:
        return {}
    told: dict[int, list[str]] = {}
    since = range(max(lived, today - PAST) + 1, today + 1)
    town = lru_cache(maxsize=None)(lambda place: world.town(world.named(place, "place")["id"]))
    with world.saving():
        for day in since:
            spirits.arrive(world, land, day)
            _comes(world, land, day * DAY, town)
            mysteries.goes_on(world, land, day * DAY)
    born(world, people(world, land), embed)
    with world.saving():
        for one in world.things("kind='person' AND state='' AND json_extract(data,'$.wares')"):  # who deals in odd things has a full counter again in the morning, and always the maps
            stock = [item["data"]["treasure"] for item in treasures.among(world.things("kind='item' AND holder=? AND state=''", one["id"]))]
            for spec in ({"kind": "map", "land": where} for where in (one["region"], "world")):
                if spec not in stock:
                    treasures.lay(world, treasures.made(spec), one["id"], one["region"])
            for _ in range(one["data"]["wares"] - sum(spec["kind"] != "map" for spec in stock)):
                treasures.lay(world, treasures.draw(mortal.chance, 0, taken=treasures.there(world)), one["id"], one["region"])
        signs = world.things("kind='player'")  # what is secretly true waits for somebody to see it
        for day in since:
            if signs:
                _signs(world, land, day)
            for _ in range(MEETINGS):
                _meeting(world, land, day * DAY, told)
            _grows(world, land, day * DAY)
            _walks(world, land, day * DAY)
            if signs:
                _held(world, land, day - 1)
        for late in world.things("kind='promise' AND state='' AND json_extract(data,'$.due')<?", world.now - GRACE):
            settled(world, late, "broken")
        world.set(lives, today)
    return told


def ripens(world: World, told: dict[int, list[str]], embed) -> None:
    """What they have lived through makes everybody a little different. It takes a while after a month, and nobody has to wait for it."""
    changed = {person: one for person in told if (one := world.thing(person))}  # a trial may have taken somebody out of the world since
    mind.lives([(one, line) for person, one in changed.items() for line in told[person]], embed)
    with world.saving():
        for person, one in changed.items():
            world.change(person, data=one["data"])


def people(world: World, land: dict) -> list[dict]:
    """Everybody alive in this land who has a name of their own and somewhere to be."""
    return [one for one in world.things("kind='person' AND region=? AND state='' AND place IS NOT NULL", land["key"]) if one["name"][0].isupper() and not re.search(r" [a-z]{4}", one["name"])]


def _comes(world: World, land: dict, at: int, town) -> None:
    """Whoever dies or goes away leaves a room empty, and after some days somebody moves in whom nobody there knows."""
    here = [one for one in people(world, land) if "spirit" not in one["data"]]
    now, lived, rooms = Counter(world.town(one["place"]) for one in here), Counter(town(one["at"]) for one in land["people"]), {}
    for row in land["newcomers"]:
        rooms.setdefault(town(row.partition(" | ")[0]), []).append(row.split(" | "))
    for where, rows in rooms.items():  # nobody takes the place of a lone keeper on the road
        if now[where] < lived[where] and mortal.chance.random() < COMES:
            place, what = min(rows, key=lambda row: (sum(one["about"].startswith(row[1]) for one in here), mortal.chance.random()))
            name, words = mortal.stranger(mortal.chance, land, [row["name"] for row in world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")], mortal.chance.choice((17, 19, 22, 26, 33, 41)))
            one = world.add("person", name, f"{what}, {words}", place=world.named(place, "place")["id"], region=land["key"])
            world.happened(f"{name} has come to live in {world.thing(where)['name']}: {what[0].lower()}{what[1:]}.", place=where, region=land["key"], reach="town", about=(one,), at=at)


def _signs(world: World, land: dict, day: int) -> None:
    """Every few days the next sign of something that is secretly true. A few secrets at a time show themselves to the end before others begin."""
    if mortal.chance.random() >= SIGNS:
        return
    truths, shown = " ".join(world.setting("truths").values()), world.setting("signs") or {}
    left = {answer: signs[shown.get(answer, [0])[0]:] for answer, signs in book.signs(land["key"]).items() if answer in truths}
    begun, new = ([answer for answer, signs in left.items() if signs and (answer in shown) == known] for known in (True, False))
    if among := begun if len(begun) >= AT_ONCE else begun + new:
        answer = mortal.chance.choice(among)
        world.happened(left[answer][0], place=world.named(land["start"], "place")["id"], region=land["key"], reach="region", at=day * DAY)
        world.set("signs", shown | {answer: [shown.get(answer, [0])[0] + 1]})


def _meeting(world: World, land: dict, at: int, told: dict[int, list[str]]) -> None:
    """Two people have to do with each other."""
    towns: dict[int, list[dict]] = {}
    for one in people(world, land):
        if one["data"].get("age", 0) >= 15:
            towns.setdefault(world.town(one["place"]), []).append(one)
    if not (met := [(one, town) for town in towns.values() if len(town) > 1 for one in town]):
        return
    one, town = mortal.chance.choices(met, [SELDOM if "spirit" in one["data"] else 1 for one, _ in met])[0]
    others = [other for other in town if other["id"] != one["id"]]
    begun = lambda other: 3 if world.bond(one["id"], other["id"]) or world.bond(other["id"], one["id"]) else 1  # what has begun goes on
    other = mortal.chance.choices(others, [begun(other) * (SELDOM if "spirit" in other["data"] else 1) for other in others])[0]
    score = world.bond(one["id"], other["id"])
    if score <= GRUDGE and "spirit" not in {**one["data"], **other["data"]} and not needed(world, land, other) and mind.does(one, "weaker", score) == 0:
        world.change(one["id"], hidden=f"{one['hidden']} Killed {other['name']}.".strip())
        world.change(other["id"], "Killed, and nobody has been named for it", state="dead")
        world.bodies.end(other)
        world.happened(text := f"{other['name']} was found dead at first light, and nobody has seen anything.", place=one["place"], region=land["key"], reach="town", about=(one["id"], other["id"]), at=at)
    else:
        happens(world, dealt := deal(world, one, other), at)
        text = dealt["text"]
    for who in (one, other):
        told.setdefault(who["id"], []).append(text)


def _grows(world: World, land: dict, at: int) -> None:
    """Now and then somebody has come a level further by their own work, and it gets harder every time. Nobody waits for a player, and nobody keeps up with one."""
    there = [one for one in people(world, land) if "being" in one["data"] and not {"spirit", "keeps"} & one["data"].keys() and 0 < mind.level(one) < 4]
    if there and mortal.chance.random() < GROWS:
        one = mortal.chance.choices(there, [1 / mind.level(each) for each in there])[0]
        level = mind.level(one) + 1
        world.change(one["id"], data={**one["data"], "level": level})
        world.happened(f"{one['name']} has come through to {mortal.rung(level)}.", place=one["place"], region=land["key"], reach="town", about=(one["id"],), at=at)


def _walks(world: World, land: dict, at: int) -> None:
    """Now and then somebody sets out for a far place. Whoever it is too hard for stays there, with all they had, until somebody comes and finds it."""
    town = world.named(land["start"], "place")["id"]
    if mortal.chance.random() >= WALKS or not (there := [one for one in able(world, land, town) if not needed(world, land, one)]):
        return
    one = mortal.chance.choice(there)
    beyond = {title: max(0, road["level"] - mind.level(one)) for title, road in roads.every(land["key"]).items() if road["level"] - mind.level(one) < 5}
    title = mortal.chance.choices(list(beyond), [1 / (1 + far) ** 2 for far in beyond.values()])[0]
    road, came = roads.every(land["key"])[title], mortal.chance.random()
    if came > .95 - .15 * beyond[title]:
        place = roads.there(world, land["key"], road)
        for item in world.things("kind='item' AND holder=? AND state=''", one["id"]):
            world.change(item["id"], f"{one['name']} died with it", holder=place["id"])
        world.change(one["id"], f"Went to {title} and never came back", state="dead", place=place["id"])
        world.bodies.end(one)
        text = f"{one['name']} went to {title} and should have been back long ago. Nobody expects them any more."
    elif came < .4:
        prize = treasures.draw(mortal.chance, treasures.carried(road["level"]), taken=treasures.there(world))
        treasures.lay(world, prize, one["id"], land["key"])
        text = f"{one['name']} has come back from {title} with {treasures.the(prize['name'])}."
    else:
        text = f"{one['name']} has come back from {title} with empty hands, and sleeps with the lamp lit."
    world.happened(text, place=town, region=land["key"], reach="town", about=(one["id"],), at=at)


def able(world: World, land: dict, near: int, low: int = 1, top: int = 4) -> list[dict]:
    """The cultivators of a town, between these levels, who may turn up where something is held. No spirit does."""
    return [one for one in people(world, land) if "being" in one["data"] and "spirit" not in one["data"] and low <= mind.level(one) <= top and world.town(one["place"]) == world.town(near)]


def offered(world: World, what: str, where: str, at: int) -> list[dict]:
    """What there is to win or to buy at this place on this day, the best of it last. The world has none of it yet. A sale has one thing that hardly anybody there can pay for."""
    dice, there = random.Random(f"{world.reign} {where} {at // DAY}"), treasures.there(world)
    kinds = ["consumable", "wondrous", "weapon", dice.choice(("wondrous", "weapon"))]
    every = [next(one for one in iter(lambda: treasures.draw(dice, grade, kind), None) if "uses" in one["data"] or one["name"] not in there) for kind, grade in zip(kinds, (1, 1, 1, 1 + (what == "sale")))]
    return sorted(every, key=lambda one: one["worth"])


def over(world: World, where: str, day: int) -> None:
    """What was held here on this day is settled."""
    world.set("held", {**(world.setting("held") or {}), where: day})


def _held(world: World, land: dict, day: int) -> None:
    """A great day that no player had a part in: somebody won, somebody bought, somebody came back with something."""
    if not (what := great(day * DAY)):
        return
    if what == "war":
        if (world.setting("held") or {}).get((this := war.breaks(world, land, day * DAY))["place"]) != day:
            war.passes(world, land, {**this, "push": 0, "left": this["strong"]}, day * DAY)
        return
    for kind in land["standing"].values():
        event = kind.get("sale" if what == "opening" else what)
        if not event or (world.setting("held") or {}).get(event["at"]) == day:
            continue
        place = world.named(event["at"], "place")
        if there := able(world, land, place["id"]):
            one = mortal.chance.choices(there, [mind.level(each) for each in there])[0]
            takes(world, one, offered(world, what, event["at"], day * DAY)[-2 if what == "sale" else -1], what, event, day * DAY)  # the dearest leaves the town again
        over(world, event["at"], day)


def takes(world: World, one: dict, prize: dict, what: str, event: dict, at: int) -> int:
    """Somebody has this now, and people talk about it."""
    how = {"bouts": "won {event} and took home {prize}", "sale": "bought {prize} at {event}", "opening": "came back with {prize} from where it had opened for a day, and will not say what it was like"}[what]
    world.happened(f"{one['name']} {how.format(event=event['name'], prize=treasures.the(prize['name']))}.", place=world.named(event["at"], "place")["id"], region=one["region"], reach="town", about=(one["id"],), at=at)
    return treasures.lay(world, prize, one["id"], one["region"])


def needed(world: World, land: dict, one: dict) -> bool:
    """Whoever takes in the candidates, keeps the books, is suspected of what nobody can explain, or is out on an errand with a player does not die on the side."""
    keep = [land["host"].split(",")[0], *(kind.get("clerk") for kind in land["standing"].values())]
    return one["name"] in keep or "riddle" in one["data"] or bool(world.things("kind='player' AND state='' AND json_extract(data,'$.errand.mate')=?", one["id"]))


def deal(world: World, one: dict, other: dict) -> dict:
    """What there is between two people today, and what the first of them does about it."""
    kind = ", {a} is a spirit" if "spirit" in one["data"] else ", {b} is a spirit" if "spirit" in other["data"] else ""
    past = world.setting("cases") or []
    fit = [number for number, (part, *_) in enumerate(cases()) if part.partition(",")[1] + part.partition(",")[2] == kind]
    number = mortal.chance.choice([number for number in fit if number not in past[-len(fit) // 2:]] or fit)
    part, case, ways = cases()[number]
    did = mind.does(one, part.partition(",")[0], world.bond(one["id"], other["id"]))
    return {"one": one, "other": other, "case": number, "did": did, "text": MIDST.sub("the ", f"{case} {ways[did]}".format(a=one["name"], b=other["name"]))}


def happens(world: World, dealt: dict, at: int, seen=()) -> None:
    """It has happened: the other one makes something of it, and what was loud or odd is talked about."""
    one, other, did = dealt["one"], dealt["other"], dealt["did"]
    world.set("cases", [*(world.setting("cases") or []), dealt["case"]][-len(cases()):])
    world.feels(other["id"], one["id"], (-3, 2, 0, -1)[did], dealt["text"])
    world.happened(dealt["text"], place=one["place"], region=one["region"], reach="here" if did in (1, 2) else "town", about=(one["id"], other["id"], *seen), at=at)


# Promises

def between(world: World, promise: dict) -> dict | None:
    """The person a character has this promise with."""
    words = plain(f"{promise['name']} {promise['about']}").split()
    near = lambda one: len(set(plain(one["name"]).split()) & set(words))
    best = max(world.things("kind='person' AND state='' AND region=?", promise["region"]), key=near)
    return best if near(best) else None


def due(scene) -> str:
    """Whoever is waiting for a promise whose time is up, and how they go about it. Each comes once a day."""
    world = scene.world
    for promise in scene.promises():
        data = promise["data"]
        if data.get("due", world.now + 1) <= world.now and world.now - data.get("called", -DAY) >= DAY and (one := between(world, promise)) and "being" in one["data"]:
            with world.saving():
                world.change(promise["id"], data={**data, "called": world.now})
            how = mind.HOW[mind.does(one, "asking", world.bond(one["id"], scene.actor["id"]))]
            return DUE.format(who=promise["name"], what=promise["about"], name=one["name"], how=how, record=scene.person(one, True))
    return ""


def settled(world: World, promise: dict, how: str) -> None:
    """A promise is kept or broken. Whoever it was given to makes something of that, and people hear of a broken one."""
    player, one = world.thing(promise["holder"]), between(world, promise)
    world.change(promise["id"], f"Promise {how}", state=how)
    if one:
        theirs = bool(set(plain(one["name"]).split()) & set(plain(promise["name"].partition(" to ")[0]).split()))
        who, whom = (one, player) if theirs else (player, one)
        if not theirs:
            world.feels(one["id"], player["id"], *((-3, f"did not keep a promise: {promise['about']}") if how == "broken" else (2, f"kept a promise: {promise['about']}")))
        if how == "broken":
            world.happened(f"{who['name']} did not keep a promise to {whom['name']}: {promise['about']}.", place=player["place"], region=promise["region"], reach="town", about=(one["id"], player["id"]))
