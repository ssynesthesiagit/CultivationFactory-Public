"""The way to another city, or to another land: days on the way, a fare, and a place where nobody knows whoever comes.

The cities of a land are in ``regions/*_cities.md``, each with somebody whom everybody there knows and what one finds in it. Whoever goes there is
in a town of its own, with people and matters of its own, and the days to everywhere else count from there (atlas.py).
What somebody is at home stays there (gm.Scene.stands): a disciple's robe, a price on their head and what they owe wait until they come back.
What the way is like stands in ``regions/*.json`` under "crossings", and what people want of a stranger who has just come under "Ashore" in ``*_matters.md``.
"""
from __future__ import annotations

from . import atlas, cargo, forbidden, great, groves, meets, mortal, pace, powers, roads, springs, standing, walls, wilds
from .world import DAY, HOUR, clock_label, listed

ELSEWHERE = "THE OTHER LANDS: {ways}. Whoever wants to go says so, and then the game takes them there."
GOES = """({who} {goes} {leaves}, {by}: {days} days on the way. {fare} It is {when} when they arrive. Tell the passage first, in three or four sentences: {about} One thing from it close up: {sight} \
Then, in a paragraph of its own, where they arrive: {place}. {looks} {eyes} {hand})"""
FIRST = """{name} has never been in {land}. Show it as somebody from {home} sees, hears and smells it for the first time, and say in plain words what each strange thing is, and what the people there mean by it."""
FOREIGN = " They hear at the first word that {name} comes from another land, and treat them so."
TRAVELS = """({who} {goes} from {leaves} to {place}, {by}: {days} on the way. {how} It is {when} when they arrive. Tell the way first, in two or three sentences, with one thing from it close up: {sight}. \
Then, in a paragraph of its own, where they arrive and what strikes a stranger there first: {place}. {looks} {eyes} {hand})"""
CITIES = "OTHER TOWNS that people here speak of, with the days on horses and boats, which cost money, and the days on foot: {names}. Nobody gets there within a passage. Whoever wants to go says so, and then the game takes them there. {map}"
CHARTED, BARE = "{name} has a painted map of the land.", "{name} has no map of the land, and whoever is asked for the way only points. {none}"
SAILS = "ship sail sea caravan sledge passage"  # whoever says one of these may mean any of the lands
MANY = 8  # as many towns do people speak of


def every(scene) -> dict[str, dict]:
    return {way["title"]: {**way, "to": key} for key, way in scene.land["crossings"].items() if key in mortal.LANDS}


def _days(scene, way: dict) -> int:
    """The ships and the caravans leave from near the land's first town, and whoever is somewhere else has to go there first."""
    land = scene.land
    return atlas.days(atlas.over(land["key"], way["to"]) + atlas.way(land["key"], atlas.spot(scene)))


def _worth(scene, way: dict) -> str:
    return f"{(far := _days(scene, way))} days away, costs {mortal.coins(atlas.FARE * far)}, or work on the way"


def _towns(scene) -> dict[str, dict]:
    """The other cities, and home for whoever is away from it. Whoever has the trial still ahead stays."""
    if not standing.of(scene) or great.busy(scene) or scene.leads or scene.stays:
        return {}
    land, now = scene.land, atlas.where(scene)
    home = {"title": land["map"]["town"], "at": land["map"]["home"], "by": now["by"], "about": ""} if now else {}
    return {one["title"]: one for one in (*filter(None, [home]), *atlas.cities(land["house"]).values()) if one is not now}


def page(scene) -> str:
    if scene.stays:
        return f"NOBODY SETS OUT FROM HERE. {scene.stays}"
    name, sheet = scene.actor["name"], scene.land["map"]
    near = CITIES.format(names=atlas.nearest(scene, towns, MANY), map=(CHARTED if scene.land["key"] in atlas.maps(scene) else BARE).format(name=name, none=sheet["none"])) if (towns := _towns(scene)) else ""
    return "\n\n".join(filter(None, (near, wilds.page(scene, towns, MANY) if towns else "", _lands(scene))))


def _lands(scene) -> str:
    return "" if scene.leads or not (ways := every(scene)) else ELSEWHERE.format(ways="; ".join(f"{mortal.region(way['to'])['name']}, {_worth(scene, way)}, {way['by']}" for way in ways.values()))


def _visits(scene):
    """Places they can go straight to, without undertaking an errand."""
    if not standing.of(scene) or scene.leads:
        return {}
    return {name: one for name, one in forbidden.every(scene.land["key"]).items() if atlas.away(scene, one)} | {name: one for name, one in springs.known(scene).items() if name != scene.place["name"] and springs.open_to(scene, one)} | {
        name: one for name, one in groves.known(scene).items() if name != scene.place["name"] and groves.walk(scene, one)}


def meant(scene, words: str) -> dict:
    """What the player's own words can mean, for standing.meant. Whoever does not say that they walk rides, if there is money for it."""
    if great.busy(scene) or scene.stays:
        return {}
    home = lambda title: " home" * (title == scene.land["map"]["town"])
    lands = {title: (way, mortal.region(way["to"])) for title, way in every(scene).items()}  # called by its whole name: silver is money, and a ladder leads to every loft
    return {title: ("cross", f"{land['name']} {land['native']} {SAILS}", _worth(scene, way)) for title, (way, land) in lands.items() if any(roads.called(name, words) for name in (land["name"], land["native"], *SAILS.split()))} | {
        title + atlas.walks(words): ("travel", title + home(title), atlas.long(atlas.away(scene, one))) for title, one in (_towns(scene) | wilds.camps(scene) | _visits(scene)).items() if any(roads.called(name, words) for name in (title, home(title)))}


def view(scene) -> list[dict]:
    """The other lands, for the map."""
    return [{"title": title, "at": mortal.region(way["to"])["map"]["world"], "days": (far := _days(scene, way)), "fare": mortal.coins(atlas.FARE * far), "works": scene.actor["data"]["coin"] < atlas.FARE * far, "by": way["by"],
             **{key: mortal.region(way["to"])[key] for key in ("name", "hanzi", "line")}} for title, way in every(scene).items()]


def cities(scene) -> list[dict]:
    """The home town and the cities, for the map."""
    one, sheet, now = scene.actor["data"], scene.land["map"], atlas.spot(scene)
    home = atlas.seats(scene.land["key"])[sheet["town"]] | {"by": atlas.where(scene).get("by", "")}
    visited = {home["title"], atlas.here(scene).get("title"), *one.get("been", [])}
    camp = lambda town: {"moves": atlas.SEASON - scene.world.now // DAY % atlas.SEASON, "stops": [atlas.stands(town["at"], season * atlas.SEASON * DAY) for season in range(atlas.YEAR)]}
    cards = meets.cards(scene, wilds.cards(scene, [{**{key: town[key] for key in ("title", "about", "by", "days", "walk", "fare", "poor")}, "at": (at := atlas.stands(town["at"], scene.world.now)), "house": "house" in town and {key: town[key] for key in ("sect", "order", "size", "known")}, "been": (been := town["title"] in visited), "here": at == now and not scene.place["data"].get("spring"), "camp": town["grounds"] and camp(town), "power": powers.card(scene.world, scene.land["key"], town["title"], been), "gate": walls.told(scene, town)}
            for town in (home | atlas.told(scene, home), *atlas.known(scene, atlas.cities(scene.land["house"])))]))

    ruins = scene.world.setting("ruins", [])
    for card in cards:
        if card["title"] in ruins:
            card.update(about=scene.world.named(card["title"], "place")["about"], gate="", meets=[], power={"rule": "", "lives": "", "terms": "", "office": ""})
    return cards


def _pays(scene, marks: list[dict], fare: int, works: str) -> str:
    """On a ship and in a caravan everybody who has the fare pays it, and the others work for it. Returns how that went."""
    broke = [one for one in scene.living if one["data"]["coin"] < fare]
    for one in scene.living:
        if one not in broke:
            scene.on_coin(marks, one["name"], f"-{fare} CC", "for the passage")
    return f"{listed(broke)} had no money for the fare and worked for it: {works}" if broke else "The fare is paid."


def travels(scene, marks: list[dict], title: str) -> str:
    """Take everybody in the party to another city of this land, or home. Returns what the game master is told."""
    title, way = atlas.how(title)
    world, one, land, leaves = scene.world, scene.actor, scene.land, atlas.where(scene)
    if scene.leads or not (town := (_towns(scene) | wilds.camps(scene) | _visits(scene)).get(title)):
        return ""
    if "gift" in town:
        return groves.arrive(scene, marks, town, groves.walk(scene, town))
    who, back = listed(scene.living), title == land["map"]["town"]
    if "price" not in town:
        town = town | {"by": (leaves if back else land["map"] if leaves else town)["by"]}
    fare = atlas.passage(atlas.away(scene, town), way)[1]
    goes = atlas.WALKS if any(each["data"]["coin"] < fare for each in scene.living) else way
    if met := wilds.meets(scene, marks, town, leaves.get("title") or land["map"]["town"], goes):
        return met
    far, by, how = atlas.sets_out(scene, marks, town, way)
    if "price" in town:
        return forbidden.arrive(scene, marks, town, far, by, how)
    if "welcome" in town:
        if far:
            scene.passes(world.now + far * DAY)
        return springs.visit(scene, marks, town, far, by, how)
    if "band" in town:
        scene.passes(world.now + far * DAY)
        return wilds.arrives(scene, marks, town, far, by, how)
    scene.passes((world.now // DAY + far) * DAY + mortal.chance.choice(walls.hours(scene, town)) * HOUR)
    sight = mortal.chance.choice(roads.sights(land, title, leaves.get("title") or land["map"]["town"])).rstrip(".")
    place, wall = world.named(standing.of(scene)["at"], "place") if back else roads.there(world, land["key"], town), walls.gate(town)
    world.happened(f"{who} left for {title}.", place=scene.place["id"], region=land["key"], reach="town", about=scene.ids, at=world.now - far * DAY)
    if place["state"] == "ruin":
        scene.on_go(marks, place["name"])
        pace.begins(scene, {})
        return f"({who} reached {title} after {atlas.label(far)}. {place['about']} It is {clock_label(world.now)}.)"
    if late := walls.shut(wall, world.now):
        eyes = walls.late(scene, marks, wall)
        pace.begins(scene, {})
    else:
        eyes = walls.enters(scene, town)
        walls.pays(scene, marks, wall)
        scene.on_go(marks, place["name"])
        world.happened(f"{who} arrived in {title}.", place=place["id"], region=land["key"], reach="town", about=scene.ids)
    return TRAVELS.format(who=who, goes="travel" if len(scene.living) > 1 else "travels", leaves=leaves.get("title") or land["map"]["town"], by=by, days=atlas.label(far), how=how, when=clock_label(world.now),
                          sight=sight, place=scene.place["name"], looks="" if late else place["about"], eyes=eyes, hand="" if late else cargo.entry(scene) or pace.wakes(scene, marks))


def go(scene, marks: list[dict], title: str) -> str:
    """Take everybody in the party to another land. Returns what the game master is told."""
    world, one, way, leaves = scene.world, scene.actor, every(scene)[title], scene.land
    far = _days(scene, way)
    scene.party["region"], land = way["to"], mortal.region(way["to"])
    scene.passes((world.now // DAY + far) * DAY + 9 * HOUR)
    for each in scene.living:
        data = each["data"]
        data.pop("stone", None)
        data["came"] = world.now
    fare = _pays(scene, marks, atlas.FARE * far, way["work"])
    who, start, home = listed(scene.living), world.named(land["start"], "place"), mortal.region(one["data"]["region"])
    been = world.one("SELECT 1 FROM knows WHERE who=? AND thing=?", one["id"], start["id"])
    world.happened(f"{who} left for {land['name']}.", place=scene.place["id"], region=leaves["key"], reach="town", about=scene.ids, at=world.now - far * DAY)
    scene.party["data"]["ashore"] = scene.lines[-1]["id"]
    scene.on_go(marks, start["name"])
    world.happened(f"{who} arrived from {leaves['name']}.", place=start["id"], region=land["key"], reach="town", about=scene.ids)
    hand = cargo.entry(scene, landing=True)
    if not hand and been:
        hand = pace.wakes(scene, marks)
    elif not hand:
        new = mortal.chance.choice(scene.strangers()).rpartition(", ")[0]
        more = pace.drawn(world, land["key"], one["name"], new.partition(",")[0], "Ashore")
        pace.begins(scene, more)
        hand = pace.HAND.format(matter=more["text"], name=one["name"], record=f"{one['name']} has never seen them before: {new}")
    return GOES.format(who=who, goes="leave" if len(scene.living) > 1 else "leaves", leaves=leaves["name"], by=way["by"], days=far, when=clock_label(world.now), about=way["about"], sight=mortal.chance.choice(way["sights"]),
                       fare=fare, place=start["name"], looks=start["about"],
                       eyes=(walls.AGAIN if been else FIRST + FOREIGN * (home["speech"] != land["speech"])).format(name=one["name"], land=land["name"], home=home["name"]), hand=hand)
