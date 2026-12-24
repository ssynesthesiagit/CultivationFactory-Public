"""The ground that a fight is fought on: every place has a battle map of its own.

The first time it comes to blows somewhere, the model reads what the story says of that place and fills in the short form that a map is made
from (combat/land). The place keeps it, so it looks the same whenever somebody fights there again, but for the hour and the weather.
"""
from __future__ import annotations

from combat.land.plan import PLACES, ask

from . import days
from .world import DAY, HOUR


def laid(place: dict, many: int) -> dict:
    """What the form says of this place, for a fight of so many."""
    return {"ground": {**ask(f"{place['name']}. {place['about']}\nA fight of {many}."), "name": place["name"]}}


def now(place: dict, land: dict, at: int) -> dict:
    """The form for this hour of this day, and the number that decides what the form leaves open."""
    form, hour = place["data"]["ground"], at % DAY // HOUR
    time = "night" if hour < 5 or hour > 20 else "dawn" if hour < 7 else "day" if hour < 18 else "dusk"
    kind = PLACES[form["place"]]
    inside = kind.get("indoors") or kind.get("dark")
    return {"seed": place["id"], "plan": {**form, "time": time, "weather": "clear" if inside else days.season(land, at)["weather"], "lights": "many" if time == "night" else form["lights"]}}
