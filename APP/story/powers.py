"""Who has the say in every town, and what the powerful do to each other behind everybody's back.

A land's file (``regions/*_powers.md``) says of each town which house rules it, how, and what that house wants without saying so; what people live by there; who its criminals are; in the Empire, who
holds one of the offices of the state; and with which other towns it is on bad and on good terms. A town that lives by a house with a page of its own (houses.py) is ruled by that one.

From there the world goes on by itself. Day by day (days.py) one house carries out a scheme against another, or for it (``regions/*_plots.md``, and new ones as the world goes on: fresh.py). Each takes some
three weeks. People see three odd things of it, and nobody says that they belong together. Then it has worked or it has not, and if it has, something is different from now on: who serves whom, who is at war,
who sits at the head of a house, who holds an office, or only what a loaf costs. Two houses at war send their best against each other every few days, and the game fights that out (afar.py).

The player is told none of it. Whoever wonders about one of the odd things and looks into it finds three traces, one after the other (mysteries.looks). Then they know who is behind it, and can warn the one side or help the other.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from pathlib import Path
import re

from . import afar, atlas, cities, days, houses, insight, mortal, mysteries, pace, roads, standing, war
from .atlas import RULES, towns
from .houses import scheme
from .world import DAY

MOST, EACH = 6, 2  # so many schemes are under way in a land at a time, and so many of them in one town
SIGNS, BATTLES = (3, 8), (4, 8)  # days from one odd thing to the next, and from one battle to the next
NEAR = 8  # with so many of the next towns has everybody something to do
WARS, WINS = 2, 3  # so many wars does a land have at a time, and so many battles win one
FITS = {"friends": ("", "foe"), "foes": ("", "friend"), **dict.fromkeys(("war", "serves", "head"), ("", "foe")), **dict.fromkeys(("office", "none"), ("", "foe", "friend"))}  # what two towns may be to each other before a scheme that ends like this
PAYS = {"small": 10, "great": 30}  # gold taels for whoever warns the one side or helps the other
KNOWS = re.compile(r"\b(why|how|who|what|ask\w*|search\w*|examin\w*|inspect\w*|question\w*|follow\w*|watch\w*|spy|listen\w*|check\w*|dig|look\w*|open|read|count\w*|talk\w*)\b", re.I)
COMMON = set("about after again along always another anybody around because before behind being below beside between could every everybody everything first from have here into just know like look more morning night nobody nothing other people round same since some somebody something still take that their them then there these they thing things this those three through today tomorrow until what when where which while with without would years".split())

PAGE = """WHO HAS THE SAY IN {town}. Cultivators rule here, and mortals do the writing for them. {who}{serves} The town lives by this: {lives} Its criminals are the {under}: {crimes} {behind}{office}
{terms}{lately}{rich}{schemes}
Whatever of this follows Secret: is yours alone, and so is every scheme. Of all of it let one thing at most show in a passage, as something small that is simply there: who steps aside for whom, whose seal is on a door, what a price has done, who has been seen with whom. Nobody explains it or says that there is a plan, and {name} may walk right past it. Whoever is asked says what they know and dare to say."""
WANTS = " Secret: {wants}"
SERVES = " The {house} answer to the {lord} of {town} since they lost."
OFFICE = " Of the offices of the state, {job} is in the hands of the {house}. {public} Secret: {secret}"
TAKEN = " Of the offices of the state, {job} is in the hands of the {house} since lately, and nobody has announced it."
SCHEME = "\nA SCHEME that is under way here, and that nobody has noticed: {truth} What anybody could have seen of it so far, each for itself: {signs} {name} knows {known}"
NEWHEAD = "{head} has sat there since day {day}, {why}. Everything else has stayed as it was."
OWES = "{head} owes that seat to the {house} of {town}, and wants to be rid of whoever could say so."
FINDS = """({name} wonders about something that others in {town} only shake their heads at. People call it {title}: {about} After {hours} it is {when}. Write how {name} gets to the bottom of one thing in it, at this place: {place}. What it is like there, whom they have to talk to or get past, and then what they find out. This is it, and the reader has to learn all of it, plainly enough to draw a conclusion of their own: {clue}
Nobody there says what it means, and neither do you.{more}{whole} Stop before {name}, who is "you", says or does anything about it.)"""
WHOLE = """ But this was the last piece that was missing. Before the passage ends, everything that {name} has found falls into its place in their head, and the reader has to understand all of it, told in plain words in the order in which it happens, with who wants what and why: {truth}"""
WARNS = """({name} goes to the {other} in {town} and tells them what is behind something that people only shake their heads at: {title}. This is what {name} has found: {known} And this is all of it: {truth}
Write how {name} gets as far as somebody who can decide something there, how this one at first does not want to believe it, and which of the things that {name} has found turns them round. Then what they do about it within the hour, so that it comes to nothing. What people will say of it: {end} The {other} pay {pays}, and would be glad if nobody heard who it was that had to tell them. Somebody who works for the {one} has seen {name} go in. Stop before {name}, who is "you", says or does anything more.)"""
HELPS = """({name} goes to those who see to it for the {one} in {town}, says that they know what is behind {title}, and offers to help. This is what {name} has found: {known} And this is all of it: {truth}
Write whom {name} finds there, how this one first reckons up what it would cost to have {name} disappear instead, and what they then ask of {name}: one small thing that fits into what they are doing, and that {name} sees to within the hour. With that it works. What people will say of it: {end} The {one} pay {pays}, and shake hands on never having met. Somebody who works for the {other} has seen {name} there. Stop before {name}, who is "you", says or does anything more.)"""
FILE = "The {house} use the dead for their porters, guards, escorts and troops. A file follows a living keeper within sixty feet. The bodies never speak or bargain. Without orders they defend themselves. Name a living knot keeper, saddle keeper or last disciple separately. A keeper already brings two guards. Beyond the gate the dead include fresh corpses, bone horses, redcoat guards, well draggers, burial heaps and redcoat columns. Show the dust and fleeing people well before a heap or column arrives."
SOLDIER = re.compile(r"\b(guards?|sentr(?:y|ies)|escorts?|porters?|soldiers?|troops?|watch|watchm[ae]n|carriers?|diggers?|builders?|patrol|file|army|corpses?|undead|dead(?= of |$))\b", re.I)
FIGHTER = "One of the best of the {house}, from {town}"
HAND = "Does what has to be done for the {house}"
HATES = {True: "helped to do this to the {house}: {title}", False: "gave away what the {house} were doing: {title}"}


# What the files say, and what has become different since

@lru_cache(maxsize=1)
def lines() -> dict[str, list[str]]:
    """What people say of a war."""
    return {title: re.findall(r"^- (.+)$", rows, re.M) for title, rows in houses.parts(Path(__file__).with_name("powers.md")).items()}


@lru_cache(maxsize=None)
def plots(region: str, tribe: str) -> list[dict]:
    text = (mortal.REGIONS / f"{region}_plots.md").read_text(encoding="utf-8").replace("{tribe}", tribe)
    return [scheme(*block) for block in houses.blocks(text)]


def _turned(world, region: str) -> dict[str, dict]:
    """What has become different in this world: what two towns are to each other, who serves whom, who has come to the head of a house, and who has taken over an office."""
    return world.setting(f"powers {region}", {"ties": {}, "lords": {}, "heads": {}, "offices": {}})


def _turn(world, region: str, part: str, key: str, value) -> None:
    now = _turned(world, region)
    now[part] = {each: one for each, one in now.get(part, {}).items() if each != key} | ({} if value is None else {key: value})
    world.set(f"powers {region}", now)


def _pair(one: str, other: str) -> str:
    return " | ".join(sorted((one, other)))


@lru_cache(maxsize=None)
def _ties(region: str) -> dict[str, str]:
    return {_pair(town, one[kind][0]): kind for kind in ("friend", "foe") for town, one in towns(region).items()}


def ties(world, region: str) -> dict[str, str]:
    """What two towns are to each other today: "friend", "foe", "war" or nothing."""
    return _ties(region) | _turned(world, region)["ties"]


@lru_cache(maxsize=None)
def hosts(region):
    """Courts whose state labour and armed files are made up of the dead."""
    return {house["map"]["town"]: house for key in houses.every(region) if (house := mortal.region(key)).get("hosts") == "dead"}


def host(region, what, town="", ranks=False):
    courts = hosts(region)
    if not courts:
        return
    role = SOLDIER.search(what)
    if not (ranks or role) or re.search(r"\b(keepers?|masters?|leaders?|living)\b", what[:role.start()] if role else what, re.I):
        return
    low = what.lower()
    for seat, house in courts.items():
        if house["sect"].lower() in low or seat.lower() in low or role and town == house["sect"]:
            return house
    if role:
        return courts.get(town.removeprefix(atlas.OUTSIDE))


def ruler(world, region: str, town: str) -> dict:
    """A town as its page has it, with whoever is at the head of it today."""
    return towns(region)[town] | _turned(world, region)["heads"].get(town, {})


def holds(world, region: str, town: str) -> tuple[str, str] | None:
    """One of the offices of the state there, and the house that holds it."""
    job, *rest = towns(region)[town]["office"]
    taken = _turned(world, region)["offices"].get(town)
    return tuple(taken) if taken else (job, rest[0].removeprefix("The ")) if job else None


def open_(world, region: str, kind: str = "plot") -> list[dict]:
    return world.things("kind=? AND state='' AND region=?", kind, region)


def _place(world, region: str, name: str, about="", **more) -> int:
    """A town as a place of this world, or the seat in it. The people of a town come into it with the first who go there (roads.there)."""
    return next((one["id"] for one in world.things("kind='place' AND region=? AND name=?", region, name)), None) or world.add("place", name, about, region=region, **more)


def ruin(world, key, town, about):
    place = _place(world, key, town)
    if shut(world, key, town):
        _turn(world, key, "gates", town, None)
    world.set("ruins", [*world.setting("ruins", []), town])
    world.change(place, state="ruin", about=about)
    for person in world.things("kind='person' AND state='' AND region=? AND place IS NOT NULL", key):
        if world.town(person["place"]) == place and "bound" not in person["data"]:
            world.change(person["id"], state="gone", place=None)
    for kind in ("mystery", "plot", "strife"):
        for case in open_(world, key, kind):
            data = case["data"]
            if case["place"] == place or data.get("home") == town or town in data.get("towns", []):
                world.change(case["id"], state="over")
    for pair in ties(world, key):
        if town in pair.split(" | "):
            _turn(world, key, "ties", pair, "")


def shut(world, key, town):
    return town in _turned(world, key).get("gates", {})


def sits(world, region: str, town: str) -> None:
    """Whoever rules a town that lives by no house with a page sits there from the day on which somebody comes."""
    if town not in towns(region) or (one := ruler(world, region, town))["page"] or world.things("kind='person' AND region=? AND name=?", region, one["head"]):
        return
    seat = _place(world, region, f"The Seat of the {one['house']}", f"From here the {one['house']} rule {town}. {towns(region)[town]['how']}", place=_place(world, region, town))
    world.add("person", one["head"], f"Rules {town}, at the head of the {one['house']}. {one['how']}", hidden=one["wants"], place=seat, region=region, data={"level": one["level"], "rules": True})


# In the world

def goes_on(world, land: dict, at: int) -> None:
    """A day of it."""
    key, there = land["key"], world.things("kind='player' AND state='' AND region=?", land["key"])
    if there and not world.setting(f"powers {key}"):  # nobody comes into a land where everybody is at peace
        _declares(world, land, *mortal.chance.choice([pair.split(" | ") for pair, kind in _ties(key).items() if kind == "foe"]), at)
    fought = [now.get("strife") for now in afar.waiting(world)]
    for one in open_(world, key, "strife"):
        if one["data"]["next"] <= at and one["id"] not in fought:
            _battle(world, land, one, at)
    ruins = world.setting("ruins", [])
    lost = {one["name"]: one["state"] for one in world.things("kind='person' AND region=? AND state!='' AND json_extract(data,'$.rules')", key)}
    for town, one in towns(key).items() if lost else ():
        if town not in ruins and not one["page"] and (old := ruler(world, key, town)["head"]) in lost:
            world.happened(f"{town}: {old} is {lost[old]}.{_follows(world, land, town, at, f'because {old} is {lost[old]}')}", place=_place(world, key, town), region=key, reach="region", at=at)
    now = open_(world, key)
    for one in now:
        if not _fits(world, key, one["data"]["effect"], one["data"]["home"], one["data"]["town"]):  # something has come between the two
            _ends(world, land, one, at, False)
        elif one["data"]["next"] <= at:
            _goes_on(world, land, one, at)
    if there and mortal.chance.random() < 1 - len(now) / MOST:
        start = _of(world, land, mortal.chance.choice(there))
        busy = Counter(plot["data"]["town"] for plot in now)
        free = [town for town in towns(key) if town not in ruins and cities.key(town) in cities.files(key) and busy[town] < EACH and not any(plot["data"]["town"] == plot["data"]["home"] == town for plot in now)]
        if start in free and mortal.chance.random() < 1 / 2:
            inside(world, land, start, at)
        elif free and mortal.chance.random() < 1 / 8:
            inside(world, land, mortal.chance.choice(free), at)
        else:
            begins(world, land, start, at)


def _of(world, land: dict, one: dict) -> str:
    """The town where a player is, or the one that they come from."""
    name = world.thing(world.town(one["place"]))["name"].removeprefix(atlas.OUTSIDE)
    return name if name in towns(land["key"]) else mortal.region(house if (house := one["data"]["sect"]).startswith(land["key"]) else land["key"])["map"]["town"]


def _fits(world, region: str, effect: str, by: str, town: str) -> bool:
    """Whether that house could do this to that town, as things stand."""
    if by == town:  # between two powers within the city: whoever is to take over has to be alive
        return not (one := roads._same(world, "person", region, effect.partition(" ")[2])) or not one["state"]
    (what, _, job), house = effect.partition(" "), towns(region)[by]
    if what == "war" and len(open_(world, region, "strife")) >= WARS or what == "serves" and town in _turned(world, region)["lords"] or what == "head" and towns(region)[town]["page"]:
        return False
    return ties(world, region).get(_pair(town, by), "") in FITS[what] and not (job and (house["kind"] == "an office of the Throne" or holds(world, region, town) == (job, house["house"])))


def begins(world, land: dict, start: str, at: int) -> int:
    """Somebody sets to work in some town, and the closer it is to this one, the sooner."""
    key, chance = land["key"], mortal.chance
    every, tie = towns(key), ties(world, key)
    ruins = world.setting("ruins", [])
    near = lambda town: sorted((name for name in every if name not in ruins), key=lambda other: atlas.way(key, every[other]["at"], every[town]["at"]))
    busy = Counter(one["data"]["town"] for one in open_(world, key))
    among = [town for town in near(start) if busy[town] < EACH]
    town = chance.choices(among, [(1 + rank) ** -1.5 for rank in range(len(among))])[0]
    others = [other for rank, other in enumerate(near(town)) if every[other]["house"] != every[town]["house"] and (rank <= NEAR or tie.get(_pair(town, other)))]

    @lru_cache(maxsize=None)
    def who(effect: str) -> list[str]:
        """Whoever could do this to that town."""
        return [other for other in others if _fits(world, key, effect, other, town)]

    one = world.fresh.take(key, "plot", lambda one: who(one["effect"]))
    by = chance.choices(able := who(one["effect"]), [1 + (tie.get(_pair(town, other)) == "foe") for other in able])[0]
    names = {"one": every[by]["house"], "home": by, "town": town, "other": every[town]["house"], "under": every[town]["under"]}
    return _start(world, land, at, one, names)


def inside(world, land: dict, town: str, at: int) -> int:
    """Within one town: its own schemes first, then any of the land's that can end here."""
    key = land["key"]
    city = cities.get(key, town)
    used = {row["name"] for row in world.rows("SELECT name FROM thing WHERE kind='plot' AND region=? AND place=?", key, _place(world, key, town))}
    if left := [one for one in city["schemes"] if one["title"] not in used and _fits(world, key, one["effect"], town, town)]:
        one = mortal.chance.choice(left)
        first, other = one["one"], one["other"]
    else:
        local = plots(key, land["tribe"])
        one = world.fresh.take(key, "plot", lambda one: one["effect"] == "none" and one in local)
        first = mortal.chance.choice(list(city["powers"]))
        other = city["powers"][first]["against"][0]
    return _start(world, land, at, one, {"one": first, "other": other, "town": town, "home": town, "under": towns(key)[town]["under"]})


def _start(world, land: dict, at: int, one: dict, names: dict) -> int:
    key, town = land["key"], names["town"]
    words = names | {side: names[side].removeprefix("The ") for side in ("one", "other")}
    said = lambda text: text if "one" in one else re.sub(r"s's\b", "s'", text.format(**words))
    plot = world.add("plot", said(one["title"]), hidden=said(one["truth"]), place=_place(world, key, town), region=key, data={
        **names, "size": one["size"], "effect": one["effect"], "signs": [*map(said, one["signs"])], "clues": [[*map(said, clue)] for clue in one["clues"]], **{part: said(one[part]) for part in ("done", "failed", "since")}, "shown": 0, "begun": at})
    _goes_on(world, land, world.thing(plot), at)
    return plot


def _goes_on(world, land: dict, plot: dict, at: int) -> None:
    """The next odd thing can be seen, or it has come to its end."""
    data = plot["data"]
    if data["shown"] == len(data["signs"]):
        return _ends(world, land, plot, at)
    sign = data["signs"][data["shown"]]
    world.happened(sign, place=plot["place"], region=land["key"], reach="town", about=(plot["id"],), at=at)
    world.change(plot["id"], about=f"{plot['about']} {sign}".strip(), data=data | {"shown": data["shown"] + 1, "next": at + mortal.chance.randint(*SIGNS) * DAY})


def _ends(world, land: dict, plot: dict, at: int, worked: bool | None = None, about=()) -> None:
    """It has worked, or it has not. The stronger house has the better chance, unless somebody has had a hand in it."""
    key, data, town = land["key"], plot["data"], plot["data"]["town"]
    if worked is None:
        if data["home"] == town:
            rich = cities.today(world, key, town)
            first, other = rich[data["one"]], rich[data["other"]]
        else:
            first, other = ruler(world, key, data["home"]), ruler(world, key, town)
        worked = mortal.chance.random() < min(.8, max(.2, 1 / 2 + (first["level"] - other["level"]) / 20))
    world.change(plot["id"], state="done" if worked else "failed")
    more = _changes(world, land, data, at) if worked else ""
    if worked:
        world.note(plot["place"], data["since"])
    great = data["size"] == "great"
    world.happened(f"{town}: {data['done' if worked else 'failed']}{more}" if great else data["done" if worked else "failed"], place=plot["place"], region=key, reach="region" if great else "town", about=(plot["id"], *about), at=at)


def _changes(world, land: dict, data: dict, at: int) -> str:
    """What is different from now on between the two houses. Returns what everybody hears of it."""
    key, by, town, (what, _, whom) = land["key"], data["home"], data["town"], data["effect"].partition(" ")  # the office, or who takes over
    if what == "trade":
        cities.changes(world, key, data)
    elif what in ("friends", "foes"):
        _turn(world, key, "ties", _pair(by, town), what[:-1])
    elif what == "office":
        _turn(world, key, "offices", town, [whom, data["one"]])
    elif what == "war":
        _declares(world, land, by, town, at)
    elif what == "serves":
        return _serves(world, key, town, by)
    elif what == "head" and by == town:
        other = data["other"].removeprefix("The ")
        old = cities.today(world, key, town)[data["other"]]["head"]
        head = whom or _successor(world, land)  # a scheme that began before its page had the name
        cities.changes(world, key, data, head)
        if gone := roads._same(world, "person", key, old):
            world.note(gone["id"], f"No longer at the head of the {other}. {head} has taken their place.")
            if known := roads._same(world, "person", key, head):
                now = next(one for one in cities.people(world, key, town) if one["name"] == head)
                world.note(known["id"], f"At the head of the {other} now.")
                world.change(known["id"], place=roads._same(world, "place", key, now["at"])["id"], data=known["data"] | {"level": now["level"]})
            else:
                roads.settle_city(world, key, town)
        return f" {head} is at the head of the {other} now."
    elif what == "head":
        return _follows(world, land, town, at, f"when {ruler(world, key, town)['head']} was gone from one day to the next", by)
    return ""


def _successor(world, land: dict) -> str:
    key = land["key"]
    taken = {name.removeprefix("Prefect ") for name in [who["name"] for who in world.things("kind='person' AND region=?", key)] + [ruler(world, key, other)["head"] for other in towns(key)]}
    return mortal.called(land, mortal.chance, mortal.chance.choice("fm"), taken)["name"]


def _follows(world, land: dict, town: str, at: int, why: str, by: str = "") -> str:
    """Somebody else sits at the head of a house, and may owe it to the house of another town. Returns what everybody hears of it."""
    key, one, old = land["key"], towns(land["key"])[town], ruler(world, land["key"], town)["head"]
    head = "Prefect " * old.startswith("Prefect ") + _successor(world, land)
    _turn(world, key, "heads", town, {"head": head, "level": max(5, one["level"] - mortal.chance.randrange(4)), "how": NEWHEAD.format(head=head, day=at // DAY + 1, why=why)} | ({"wants": OWES.format(head=head, house=towns(key)[by]["house"], town=by)} if by else {}))
    for gone in world.things("kind='person' AND region=? AND name=?", key, old):
        if not gone["state"]:
            world.change(gone["id"], f"Was gone from one day to the next, and {head} sat there instead", state="gone", place=None)
        sits(world, key, town)
    return f" {head} is at the head of the {one['house']} now."


def _serves(world, region: str, town: str, lord: str) -> str:
    _turn(world, region, "ties", _pair(town, lord), "")
    under = lord
    while under and (above := _turned(world, region)["lords"].get(under)) != town:
        under = above
    if under:  # nobody serves whoever serves them
        _turn(world, region, "lords", under, None)
    _turn(world, region, "lords", town, lord)
    return f" {town} answers to {lord} from now on."


# War between two towns

def land_of(region, town):
    """The other side of a war may lie across a border."""
    return region if town in towns(region) else next(key for key in mortal.LANDS if town in towns(key))


def peace(world, region, home, town):
    pair = _pair(home, town)
    for key in {region, land_of(region, town)}:
        _turn(world, key, "ties", pair, "")
    for war in open_(world, region, "strife"):
        if _pair(*war["data"]["towns"]) == pair:
            world.change(war["id"], state="over")


def _names(region: str, home: str, town: str) -> dict:
    return {"one": towns(region)[home]["house"], "home": home, "other": towns(land_of(region, town))[town]["house"], "town": town}


def _declares(world, land: dict, home: str, town: str, at: int) -> None:
    key = land["key"]
    other = land_of(key, town)
    place = _place(world, other, town)
    for low, high in ((home, town), (town, home)):  # nobody serves whom they fight
        if _turned(world, key)["lords"].get(low) == high:
            _turn(world, key, "lords", low, None)
    for region in {key, other}:
        _turn(world, region, "ties", _pair(home, town), "war")
    strife = world.add("strife", f"The war between {home} and {town}", place=place, region=key, at=at, data={"towns": [home, town], "won": [0, 0], "best": [[], []], "since": at, "next": at + mortal.chance.randint(*BATTLES) * DAY})
    news = mortal.chance.choice(lines()["Declared"]).format(**_names(key, home, town))
    for region in {key, other}:
        world.happened(news, place=place, region=region, reach="region", about=(strife,), at=at)


def _battle(world, land: dict, strife: dict, at: int) -> None:
    """Two of the best on either side. Whoever has lived through the last one comes again."""
    key, two, best = land["key"], strife["data"]["towns"], strife["data"]["best"]
    regions = [land_of(key, town) for town in two]
    levels = [ruler(world, region, town)["level"] for region, town in zip(regions, two)]
    for side, town in enumerate(two):
        region = regions[side]
        best[side] = [one for one in best[side] if not world.thing(one)["state"]]
        while len(best[side]) < war.KNOT:
            level = days.met(range(1, 4), 1)[0] + (levels[side] > levels[not side])
            best[side].append(days.stranger(world, mortal.region(region), FIGHTER.format(house=towns(region)[town]["house"], town=town), *war._like(level), host=hosts(region).get(town))["id"])
    world.change(strife["id"], data=strife["data"])
    afar.begins(world, "clash", land, strife["place"], [[[world.thing(one) for one in side] for side in best]], at, strife=strife["id"])


def fought(world, land: dict, now: dict, fights: list[dict]) -> None:
    """A battle is over (table.ENDS)."""
    strife, [how] = world.thing(now["strife"]), fights
    for one in sum(afar.down(how), []):
        if mortal.chance.random() < war.DIES[0]:
            world.change(one, f"Killed in {strife['name'][0].lower()}{strife['name'][1:]}", state="dead")
    for one in sum(strife["data"]["best"], []):
        war.off(world, world.thing(one))
    home, town = strife["data"]["towns"]
    names = _names(land["key"], home, town)
    text = mortal.chance.choice(lines()["Drawn"]) if how["won"] is None else mortal.chance.choice(lines()["Battles"])
    houses_ = (names["one"], names["other"])
    if how["won"] is not None:
        names = {"winner": houses_[how["won"]], "loser": houses_[not how["won"]], "town": (home, town)[not how["won"]]}
    world.happened(text.format(**names), place=strife["place"], region=land["key"], reach="region", about=(strife["id"],), at=now["at"])
    counts(world, land, strife["id"], how["won"], now["at"])


def counts(world, land: dict, strife: int, won: int | None, at: int) -> None:
    """A battle counts for one side, or for nobody. Whoever has won enough of them has won the war."""
    one = world.thing(strife)
    if one["state"]:
        return
    data, key = one["data"], land["key"]
    if won is not None:
        data["won"][won] += 1
    world.change(strife, data=data | {"next": at + mortal.chance.randint(*BATTLES) * DAY})
    if won is None or data["won"][won] < WINS:
        return
    winner, loser = data["towns"][won], data["towns"][not won]
    names = _names(key, *data["towns"])
    houses_ = (names["one"], names["other"])
    text = mortal.chance.choice(lines()["Peace"]).format(**names, winner=houses_[won], loser=houses_[not won])
    peace(world, key, *data["towns"])
    more = _serves(world, key, loser, winner) if all(t in towns(key) for t in data["towns"]) else ""
    for town in (winner, loser):
        world.note(_place(world, land_of(key, town), town), text)
    world.happened(text + more, place=one["place"], region=key, reach="region", about=(strife,), at=at)


def against(world, land: dict) -> dict:
    """The war in which this house stands (war.py): which one, on which side of it the house is, and who is on the other."""
    town = land["map"]["town"]
    for one in open_(world, land["key"], "strife"):
        if town in one["data"]["towns"]:
            side = one["data"]["towns"].index(town)
            foe = one["data"]["towns"][not side]
            house = towns(land_of(land["key"], foe))[foe]
            return {"strife": one["id"], "side": side, "foe": house["house"], "foetown": foe, "colours": mortal.region(house["page"])["standing"]["disciple"]["wears"] if house["page"] else f"the colours of {foe}"}
    return {}


# For the character

def _here(scene) -> str:
    """The town that they are in, if they are in one, and nothing as long as the trial is still ahead."""
    title = atlas.where(scene).get("title") or scene.land["map"]["town"]
    return title if standing.of(scene) and title in towns(scene.land["key"]) else ""


def near(scene) -> list[dict]:
    """What is under way where the character is."""
    town = _here(scene)
    return [one for one in open_(scene.world, scene.land["key"]) if one["data"]["town"] == town]


def _sides(plot: dict) -> tuple[str, str]:
    """What somebody can do who knows all of it."""
    return f"Warn the {plot['data']['other'].removeprefix('The ')} about {plot['name']}", f"Offer the {plot['data']['one'].removeprefix('The ')} your help with {plot['name']}"


def follows(words, title, about):
    shared = roads._said(words) & roads._said(about) - COMMON
    return mysteries.LOOKS.search(words) or roads.called(title, words) or KNOWS.search(words) and len(shared) >= 2


def meant(scene, words: str) -> dict[str, tuple[str, str, str]]:
    """For words that go after one of the odd things, or bring what is behind it to one side or the other (standing.meant)."""
    every = {}
    for one in near(scene):
        warn, aid = _sides(one)
        if mysteries.found(scene.actor, one) == len(one["data"]["clues"]):
            every |= {warn: ("side", f"warn tell inform {one['data']['other']}", ""), aid: ("side", f"offer help join {one['data']['one']}", "")}
        elif follows(words, one["name"], one["about"]):
            seen = one["data"]["signs"][:one["data"]["shown"]][::-1]
            every[f"Look into {one['name']}"] = ("trace", words, max(seen, key=lambda sign: len(roads._said(words) & roads._said(sign) - COMMON)).rstrip("."))
    return every


def sides(scene, marks: list[dict], title: str) -> str:
    """The character tells the one side, or helps the other. Returns what the game master is told."""
    world, one, land = scene.world, scene.actor, scene.land
    this = next((each for each in near(scene) if title in _sides(each) and mysteries.found(one, each) == len(each["data"]["clues"])), None)
    if not this:
        return ""
    data, helps = this["data"], title == _sides(this)[1]
    scene.on_time(marks, "2 hours")
    scene.on_coin(marks, one["name"], f"+{PAYS[data['size']]} GT", this["name"])
    if "pay" in standing.of(scene):
        marks += standing.gain(one, standing.ATTAINED[2 + (data["size"] == "great")])
    marks += insight.keeps(one, f"scheme {this['id']}", f"saw through what was going on behind {this['name']}", data["size"] == "great")
    _ends(world, land, this, world.now, helps, scene.ids)
    if not helps and data["home"] != data["town"] and ties(world, land["key"]).get(_pair(data["home"], data["town"])) != "war":
        _turn(world, land["key"], "ties", _pair(data["home"], data["town"]), "foe")
    level = max(1, one["body"]["level"] + mortal.chance.randint(-1, 2))
    hurt = data["other" if helps else "one"].removeprefix("The ")
    foe = days.stranger(world, land, HAND.format(house=hurt), *war._like(level), place=this["place"])
    world.feels(foe["id"], one["id"], -6, HATES[helps].format(house=hurt, title=this["name"]))
    pace.begins(scene, {})
    return (HELPS if helps else WARNS).format(name=one["name"], title=this["name"], truth=this["hidden"], known=mysteries.known(scene, this), end=data["done" if helps else "failed"], pays=f"{PAYS[data['size']]} GT", town=data["town"], **{key: data[key].removeprefix("The ") for key in ("one", "other")})


def _terms(world, region: str, town: str, why: bool) -> list[str]:
    """What the town is to others today, and if it is wanted, why."""
    out, every = {"war": [], "foe": [], "friend": []}, towns(region)
    for pair, kind in ties(world, region).items():
        if kind and town in (two := pair.split(" | ")):
            other = two[two[0] == town]
            reason = "" if kind == "war" else next((each[kind][1] for each, name in ((every[town], other), (every[other], town)) if each[kind][0] == name), "")
            out[kind].append(f"{other}{f' ({reason})' if why and reason else ''}")
    return [f"{words} {', '.join(out[kind])}." for kind, words in (("war", "At war with"), ("foe", "On bad terms with"), ("friend", "On good terms with")) if out[kind]]


def page(scene) -> str:
    """What the game master has to know of all this where the character is."""
    if not (town := _here(scene)) or town in scene.world.setting("ruins", []):
        return ""
    world, key, name = scene.world, scene.land["key"], scene.actor["name"]
    one, lord, job = ruler(world, key, town), _turned(world, key)["lords"].get(town), holds(world, key, town)
    office = "" if not job else TAKEN.format(job=job[0], house=job[1]) if town in _turned(world, key)["offices"] else OFFICE.format(job=job[0], house=job[1], public=one["office"][2], secret=one["office"][3])
    spot = _place(world, key, town)
    lately = [] if spot == scene.place["id"] else world.notes(spot, "fact", 3)
    known = lambda plot: f"this much of it: {found}" if (found := mysteries.known(scene, plot)) else "nothing of it"
    plots = near(scene)
    return PAGE.format(town=town, name=name, who=RULES.format(**one, rung=mortal.rung(one["level"])) + (WANTS.format(**one) if one["wants"] else ""), serves=SERVES.format(house=one["house"], lord=towns(key)[lord]["house"], town=lord) if lord else "", lives=one["lives"] + (" " + FILE.format(**one) if town in hosts(key) else ""),
                       under=one["under"], crimes=one["crimes"], behind=f"Secret: {one['behind']}", office=office, terms=" ".join(_terms(world, key, town, True)), lately=f" What has changed there lately: {' '.join(f'{fact.rstrip('.')}.' for fact in lately)}" if lately else "",
                       rich=cities.page(scene, town, plots), schemes="".join(SCHEME.format(truth=plot["hidden"], signs=plot["about"], name=name, known=f"{known(plot)}{'' if known(plot).endswith('.') else '.'}") for plot in plots))


def card(world, region: str, town: str, been: bool = False) -> dict:
    """For the map, what everybody can say of it today."""
    one, lord, job = ruler(world, region, town), _turned(world, region)["lords"].get(town), holds(world, region, town)
    return {**(cities.card(world, region, town) if been else {}), "rule": f"{'' if one['page'] else f'It is ruled by the {one["house"]}, {one["kind"]}. '}At the head: {one['head']}, {mortal.rung(one['level'])}.", "lives": one["lives"], "terms": " ".join([*([f"It answers to {lord}."] if lord else []), *_terms(world, region, town, False)]),
            "office": f"{job[0][0].upper()}{job[0][1:]} {'are' if job[0].startswith('the') and job[0].split()[1] in ('grain', 'locks', 'courts', 'schools') else 'is'} in the hands of the {job[1]}." if job else ""}


def view(scene) -> list[dict]:
    """For the player: whatever they have begun to look into, as long as it is under way."""
    here = [one["id"] for one in near(scene)]
    return [{"title": one["name"], "about": one["about"], "town": one["data"]["town"], "here": one["id"] in here, "more": many < len(one["data"]["clues"]), "found": [{"place": where, "text": what} for where, what in one["data"]["clues"][:many]],
             **({} if many < len(one["data"]["clues"]) else {"truth": one["hidden"], "sides": _sides(one)})} for one in open_(scene.world, scene.land["key"]) if standing.of(scene) and (many := mysteries.found(scene.actor, one)) > 0]
