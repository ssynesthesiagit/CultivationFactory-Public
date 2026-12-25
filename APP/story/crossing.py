"""The way from one land to another: days on the way, a fare, and a place where nobody knows whoever comes.

What somebody is at home stays there (gm.Scene.stands): a disciple's robe, a price on their head and what they owe wait until they come back.
What the way is like stands in ``regions/*.json`` under "crossings", and what people want of a stranger who has just come under "Ashore" in ``*_matters.md``.
"""
from __future__ import annotations

from . import great, mortal, pace
from .world import DAY, HOUR, clock_label, listed

ELSEWHERE = "THE OTHER LANDS: {ways}. Whoever wants to go says so, and then the game takes them there."
GOES = """({who} {goes} {leaves}, {by}: {days} days on the way. {fare} It is {when} when they arrive. Tell the passage first, in three or four sentences: {about} One thing from it close up: {sight} \
Then where they arrive: {place}. {looks} {eyes} {hand})"""
FIRST = """{name} has never been in {land}. Show it as somebody from {home} sees, hears and smells it for the first time, and say in plain words what each strange thing is, and what the people there mean by it. \
They hear at the first word that {name} comes from another land, and treat them so."""
AGAIN = "{name} has been here before: show what is still the same and one thing that has changed."


def every(scene) -> dict[str, dict]:
    return {way["title"]: {**way, "to": key} for key, way in scene.land["crossings"].items() if key in mortal.LANDS}


def _worth(way: dict) -> str:
    return f"{way['days']} days away, costs {mortal.coins(way['fare'])}, or work on the way"


def page(scene) -> str:
    return "" if scene.actor["data"].get("errand") or not (ways := every(scene)) else ELSEWHERE.format(ways="; ".join(f"{mortal.region(way['to'])['name']}, {_worth(way)}, {way['by']}" for way in ways.values()))


def meant(scene) -> dict:
    """What the player's own words can mean, for standing.meant."""
    return {title: ("cross", f"{mortal.region(way['to'])['name']} {mortal.region(way['to'])['native']} ship sail sea caravan sledge passage", _worth(way)) for title, way in every(scene).items()} if not great.busy(scene) else {}


def view(scene) -> list[dict]:
    """For the map."""
    return [{"title": title, "days": way["days"], "fare": mortal.coins(way["fare"]), "works": scene.actor["data"]["coin"] < way["fare"], "by": way["by"],
             **{key: mortal.region(way["to"])[key] for key in ("name", "hanzi", "line")}} for title, way in every(scene).items()]


def go(scene, marks: list[dict], title: str) -> str:
    """Take everybody in the party to another land. Returns what the game master is told."""
    world, one, way, leaves, broke = scene.world, scene.actor, every(scene)[title], scene.land, []
    land = scene.land = mortal.region(way["to"])
    scene.passes((world.now // DAY + way["days"]) * DAY + 9 * HOUR)
    for each in scene.living:
        data = each["data"]
        data.pop("stone", None)
        data["came"] = world.now
        if data["coin"] < way["fare"]:
            broke.append(each)
        else:
            scene.on_coin(marks, each["name"], f"-{way['fare']} CC", "for the passage")
    who, start = listed(scene.living), world.named(land["start"], "place")
    been = world.one("SELECT 1 FROM knows WHERE who=? AND thing=?", one["id"], start["id"])
    world.happened(f"{who} left for {land['name']}.", place=scene.place["id"], region=leaves["key"], reach="town", about=scene.ids, at=world.now - way["days"] * DAY)
    scene.party["region"], scene.party["data"]["ashore"] = land["key"], scene.lines[-1]["id"]
    scene.on_go(marks, start["name"])
    world.happened(f"{who} arrived from {leaves['name']}.", place=start["id"], region=land["key"], reach="town", about=scene.ids)
    if been:
        hand = pace.wakes(scene)
    else:
        new = mortal.chance.choice(scene.strangers()).rpartition(", ")[0]
        more = pace.drawn(world, land["key"], one["name"], new.partition(",")[0], "Ashore")
        pace.begins(scene, more)
        hand = pace.HAND.format(matter=more["text"], name=one["name"], record=f"{one['name']} has never seen them before: {new}")
    return GOES.format(who=who, goes="leave" if len(scene.living) > 1 else "leaves", leaves=leaves["name"], by=way["by"], days=way["days"], when=clock_label(world.now), about=way["about"], sight=mortal.chance.choice(way["sights"]),
                       fare=f"{listed(broke)} had no money for the fare and worked for it: {way['work']}" if broke else "The fare is paid.", place=start["name"], looks=start["about"],
                       eyes=(AGAIN if been else FIRST).format(name=one["name"], land=land["name"], home=mortal.region(one["data"]["region"])["name"]), hand=hand)
