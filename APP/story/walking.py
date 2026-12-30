"""Off the high road, a day at a time. On it, the places where the travellers sleep."""
from math import atan2, ceil, hypot, pi
import re

from . import ages, atlas, country, courses, great, hidden, jungle, lanes, mortal, pace, sagas, standing, tangles, treasures, wilds
from .world import COUNT, DAY, clock_label, listed

POINTS = dict(zip("north northeast east southeast south southwest west northwest".split(),
                  ((0,-1), (1,-1), (1,0), (1,1), (0,1), (-1,1), (-1,0), (-1,-1))))
WALK = "({who} set out from {start} {how}. They passed through {ground}. It is {when}. {met})"
ARRIVE = "They have come to {title}. Show what they see there, including the marks in the stone. Stop before they act."
WORK = "({name} spends four hours helping the people of {title} get what they lack: {lacks}. {trouble}. {result} Tell how it went.)"

OFF = " {} lies off the road, hours away on foot."
SETS_OUT = """You read what goes on around somebody in a story and what they do next, and answer one question: do they leave now for a march of hours or days across open country, YES or NO? NO if it is only something close by, like a gate, a bridge or a house at the edge of the town, and NO if they only ask or talk about the way.

""" + "\n\n".join(f"What goes on: {goes}\nWhat they do: {does}\nAnswer: {answer}" for goes, does, answer in (
    ("The smith's shutters are down. His boy says he has gone to the quarry.", "I walk north for four days", "YES"),
    ("The smith's shutters are down. His boy says he has gone to the quarry.", "I go to the east gate and ask the guards who left this morning", "NO"),
    ("\"She waits under the first bridge on the south road,\" says the innkeeper, \"half a mile downhill.\"", "I walk down to the first bridge on the south road and call her name", "NO"),
    ("\"She waits under the first bridge on the south road,\" says the innkeeper, \"half a mile downhill.\"", "I leave them to it and head south over the fields until I find people", "YES"),
    ("The ferry does not cross before morning.", "I follow the river upstream", "YES"),
    ("The ferry does not cross before morning.", "I follow the river as far as the washing place and look for the boy", "NO"),
    ("An old woman points her stick at the hills. There is smoke over them.", "I ask her who lives north of the hills and whether one can go there on foot", "NO"),
    ("An old woman points her stick at the hills. There is smoke over them.", "I thank her and set out for the hills in the north", "YES"),
    ("The clerk rolls up the list and yawns. The Widow's Kiln lies off the road, hours away on foot.", "I walk back to the Widow's Kiln", "YES"),
    ("The clerk rolls up the list and yawns. The Widow's Kiln lies off the road, hours away on foot.", "I tell him about the Widow's Kiln and go to bed", "NO"),
    ("Two porters fight over a jar in the south hall.", "I wait until they have finished and go to the north hall", "NO")))


def direction(land, start, at):
    w, h = country.size(land)
    return list(POINTS)[round(4 * atan2((at[0]-start[0])*w, (start[1]-at[1])*h) / pi) % 8]


def free(scene):
    return (scene.rank == "waiting" or standing.of(scene)) and not (scene.leads or scene.stays or great.busy(scene)) and country.kinds(scene.land["key"])


def trail(scene, at):
    key = scene.land["key"]
    i, j = country.cell(key, at)
    for hero in scene.living:
        hero["data"].setdefault("trail", {}).setdefault(key, {})[f"{i} {j}"] = country.terrain(key, i, j)


def visit(scene, marks, site, stop=True):
    place = country.changes(scene.world, site["land"], *site["site"], {})
    if stop:
        scene.on_go(marks, place["name"])
        pace.begins(scene, {})
    else:
        scene.world.learns(scene.ids, place["id"])
        ages.observe(scene, marks, site)
    trail(scene, site["at"])
    if not stop:
        return place["name"]
    return ARRIVE.format(title=place["name"]) if site["ages"] else f"They have come to {place['name']}. {place['about']}"


def nights(scene, marks, town, many):
    land, start = scene.land["key"], atlas.spot(scene)
    if many < 2 or not country.kinds(land):
        return ""
    end = atlas.position(scene.world, town, scene.world.now + many * DAY)
    seen, stops = {tuple(scene.place["data"].get("site", ()))}, []
    for day in range(1, many):
        at = [a + (b-a)*day/many for a,b in zip(start,end)]
        trail(scene, at)
        site = next((s for s in country.near(scene.world, land, at, 30) if tuple(s["site"]) not in seen and not s.get("shut")), None)
        if site:
            name = visit(scene, marks, site, False)
            seen.add(tuple(site["site"]))
            stops.append(name + (" (empty)" if not site["souls"] else ""))
    return " Nights on the way: " + ", ".join(stops) + "." if stops else ""


def around(scene, sights=False):
    land, at = scene.land["key"], atlas.spot(scene)
    if not free(scene) or jungle.barred(scene, ""):
        return []
    places = country.sights(scene.world, land, at) if sights else country.near(scene.world, land, at, atlas.FOOT)
    nearby = {tuple(one["site"]): one for one in places}
    site = scene.place["data"].get("site")
    for entry in tangles.journal(scene.actor):
        if entry["land"] == land and entry["site"] == site:
            for key in entry["ways"]:
                nearby[tuple(key)] = country._one(scene.world, land, tuple(key))
    return [one for one in nearby.values() if country.km(land, at, one["at"]) > .01]


def known(scene):
    """The places off the road that they have been to or slept at, by name."""
    rows = scene.world.things("kind='place' AND region=? AND id!=? AND json_extract(data,'$.site') IS NOT NULL AND id IN (SELECT thing FROM knows WHERE who=?)", scene.land["key"], scene.place["id"], scene.actor["id"])
    return {row["name"]: row["data"]["site"] for row in rows}


def choice(one):
    return " ".join(map(str, one["site"]))


def price(scene, item, site):
    words = item["name"].lower().split()
    cost = treasures.price(item) * next((times for ware, times in site.get("price", {}).items() if ware in words), 1)
    return sagas.prices(scene)(item["name"], cost)


def offers(scene, site):
    if not site or not free(scene):
        return {}
    out = ages.ways(scene, site)
    if site["souls"]:
        data = scene.world.thing(site["id"])["data"]
        if site["land"] == "jungle":
            if not site.get("helped"):
                out["help"] = f"Help them get {site['lacks']} for a share of their stores"
            return out
        if not site.get("helped"):
            out["help"] = f"Help them get {site['lacks']} for {mortal.coins(pay(site))}"
        item = scene.world.thing(data["goods"])
        if item["holder"] == data["keeper"] and not item["state"]:
            out["buy"] = f"Buy {item['name']} for {mortal.coins(price(scene, item, site))}"
    return out


def pay(site):
    return 5 if site["souls"] < 100 else 10


def page(scene):
    if not (site := country.here(scene)):
        return ""
    actions = offers(scene, site)
    if "help" in actions and site["land"] != "jungle":
        actions["help"] = f"Pay for the work: {mortal.coins(pay(site))}"
    speaker = None
    if site["souls"]:
        local = scene.world.thing(site["id"])["data"]["residents"]
        here = {one["id"]: one["name"] for one in scene.people()}
        speaker = next((here[who] for who in local if who in here), "")
    return "\n".join(filter(None, (country.card(site, speaker), ages.page(scene, site), ". ".join(actions.values()))))


def view(scene, heard):
    land, at = scene.land["key"], atlas.spot(scene)
    known = {row["id"] for row in heard}
    pointed = [key for entry in tangles.journal(scene.actor) if entry["land"] == land for key in entry["ways"]]
    rows = country.ground(land) if country.kinds(land) else []
    seen = [dict(name=p["name"], kind=data["kind"], empty=not data["souls"], at=data["at"]) for p in heard
            if p["region"] == land and (data := p["data"].get("country")) and "site" in p["data"]]
    places = []
    for one in around(scene, sights=True):
        distance = country.km(land, at, one["at"])
        places.append(dict(key=choice(one), name=one["title"] if one.get("id") in known or one["site"] in pointed else one["looks"],
                           direction=direction(land, at, one["at"]), hours=ceil(8*distance/atlas.FOOT)))
    site = country.here(scene)
    signs = [layer["see"] + (" " + ages.every(land)[layer["key"]]["signs"][layer["sign"]][1] if ages.known(scene.actor, land, layer["key"]) else "") for layer in site.get("ages", [])]
    return dict(around=places, sites=seen, signs=signs, actions=offers(scene, site), sleep=bool(site.get("souls")), stones=ages.journal(scene.actor), findings=tangles.journal(scene.actor),
                grid=[len(rows[0]) if rows else 0, len(rows)], trail=scene.actor["data"].get("trail", {}).get(land, {}))


def meant(scene, words, ask):
    if not free(scene):
        return
    low = re.sub(r"\b(north|south)[ -](east|west)\b", r"\1\2", words.lower())
    if re.search(r"\b(ask|teach|learn)\b.*\b(history|old stones|past of|old ages|ruins)\b", low):
        if any(one["name"] in courses.read(scene.land["house"]) for one in scene.people()):
            return "local", "history " + words
    if site := country.here(scene):
        for action, label in offers(scene, site).items():
            if label.lower() in low or action == "help" and re.search(r"\b(help them|take the job|do the work)\b", low):
                return "local", action
            if action.startswith("search") and re.search(r"\b(search|look for|follow|examine)\b.*\b(mark|stones?|stairs?|way down|sign)\b", low):
                return "local", action
            if action.startswith("teach") and re.search(r"\b(ask|learn)\b.*\b(marks?|sign|stones?|history)\b", low):
                return "local", action
    if re.search(r"\b(walk|trek|hike|follow|go|head|set out|until|to the|row)\b", low) and (goal := _toward(scene, low)) and ask(SETS_OUT, f"What goes on: {' '.join(scene.last.split()[-60:])}{goal[1]}\nWhat they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES":
        return "walk", goal[0]


def _toward(scene, low):
    """The direction, the river or the place off the road that these words name, as ``walk`` takes it, and what is to be known of it."""
    river = re.search(r"\b(up|down|along|follow) (the )?river\b", low)
    point = next((word for word in POINTS if re.search(rf"\b{word}\b", low)), "")
    if (river or point) and not any(title.lower() in low for title in atlas.towns(scene.land["key"])):
        when = re.search(rf"\b(\d+|{'|'.join(COUNT)}) days?\b", low)
        seek = bool(re.search(r"\b(people|village|someone|inhabited)\b", low))
        days = int(COUNT.get(when[1], when[1])) if when else 30 if seek else 1
        return f"{point or ('upstream' if river[1] == 'up' else 'downstream')} {min(30, days)} {int(seek)}", ""
    for one in around(scene):
        if one["title"].lower() in low or one["looks"].lower() in low:
            return choice(one), OFF.format(one["title"])
    for title, key in known(scene).items():
        if title.lower() in low:
            return " ".join(map(str, key)), OFF.format(title)


def _step(land, at, point, visited):
    w, h = country.size(land)
    def go(dx, dy):
        step = atlas.FOOT / hypot(dx, dy)
        return [at[0] + step*dx/w, at[1] + step*dy/h]
    if point in POINTS:
        return go(*POINTS[point])
    # Keep to the next stretch of water. Of two arms prefer the one towards the hills upstream.
    def score(spot):
        i, j = country.cell(land, spot)
        soil = country.terrain(land, i, j)
        high = sum(country.terrain(land, i+x, j+y) in "mh^" for x,y in POINTS.values())
        return (soil != "x" and soil != "~", (i,j) not in visited, soil == "=", high if point == "upstream" else -high, -spot[1] if point == "upstream" else spot[1])
    return max((go(*move) for move in POINTS.values()), key=score)


def walk(scene, marks, text):
    if not free(scene):
        return ""
    world, land, at, start = scene.world, scene.land["key"], atlas.spot(scene), scene.place["name"]
    goal = next((s for s in around(scene) if choice(s) == text), None) or next((country._one(world, land, tuple(key)) for key in known(scene).values() if " ".join(map(str, key)) == text), None)
    site, seek = None, 0
    if goal:
        if goal.get("shut") and goal["road"]:
            return "(The road is shut. They must go round on foot across the open ground.)"
        point, days = direction(land, at, goal["at"]), max(1, ceil(country.km(land, at, goal["at"]) / atlas.FOOT))
    else:
        point, days, seek = text.split()
        if point.isdigit():
            return ""
        days, seek = int(days), int(seek)
    visited, ground, met = set(), [], ""
    trail(scene, at)
    for day in range(days):
        visited.add(country.cell(land, at))
        if goal:
            part = 1 / (days - day)
            target = [a + (b-a)*part for a,b in zip(at, goal["at"])]
            site = goal if day + 1 == days else None
        else:
            target = _step(land, at, point, visited)
        soil = country.terrain(land, *country.cell(land, target))
        if goal and soil in "x~" and not site:  # they go round it
            at = target
            ground.append("a long way round")
            if land != "desert":
                scene.passes(world.now + DAY)
            continue
        if soil == "x" or soil == "~" and (land != "ocean" or not lanes.boat(scene)):
            met = "The way ends at the water." if soil == "~" else "They have reached the border."
            break
        if not goal and (seek or day+1 == days):
            site = next((one for one in country.near(world, land, target, 18) if (one["souls"] or not seek) and
                         country.km(land, one["at"], at) > 2 and (one["ground"] != "~" or lanes.boat(scene))), None)
        target = site["at"] if site else target
        ground.append(country.GROUND[country.terrain(land, *country.cell(land, target))])
        distance = country.km(land, at, target)
        at = target
        trail(scene, at)
        if land == "desert":
            pass  # there the hours, the water and the heat are counted together, below
        elif goal and days == 1:
            scene.on_time(marks, f"{ceil(8*distance/atlas.FOOT)} hours")
        else:
            scene.passes(world.now + DAY)
        site_danger = site["danger"] if site else 1 + int(country.cell(land, at) not in country.routes(land)[0])
        if hidden.falls(scene.land["map"]["peril"] * site_danger):
            foes = [one for one in wilds._living(scene) + wilds._strangers(scene) if wilds._near(land, at, one)]
            foe = mortal.chance.choice(foes) if foes else {}
            met = "danger"
            break
        if site:
            break
    if not ground:
        return f"({met} They have not left.)"
    hours = ceil(8 * distance / atlas.FOOT) if goal and days == 1 else 8 * len(ground)
    water = lanes.sand(scene, marks, hours, days) if land == "desert" else ""
    if site:
        arrival = visit(scene, marks, site)
    else:
        title = f"Camp on the {ground[-1]} on day {world.now // DAY + 1}"
        wilds._place(scene, title, f"Open country, {len(ground)} days out from {start}.", at, "on foot", camp=True)
        scene.on_go(marks, title)
        pace.begins(scene, {})
        arrival = "They make camp here."
    if land == "jungle" and (not site or not site["souls"]):
        arrival += " The empty sleeping nets hang high in the forks. The earth under them has swallowed half a pole."
    if met == "danger":
        met = wilds._beast(scene, marks, foe, False) if "beast" in foe else wilds._people(scene, foe, False)
    return WALK.format(who=listed(scene.living), start=start, how=f"{point} for {atlas.label(len(ground))}" if (not goal or days > 1) and not water else f"{point} for {hours} hours on foot",
                       ground=", then ".join(dict.fromkeys(ground)), when=clock_label(world.now), met=" ".join(filter(None, (water, arrival, met))))


def local(scene, marks, action):
    site = country.here(scene)
    if action.startswith("history "):
        if lesson := ages.study(scene, action[8:]):
            scene.on_time(marks, "2 hours")
            return None, f"(Two hours with the teacher. {lesson})"
        return None, "(The teacher has nothing more to tell them.)"
    if action not in offers(scene, site):
        return None, ""
    if action == "buy":
        item = scene.world.thing(scene.world.thing(site["id"])["data"]["goods"])
        cost = price(scene, item, site)
        if cost > scene.actor["data"]["coin"]:
            return None, "(They have too little money for it.)"
        scene.on_coin(marks, scene.actor["name"], f"-{cost} CC", item["name"])
        scene.hand(marks, item, scene.actor)
        scene.on_time(marks, "20 minutes")
        return None, f"({scene.actor['name']} bought {item['name']}. {item['about']})"
    if action == "help":
        hero, fee = scene.actor, pay(site)
        skill = max(("Survival", "Investigation", "Persuasion"), key=lambda name: mortal.able(hero, name)[2])
        roll = mortal.staked(scene.check(skill, 10 + site["danger"]), f"to help the people of {site['title']}")
        scene.on_time(marks, "4 hours")
        if roll["passed"]:
            if site["land"] == "jungle":
                item = scene.world.thing(scene.world.thing(site["id"])["data"]["goods"])
                scene.hand(marks, item, hero)
                country.changes(scene.world, site["land"], *site["site"], {"helped": True})
                return roll, WORK.format(**site, name=hero["name"], result=f"They give {item['name']} in thanks")
            scene.on_coin(marks, hero["name"], f"+{fee} CC", "for the work")
            country.changes(scene.world, site["land"], *site["site"], {"helped": True})
        return roll, WORK.format(**site, name=hero["name"], result=f"They got it and paid {mortal.coins(fee)}." if roll["passed"] else "They still lack it. No pay.")
    return None, f"({ages.find(scene, marks, site, action)})"
