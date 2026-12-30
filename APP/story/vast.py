"""Vast places. The first line under a quarter gives its depth, ground, holder and levels.
Ways name other quarters or an exit. The calendar and the holders belong to the world,
the sketch and the word that gets somebody past a guard to the traveller.
"""
from functools import lru_cache
from random import Random
import re

from . import ages, atlas, danger, dao, fight, houses, mortal, pace, roads, sagas, scars, standing, treasures, wilds
from .world import DAY, HOUR, clock_label, listed

HEARS = "If they ask about old places, let a person, a book or a sign tell this, naming the place: {title}, {by}. {hint}"
HERE = """{name}, level {depth} of {title}. This quarter is held by {holder}.
{Goes on}
{power}
Ways out of this quarter. Stay here until a crossing is told.
{ways}
{when} {beat}
{news}
Secret: Keep this to yourself until they discover it.
Rule: {Rule}
Under it: {Under it}
What they can win: {Worth}
{change}
Why it matters: {truth}
Never: {Never}"""
ARRIVED = "({who} came into {title} at {name}. {road} {hint} Show what is here.)"
BARRED = "({who} are in {town}, before the way into {title}, and cannot pay for it. {road} {hint} Show the way in and whoever keeps it. They are not through it.)"
CROSSED = "({who} took the way to {to}: {how} It is {when}. Show what they come upon and stop here.)"
WORK, MEAL, WAIT, TAKE = "Work a shift", "Buy a meal", "Wait for the turn", "Search the quarter"
PATHS = {path.split()[0].lower(): path for path in dao.PATHS}


def _named(words, names, default=""):
    return next((name for name in sorted(names, key=len, reverse=True) if name.removeprefix("The ").lower() in words.lower()), default)


def _price(words):
    price = re.search(r"(\d+)\s*(CC|ST|GT|coppers?|cash)\b", words, re.I)
    return int(price[1]) * mortal.COINS.get(price[2].upper(), 1) if price else int(bool(re.search(r"\ba copper\b", words, re.I)))


def read(file):
    head, powers, rooms = houses.parts(file).items()
    title, lines = head
    line, *rows = lines.strip().splitlines()
    land, coordinates, age, by = line.split(" | ")
    x, y = map(float, coordinates.split())
    one = dict(row.split(": ", 1) for row in rows if row)
    cycle, times, length = one["Beat"].split(" | ")
    span = int(cycle.split()[0]) * HOUR
    meal, wage = one["Prices"].split(", ")
    art = mortal.REGIONS.parent / "static" / "vast" / (file.stem + ".jpg")
    one.update(title=title, painting="/story/static/vast/" + art.name if art.is_file() else "", land=land, at=[x, y], by=by.removeprefix("spot: "), age=age.removeprefix("age: "), powers={}, rooms={},
               span=span, starts=[int(hour) * HOUR for hour in times.split()], length=int(length.split()[0]), step=min(max(3, span // DAY), atlas.SEASON),
               meal=int(meal.split()[1]), wage=int(wage.split()[1]))
    truth = re.split(r"(?<=[.!?]) +", one["Truth"])
    for name, (line, head, aim, *words), _ in houses.blocks(powers[1]):
        levels, count, kind = line.split(" | ")
        low, high = map(int, levels.removeprefix("level ").split(" to "))
        leader, age = head.removeprefix("Head: ").rsplit(", ", 1)
        one["powers"][name] = dict(low=low, high=high, count=int(count.replace(",", "")), kind=kind, aim=aim.removeprefix("Aim: "), leader=leader, age=int(age), life=words[-1])
    for name, (line, *words), _ in houses.blocks(rooms[1]):
        depth, ground, holder, levels = line.split(" | ")
        low, high = map(int, levels.split())
        room = one["rooms"][name] = dict(row.split(": ", 1) for row in words)
        room.update(name=name, depth=int(depth), ground=ground, holder=_named(holder, one["powers"], holder), low=low, high=high)
        room["ways"] = {to.strip(): how.strip() for to, _, how in (way.partition(":") for way in room["Ways"].split("|"))}
        marks = room.get("Marks", "").split()
        room.update(deadly="deadly" in marks, quiet="quiet" in marks, manual="manual" in marks)
        words = set(re.findall(r"\w{4,}", (name + " " + room["Under it"]).lower()))
        pairs = (" ".join(truth[i:i+2]) for i in range(len(truth)-1))
        room["truth"] = max(pairs, key=lambda pair: len(words.intersection(re.findall(r"\w+", pair.lower()))))
    gates = [name for name, room in one["rooms"].items() if room["ways"].keys() - one["rooms"].keys()]
    one["entries"] = [(_named(hint, gates, _named(hint, one["rooms"], next(iter(one["rooms"])))), hint.strip()) for hint in one["Ways in"].split(" | " if " | " in one["Ways in"] else ";")]
    if not gates:
        for name, _ in one["entries"]:
            one["rooms"][name]["ways"]["Out"] = "Retrace the way in."
    return one


@lru_cache(None)
def _district(land, title):
    one = every(land)[title]
    towns = atlas.towns(land)
    town = min(towns, key=lambda name: atlas.way(land, towns[name]["at"][:2], one["at"]))
    return dict(town=town, house=towns[town]["house"], foe=towns[towns[town]["foe"][0]]["house"], age=one["age"])


def _local(one, words):
    return words.format(**_district(one["land"], one["title"])) if "{" in words else words


@lru_cache(None)
def every(land):
    return {one["title"]: one for one in _places() if one["land"] == land}


@lru_cache(1)
def _places():
    return [read(file) for file in sorted((mortal.REGIONS / "vast").glob("*.md"))]


def here(scene):
    if title := scene.place["data"].get("vast"):
        return every(scene.land["key"])[title]


def _known(scene, one):
    if ages.every(one["land"])[one["age"]]["last"] == one["title"] and ages.known(scene.actor, one["land"], one["age"]):
        return range(len(one["entries"]))
    return scene.actor["data"].get("stones", {}).get(one["land"], {}).get(one["age"], {}).get("trails", {}).get(one["title"], [])


def _hint(scene, one):
    return (scene.world.now // DAY + scene.actor["id"]) % len(one["entries"])


def hears(scene, prose):
    if here(scene):
        return
    for title, one in every(scene.land["key"]).items():
        if title.lower() in prose.lower():
            gate = next((i for i, (room, _) in enumerate(one["entries"]) if room.lower() in prose.lower()), None)
            if gate is None and _known(scene, one):
                continue
            for hero in scene.living:
                ages.trace(hero, one["land"], one["age"], one["title"], _hint(scene, one) if gate is None else gate)


def _state(world, one):
    return world.setting("vast " + one["title"])


def _save(world, one, state):
    for name, room in one["rooms"].items():
        if name not in state["changes"] and _changed(one, room, state) is True:
            state["changes"].append(name)
    world.set("vast " + one["title"], state)


def _clock(world, one):
    now = world.now - world.setting("began", 0) * DAY
    elapsed = min((now - start) % one["span"] for start in one["starts"])
    if elapsed < one["length"]:
        return True, one["length"] - elapsed
    return False, min((start - now) % one["span"] for start in one["starts"])


def _turn(world, one, state, day):
    """The same history whether somebody watched it day by day or came back a year later."""
    dice = Random(f"{world.reign} {one['title']} {day}")
    a, b = dice.sample(list(one["powers"]), 2)
    event = dice.choice(("raid", "trade", "truce", "death")) if day % atlas.SEASON >= one["step"] else "raid"
    if event == "death" and one["powers"][a]["count"] == 1:
        event = "trade"
    if event == "raid":
        room = dice.choice([name for name, holder in state["holds"].items() if holder != a] or list(state["holds"]))
        if state["holds"][room] == a:
            a = b
        b, state["holds"][room] = state["holds"][room], a
        if room not in state["lost"]:
            state["lost"].append(room)
        state["friends"] = []
        news = f"{a} took {room} from {b}."
    elif event == "death":
        chief = state["chiefs"].pop(a, None)
        name = one["powers"][a]["leader"] if a not in state["dead"] else ""
        if chief:
            name = world.thing(chief)["name"]
            world.change(chief, "Killed by their own second", state="dead")
            world.bodies.end(world.thing(chief))
            deputies = world.things("kind='person' AND state='' AND json_extract(data,'$.side_of')=? ORDER BY id LIMIT 1", state["sides"][a])
            if deputies:
                deputy = deputies[0]
                state["chiefs"][a] = deputy["id"]
                world.change(deputy["id"], "Took command", about=f"Head of {a}, " + deputy["about"].partition(", ")[2])
        if a not in state["dead"]:
            state["dead"].append(a)
        news = f"{a} have a new head. Their second killed {name or 'the old one'}."
    else:
        state["friends"] = [a, b]
        news = f"{a} and {b} made a truce." if event == "truce" else f"{a} and {b} now sell to one another."
    state["news"] = [*state["news"][-2:], news]


def goes_on(world, land):
    for one in every(land).values():
        today = world.now // DAY
        state = _state(world, one)
        step = one["step"]
        if state and state["since"] + step > today:
            continue
        if not state:
            state = dict(changes=[], holds={n: q["holder"] for n, q in one["rooms"].items()}, places={}, chiefs={}, dead=[], lost=[], news=[], friends=[], taken=[], broken=[], opened=[], since=world.setting("began", today),
                         sides={name: world.add("faction", name, region=land) for name in one["powers"]})
        for day in range(state["since"] + step, today + 1, step):
            _turn(world, one, state, day)
            state["since"] = day
        _save(world, one, state)


def _changed(one, room, state):
    """Only the cause, never the consequence, is matched. Leave other contingencies to the teller."""
    words = room["Changes"]
    cause = re.split(r",| and |\. ", words, maxsplit=1)[0]
    name, side = _named(cause, one["rooms"]), _named(cause, one["powers"])
    if name and side and re.search(r"\b(takes?|holds?|loses?)\b", cause, re.I):
        done = (state["holds"][name] == side) != bool(re.search(r"\bloses?\b", cause, re.I))
    elif re.search(r"\b(dies?|dead|killed)\b", cause, re.I):
        leader = next((p for p, power in one["powers"].items() if power["leader"] and power["leader"].split()[0] in cause), side)
        done = leader in state["dead"]
    else:
        key = next((key for pattern, key in (("changes hands|captured|seized", "lost"), ("taken|stolen|removed|carried off|leaves", "taken"),
                    ("break|broken|destroyed|smashed|comes down|cut up|falls", "broken"), ("opens?|opened|unlocked|cleared", "opened"), ("enters?|reached|visited", "places")) if re.search(pattern, cause, re.I)), "")
        if not key or not name:
            return None
        done = name in state[key]
    return done


def _people(scene, one, state):
    name, world = scene.place["name"], scene.world
    side = state["holds"][name]
    if side not in one["powers"] or any(who["data"].get("side_of") == state["sides"][side] for who in scene.people()):
        return
    power = one["powers"][side]
    if power["count"] == 1 and (side in state["chiefs"] or side in state["dead"]):
        return
    for i in range(min(power["count"], 2)):
        chief = not i and side not in state["chiefs"]
        level = power["high"] if chief else mortal.chance.randint(power["low"], power["high"])
        age = power["age"] if chief and side not in state["dead"] else mortal.chance.randint(21, 60)
        traits = dict(side_of=state["sides"][side], path=PATHS[power["kind"]])
        if chief and power["leader"] and side not in state["dead"]:
            state["chiefs"][side] = world.add("person", power["leader"], f"Head of {side}, aged {age}.", hidden=power["life"],
                                               place=scene.place["id"], region=one["land"], data=dict(level=level, age=age, dao=mortal.chance.choice(list(dao.aspects())), **traits))
        else:
            who = scene.stranger(("Head of " if chief else "One of ") + side, level, age, dao=mortal.chance.choice(dao.common(one["land"])), **traits)
            if chief:
                state["chiefs"][side] = who["id"]


def _peril(world, one, room, hero):
    """The level of a crossing that can hurt them, or 0 where they simply walk in."""
    level = room["high" if _clock(world, one)[0] else "low"]
    return level if room["deadly"] or room["low"] >= 10 or level >= hero["body"]["level"] + 4 else 0


def _sight(scene, one, name):
    """What can be seen of a dangerous quarter before anybody sets foot in it."""
    room = one["rooms"].get(name)
    return " What waits there: " + _local(one, room["See"]) if room and _peril(scene.world, one, room, scene.actor) else ""


def _ways(scene, one, state, name):
    world, hero = scene.world, scene.actor
    high, _ = _clock(world, one)
    side = state["holds"][name]
    bond = world.bond(state["sides"][side], hero["id"]) if side in state["sides"] else 0
    hour = world.now % DAY // HOUR
    night = not 6 <= hour < 18
    passed = hero["data"].get("passed", {}).get(str(state["places"][name])) == state["sides"].get(side, 0)
    trusted = bond >= 2 or bond > 0 and side in state["friends"]
    for to, how in one["rooms"][name]["ways"].items():
        price, low = 0 if one["land"] == "jungle" else _price(how), how.lower()
        if re.search(r"hour of (the )?fall|during the fall", low):
            shut = high and hour == 12
        elif re.search(r"only at night|after dusk|by night", low):
            shut = not night
        elif re.search(r"at dusk|at night|by day|daylight|dusk to dawn", low):
            shut = night
        elif re.search(r"wash night|during the wash|(?:at|during) the meeting|hour of meeting|rails meet|in the same hour|opens? (at|when)|only (at|during|while) (the )?(high|flood|spill|bell)", low) and not re.search(r"shut|except|close|lift|flood", low):
            shut = not high
        else:
            shut = high and re.search(r"flood|\bshuts?\b|close|during|between swells|swell is down|lambs (?:to )?sleep|outside the|before the wash|low water|ebb|hour of|wind blows down|bell|tide", low)
        held = side in state["sides"] and (price or re.search(r"guard|held|toll|pay|costs?|bribe|permission|word of|let[s]? .*through|opens? .*for|admits?|insist|for a friend|captain", low))
        earned = re.search(r"with a pass|key\b|token|earn|prove|must|only with|requires?|unless|bring a|show |can tie|in pairs|after feeding|only the|dig under", low)
        if held and name == scene.place["name"] and not any(person["data"].get("side_of") == state["sides"][side] for person in scene.people()):
            held = False
        status = "shut" if shut else "open" if trusted or passed or to in state["opened"] else "held" if held else "earn" if earned else "open"
        yield dict(to=to, how=_local(one, how) + _sight(scene, one, to), status=status, price=price, side=side, exit=to not in one["rooms"])


def _arrive(scene, marks, one, state, name, entering=False):
    world, room = scene.world, one["rooms"][name]
    if name not in state["places"]:
        state["places"][name] = world.add("place", name, _local(one, room["See"]), region=one["land"], data={"vast": one["title"], "quiet": room["quiet"], "at": one["at"], "by": one["by"]})
    scene.place = world.thing(state["places"][name])
    world.learns(scene.ids, scene.place["id"])
    marks.append({"type": "go", "text": name, "painting": one["painting"] if entering else ""})
    for hero in scene.living:
        hero["data"].setdefault("sketch", {}).setdefault(one["title"], {})[name] = state["holds"][name]
    _people(scene, one, state)
    _save(world, one, state)
    pace.begins(scene, {})
    if level := _peril(world, one, room, scene.actor):
        roll, _ = danger.rolled(scene, ["Survival", "hard", "scratch", "nobody", "plain", f"to cross {name}", level, False])
        if not roll["passed"] and not scene.fell:
            marks += scars.leave(scene.actor, "blows")
        return roll


def _enter(scene, marks, choice):
    title, foot = atlas.how(choice)
    title, _, index = title.partition(" / ")
    one = every(scene.land["key"])[title]
    gate = int(index) if index else _known(scene, one)[0]
    name, hint = one["entries"][gate]
    hint = _local(one, hint)
    price, town = _price(hint), _district(one["land"], title)["town"]
    if one["land"] == "jungle" and price:
        scene.on_time(marks, "2 hours")
        price = 0
    poor = price > scene.actor["data"]["coin"]  # the road is open to them, only the door is not
    if price and not poor:
        scene.on_coin(marks, scene.actor["name"], f"-{price} CC", title)
    days, by, how = atlas.sets_out(scene, marks, atlas.towns(one["land"])[town] if poor else one, foot)
    if "two nights" in hint.lower() and not poor:
        days += 2
    if days:
        scene.passes(scene.world.now + days * DAY)
    road = f"They travelled {atlas.label(days)}, {by}. {how}" if days else ""
    if poor:
        scene.on_go(marks, town)
        return None, BARRED.format(who=listed(scene.living), title=title, town=scene.place["name"], road=road, hint=hint)
    goes_on(scene.world, one["land"])
    roll = _arrive(scene, marks, one, _state(scene.world, one), name, entering=True)
    return roll, ARRIVED.format(who=listed(scene.living), title=title, name=name, road=road, hint=hint)


def _live(scene, marks, one, room, state, choice):
    world, hero, name = scene.world, scene.actor, room["name"]
    side = state["holds"][name]
    if choice == WAIT:
        world.set("clock", world.now + _clock(world, one)[1])
        return None, f"(They watched until the turn of the clock. It is {clock_label(world.now)}. Show the signs.)"
    world.set("clock", world.now + HOUR * (8 if choice == WORK else 1))
    if choice == TAKE:
        if name in state["taken"]:
            return None, "(Someone else got here first. What was here has gone.)"
        roll = mortal.staked(mortal.check(hero, "Investigation", roads.hard(room["low"], hero)), f"to search {name}")
        if not roll["passed"]:
            return roll, "(They searched for an hour and found nothing.)"
        state["taken"].append(name)
        _save(world, one, state)
        from . import masterworks
        masterworks.claim(scene, one["title"] + " / " + name, marks)
        kind = "manual" if room["manual"] else ""
        item = treasures.draw(mortal.chance, treasures.carried(room["low"]), kind, treasures.there(world), land=one["land"], place="ruin")
        found = treasures.lay(world, item, scene.place["id"], one["land"])
        scene.hand(marks, world.thing(found), hero)
        return roll, f"(They find and keep {item['name']}. Show where it was hidden. {_local(one, room['Worth'])})"
    if choice == WORK:
        world.feels(state["sides"][side], hero["id"], 1, "worked a full shift")
        if one["land"] == "jungle":
            mortal.heal(hero, 1)
            return None, f"({hero['name']} worked eight hours with {side}. They shared supper and tended a wound. They remember the name.)"
        scene.on_coin(marks, hero["name"], f"+{one['wage']} CC", side)
        return None, f"({hero['name']} worked eight hours for {side}, earning {one['wage']} CC. They remember the name.)"
    if choice == MEAL:
        cost = sagas.prices(scene)("food meal", one["meal"])
        scene.on_coin(marks, hero["name"], f"-{cost} CC", "a meal")
        mortal.heal(hero, 1)
        return None, f"(They ate here for {cost} CC and recovered one hit point.)"
    item = next(item for item in scene.items(hero["id"]) if choice == "Trade away " + item["name"])
    scene.hand(marks, item, next(person for person in scene.people() if person["data"].get("side_of") == state["sides"][side]))
    scene.on_coin(marks, hero["name"], f"+{treasures.price(item) // 2} CC", "for " + item["name"])
    return None, f"(They sold {item['name']} to {side}.)"


def act(scene, marks, choice):
    world, hero, name = scene.world, scene.actor, scene.place["name"]
    if not (one := here(scene)):
        return _enter(scene, marks, choice)
    state, room = _state(world, one), one["rooms"][name]
    if choice not in room["ways"] and not choice.startswith(("Pay for ", "Fight for ")):
        return _live(scene, marks, one, room, state, choice)
    to = choice.removeprefix("Pay for ").removeprefix("Fight for ")
    way = next(w for w in _ways(scene, one, state, name) if w["to"] == to)
    side = way["side"]
    if way["status"] == "shut":
        return None, f"(The way to {to} is shut. {way['how']} They stay here.)"
    if way["status"] == "held" and choice.startswith("Fight for "):
        guard = next(who for who in scene.people() if who["data"].get("side_of") == state["sides"][side])
        return None, fight.begins(scene, [[hero], [guard]], "blood", told=True)
    if way["status"] == "held":
        if not choice.startswith("Pay for ") or not way["price"] or hero["data"]["coin"] < way["price"]:
            return None, f"({side} bar the way to {to}. {way['how']} They would take a friend's word.)"
        scene.on_coin(marks, hero["name"], f"-{way['price']} CC", side)
    roll = None
    if way["status"] == "earn":
        roll = mortal.staked(mortal.check(hero, "Survival", roads.hard(room["low"], hero)), f"to earn passage to {to}")
        if not roll["passed"]:
            world.set("clock", world.now + HOUR)
            return roll, f"(The attempt to earn the way failed. {way['how']} They are still here.)"
        state["opened"].append(to)
        _save(world, one, state)
    world.set("clock", world.now + HOUR)
    if way["exit"]:
        place = wilds._place(scene, one["title"], one["Line"], one["at"], one["by"])
        scene.place = world.thing(place)
        world.learns(scene.ids, place)
        marks.append({"type": "go", "text": one["title"]})
        return roll, f"({listed(scene.living)} came out of {one['title']} by {to}. {way['how']} They stand outside.)"
    danger_roll = _arrive(scene, marks, one, state, to)
    if roll and danger_roll:
        marks.append({"type": "done", "text": roll["text"]})
    return danger_roll or roll, CROSSED.format(who=listed(scene.living), to=to, how=way["how"], when=clock_label(world.now))


def _offers(scene, one, state, room):
    name, hero = room["name"], scene.actor
    yield WAIT, "", "watch until the next change"
    if name not in state["taken"] and not room["quiet"]:
        yield TAKE, "", "search for an hour"
    side = state["holds"][name]
    if side in state["sides"] and any(p["data"].get("side_of") == state["sides"][side] for p in scene.people()):
        if one["land"] == "jungle":
            yield WORK, "", f"eight hours with {side} for supper and care"
            return
        yield WORK, "", f"eight hours for {side}, {one['wage']} CC"
        cost = sagas.prices(scene)("food meal", one["meal"])
        if hero["data"]["coin"] >= cost:
            yield MEAL, "buy eat meal food", f"{cost} CC"
        for item in filter(treasures.tradable, treasures.among(scene.items(hero["id"]))):
            yield "Trade away " + item["name"], "sell trade", mortal.coins(treasures.price(item) // 2)


def meant(scene, words):
    if not (one := here(scene)):
        return {title + atlas.walks(words, scene.land["key"]): ("vast", title, place["by"]) for title, place in every(scene.land["key"]).items() if _known(scene, place) and roads.called(title, words) and not scene.stays}
    state, name = _state(scene.world, one), scene.place["name"]
    choices = {key: ("vast", said, how) for key, said, how in _offers(scene, one, state, one["rooms"][name])}
    if WORK in choices:
        choices[WORK] = ("vast", "", f"{choices[WORK][2]}. {one['Living here']}")
    for way in _ways(scene, one, state, name):
        to = way["to"]
        choices[to] = ("vast", "", way["how"])
        if way["status"] == "held":
            choices["Fight for " + to] = ("vast", "", way["how"])
            if way["price"]:
                choices["Pay for " + to] = ("vast", "", way["how"])
    return choices


def page(scene, action):
    if not (one := here(scene)):
        if "site" in scene.place["data"] or not (places := list(every(scene.land["key"]).values())) or not standing.of(scene):
            return ""
        one = next((p for p in places if roads.called(p["title"], action)), None)
        if not one:
            if not re.search(r"\b(ruins?|old places?|ancient|lost cit(?:y|ies)|old stones|history|legends?)\b", action, re.I):
                return ""
            one = places[scene.world.now // DAY % len(places)]
        return HEARS.format(**one, hint=_local(one, one["entries"][_hint(scene, one)][1]))
    world, name = scene.world, scene.place["name"]
    state, room = _state(world, one), one["rooms"][name]
    side = state["holds"][name]
    power = one["powers"].get(side, {})
    high, left = _clock(world, one)
    wait = f"{left} minutes" if left < HOUR else f"{-(-left // HOUR)} hours"
    when = f"The change {'ends' if high else 'begins'} in {wait}."
    beat = one["Clock"] if high or left <= HOUR or "clock" in action.lower() else " ".join(re.split(r"(?<=[.!?]) +", one["Clock"])[:3])
    ways = "\n".join(f"- {w['to']} ({w['status']}): {w['how']}" for w in _ways(scene, one, state, name))
    who = ""
    if side in state["sides"]:
        who = f"{power['aim']} Standing with {side}: {world.bond(state['sides'][side], scene.actor['id']):+d}."
        if side in state["dead"]:
            who += " The former head is dead."
        if re.search(r"\b(work|shift|sleep|bed|trade|meal|buy|sell|eat)\b", action, re.I):
            who += " " + one["Living here"]
    worth = "What was here has gone." if name in state["taken"] else room["Worth"]
    change = "Now true: " + room["Changes"] if name in state["changes"] else "Possible change: " + room["Changes"] if _changed(one, room, state) is None else ""
    return _local(one, HERE.format(**(one | room | dict(holder=side, news=" ".join(state["news"][-1:]), when=when, beat=beat, ways=ways, power=who, Worth=worth, change=change))))


def view(scene):
    if not (one := here(scene)):
        return {"places": [dict(title=p["title"], by=p["by"], at=p["at"], about=p["Line"], vast=True, entries=[(i, _local(p, p["entries"][i][1]) + _sight(scene, p, p["entries"][i][0])) for i in _known(scene, p)], **atlas.told(scene, p)) for p in every(scene.land["key"]).values() if _known(scene, p)]}
    state, name = _state(scene.world, one), scene.place["name"]
    known = scene.actor["data"].get("sketch", {}).get(one["title"], {}) | {name: state["holds"][name]}
    rooms = [dict(name=n, depth=one["rooms"][n]["depth"], side=holder, ways={w["to"]: w["status"] for w in _ways(scene, one, state, n) if w["to"] in known}) for n, holder in known.items()]
    return dict(title=one["title"], painting=one["painting"], rooms=rooms, ways=list(_ways(scene, one, state, name)), offers=[(key, how) for key, _, how in _offers(scene, one, state, one["rooms"][name])])


def record(scene, records):
    if not (one := here(scene)):
        return
    world, name = scene.world, scene.place["name"]
    state = _state(world, one)
    for kind, *parts in records:
        if kind == "FACT" and re.search(r"\b(opened|unlocked|cleared)\b", " ".join(parts), re.I):
            state["opened"].append(name)
        if kind in ("FACT", "GONE") and re.search(r"\b(broke|broken|smashed|destroyed)\b", " ".join(parts), re.I):
            state["broken"].append(name)
        if (kind == "ITEM" and parts[0].lower() in one["rooms"][name]["Worth"].lower()) or kind == "FACT" and re.search(r"\b(taken|stolen|removed)\b", " ".join(parts), re.I):
            state["taken"].append(name)
        if kind in ("FEELS", "GONE") and (person := world.named(parts[0], "person", near=scene.place["id"])) and (side := person["data"].get("side_of")):
            if kind == "FEELS":
                world.feels(side, scene.actor["id"], int(re.search(r"[+-]?\d+", parts[1])[0]), parts[-1])
            elif person["state"] == "dead":
                world.feels(side, scene.actor["id"], -3, "one of theirs killed")
                for power, chief in list(state["chiefs"].items()):
                    if person["id"] == chief:
                        del state["chiefs"][power]
                        state["dead"].append(power)
    _save(world, one, state)
