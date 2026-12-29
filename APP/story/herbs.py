"""Plants that hold qi, and whoever goes out for them.

The land's file (regions/*_plants.md, read in atlas.py) says near which town each of them grows, what it does, and what somebody has to do
with their two hands before it lets itself be taken. Whoever has come far enough hears of it. The way there takes its days, the plant takes
half a day and a roll, and that one is gone until it has grown again. Whoever eats it has what it gives, and whoever keeps the counter of a
house pays for it: half of what it is worth, or all of it in the week in which the house is out of it.
"""
from __future__ import annotations

import random

from . import atlas, days, great, mortal, roads, scars, standing, treasures
from .world import DAY, HOUR, clock_label

BEYOND = 2  # levels: so far above their own somebody hears of one
TAKES = 6  # hours
SKILLS = ("Nature", "Survival", "Medicine", "Stealth")
WORTH = 20  # GT for each of its levels
SITS = 50  # attainment for each of its levels: a pill, and no dregs
GIFTS = {"sits": "Whoever eats it is {much} attainment further.", "mends": "Whoever eats it has the worst of what has stayed in their body a grade lighter.", "closes": "Whoever eats it has all their wounds closed."}

KNOWN = "PLANTS that hold qi, of which {name} has heard, each with the time it takes to get there: {all}. Nobody comes across one on the way or is given one. Whoever wants to take one says so, and then the game takes them there."
GOES = "({name} has gone out for {plant}. {how}It grows here: {about} What it does, and what it takes: {takes} With that, {hours} hours have gone by, and it is {when}. {came})"
GOT = "It has worked, and {name} has {plant} in their hands. Tell how they did it, step by step, with what stood against it, and what it looks like up close. They have not eaten any of it."
LOST = "It has gone wrong at one of these steps. Tell which, and what became of it and of {name}, who is no worse for it by tomorrow. Nothing is left here to take until it has grown again."
EATS = "({name} has eaten {plant}, and none of it is left. {text} {did} It is {when}. Write what it tastes of, how it goes down and what it does in the body, and who sees that. It does this and no more.)"


def every(scene) -> dict[str, dict]:
    """Those that grow now and that this character has heard of or stands before, each by its ground."""
    gone, now, most = scene.world.setting("plants", {}), scene.world.now // DAY, scene.actor["body"]["level"] + BEYOND
    return {title: one for title, one in atlas.plants(scene.land["key"]).items() if (one["level"] <= most or title == scene.place["name"]) and gone.get(title, 0) <= now}


def ways(scene) -> dict[str, dict]:
    """Every one that they can set out for."""
    return {} if not standing.of(scene) or great.busy(scene) or scene.leads or scene.stays else every(scene)


def _asks(one: dict, who: dict) -> dict:
    return {"skill": max(SKILLS, key=lambda each: mortal.able(who, each)[2]), "dc": 10 + (one["level"] + 1) // 2, "hours": TAKES}


def gather(scene, marks: list[dict], chosen: str) -> tuple[dict | None, str]:
    """They go to where it grows, if they are not there, and do what it takes."""
    title, foot = atlas.how(chosen)
    who, world, one, how = scene.actor, scene.world, ways(scene)[title], ""
    asked = _asks(one, who)
    if atlas.away(scene, one):
        far, by, went = atlas.sets_out(scene, marks, one, foot)
        scene.passes(world.now + far * DAY)
        how = f"It is {atlas.label(far)} away, near {one['town']}, {by}. {went} "
    scene.on_go(marks, title, one["about"])
    world.set("clock", world.now + TAKES * HOUR)
    roll = mortal.staked(mortal.check(who, asked["skill"], asked["dc"]), f"to take {one['plant']}")
    world.set("plants", world.setting("plants", {}) | {title: world.now // DAY + days.SEASON})
    if roll["passed"]:
        scene.hand(marks, world.thing(treasures.lay(world, lot(one), scene.place["id"], scene.land["key"])), who)
    else:
        marks.append({"type": "gone", "text": f"{one['plant']} is spoiled, and grows again in {atlas.label(days.SEASON)}"})
    return roll, GOES.format(name=who["name"], plant=one["plant"], how=how, about=one["about"], takes=one["takes"], hours=TAKES, when=clock_label(world.now), came=(GOT if roll["passed"] else LOST).format(name=who["name"], plant=one["plant"]))


def lot(one: dict) -> dict:
    """The plant itself, as somebody carries it."""
    return treasures.made({"kind": "lot", "name": one["plant"], "text": f"{one['gives']} {GIFTS[one['gift']].format(much=SITS * one['level'])}", "value_gt": WORTH * one["level"], "core": False, "plant": one["title"], "gift": one["gift"], "level": one["level"]})


def mine(scene) -> dict[str, dict]:
    """What they carry that can be eaten."""
    return {item["name"]: item for item in treasures.among(scene.items(scene.actor["id"])) if "gift" in item["data"]["treasure"]}


def eat(scene, marks: list[dict], name: str) -> str:
    one, item = scene.actor, mine(scene)[name]
    has, old = item["data"]["treasure"], [mark for mark in one["data"].get("marks", []) if mark["kind"] != "scar"]
    scene.world.change(item["id"], "Eaten", state="gone")
    scene.on_time(marks, "1 hour")
    marks.append({"type": "gone", "text": f"{name}: eaten"})
    if has["gift"] == "sits":
        came = standing.gain(one, SITS * has["level"])
    elif has["gift"] == "mends":
        came = scars.eases(one, max(old, key=lambda mark: mark["weight"])) if old else []
    else:
        came = [{"type": "rest", "text": "Every wound has closed"}] if one["data"].get("hurt") else []
        mortal.heal(one, one["body"]["hp"])
    marks += came
    return EATS.format(name=one["name"], plant=name, text=has["text"], did=f"What it has done: {came[-1]['text']}." if came else "There was nothing in this body for it to do.", when=clock_label(scene.world.now))


def wanted(scene) -> dict | None:
    """The one that the house is out of this week."""
    some = [one for one in atlas.plants(scene.land["key"]).values() if one["level"] <= scene.actor["body"]["level"] + BEYOND]
    return random.Random(f"{scene.world.reign} {scene.land['house']} {scene.world.now // DAY // 7}").choice(some)


def _near(scene, plants: dict) -> list[dict]:
    here = atlas.spot(scene) if plants else None
    return sorted(plants.values(), key=lambda one: atlas.way(scene.land["key"], one["at"], here))


def meant(scene, words: str) -> dict[str, tuple[str, str, str]]:
    """What the player's own words may be after (standing.meant)."""
    walks = lambda title: atlas.walks(words, scene.land["key"]) * (title != scene.place["name"])
    return {one["title"] + walks(one["title"]): ("gather", one["plant"], f"to take {one['plant']}, {atlas.long(atlas.away(scene, one), scene.land["key"])}")
            for at, one in enumerate(_near(scene, ways(scene))) if at < 4 or roads.called(one["plant"], words)} | {
        name: ("eat", f"{name} eat swallow chew", item["data"]["treasure"]["text"]) for name, item in mine(scene).items()}


def page(scene) -> str:
    """For the game master."""
    near = _near(scene, ways(scene))[:4]
    return KNOWN.format(name=scene.actor["name"], all="; ".join(f"{one['plant']}, near {one['town']} ({atlas.long(atlas.away(scene, one), scene.land["key"])})" for one in near)) if near else ""


def view(scene) -> list[dict]:
    """For the map, beside the far places (roads.view)."""
    return [{key: one[key] for key in ("title", "about", "by", "at", "level")} | atlas.told(scene, one) | {"plant": {"name": one["plant"], "town": one["town"], "takes": one["takes"], "text": lot(one)["about"]} | _asks(one, scene.actor)} for one in _near(scene, every(scene))[:12]]
