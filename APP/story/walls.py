"""The walled cities: each belongs to a god, has a law and a toll at its gate, and bars the gate at an hour of its own.

What a gate is like is the last line of a city in ``regions/*_cities.md``: the hour, the toll in copper, the god, the law, and what the night is like
outside. A few cities live by night, and theirs is barred by day. Whoever comes too late stands before it, in a place outside the city (atlas.before), among
others who came too late and with whatever walks there after dark. They wait for the light, or they find another way in, which takes a roll and breaks the law
(gm.Scene.on_go). Whoever has been there before, or has a map of the land, knows the hour and comes in time.
"""
from __future__ import annotations

from . import atlas, mortal
from .world import DAY, HOUR, clock_label, listed

LIGHT, DUSK = 5, 18  # when a gate opens again that was barred in the evening, and one that was barred in the morning
COMES = (9, 11, 14, 17, 18, 20)  # the hours at which people come to a city with a gate
GROUND = "The trodden ground under the wall, outside the barred gate: dead fires, tethered beasts, and whoever else has come too late."
WALL = "THE WALL OF {title}. The city belongs to a god: {god}. The law at the gate binds everybody inside as well: {law} {hours} After dark, outside the wall: {night} Whoever breaks the law answers for it to the city, and everybody there knows of somebody who has."
SHUT = "THE GATE OF {title} IS BARRED, and {name} is outside the wall. It opens at {opens} and for nobody sooner. The city belongs to a god: {god}. The law at the gate: {law} What walks out here after dark: {night} Everybody who waits here is afraid of it. {name} can wait for {opens}, or try another way in, over the wall, through a drain or past a guard who can be bought: that breaks the law, and only a roll gets them through. Record GO | {title} if it does."
OPEN = "THE GATE OF {title} is open, and {name} is still outside the wall. The city belongs to a god: {god}. The law at the gate: {law} The toll is {toll}. Record GO | {title} when they go in."
LATE = "They come too late. The gate of {title} is barred until {opens}, and nobody opens it for them. Show the wall, the gate and the god whose city it is, {god}; who else is stuck out here; and the first sign of what everybody out here is afraid of: {night} Stop there, with {name} outside. Of the town itself nothing can be seen yet."
ENTERS = "The gate of {title} stands open, and the toll is {toll}.{broke} The city belongs to a god, {god}, and has a law at the gate: {law} Somebody says it aloud there, and {name} sees what becomes of a person who has not kept it."
BROKE = " {who} cannot pay it and must carry stones to the wall for an hour first."
WAITED = """{who} waited for {opens} on the ground before the gate of {title}. {came} It is {when}. Write the wait first, in three or four sentences.{night} {then}"""
NIGHT = " This walks there: {night}"
QUIET, STRUCK, DAYLONG = "They saw it in time, kept still, and it went by.", "It found them before they saw it.", "They had what shade there is under a wall, and the company of flies."
THEN = "Then the gate. {enters} Then what lies behind it: {looks}"
NEW = "{name} has never been here: show by these what kind of town it is, and say in plain words what they are. {spots}"
AGAIN = "{name} has been here before: show what is still the same and one thing that has changed."


def gate(town: dict) -> dict:
    """What the last line of a city says, and the same in words. Not every town has a wall."""
    if not town.get("gate"):
        return {}
    hour, toll, god, law, night = town["gate"].split(" | ")
    barred, cost = -1 if hour == "-" else int(hour), mortal.coins(int(toll)) if int(toll) else "nothing"
    opens = "dusk" if 0 <= barred < 12 else "first light"
    return {"title": town["title"], "hour": barred, "cost": int(toll), "toll": cost, "god": god, "law": law, "night": night, "opens": opens,
            "hours": "The gate is never barred." if barred < 0 else f"The gate is barred from the hour of {barred} until {opens}.", "hard": 10 + town["level"] // 2, "harm": f"{1 + town['level'] // 5}d6"}


def shut(this: dict, now: int) -> bool:
    hour, barred = now % DAY // HOUR, this.get("hour", -1)
    return barred <= hour < DUSK if 0 <= barred < 12 else barred >= 0 and (hour >= barred or hour < LIGHT)


def barred(scene) -> dict:
    """The gate that they stand before, if it is shut."""
    this = gate(atlas.before(scene))
    return this if shut(this, scene.world.now) else {}


def opens(this: dict, now: int) -> int:
    """The time when it is open again."""
    return now + ((LIGHT if this["opens"] == "first light" else DUSK) * HOUR - now) % DAY


def knows(scene, town: dict) -> bool:
    """Whether they know what is usual at a city's gate: from having been there, from standing before it, or from a map."""
    return town["title"] in (*scene.actor["data"].get("been", []), atlas.before(scene).get("title")) or scene.land["key"] in atlas.maps(scene)


def hours(scene, town: dict) -> list[int]:
    """The hours at which they may come to a town, on the day they get there."""
    this = gate(town)
    return [hour for hour in COMES if not (knows(scene, town) and shut(this, hour * HOUR))] if this else [9, 14, 18]


def eyes(scene, town: dict) -> str:
    """How they see a town: for the first time, or again."""
    been, name = town["title"] in scene.actor["data"].get("been", []), scene.actor["name"]
    return AGAIN.format(name=name) if been or not town.get("lines") else NEW.format(name=name, spots=" ".join(town["lines"]))


def late(scene, marks: list[dict], this: dict) -> str:
    """They have come to a barred gate, and stay on the ground before it."""
    name, region = atlas.OUTSIDE + this["title"], scene.land["key"]
    if not scene.world.things("kind='place' AND region=? AND name=?", region, name):
        scene.world.add("place", name, GROUND, region=region)
    scene.on_go(marks, name)
    scene.party["data"].pop("past", None)
    return LATE.format(name=scene.actor["name"], **this)


def enters(scene, town: dict) -> str:
    """The way through the gate, and the town behind it."""
    if not (this := gate(town)):
        return eyes(scene, town)
    broke = [one for one in scene.living if one["data"]["coin"] < this["cost"]]
    return ENTERS.format(name=scene.actor["name"], broke=BROKE.format(who=listed(broke)) if broke else "", **this) + " " + eyes(scene, town)


def pays(scene, marks: list[dict], this: dict) -> None:
    for one in scene.living if this.get("cost") else ():
        if one["data"]["coin"] >= this["cost"]:
            scene.on_coin(marks, one["name"], f"-{this['cost']} CC", f"for the toll at the gate of {this['title']}")


def lets(scene, marks: list[dict], town: str) -> bool:
    """Whether somebody gets from where they are to a place in this ``town``. Whoever stands before its barred gate does not, unless a roll has got them past it; and through the open one goes nobody without the toll."""
    this = gate(atlas.before(scene))
    if not this or this["title"] != town:
        return True
    if shut(this, scene.world.now):
        return scene.party["data"].get("past") == town or scene.actor["data"].get("webs", {}).pop("pass", False)
    pays(scene, marks, this)
    return True


def holds(scene, roll: dict) -> None:
    """A roll that holds before a barred gate gets them past it, in this passage or in a later one that tells how."""
    if roll["passed"] and (this := barred(scene)):
        scene.party["data"]["past"] = this["title"]


def _in(scene) -> str:
    """The gate and the town behind it, for whoever has waited."""
    town = atlas.before(scene)
    return THEN.format(enters=enters(scene, town), looks=town["about"])


def night(scene, marks: list[dict]) -> tuple[dict | None, str]:
    """Wait on the ground until the gate opens. By night something walks there, and whoever does not see it in time bleeds for it and has not slept."""
    this, world, one = barred(scene), scene.world, scene.actor
    until, day = opens(this, world.now), this["opens"] == "dusk"
    roll = None if day else mortal.check(one, max(("Perception", "Survival"), key=lambda skill: mortal.able(one, skill)[2]), this["hard"], "advantage" if scene.friend() else "")
    if day or roll["passed"]:
        scene.on_rest(marks, "long")
    if roll:
        mortal.staked(roll, f"to live through a night outside the wall of {this['title']}")
        if not roll["passed"]:
            roll["text"] += f". {scene.wound(one, this['harm'])}"
    world.set("clock", max(until, world.now))
    then = "" if scene.fell else _in(scene)
    text = WAITED.format(who=listed(scene.living), came=DAYLONG if day else QUIET if roll["passed"] else STRUCK, when=clock_label(world.now), night="" if day else NIGHT.format(**this), then=then, **{key: this[key] for key in ("opens", "title")})
    if not scene.fell:
        scene.on_go(marks, this["title"])
    return roll, text


def dawn(scene) -> dict:
    """The way on for whoever has spent the time before the gate with other things than waiting: it opens, and they go in without having slept."""
    this, now = barred(scene), scene.world.now
    return {"at": opens(this, now), "night": False, "place": {"name": this["title"], "about": ""}, "head": f"◇ At {this['opens']}, the gate of {this['title']}",
            "ask": f"That is over. The bar comes off the gate of {this['title']} at {this['opens']}. {_in(scene)} 120 to 180 words, in short paragraphs. Stop when {scene.actor['name']}, who is \"you\", stands inside."}


def page(scene) -> str:
    """What the game master always has before them of the wall they are behind, or before."""
    if scene.city.get("title") in scene.world.setting("ruins", []):
        return ""
    if this := gate(atlas.before(scene)):
        return (SHUT if shut(this, scene.world.now) else OPEN).format(name=scene.actor["name"], **this)
    home = {"title": scene.land["map"]["town"], "level": 1, "gate": scene.land["map"].get("gate")}
    return WALL.format(**this) if (this := gate(atlas.here(scene) or (not atlas.where(scene) and home) or {})) else ""


def told(scene, town: dict) -> str:
    """For the map: what somebody knows of a city's gate."""
    this = gate(town)
    return "" if not this else f"It belongs to a god: {this['god']}. {this['hours']} The toll is {this['toll']}. The law at the gate: {this['law']}" if knows(scene, town) else "It has a wall, and you do not know when its gate is barred."


def view(scene) -> dict:
    """For the page: what it means to be outside a wall, and to wait there."""
    if not (this := gate(atlas.before(scene))):
        return {}
    outside = f"You are outside the wall of {this['title']}. "
    if not shut(this, scene.world.now):
        return {"shut": False, "text": f"{outside}The gate is open."}
    return {"shut": True, "text": f"{outside}The gate opens at {this['opens']}." + ("" if this["opens"] == "dusk" else f" Whoever waits for it sleeps on the ground and rolls Perception or Survival against {this['hard']}. What walks here at night costs {this['harm']} hit points and the night's rest.")}
