"""The doors of a town. The world decides what is there. The players decide who holds the keys."""
from __future__ import annotations

from functools import lru_cache
from random import Random
import re

from . import atlas, families, jungle, mortal, purse, roads, tongues, treasures
from .world import DAY

PRICES = (0, .8, 1, 1.25)
FLOORS = 0, 2, 3, 5
TRADE = {"pills": ("Heal", "Restore qi", "Break through", "Gather attainment"), "oils": ("Fight",),
         "baths": ("Clear the dregs", "Meditate"), "smith": ("weapon", "armour"), "dealer": ("wondrous", "strange", "flags"), "books": ("manual",)}
CALLED = {"inns": ("inn", "inn tavern lodging"), "homes": ("home to let or buy", "house home rent let"), "deed": ("their own home", "home house"), "pills": ("shop with pills", "shop pill pills medicine"),
          "oils": ("shop with oils for a fight", "shop oil oils"), "baths": ("bath house", "bath baths bathhouse"), "smith": ("smith", "smith shop weapon weapons sword armour"),
          "dealer": ("shop with treasures", "shop treasure treasures"), "books": ("shop with books", "shop book books bookshop"), "pawn": ("pawnshop", "pawn pawnshop shop sell")}
BARGAIN = """Here is the keeper's rule and what a visitor does. Answer LOWER only if the visitor meets the cheaper terms, HIGHER if they meet the dearer ones, or SAME if neither. A promise to do something is not doing it."""
FAVOUR = """Here is what an innkeeper wants and what a guest has done. Has the guest earned the free month by doing that? Answer YES or NO."""


@lru_cache(maxsize=None)
def read(land, kind):
    file = mortal.REGIONS / f"{land}_{kind}.md"
    rows = []
    if file.exists():
        for block in file.read_text().split("\n## ")[1:]:
            name, terms, *lines = block.strip().splitlines()
            fields = terms.split(" | ")
            row = {"name": name, "kind": kind}
            if kind == "homes":
                where, rooms, cost, rent = fields
                row.update(where=where, rooms=int(rooms), buy=gold(cost), rent=gold(rent), about=lines.pop(0), better={})
            else:
                row.update(where=fields[-2], band=int(fields[-1]), trade=fields[0] if kind == "shops" else "")
            for line in lines:
                key, value = line.split(": ", 1)
                if key == "Better":
                    price, words = value.split(" | ")
                    work, cost = price.split()
                    row["better"][work] = (gold(cost), words)
                else:
                    row[key.lower()] = value
            rows.append(row)
    return rows


def gold(value):
    return 100 * int(value.replace(",", ""))


@lru_cache(maxsize=24)
def streets(reign, land):
    """Deal a whole pack before drawing again. At each draw prefer the right sort of place."""
    towns = atlas.read(land, "cities") | atlas.seats(land)
    result = {town: {} for town in towns}
    for kind in ("inns", "shops", "homes"):
        if not (all_ := read(land, kind)):
            continue
        dice, left = Random(f"{reign} {land} {kind}"), []
        for town, spot in towns.items():
            if land == "jungle" and town not in jungle.EDGE:
                continue
            size = {"small": 2, "middling": 3, "great": 4, "vast": 5}.get(spot.get("size"), min(5, 2 + spot["level"] // 3))
            where = "village" if size == 2 else "city" if size >= 4 else "town"
            choices = result[town]
            for _ in range(size):
                if not left:
                    left = dice.sample(all_, len(all_))
                trades = {one.get("trade") for one in choices.values()}
                pool = [row for row in left if row["name"] not in choices]
                row = max(pool, key=lambda one: (one.get("trade") not in trades, one["where"] == where))
                left.remove(row)
                choices[row["name"]] = row
    return result


def near(scene):
    if "market" not in scene.party["data"] and not jungle.inside(scene) and (town := families.town(scene)):
        doors = streets(scene.world.reign, scene.land["key"])[town]
        bought = scene.actor["data"].get("estate", {})
        return doors | {name: dict(kind="deed", name=name, about="Their own place, bought at the sale.") for name, at in bought.items() if at == town}
    return {}


def meant(scene, words):
    """The doors of the street, by most of their name or by what one goes there for. Whoever stands in a shop means that one, unless they name another or want what it has not got."""
    out, inside = {}, here(scene)
    for name, row in near(scene).items():
        if name == scene.place["name"]:
            continue
        sort, calls = CALLED[row.get("trade") or row["kind"]]
        if inside and not roads.called(name, words):
            if sort == CALLED[inside.get("trade") or inside["kind"]][0]:
                continue
            calls = re.sub(r"\b(shop|sell)\b", "", calls)
        out[name] = ("visit", f"{name * roads.called(name, words)} {calls}", " ".join(filter(None, (("", "cheap", "good", "dear")[row.get("band", 0)], sort, "with a quiet chamber" * (row.get("quiet", "-") != "-")))))
    return out | {choice: ("doorway", f"{choice} {'keys lease month season' if choice.startswith('rent') else 'own' if choice.startswith('buy') else 'add build better'}", f"costs {mortal.coins(cost)}") for choice, cost in deals(scene).items()}


def deals(scene):
    """What can be had in the home where they stand: the key for a season or for good, and in one's own home whatever makes it better."""
    if not (row := here(scene, "homes")):
        return {}
    _, held = lease(scene, row["name"])
    if held and held["who"] != scene.actor["id"]:
        return {}
    keys = {} if held and not held["until"] else {f"rent {row['name']}": row["rent"], f"buy {row['name']}": row["buy"]}
    return keys | ({f"improve {work}": cost for work, (cost, _) in row["better"].items() if work not in held["done"]} if held else {})


def here(scene, kind=""):
    row = near(scene).get(scene.place["name"])
    if row and (not kind or row["kind"] == kind):
        return row


def lease(scene, name):
    key = f"roof {scene.land['key']} {families.town(scene)} {name}"
    row = scene.world.setting(key, {})
    if row.get("until") and scene.world.now >= row["until"]:
        return key, {}
    return key, row


def home(scene):
    if here(scene, "deed"):
        return {"done": [], "deed": True}
    if row := here(scene, "homes"):
        _, held = lease(scene, row["name"])
        if held.get("who") == scene.actor["id"]:
            return held


def beds(scene, level):
    inn = here(scene, "inns")
    if not inn:
        return {} if read(scene.land["key"], "inns") else None
    band = inn["band"]
    prices = {"Common floor": FLOORS[band], "Private room": 10 * int(re.search(r"\d+", inn["room"])[0])}
    if level and inn["quiet"] != "-":
        prices["Quiet chamber"] = round(purse.QUIET[treasures.carried(level)] * 100 * PRICES[band])
    if scene.actor["data"].get("lodging", {}).get(str(scene.place["id"]), 0) > scene.world.now:
        return dict.fromkeys(prices, 0)
    return prices


def rates(scene, shop):
    day, place, rate = scene.actor["data"].get("terms", (0, None, 1))
    return PRICES[shop["band"]] * (rate if day == scene.world.now // DAY and place == scene.place["id"] else 1)


def wares(scene, shop, goods, dice, grade):
    trade, rate = shop["trade"], rates(scene, shop)
    if trade == "smith":
        goods.append(treasures.draw(dice, grade, "armour", luck=0))
    books = [tongues.item(name) for name in dice.sample(sorted(tongues.pages()), 4)] if trade == "books" else []
    return books + [item | {"worth": round(item["worth"] * rate)} for item in goods
            if trade == "pawn" or item.get("use", item["data"]["treasure"]["kind"]) in TRADE[trade]]


def page(scene):
    if not (row := here(scene)):
        return ""
    name = row["name"]
    if row["kind"] == "deed":
        return f"{name} is theirs by right of purchase."
    if row["kind"] == "inns":
        prices = ", ".join(f"{bed.lower()} {mortal.coins(price) if price else 'free'}" for bed, price in purse.beds(scene).items())
        return f"{name}. Host: {row['host']}. {row['common']} {row['room']} {row['quiet']} At table: {row['table']} A night costs: {prices}."
    if row["kind"] == "shops":
        return f"{name}, a {CALLED[row['trade']][0]}. Keeper: {row['keeper']}. {row['goods']} Never: {row['never']} Price: {row['price']} In line: {row['queue']} Secret: {row['secret']}"
    _, held = lease(scene, name)
    terms = "" if held else f"The key costs {mortal.coins(row['rent'])} for a season of 15 days, and the place is theirs for good at {mortal.coins(row['buy'])}. Those two are the prices. "
    return f"{name}. {row['about']} {row['comes with']} Seller: {row['seller']}. {terms}" + " ".join(row["better"][work][1] for work in held.get("done", []))


def view(scene):
    doors = []
    for name, row in near(scene).items():
        at = scene.place["name"] == name
        card = dict(name=name, kind=row["kind"], here=at)
        if row["kind"] == "deed":
            card.update(kind="homes", mine=True, rooms=1, days=0, works=[])
        elif row["kind"] == "homes":
            _, held = lease(scene, name)
            mine = held.get("who") == scene.actor["id"]
            if held and not mine:
                continue
            card.update(rooms=row["rooms"], seller=row["seller"].split(" | ")[0], mine=mine,
                        buy=mortal.coins(row["buy"]), rent=mortal.coins(row["rent"]), days=(held["until"] - scene.world.now + DAY - 1) // DAY if held.get("until") else 0)
            if mine:
                card["works"] = [dict(name=work, price=mortal.coins(price), done=work in held["done"], about=words) for work, (price, words) in row["better"].items()]
        else:
            card.update(trade=row["trade"], person=(row.get("host") or row["keeper"]).split(" | ")[0], price=("", "cheap", "middling", "dear")[row["band"]])
        doors.append(card)
    return doors


def room(scene, name):
    """Two villages can have an inn of the same name. Its door belongs to this village."""
    if not (row := near(scene).get(name)):
        return
    world, land = scene.world, scene.land["key"]
    parent = world.town(scene.place["id"])
    if found := world.one("SELECT id FROM thing WHERE kind='place' AND place=? AND name=?", parent, name):
        key = found["id"]
    else:
        key = world.add("place", name, row.get("about") or row.get("goods") or f"{row['common']} {row['table']}", place=parent, region=land)
        if row["kind"] in ("inns", "shops"):
            person, age, looks, wants = (row.get("host") or row["keeper"]).split(" | ", 3)
            host = world.add("person", person, f"{age}. {looks}", hidden=wants, place=key, region=land, data={"level": 0})
            world.change(key, data={"host": host})
    room = world.thing(key)
    if host := room["data"].get("host"):
        scene.learns(host)
    return room


def act(scene, marks, choice, ask):
    action, value = re.match(r"(\w+)[ |]*(.*)", choice.strip(), re.S).groups()
    one, world = scene.actor, scene.world
    if action == "visit":
        scene.on_go(marks, value)
        bed = "A bed is paid for when they lie down in it: until then the host names the price and shows the room. " if here(scene, "inns") else ""
        return f"({one['name']} steps into {value}. {bed}Let them meet whoever is there, and have what they came for answered.)"
    row = here(scene)
    name = row["name"]
    if action == "offer":
        if row["kind"] == "inns":
            if ask(FAVOUR, f"{row['host']}\n{value}\nAnswer:", 'root ::= "YES" | "NO"') == "YES":
                one["data"].setdefault("lodging", {})[str(scene.place["id"])] = world.now + 30 * DAY
                return f"({value}. The host grants them a month for nothing.)"
            return f"({value}. They have not earned their keep.)"
        verdict = ask(BARGAIN, f"{row['price']}\n{value}\nAnswer:", 'root ::= "LOWER" | "SAME" | "HIGHER"')
        rate = {"LOWER": .8, "SAME": 1, "HIGHER": 2 if "double" in row["price"].lower() else 1.25}[verdict]
        one["data"]["terms"] = [world.now // DAY, scene.place["id"], rate]
        return f"({value}. The keeper quotes {round(rate * 100)} percent of the usual price for the rest of the day.)"
    key, held = lease(scene, name)
    if held and held["who"] != one["id"]:
        return f"({name} has already been let or sold.)"
    if action == "improve":
        cost, words = row["better"][value]
        if not held or value in held["done"]:
            return ""
        held["done"].append(value)
    else:
        if held and not held.get("until"):
            return ""
        cost = row[action]
        until = (held.get("until") or world.now) + purse.SEASON if action == "rent" else 0
        held = dict(who=one["id"], until=until, done=held.get("done", []))
        words = ("They have rented it for a season." if until else "They own it outright.") + " " + row["comes with"]
    if one["data"]["coin"] < cost:
        return f"(They cannot pay {mortal.coins(cost)}.)"
    scene.on_coin(marks, one["name"], f"-{cost} CC", f"{action} {value or name}")
    world.set(key, held)
    return f"({one['name']} paid {mortal.coins(cost)} at {name}. {words})"
