"""The map plan: a short form that says what a place is, never where anything stands. Dice or the local model fill it."""
from __future__ import annotations

import json
import random

from .site import DATA, KINDS

PLACES, ROOMS, CLUTTER, CENTRES, HAZARDS = (DATA[key] for key in ("places", "rooms", "clutter", "centres", "hazards"))
WINDOW = [name for name in PLACES if not any(name in kinds for kinds in KINDS.values())]   # what one can pick there; the dice choose the kind
CHOICES = {
    "place": [name for name in PLACES if name not in KINDS],
    "size": list(DATA["sizes"]),
    "space": ["open", "mixed", "tight"],
    "time": ["dawn", "day", "dusk", "night", "underground"],
    "weather": ["clear", "mist", "rain", "snow"],
    "water": ["none", "stream", "river", "pond"],
    "crossing": ["ford", "bridge", "broken bridge"],
    "road": ["none", "path", "road"],
    "growth": ["bare", "some", "thick"],
    "cliffs": ["none", "some", "high"],
    "centre": list(CENTRES),
    "hazard": ["none", *HAZARDS],
    "lights": ["none", "few", "many"],
}


def dice(rng: random.Random, place: str | None = None, **given) -> dict:
    """A plan by chance, from what is usual for the place."""
    place = place or rng.choice(WINDOW)
    place = rng.choice(KINDS.get(place, [place]))
    usual = PLACES[place]["usual"]
    roll = lambda key: rng.choices(list(usual[key]), usual[key].values())[0]
    kinds, count = {}, rng.randint(*usual["building_count"])
    for _ in range(count if usual["buildings"] else 0):
        kind = roll("buildings")
        kinds[kind] = kinds.get(kind, 0) + 1
    plan = {"name": PLACES[place]["label"], "description": f"{PLACES[place]['about'][0].upper()}{PLACES[place]['about'][1:]}.", "place": place,
            "size": rng.choice(("small", "medium", "medium", "large")), "space": rng.choice(CHOICES["space"]),
            **{key: roll(key) for key in ("time", "weather", "water", "road", "growth", "cliffs", "centre")},
            "crossing": rng.choice(CHOICES["crossing"]), "hazard": roll("hazard") if "hazard" in usual else "none",
            "buildings": [{"kind": kind, "count": n, "ruined": rng.random() < PLACES[place].get("ruined", .02 if PLACES[place].get("settlement") else .25)} for kind, n in kinds.items()],
            "clutter": rng.sample(usual["clutter"], min(2, len(usual["clutter"])))}
    plan["lights"] = "many" if plan["time"] in ("night", "underground") else rng.choice(("none", "few"))
    return {**plan, **given}


def grammar() -> str:
    """The only answers the model can give: the form itself, with its closed lists."""
    either = lambda names: " | ".join(json.dumps(json.dumps(name)) for name in names)
    rows = [f'{key} ::= {either(values)}' for key, values in CHOICES.items()]
    fields = " \",\" ".join(f'"\\"{key}\\":" {key}' for key in CHOICES)
    return "\n".join([
        'root ::= "{" "\\"name\\":" text "," "\\"description\\":" long "," ' + fields + ' "," "\\"buildings\\":[" (building ("," building){0,3})? "]" "," "\\"clutter\\":[" (theme ("," theme){0,2})? "]" "}"',
        'text ::= "\\"" [A-Z] [A-Za-z\' -]{2,38} "\\""',
        'long ::= "\\"" [A-Z] [A-Za-z0-9,.;\' -]{20,400} "\\""',
        *rows,
        'building ::= "{\\"kind\\":" room ",\\"count\\":" [1-9] ",\\"ruined\\":" ("true" | "false") "}"',
        f"room ::= {either(ROOMS)}", f"theme ::= {either(CLUTTER)}"])


SYSTEM = """You plan battle maps for a tabletop game in a Chinese cultivation world. You are given a wish in plain words. Fill in the form for the place it describes. A program then builds the map; you only choose.
Rules: Take everything the wish names. What it does not name, choose so that it suits the place; "none" is a good answer. Never add a bridge without a river or stream.
name: a short evocative name for the place. description: one short plain sentence on what one sees there, no people, no story.
place, the kind that comes closest: {places}
size: small is a duel, medium a usual fight, large many fighters. space: open, mixed or tight.
time: underground only for caves and tombs. weather: snow when the place lies under snow or it is winter, rain for storms, mist for fog; clear in caves and tombs.
water: a stream is shallow, a river is deep; a canal is a river. crossing: how the way crosses it.
road: a trodden path or a paved road. growth: trees and plants. cliffs: crags of rock.
centre, the one thing in the middle, none on a ship: {centres}
hazard, dangerous ground, only when the wish asks for it: {hazards}
lights: lanterns and torches; few or many at night and underground, unless the wish wants it dark.
buildings, up to four kinds with a count and whether they lie in ruins: {rooms}
clutter, up to three little scenes: {clutter}
Answer with the form as JSON."""


def question() -> str:
    lines = lambda rows: ", ".join(f"{name} ({row['say']})" if row["say"] else name for name, row in rows.items())
    return SYSTEM.format(places=lines({name: PLACES[name] for name in CHOICES["place"]}), centres=lines(CENTRES), hazards=lines(HAZARDS), rooms=lines(ROOMS), clutter=lines(CLUTTER))


FORM = question() + """

Every field is there, in this order. These take one of their own words and no other:
""" + "\n".join(f"{key}: {' | '.join(words)}" for key, words in CHOICES.items()) + """
An answer, all in one line, looks like this:
{"name": "The Salt Stair", "description": "Wet stone steps go down to a pier, with nets on poles and a shut warehouse.", "place": "market_street", "size": "medium", "space": "mixed", "time": "day", "weather": "clear", "water": "none", "crossing": "ford", "road": "path", "growth": "bare", "cliffs": "some", "centre": "none", "hazard": "none", "lights": "few", "buildings": [{"kind": "store", "count": 1, "ruined": false}], "clutter": ["wares", "harbour"]}"""


def ask(words: str, model: dict) -> dict:
    """The plan for a wish. Where the model has a word of its own, the dice decide when the map is made."""
    from story import models
    from ..busy import busy
    with busy():
        text = models.ask(model, FORM, [words], heat=.6, shape=grammar())
    said = json.loads(text[text.index("{"):text.rindex("}") + 1])  # some models put words or a code block around it
    return {**{key: value for key, value in said.items() if key not in CHOICES or value in CHOICES[key]},
            "buildings": [{"count": 1, "ruined": False, **row} for row in said.get("buildings", []) if row["kind"] in ROOMS], "clutter": [theme for theme in said.get("clutter", []) if theme in CLUTTER]}
