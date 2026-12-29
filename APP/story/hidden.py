"""The places that are on no map: a hall behind a wayside shrine, a second sky under a lake, the grave of somebody who has left something for whoever comes that far.

Nobody speaks of them, and nobody can set out for one. Somebody stumbles on one, on the long way from one town to another (crossing.py) or, once
in a great while, around the corner from where they are (pace.py). Which of them it is has nothing to do with who finds it, so most are far beyond
whoever does. What one sees at the mouth says as much, and nothing else does. From then on it lies in this world, for whoever knows of it, and is
gone into like a far place (roads.py), until somebody comes through it. The places are in ``regions/*_hidden.md``, and one in three is a fold (folds.py).
"""
from __future__ import annotations

from . import folds, mortal, roads, standing

CORNER = 1 / 40
MOUTH = """{name} has come upon something that is on no map and that nobody has ever spoken of: {title}. Whoever wants to go in has to go {by}, and {name} has not done so: they stand outside, before the first step of it, and see through the opening what there is to see. {about} Before it sits {who}. They found it two days ago, have not dared to go in alone, and tell what they have seen go in and come out since then. \
Leave nothing out of what can be seen here, and make it neither milder nor worse. 120 to 180 words, in three paragraphs. Stop with {name}, who is "you", still outside, before they have said or done anything about it."""
SAT = "{looks} Found {title} before anybody else, and has sat before it since then"


def falls(chance: float) -> bool:
    return mortal.chance.random() < chance


def new(scene) -> dict:
    """One of this land that nobody has ever found, and who sits before it."""
    one = falls(folds.OFTEN) and folds.new(scene) or scene.world.fresh.take(scene.land["key"], "hidden")
    return {**one, "who": mortal.chance.choice(scene.strangers()).rpartition(", ")[0]}  # what they want is to go in


def mouth(scene, one: dict) -> str:
    return (folds.MOUTH if "entry" in one else MOUTH).format(**one, name=scene.actor["name"])


def lies(scene, one: dict, at: list, near: bool = False) -> None:
    """It is in the world from now on, on this spot of the map, or right beside where they are."""
    world, land, (name, looks) = scene.world, scene.land["key"], one["who"].split(", ", 1)
    place = roads.there(world, land, one)["id"]
    if near:
        world.change(place, place=world.town(scene.place["id"]))
    waits = world.add("person", name, SAT.format(looks=f"{looks.rstrip('.')}.", title=one["title"]), place=place, region=land, data={"level": standing.levels(scene, 1)[0]})
    world.set("found", world.setting("found", {}) | {one["title"]: {**one, "land": land, "at": at, "waits": waits}})


def corner(scene) -> tuple[str, dict, dict] | None:
    """Once in a great while the next matter is one of them: the text for the game master, the place, and what the world has to keep of it (pace._matter)."""
    if standing.of(scene) and falls(CORNER):
        one = new(scene)
        return mouth(scene, one), {"name": one["title"], "about": ""}, {"hidden": one}
    return None
