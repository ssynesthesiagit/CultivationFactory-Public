"""People whose journeys continue whether or not a party is there."""
from bisect import bisect_right
from functools import cache, lru_cache
from random import Random
import re
from typing import NamedTuple

from . import arts, atlas, crossing, dao, families, fight, great, houses, jungle, lanes, lessons, manuals, mortal, pace, powers, purse, sagas, scars, slips, standing, treasures, wilds
from .world import COUNT, DAY, GONE, named

YEAR = atlas.SEASON * atlas.YEAR
SHELF = manuals.HERE / "walkers"


@cache
def every():
    out = {}
    for file in sorted(SHELF.glob("*.md")):
        for head, rows, _ in houses.blocks(file.read_text()):
            name, alias, role, strength = head.split(" | ")
            level, path = strength.split()
            pairs = [line.split(": ", 1) for line in rows]
            p = dict(pairs)
            way = [stop.rsplit(" ", 1) for stop in p["Way"].split(" > ")]
            out[name] = dict(p, name=name, alias=alias, role=role, level=int(level), path=path,
                             way=[(where, int(days)) for where, days in way],
                             tracks=[v for k, v in pairs if k == "Trace"],
                             offers=dict(v.split(" | ", 1) for k, v in pairs if k == "Gives"))
    return out


class Leg(NamedTuple):
    start: int
    leave: int
    arrive: int
    index: int
    here: str
    there: str


def distance(world, start, end, day):
    land, town = start.split(", ", 1)
    other, goal = end.split(", ", 1)
    a, b = (atlas.position(world, atlas.towns(key)[title], day * DAY) for key, title in ((land, town), (other, goal)))
    if land == other:
        return atlas.passage(atlas.way(land, a, b), "", region=land)[0]
    return atlas.days(atlas.way(land, a) + atlas.over(land, other), atlas.TRAIN if "desert" in (land, other) else atlas.RIDE) + atlas.passage(atlas.way(other, b), "", region=other)[0]


@lru_cache(256)
def visits(world, name, began, anchor):
    way = every()[name]["way"]
    if anchor:
        return [anchor]
    dice = Random(f"{world.seed} {name}")
    i = dice.randrange(len(way))
    here, days = way[i]
    return [(began - dice.randrange(days + distance(world, here, way[(i + 1) % len(way)][0], began)), i)]


def leg(world, name, began, day, data):
    way = every()[name]["way"]
    anchor = tuple(data.get("start", ()))
    if anchor and day < anchor[0]:
        arrive, i, leave, origin, start = anchor
        return Leg(start, leave, arrive, i - 1, origin, way[i][0])
    stops = visits(world, name, began, anchor[:2])
    while stops[-1][0] <= day:
        start, i = stops[-1]
        here, days = way[i]
        j = (i + 1) % len(way)
        stops.append((start + days + distance(world, here, way[j][0], start + days), j))
    k = bisect_right(stops, (day, len(way))) - 1
    (start, i), (arrive, j) = stops[k:k + 2]
    return Leg(start, start + way[i][1], arrive, i, way[i][0], way[j][0])


def people(world):
    return {one["name"]: one for one in world.things("id IN (SELECT value FROM json_each((SELECT value FROM setting WHERE key='walkers')))")}


def later(p, days):
    return p["Year 3"] if days >= 3 * YEAR else p["Year 1"] if days >= YEAR else ""


def about(p, days):
    return f"{p['role']}. {p['Looks']} {later(p, days)}".strip()


def person(world, p, place, region, day):
    name = p["name"]
    data = dict(walker=True, level=p["level"], age=int(p["role"].rsplit(", ", 1)[1]))
    if p["level"]:
        data.update(path=next(path for path in dao.PATHS if path.lower().startswith(p["path"])),
                    dao=Random(f"{world.seed} {name}").choice(list(dao.aspects())))
    who = world.add("person", name, about(p, day - world.setting("began")), region=region, place=place, data=data, at=day * DAY)
    world.set("walkers", [*world.setting("walkers", []), who])
    return world.thing(who)


def news(world, where, day, text):
    world.happened(text, place=sagas._place(world, where), region=where.split(", ")[0], reach="town", at=day * DAY)


def advance(world, until):
    today, began = until // DAY, world.setting("began")
    if began is None:
        return
    first = world.now // DAY + 1
    if today < first:
        return
    if first == began + 1:
        first = began
    known, crossed = people(world), world.setting("crossed walkers", [])
    for day in range(first, today + 1):
        present = {}
        for name, p in every().items():
            who = known.get(name)
            if who and who["state"] in GONE:
                continue
            data = who["data"] if who else {}
            trip = leg(world, name, began, day, data)
            here = day < trip.leave
            if day - began == 3 * YEAR and p["Year 3"].startswith("dead | "):
                die(world, known, name, trip.here, day, p["Year 3"][7:])
                continue
            if who and day - began in (YEAR, 3 * YEAR):
                world.change(who["id"], about=about(p, day - began))
            if here:
                present[name] = trip.here
                if p["level"] > 25 and day in (trip.start, began):
                    news(world, trip.here, day, f"{name}, {p['alias']}, has come to town. {p['Looks']}")
            if day == trip.start and day > began:
                for parcel, destination in list(data.get("parcels", {}).items()):
                    if destination == trip.here:
                        world.change(int(parcel), "Delivered", holder=sagas._place(world, destination), region=destination.split(", ")[0])
                        del data["parcels"][parcel]
                        world.change(who["id"], data=data)
                if deeds := data.pop("word", {}):
                    news(world, trip.here, day, " ".join(deeds.values()))
                    world.change(who["id"], data=data)
            if who and day > began and (day in (trip.start, trip.leave) or not here and who["place"]):
                who.update(place=sagas._place(world, trip.here) if here else None, region=trip.here.split(", ")[0])
                world.change(who["id"], place=who["place"], region=who["region"])
        for name, where in list(present.items()):
            other, text = every()[name]["Cross"].split(" | ", 1)
            if name == other or name not in present or name in crossed or present.get(other) != where:
                continue
            crossed.append(name)
            world.set("crossed walkers", crossed)
            news(world, where, day, text)
            if re.search(r"\b(kills?|dies?|dead|drowns?|fatal|death|slain|hillside comes loose)\b", text, re.I):
                dice = Random(f"{world.seed} {name} {other}")
                if dice.randrange(2):
                    victim = dice.choice([name, other])
                    die(world, known, victim, where, day, text)
                    del present[victim]


def die(world, known, name, where, day, why):
    who = known.get(name) or person(world, every()[name], sagas._place(world, where), where.split(", ")[0], day)
    known[name] = who
    who["state"] = "dead"
    world.change(who["id"], state="dead", place=sagas._place(world, where), region=where.split(", ")[0])
    world.note(who["id"], why, "change", at=day * DAY)
    world.bodies.end(who)
    news(world, where, day, f"{name} died. {why}")


def nearby(scene, road=""):
    world, land = scene.world, scene.land["key"]
    day, began, known = world.now // DAY, world.setting("began"), people(world)
    here = f"{land}, {families.town(scene)}"
    for name, p in every().items():
        who = known.get(name, {})
        if who.get("state") in GONE:
            continue
        data = who.get("data", {})
        trip = leg(world, name, began, day, data)
        if road:
            if trip.leave <= day and trip.here == road and trip.there == here:
                yield p, trip, "Road"
        elif (trip.here == here and day < trip.leave) or (day >= trip.leave and who.get("place") == scene.place["id"]):
            yield p, trip, "Here"
        elif trip.here == here and 0 <= day - trip.leave < 3:
            yield p, trip, "Trace"
        elif here in (trip.there, p["way"][(trip.index + 2) % len(p["way"])][0]):
            yield p, trip, "Word"


def portrait(scene, p, trip):
    world, name = scene.world, p["name"]
    changed = later(p, world.now // DAY - world.setting("began"))
    known = people(world).get(name, {}).get("data", {}).get("met", {})
    party = str(scene.party["id"])
    again = p["Again"].replace("{name}", scene.actor["name"]) + " " + known[party] if party in known else ""
    notice = "Everyone here notices. " if p["level"] > 25 else ""
    return f"{notice}{name}, {p['alias']} ({p['role']}, level {p['level']} {p['path']}). {p['Looks']} {p['Does']} {changed} {again} Next: {trip.there}."


def page(scene):
    if scene.leads or great.busy(scene) or {"fight", "threat", "market", "prey"} & scene.party["data"].keys():
        return ""
    choices = list(nearby(scene))
    if not choices:
        return ""
    p, trip, kind = max(choices, key=lambda row: (row[2] == "Here", row[2] == "Trace", named(row[0]["name"], scene.last), row[0]["level"] > 25))
    if kind == "Here":
        return "In passing, if there is room: " + portrait(scene, p, trip)
    if kind == "Trace":
        return Random(f"{scene.world.seed} {p['name']} {trip.leave}").choice(p["tracks"])
    return "Rumour only: " + p["Word"]


def meet(scene, p):
    world = scene.world
    who = people(world).get(p["name"]) or person(world, p, scene.place["id"], scene.land["key"], world.now // DAY)
    if who["place"] != scene.place["id"]:
        world.change(who["id"], place=scene.place["id"], region=scene.land["key"])
    world.learns(scene.ids, who["id"])
    if str(scene.party["id"]) not in who["data"].setdefault("met", {}):
        who["data"]["met"][str(scene.party["id"])] = ""
        world.change(who["id"], data=who["data"])
    return who


def resident(scene, name):
    if name in every() or any(p["alias"] == name for p in every().values()):
        here = next((p for p, _, kind in nearby(scene) if kind == "Here" and name in (p["name"], p["alias"])), None)
        return meet(scene, here) if here else people(scene.world).get(name)


def road(scene, marks, town, way):
    world, land = scene.world, scene.land["key"]
    title = town["title"]
    for p, trip, _ in nearby(scene, f"{land}, {title}"):
        far = atlas.passage(atlas.away(scene, town), way, region=land)[0]
        left = trip.arrive - world.now // DAY
        fraction = left / (far + trip.arrive - trip.leave)
        at = [a + (b - a) * fraction for a, b in zip(atlas.spot(scene), atlas.position(world, town))]
        days = int(far * fraction)
        if days:
            scene.passes(world.now + days * DAY)
        place = f"On the road from {trip.there.split(', ', 1)[1]} to {title}"
        wilds._place(scene, place, place, at, town["by"])
        scene.on_go(marks, place)
        pace.begins(scene, {})
        intro = portrait(scene, p, trip)
        meet(scene, p)
        return f"Still on the way to {title}. {intro} " + p["Road"].replace("{name}", scene.actor["name"])


JUDGE = """Does the player approach one of these travellers or take up their offer? NO for a passing mention or anything else.
Answer WALK number meet for conversation, along to go with them to their next stop, attack for violence, or the offered verb
only when the player actually accepts the price or does what is asked. For services append | subject | town | payment.
Subject is the exact thing sold, repaired or carried, Letter: and its text, or the foe to fight against. Town is for delivery.
Payment is the exact item handed over, promise and what they owe if deferred, or done for work already performed.
Use - for cash or empty fields.
For getting a traveller to stay longer, answer WALK number wait | number of extra days agreed."""


def meant(scene, words, ask):
    choices = []
    for p, trip, kind in nearby(scene):
        if kind == "Here" and (named(p["name"], words) or named(p["alias"], words) or
                               lessons._nouns(words) & lessons._nouns(p["Looks"] + " " + p["role"] + " " + p["alias"]) or
                               named(p["name"], scene.last) and re.search(r"\b(her|him|them|you|follow|together)\b", words, re.I)):
            choices.append((p, trip))
    if not choices:
        return
    lines = [f"{i}. {p['name']}, {p['alias']}. {p['Looks']} Next {trip.there}. {p['offers']}" for i, (p, trip) in enumerate(choices)]
    reply = ask(JUDGE, "\n".join([*lines, f"Carrying: {', '.join(i['name'] for i in scene.items(scene.actor['id']))}",
                                  f"Last: {scene.last}", f"Player: {words}", "Answer:"]), r'root ::= "NO" | "WALK " [0-9]+ " " [a-z]+ (" | " [^\n]+)?')
    if (m := re.fullmatch(r"WALK (\d+) (\w+)(?: \| (.+))?", reply.strip())) and int(m[1]) < len(choices):
        p, trip = choices[int(m[1])]
        if m[2] in ("meet", "along", "attack", *p["offers"]) or m[2] == "wait" and re.fullmatch("[1-9][0-9]?", m[3] or ""):
            return "walker", (p, trip, words, m[2], *((m[3] or "").split(" | ") + ["", ""])[:3])


def sent(scene, who, where):
    """A traveller sent on ahead resumes the circuit at that stop."""
    if not who["data"].get("walker"):
        return False
    world, day = scene.world, scene.world.now // DAY
    p, data = every()[who["name"]], who["data"]
    trip = leg(world, p["name"], world.setting("began"), day, data)
    for i, (stop, _) in enumerate(p["way"]):
        if where == stop.split(", ", 1)[1] and stop != trip.here:
            data["start"] = [day + distance(world, trip.here, stop, day), i, day, trip.here, trip.start]
            world.change(who["id"], data=data, place=None)
            return True
    return False


def price(text):
    if m := re.search(r"\b(\d+|\w+) (coppers?|silver|gold|CC|ST|GT)\b", text, re.I):
        amount = int(m[1]) if m[1].isdigit() else COUNT.get(m[1].lower(), 0)
        return amount * {"SILVER": 10, "GOLD": 100, **mortal.COINS}.get(m[2].upper(), 1)
    return 0


def lesson(p):
    text = p["offers"]["teach"]
    moves = list(manuals.library.techniques().values())
    eligible = [m for m in moves if m["cl"] <= max(1, p["level"])]
    Random(p["name"]).shuffle(eligible)
    words = lessons._nouns(text)
    return max(eligible, key=lambda m: (m["name"] in text, len(words & lessons._nouns(m["name"] + " " + m["says"]))))


def journey(scene, marks, trip, name):
    land, title = trip.there.split(", ", 1)
    left = trip.arrive - scene.world.now // DAY
    start = families.town(scene)
    told = f"With {name} all the way, reaching {title} in {left} days. "
    if land != scene.land["key"]:
        if trip.leave > scene.world.now // DAY:
            scene.passes(trip.leave * DAY)
        route = next(key for key, row in crossing.every(scene).items() if row["to"] == land)
        told += crossing.go(scene, marks, route)
        if scene.land["key"] != land or families.town(scene) == title:
            return told
    town = crossing._towns(scene)[title]
    if "Hidden" in lanes.every(land).get(title, {}):
        lanes.learn(scene.actor, land, title, marks)
    return told + crossing.arrive(scene, marks, town, start, trip.arrive - scene.world.now // DAY, "in company", name + " knows the way.")


def act(scene, marks, p, trip, words, verb, subject="", destination="", payment=""):
    world, one, name = scene.world, scene.actor, p["name"]
    intro = portrait(scene, p, trip)
    who = meet(scene, p)
    data, what = who["data"], p["offers"].get(verb, "")
    deed = f"{name} says of {one['name']}: {words}"
    data["met"][str(scene.party["id"])] = deed
    data.setdefault("word", {})[str(scene.party["id"])] = deed
    world.change(who["id"], data=data)
    if verb == "wait" and world.now // DAY < trip.leave:
        leave = trip.leave + int(subject)
        data["start"] = [leave + distance(world, trip.here, trip.there, leave), (trip.index + 1) % len(p["way"]), leave, trip.here, trip.start]
        world.change(who["id"], data=data)
        return f"{name} agrees to stay {subject} more days."
    if verb in ("meet", "wait"):
        return f"{intro} {p['Says']} Wants: {p['Wants']} Can offer: {' '.join(p['offers'].values())} Secret: {p['Hides']}"
    if verb in ("guide", "along", "hire"):
        land, title = trip.there.split(", ", 1)
        if scene.stays or not standing.of(scene) or scene.leads or great.busy(scene) or powers.shut(world, land, title) or jungle.barred(scene, title):
            return "They cannot set out together now."
        if land != scene.land["key"] and not any(r["to"] == land for r in crossing.every(scene).values()):
            return "There is no passage from here."
    if verb == "mend":
        repair = subject not in ("", "-") and scene._item(subject)
        if not (repair or one["data"].get("marks") or one["data"].get("hurt")):
            return "There is nothing here to mend."
    if verb == "carry":
        where = next((stop for stop, _ in p["way"] if stop.split(", ", 1)[1] == destination), trip.there if destination in ("", "-") else "")
        item = scene._item(subject)
        if not where or not subject.startswith("Letter:") and not (item and item["holder"] == one["id"]):
            return "Nothing was sent."
    if verb == "teach" and p["level"]:
        move = lesson(p)
        if not one["body"]["level"] or manuals.waits(one, move) or arts.spare(one) <= 0 or move["id"] in arts.held(one):
            return f"They cannot learn {move['name']} now."
    if verb == "sell":
        if re.search(r"\bslip\b", what, re.I):
            goods = slips.draw(world, Random(f"{world.seed} {name}"), scene.land["key"], "person")
            if not goods:
                return "The last slip is gone."
        elif subject in what and subject in treasures.strange():
            if subject in treasures.there(world):
                return "It has already changed hands."
            goods = treasures.made(dict(kind="strange", item_name=subject))
        elif subject and subject != "-" and lessons._nouns(subject) & lessons._nouns(what):
            goods = treasures.made(dict(kind="lot", name=what.rsplit(" for ", 1)[0], text=what, value_gt=price(what) / 100, core=False))
        else:
            return "Nothing changed hands."
    cost = price(what)
    if not cost and verb != "hire" and " for " in what and payment in ("", "-"):
        return f"{name} is still waiting for the price: {what}."
    barter = payment not in ("", "-", "done") and not payment.startswith("promise ")
    if barter and not ((paid := scene._item(payment)) and paid["holder"] == one["id"]):
        return "They lack the price."
    if verb != "hire" and cost and not purse.charge(scene, marks, cost, "CC", name):
        return f"They cannot afford {name}'s price."
    if payment.startswith("promise "):
        scene.on_promise(marks, one["name"], f"For {name}: {payment[8:]}")
    elif barter:
        scene.hand(marks, paid, who)
    if verb in ("attack", "fight"):
        if verb == "fight" and (foe := next((o for o in scene.people() if o["name"] == subject and o["id"] != who["id"]), None)):
            return fight.begins(scene, [[one, who], [foe]], "blood", told=True) or what
        return fight.begins(scene, [[one], [who]], "blood" if verb == "attack" else "bout", told=True) or f"{name} faces them. {what}"
    if verb in ("guide", "along", "hire"):
        days = trip.arrive - world.now // DAY
        result = journey(scene, marks, trip, name)
        if verb == "hire" and families.town(scene) == title:
            if cost or "wage" in what:
                hours = days * 8 if "hour" in what else days if "day" in what or "wage" in what else 1
                scene.on_coin(marks, one["name"], f"+{(cost or purse.PAY[1]) * hours} CC", name)
            else:
                pay = what.rsplit(" for ", 1)[-1]
                world.learns(scene.ids, world.add("item", pay, f"Earned on the way with {name}.", holder=one["id"], region=land))
        return what + " " + result
    if verb == "sell":
        world.learns(scene.ids, treasures.lay(world, goods, one["id"], scene.land["key"]))
        return f"{name} sold them {goods['name']}. {what}"
    if verb == "carry":
        parcel = world.add("item", "Letter", subject[7:].strip(), region=scene.land["key"]) if subject.startswith("Letter:") else item["id"]
        world.change(parcel, holder=who["id"])
        data.setdefault("parcels", {})[str(parcel)] = where
        world.change(who["id"], data=data)
        return f"{name} took it for {where}. Next stop: {trip.there} in {trip.arrive - world.now // DAY} days. {what}"
    if verb == "teach":
        if not p["level"]:
            one["data"].setdefault("knacks", []).append(f"{name} taught them {what.partition(' for ')[0]}.")
            return f"They learned {what}."
        dc, _, edge = manuals.against(one, "techniques", manuals.subject("techniques", move["id"]))
        roll, span = arts.trains(scene, marks, move["id"], dc, edge)
        marks.append(dict(type="odds", text=mortal.staked(roll, f"{move['name']} after {span} with {name}")["text"]))
        if not roll["passed"]:
            return f"After {span} they still cannot do {move['name']}."
        world.bodies.studies(one, move["book"], move["id"])
        arts.counts(one)
        return f"{name} taught {move['name']}. {what}"
    if verb == "mend":
        if repair:
            world.change(repair["id"], f"Mended by {name}", about=repair["about"] + f" Repaired by {name}.")
        elif hurts := one["data"].get("marks"):
            marks.extend(scars.eases(one, max(hurts, key=lambda hurt: hurt["weight"])))
        else:
            scene.on_heal(marks, one["name"])
        return what
    land, town = trip.there.split(", ", 1)
    truth = f"{town}: {atlas.towns(land)[town]['lives']}"
    world.note(one["id"], truth)
    world.learns(scene.ids, sagas._place(world, trip.there))
    return what + " " + truth
