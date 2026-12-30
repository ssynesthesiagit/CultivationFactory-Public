"""Long stories share a clock across all lands. Each person remembers only their own meetings."""
from functools import cache
from pathlib import Path
from random import Random
import re

from . import atlas, dao, feasts, mortal, powers
from .world import DAY

SHELF = Path(__file__).with_name("sagas")
RECORD = """SAGA | number of the question that has come true in this passage by what the character did (0 if none). Count only what happened, never a plan or an offer."""
PRIVATE = """For you alone. Show only what somebody here would see or say. Never reveal that this is one long story, its title, act or end. Leave the player free."""


def _read(text):
    head, people, *parts = re.split(r"^## ", text, flags=re.M)
    tale = dict(row.split(": ", 1) for row in head.splitlines()[1:] if row)
    tale["people"], tale["acts"] = {}, {}
    for row in people.strip().splitlines()[1:]:
        name, who, place, power, mind = row[2:].split(" | ")
        level, path = power.split()
        wants, hidden = mind[7:].split(" Knows: ", 1)
        tale["people"][name] = (who, place, int(level), path, wants, "Knows: " + hidden)
    for part in parts:
        heading, *rows = part.strip().splitlines()
        label, days = heading.partition(". ")[0], heading.rsplit(" | ", 1)[1]
        act = dict(days=0 if days == "end" else int(days), marks=[], meets=[], asks=[], towns=set())
        for row in filter(None, rows):
            key, value = row.split(": ", 1)
            if key == "World":
                verb, place, *more = value.split(" | ")
                act["marks"].append((verb, place, *more))
                where = more[0] if verb == "goes" else place
                land, _, town = where.partition(", ")
                if town:
                    act["towns"].add(where)
                if verb in ("war", "peace"):
                    act["towns"].add(f"{powers.land_of(land, more[0])}, {more[0]}")
            elif key == "Meet":
                place, seen, behind = value.split(" | ")
                act["meets"].append((place, seen, behind))
                if ", " in place and place.split(", ", 1)[1] not in ("any town", "road", "wild"):
                    act["towns"].add(place)
            elif key == "Asks":
                act["asks"].append(value.rsplit(" -> ", 1))
            else:
                act[key] = value
        tale["acts"][label] = act
    return tale


@cache
def book():
    return {file.stem: _read(file.read_text(encoding="utf-8")) for file in sorted(SHELF.glob("*.md"))}


def _start(world, day):
    dice = Random(f"{world.seed} sagas")
    order = list(book())
    dice.shuffle(order)
    waiting = {key: day + dice.randint(*map(int, book()[key]["Wakes"].split())) for key in order}
    return dict(waiting=waiting, live={}, ended={}, met={}, customs={}, prices={}, due=min(waiting.values(), default=None))


def _place(world, where):
    land, town = where.split(", ", 1)
    return powers._place(world, land, town)


def people(world, key, at, cast):
    paths = {name.split()[0].lower(): name for name in dao.PATHS}
    people = {}
    for name, (who, place, level, path, wants, hidden) in cast.items():
        data = dict(level=level, age=int(who.rsplit(", ", 1)[1]), wants=wants)
        if level:
            data.update(path=paths[path], dao=Random(f"{world.seed} {key} {name}").choice(list(dao.aspects())))
        people[name] = world.add("person", name, who + ".", hidden=hidden, data=data, region=place.split(", ")[0], place=_place(world, place), at=at)
    return people


def _people(world, key, at):
    return people(world, key, at, book()[key]["people"])


def mark(world, key, verb, place, value=""):
    state = world.sagas or _start(world, world.now // DAY)
    _mark(world, state, key, {}, world.now, verb, place, value)
    world.set("sagas", state)


def _mark(world, state, key, people, at, verb, place, value=""):
    day = at // DAY
    if verb in ("goes", "dead"):
        person = world.thing(people[place])
        if not person["state"]:
            if verb == "dead":
                world.change(person["id"], state="dead")
                world.note(person["id"], f"Died on day {day + 1}.", "change", at=at)
                world.bodies.end(person)
            else:
                world.change(person["id"], place=_place(world, value), region=value.split(", ")[0])
        return
    land, _, town = place.partition(", ")
    if verb in ("news", "rumour"):
        spot = _place(world, place) if town else powers._place(world, land, mortal.region(land)["name"])
        world.happened(value, place=spot, region=land, reach="town" if verb == "news" else "rumour", at=at)
    elif verb == "custom":
        state["customs"].setdefault(place, []).append([day, value])
    elif verb == "price":
        ware, factor = value.rsplit(" ", 1)
        state["prices"].setdefault(key, {}).setdefault(land, {})[ware.lower()] = factor
    elif verb == "ruler":
        powers._turn(world, land, "heads", town, dict(head=value, how=f"{value} now rules {town}.", wants=""))
    elif verb == "war":
        if powers.ties(world, land).get(powers._pair(town, value)) != "war":
            powers._declares(world, mortal.region(land), town, value, at)
    elif verb == "peace":
        powers.peace(world, land, town, value)
    elif verb in ("burnt", "empty"):
        powers.ruin(world, land, town, "Burnt to the ground." if verb == "burnt" else "The town stands empty. No one answers.")
    elif verb in ("shut", "open"):
        powers._turn(world, land, "gates", town, True if verb == "shut" else None)


def _enter(world, state, key, label, at):
    story, act = state["live"][key], book()[key]["acts"][label]
    story.update(act=label, since=at // DAY)
    if act["days"]:
        story["due"] = story["since"] + act["days"]
    else:
        state["prices"].pop(key, None)
        state["ended"][key] = state["live"].pop(key)
        del story["due"]
    for change in act["marks"]:
        _mark(world, state, key, story["people"], at, *change)
    if not act["days"]:
        for place in sorted(act["towns"]):
            state["customs"].setdefault(place, []).append([story["since"] + atlas.SEASON * atlas.YEAR, act["Later"]])


def _fill(world, state, day):
    waiting, live = state["waiting"], state["live"]
    for key, wakes in list(waiting.items()):
        if len(live) == 4:
            break
        if wakes <= day:
            del waiting[key]
            live[key] = dict(people=_people(world, key, day * DAY))
            _enter(world, state, key, next(iter(book()[key]["acts"])), day * DAY)
    dates = [story["due"] for story in live.values()]
    if len(live) < 4:
        dates.extend(waiting.values())
    state["due"] = min(dates, default=None)


def go_on(world, today):
    state = world.sagas
    if not state:
        world.set("sagas", _start(world, today))
        return
    if state["due"] is None or state["due"] > today:
        return
    while (day := state["due"]) is not None and day <= today:
        for key, story in list(state["live"].items()):
            if story["due"] == day:
                _enter(world, state, key, book()[key]["acts"][story["act"]]["Else"], day * DAY)
        _fill(world, state, day)
    world.set("sagas", state)


def _town(scene):
    return scene.city.get("title") or ("" if scene.out else scene.land["map"]["town"])


def sky(world, land):
    return " ".join(mark[2] for key, story in world.sagas.get("live", {}).items()
                    for mark in book()[key]["acts"][story["act"]]["marks"] if mark[:2] == ("sky", land))


def customs(state, land, town, today):
    out = []
    for place in (f"{land}, {town}", land):
        rows = state.get("customs", {}).get(place, [])
        out.extend(text for day, text in sorted(reversed(rows), key=lambda row: -row[0]) if day <= today)
    return out[:3]


def _rates(state, land):
    rates = {}
    for prices in state.get("prices", {}).values():
        rates.update(prices.get(land, {}))
    return rates


def prices(scene):
    """One local price list for a whole counter. A free bed or a barter stays free of coin."""
    if hasattr(scene, "local_prices"):
        return scene.local_prices
    rates = _rates(scene.world.sagas, scene.land["key"]) | _rates(feasts.now(scene), scene.land["key"])

    def price(name, copper):
        if not rates or not copper:
            return copper
        words = name.lower()
        for ware in sorted(rates, key=len, reverse=True):
            if re.search(rf"\b{re.escape(ware.removesuffix('s'))}s?\b", words):
                factor = rates[ware]
                return max(1, round(copper / int(factor[2:]))) if "/" in factor else copper * int(factor)
        return copper
    return price


def here(scene):
    world, land, town = scene.world, scene.land["key"], _town(scene)
    state = world.sagas
    lines = customs(state, land, town, world.now // DAY)
    today = feasts.now(scene)
    lines += customs(today, land, town, world.now // DAY)
    if town and powers.shut(world, land, town):
        lines.append(f"The way into {town} is shut.")
    if rates := _rates(state, land) | _rates(today, land):
        lines.append("Local prices as a share of the usual price: " + ", ".join(f"{ware} × {factor}" for ware, factor in rates.items()) + ".")
    return " ".join(lines)


def meetings(scene):
    return [row for party in scene.world.sagas.get("met", {}).values() for row in party if scene.actor["id"] in row["who"]]


def meet(scene, called, at):
    world, land = scene.world, scene.land["key"]
    state = world.sagas
    town = _town(scene)
    spot = "any town" if town else "wild" if land == "ocean" or atlas.where(scene).get("wild") else "road"
    fits = {land, f"{land}, {spot}", f"{land}, {town}"}
    used = {(row["key"], row["act"], row["index"]) for row in meetings(scene)}
    choices = []
    for key, story in state.get("live", {}).items():
        label = story["act"]
        if story["due"] <= at // DAY:
            continue
        for index, (place, seen, behind) in enumerate(book()[key]["acts"][label]["meets"]):
            if place in fits and (key, label, index) not in used:
                choices.append((key, label, index, seen, behind))
    if not choices:
        return
    key, label, index, seen, behind = mortal.chance.choice(choices)
    roots = {world.town(scene.place["id"])}
    if town == scene.land["map"]["town"]:
        roots.add(world.named(town, "place", land=land)["id"])
    one = None
    for name, person in state["live"][key]["people"].items():
        if re.search(rf"\b{re.escape(name)}\b", seen):
            candidate = world.thing(person)
            if candidate["state"] in ("dead", "gone"):
                seen = seen.replace(name, "{who}")
            elif not one and world.town(candidate["place"]) in roots:
                one, called = candidate, name
    words = dict(name=scene.actor["name"], who=called)
    return dict(text=seen.format(**words), behind=behind.format(**words), saga=[key, label, index]), one


def remember(scene, more):
    world = scene.world
    state = world.sagas
    key, label, index = more["saga"]
    first = re.split(r'(?<=[.!?])\s+|(?<=[.!?]")\s+', more["text"], 1)[0]
    state["met"].setdefault(str(scene.party["id"]), []).append(dict(
        key=key, act=label, index=index, day=world.now // DAY + 1, place=scene.place["name"], text=first, who=[scene.actor["id"]]))
    world.set("sagas", state)


def nearest(scene):
    state = scene.world.sagas
    if not state.get("live"):
        return
    land, town = scene.land["key"], _town(scene)
    place = f"{land}, {town}"
    beside = {one["id"] for one in scene.people()}
    met = meetings(scene)
    choices = []
    for key, story in state["live"].items():
        act = book()[key]["acts"][story["act"]]
        near = bool(beside.intersection(story["people"].values()))
        last = max((n for n, row in enumerate(met, 1) if row["key"] == key), default=0)
        local = place in act["towns"] or bool(town and land in book()[key]["Lands"] and re.search(rf"\b{re.escape(town)}\b", act["Tells"]))
        if near or local or last:
            choices.append((near, local, last, key))
    if choices:
        return max(choices)[-1]


def page(scene):
    if not (key := nearest(scene)):
        return ""
    world, tale = scene.world, book()[key]
    state = world.sagas
    story = state["live"][key]
    act = tale["acts"][story["act"]]
    lines = [PRIVATE, tale["Shape"], "Secret: " + tale["True"], act["Tells"]]
    for name, person in story["people"].items():
        one = world.thing(person)
        if one["state"] in ("dead", "gone"):
            why = " ".join(world.notes(person, "change", 1))
            lines.append(f"{name} is {one['state']}. {why} Leave them out of events from now on.")
        elif one["place"] == scene.place["id"]:
            lines.append(scene.person(one, False))
    for row in meetings(scene):
        if row["key"] == key:
            lines.append(f"They saw this at {row['place']} on day {row['day']}: {row['text']}")
    return "\n".join(lines)


def record(scene):
    if key := nearest(scene):
        story = scene.world.sagas["live"][key]
        asks = book()[key]["acts"][story["act"]]["asks"]
        if asks:
            return RECORD + "".join(f"\n{n}. {question.format(name=scene.actor['name'])}" for n, (question, _) in enumerate(asks, 1))


def settle(scene, key, number):
    world, hero = scene.world, scene.actor
    state = world.sagas
    story = state["live"][key]
    acts = book()[key]["acts"]
    act = acts[story["act"]]
    question, label = act["asks"][number - 1]
    at = world.now
    _enter(world, state, key, label, at)
    _fill(world, state, at // DAY)
    world.set("sagas", state)
    deed = question.replace("Has {name} ", "{name} has ").format(name=hero["name"]).rstrip("?") + "."
    world.note(hero["id"], deed)
    for place in sorted(act["towns"] | acts[label]["towns"]):
        land = place.partition(", ")[0]
        spot = _place(world, place)
        world.note(spot, deed)
        world.happened(deed, place=spot, region=land, reach="town", about=[hero["id"]])
