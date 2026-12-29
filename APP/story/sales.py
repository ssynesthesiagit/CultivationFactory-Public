"""Where the land has its own auctioneers, they bring their own bidders and stories to the great day."""
from __future__ import annotations

from functools import lru_cache
from random import Random
import re

from . import atlas, hidden, libraries, masterworks, mortal, roads, treasures, veins, wilds
from .world import DAY

LIMIT = (0, .8, 1.1, 1.6, 2.5)


@lru_cache(maxsize=None)
def read(land):
    file = mortal.REGIONS / f"{land}_sales.md"
    if not file.exists():
        return
    _, houses, bidders, lots = re.split(r"^# (?:Houses|Bidders|Lots)$", file.read_text(), flags=re.M)

    def rows(text, hall=False):
        for block in text.split("\n## ")[1:]:
            name, *lines = block.strip().splitlines()
            parts, rest = ([], lines) if hall else (lines[0].split(" | "), lines[1:])
            about = rest.pop(0) if parts else ""
            yield name, parts, about, dict(line.split(": ", 1) for line in rest)

    halls = {name: row for name, _, _, row in rows(houses, True)}
    buyers = [dict(name=name, age=age, level=int(level), purse=int(purse), wants=wants, about=about, **row)
              for name, (age, level, purse, wants), about, row in rows(bidders)]
    goods = [dict(name=name, kind=kind, opening=int(cost.replace(",", "")), level=int(level), about=about, **row)
             for name, (kind, cost, level), about, row in rows(lots)]
    return halls, buyers, goods


def event(world, land, sale, at):
    if not (pages := read(land)):
        return sale
    name, hall = Random(f"{world.reign} {sale['at']} {at // DAY}").choice(list(pages[0].items()))
    return sale | {"name": name, "about": hall["Hall"] + " " + hall["Rule"], "host": hall["Host"].split(" | ")[0], "hall": hall}


def lots(world, land, where, level, dice, known=()):
    """A founder's tablet stays at the sale its clues lead to. Every copy for sale is a book one can learn from."""
    pieces = [treasures.made(spec, known=True) for spec in masterworks.at(world, land, where)]
    there = treasures.there(world)
    piece = next((book for book in pieces if book["name"] not in there), None)
    possible = [row for row in read(land)[2] if row["level"] <= level and row["kind"] != "piece"]
    unseen = [title for title, site in veins.every(land).items() if site["kind"] == "hidden" and title not in known]
    routes = [row for row in possible if row["kind"] == "vein"]
    if len(routes) > len(unseen):
        for row in dice.sample(routes, len(routes) - len(unseen)):
            possible.remove(row)
    chosen = dice.sample(possible, min(4, len(possible)))
    if piece and (slots := [row for row in read(land)[2] if row["kind"] == "piece" and row["level"] <= level]):
        chosen.append(dice.choice(slots))
    out = []
    for row in chosen:
        kind, price = row["kind"], row["opening"]
        if kind == "piece":
            item = piece
        elif kind == "book":
            item = treasures.draw(dice, max(1, treasures.carried(level)), "manual", luck=0, land=land, place="heir")
        else:
            item = {"name": row["name"], "data": {"lot": kind}, "worth": price * 100}
        out.append(item | {"opening": price, "type": kind, "about": item["about"] if kind == "book" else row["about"], "hidden": row["True"] + " " + row["Use"]})
    from . import slips
    if jade := slips.draw(world, dice, land, "auction"):
        out.append(jade | {"opening": jade["worth"] // 100, "type": "book", "hidden": "The auctioneer has not tested the jade."})
    return sorted(out, key=lambda item: item["opening"])


def bidders(scene, event):
    world, land = scene.world, scene.land["key"]
    dice = Random(f"{world.reign} {event['name']} {world.now // DAY}")
    buyers = dice.sample(read(land)[1], 4)
    host, age, looks, _ = event["hall"]["Host"].split(" | ", 3)
    for row in [*buyers, dict(name=host, age=age, about=looks, level=0)]:
        person = roads._same(world, "person", land, row["name"])
        key = person["id"] if person else world.add("person", row["name"], f"{row['age']}. {row['about']}", region=land, place=world.town(scene.place["id"]), data={"level": row["level"]})
        if "purse" in row:
            yield key, row


def auction(event, sale, offered, buyers):
    sale["lots"] = []
    for lot in offered:
        want = {"book": "books", "piece": "books", "teacher": "books", "beast": "arms", "vein": "pills"}.get(lot["type"], "relics")
        rival = mortal.chance.choice([key for key, row in buyers.items() if row["wants"] in ("anything", want)] or list(buyers))
        row = buyers[rival]
        limit = round(lot["opening"] * LIMIT[row["purse"]] * mortal.chance.uniform(.9, 1.25))
        sale["lots"].append(lot | {"asked": lot["opening"], "limit": limit, "rival": rival, "loses": row["Loses"]})
    return " ".join(f"{row['name']}. {row['about']} {row['Bids']} In private: {row['Talk']}" for row in buyers.values()) + f" Host: {event['hall']['Host']}. Secret: {event['hall']['Back']}"


def won(scene, lot):
    world, land, one = scene.world, scene.land["key"], scene.actor
    if lot["type"] == "vein":
        known = wilds._heard(scene)
        site = mortal.chance.choice([site for title, site in veins.every(land).items() if site["kind"] == "hidden" and title not in known])
        place = wilds._place(scene, site["title"], site["about"], site["at"], site["by"], vein=True)
        world.learns([one["id"]], place)
        return f"The route to {site['title']} is theirs now."
    if lot["type"] == "pass":
        lib = next(row for row in libraries.nearby(scene) if row["kind"] == "house")
        one["data"].setdefault("passes", {})[lib["title"]] = world.now + len(scene.land["year"]) * 15 * DAY
        return f"The keeper of {lib['title']} must admit them for a year."
    if lot["type"] == "place":
        site = hidden.new(scene)
        spot = atlas.beside(land, atlas.spot(scene), mortal.chance, (3, 60), away=True)
        world.learns([one["id"]], hidden.lies(scene, site, spot))
        return f"The map shows the way to {site['title']}."
    if lot["type"] == "deed":
        one["data"].setdefault("estate", {})[lot["name"]] = scene.land["map"]["town"]
        return "They may live there now."
    return ""
