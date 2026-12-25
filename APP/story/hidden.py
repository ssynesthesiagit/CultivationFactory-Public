"""The places that are on no map: a hall behind a wayside shrine, a second sky under a lake, the grave of somebody who has left something for whoever comes that far.

Nobody speaks of them, and nobody can set out for one. Somebody stumbles on one, on the long way from one town to another (crossing.py) or, once
in a great while, around the corner from where they are (pace.py). Which of them it is has nothing to do with who finds it, so most are far beyond
whoever does. What one sees at the mouth says as much, and nothing else does. From then on it lies in this world, for whoever knows of it, and is
gone into like a far place (roads.py), until somebody comes through it. The places are in ``regions/*_hidden.md``.
"""
from __future__ import annotations

from . import atlas, mortal, roads, standing
from .world import DAY, HOUR, clock_label, listed

ROAD, CORNER = 1 / 300, 1 / 80  # how often there is one on a day of travelling, and how often a new matter is one
MOUTH = """{name} has come upon something that is on no map and that nobody has ever spoken of: {title}. Whoever wants to go in has to go {by}, and {name} has not done so: they stand outside, before the first step of it, and see through the opening what there is to see. {about} Before it sits {who}. They found it two days ago, have not dared to go in alone, and tell what they have seen go in and come out since then. \
What can be seen here is the only warning that anybody gets: leave nothing of it out, and make it neither milder nor worse. 150 words at most, in three paragraphs. Stop with {name}, who is "you", still outside, before they have said or done anything about it."""
CROSSES = """({who} {goes} from {leaves} towards {to}, {by}. {how} After {days} it is {when}, and it is still far. Tell the way so far in two sentences, with one thing from it close up: {sight}. Then this: {mouth})"""
SAT = "{looks} Found {title} before anybody else, and has sat before it since then"


def falls(chance: float) -> bool:
    return mortal.chance.random() < chance


def _new(scene) -> dict | None:
    """One of this land that nobody in this world has found yet, and who sits before it."""
    found = scene.world.setting("found", {})
    left = [one for title, one in atlas.read(scene.land["key"], "hidden").items() if title not in found]
    return {**mortal.chance.choice(left), "who": mortal.chance.choice(scene.strangers()).rpartition(", ")[0]} if left else None  # what they want is to go in


def _mouth(scene, one: dict) -> str:
    return MOUTH.format(**one, name=scene.actor["name"])


def lies(scene, one: dict, at: list, near: bool = False) -> None:
    """It is in the world from now on, on this spot of the map, or right beside where they are."""
    world, land, (name, looks) = scene.world, scene.land["key"], one["who"].split(", ", 1)
    place = roads.there(world, land, one)["id"]
    if near:
        world.change(place, place=world.town(scene.place["id"]))
    waits = world.add("person", name, SAT.format(looks=f"{looks.rstrip('.')}.", title=one["title"]), place=place, region=land, data={"level": standing.levels(scene, 1)[0]})
    world.set("found", world.setting("found", {}) | {one["title"]: {"at": at, "waits": waits}})


def corner(scene) -> tuple[str, dict, dict] | None:
    """Once in a great while the next matter is one of them: the text for the game master, the place, and what the world has to keep of it (pace._matter)."""
    if standing.of(scene) and falls(CORNER) and (one := _new(scene)):
        return _mouth(scene, one), {"name": one["title"], "about": ""}, {"hidden": one}
    return None


def crosses(scene, marks: list[dict], town: dict, leaves: str, foot: bool) -> str:
    """Somebody on the way to a town may never get there: one of them lies in between. Returns what the game master is told, if so."""
    told, world = atlas.told(scene, town), scene.world
    if not falls(1 - (1 - ROAD) ** told["walk" if foot or told["poor"] else "days"]) or not (one := _new(scene)):
        return ""
    part, who = mortal.chance.uniform(.2, .8), listed(scene.living)
    at = [round(here + part * (there - here), 1) for here, there in zip(atlas.spot(scene), town["at"])]
    far, by, how = atlas.sets_out(scene, marks, {"at": at, "by": town["by"]}, foot)
    scene.passes((world.now // DAY + far) * DAY + mortal.chance.choice((9, 14, 18)) * HOUR)
    lies(scene, one, at)
    world.happened(f"{who} left for {town['title']}.", place=scene.place["id"], region=scene.land["key"], reach="town", about=scene.ids, at=world.now - far * DAY)
    scene.on_go(marks, one["title"])
    return CROSSES.format(who=who, goes="travel" if len(scene.living) > 1 else "travels", leaves=leaves, to=town["title"], by=by, how=how, days=atlas.label(far), when=clock_label(world.now),
                          sight=mortal.chance.choice(scene.land["wayside"]).rstrip("."), mouth=_mouth(scene, one))
