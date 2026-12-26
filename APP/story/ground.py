"""The ground that a fight is fought on: every place has a battle map of its own.

The first time it comes to blows somewhere, the model reads what the story says of that place and fills in the short form that a map is made
from (combat/land). The place keeps it, so it looks the same whenever somebody fights there again, but for the hour and the weather.
"""
from __future__ import annotations

import json

from combat.busy import busy
from combat.land import build
from combat.land.plan import CHOICES, PLACES, grammar, question

from . import beasts, days, models
from .world import DAY, HOUR

FORM = question() + """

Every field is there, in this order. These take one of their own words and no other:
""" + "\n".join(f"{key}: {' | '.join(words)}" for key, words in CHOICES.items()) + """
An answer, all in one line, looks like this:
{"name": "The Salt Stair", "description": "Wet stone steps go down to a pier, with nets on poles and a shut warehouse.", "place": "market_street", "size": "medium", "space": "mixed", "time": "day", "weather": "clear", "water": "none", "crossing": "ford", "road": "path", "growth": "bare", "cliffs": "some", "centre": "none", "hazard": "none", "lights": "few", "buildings": [{"kind": "store", "count": 1, "ruined": false}], "clutter": ["wares", "harbour"]}"""


def laid(place: dict, people: list[dict], model: dict) -> dict:
    """What the form says of this place, for a fight between these. Where the model has a word of its own, the dice decide when the map is made.
    The place keeps its form for good, so a map is made of it here: one that no map comes out of ends in an error, and is asked for again."""
    swim = [one["data"]["beast"]["animal"] for one in people if "beast" in one["data"] and beasts.swims(one["data"]["beast"]["animal"])]
    wet = "".join(f" One of them is {beasts.kinds()[each]['kind']}, which never leaves the water, so there {'is deep sea on all sides, with a few small islands to stand on' if beasts.vast(each) else 'has to be a river'}." for each in swim)
    with busy():
        text = models.ask(model, FORM, [f"{place['name']}. {place['about']}\nA fight of {len(people)}.{wet}"], heat=.6, shape=grammar())
    said = json.loads(text[text.index("{"):text.rindex("}") + 1])  # some models put words or a code block around it
    form = {"place": said["place"], **{key: value for key, value in said.items() if key not in CHOICES or value in CHOICES[key]}, "name": place["name"]}
    build(form, place["id"])
    return {"ground": form}


def now(place: dict, land: dict, at: int) -> dict:
    """The form for this hour of this day, and the number that decides what the form leaves open."""
    form, hour = place["data"]["ground"], at % DAY // HOUR
    time = "night" if hour < 5 or hour > 20 else "dawn" if hour < 7 else "day" if hour < 18 else "dusk"
    kind = PLACES[form["place"]]
    inside = kind.get("indoors") or kind.get("dark")
    return {"seed": place["id"], "plan": {**form, "time": time, "weather": "clear" if inside else days.season(land, at)["weather"]} | ({"lights": "many"} if time == "night" else {})}
