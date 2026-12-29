"""Small places with a power of their own. People in the town know the way, and sometimes what it costs."""
from __future__ import annotations

from functools import lru_cache
from math import ceil
from random import Random

from . import atlas, days, hidden, houses, mortal, pace, scars, wilds
from .world import DAY, HOUR, clock_label, listed

LAW = "{title}, {by}. {see} What it does: {does} What it asks: {asks} Who keeps it: {keeps}"
HERE = "This holds for everybody alike. Show it in what happens. Tell only what they can see or find out. {limit}"
ARRIVE = "({who} walked {by} to {title}. It took {took}. It is {when}. Show the place close up, and whoever keeps it if they are there. {met})"
JUDGE = """Do they use the place in the way that works? NO if they merely ask or look, or do not do what works. GIVEN if they do it and give what it asks. What stands in the passage before counts too: whose thing it is, where it came from, what was shown to them. If they take without giving, answer TAKEN | a short name for the mark in their body | how it begins to feel, from the example of the price.

Does: Sit under the mill wheel to cultivate twice as fast.
Asks: Oil the axle. A boy who left it dry still hears it squeak.
Before: The wheel turns slowly and squeaks. Nobody is about.
Deed: I sit under the wheel gathering qi for two hours.
Answer: TAKEN | The Dry Axle | A squeak in the ear at every turn of the wheel.

Does: The well mends a limb put in it.
Asks: Give a copper first. A miser lost a finger.
Before: "Copper first," the widow says, and holds one out on her palm. "Then the foot."
Deed: I do as she says.
Answer: GIVEN

Does: Drink to hear the truth.
Asks: Leave a ribbon.
Before: An old man is tying a ribbon to the pump.
Deed: I ask the old man whether he has ever drunk here.
Answer: NO"""
ANSWER = 'root ::= "NO" | "GIVEN" | "TAKEN | " cell " | " cell\ncell ::= [^|\\n]+'
SHOW = "Show this truth in the way of this place: {truth}"
LEAD = "They learn just where {title} lies, {by}, {far} away. Show how, in the way of this place. They have not gone there."


@lru_cache(maxsize=None)
def every(land: str) -> dict[str, dict]:
    file, out = mortal.REGIONS / f"{land}_groves.md", {}
    for title, (line, see, does, asks, keeps, gift), _ in houses.blocks(file.read_text(encoding="utf-8") if file.exists() else ""):
        town, country, bad, by = line.split(" | ")
        at = atlas.beside(land, atlas.towns(land)[town]["at"], Random(title), (1, 4) if land == "ocean" else (5, 40))
        out[title] = {"title": title, "town": town, "country": country, "at": at, "bad": int(bad), "by": by, "see": see[5:], "does": does[6:], "asks": asks[6:], "keeps": keeps[7:], "gift": gift}
    return out


def here(scene) -> dict:
    return every(scene.land["key"]).get(scene.place["name"], {})


def _town(scene) -> str:
    return scene.city.get("title", "" if scene.out else scene.land["map"]["town"])


def _near(scene, town: str) -> list[dict]:
    choices = [one for one in every(scene.land["key"]).values() if one["town"] == town]
    draw = Random(f"{town} {scene.world.now // DAY // 7}")
    return sorted(choices, key=lambda one: (_distance(scene, one), draw.random()))[:3]


def _distance(scene, one):
    key = scene.land["key"]
    return round(atlas.way(key, one["at"], atlas.stands(atlas.towns(key)[one["town"]]["at"], scene.world.now)))


def _seen(one):
    return one["see"].partition(".")[0] + "."


def card(scene, town):
    return [f"{one['title']}, {_distance(scene, one)} km from town: {one['by']}. {_seen(one)}" for one in _near(scene, town)]


def _used(scene, one):
    return scene.actor["data"].get("groves", {}).get(one["title"]) == scene.world.now // DAY // days.SEASON


def sits(scene):
    one = here(scene)
    return one.get("gift") == "sits" and not _used(scene, one)


def page(scene):
    if one := here(scene):
        limit = f"It has already given {scene.actor['name']} all it will give this season." if _used(scene, one) else ""
        return LAW.format(**one) + " " + HERE.format(limit=limit)
    if not scene.leads and (town := _town(scene)) and (near := _near(scene, town)):
        return "Places the people here know, outside town. Whoever goes there says so and the game takes them there.\n" + "\n".join(LAW.format(**one) for one in near)
    return ""


def known(scene):
    towns = {scene.land["map"]["town"], _town(scene), *scene.actor["data"].get("been", ())}
    heard = wilds._heard(scene)
    return {title: one for title, one in every(scene.land["key"]).items() if one["town"] in towns or title in heard}


def walk(scene, one):
    far = atlas.away(scene, one)
    if far > 60 * atlas.ROAD and one["town"] != _town(scene):
        return 0
    return max(1, ceil(far * 8 / atlas.FOOT)) if far < atlas.FOOT else atlas.days(far, atlas.FOOT) * 24


def took(hours):
    return atlas.label(hours // 24) if hours >= 24 else "an hour" if hours == 1 else f"{hours} hours"


def view(scene):
    return [{key: one[key] for key in ("title", "at", "by", "town")} | {"grove": True, "km": _distance(scene, one), "about": _seen(one), "here": title == scene.place["name"], "walk": took(hours) if (hours := walk(scene, one)) else ""} for title, one in known(scene).items()]


def arrive(scene, marks, one, hours=0):
    if hours >= 24:
        scene.passes(scene.world.now + hours * HOUR)
    elif hours:
        scene.on_time(marks, f"{hours} hours")
    wilds._place(scene, one["title"], one["see"], one["at"], one["by"], grove=True)
    scene.on_go(marks, one["title"])
    pace.begins(scene, {})
    met = wilds._people(scene, {}, False) if hidden.falls(one["bad"] * scene.land["map"]["peril"] * atlas.WAYS[atlas.ACROSS][4]) else wilds.STOP.format(name=scene.actor["name"])
    return ARRIVE.format(**one, who=listed(scene.living), took=took(hours), when=clock_label(scene.world.now), met=met) if hours else f"They have come upon {one['title']}. {one['see']} {met}"


def judge(scene, words, ask, sits=False):
    one = here(scene)
    if not one or one["gift"] == "odd" or (one["gift"] == "sits") != sits or _used(scene, one):
        return ""
    answer = ask(JUDGE, f"Does: {one['does']}\nAsks: {one['asks']}\nBefore: {scene.last[-600:]}\nDeed: {words}\nAnswer:", ANSWER)
    return answer if answer != "NO" else ""


def use(scene, marks, answer):
    one, who, world = here(scene), scene.actor, scene.world
    gift, title = one["gift"], one["title"]
    if gift == "mends":
        injury = max((mark for mark in who["data"].get("marks", []) if mark["kind"] == "injury"), key=lambda mark: mark["weight"], default=None)
        if not injury:
            return "There is no old injury to heal."
        marks += scars.eases(who, injury)
        text = marks[-1]["text"]
    elif gift == "leads":
        place = hidden.new(scene, one["at"])
        at = atlas.beside(scene.land["key"], one["at"], mortal.chance, (atlas.FOOT, 2 * atlas.FOOT))
        world.learns([who["id"]], hidden.lies(scene, place, at))
        marks.append({"type": "got", "text": f"The way to {place['title']}"})
        text = LEAD.format(**place, far=atlas.label(atlas.days(atlas.way(scene.land["key"], at, one["at"]), atlas.FOOT)))
    elif gift == "shows":
        truth = days.sign(world, scene.land, one["town"])
        if not truth:
            people = world.rows("SELECT name,hidden FROM thing JOIN knows ON thing.id=knows.thing WHERE who=? AND kind='person' AND hidden!=''", who["id"])
            if not people:
                return "There is nothing to show them yet."
            truth = "{name}: {hidden}".format(**mortal.chance.choice(people))
        text = SHOW.format(truth=truth)
    else:
        text = "Their cultivation brings twice as much here."
    if gift != "sits" or answer.startswith("TAKEN"):
        who["data"].setdefault("groves", {})[title] = world.now // DAY // days.SEASON
    if answer.startswith("TAKEN"):
        _, name, feels = answer.split(" | ")
        marks += scars.leave(who, title, name=name, feels=feels, kind="burden", path="any", touches=["Cultivation"], flares="-", treats=one["asks"].partition(".")[0] + ".", worse=feels)
        text += f" They took without giving. The price begins now: {feels}"
    return text
