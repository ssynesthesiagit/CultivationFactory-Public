"""The living keepers and the dead files of the desert courts."""
import re

from creatures.beast import DESERT
from . import mortal, powers
from .world import plain

WANTS = {
    "knot_keeper": "Two guards stand at the end of a knotted cord. Their keeper wants six coppers for each living foot that crosses the cord and will trade passage for news of a runaway.",
    "saddle_keeper": "A rider on a bone horse has two dead guards at heel. The rider wants a guide to the nearest well and will pay for water in silver.",
    "last_disciple": "Two dead guards carry a child's empty litter. Their master wants the name of the grave robber and will let anyone who helps search walk beside the litter.",
}
DISTANT = {
    "burial_heap": "A family runs past with a pot still boiling. Beyond them a mound of bodies climbs over a wall on hundreds of hands.",
    "redcoat_column": "Bells sound down the road. People leave their carts and run. A mile away a red line of spear points rises through the dust.",
}


def called(scene, words):
    words = plain(words).replace("_", " ").removesuffix("s")
    if scene.land["key"] == "desert":
        return next((key for key, row in DESERT.items() if words == row["name"].lower()), None)
    if scene.leads and words in ("dead", "idle dead", "dead bearer", "fresh corpse", "corpse"):
        return scene.leads["data"]["errand"]["is"].get("dead")


def role(scene, about):
    """Which of them somebody is whom the storyteller has just described: "Loose cultivator. Knot keeper with two dead men, in a torn coat"."""
    if scene.land["key"] == "desert":
        parts = [plain(part) for part in re.split(r"[.,;]", about)]
        return next((key for key, row in DESERT.items() if any(re.match(rf"{row['name'].lower()}\b", part) for part in parts)), None)


def raise_one(world, court, key, place, name="", about="", **more):
    row = DESERT[key]
    house = court.get("title") if court["key"] != "desert" else court["sect"]
    data = {"is": key, "level": row["level"], "dao": "Way of Death", **more}
    if court["key"] != "desert":
        data["file"] = house
        about = about or f"One of the dead of {house}. It follows the last order it heard to the letter."
    elif key in WANTS:
        data.update(sect=court["house"], wants=WANTS[key])
        about = about or f"A living {row['name'].lower()} of the {house}. {WANTS[key]}"
    else:
        data["file"] = house
        about = about or f"A {row['name'].lower()} of the {house}. Silent, under orders to keep the road clear of the living."
    if not name:
        taken = [r["name"] for r in world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")]
        name = mortal.called(mortal.region(court["key"]), mortal.chance, mortal.chance.choice("fm"), taken)["name"]
        if key not in WANTS:
            name = f"{row['name']} {name}"
    return world.thing(world.add("person", name, about, place=place, region=court["key"], data=data))


def court(scene, others=False):
    """Whose dead these are: the court of the town, or any. ``others``: none that the character serves, whose dead let them pass."""
    if scene.land["key"] != "desert":
        return scene.land | {"title": scene.leads["data"]["errand"]["title"]}
    courts = {town: each for town, each in powers.hosts("desert").items() if not others or each["house"] != scene.actor["data"].get("house")}
    return courts.get(powers._here(scene)) or mortal.chance.choice(list(courts.values()))


def meets(scene, low, high, cover=False):
    key = mortal.chance.choice([k for k, row in DESERT.items() if low <= row["level"] <= high])
    world, place = scene.world, scene.place["id"]
    foe = raise_one(world, court(scene, True), key, place)
    world.learns(scene.ids, foe["id"])
    if key in DISTANT:
        world.happened(DISTANT[key], place=place, region="desert", reach="region", about=[foe["id"]])
    if not cover:
        scene.party["data"]["threat"] = {"who": foe["id"], "with": [], "wants": WANTS.get(key, "It lets anyone who leaves the road go.")}
    how = "They have yet to see you." if cover else "Give them time to bargain, follow or turn away." if key in WANTS else "There is still time to leave the road."
    return f"{DISTANT.get(key, '')} {foe['name']}, {foe['about']} {how} Stop before anyone strikes."
