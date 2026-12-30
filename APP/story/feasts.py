"""The year in a town, and the part a stranger takes in it."""
from functools import cache
from pathlib import Path
from random import Random
import re

from . import atlas, houses, lessons, mortal, sagas
from .world import DAY, plain

YEAR = atlas.YEAR * atlas.SEASON
JUDGE = """Is the player joining in one of these customs? JOIN and its number to take part, HOW and its number if they actually describe how they do it, NO otherwise. Asking about a custom is not joining in."""


def fields(rows, *many):
    out = {key: [] for key in many}
    for line in rows:
        key, value = line.split(": ", 1)
        if key in many:
            out[key].append(value.split(" | "))
        else:
            out[key] = value
    return out


@cache
def every():
    out = {}
    for file in sorted(Path(__file__).with_name("feasts").glob("*.md")):
        times = [s["name"] for s in mortal.region(file.stem)["year"]]
        for name, (when, *rows), _ in houses.blocks(file.read_text()):
            towns, time, first, length, step = when.split(" | ")
            place = mortal.region(file.stem)["name"] if towns == "whole land" else towns
            date = f"{place}, day {first} of {time}" + (f", every {step} years" if step != "1" else "")
            out[name] = dict(fields(rows, "World", "Do", "Wrong"), name=name, land=file.stem, towns=towns.split(" + "),
                             date=date, start=times.index(time) * atlas.SEASON + int(first) - 1, days=int(length), step=int(step))
    return out


@cache
def local(land, town):
    return [f for f in every().values() if town and f["land"] == land and (town in f["towns"] or "whole land" in f["towns"])]


def near(land, town, day):
    for f in local(land, town):
        year, offset = divmod(day - f["start"] + 3, YEAR)
        if year % f["step"] == 0 and offset < 3 + f["days"] + 7:
            yield f, year, "Eve" if offset < 3 else "Day" if offset < 3 + f["days"] else "After"


def marks(land, town, day):
    return [mark for f, _, phase in near(land, town, day) if phase == "Day" for mark in f["World"]]


def now(scene):
    return effects(scene.world, scene.land["key"], sagas._town(scene), scene.world.now)


def effects(world, land, town, at):
    state = dict(customs={}, prices={})
    for verb, value in marks(land, town, at // DAY):
        if verb in ("shut", "open"):
            verb, value = "custom", f"{value} is {verb}."
        sagas._mark(world, state, "feast", {}, at, verb, f"{land}, {town}", value)
    return state


def gate(land, town, day):
    return next((verb for verb, what in marks(land, town, day) if verb in ("shut", "open") and what.lower() in ("gate", "gates", "the gate")), "")


def shut(scene, destination):
    land, town, day = scene.land["key"], sagas._town(scene), scene.world.now // DAY
    name = plain(destination)
    active = {f["name"] for f, _, phase in near(land, town, day) if phase == "Day"}
    return any((f["name"] in active) == (verb == "shut") for f in local(land, town)
               for verb, what in f["World"] if verb in ("shut", "open") and plain(what) == name)


def road(scene, town):
    world, land = scene.world, scene.land["key"]
    today = day = world.now // DAY
    news = {f["name"]: f["date"] for f, _, phase in near(land, town, day) if phase == "Day"}
    if not news:
        return ""
    while gate(land, town, day) == "shut":
        day += 1
    if day > today:
        scene.passes(world.now + (day - today) * DAY)
    for one in scene.living:
        one["data"].setdefault("year", {}).update(news)
    wait = f" They wait outside until day {day + 1} before entering." if day > today else ""
    return f" A day before reaching {town}, a traveller tells them it is {'shut' if wait else 'full'} for {' and '.join(news)}.{wait}"


def hear(scene, passage):
    land, town, day = scene.land["key"], sagas._town(scene), scene.world.now // DAY
    said = passage.lower()
    heard = {f["name"]: f["date"] for f in every().values() if f["name"].lower() in said}
    for one in scene.living:
        data = one["data"]
        if data.get("stay", [None])[0] != town:
            data["stay"] = [town, day]
        if heard:
            data.setdefault("year", {}).update(heard)
        if town and day - data["stay"][1] >= 3:
            data.setdefault("year", {}).update({f["name"]: f["date"] for f in local(land, town)})


def page(scene):
    land, town, day = scene.land["key"], sagas._town(scene), scene.world.now // DAY
    lines = []
    for f, year, phase in near(land, town, day):
        until = f["start"] + year * YEAR - day
        when = ("begins tomorrow" if until == 1 else f"begins in {until} days") if phase == "Eve" else "is on today" if phase == "Day" else "has ended"
        lines.append(f"{f['name']} {when} ({f['date']}). {f['Why']} {f[phase]}")
        if phase == "Day":
            wrong = Random(f"{scene.world.seed} {f['name']} {year}").choice([*f["Wrong"], None])
            lines.extend([f["Strangers"], "Show in passing, never offer: " + "; ".join(d[0] for d in f["Do"]),
                          "Secret, never reveal: " + f["True"]])
            if wrong:
                lines.append(f"This year: {wrong[0]} Secret: {wrong[1]}")
    if not lines:
        for f in every().values():
            if f["land"] == land and (day + 3 - f["start"]) % (YEAR * f["step"]) == 0:
                lines.append(f"Travellers on their way there speak of {f['name']} ({f['date']}). {f['Why']}")
                break
    return "\n".join(lines)


def meant(scene, words, ask):
    land, town, day = scene.land["key"], sagas._town(scene), scene.world.now // DAY
    if re.search(r"\b(when|which day|what day|calendar|date|feasts|festivals)\b", words, re.I):
        asked = [f for f in every().values() if plain(f["name"]) in plain(words)]
        if asked or re.search(r"\b(feasts?|festivals?|holidays?)\b", words, re.I):
            if dates := asked or local(land, town):
                return "feast", (dates,)
    data, choices = scene.actor["data"], []
    for f, year, phase in near(land, town, day):
        for deed in f["Do"]:
            if phase == "Day" and data.get("kept_feast", {}).get(deed[0]) != year:
                choices.append((f["name"], year, deed))
    joined = any(data.get("joining") == [name, year, deed[0]] for name, year, deed in choices)
    if choices and (joined or re.search(r"\b(join|enter|take part|help|try|volunteer)\b", words, re.I)
                    or lessons._nouns(words) & lessons._nouns(" ".join(d[0] for _, _, d in choices))):
        lines = [f"{i}. {d[0]}" for i, (_, _, d) in enumerate(choices)]
        reply = ask(JUDGE, "\n".join([*lines, scene.last, "Player: " + words]), 'root ::= "NO" | ("JOIN " | "HOW ") [0-9]+')
        if (m := re.match(r"(JOIN|HOW) (\d+)\b", reply)) and int(m[2]) < len(choices):
            return "feast", (*choices[int(m[2])], m[1])


def act(scene, marks, choice):
    data = scene.actor["data"]
    if len(choice) == 1:
        data.setdefault("year", {}).update({f["name"]: f["date"] for f in choice[0]})
        return None, "Answer in local words. " + " ".join(f"{f['name']}: {f['date']}." for f in choice[0])
    name, year, (what, skill, good, bad), how = choice
    if data.get("joining") != [name, year, what] or how == "JOIN":
        data["joining"] = [name, year, what]
        return None, f"Show the scene at {name}: {what}. Stop for them to say how."
    del data["joining"]
    data.setdefault("kept_feast", {})[what] = year
    roll = None if skill == "none" else mortal.staked(mortal.check(scene.actor, skill, 13), what)
    return roll, f"{what}. This happens: {good if not roll or roll['passed'] else bad}"
