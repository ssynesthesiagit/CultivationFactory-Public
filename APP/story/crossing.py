"""The way to another city, or to another land: days on the way, a fare, and a place where nobody knows whoever comes.

The cities of a land are in ``regions/*_cities.md``, each with somebody whom everybody there knows and what one finds in it. Whoever goes there is
in a town of its own, with people and matters of its own, and the days to everywhere else count from there (atlas.py).
What somebody is at home stays there (gm.Scene.stands): a disciple's robe, a price on their head and what they owe wait until they come back.
What the way is like stands in ``regions/*.json`` under "crossings", and what people want of a stranger who has just come under "Ashore" in ``*_matters.md``.
"""
from __future__ import annotations

from . import dead, atlas, cargo, feasts, forbidden, great, groves, jungle, lanes, meets, mortal, pace, powers, roads, sagas, springs, standing, tongues, veins, walkers, walking, walls, webs, wilds
from .world import DAY, HOUR, clock_label, listed

ELSEWHERE = "THE OTHER LANDS: {ways}. Whoever wants to go says so, and then the game takes them there."
GOES = """({who} {goes} {leaves}, {by}: {days} days on the way. {fare} It is {when} when they arrive. Tell the passage first, in three or four sentences: {about} One thing from it close up: {sight} \
Then, in a paragraph of its own, where they arrive: {place}. {looks} {eyes} {hand})"""
FIRST = """{name} has never been in {land}. Show it as somebody from {home} sees, hears and smells it for the first time, and say in plain words what each strange thing is, and what the people there mean by it."""
TRAVELS = """({who} {goes} from {leaves} to {place}, {by}: {days} on the way. {how} It is {when} when they arrive. Tell the way first, in two or three sentences, with one thing from it close up: {sight}. \
Then, in a paragraph of its own, where they arrive and what strikes a stranger there first: {place}. {looks} {eyes} {hand})"""
CITIES = "OTHER TOWNS that people here speak of{paces}: {names}. Nobody gets there within a passage. Whoever wants to go says so, and then the game takes them there. {map}"
CHARTED, BARE = "{name} has a painted map of the land.", "{name} has no map of the land, and whoever is asked for the way only points. {none}"
SAILS = "ship sail sea caravan sledge passage"  # whoever says one of these may mean any of the lands
MANY = 8  # as many towns do people speak of


def every(scene) -> dict[str, dict]:
    return {way["title"]: {**way, "to": key} for key, way in scene.land["crossings"].items() if key in mortal.LANDS and
            (scene.land["key"] != "jungle" or all(not jungle.guest(one) or one["data"]["bank"] == jungle.BANKS[key] == lanes.here(scene) for one in scene.living))}


def _days(scene, way: dict) -> int:
    """The ships and the caravans leave from near the land's first town, and whoever is somewhere else has to go there first."""
    land = scene.land
    return atlas.days(atlas.over(land["key"], way["to"]) + atlas.way(land["key"], atlas.spot(scene)), atlas.TRAIN if "desert" in (land["key"], way["to"]) else atlas.RIDE)


def _worth(scene, way: dict) -> str:
    if jungle.inside(scene):
        return f"{_days(scene, way)} days away, work on the way"
    return f"{(far := _days(scene, way))} days away, costs {mortal.coins(atlas.fare(scene, far))}, or work on the way"


def _towns(scene) -> dict[str, dict]:
    """The other cities, and home for whoever is away from it. Whoever has the trial still ahead stays."""
    if not standing.of(scene) or great.busy(scene) or scene.leads or scene.stays:
        return {}
    land, now = scene.land, atlas.where(scene)
    home = {"title": land["map"]["town"], "at": land["map"]["home"], "by": now["by"], "about": ""} if now else {}
    return {one["title"]: jungle.sight(scene, one, now.get("title")) for one in (*filter(None, [home]), *atlas.cities(land["house"]).values()) if one is not now}


def page(scene) -> str:
    if scene.stays:
        return f"NOBODY SETS OUT FROM HERE. {scene.stays}"
    name, sheet = scene.actor["name"], scene.land["map"]
    towns = _towns(scene)
    if routes := lanes.every(scene.land["key"]):
        towns = {title: town for title, town in towns.items() if "Hidden" not in routes[title] or lanes.guide(scene, title)}
    near = CITIES.format(paces="" if scene.land["key"] in ("desert", "ocean", "jungle") else ", with the days on horses and boats, which cost money, and the days on foot", names=atlas.nearest(scene, towns, MANY), map=(CHARTED if scene.land["key"] in atlas.maps(scene) else BARE).format(name=name, none=sheet["none"])) if towns else ""
    return "\n\n".join(filter(None, (near, lanes.page(scene), wilds.page(scene, towns, MANY) if towns else "", _lands(scene))))


def _lands(scene) -> str:
    return "" if scene.leads or not (ways := every(scene)) else ELSEWHERE.format(ways="; ".join(f"{mortal.region(way['to'])['name']}, {_worth(scene, way)}, {way['by']}" for way in ways.values()))


def _visits(scene):
    """Places they can go straight to, without undertaking an errand."""
    if not standing.of(scene) or scene.leads:
        return {}
    return {name: one for name, one in forbidden.every(scene.land["key"]).items() if atlas.away(scene, one)} | {name: one for name, one in springs.known(scene).items() if name != scene.place["name"] and springs.open_to(scene, one)} | {
        name: one for name, one in (groves.known(scene) | veins.known(scene)).items() if name != scene.place["name"]}


def meant(scene, words: str) -> dict:
    """What the player's own words can mean, for standing.meant. Whoever does not say that they walk rides, if there is money for it."""
    if great.busy(scene) or scene.stays:
        return {}
    home = lambda title: " home" * (title == scene.land["map"]["town"])
    lands = {title: (way, mortal.region(way["to"])) for title, way in every(scene).items()}  # called by its whole name: silver is money, and a ladder leads to every loft
    return {title: ("cross", f"{land['name']} {land['native']} {SAILS}", _worth(scene, way)) for title, (way, land) in lands.items() if any(roads.called(name, words) for name in (land["name"], land["native"], *SAILS.split()))} | {
        title + atlas.walks(words, scene.land["key"]): ("travel", title + home(title), atlas.long(atlas.away(scene, one), scene.land["key"])) for title, one in (_towns(scene) | wilds.camps(scene) | _visits(scene)).items() if any(roads.called(name, words) for name in (title, home(title)))}


def view(scene) -> list[dict]:
    """The other lands, for the map."""
    return [{"title": title, "at": mortal.region(way["to"])["map"]["world"], "days": (far := _days(scene, way)), "fare": "work on the way" if jungle.inside(scene) else mortal.coins(atlas.fare(scene, far)), "works": jungle.inside(scene) or scene.actor["data"]["coin"] < atlas.fare(scene, far), "by": way["by"],
             **{key: mortal.region(way["to"])[key] for key in ("name", "hanzi", "line")}} for title, way in every(scene).items()]


def cities(scene) -> list[dict]:
    """The home town and the cities, for the map."""
    one, sheet, now = scene.actor["data"], scene.land["map"], atlas.spot(scene)
    home = atlas.seats(scene.land["key"])[sheet["town"]] | {"by": atlas.where(scene).get("by", "")}
    here = lanes.here(scene)
    home = jungle.sight(scene, home, here)
    visited = {home["title"], atlas.here(scene).get("title"), *one.get("been", [])}
    camp = lambda town: {"moves": atlas.SEASON - scene.world.now // DAY % atlas.SEASON, "stops": [atlas.stands(town["at"], season * atlas.SEASON * DAY) for season in range(atlas.YEAR)]}
    cards = meets.cards(scene, wilds.cards(scene, [{**{key: town[key] for key in ("title", "about", "by", "days", "walk", "fare", "poor")}, "report": town.get("report", ""), "at": (at := atlas.position(scene.world, town)), "house": "house" in town and {key: town[key] for key in ("sect", "order", "size", "known")}, "been": (been := town["title"] in visited), "here": (here == town["title"] if scene.land["key"] == "jungle" else at == now and not scene.place["data"].get("spring")), "camp": town["grounds"] and camp(town), "power": powers.card(scene.world, scene.land["key"], town["title"], been), "gate": walls.told(scene, town)}
            for town in (home | atlas.told(scene, home), *atlas.known(scene, atlas.cities(scene.land["house"])))]))

    ruins = scene.world.setting("ruins", [])
    state = scene.world.sagas
    for card in cards:
        if card.get("report"):
            card["about"] = card["report"] + " " + card["about"]
        if card["been"]:
            card["heard"] += sagas.customs(state, scene.land["key"], card["title"], scene.world.now // DAY)
        card["heard"] += [row["note"] for row in one.get("texts", {}).values() if row["land"] == scene.land["key"] and row["town"] == card["title"]]
        if card["title"] in ruins:
            card.update(about=scene.world.named(card["title"], "place")["about"], gate="", meets=[], power={"rule": "", "lives": "", "terms": "", "office": ""})
    return cards


def _pays(scene, marks: list[dict], fare: int, works: str) -> str:
    """On a ship and in a caravan everybody who has the fare pays it, and the others work for it. Returns how that went."""
    broke = scene.living if jungle.inside(scene) else [one for one in scene.living if one["data"]["coin"] < fare]
    for one in scene.living:
        if one not in broke:
            scene.on_coin(marks, one["name"], f"-{fare} CC", "for the passage")
    return f"{listed(broke)} worked for the passage: {works}" if broke else "The fare is paid."


def travels(scene, marks: list[dict], title: str) -> str:
    """Take everybody in the party to another city of this land, or home. Returns what the game master is told."""
    title, way = atlas.how(title)
    world, one, land, leaves = scene.world, scene.actor, scene.land, atlas.where(scene)
    if scene.leads or not (town := (_towns(scene) | wilds.camps(scene) | _visits(scene)).get(title)):
        return ""
    if powers.shut(world, land["key"], title) and not webs.kept(one).get("pass"):
        return f"(The way into {title} is shut. They have not set out.)"
    if jungle.barred(scene, title):
        return jungle.BACK
    if "strength" in town or "gift" in town:  # from far off, the way there goes through the town where people know it
        told = "" if groves.walk(scene, town) else travels(scene, marks, town["town"] + way) + "\n"
        if told and groves._town(scene) != town["town"]:
            return told + f"(They are not at {title} yet, and nothing is paid or agreed there.)"
        return told + (veins if "strength" in town else groves).arrive(scene, marks, town, groves.walk(scene, town))
    back = title == land["map"]["town"]
    if "price" not in town:
        town = town | {"by": (leaves if back else land["map"] if leaves else town)["by"]}
    if way not in atlas.ways(land["key"]):
        return ""
    fare = atlas.passage(atlas.away(scene, town), way, region=land["key"], scene=scene)[1]
    if reason := lanes.blocked(scene, title, way, lanes.boat(scene) if land["key"] == "ocean" else None, fare):
        return f"({reason} They have not left.)"
    goes = atlas.WALKS if land["key"] != "ocean" and any(each["data"]["coin"] < fare for each in scene.living) else way
    if met := walkers.road(scene, marks, town, goes) or wilds.meets(scene, marks, town, leaves.get("title") or land["map"]["town"], goes):
        return met
    far, by, how = atlas.sets_out(scene, marks, town, way)
    how += walking.nights(scene, marks, town, far)
    return arrive(scene, marks, town, leaves.get("title") or land["map"]["town"], far, by, how)


def arrive(scene, marks, town, leaves, far, by, how):
    world, land, title = scene.world, scene.land, town["title"]
    who, back = listed(scene.living), title == land["map"]["town"]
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
    how += feasts.road(scene, title)
    sight = mortal.chance.choice(roads.sights(land, title, leaves)).rstrip(".")
    place, wall = world.named(standing.of(scene)["at"], "place") if back else roads.there(world, land["key"], town), walls.gate(town)
    world.happened(f"{who} left for {title}.", place=scene.place["id"], region=land["key"], reach="town", about=scene.ids, at=world.now - far * DAY)
    if place["state"] == "ruin":
        scene.on_go(marks, place["name"])
        pace.begins(scene, {})
        met = dead.meets(scene, 5, 20) if land["key"] == "desert" and mortal.chance.random() < .5 else ""
        return f"({who} reached {title} after {atlas.label(far)}. {place['about']} It is {clock_label(world.now)}. {met})"
    shut = walls.shut(wall, world.now) and feasts.gate(land["key"], title, world.now // DAY) != "open"
    if late := shut and not webs.kept(scene.actor).get("pass"):
        eyes = walls.late(scene, marks, wall)
        pace.begins(scene, {})
    else:
        if shut:
            how += " Their contact gets them through the barred gate."
        eyes = walls.enters(scene, town)
        walls.pays(scene, marks, wall)
        scene.on_go(marks, place["name"])
        jungle.seen(scene)
        if shut or powers.shut(world, land["key"], title):
            webs.kept(scene.actor).pop("pass", None)
        world.happened(f"{who} arrived in {title}.", place=place["id"], region=land["key"], reach="town", about=scene.ids)
    return TRAVELS.format(who=who, goes="travel" if len(scene.living) > 1 else "travels", leaves=leaves, by=by, days=atlas.label(far), how=how, when=clock_label(world.now),
                          sight=sight, place=scene.place["name"], looks="" if late else place["about"], eyes=eyes, hand="" if late else cargo.entry(scene) or pace.wakes(scene, marks, arrival=True))


def go(scene, marks: list[dict], title: str) -> str:
    """Take everybody in the party to another land. Returns what the game master is told."""
    world, one, way, leaves = scene.world, scene.actor, every(scene)[title], scene.land
    bank = ""
    destination = mortal.region(way["to"])["map"]["town"]
    closed = powers.shut(world, way["to"], destination)
    if closed and not webs.kept(one).get("pass"):
        return f"(The way into {destination} is shut. They have not set out.)"
    if way["to"] == "jungle":
        if any(jungle.guest(each) and not each["data"].get("cord") for each in scene.living):
            scene.party["data"]["thread"] = True
            scene.on_time(marks, "1 hour")
            return jungle.BACK + " " + jungle.THREAD
        bank = jungle.BANKS[leaves["key"]]
        scene.party["data"].pop("thread", None)
        for each in scene.living:
            if jungle.guest(each):
                each["data"]["bank"] = bank
    elif leaves["key"] == "jungle":
        for each in scene.living:
            each["data"].pop("cord", None)
            each["data"].pop("bank", None)
    far = _days(scene, way)
    cost = atlas.fare(scene, far)
    fare = _pays(scene, marks, cost, way["work"])
    scene.party["region"], land = way["to"], mortal.region(way["to"])
    if "ship" in way["by"] or "boat" in way["by"]:
        scene.speech = tongues.SEA
    scene.passes((world.now // DAY + far) * DAY + 9 * HOUR)
    for each in scene.living:
        each["data"].pop("stone", None)
    who, start, home = listed(scene.living), world.named(land["start"], "place"), mortal.region(one["data"]["region"])
    if bank:
        start = roads.there(world, "jungle", atlas.cities("jungle")[bank])
    fare += feasts.road(scene, bank or destination)
    been = world.one("SELECT 1 FROM knows WHERE who=? AND thing=?", one["id"], start["id"])
    world.happened(f"{who} left for {land['name']}.", place=scene.place["id"], region=leaves["key"], reach="town", about=scene.ids, at=world.now - far * DAY)
    scene.party["data"]["ashore"] = world.upto(scene.party["id"])
    scene.on_go(marks, start["name"])
    if closed:
        webs.kept(one).pop("pass", None)
    tongues.elapsed(scene)
    world.happened(f"{who} arrived from {leaves['name']}.", place=start["id"], region=land["key"], reach="town", about=scene.ids)
    if "desert" in (leaves["key"], land["key"]):
        fare += f" The fare includes {far} skins of water per traveller, a skin each day, counted out under guard at the wells."
    hand = cargo.entry(scene, landing=True)
    if not hand and been:
        hand = pace.wakes(scene, marks, arrival=True)
    elif not hand:
        new = mortal.chance.choice(scene.strangers()).rpartition(", ")[0]
        more = pace.drawn(world, land["key"], one["name"], new.partition(",")[0], "Ashore")
        pace.begins(scene, more)
        hand = pace.COMES_WITH.format(matter=more["text"], name=one["name"], record=f"{one['name']} has never seen them before: {new}")
    return GOES.format(who=who, goes="leave" if len(scene.living) > 1 else "leaves", leaves=leaves["name"], by=way["by"], days=far, when=clock_label(world.now), about=way["about"], sight=mortal.chance.choice(way["sights"]),
                       fare=fare, place=start["name"], looks=start["about"],
                       eyes=(walls.AGAIN if been else FIRST).format(name=one["name"], land=land["name"], home=home["name"]) +
                       f" People hear at the first word that {one['name']} comes from abroad." * (not tongues.spirit(one) and tongues.known(one).get(land["speech"][0], 0) < 240), hand=hand)


def turn(scene, marks, town, leaves, way, text, rule, peril=False):
    """Pay once. The party is still short of land, and the last day waits for their answer."""
    world, title = scene.world, town["title"]
    far, by, paid = atlas.sets_out(scene, marks, town, way)
    paid += walking.nights(scene, marks, town, far)
    start, end = atlas.spot(scene), atlas.position(scene.world, town, world.now + far * DAY)
    at = [round(a + (b - a) * (1 - .5 / far), 2) for a, b in zip(start, end)]
    if far > 1:
        scene.passes(world.now + (far - 1) * DAY)
    place = f"The last turn before {title} on the road from {leaves}"
    wilds._place(scene, place, f"Short of {title}, {by}.", at, by)
    scene.on_go(marks, place)
    pace.begins(scene, {})
    scene.party["data"]["passage"] = {"title": title, "way": way, "by": by, "rule": rule, "peril": peril}
    return f"({listed(scene.living)} set out from {leaves} for {title}, {by}. {paid} It is the last day of a passage of {atlas.label(far)}. {text})"


def steer(scene, marks, answer):
    """The last turn, or a danger at sea. A wreck costs a boat or a rescue debt."""
    trip = scene.party["data"].pop("passage")
    title, one = trip["title"], scene.actor
    town = _towns(scene)[title]
    skill = "Survival" if scene.land["key"] in ("desert", "jungle") else lanes.hand(one)
    roll = mortal.staked(mortal.check(one, skill, {"SAFE": 8, "OTHER": 13, "FATAL": 19}[answer], "advantage" if answer == "SAFE" else ""), f"to reach {title}")
    if not roll["passed"]:
        if answer == "FATAL":
            scene.cause = trip["rule"].split(" / ")[-1]
            roll["text"] += ". " + scene.wound(one, "3d6")
        if scene.fell:
            return roll, f"({roll['text']}. Tell just what came of ignoring the warning.)"
        return roll, wreck(scene, marks, trip)
    if not trip.get("tracks") and scene.land["key"] == "jungle" and title in jungle.grounds() and not (jungle.guide(scene, title) or title in scene.party["data"].get("guides", {})):
        ground = jungle.stay(title, scene.world.now // DAY + 1).ground
        if town["at"] != ground.at:
            scene.passes(scene.world.now + DAY)
            old = next(g for g in jungle.grounds()[title] if g.at == town["at"])
            place = f"Cold hearth of {title} at {old.name}"
            rule = "Follow the sap on the bent stems or beat twice on a hollow root and wait for an answer. The wide tracks lead into hungry earth."
            wilds._place(scene, place, rule, old.at, "on foot", camp=True)
            scene.on_go(marks, place)
            scene.party["data"]["passage"] = trip | {"tracks": True, "rule": rule}
            return roll, f"(They cleared the last turn. {place}. The ash is cold. {old.leave} Show the signs. {rule} Wait for their choice.)"
    if not trip["peril"]:
        for hand in scene.living:
            lanes.learn(hand, scene.land["key"], title, marks)
        scene.party["data"].get("guides", {}).pop(title, None)
    if trip.get("tracks"):
        return roll, arrive(scene, marks, town, scene.place["name"], 1, "following the tracks", "A reply on a hollow root leads them to the moving fire.")
    return roll, arrive(scene, marks, town, scene.place["name"], 1, trip["by"], "They cleared the danger. Tell only the last stretch.")


def wreck(scene, marks, trip):
    key, actor = scene.land["key"], scene.actor
    towns = [town for town in _towns(scene).values() if "Hidden" not in lanes.every(key).get(town["title"], {})]
    if key == "jungle":
        town = min((town for town in towns if not jungle.barred(scene, town["title"])), key=lambda one: atlas.away(scene, one))
        return arrive(scene, marks, town, scene.place["name"], atlas.days(atlas.away(scene, town), atlas.FOOT), "in a fever sling", "They took the wrong bank. The carriers have brought them in shaking with fever and want help carrying the next patient.")
    town = min(towns, key=lambda one: atlas.away(scene, one))
    boat = lanes.boat(scene) if trip["way"] in (atlas.BOAT, atlas.OPEN) else None
    if key != "ocean":
        far = atlas.days(atlas.away(scene, town), atlas.TRAIN)
        return arrive(scene, marks, town, scene.place["name"], far, "with a passing caravan", "They lost the road. A drover pulled them off the moving sand and shared the last of the water.")
    if boat:
        scene.on_gone(marks, boat["name"], "wrecked on the reef")
    if boat and mortal.chance.choice((True, False)):
        how = f"The reef broke up {boat['name']}. They washed ashore together with what they wore and carried."
    else:
        how = "A fishing crew lifted them out of the wreck. The captain wants a week of work mending nets in return. Ask them for it."
        scene.on_promise(marks, actor["name"], "mend nets for the crew that saved them for a week", "no day named")
    return arrive(scene, marks, town, "open water", 1, "out of a wreck", how)
