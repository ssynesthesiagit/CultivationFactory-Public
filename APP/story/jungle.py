"""Satavana. A walking song gives the turns. A host gives leave to take them."""
from __future__ import annotations

from functools import cache, lru_cache
from random import Random
from typing import NamedTuple

from . import atlas, lanes, mortal
from .world import DAY

BANKS = {"jambudvipa": "Thread Market", "empire": "Red Landing"}
SCAR = "The Ravening Scar"
WORK = """Which of these practices does the player actually do for an hour or more? Match the work, even if they never mention a Wheel. For gathering qi, sitting still, making plans or a momentary action, answer NONE."""
KNOT = """KNOT | guest's name | host's name | people who carry the fire. Only when a host inside has called for that person by name and sent a guide with the knot. Buying a song gives no such right. Even a companion needs a separate invitation."""
KIN = """KIN | pupil's name | people of the teacher | adopted or owed. Only when the people at this hearth have taken the pupil into their family or acknowledged a debt to them. A guest's knot earns neither."""
FED = """FED | name of the cook. Only when the cook has freely given a meal and the people under the earth have taken it."""
THREAD = """At the red thread people offer honey and roots for salt and needles. An invitation comes through work. Carry Uli's patient till he can tell her where he lives and she may send for a witness at Milk Steps. Bring dry wood three evenings running and Mother Luni at Reed Bend may ask the neighbours to take you in. Haru at Seven Banks needs someone to answer two beats on the ferry plank and fetch a stranded drummer. Let the host decide. A knot names one guest and covers their load, one hearth and the way back. No companion, hunt, cutting or lesson goes with it. Another road needs a knot from another host."""
BACK = """(The guide finds no knot for this walk. Within the hour a row of neighbours has walked them gently back to where they started. One offers lunch. Tell what work needs doing at the thread. They have gone no farther.)"""
RAIN = "The boats are level with the sleeping nets. Follow the white cuts high on the trunks. Look down from a branch before stepping off it."
DRY = "The river has split round islands of red mud. The drum sounds twice from the wrong bank. Wait for the echo to die and follow the first beat."
PERILS = (
    "The earth has swallowed half a digging stick. Cross on poles laid on stone. Keep bare feet off the hungry soil.",
    "The guide at the fork shakes so hard the beads fall out of her hair. Of sixty fevers the worst starts with a sweet taste. Boil the water and take the high path away from the flies.")
# Practice, what answers, and the first sign that it is time to stop.
WHEELS = {
    "Root": ("Stand fast in running water", "The pull at the ankles eases as the heels settle into stone.", "The water reaches your mouth and you still cannot lift a foot."),
    "Water": ("Dance in the shallows and mourn a loss", "The pulse goes out with the water and comes back full.", "You cannot swallow for weeping."),
    "Furnace": ("Cook a kill and work the bitterness out of it", "A little heat stays under the ribs long after the fire dies.", "There is a piece of your spoon in your mouth."),
    "Heart": ("Carry a guest or nurse a sick beast", "You can count the patient’s pulse in your shoulder.", "The next cry takes you away from the one in your care."),
    "Throat": ("Sing the terms of a promise or call a bank to work", "A beat runs round the ribs and the far bank answers.", "The far bank is shouting for help and your voice drowns it out."),
    "Eye": ("Track a hunter or test an omen", "You blink and see where the hunter will set a foot tomorrow.", "Every clump of leaves has a tiger waiting in it."),
    "Crown": ("Keep your name while listening to the whole forest", "A thousand trees take a breath together and you remember wanting tea.", "When asked your name you give the names of all the trees.")}
TEACHES = {"Underleaf": "Root", "Milk Steps": "Water", "High Pot": "Furnace", "Reed Bend": "Heart", "Seven Banks": "Throat", "Rattle Ridge": "Eye", "Ash Meadow": "Crown",
           "Lotus Reach": "Water", "Vanara-Kosha": "Eye"}


EDGE = {"Thread Market", "Red Landing", "Mahanadi Watch", "Needle Bank", "Salt Wind"}


def share(scene, marks, one, why):
    """Something portable that can actually be given away."""
    title = "A twist of salt"
    key = scene.world.add("item", title, "Salt folded in a leaf, " + why, holder=one["id"], region="jungle")
    scene.world.learns([one["id"]], key)
    if one["id"] in scene.ids:
        marks.append({"type": "got", "text": f"{one['name']} received a twist of salt {why}"})


def inside(scene):
    return scene.party["region"] == "jungle" and lanes.here(scene) not in EDGE


class Ground(NamedTuple):
    at: list
    rain: bool
    name: str
    come: str
    leave: str


@cache
def grounds():
    out = {}
    for row in (mortal.REGIONS / "jungle_cities.md").read_text().partition("## ")[0].splitlines():
        if row.startswith("# "):
            places = out[row[2:]] = []
        elif row:
            xy, season, name, come, leave = row.split(" | ")
            places.append(Ground(list(map(float, xy.split())), season == "wet", name, come, leave))
    return out


class Stay(NamedTuple):
    since: int
    until: int
    ground: Ground


@lru_cache(256)
def year(title, number):
    """Each people counts its year from a different day. Reserve next year's first ground across the join."""
    length = atlas.YEAR * atlas.SEASON
    start = number * length + offset(title)
    end = start + length
    places = grounds()[title]

    def choose(dice, day, skip):
        pool = [g for g in places if g not in skip]
        return dice.choices(pool, [5 if g.rain == rains(day) else 1 for g in pool])[0]

    following = choose(Random(f"{title} {number + 1}"), end, ())
    dice = Random(f"{title} {number}")
    stops = []
    while start < end:
        # The first draw is independent of the previous year and of stay length.
        skip = [stops[-1].ground] if stops else []
        if end - start <= 60:
            skip.append(following)
        here = choose(dice, start, skip)
        until = min(end, start + dice.choice((1, dice.randint(2, 10), dice.randint(11, 60))))
        stops.append(Stay(start, until, here))
        start = until
    return stops


@cache
def offset(title):
    return Random(title).randrange(atlas.YEAR * atlas.SEASON)


def stay(title, day):
    return next(stop for stop in year(title, (day - offset(title)) // (atlas.YEAR * atlas.SEASON)) if day < stop.until)


def sight(scene, town, here):
    """Freeze a destination at the last report. A new song gives only the meeting ground."""
    title = town["title"]
    if scene.party["region"] != "jungle" or title not in grounds():
        return town
    day = scene.world.now // DAY
    when = day if title == here else scene.actor["data"].get("sightings", {}).get(title)
    if when is None:
        ground = grounds()[title][0]
        word = f"Look first at {ground.name}. No recent word."
    else:
        ground = stay(title, when).ground
        ago = atlas.label(day - when) + " ago" if day != when else "today"
        word = f"Last seen {ago} at {ground.name}."
    return town | {"at": ground.at, "wanders": False, "report": word}


def seen(scene):
    if scene.party["region"] == "jungle" and (title := lanes.here(scene)) in grounds():
        for one in scene.living:
            one["data"].setdefault("sightings", {})[title] = scene.world.now // DAY


def camp(scene, title, day):
    if title not in grounds():
        return ""
    stop = stay(title, day)
    here = stop.ground
    before = stay(title, stop.since - 1).ground
    from .walking import direction
    back = direction("jungle", here.at, before.at)
    since = atlas.label(day - stop.since) + " ago" if day > stop.since else "today"
    moved = scene.actor["data"].get("sightings", {}).get(title, day) < stop.since
    show = "Show the move as a scene. The party went with them. Pass the coals hand to hand and leave a cold hearth. " if moved else ""
    return (f"{show}{title} came to {here.name} {since} from {before.name} to the {back}. {here.come} "
            f"In {atlas.label(stop.until - day)} they pack again. {here.leave}")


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
    return rains(world.now // DAY)


def rains(day):
    return 5 <= day // atlas.SEASON % atlas.YEAR < 12


def night(scene, marks):
    """Unbroken sleep needs a raised bed, with a household to keep watch."""
    place = scene.world.thing(scene.world.town(scene.place["id"]))["data"]
    if place.get("camp") or "site" in place and not place["country"]["souls"]:
        for one in scene.living:
            one["data"]["worn"] += 1
        why = "The water rose over the mats. They spent the night hanging onto a branch." if wet(scene.world) else "The soil took the foot of the bed. They spent the night hauling their things into a tree."
        marks.append({"type": "odds", "text": why + " Everyone wakes exhausted. Ask the next family for a fork above the water"})


def feed(world):
    """One freely given meal holds the line for a season."""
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
    out = [RAIN if wet(scene.world) else DRY]
    if inside(scene):
        out.append("Inside the thread nobody counts coin. A healer will dress a wound for a turn carrying the sick. Show who has the thing they need and whose work it costs. Give it with ITEM, tend with HEAL, remember a debt with PROMISE. A dry hammock goes up between two forks. Lessons pass from mouth to ear. A song finds the old hearth. A guide with a knot can find the moving fire. Others follow fresh cuts and listen for a drum.")
    for one in scene.living:
        data = one["data"]
        if guest(one):
            out.append(f"{one['name']} may walk only to " + ", ".join(f"{town} for {host}" for town, host in data.get("cord", {}).items()) + f" and back by {data['bank']}. " + THREAD)
        if here in TEACHES:
            wheel = TEACHES[here]
            out.append(f"Here they teach {wheel} by this work: {WHEELS[wheel][0]}. They hold the other end of a wrist cord for kin or someone they owe. Ask who will call the pupil back by name. {one['name']} " + ("has that claim." if claimed(one, here) else "has no claim yet."))
    if here == SCAR:
        out.append("Every fifteen days Badu plants a new row of poles. The last row is down to the height of his thumb. " + ("The buried cooks have asked for seconds. The line will hold next turn." if scene.world.setting("scar", {}).get("fed") == season(scene.world) else "The earth is taking another row of trees. A meal from willing kitchens will hold it back one turn."))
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
