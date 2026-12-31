"""A library belongs to a town. Only gaps in its shelves have to be kept in the world."""
from __future__ import annotations

from functools import lru_cache
import random
import re

from . import atlas, days, families, fight, houses, jungle, manuals, masterworks, mortal, roads, sect, slips, treasures
from .world import DAY, DEEP, clock_label

ROOM = """{title}, {owner}, in {town}. Keeper: {keeper}. For a stranger: {terms}
Rule: {rule}
People say: {talk} For you alone: {secret}
{floors}
The player decides what to read or take. Give away no secret or text from behind a closed stair."""
FLOORS = {"small": 3, "middling": 3, "great": 4, "vast": 5}
LEVELS = (1, *[level for level, _ in sect.RAISED], 10, 15)


@lru_cache(maxsize=None)
def _houses(land: str) -> dict[str, dict]:
    """The books place on a house's page is there even in a land without a book of libraries yet."""
    out = {}
    for town, seat in atlas.seats(land).items():
        key = seat["house"]
        home = mortal.region(key)
        school, masters = home["standing"]["disciple"], sect.texts(key)["masters"]
        title = school["books"]
        out[title] = dict(title=title, land=land, town=town, kind="house", house=key, owner=f"{seat['sect']}, a {seat['size']} {seat['order']}",
                          ways=[row["way"] for row in masters], keeper=school["clerk"], level=masters[0]["level"], price=0, skill="Persuasion",
                          terms="Ask the keeper for the first floor, or do a job in town.", rule=home["law"], talk=home["known"], secret="",
                          floors=[""] * FLOORS[seat["size"]])
    file = mortal.REGIONS / f"{land}_libraries.md"
    for title, (line, *rows), floors in houses.blocks(file.read_text() if file.exists() else ""):
        kind, key = line.split(" | ")
        ways, keeper, stranger, rule, talk, secret = [row.partition(": ")[2] for row in rows]
        terms, price, skill = stranger.split(" | ")
        if kind == "house":
            house = land if key == land else f"{land}/{key}"
            title = mortal.region(house)["standing"]["disciple"]["books"]
            entry = out[title]
        else:
            clan = families.every(land)[key] if kind == "clan" else None
            entry = dict(title=title, land=land, town=clan["town"] if clan else key, kind=kind, house="", owner=f"the repository of {key}" if clan else f"the city library of {key}",
                         family=key if clan else "", level=clan["levels"][-1] if clan else atlas.read(land, "cities")[key]["level"])
        out[title] = entry | dict(ways=ways.split(", "), keeper=keeper, terms=terms, price=int(price.split()[0]) if price != "-" else 0, skill=skill,
                                  rule=rule, talk=talk, secret=secret, floors=floors)
    return {name: lib for name, lib in out.items() if land != "jungle" or lib["town"] in jungle.EDGE}


@lru_cache(None)
def _public(land):
    return [(title, dict(row.split(": ", 1) for row in lines)) for title, lines, _ in houses.blocks((mortal.REGIONS / f"{land}_shelves.md").read_text())]


@lru_cache(32)
def every(land, seed=0):
    out = _houses(land).copy()
    cities = {lib["town"] for lib in out.values() if lib["kind"] == "city"}
    for town in atlas.towns(land):
        if town in cities or land == "jungle" and town not in jungle.EDGE:
            continue
        name, words = random.Random(f"{seed} {land} {town}").choice(_public(land))
        title = name.format(town=town)
        out[title] = dict(title=title, land=land, town=town, kind="shelf", house="", owner="a public shelf", ways=[],
                          keeper=words["Keeper"].replace(" | ", ", "), level=1, price=0, skill="Persuasion",
                          terms="Anyone may read here for free.", rule=words["Rule"], talk="", secret="", floors=[words["Here"]])
    return out


def nearby(scene) -> list[dict]:
    town = families.town(scene)
    return [row for row in every(scene.land["key"], scene.world.seed).values() if row["town"] == town] if town else []


def here(scene) -> dict | None:
    return every(scene.land["key"], scene.world.seed).get(scene.place["name"])


def _own(one, lib):
    return sect.of(one) and one["data"]["sect"] == lib["house"]


def _up(one, lib, now):
    leave = one["data"].get("passes", {}).get(lib["title"], 0)
    floors, until = (leave["floors"], leave["until"]) if isinstance(leave, dict) else (len(lib["floors"]), leave)
    return max(one["data"].get("gifts", {}).get(lib["title"], 0), _leave_to_read(one, lib), floors if until > now else 0)


def _leave_to_read(one, lib):
    if _own(one, lib):
        return sum(one["body"]["level"] >= level and sect.of(one)["court"] >= min(i, 2) for i, level in enumerate(LEVELS))
    if lib["kind"] != "clan" and not lib["price"] and re.search(r"walk in|freely|floors are free|anyone may|open to all", lib["terms"], re.I):
        return _guest(lib)
    if lib.get("family") and lib["family"] in one["data"].get("kin", ""):
        return len(lib["floors"])
    return one["data"].get("admitted", {}).get(lib["title"], 0)


def _guest(lib):
    words = lib["terms"].lower()
    for number, count in enumerate(("two|second|both", "three|third", "four|fourth", "five|fifth"), 2):
        if re.search(rf"\b(?:(?:first|lower|lowest) ({count})|({count}) (?:lower |lowest )?(?:floors?|storeys?|levels?|galleries|rooms?|stairs?|terraces?|platforms?|landings?|decks?))\b", words):
            return number
    return 1


def _keeper(lib):
    return lib["keeper"].partition(" | ")[0]


def _leave(lib):
    """What a stranger rolls against for leave to read: the lower shelves are meant to be read, and the greater the house, the more people ask."""
    return 9 + 2 * len(lib["floors"])


def _terms(lib):
    return lib["terms"] + (f" Admission costs {lib['price']} GT." if lib["price"] else "")


def _favour(world, one, lib):
    """How far up somebody is let who is owed one: a family that was helped opens the whole house, a job done in town one floor more than strangers see."""
    if lib.get("family") in world.setting("helped", {}):
        return len(lib["floors"])
    return min(_guest(lib) + 1, len(lib["floors"]) - 1) if lib["kind"] != "clan" and lib["town"] in one["data"].get("service", []) else 0


def _entry(scene, lib):
    one, world, title = scene.actor, scene.world, lib["title"]
    data, cost = one["data"], lib["price"]
    up = _up(one, lib, scene.world.now)
    if _own(one, lib) or up >= len(lib["floors"]):
        return {}
    clan = lib["kind"] == "clan"
    out = {}
    if not up and not clan and cost:
        if data["coin"] >= cost * 100:
            out["pay"] = f"Pay {cost} GT"
        if data.get("merit", 0) >= cost:
            out["merit"] = f"Spend {cost} merit"
    if not up and data.get("refused_at", {}).get(title, -DAY) + DAY <= world.now:
        out["ask"] = f"Earn leave to read · {lib['skill']} against {_leave(lib)}"
    if _favour(world, one, lib) > up:
        out["service"] = "Call in a favour"
    escort = next((p for p in scene.living if _own(p, lib)), None)
    names = {m["name"] for m in sect.texts(lib["house"])["masters"]} if lib["house"] else set()
    escort = escort or next((p for p in scene.people() if (p["name"] in names or p["data"].get("family") == lib.get("family", "-")) and world.bond(p["id"], one["id"]) >= DEEP), None)
    if escort:
        out["with"] = f"Go with {escort['name']}"
    return out


@lru_cache(None)
def _simple(reign, land, town):
    dice = random.Random(f"{reign} {land} {town} books")
    home, common = [], []
    for key in manuals._every("techniques", 1):
        book = manuals.library.books()[key]
        if book.get("form", "book") not in ("paper", "half", "book") or book["cl"] > 3:
            continue
        if key.startswith(f"manual.common.{land}."):
            home.append(key)
        elif not book.get("land"):
            common.append(key)
    dice.shuffle(home)
    dice.shuffle(common)
    books = [key for key in home + common if not manuals.sealed(mortal.region(land), "techniques", key)]
    return [manuals.copy_of(dice, "techniques", key) for key in books[:dice.randint(4, 7)]]


@lru_cache(maxsize=None)
def _stock(reign, land, title, floor):
    lib = _houses(land).get(title) or every(land, reign)[title]
    dice = random.Random(f"{reign} {land} {title} {floor}")
    if lib["kind"] == "shelf":
        return _simple(reign, land, lib["town"])
    grade = min(4, floor)
    ways = {masterworks.way(name) for name in lib["ways"]}
    books = []
    taken = {spec["id"] for spec in _stock(reign, land, title, floor - 1)} if floor == 5 else set()
    for _ in range(round(8 - 6 * (floor - 1) / max(1, len(lib["floors"]) - 1))):
        kind = dice.choices(list(manuals.KINDS), manuals.KINDS.values())[0]
        pool = [key for key in manuals._every(kind, grade) if key not in taken]
        if not pool:
            continue
        if kind == "techniques":
            place = "upper" if lib["kind"] in ("house", "clan") and floor >= 3 else "shelf"
            key = manuals.choose(dice, pool, land, place, ways)
        else:
            own = [key for key in pool if manuals.subject(kind, key).get("of") in ways]
            key = dice.choice(own if own and dice.random() < .75 else pool)
        taken.add(key)
        copy = manuals.copy_of(dice, kind, key, lib.get("family"))
        if _shown(lib, floor, kind, key):
            books.append(copy)
    return books


def _shown(lib, floor, kind, key):
    """Without a licence, watched texts stay off the first floor and sealed ones stand only at the top."""
    return floor == len(lib["floors"]) or not manuals.sealed(mortal.region(lib["house"] or lib["land"]), kind, key, watched=floor == 1)


@lru_cache(maxsize=1)
def _rest(reign):
    """Every text stands somewhere: what no shelf drew is spread over the floors of its grade."""
    floors = [(land, title, floor) for land in mortal.LANDS for title, lib in _houses(land).items() for floor in range(1, len(lib["floors"]) + 1)]
    drawn = {spec["id"] for place in floors for spec in _stock(reign, *place)}
    dice, rest = random.Random(f"{reign} the rest"), {}
    for grade in range(5):
        homes = [place for place in floors if min(4, place[2]) == max(1, grade)]
        for kind in manuals.KINDS:
            for key in manuals._every(kind, grade):
                if key not in drawn:
                    home = manuals.subject(kind, key).get("land")
                    local = [place for place in homes if place[0] == home]
                    place = dice.choice(local or homes)
                    if not _shown(_houses(place[0])[place[1]], place[2], kind, key):
                        place = random.Random(f"{reign} {key}").choice([each for each in homes if _shown(_houses(each[0])[each[1]], each[2], kind, key)])
                    land, title, _ = place
                    rest.setdefault(place, []).append(manuals.copy_of(dice, kind, key, _houses(land)[title].get("family")))
    return rest


def shelf(world, lib, floor):
    land, title = lib["land"], lib["title"]
    if lib["kind"] == "shelf":
        books = _simple(world.seed, land, lib["town"])
    else:
        books = _stock(world.reign, land, title, floor) + _rest(world.reign).get((land, title, floor), [])
        if floor == len(lib["floors"]):
            books = books + masterworks.at(world, land, title)
    gaps = world.setting("gaps", {}).get(title, [])
    gifts = world.setting(f"shelf {land} {title} {floor}", {})
    return [spec for spec in books if manuals.name(spec) not in gaps] + list(gifts.values())


def stands(scene, key, lib, floor=0):
    """What the journal says of where a text is kept."""
    title = manuals.subject(manuals.kind_of(key), key)["name"]
    if key in manuals.library.techniques():
        title += " in " + manuals.library.books()[manuals.library.techniques()[key]["book"]]["name"]
    return dict(land=lib["land"], town=lib["town"], title=lib["title"], floor=floor,
                note=f"{title} — {lib['title']}, {f'floor {floor}, ' * bool(floor)}in {lib['town']} ({mortal.region(lib['land'])['name']}). {lib['owner'][0].upper()}{lib['owner'][1:]}. {_terms(lib)}")


def find(scene, key):
    world = scene.world
    ruins, grade = world.setting("ruins", []), manuals.subject(manuals.kind_of(key), key)["grade"]
    for land in dict.fromkeys((scene.land["key"], *mortal.LANDS)):
        for lib in every(land, world.seed).values():
            if lib["town"] in ruins:
                continue
            for floor in range(1, len(lib["floors"]) + 1):
                if min(floor, 4) != max(1, grade) and floor != len(lib["floors"]):
                    continue
                if any(spec["id"] == manuals.library.techniques().get(key, {}).get("book", key) for spec in shelf(world, lib, floor)):
                    return stands(scene, key, lib, floor)
    return {}


def odd(scene, lib):
    world, land, title = scene.world, lib["land"], lib["title"]
    season = world.now // DAY // atlas.SEASON
    dice = random.Random(f"{world.seed} {season} {title}")
    if dice.randrange(8) or world.setting("found at " + title) == season:
        return
    line = dice.choice(_public(land))[1]["Odd"]
    if dice.randrange(2):
        place = dice.choice(("shrine", "library"))
        if item := slips.draw(world, dice, land, place, slips.counts(world)):
            return line, item
    if not dice.randrange(20):
        return line, dice.choice(list(_houses(land)))
    kind = dice.choice(list(manuals.KINDS))
    key = dice.choice(manuals._every(kind, dice.choices(range(1, 5), (8, 4, 2, 1))[0]))
    return line, treasures.made(manuals.copy_of(dice, kind, key), known=True)


def _search(scene, marks, lib):
    world, one, title = scene.world, scene.actor, lib["title"]
    line, found = odd(scene, lib)
    one["data"].setdefault("searched_shelves", {})[title] = world.now // DAY
    roll = mortal.staked(scene.check(manuals.best(one, ("Investigation", "Perception")), 13), "to search the shelves")
    scene.on_time(marks, "1 hour")
    if not roll["passed"]:
        return roll, "(An hour goes by among the books. They find nothing.)"
    world.set("found at " + title, world.now // DAY // atlas.SEASON)
    if isinstance(found, str):
        one["data"].setdefault("passes", {})[found] = world.now + atlas.SEASON * DAY
        what = "a key to the private rooms of " + found
    else:
        world.learns([one["id"]], treasures.lay(world, found, one["id"], lib["land"]))
        what = found["name"]
    marks.append({"type": "got", "text": "Found " + what})
    detail = treasures.told([found]) if isinstance(found, dict) else what
    return roll, f"({line} They have found and kept {detail}. The keeper knew nothing of it.)"


def page(scene):
    if not (lib := here(scene)):
        return ""
    lines = []
    for i, words in enumerate(lib["floors"], 1):
        if i <= _up(scene.actor, lib, scene.world.now):
            names = "; ".join(manuals.name(spec) for spec in shelf(scene.world, lib, i)) or "empty"
            lines.append(f"Floor {i}, open: {words} Titles: {names}.")
        else:
            lines.append(f"Floor {i}, closed.")
    if find := odd(scene, lib):
        lines.append(find[0] + " Something is odd. Show only this detail. Do not guess what it hides.")
    return ROOM.format(**(lib | {"keeper": lib["keeper"].replace(" | ", ", "), "terms": _terms(lib), "floors": "\n".join(lines)}))


def _copy(lib, spec):
    item = treasures.made(spec, known=True)
    if lib["kind"] == "shelf":
        item["worth"] //= 5
    return item


def _book(scene, lib, spec):
    item = _copy(lib, spec)
    one, name = scene.actor, item["name"]
    cost = item["worth"] // 100
    own, data = _own(one, lib), one["data"]
    actions = {}
    if why := manuals.locked(one, spec):
        if one["body"]["level"]:
            actions["unseal"] = manuals.attempt(one, spec)
    else:
        if one["body"]["level"] and spec.get("book", {}).get("author") != one["id"]:
            actions["read"] = "Read here"
        if not (why := manuals._shut(scene, item)):
            actions["train"] = "Learn here"
        if "work" not in spec:
            actions["reserve"] = "Lay aside a copy for ⅕"
            price = f"{cost} merit" if own else mortal.coins(item["worth"])
            actions["copy"] = f"Get a sheet · {price}" if spec.get("copy") == "Loose Sheet" else f"Copy · {price}"
    if own and "loan" not in data:
        actions["borrow"] = "Borrow for a season"
    actions["take"] = f"Steal · {manuals.best(one, ('Sleight of Hand', 'Stealth'))} against {roads.hard(lib['level'], one)}"
    return dict(name=name, about=manuals.of(item)["says"], why=why, poor=data.get("merit", 0) < cost if own else data["coin"] < item["worth"], actions=actions, moves=manuals.moves(one, spec), firsts=manuals._view(scene, item)["firsts"] if "train" in actions else [])


def view(scene):
    one, world, lib = scene.actor, scene.world, here(scene)
    places = [row["title"] for row in nearby(scene) if row != lib]
    if not lib:
        return {"places": places}
    up, floors = _up(one, lib, scene.world.now), []
    for i, words in enumerate(lib["floors"], 1):
        books = shelf(world, lib, i)
        floors.append({"number": i, "words": words, "books": [_book(scene, lib, spec) for spec in books]} if i <= up else
                      {"number": i, "words": f"{_keeper(lib)} keeps the stair." + (f" People speak of {treasures.the(manuals.name(books[0]))}." if books else "")})
    if lib["kind"] == "shelf":
        floors[0]["words"] += " " + lib["rule"]
    if find := odd(scene, lib):
        floors[0]["words"] += " " + find[0]
    loan = one["data"].get("loan")
    return dict(places=places, title=lib["title"], keeper=_keeper(lib), terms=_terms(lib) if not up else "", entry=_entry(scene, lib), floors=floors,
                give=world.thing(loan["item"])["name"] if loan and loan["title"] == lib["title"] and world.thing(loan["item"])["holder"] == one["id"] else "")


def _offers(scene) -> dict[str, tuple[str, str, str]]:
    """What can be done here, as the player may say it: the act, the words that name it, and what it asks for."""
    now, said = view(scene), {"read": "Read {} for two hours", "borrow": "Borrow {}", "copy": "Pay for a copy of {}", "reserve": "Lay aside a copy of {}", "take": "Steal {}", "unseal": "Unseal {}"}
    out = {}
    if "title" not in now:
        return out
    lib = here(scene)
    if (find := odd(scene, lib)) and scene.actor["data"].get("searched_shelves", {}).get(lib["title"]) != scene.world.now // DAY:
        out["Search the shelves around this detail: " + find[0]] = ("search | ", "search shelves look investigate " + find[0], "one hour")
    if len(lib["floors"]) >= 4:
        out.update(masterworks.research(scene, lib))
    keeper = now["keeper"]
    entry = {"ask": (f"Win {keeper}'s leave to read", ""), "pay": (f"Pay {keeper} to be let in", "pay buy fee admission enter coin gold"), "merit": (f"Spend merit to be let in by {keeper}", "merit"),
             "service": (f"Call in a favour with {keeper}", "favour helped owe service remember"), "with": ("Go up with a friend of the house", "friend together vouch")}
    out |= {entry[key][0]: (f"{key} | ", entry[key][1], now["terms"] if key == "ask" else text) for key, text in now["entry"].items()}
    out |= {f"Give back {now['give']}": (f"return | {now['give']}", f"{now['give']} return give back", "")} if now["give"] else {}
    for floor in now["floors"]:
        out |= {said[key].format(book["name"]): (f"{key} | {book['name']}", book["name"] + " " + ("steal theft" if key == "take" else key), f"floor {floor['number']}") for book in floor.get("books", []) for key in book["actions"] if key in said and not (key == "copy" and book["poor"])}
        for book in floor.get("books", []):
            if "train" in book["actions"]:
                out |= {f"Study {move['name']} out of {book['name']}": (f"train | {book['name']}={move['key']}", f"{move['name']} {book['name']}", "days, and a roll") for move in book["moves"] if not move["learned"] and not move["wait"]}
                if not book["moves"]:
                    out[f"Learn from {book['name']}"] = (f"train | {book['name']}", book["name"], "days")
    return out


def note(scene, lib):
    """A letter of introduction names its library, or the reader's house if unnamed."""
    for item in scene.items(scene.actor["id"]):
        if "prop" in item["data"] or "presented" in item["data"] or not re.search(r"\b(note|slip|pass|permit|letter)\b", item["name"], re.I):
            continue
        words = item["name"] + " " + item["about"]
        if lib["title"].lower() in words.lower() or _own(scene.actor, lib) and re.search(r"\blibrary\b", words, re.I):
            return item


def admit(scene, marks, lib):
    """A day's leave from a clerk reaches the lower two floors. Longer passes still open the whole house."""
    title, one = lib["title"], scene.actor
    if _up(one, lib, scene.world.now) >= min(2, len(lib["floors"])):
        return
    until = (scene.world.now // DAY + 1) * DAY
    one["data"].setdefault("passes", {})[title] = {"until": until, "floors": 2}
    if item := note(scene, lib):
        scene.world.change(item["id"], data={**item["data"], "presented": title})
    marks.append({"type": "note", "text": f"{title}: the lower shelves are open to {one['name']} today."})


def _visit(scene, marks, lib):
    title = lib["title"]
    scene.on_go(marks, title, lib["floors"][0], lib["town"])
    if here(scene) != lib:
        return None, f"(They cannot reach {title} from {scene.place['name']}. They are still outside.)"
    return None, f"({scene.actor['name']} has come to {title}. Show the keeper, the stairs and an actual title on an open shelf.)"


def arrived(scene, marks):
    world, lib = scene.world, here(scene)
    if lib and note(scene, lib):
        admit(scene, marks, lib)
    if lib and lib["kind"] == "shelf":
        name, _, trait = lib["keeper"].partition(", ")
        if not scene.world.one("SELECT id FROM thing WHERE kind='person' AND place=? AND name=?", scene.place["id"], name):
            scene.world.add("person", name, trait, region=lib["land"], place=scene.place["id"], data={"level": 0})
    elif lib and " | " in lib["keeper"] and not roads._same(world, "person", lib["land"], _keeper(lib)):
        name, age, looks, wants, voice = lib["keeper"].split(" | ")
        world.add("person", name, f"{age}, {looks}. {voice}", hidden=wants, region=lib["land"], place=scene.place["id"], data={"level": lib["level"]})


def due(scene):
    marks = []
    for one in scene.living:
        if (loan := one["data"].get("loan")) and loan["due"] < scene.world.now and not loan.get("late"):
            loan["late"] = True
            days.settled(scene.world, scene.world.thing(loan["promise"]), "broken")
            scene.on_merit(marks, one["name"], f"-{sect.FINE} merit", f"for a book overdue at {loan['title']}")
    return marks


def act(scene, marks, chosen):
    action, _, name = map(str.strip, _offers(scene).get(chosen, (chosen,))[0].partition("|"))
    world, one, lib = scene.world, scene.actor, here(scene)
    if action == "visit":
        return _visit(scene, marks, next(row for row in nearby(scene) if row["title"] == name))
    data, title, keeper, roll = one["data"], lib["title"], _keeper(lib), None
    if action == "search":
        return _search(scene, marks, lib)
    if action == "picture":
        return masterworks.trace(scene, marks, lib, name)
    if action in (choices := _entry(scene, lib)):
        if action == "ask":
            roll = mortal.staked(scene.check(lib["skill"], _leave(lib)), f"for leave to read at {title}")
            if not roll["passed"]:
                data.setdefault("refused_at", {})[title] = world.now
                return roll, f"({keeper} refused them. No second try today.)"
        if action in ("pay", "merit"):
            (scene.on_coin if action == "pay" else scene.on_merit)(marks, one["name"], f"-{lib['price']} {'GT' if action == 'pay' else 'merit'}", title)
        up = len(lib["floors"]) if action == "with" else _favour(world, one, lib) if action == "service" else _guest(lib)
        data.setdefault("admitted", {})[title] = up
        return roll, f"({one['name']} chose to {choices[action].split(' ·')[0].lower()}. {keeper} lets them in up to floor {up}. {lib['terms']})"
    gaps = world.setting("gaps", {})
    if action == "return":
        loan = data.pop("loan")
        world.change(loan["item"], holder=None, state="returned")
        if name in gaps.get(title, []):
            gaps[title].remove(name)
            world.set("gaps", gaps)
        if not loan.get("late"):
            days.settled(world, world.thing(loan["promise"]), "kept")
        return None, f"({one['name']} has returned {name} to {keeper}.)"
    name, _, first = name.partition("=")
    floor, spec = next((i, book) for i in range(1, min(len(lib["floors"]), _up(one, lib, scene.world.now)) + 1) for book in shelf(world, lib, i) if manuals.name(book) == name)
    item = _copy(lib, spec)
    if action == "unseal":
        return manuals.unseal(scene, marks, item)
    if action in ("read", "train", "copy", "reserve") and (why := manuals.locked(one, spec)):
        return None, f"({why})"
    if action == "train":
        return manuals.train(scene, marks, f"{name}={first}", item)
    if action == "read":
        roll, result = manuals.read(scene, marks, item)
        return roll, f"On floor {floor} of {title}: {lib['floors'][floor - 1]} {result}"
    if action == "take":
        roll = mortal.staked(mortal.check(one, manuals.best(one, ("Sleight of Hand", "Stealth")), roads.hard(lib["level"], one)), f"to steal {name}")
        if not roll["passed"]:
            if _own(one, lib):
                sect.fault(one, marks, f"tried to steal {name}", 3)
            data.get("admitted", {}).pop(title, None)
            if who := roads._same(world, "person", lib["land"], keeper):
                world.feels(who["id"], one["id"], -3, f"tried to steal {name}")
            scene.on_go(marks, lib["town"])
            return roll, f"({keeper} caught {one['name']} trying to steal {name} and put them out empty-handed.)"
        hunter = scene.stranger(f"sent by {title} to recover {name}", lib["level"], 36, seeks=world.now + DAY)
        world.feels(hunter["id"], one["id"], fight.SWORN, f"seeks the stolen {name} for {title}")
    if action == "reserve":
        from . import purse
        own = _own(one, lib)
        return None, purse.reserve(scene, marks, item, item["worth"] // 100 if own else item["worth"], "merit" if own else "CC")
    if action == "copy":
        own = _own(one, lib)
        cost, unit = (item["worth"] // 100, "merit") if own else (item["worth"], "CC")
        if (data.get("merit", 0) if own else data["coin"]) < cost:
            return None, f"({one['name']} cannot pay for it.)"
        (scene.on_merit if own else scene.on_coin)(marks, one["name"], f"-{cost} {unit}", name)
        scene.on_time(marks, "2 hours")
    elif "book" not in spec:
        gaps.setdefault(title, []).append(name)
        world.set("gaps", gaps)
    got = treasures.lay(world, item, one["id"], lib["land"])
    world.learns([one["id"]], got)
    marks.append({"type": "got", "text": f"{one['name']} now carries {name}"})
    if action == "borrow":
        until = world.now + atlas.SEASON * DAY
        text = f"Return {name} to {title} by {clock_label(until)}"
        promise = world.add("promise", f"{one['name']} to {keeper}", text, holder=one["id"], region=lib["land"], data={"due": until, "library": title})
        data["loan"] = dict(item=got, title=title, promise=promise, due=until)
        marks.append({"type": "promise", "text": text})
    return roll, f"({one['name']} has {dict(take='stolen', copy='paid for a copy of', borrow='borrowed for a season')[action]} {name} from {title}.)"
