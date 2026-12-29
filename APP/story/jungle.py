"""Satavana. A walking song gives the turns. A host gives leave to take them."""
from __future__ import annotations

from . import atlas, lanes, mortal
from .world import DAY

BANKS = {"jambudvipa": "Thread Market", "empire": "Red Landing"}
SCAR = "The Ravening Scar"
WORK = """Which of these practices does the player actually do for an hour or more? Match the work, even if they never mention a Wheel. For gathering qi, sitting still, making plans or a momentary action, answer NONE."""
KNOT = """KNOT | guest's name | host's name | town of the hearth. Only when a host inside has called for that person by name and sent a guide with the knot. Never for asking, buying a song or travelling together."""
KIN = """KIN | pupil's name | town of the teacher | adopted or owed. Only when the people at this hearth have taken the pupil into their family or acknowledged a debt to them. A guest's knot earns neither."""
FED = """FED | name of the cook. Only after food from willing kitchens has actually gone down to the buried camp."""
THREAD = """At the red thread people offer honey and roots for salt and needles. An invitation comes through work. Carry Uli's patient till he can tell her where he lives and she may send for a witness at Milk Steps. Bring dry wood three evenings running and Mother Luni at Reed Bend may ask the neighbours to take you in. Haru at Seven Banks needs someone to answer two beats on the ferry plank and fetch a stranded drummer. Let the host decide. A knot names one guest and covers their load, one hearth and the way back. No companion, hunt, cutting or lesson goes with it. Another road needs a knot from another host."""
BACK = """(The guide finds no knot for this walk. Within the hour a row of neighbours has walked them gently back to where they started. One offers lunch. Tell what work needs doing at the thread. They have gone no farther.)"""
RAIN = "The water is up in the sleeping lofts. Follow the white cuts high on the trunks. Look down from a branch before stepping off it."
DRY = "The river has split round islands of red mud. The drum sounds twice from the wrong bank. Wait for the echo to die and follow the first beat."
PERILS = (
    "A field of young rice has swallowed a hoe up to the eye. Cross on poles laid on stone. Keep bare feet off the hungry soil.",
    "The guide at the fork is shaking under six blankets. Of sixty fevers the worst starts with a sweet taste. Boil the water and take the high path away from the flies.")
# Practice, what answers, and the first sign that it is time to stop.
WHEELS = {
    "Root": ("Stand fast in running water", "The pull at the ankles eases as the heels settle into stone.", "The water reaches your mouth and you still cannot lift a foot."),
    "Water": ("Dance in the shallows and mourn a loss", "The pulse goes out with the water and comes back full.", "You cannot swallow for weeping."),
    "Furnace": ("Cook a kill and work the bitterness out of it", "A little heat stays under the ribs long after the fire dies.", "The spoon has tooth marks in it."),
    "Heart": ("Carry a guest or nurse a sick beast", "You can count a second pulse all the way up to your shoulder.", "The next cry takes you away from the one in your care."),
    "Throat": ("Sing the terms of a promise or call a bank to work", "A beat runs round the ribs and the far bank answers.", "You sing over the reply and taste blood."),
    "Eye": ("Track a hunter or test an omen", "The fine hairs over your eyes rise before you see the trail.", "Every clump of leaves has a tiger waiting in it."),
    "Crown": ("Keep your name while listening to the whole forest", "A thousand trees take a breath together and you remember wanting tea.", "When asked your name you give the names of all the trees.")}
TEACHES = {"Underleaf": "Root", "Milk Steps": "Water", "High Pot": "Furnace", "Reed Bend": "Heart", "Seven Banks": "Throat", "Rattle Ridge": "Eye", "Ash Meadow": "Crown",
           "Lotus Reach": "Water", "Vanara-Kosha": "Eye"}


def guest(one):
    return one["data"]["region"] != "jungle" and one["data"]["sect"].partition("/")[0] != "jungle"


def barred(scene, title):
    return scene.party["region"] == "jungle" and any(guest(one) and title not in one["data"].get("cord", {}) and title != one["data"].get("bank") for one in scene.living)


def knot(scene, marks, who, host, title):
    if (one := scene._who(who)) and title in lanes.every("jungle") and host:
        cord = one["data"].setdefault("cord", {})
        if host not in cord.values():
            cord[title] = host
            marks.append({"type": "done", "text": f"{host} has sent a guide for {one['name']} to {title} and back."})


def guide(scene, title):
    for one in scene.living:
        data = one["data"]
        if title in data.get("cord", {}) or title == data.get("bank"):
            return lanes.every("jungle")[title]["pilot"]
    return ""


def season(world):
    return world.now // DAY // atlas.SEASON


def wet(world):
    return 5 <= season(world) % atlas.YEAR < 12


def night(scene, marks):
    """Unbroken sleep needs a raised bed, with a household to keep watch."""
    place = scene.world.thing(scene.world.town(scene.place["id"]))["data"]
    if place.get("camp") or "site" in place and not place["country"]["souls"]:
        for one in scene.living:
            one["data"]["worn"] += 1
        why = "The water rose over the mats. They spent the night hanging onto a branch." if wet(scene.world) else "The soil took the foot of the bed. They spent the night hauling their things into a tree."
        marks.append({"type": "odds", "text": why + " Everyone wakes exhausted. The next village has dry beds above the flood line"})


def feed(world):
    """One season of meals buys one season for the diggers."""
    last = world.setting("scar", {})
    if last.get("fed") != season(world):
        world.set("scar", {"fed": season(world), "held": last.get("held", 0) + 1})


def scar(world, now):
    last = world.setting("scar", {})
    turn = now // DAY // atlas.SEASON
    elapsed = turn - last.get("held", 0) + (last.get("fed") == turn)
    return atlas.stands([59, 46, 61, 47], (elapsed + atlas.COLDEST) * atlas.SEASON * DAY)


def page(scene):
    if "jungle" not in mortal.LANDS:
        return ""
    land = scene.land["key"]
    if land in BANKS:
        return THREAD if scene.actor["data"].get("cord") or "thread" in scene.party["data"] else ""
    if land != "jungle":
        return ""
    here = lanes.here(scene)
    out = ["A drum call sent east at dawn comes back by a hundred hands after dark. When the frogs start up, the nearest drummer has to beat on the floor.", RAIN if wet(scene.world) else DRY]
    for one in scene.living:
        data = one["data"]
        if guest(one):
            out.append(f"{one['name']} may walk only to " + ", ".join(f"{town} for {host}" for town, host in data.get("cord", {}).items()) + f" and back by {data['bank']}. " + THREAD)
        if here in TEACHES:
            wheel = TEACHES[here]
            out.append(f"Here they teach {wheel} by this work: {WHEELS[wheel][0]}. They teach only those they have adopted or owe. {one['name']} " + ("has that claim." if claimed(one, here) else "has no claim yet."))
    if here == SCAR:
        out.append("The pickers mark the hungry edge afresh every fifteen days. " + ("The buried cooks are eating tonight. The line will hold next turn." if scene.world.setting("scar", {}).get("fed") == season(scene.world) else "The earth is taking another row of trees. A meal from willing kitchens will hold it back one turn."))
    return " ".join(out)


def claimed(one, town):
    return town in one["data"].get("kinship", {})


def practices(scene, one):
    if scene.land["key"] != "jungle" or "Chakra" not in one["body"]["paths"]:
        return {}
    level = one["body"]["paths"]["Chakra"]["level"]
    count = sum(n for at, n in ((1, 1), (5, 1), (10, 1), (15, 2), (20, 2)) if level >= at)
    opened = one["data"].get("wheels", [])
    here = lanes.here(scene)
    # The first turn is discovered at work. Each further teacher has one Wheel to give.
    if not opened:
        return {key: work for key, (work, _, _) in WHEELS.items()}
    choices = list(opened)
    if len(opened) < count and here in TEACHES and claimed(one, here):
        choices.append(TEACHES[here])
    return {key: WHEELS[key][0] for key in choices}


def practice(one, wheel):
    opened = one["data"].setdefault("wheels", [])
    new = wheel not in opened
    if new:
        opened.append(wheel)
    work, felt, limit = WHEELS[wheel]
    return f"{one['name']} worked at {wheel}. {work}. " + ("The Wheel opens for the first time. " if new else "") + f"{felt} Show the warning before they go too far: {limit} Leave the choice to them."
