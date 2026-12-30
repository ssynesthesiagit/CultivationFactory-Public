"""What travellers take for granted, wherever they happen to be."""
from functools import lru_cache
from random import Random
import re

from . import houses, mind, mortal, sagas, tongues, walkers


@lru_cache(None)
def _groups(land, kind):
    file = mortal.REGIONS / f"{land}_{kind}.md"
    return {group: (set(lines[0].partition(": ")[2].lower().split(", ")) if lines else set(),
                    [row.split(" | ") for row in rows])
            for group, lines, rows in houses.blocks(file.read_text() if file.exists() else "")}


def _human(person):
    return person["kind"] == "person" and not {"beast", "spirit", "animal", "file"} & person["data"].keys()


@lru_cache(None)
def _homes():
    """A traveller's current region changes on the road. Their first town stays on their page."""
    return {(name, who + "."): place.partition(",")[0] for tale in sagas.book().values()
            for name, (who, place, *_) in tale["people"].items()}


def _home(person):
    if person["data"].get("walker"):
        return walkers.every()[person["name"]]["way"][0][0].partition(",")[0]
    return _homes().get((person["name"], person["about"]), person["region"])


def voice(scene, person):
    if not _human(person) or not (groups := _groups(_home(person), "views")):
        return ""
    dice = Random(f"{scene.world.seed} {person['name']}")
    group = "doubt"
    if dice.randrange(10):
        words = set(re.findall(r"\w+", person["about"].lower()))
        default = "cultivators" if mind.level(person) else "everybody"
        group = next((name for name, (who, _) in groups.items() if who & words), default)
    view, shows = dice.choice(groups[group][1])
    return f" Takes for granted: {view} It shows: {shows}"


def manners(scene, people):
    """One custom for a place and a part of the day. The speaker knows what it means even when the hero misses it."""
    land = scene.land
    groups = _groups(land["key"], "manners")
    court = bool(land["register"])
    seed = f"{scene.world.seed} {scene.party['id']} {scene.place['id']} {scene.world.now // 240} manners"
    dice = Random(seed)
    if not groups or dice.random() >= (2 / 3 if court else 1 / 4):
        return ""
    choices = []
    for person in people:
        if not _human(person):
            continue
        words = set(re.findall(r"\w+", person["about"].lower()))
        rank = not court or mind.level(person) or {"sect", "circle", "family"} & person["data"].keys()
        fits = [rows for who, rows in groups.values() if (who & words if who else rank)]
        if fits:
            choices.append((person["name"], fits))
    if not choices:
        return ""
    name, fits = dice.choice(choices)
    draw = Random(f"{seed} {name}")
    surface, meaning, reply = draw.choice(draw.choice(fits))
    reads = tongues.known(scene.actor).get(tongues.COURT, 0) >= tongues.STEPS[2] if court else scene.actor["data"]["region"] == land["key"]
    notice = "In the hero's own head, give the sense in a few words." if reads else "Show only the surface. Never hint at more."
    return (f"Secret: Adapt this to {name} here. Play the surface once, lively and complete: {surface} "
            f"Intent: {meaning} Act on the answer: {reply} {notice} Only a friend asked afterwards may explain.")
