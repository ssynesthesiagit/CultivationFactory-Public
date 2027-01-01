"""Obstacles and things are played by the same recipes. An obstacle holds the doors, a thing never does."""
import json
from pathlib import Path

from story import arts, mortal, roads


OBSTACLES = json.loads(Path(__file__).with_name("events.json").read_text())
THINGS = json.loads(Path(__file__).with_name("things.json").read_text())
RECIPES = OBSTACLES | THINGS["kinds"]


def fight_role(event):
    return next((effect.split(":")[1] for move in RECIPES[event["kind"]]["choices"]
                 for outcome in ("pass", "fail") for effect in move.get(outcome, [])[1:]
                 if effect.startswith("fight:")), "")


def doors(room, opened, state=None):
    shut = (state or {}).get("shut", {}).get(room["id"])
    return {d: key for d, key in room["exits"].items()
            if key != shut and (d not in room.get("barred", {}) or room["barred"][d] in (state or {}).get("seen", ()))
            and (d not in room["hidden"] or room["kind"] == "secret" or key in opened)}


def discover(room, rooms, found, opened):
    found.append(room["id"])
    notes = []
    for direction in room["hidden"]:
        key = room["exits"][direction]
        if rooms[key]["kind"] == "secret" and not rooms[key]["requires"] and key not in opened:
            opened.append(key)
            notes.append(f"A false wall slides aside to the {direction.lower()}.")
    if room["clue"]:
        key = room["reveals"]
        secret = rooms[key]
        if all(part in found for part in secret["requires"]):
            opened.append(key)
            origin = rooms[next(iter(secret["exits"].values()))]
            way = next(d for d, to in origin["exits"].items() if to == key)
            notes.append(f"The two halves show a passage {way.lower()} from {origin['name']}.")
        else:
            notes.append(room["clue"])
    return " ".join(notes)


def best(party, skill, level):
    return max(party, key=lambda h: mortal.able(h, skill)[2] - roads.hard(level, h))


def _fork(room, rooms):
    """Only drop a return gate if an ordinary two-way path goes around it."""
    def links(here):
        for direction, key in doors(here, ()).items():
            other = rooms[key]
            if direction not in here.get("barred", {}) and any(
                    back == here["id"] and d not in other.get("barred", {})
                    for d, back in doors(other, ()).items()):
                yield direction, key

    ways = list(links(room))
    while len(ways) > 1:
        first = ways.pop()
        reached, todo = {room["id"], first[1]}, [first[1]]
        while todo:
            for _, key in links(rooms[todo.pop()]):
                if key not in reached:
                    reached.add(key)
                    todo.append(key)
        for second in ways:
            if second[1] in reached:
                return [first, second]
    return []


def place(rng, style, level, rooms, kinds=OBSTACLES):
    """Deal without replacement. Only the plan carries answers and unused branches."""
    by_id = {r["id"]: r for r in rooms}
    sources = [r for r in rooms if r["kind"] not in ("lord", "secret", "challenge")]
    rng.shuffle(sources)
    reserved = {r.get(k) for r in rooms for k in ("find", "stash")}
    finds = [item for item in style["finds"] if item not in reserved]
    deck = list(kinds)
    rng.shuffle(deck)
    for room in rooms:
        if room["kind"] != "challenge":
            continue
        for kind in deck:
            if not RECIPES[kind].get("fork") or (fork := _fork(room, by_id)):
                break
        deck.remove(kind)
        recipe = RECIPES[kind]
        event = room["challenge"] = dict(style["challenges"].get(kind, {}), kind=kind, level=level)
        if "options" in event:
            event["correct"] = event["options"][0]
            event["options"] = rng.sample(event["options"], len(event["options"]))
        if "variants" in recipe:
            words = dict(room=room["name"], site=style["name"], lord=style["lord"],
                         find=rng.choice(finds))
            if recipe.get("fork"):
                event.update(ways=dict(fork), origin=room["id"])
                words["a"], words["b"] = (d.lower() for d, _ in fork)
            if "station" in recipe:
                words["source"] = sources[-1]["name"]
                event["clue"] = recipe["station"].format(**words)
            event["text"] = rng.choice(recipe["variants"]).format(**words)
            event["answer"] = recipe["answer"].format(**words)
            event["item"] = recipe.get("item", "{find}").format(**words)
            event["find"] = words["find"]
        if "clue" in event:
            source = sources.pop()
            source["key_text"] = event["clue"]
            event["key_room"] = source["id"]
        event["map"] = _directions(room, by_id)


def _directions(room, rooms):
    signs = dict(battle="a patrol", lord="the last post", rest="shelter", challenge="an obstacle")
    routes = []
    for direction, key in doors(room, ()).items():
        other = rooms[key]
        sign = signs.get(other["kind"])
        routes.append(f"{direction} to {other['name']}" + (f" ({sign})" if sign else ""))
    if len(routes) == 1:
        for d, key in doors(other, ()).items():
            if key != room["id"]:
                routes.append(f"then {d.lower()} to {rooms[key]['name']}")
    return " · ".join(routes)


def _payment(party):
    return max(((hero, pool, left) for hero in party for pool, left in arts.left(hero).items() if left),
               key=lambda row: row[2], default=None)


def _moves(event, party):
    for move in RECIPES[event["kind"]]["choices"]:
        who, skill, key, label = (move.get(k) for k in ("who", "skill", "id", "label"))
        tests = skill if isinstance(skill, list) else event["skills"] if skill in ("skills", "best") else [skill]
        if who == "volunteer":
            for i, hero in enumerate(party):
                test = max(tests, key=lambda s: mortal.able(hero, s)[2]) if skill else None
                yield f"{key}:{i}", move, hero, test, label.format(who=hero["name"]) if label else hero["name"]
        elif who == "answer":
            for i, option in enumerate(event["options"]):
                yield f"{key}:{i}", move, party[0], None, option
        elif who == "route":
            for d in event["ways"]:
                yield f"{key}:{d}", move, party[0], None, label.format(direction=d.lower())
        elif skill == "skills":
            for test in tests:
                yield f"{key}:{test}", move, best(party, test, event["level"]), test, test
        elif move.get("price") == "pool":
            if payment := _payment(party):
                yield key, move, payment[0], None, label
        elif skill:
            hero, test = max(((best(party, s, event["level"]), s) for s in tests),
                             key=lambda row: mortal.able(*row)[2] - roads.hard(event["level"], row[0]))
            yield key, move, hero, test, label
        else:
            yield key, move, party[0], None, label


def choices(event, party, purse):
    """What can be done with it now. The purse says for each kind of price what the party has to pay with."""
    actions = []
    for key, move, hero, skill, label in _moves(event, party):
        price, known = move.get("price"), event.get("known")
        if (key in event.get("tried", ()) or known and move.get("unknown")
                or price and price != "pool" and not purse.get(price) or move.get("needs") and not purse.get(move["needs"])):
            continue
        detail = move.get("detail", "")
        if price == "pool":
            _, pool, left = _payment(party)
            detail = f"{hero['name']} · Spend 1 of {left} {pool}"
        elif known and move.get("known"):
            detail = "You know what to look out for"
        elif skill:
            detail = " · ".join(s for s in (hero["name"], skill, detail) if s and s not in label)
        if price and price not in ("pool", "empty"):
            detail = " · ".join(filter(None, [purse[price], detail]))
        actions.append(dict(id=key, label=label, detail=detail, stir=move.get("stir", 0)))
    return actions


def attempt(event, action, party, check, state, shut):
    """Roll, tell it, and do what it does to the party. What concerns the floor and the bag is left in ``effects``."""
    _, move, hero, skill, label = next(row for row in _moves(event, party) if row[0] == action)
    price = move.get("price")
    if price == "pool":
        _, pool, _ = _payment(party)
        spent = hero["data"].setdefault("spent", {})
        spent[pool] = spent.get(pool, 0) + 1
    success = (label == event["correct"] if move.get("who") == "answer" else
               not skill or bool(event.get("known") and move.get("known")) or check(hero, skill, move.get("hard", 0)))
    text, *written = move["pass" if success else "fail"]
    words, effects = [mortal.chance.choice(text) if isinstance(text, list) else text], []
    for effect in written:
        more = {"state": event.get("opens"), "extra": event.get("extra") and event["opens"], "does": event.get("does")}
        if effect not in more:
            effects.append(effect)
        elif more[effect]:
            words.append(more[effect][0])
            effects += more[effect][1:]
    if "reveal" in effects:
        words.append(event["map"] + ".")
    if "open" in effects and shut:
        shut.clear()
        words.append("The return gate lifts in the distance.")
    if "close" in effects:
        to = event["ways"][action.partition(":")[2]]
        shut[to] = event["origin"]
    fight = ""
    for effect in effects:
        name, _, value = effect.partition(":")
        if name == "mark":
            state.setdefault("marks", []).append(value)
        elif name == "fight":
            fight = value
        elif name == "edge":
            state["edge"] = int(value)
        elif name == "curse":
            state["curse"] = True
        elif name == "kindness":
            state["kindness"] = state.get("kindness", 0) + 1
        elif name == "heal_all":
            for one in state["party"]:
                mortal.heal(one, one["body"]["hp"] // 4)
        elif name == "points":
            for one in party:
                spent = one["data"].get("spent", {})
                for pool in spent:
                    spent[pool] = max(0, spent[pool] - one["body"]["level"])
    hurt = party * effects.count("harm_all") + [hero] * effects.count("harm")
    return dict(success=success and "forgo" not in effects, failed=not success, text=" ".join(words).format(**event, who=hero["name"]), hurt=hurt,
                rest="rest" in effects, give=event["item"] if "give" in effects else event["find"] if "salvage" in effects else "",
                price=price, fight=fight, solo=hero if "solo" in effects else None, effects=effects, stir=move.get("stir", 0))
