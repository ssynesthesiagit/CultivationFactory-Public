"""What goes on in the world by itself while time passes. None of it costs the game master a word.

The year turns: seasons of 15 days, each with its customs and its skies, from the land's file. Every day some people have
to do with each other (days.md); each does what they are like (mind.py), and both keep what they make of it. What is secretly
true begins to show: an answer in the world book may carry signs, which come out one by one as news. A promise whose time
is up brings whoever is waiting for it. And every season has its great days: a sale, a run of bouts or a war, and something that
opens for one day. Whatever no player takes part in there (great.py) is settled here among the people of the land, and where they
come to blows over it the game fights it out (afar.py). What the powerful do to each other meanwhile is in powers.py.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from pathlib import Path
import random
import re

from . import dead, afar, beasts, book, cities, cores, courses, dao, families, heaven, houses, mind, mortal, mysteries, peoples, powers, roads, sagas, spirits, tangles, treasures, vast, veins, war
from .world import DAY, HOUR, World, named, own, plain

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
FIELD = 8  # how many go in where the land's file does not say it

MIDST = re.compile(r"(?<=[a-z,;] )The (?=[A-Z])")  # somebody called "The Ash Scholar", in the middle of a sentence

DUE = "(The time is up for a promise. {who}: {what}. {name} has come about it, or has sent someone, and they {how}. Show that in this passage.\n{record})"


def season(land: dict, at: int, world=None) -> dict:
    """The time of the year and today's weather."""
    now = land["year"][at // DAY // SEASON % len(land["year"])]
    sky, _, weather = random.Random(at // DAY).choice(now["skies"]).partition(" | ")
    if world and (extra := sagas.sky(world, land["key"])):
        sky = sky.rstrip(".") + ". " + extra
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
    """Whoever is new among them gets a life of their own, and now and then a treasure that they carry. Whoever was shaken may be somebody else now."""
    new, shaken = [one for one in everybody if "being" not in one["data"] and "file" not in one["data"]], [one for one in everybody if "shaken" in one["data"]]
    if not new + shaken:
        return
    others = mind.lived(world)
    for one in new:
        mind.begin(one, embed, others)
    for one in shaken:
        mind.turns(one, embed)
    with world.saving():
        for one in shaken:
            world.change(one["id"], data=one["data"])
        for one in new:
            world.change(one["id"], data=one["data"])
            if not mind.level(one) and not {"comes", "grade"} & one["data"].keys():
                treasures.pocket(world, one, one["id"])


def stock(world: World, one: dict) -> None:
    """Fill a dealer's counter on arrival and again each morning."""
    goods = [item["data"]["treasure"] for item in treasures.among(world.things("kind='item' AND holder=? AND state=''", one["id"]))]
    for spec in ({"kind": "map", "land": where} for where in (one["region"], "world")):
        if spec not in goods:
            treasures.lay(world, treasures.made(spec), one["id"], one["region"])
    grade = one["data"].get("grade", 0)
    for _ in range(one["data"]["wares"] - sum(spec["kind"] != "map" for spec in goods)):
        kind = mortal.chance.choices(list(treasures.KINDS), (treasures.KINDS | {"strange": 0}).values())[0] if grade else ""
        treasures.lay(world, treasures.draw(mortal.chance, grade, kind, treasures.there(world), 0 if "grade" in one["data"] else treasures.LUCK, land=one["region"], place="shop"), one["id"], one["region"])


def go_on(world: World, land: dict, embed) -> None:
    """Let every day happen that has gone by since the last time."""
    today, lives = world.now // DAY, f"lived {land['key']}"
    if (lived := world.setting(lives, today - PAST)) == today:
        return
    since = range(max(lived, today - PAST) + 1, today + 1)
    town = lru_cache(maxsize=None)(world.town)
    @lru_cache(None)
    def home(name):
        return town(world.named(name, "place")["id"])
    with world.saving():
        tangles.go_on(world, land, today)
        vast.goes_on(world, land["key"])
        veins.seasons(world)
        heaven.go_on(world, today)
        sagas.go_on(world, today)
        began = [*land["people"], *cities.get(land["key"], land["map"]["town"]).get("people", ())]
        expected, rooms = Counter(home(one["at"]) for one in began), {}
        for row in land["newcomers"]:
            rooms.setdefault(home(row.partition(" | ")[0]), []).append(row.split(" | "))
        for day in since:
            spirits.arrive(world, land, day)
            _comes(world, land, day * DAY, town, expected, rooms)
            mysteries.goes_on(world, land, day * DAY)
            powers.goes_on(world, land, day * DAY)
    born(world, people(world, land), embed)
    with world.saving():
        for one in world.things("kind='person' AND state='' AND json_extract(data,'$.wares')"):  # who deals in odd things has a full counter again in the morning, and always the maps
            stock(world, one)
        signs = world.things("kind='player'")  # what is secretly true waits for somebody to see it
        courses.year(world, land, signs, SEASON * len(land["year"]))
        for day in since:
            if signs:
                _signs(world, land, day)
            for _ in range(MEETINGS):
                _meeting(world, land, day * DAY)
            _grows(world, land, day * DAY)
            _walks(world, land, day * DAY)
            beasts.goes_on(world, land, day, lambda: _daring(world, land))
            if any(one["place"] and world.thing(one["place"])["region"] == land["key"] for one in signs if not one["state"]):  # nobody hears of what is held at the other end of the world
                _held(world, land, day - 1)
        for late in world.things("kind='promise' AND state='' AND json_extract(data,'$.due')<?", world.now - GRACE):
            settled(world, late, "broken")
        treasures.reclaimed(world, land["key"])
        families.goes_on(world, land, lived, today)
        if not world.setting(f"ranges {land['key']}"):
            beasts.ranges(world, land)
            world.set(f"ranges {land['key']}", True)
        world.set(lives, today)


def people(world: World, land: dict) -> list[dict]:
    """Everybody alive in this land who has a name of their own and somewhere to be. A beast is nobody, and whoever rules a house has no part in what goes on by itself."""
    return [one for one in world.things("kind='person' AND region=? AND state='' AND place IS NOT NULL AND json_extract(data,'$.beast') IS NULL AND json_extract(data,'$.file') IS NULL AND json_extract(data,'$.rules') IS NULL AND json_extract(data,'$.visitor') IS NULL AND json_extract(data,'$.walker') IS NULL", land["key"]) if one["name"][0].isupper() and not re.search(r" [a-z]{4}", one["name"])]


def _comes(world: World, land: dict, at: int, town, expected, rooms) -> None:
    """Whoever dies or goes away leaves a room empty, and after some days somebody moves in whom nobody there knows."""
    here = [one for one in people(world, land) if "spirit" not in one["data"]]
    now = Counter(town(one["place"]) for one in here)
    for where, rows in rooms.items():  # nobody takes the place of a lone keeper on the road
        if now[where] < expected[where] and mortal.chance.random() < COMES:
            place, what = min(rows, key=lambda row: (sum(one["about"].startswith(row[1]) for one in here), mortal.chance.random()))
            name, words = mortal.stranger(mortal.chance, land, [row["name"] for row in world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")], mortal.chance.choice((17, 19, 22, 26, 33, 41)), world.thing(where)["name"])
            one = world.add("person", name, f"{what}, {words}", place=world.named(place, "place")["id"], region=land["key"])
            world.happened(f"{name} has come to live in {world.thing(where)['name']}: {what[0].lower()}{what[1:]}.", place=where, region=land["key"], reach="town", about=(one,), at=at)


def _signs(world: World, land: dict, day: int) -> None:
    """Every few days the next sign of something that is secretly true. A few secrets at a time show themselves to the end before others begin."""
    if mortal.chance.random() >= SIGNS:
        return
    if text := sign(world, land):
        world.happened(text, place=world.named(land["start"], "place")["id"], region=land["key"], reach="region", at=day * DAY)


def sign(world: World, land: dict, town: str = "") -> str:
    """The next sign, as news or for somebody looking at just one town."""
    truths, shown = " ".join(world.setting("truths").values()), world.setting("signs") or {}
    left = {answer: signs[shown.get(answer, [0])[0]:] for answer, signs in book.signs(land["key"]).items() if answer in truths}
    if town and town != land["map"]["town"]:
        left = {answer: signs for answer, signs in left.items() if town in answer or signs and town in signs[0]}
    begun, new = ([answer for answer, signs in left.items() if signs and (answer in shown) == known] for known in (True, False))
    if among := begun if len(begun) >= AT_ONCE else begun + new:
        answer = mortal.chance.choice(among)
        world.set("signs", shown | {answer: [shown.get(answer, [0])[0] + 1]})
        return left[answer][0]
    return ""


def _meeting(world: World, land: dict, at: int) -> None:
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
        if not (mind.level(one) and mind.level(other)):  # without qi nobody can stand up to a knife in the dark
            _killed(world, one, other, at)
        elif not any(each["kind"] == "killing" for each in afar.waiting(world)):
            afar.begins(world, "killing", land, one["place"], [[[one], [other]]], at, caught=[other["id"]])
    else:
        happens(world, deal(world, one, other), at)


def _killed(world: World, one: dict, other: dict, at: int) -> None:
    world.change(one["id"], hidden=f"{one['hidden']} Killed {other['name']}.".strip())
    world.change(other["id"], "Killed, and nobody has been named for it", state="dead")
    world.bodies.end(other)
    world.happened(f"{other['name']} was found dead at first light, and nobody has seen anything.", place=one["place"], region=one["region"], reach="town", about=(one["id"], other["id"]), at=at)


def struck(world: World, land: dict, now: dict, fights: list[dict]) -> None:
    """Somebody has come for somebody else in the night, and one of the two is dead, or neither."""
    (one, other), [fought] = [world.thing(side[0]) for side in now["rings"][0]], fights
    if fought["won"] == 0:
        return _killed(world, one, other, now["at"])
    text = f"{one['name']} came for {other['name']} in the night, with a blade. "
    if fought["won"] and not needed(world, land, one):
        world.change(one["id"], f"Killed by {other['name']}, whom they had come to kill", state="dead")
        world.bodies.end(one)
        text += f"In the morning it was {one['name']} who lay dead in the yard."
    else:
        world.feels(other["id"], one["id"], -4, "came for them in the night, with a blade")
        text += "Both are alive, and everybody has heard it."
    world.happened(text, place=now["place"], region=land["key"], reach="town", about=(one["id"], other["id"]), at=now["at"])


def _grows(world: World, land: dict, at: int) -> None:
    """Now and then somebody has come a level further by their own work, and it gets harder every time. Nobody waits for a player, and nobody keeps up with one."""
    there = [one for one in people(world, land) if one["at"] <= at and "being" in one["data"] and not {"spirit", "keeps"} & one["data"].keys() and 0 < mind.level(one) < 4]
    if there and mortal.chance.random() < GROWS:
        one = mortal.chance.choices(there, [1 / mind.level(each) for each in there])[0]
        level = mind.level(one) + 1
        world.change(one["id"], data={**one["data"], "level": level})
        world.happened(f"{one['name']} has come through to {mortal.rung(level)}.", place=one["place"], region=land["key"], reach="town", about=(one["id"],), at=at)


def _daring(world: World, land: dict) -> list[dict]:
    """Whoever of the home town might go where it is dangerous, and is needed by nobody there."""
    return [one for one in able(world, land, world.named(land["start"], "place")["id"]) if not needed(world, land, one)]


def _walks(world: World, land: dict, at: int) -> None:
    """Now and then somebody sets out for a far place. Whoever it is too hard for stays there, with all they had, until somebody comes and finds it."""
    town = world.named(land["start"], "place")["id"]
    if mortal.chance.random() >= WALKS or not (there := _daring(world, land)):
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
        prize = treasures.draw(mortal.chance, treasures.carried(road["level"]), taken=treasures.there(world), land=land["key"], place="ruin")
        treasures.lay(world, prize, one["id"], land["key"])
        text = f"{one['name']} has come back from {title} with {treasures.the(prize['name'])}."
    else:
        text = f"{one['name']} has come back from {title} with empty hands, and sleeps with the lamp lit."
    world.happened(text, place=town, region=land["key"], reach="town", about=(one["id"],), at=at)


def able(world: World, land: dict, near: int, low: int = 1, top: int = 4) -> list[dict]:
    """Local cultivators between these levels. Both town and sect send people to an opening, even out on the road."""
    towns = {world.town(near)}
    if world.one("SELECT 1 FROM thing WHERE place=? AND kind='player' AND state='' AND json_extract(data,'$.errand.is.opening')", near):
        towns.update(row["id"] for row in world.rows("SELECT id FROM thing WHERE kind='place' AND region=? AND name IN (?,?)", land["key"], land["map"]["town"], land["sect"]))
    return [one for one in people(world, land) if "being" in one["data"] and "spirit" not in one["data"] and low <= mind.level(one) <= top and world.town(one["place"]) in towns]


def offered(world: World, what: str, where: str, at: int, land="", level=1, known=()) -> list[dict]:
    """What there is to win or to buy at this place on this day, the best of it last. The world has none of it yet. A sale has one thing that hardly anybody there can pay for."""
    dice, there = random.Random(f"{world.reign} {where} {at // DAY}"), treasures.there(world)
    if land and what == "sale":
        from . import sales
        if sales.read(land):
            return sales.lots(world, land, where, level, dice, known)
    kinds = ["consumable", "wondrous", "weapon", dice.choice(("wondrous", "weapon"))]
    lots = [treasures.draw(dice, grade, kind, there) for kind, grade in zip(kinds, (1, 1, 1, 1 + (what == "sale")))]
    if what == "sale":
        from . import masterworks, slips
        if land and (jade := slips.draw(world, dice, land, "auction")):
            lots.append(jade)
        pieces = [treasures.made(row["spec"], known=True) for row in masterworks.drawn(world.reign).values() if row["kind"] == "auction" and row["spot"] == where]
        lots += [piece for piece in pieces if piece["name"] not in there][:1]
    return sorted(lots, key=lambda one: one["worth"])


def over(world: World, where: str, day: int) -> None:
    """What was held here on this day is settled."""
    world.set("held", {**(world.setting("held") or {}), where: day})


def met(rungs: range, many: int) -> list[int]:
    """How far as many people have come as one happens to meet: the further, the fewer."""
    return mortal.chance.choices(rungs, range(len(rungs), 0, -1), k=many)


def field(size: int, low: int = 1) -> list[int]:
    """The levels of those who go against each other, one realm from ``low`` on. Whoever is left of the first two meets one of the next two, then of the next four: the further on, the stronger."""
    return [low + further for further in (0, 0, 1, 1, 2, 2, 3, *mortal.chance.choices(range(4), (4, 3, 2, 1), k=size - 7))]


def comers(world: World, land: dict, event: dict, levels: list[int]) -> list[dict]:
    """Whoever comes for this day from elsewhere, and is gone again in the evening. Those who have been there before come back, by now a level further perhaps."""
    known, out = world.things("kind='person' AND state='' AND json_extract(data,'$.comes')=?", event["at"]), []
    mortal.chance.shuffle(known)
    for level in levels:
        one = next((each for each in known if level - 1 <= each["data"]["level"] <= level), None)
        if one:
            known.remove(one)
            one["data"]["level"] = level
            world.change(one["id"], data=one["data"])
        out.append(one or stranger(world, land, event["comer"], level, 13 + 4 * level + mortal.chance.randrange(4), comes=event["at"]))
    return out


def stranger(world: World, land: dict, what: str, level: int, age: int, place: int | None = None, *, host=None, name="", hidden="", **more) -> dict:
    """Somebody new, who stays in the world from now on."""
    town = world.thing(world.town(place))["name"] if place else ""
    taken = [row["name"] for row in world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")]
    if court := host or powers.host(land["key"], what, town):
        if re.search(r"\b(watch|patrol|sentry|sentries|watchmen|watchman)\b", what, re.I):
            return dead.raise_one(world, court, "redcoat_guard", place, name, **more)
        name = name or mortal.called(land, mortal.chance, mortal.chance.choice("fm"), taken)["name"]
        level = level or met(range(1, mortal.realm(court["head"]["level"]) + 2), 1)[0]
        wear = court["standing"]["disciple"]["wears"]
        words = f"{what[0].upper()}{what[1:].removesuffix(', cultivator').rstrip('.')}. One of the dead of the {court['sect']}, in {wear}. Dry skin drawn tight across the teeth. Silent, following the living keeper, defending itself if left without orders."
        return world.thing(world.add("person", name, words, hidden=hidden, place=place, region=land["key"], data={"is": "salted_dead", "file": court["sect"], "level": level, "dao": "Way of Death", **more}))
    if land["key"] == "jambudvipa" and "jungle" in mortal.LANDS and town in ("Saptakunda", "Vanara-Kosha", "Kadalivana", "Mahanadi Watch") and level:
        more = {"path": dao.walks({"region": "jungle"}), "dao": mortal.chance.choice(dao.common(land["key"])), **more}
    name, words = mortal.stranger(mortal.chance, land, taken, age, town)
    if (kin := words.partition(" ")[0]) in peoples.beast.PEOPLES:
        more["is"] = kin
    if level and peoples.HOUSE.search(words) and mortal.chance.random() < 1 / 2:
        more["core"] = {"id": mortal.chance.choice([*cores.ROWS[cores.DEMONIC]])}
    return world.thing(world.add("person", name, f"{what}, {words}", place=place, region=land["key"], data={"level": level, **more}))


def _held(world: World, land: dict, day: int) -> None:
    """A great day that no player had a part in: somebody won, somebody bought, somebody came back with something."""
    if not (what := great(day * DAY)):
        return
    if land["key"] == "jungle" and what == "sale":
        return
    lives = {one["data"]["sect"] for one in world.things("kind='player' AND state='' AND region=? AND json_extract(data,'$.house') IS NOT NULL", land["key"])}
    others = [mortal.region(house) for house in houses.every(land["key"]) if house in lives]
    if what == "war":
        for each in (land, *others):
            if (world.setting("held") or {}).get((this := war.breaks(world, each, day * DAY))["place"]) != day:
                war.passes(world, each, {**this, "push": 0, "left": this["strong"]}, day * DAY)
        return
    for kind in (*land["standing"].values(), *(each["standing"]["disciple"] for each in others)):
        event = kind.get("sale" if what == "opening" else what)
        if not event or (world.setting("held") or {}).get(event["at"]) == day:
            continue
        place = world.named(event["at"], "place")
        if what == "sale":
            from . import sales
            event = sales.event(world, land["key"], event, day * DAY)
        there, prize = able(world, land, place["id"]), offered(world, what, event["at"], day * DAY, land["key"])[-2 if what == "sale" else -1]  # the dearest leaves the town again
        if what == "bouts":
            size = event.get("field", FIELD)
            goes = mortal.chance.sample(there, min(size, len(there)))
            goes += comers(world, land, event, mortal.chance.sample(field(size), size - len(goes)))
            bouts(world, land, event, prize, mortal.chance.sample(goes, size), day * DAY + event["hour"] * HOUR)
        elif there:
            takes(world, mortal.chance.choices(there, [mind.level(each) for each in there])[0], prize, what, event, day * DAY)
        over(world, event["at"], day)


def partners(world, land, event, levels):
    return comers(world, land, event | {"at": event["at"] + " (partners)"}, levels)


def bout_rules(custom: str) -> list[str]:
    return [] if custom == "plain" else [custom]


def bouts(world: World, land: dict, event: dict, prize: dict, goes: list[dict], at: int, paired=()) -> None:
    """Those who are still in it go on against each other until one is left."""
    teams = [[one] for one in goes]
    if event.get("custom") == "two_on_two":
        for team, partner in zip(teams, paired or partners(world, land, event, list(map(mind.level, goes)))):
            team.append(partner)
    afar.begins(world, "bouts", land, world.named(event["at"], "place")["id"], [teams], at, fight_rules=bout_rules(event.get("custom", "plain")), prize=prize, event={key: event[key] for key in ("name", "at")})


def won(world: World, land: dict, now: dict, fights: list[dict]) -> None:
    """The last bout of those that no player saw to the end."""
    last = fights[-1]
    one, other = last["sides"][last["on"]][0], last["sides"][not last["on"]][0]
    takes(world, world.thing(one["id"]), now["prize"], "bouts", {**now["event"], "foe": other["name"]}, now["at"])


def takes(world: World, one: dict, prize: dict, what: str, event: dict, at: int) -> int:
    """Somebody has this now, and people talk about it."""
    how = {"bouts": "won {event}, the last bout of it against {foe}, and took home {prize}", "sale": "bought {prize} at {event}", "opening": "came back with {prize} from where it had opened for a day, and will not say what it was like"}[what]
    world.happened(f"{one['name']} {how.format(event=event['name'], foe=event.get('foe'), prize=treasures.the(prize['name']))}.", place=world.named(event["at"], "place")["id"], region=one["region"], reach="town", about=(one["id"],), at=at)
    return treasures.lay(world, prize, one["id"], one["region"])


@lru_cache(maxsize=None)
def _posts(key: str) -> set[str]:
    """Whoever takes in the candidates and keeps the books, in every house of a land."""
    return {name for house in (key, *houses.every(key)) for land in [mortal.region(house)] for name in (land["host"].split(",")[0], *(kind.get("clerk") for kind in land["standing"].values()))}


def needed(world: World, land: dict, one: dict) -> bool:
    """Whoever takes in the candidates, keeps the books, is suspected of what nobody can explain, or is out on an errand with a player does not die on the side."""
    return one["name"] in _posts(land["key"]) or "riddle" in one["data"] or bool(world.things("kind='player' AND state='' AND json_extract(data,'$.errand.mate')=?", one["id"]))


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
    """The person a character has this promise with. Of the dead (manuals.py) nobody is left."""
    if "else" in promise["data"]:
        return None
    for text in (promise[key].replace(world.thing(promise["holder"])["name"], "") for key in ("name", "about")):  # what was promised may speak of others as well
        if there := [one for one in world.things("kind='person' AND state='' AND region=?", promise["region"]) if named(one["name"], text)]:
            return max(there, key=lambda one: len(set(plain(one["name"]).split()) & set(plain(text).split())))
    return None


def due(scene) -> str:
    """Whoever is waiting for a promise whose time is up, and how they go about it. Each comes once a day."""
    world = scene.world
    for promise in scene.promises():
        data = promise["data"]
        if data.get("due", world.now + 1) <= world.now and world.now - data.get("called", -DAY) >= DAY and (one := between(world, promise)) and "being" in one["data"]:
            with world.saving():
                world.change(promise["id"], data={**data, "called": world.now})
            how = mind.HOW[mind.toward(scene, one, "asking")]
            return DUE.format(who=promise["name"], what=promise["about"], name=one["name"], how=how, record=scene.person(one, True))
    return ""


def settled(world: World, promise: dict, how: str) -> None:
    """A promise is kept or broken. Whoever it was given to makes something of that, and people hear of a broken one."""
    player, one = world.thing(promise["holder"]), between(world, promise)
    world.change(promise["id"], f"Promise {how}", state=how)
    if one:
        mine = own(player, promise)
        who, whom = (player, one) if mine else (one, player)
        if mine:
            world.feels(one["id"], player["id"], *((-3, f"did not keep a promise: {promise['about']}") if how == "broken" else (2, f"kept a promise: {promise['about']}")))
        if how == "broken":
            world.happened(f"{who['name']} did not keep a promise to {whom['name']}: {promise['about']}.", place=player["place"], region=promise["region"], reach="town", about=(one["id"], player["id"]))
