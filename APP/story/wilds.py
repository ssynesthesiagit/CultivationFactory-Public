"""What lies between two towns, and what comes of leaving the road altogether."""
from __future__ import annotations

from functools import lru_cache
from math import hypot, prod
from random import Random
import re

from . import dead, atlas, bands, beasts, cargo, cities, crossing, danger, dao, groves, hidden, houses, jungle, lanes, mortal, pace, roads, standing, walking
from .world import COUNT, DAY, HOUR, clock_label, counted, listed, named

ROAD, PASSER = 1 / 100, 1 / 25  # on a day of travel, a hidden place and a matter on the road
SOME, SPANS = {"few": 3, "some": 3, "several": 5, "couple of": 2, "another": 1}, {"day": 1, "week": 7, "fortnight": 14, "month": 30}
YIELDS = 10  # CC for each day and each step of how bad the country is, for whoever hunts or gathers there and knows how
FAR = ((20, 50), (30, 80), (50, 120), (80, 160), (100, 200))  # kilometres from its town: the worse the country, the farther out
MANY = 12  # so many of them somebody has heard of, the nearest
SAID = ("people gather firewood at its edge", "hunters go in pairs", "only cultivators go in, and not all come out", "houses send whole parties and lose people", "even those who could level a town keep to its edge")
CROSSES = """({who} {goes} from {leaves} towards {to}, {by}. {how} After {days} it is {when}. Tell the way so far in two sentences. Then where they have got to: {sight}. {met})"""
ROAMS = """({who} went into {title} to {aim}. {way} They have been in there for {days}. It is {when}. Tell a little of the way in and how they lived there, with one thing close up. {about} {live}{sold} Then this: {met})"""
WAIT = """({who} lay in wait on the road outside {town} for {days}. {way} It is {when}. Show where they watched from. {met})"""
SOLD = " What {name} has got out of it so far is sold there to whoever deals in it, and has brought {coins}."
STOP = 'Stop before {name}, who is "you", has said or done anything about it.'
BEFORE = 'Say who is there and how many, what they carry and how strong they look, all in what one sees. Give no warning. '
COVER = '{name} sees them from cover. Nobody has seen {name} yet. What they mean to do has not happened: show what gives it away.'
BROUGHT = "({people} have taken {who} along to {camp}, the camp of {title}. There is no quarrel now. It took a day. {about} Tell a little of the way there, then how they bring {name} before {boss} and what it takes to join them. Stop before {name} answers.)"
ARRIVE = "({who} came to {camp}, the camp of {title}, in {days}, {by}. {how} {about} Tell the way in two sentences, then what they see there. {met})"
QUIET = 'Nothing came of it. Show this one spot from close up: {spot} Nothing is lost and they are still there.'


@lru_cache(maxsize=None)
def every(land: str) -> dict[str, dict]:
    out = {}
    file = mortal.REGIONS / f"{land}_wilds.md"
    for title, (line, see, said, live), spots in houses.blocks(file.read_text(encoding="utf-8") if file.exists() else ""):
        town, country, bad, by = line.split(" | ")
        dice = Random(title)
        near = atlas.stands(atlas.towns(land)[town]["at"], dice.randrange(atlas.YEAR) * atlas.SEASON * DAY)  # a camp passes it once a year
        at = atlas.beside(land, near, dice, FAR[int(bad) - 1])
        out[title] = {"title": title, "at": at, "by": by, "town": town, "country": country, "bad": int(bad), "about": see[5:], "said": said[6:], "live": live[6:], "spots": spots}
    return out


def _crews(scene) -> list[dict]:
    """A crew without anybody left to lead it has gone for good."""
    met = scene.world.setting("crews", {})
    return [one for title, one in bands.every(scene.land["key"]).items() if title not in met or met[title]["boss"]]


def _strangers(scene) -> list[dict]:
    ours = {bands.of(one) for one in scene.living}
    return [one for one in _crews(scene) if one["title"] not in ours]


def _near(land: str, at: list, one: dict) -> bool:
    return atlas.way(land, at, one["at"]) / atlas.ROAD <= 60


def _along(scene, start: list, town: dict, beasts_here: list, crews: list) -> list[dict]:
    """Distance to the nearest point of the stretch, including both ends, in kilometres on the ground."""
    sheet = scene.land["map"]
    scale = atlas.scale(scene.land["key"])
    def offset(at):
        return [(b - a) * size * atlas.KM / (100 * scale) for a, b, size in zip(start, at, sheet["size"])]
    x, y = offset(atlas.position(scene.world, town))
    def close(one, km):
        a, b = offset(one["at"])
        part = min(1, max(0, (a * x + b * y) / (x * x + y * y or 1)))
        return hypot(a - part * x, b - part * y) <= km
    return [one for one in beasts_here if close(one, 60)] + [one for one in crews if one["force"] and close(one, 80)]


def _living(scene) -> list[dict]:
    return [one for one in beasts.every(scene.world, scene.land["key"]).values() if "friend" not in one and not beasts.great(one) and not beasts.dead(scene.world, one)]


def _road(scene, town, start, where, living, crews):
    key = scene.land["key"]
    wild = next((title for title in (where, town["title"]) if cities.get(key, title).get("road")), "")
    far = atlas.way(key, start, atlas.position(scene.world, town))
    return far, wild, _along(scene, start, town, living, crews)


def perils(scene, town: dict, how: str, road=None, load=None) -> list[tuple[float, dict]]:
    """Each chance is for the whole way. A carter reckons the same stretch four ways."""
    sheet = scene.land["map"]
    far, wild, along = road or _road(scene, town, atlas.spot(scene), atlas.where(scene).get("title", sheet["town"]), _living(scene), _strangers(scene))
    many, _ = atlas.passage(far, how, region=scene.land["key"])
    land = scene.land["key"]
    scale = atlas.ways(land)[how][4]
    if lanes.every(land):
        guided = lanes.follows(land, how) and lanes.guide(scene, town["title"])
        daily = mortal.region("empire")["map"]["peril"] if guided else sheet["peril"] * scale
        return cargo.patrol(load if road else cargo.watched(scene), how, many) + [(1 - (1 - daily) ** many, {"wild": wild, "along": along})]
    return cargo.patrol(load if road else cargo.watched(scene), how, many) + [(1 - (1 - sheet["peril"] * (3 if wild else 1) * scale) ** many, {"wild": wild})] + [(scale / (8 if "beast" in one else 6), one) for one in along]


def _chance(perils: list) -> float:
    return 1 - prod(1 - chance for chance, _ in perils)


def _reckon(chance: float) -> str:
    many = round(10 * chance)
    if not many:
        return "Hardly anybody is ever stopped there"
    return f"Of ten who go that way, {counted(many)} {'is' if many == 1 else 'are'} stopped"


def _heard(scene, hero=None) -> set[str]:
    return {row["name"] for row in scene.world.rows("SELECT name FROM thing JOIN knows ON thing.id=knows.thing WHERE who=? AND kind='place'", (hero or scene.actor)["id"])}


def _heard_of(scene) -> set[str]:
    towns = {scene.city.get("title"), scene.land["map"]["town"], *scene.actor["data"].get("been", [])}
    met = {row["title"] for row in scene.world.rows("SELECT DISTINCT json_extract(data,'$.band') AS title FROM thing JOIN knows ON thing.id=knows.thing WHERE who=? AND region=? AND kind IN ('person','place')", scene.actor["id"], scene.land["key"])}
    return met | {one["title"] for one in _crews(scene) if one["town"] in towns}


def _known(one, known, heard):
    if "search" in one:
        return "Patrols search travellers along this route."
    if "wild" in one:
        return f"{one['wild']} lies in wild country." if one["wild"] else ""
    if "beast" in one:
        return f"{one['name']}, {one['kind']}, lives at {one['title']}." if one["title"] in known else ""
    return f"{one['title']}: {one['known']}" if one["title"] in heard else ""


def cards(scene, towns: list[dict]) -> list[dict]:
    """Only what this character can account for goes on the card."""
    living, crews, known, heard = _living(scene), _strangers(scene), beasts.known(scene), _heard_of(scene)
    start, where = atlas.spot(scene), atlas.where(scene).get("title", scene.land["map"]["town"])
    all_, load = _crews(scene), cargo.watched(scene)
    sought = {run["end"]: item["name"] for item in scene.items(scene.actor["id"]) if "run" in item["data"] and (run := cargo.run_of(item))["there"] == scene.land["key"]}
    key = scene.land["key"]
    ways, routes = atlas.ways(key), lanes.every(key)
    boat = lanes.boat(scene) if key == "ocean" else None
    for town in towns:
        town["heard"] = [_known(one, known, heard) for one in all_ if one["title"] in heard and one["town"] == town["title"]]
        if goods := sought.get(town["title"]):
            town["heard"].append(f"They search for {goods} on the way in.")
        if town["been"]:
            town["heard"] += groves.card(scene, town["title"])
        if town["here"]:
            continue
        road = _road(scene, town, start, where, living, crews)
        why = [_known(one, known, heard) for _, one in perils(scene, town, "", road, load)]
        town["ways"] = []
        lane = routes.get(town["title"], {})
        guide = lanes.guide(scene, town["title"]) if lane else ""
        if lane:
            where = lane["town"]
            if key in ("desert", "jungle") and "Hidden" in routes[where] and not lanes.guide(scene, where):
                where = "a hidden well" if key == "desert" else "a hidden camp"
            town["heard"].append(f"{guide} knows the road." if guide else f"You do not know the road. Ask for {lane['pilot']} at {where}.")
            if "Hidden" in lane:
                town["heard"].append("Nobody sells passage here. You need somebody who knows the road.")
        for how in reversed(ways):
            if "Hidden" in lane and not lanes.follows(key, how):
                continue
            risks = perils(scene, town, how, road, load)
            unknown = sum(chance if not reason else -chance for (chance, _), reason in zip(risks, why)) > 0
            words = _reckon(_chance(risks)) + ", and nobody can say by what" * (unknown and _chance(risks) >= .05) + "."
            many, fare = atlas.passage(road[0], how, region=key, scene=scene)
            if key == "jungle":
                if not how:
                    words += " Includes a day working the pole for the boat."
                words += " Follow the walking song." if guide else " Without a song you risk fever, hungry ground and the wrong bank."
            if key == "desert":
                words += f" Pack {many + 1} skins of water each, a copper a fill or work at the well."
                words += " The caravan brings a guide." if how == atlas.CARAVAN else " Follow the well song to water." if guide else " Without the song you risk thirst and moving sand."
                if how != atlas.CARAVAN and lanes.wind(scene, many):
                    words += " A screaming wind is due. Take wax and a partner."
            if how == atlas.BOAT:
                words += " The verse makes this as safe as a quiet road." if guide else " Without the verse you can lose your way or strike a reef."
            if how == atlas.OPEN:
                words += " No marks to follow. This is the most dangerous way."
            town["ways"].append({"how": how, "name": ways[how][0], "blocked": lanes.blocked(scene, town["title"], how, boat, fare), "days": many, "wait": how == atlas.CARAVAN, "fare": mortal.coins(fare) if fare else "no fare", "poor": any(each["data"]["coin"] < fare for each in scene.living), "said": words})
        town["why"] = [line for line in why if line and line not in town["heard"]]
    return towns


def page(scene, towns: dict, many: int) -> str:
    living, crews = _living(scene), _strangers(scene)
    start, where = atlas.spot(scene), atlas.where(scene).get("title", scene.land["map"]["town"])
    far = lambda one: atlas.way(scene.land["key"], start, atlas.position(scene.world, one))
    near = sorted(towns.values(), key=far)[:many]
    load = cargo.watched(scene)
    worst = [f"to {town['title']}, {_reckon(chance).lower()}" for town in near if (chance := _chance(perils(scene, town, "", _road(scene, town, start, where, living, crews), load))) >= .3]
    wild = sorted(every(scene.land["key"]).values(), key=far)[:3]
    return "\n".join(filter(None, (("Sailors say: " if scene.land["key"] == "ocean" else "Carters say: ") + "; ".join(worst) + "." if worst else "", "" if scene.out or not wild else "WILD COUNTRY nearby: " + "; ".join(f"{one['title']}, where {SAID[one['bad'] - 1]}" for one in wild) + ". Whoever wants to go in says so, and then the game takes them there.")))


def _place(scene, title: str, about: str, at: list, by: str, **more) -> int:
    world, land = scene.world, scene.land["key"]
    row = roads._same(world, "place", land, title) or world.thing(world.add("place", title, region=land))
    if "at" not in row["data"]:  # a passage may have named it before anybody came
        world.change(row["id"], about=about, place=None, data={"at": at, "by": by, **more})
    return row["id"]


def _camp(scene, crew: dict) -> str:
    """The leaders stay in the world from the first meeting, even if nobody saw the camp."""
    title, about = crew["camp"].split(" | ")
    world, land = scene.world, scene.land["key"]
    place = _place(scene, title, about, crew["at"], beasts.WAYS[crew["country"]], band=crew["title"])
    settles(world, land, place, crew)
    return title


def settles(world, land: str, place: int, crew: dict) -> None:
    """Keep the same leaders, also in camps that were on the map before anybody could join."""
    crews = world.setting("crews", {})
    if crew["title"] in crews:
        return
    row = {"land": land, "camp": place, "done": []}
    for rank, level in (("boss", crew["level"]), ("second", crew["levels"][1])):
        name, looks, secret = crew[rank].split(" | ")
        there = roads._same(world, "person", land, name)
        if not there:
            row[rank] = world.add("person", name, looks, hidden=secret, place=place, region=land, data={"level": level, "path": crew["path"], "dao": mortal.chance.choice(list(dao.aspects())), "band": crew["title"]})
        else:
            row[rank] = None if there["state"] else there["id"]
    row["deputy"] = row["second"]
    if not row["boss"]:
        row.update(boss=row["second"], second=None)
    world.set("crews", crews | {crew["title"]: row})


@lru_cache(maxsize=None)
def _stopped(land: str) -> list[str]:
    return re.findall(r"^- (.+)$", (mortal.REGIONS / f"{land}_stopped.md").read_text(encoding="utf-8"), re.M)


def _people(scene, crew: dict, cover: bool) -> str:
    dice, world, land = mortal.chance, scene.world, scene.land["key"]
    if crew:
        _camp(scene, crew)
        levels = [dice.randint(*crew["levels"]) for _ in range(dice.randint(2, 4))]
        looks, wants = crew["they"], crew["road"]
    else:
        left = world.setting(f"stopped {land}", []) or _stopped(land).copy()
        looks, wants = left.pop(dice.randrange(len(left))).split(" | ")
        world.set(f"stopped {land}", left)
        levels = dice.choices(*danger.FORCED, k=dice.randint(1, 3))
    people = scene.strangers(len(levels))
    names = [person.partition(", ")[0] for person in people]
    name = scene.actor["name"]
    wants = wants.format(who=names[0], name=name)
    new = [(f"{who}, {looks}" if crew or not number else person.rpartition(", ")[0], level) for number, (person, who, level) in enumerate(zip(people, names, levels))]
    threat = danger.comes(scene, {"new": new, "wants": wants, **({"band": crew["title"]} if crew else {})})
    if dice.randrange(10) == 0:
        from . import slips, treasures
        if jade := slips.draw(world, dice, land, "road"):
            treasures.lay(world, jade, threat["who"], land)
    if crew:
        for each in (threat["who"], *threat["with"]):
            scene.learns(each)
        if not crew["force"]:
            pace.begins(scene, {"who": threat["who"]})
            return pace.COMES_WITH.format(matter=wants, name=name, record=f"{crew['title']}: {looks} {', '.join(names)}")
    if not cover:
        scene.party["data"]["threat"] = threat
    who = "; ".join(f"{who}, {danger.stands(level)}" for who, level in zip(names, levels))
    return f"{crew['title'] + ': ' if crew else ''}{looks.rstrip('.')}. There are {counted(len(names))}: {who}. {wants} {COVER.format(name=name) if cover else 'They speak first.'} {BEFORE}{STOP.format(name=name)}"


def _mouth(scene, marks, at):
    one = hidden.new(scene, at)
    hidden.lies(scene, one, at)
    scene.on_go(marks, one["title"])
    return hidden.mouth(scene, one)


def _matter(scene, part, *ends):
    who = mortal.chance.choice(scene.strangers()).rpartition(", ")[0]
    name = scene.actor["name"]
    more = pace.drawn(scene.world, scene.land["key"], name, who.partition(",")[0], part, near={*ends} | atlas.near(scene))
    pace.begins(scene, more)
    return pace.COMES_WITH.format(matter=more["text"], name=name, record=f"{name} has never seen them before: {who}")


def _wayside(scene, town, leaves, at):
    seen = {row["name"] for row in scene.world.rows("SELECT name FROM thing WHERE kind='place'")}
    spots = roads.sights(scene.land, town, leaves)
    for group in [spots, *(one["spots"] for one in sorted(every(scene.land["key"]).values(), key=lambda one: atlas.way(scene.land["key"], one["at"], at)))]:
        if free := [spot for spot in group if spot.partition(": ")[0] not in seen]:
            return mortal.chance.choice(free)
    return f"The {counted(mortal.chance.randint(1, 99))} Mile Post: {mortal.chance.choice(spots)}"


def meets(scene, marks: list[dict], town: dict, leaves: str, how: str) -> str:
    """Roll the whole way, but pay and travel only to the first stop."""
    world, dice, land = scene.world, mortal.chance, scene.land
    days, _ = atlas.passage(atlas.away(scene, town), how, region=land["key"])
    foe = next((one for chance, one in perils(scene, town, how) if hidden.falls(chance)), None)
    if foe and "along" in foe:
        if land["key"] == "desert" and hidden.falls(.4):
            foe = {"dead": True}
        elif land["key"] == "ocean" and hidden.falls(.5):
            foe = {"sea": True}
        elif foe["along"]:
            foe = dice.choice(foe["along"])
    if land["key"] == "jungle" and town["title"] in lanes.every("jungle") and (not foe or "along" in foe):
        if turn := lanes.turn(scene, town, how):
            return crossing.turn(scene, marks, town, leaves, how, turn, lanes.every("jungle")[town["title"]]["Road"])
        rule = dice.choice((jungle.RAIN if jungle.wet(world) else jungle.DRY, *jungle.PERILS))
        return crossing.turn(scene, marks, town, leaves, how, rule + " Show the danger and wait for their answer.", rule, peril=True)
    if land["key"] == "desert" and how != atlas.CARAVAN and town["title"] in lanes.every("desert") and not (foe and "search" in foe):
        wind = lanes.wind(scene, days)
        dry = not lanes.well(scene) and any(not (item := lanes.skins(scene, one)) or item["data"]["water"] < days for one in scene.living)
        if wind or dry or foe and "along" in foe:
            peril, rule = (wind, lanes.QUIET) if wind else (lanes.THIRST, lanes.ROCK)
            if turn := lanes.turn(scene, town, how):
                return crossing.turn(scene, marks, town, leaves, how, f"{peril} {rule} {turn}", f"{rule} {lanes.every('desert')[town['title']]['Road']}")
            return crossing.turn(scene, marks, town, leaves, how, f"{peril} {rule} Show the warning and stop for their decision.", rule, peril=True)
    if (not foe or "sea" in foe) and (turn := lanes.turn(scene, town, how)):
        if foe:
            turn = lanes.hazard(scene)[0] + " " + turn
        return crossing.turn(scene, marks, town, leaves, how, turn, lanes.every(land["key"])[town["title"]]["Road"])
    drift = None
    if not foe and how in (atlas.OPEN, atlas.BOAT) and hidden.falls(1 - (1 - (.3 if how == atlas.OPEN else .15)) ** days):
        drift = mortal.staked(mortal.check(scene.actor, lanes.hand(scene.actor), 16 if how == atlas.OPEN else 13), "to hold the course")
        marks.append({"type": "done", "text": drift["text"]})
        if drift["passed"]:
            drift = None
    mouth = not (foe or drift) and hidden.falls(1 - (1 - ROAD * atlas.ways(land["key"])[how][5]) ** days)
    if foe and "sea" in foe and town["title"] in lanes.every(land["key"]):
        peril, rule = lanes.hazard(scene)
        return crossing.turn(scene, marks, town, leaves, how, f"{peril} {rule} Tell the danger plainly. Stop before anyone acts.", rule, peril=True)
    if not (foe or drift or mouth or hidden.falls(1 - (1 - PASSER) ** days)):
        return ""
    part, who = dice.uniform(.2, .8), listed(scene.living)
    at = [round(here + part * (there - here), 1) for here, there in zip(atlas.spot(scene), atlas.position(scene.world, town))]
    sight = _wayside(scene, town["title"], leaves, at)
    wild = {}
    if drift:
        if hidden.falls(.5):
            water = min((one for one in every(land["key"]).values() if one["country"] == "sea"), key=lambda one: atlas.way(land["key"], at, one["at"]))
            title, about, at = water["title"], water["about"], water["at"]
            wild = {"wild": title}
        else:
            title, about = f"Uncharted reef off {leaves}", "Foam breaks over a shelf of stone on every side."
        sight = f"They lost the course and fetched up at {title}. {about}"
    elif ": " in sight:
        title, about = sight.split(": ", 1)
    else:
        title, about = "", sight
    far, by, went = atlas.sets_out(scene, marks, {"at": at, "by": town["by"]}, how, planned=days)
    went += walking.nights(scene, marks, {"at": at}, far)
    scene.passes((world.now // DAY + far) * DAY + dice.choice((9, 14, 18)) * HOUR)
    world.happened(f"{who} left for {town['title']}.", place=scene.place["id"], region=land["key"], reach="town", about=scene.ids, at=world.now - far * DAY)
    title = title or f"Off {leaves} on day {world.now // DAY + 1}"
    _place(scene, title, about, at, town["by"], **wild)
    scene.on_go(marks, title)
    pace.begins(scene, {})
    if foe and "search" in foe:
        met = cargo.stop(scene, foe["search"], "on the road")
    elif foe and "dead" in foe:
        met = dead.meets(scene, 1, 15)
    elif drift or foe and "sea" in foe:
        met = _matter(scene, "The wild")
    elif foe:
        met = _beast(scene, marks, foe, False) if "beast" in foe else _people(scene, foe if "force" in foe else {}, False)
    elif mouth:
        met = _mouth(scene, marks, at)
    else:
        near = [one for one in _strangers(scene) if not one["force"] and atlas.way(land["key"], at, one["at"]) / atlas.ROAD <= 80]
        met = _people(scene, dice.choice(near), False) if near and hidden.falls(.5) else _matter(scene, "The road", leaves, town["title"])
    return CROSSES.format(who=who, goes="travel" if len(scene.living) > 1 else "travels", leaves=leaves, to=town["title"], by=by, how=went, days=atlas.label(far), when=clock_label(world.now), sight=sight.rstrip("."), met=met)


# A crew's camp


def camps(scene) -> dict[str, dict]:
    """Hearing of the crew does not tell anybody the way there."""
    return {one["name"]: {key: one["data"][key] for key in ("band", "by", "at")} | {"title": one["name"], "about": one["about"]} for one in scene.world.things(
        "kind='place' AND region=? AND json_extract(data,'$.band') IS NOT NULL AND id IN (SELECT thing FROM knows WHERE who=?)", scene.land["key"], scene.actor["id"])}


def cards_of_camps(scene) -> list[dict]:
    out = []
    for name, camp in camps(scene).items():
        crew = bands.every(scene.land["key"])[camp["band"]]
        if crew.get("rim"):
            continue
        boss = scene.world.thing(bands.heads(scene.world, camp["band"])["boss"])
        work = standing.camp(scene, crew) if boss else []
        out.append(camp | atlas.told(scene, camp) | {"here": name == atlas.where(scene).get("title"), "boss": boss and boss["name"], "jobs": [{key: job[key] for key in ("title", "about")} for job in work]})
    return out


def guides(scene, words: str) -> dict:
    crews = scene.world.setting("crews", {})
    if not crews or not crossing._towns(scene):
        return {}
    threat = scene.party["data"].get("threat")
    text = f"{scene.last} {words}"
    return {f"Go with {title}": ("camp", f"{title} come take along follow join boss camp leader chief bring meet work them you", "they take you to their boss, a day away")
            for one in scene.people() if (title := one["data"].get("band")) and crews[title]["boss"]
            and (one["id"] == threat["who"] if threat else title.casefold() in text.casefold() or named(one["name"], text))
            and (threat or not (camp := bands.here(scene)) or camp["title"] != title)}


def brought(scene, marks: list[dict], choice: str) -> str:
    if choice not in guides(scene, choice):
        return ""
    title, world = choice.removeprefix("Go with "), scene.world
    row = bands.heads(world, title)
    camp = world.thing(row["camp"])
    people = [one for one in scene.people() if one["data"].get("band") == title]
    pace.begins(scene, {})
    scene.passes(world.now + DAY)
    for one in scene.living:
        if not world.bond(row["boss"], one["id"]) and row["boss"] != one["id"]:
            world.feels(row["boss"], one["id"], 1, "was brought to camp by our own people")
    scene.on_go(marks, camp["name"])
    for one in people:
        world.change(one["id"], place=camp["id"])
    return BROUGHT.format(people=listed(people), who=listed(scene.living), name=scene.actor["name"], camp=camp["name"], about=camp["about"], title=title, boss=world.thing(row["boss"])["name"])


def arrives(scene, marks, camp, far, by, how):
    scene.on_go(marks, camp["title"])
    crew = bands.every(scene.land["key"])[camp["band"]]
    row = bands.heads(scene.world, camp["band"])
    pace.begins(scene, {})
    if not row["boss"]:
        met = "The camp is empty."
    elif crew["force"] and crew in _strangers(scene) and not any(scene.world.bond(row["boss"], one["id"]) > 0 for one in scene.living):
        met = _people(scene, crew, False)
    else:
        met = crew["they"] + " " + pace.wakes(scene, marks, arrival=True)
    return ARRIVE.format(who=listed(scene.living), camp=camp["title"], title=camp["band"], days=atlas.label(far), by=by, how=how, about=camp["about"], met=met)


# Going out into the wild


def view(scene) -> list[dict]:
    land, known, heard, crews = scene.land["key"], beasts.known(scene), _heard_of(scene), _crews(scene)
    start, here = atlas.spot(scene), atlas.where(scene).get("wild")
    out = []
    closest = {one["title"]: min(every(land), key=lambda title: atlas.way(land, one["at"], every(land)[title]["at"])) for one in crews if one["title"] in heard}
    for wild in sorted(every(land).values(), key=lambda one: atlas.way(land, start, one["at"]))[:MANY]:
        near = [_known(one, known, heard) for one in known.values() if _near(land, wild["at"], one)]
        near += [_known(one, known, heard) for one in crews if closest.get(one["title"]) == wild["title"]]
        out.append({key: wild[key] for key in ("title", "by", "at", "about", "said", "live", "bad")} | atlas.told(scene, wild) | {"here": here == wild["title"], "near": near, "how": SAID[wild["bad"] - 1]})
    return out


def meant(scene, words: str) -> dict:
    low = words.lower()
    target = next((one for one in every(scene.land["key"]).values() if one["title"].removeprefix("The ").lower() in low), None)
    wait = re.search(r"\b(lie in wait|ambush|waylay|rob|hold up|wait .*\b(barge|merchant|cart|ship|caravan|boat))\b", low)
    if not target and not wait and not re.search(r"\b(wilds?|wilderness|countryside|roam|forage|foraging|(go|head|set) (out )?(to |and )?(hunt|explor)\w*|out (to |and )?(hunt|explor)\w*|hunt\w* (for )?(a |some )?(beast|core)s?)\b", low):
        return {}
    if not crossing._towns(scene) or not every(scene.land["key"]):
        return {}
    woods = every(scene.land["key"]).values()
    if wait and "prey" in scene.party["data"]:
        return {}
    if wait and not target:
        ground = "sea" if re.search(r"sea|ship|coast", low) else "water" if re.search(r"river|boat|barge|canal", low) else ""
        near = [one for one in woods if one["country"] == ground] if ground else [one for one in woods if one["country"] not in ("sea", "water")]
        target = min(near or woods, key=lambda one: atlas.away(scene, one))
        if not ground and (town := cargo._town(scene)) and not re.search(r"wild|wood|forest|hill", low):
            target = {"title": f"The road outside {town}"}
    target = target or min(woods, key=lambda one: atlas.away(scene, one))
    when = re.search(rf"\b(\d+|{'|'.join(COUNT | SOME)}) (day|week|fortnight|month)s?\b", low)
    days = min(30, max(1, int((COUNT | SOME).get(when[1], when[1])) * SPANS[when[2]])) if when else 3
    aim = "lie in wait" if wait else next((what for what, said in (("hunt", "hunt"), ("search", "search|look for"), ("gather", "gather|forag")) if re.search(rf"\b({said})", low)), "look around")
    return {f"{target['title']} for {days} days to {aim}": ("roam", f"{target['title']} wild wilds wilderness countryside roam hunt hunting forage foraging explore exploring lie wait ambush waylay rob hold barge merchant cart ship caravan boat", f"go into the wild to {aim} for {atlas.label(days)}")}


def _beast(scene, marks, one, passed):
    name = scene.actor["name"]
    scene.learns(one["beast"])
    if passed:
        says = beasts.reads(scene, marks, one, 0)
        return f"They stand at the edge of {one['title']}. {one['about']} {one['name']} has not noticed them. Show what they read from its trail: {says} They have not seen the beast itself. {STOP.format(name=name)}"
    return f"{one['name']} has found them. {beasts._says(one, 0)} {beasts.notices(scene, one)} Tell how close it is already. Give no warning. {STOP.format(name=name)}"


def _find(scene, marks, wild, aim, passed):
    dice, world, land, at = mortal.chance, scene.world, scene.land["key"], wild["at"]
    if aim == "lie in wait":
        return cargo.wait(scene, wild, passed) or QUIET.format(spot=dice.choice(wild["spots"]))
    if hidden.falls(1 / 6) and (sign := hidden.sign(scene, marks, "They find a sign on the way")):
        return sign
    if hidden.falls(1 / 10):
        nearby = [one for one in groves.every(land).values() if one["country"] == wild["country"] and _near(land, at, one)]
        if nearby:
            return groves.arrive(scene, marks, dice.choice(nearby))
    heard = _heard(scene)
    near = [one for one in _strangers(scene) if _near(land, at, one)]
    camps = [one for one in near if one["camp"].partition(" | ")[0] not in heard]
    plants = [one for title, one in atlas.plants(land).items() if _near(land, at, one) and world.setting("plants", {}).get(title, 0) <= world.now // DAY]
    weights = {"mouth": 12 if aim == "search" else 3, "beast": 18 if aim == "hunt" else 3, "matter": 4, "danger": wild["bad"]}
    sites = walking.around(scene) if aim in ("search", "look around") else []
    if sites:
        weights["site"] = 5
    if camps:
        weights["camp"] = 8 if aim == "search" else 2
    if plants or aim == "gather":
        weights["plant"] = 10 if aim == "gather" else 1
    found = dice.choices(list(weights), list(weights.values()))[0]
    if found == "site":
        return walking.visit(scene, marks, dice.choice(sites))
    if found == "mouth":
        return _mouth(scene, marks, at)
    if found == "beast":
        known = beasts.known(scene)
        living = [one for one in _living(scene) if (one["title"] not in known or "great" in one["build"]) and _near(land, at, one)]
        one = dice.choice(living) if living else beasts._comes(world, scene.land, world.now // DAY, wild=wild)
        scene.on_go(marks, one["title"])
        return _beast(scene, marks, one, passed)
    if found == "danger" and land == "desert" and hidden.falls(.5):
        return dead.meets(scene, *beasts.LEVELS[wild["bad"] - 1], cover=passed)
    if found == "danger":
        return _people(scene, dice.choice([{}, *(one for one in near if one["force"])]), passed)
    if found == "camp":
        crew = dice.choice(camps)
        scene.on_go(marks, _camp(scene, crew))
        about = f"{crew['title']}: {scene.place['name']}. {scene.place['about']} "
        if passed:
            return about + crew["they"] + " " + (COVER + " " + STOP).format(name=scene.actor["name"])
        return about + _people(scene, crew, False)
    if found == "plant" and plants:
        one = dice.choice(plants)
        _place(scene, one["title"], one["about"], one["at"], one["by"])
        scene.on_go(marks, one["title"])
        return f"They stand before {one['plant']}. {one['about']} {one['takes']} It has not been taken. {STOP.format(name=scene.actor['name'])}"
    spot = dice.choice(wild["spots"])
    scene.on_go(marks, *spot.split(": ", 1))
    return spot + " " + (_matter(scene, "The wild") if found == "matter" else STOP.format(name=scene.actor["name"]))


def roam(scene, marks: list[dict], chosen: str) -> tuple[dict | None, str]:
    """One roll for the whole stay. On the first day something turns up, stop there."""
    if not crossing._towns(scene):
        return None, ""
    title, days, aim = re.fullmatch(r"(.+) for (\d+) days to (.+)", chosen).groups()
    land, world, actor = scene.land["key"], scene.world, scene.actor
    if roadside := title.startswith("The road outside "):
        town = title.removeprefix("The road outside ")
        at = atlas.beside(land, atlas.spot(scene), Random(title), (5, 15))
        landward = [one for one in cargo.every(land, "prey").values() if (one["country"] in ("water", "sea")) == (land == "ocean")]
        country = min(landward, key=lambda one: atlas.way(land, at, atlas.position(scene.world, atlas.towns(land)[one["town"]])))["country"] if landward else "open"
        wild = {"title": title, "town": town, "at": at, "by": "along the road", "country": country, "bad": 1, "about": f"The road carries goods in and out of {town}.", "spots": roads.sights(scene.land, town)}
    else:
        wild = every(land)[title]
    way = ""
    if atlas.where(scene).get("wild") != title:
        far, by, went = atlas.sets_out(scene, marks, wild, "")
        _place(scene, title, wild["about"], wild["at"], wild["by"], wild=title)
        scene.passes(world.now + far * DAY)
        scene.on_go(marks, title)
        way = f"The way there took {atlas.label(far)}, {by}. {went}"
    pace.begins(scene, {})
    skill = max(("Survival", "Stealth") if aim == "lie in wait" else ("Survival", "Nature", "Perception"), key=lambda each: mortal.able(actor, each)[2])
    roll = mortal.staked(mortal.check(actor, skill, 10 + 2 * wild["bad"]), f"to {aim} in {title}")
    many = min(30, max(1, int(days)))
    found = next((day for day in range(1, many + 1) if hidden.falls(1 / (3 if roll["passed"] else 4))), 0)
    scene.passes(world.now + (found or many) * DAY)
    earned = YIELDS * wild["bad"] * (found or many) if roll["passed"] and aim in ("hunt", "gather") else 0
    if earned and land == "jungle":
        jungle.share(scene, marks, actor, "for sharing the catch")
        way += " They shared what they gathered for a twist of salt."
        earned = 0
    if earned:
        scene.on_coin(marks, actor["name"], f"+{earned} CC", f"for what they brought out of {title}")
    met = _find(scene, marks, wild, aim, roll["passed"]) if found else QUIET.format(spot=mortal.chance.choice(wild["spots"]))
    return roll, (WAIT if roadside else ROAMS).format(**wild, who=listed(scene.living), aim=aim, way=way, days=atlas.label(found or many), when=clock_label(world.now), met=met, sold=SOLD.format(name=actor["name"], coins=mortal.coins(earned)) if earned else "")
