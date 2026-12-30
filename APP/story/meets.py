"""The markets that meet at night. Word goes round, but what is on the cloth is seen only there."""
from __future__ import annotations

from functools import lru_cache
from random import Random
import re

from . import danger, families, great, hidden, houses, jungle, manuals, mortal, pace, purse, roads, sagas, treasures
from .world import COUNT, DAY, HOUR, listed, plain

HEARD = """NIGHT MARKET: {title}, {where}, every {nights} nights, next {when}. {heard}
When somebody seeks such a market, deals with cultivators without a house or wants to sell what a shop refuses, let them hear of it this way. Give its name and the way in. Only the game takes them there."""
THERE = """THE NIGHT MARKET, {title}, {where}. The party is here until it sets out for home. {see}
Keeper: {keeper}. Secret: {secret} Rules and what comes of breaking them: {rules}
On the cloth, each by its name. Say its price, never its secret. The game counts the money. For a thing or a deed judge what is offered and let it change hands only on agreement. For sale:
{goods}"""
WAITS = "{nights} have gone by in {town}. Say in two sentences how {who} spent them. "
GO = """({waits}The evening has gone by. {who} at {title}, {where}. Show how they get in: {heard} Then what they see, the keeper and two of the others, who hide their faces in different ways. They range from level {low} to {high}. Show the four things laid out and what each costs. Nothing has changed hands yet.)"""
HOME = "(On the way home from {title}. Tell how {who} get home untroubled, and what the streets are like at this hour.)"
STOP = """(On the way home from {title}, this lies in wait for {who}: {after} {foe}, {strength}, is there for that. Show the first sign of it, and stop before anybody lays hands on them.{care})"""
CAREFUL = """Does somebody say how they guard against being followed, recognised, robbed or stopped on their way home? Answer YES for a definite precaution like changing clothes or leaving by another way. NO for simply going home, even carefully."""
RECORD = "MARKET | shown or guarded (shown only if somebody at the market saw much money or something of worth in the party's hands; guarded if the player said how they guard against trouble on the way home)"
UNITS = {"copper": "CC", "cash": "CC", "silver": "ST", "gold": "GT"}


def price(text: str) -> int:
    """Copper cash, or zero for the bargains that have to be struck in person."""
    if match := re.fullmatch(r"(\w+) (cc|st|gt|cash|copper|silver|gold)(?:s| (?:taels?|pieces?|coins?))?", text.lower()):
        number, unit = match.groups()
        return int(COUNT.get(number, number)) * mortal.COINS[UNITS.get(unit, unit.upper())]
    return 0


@lru_cache(maxsize=None)
def every(land: str) -> dict[str, dict]:
    file = mortal.REGIONS / f"{land}_meets.md"
    out = {}
    for title, (line, *rows), goods in houses.blocks(file.read_text(encoding="utf-8") if file.exists() else ""):
        town, nights, levels, where = line.split(" | ")
        if land == "jungle" and town not in jungle.EDGE:
            continue
        one = {key.lower(): value for key, value in (row.split(": ", 1) for row in rows)}
        wares = [{"name": name, "cost": cost, "price": price(cost), "secret": secret} for name, cost, secret in (row.split(" | ") for row in goods)]
        out[title] = one | {"title": title, "town": town, "nights": int(nights), "levels": list(map(int, levels.split())), "where": where, "goods": wares}
    return out


def known(scene) -> dict[str, dict]:
    land = scene.land["key"]
    return {row["name"]: every(land)[row["name"]] for row in scene.world.rows("SELECT name FROM thing JOIN knows ON thing.id=knows.thing WHERE who=? AND region=? AND json_extract(data,'$.meet')", scene.actor["id"], land) if row["name"] in every(land)}


def hears(scene, prose: str) -> None:
    world, land, said = scene.world, scene.land["key"], plain(prose)
    for title, one in every(land).items():
        if plain(title) in said:
            row = world.one("SELECT id FROM thing WHERE region=? AND name=? AND json_extract(data,'$.meet')", land, title)
            world.learns([scene.actor["id"]], row["id"] if row else world.add("rumour", title, f"In {one['town']}, {one['where']}.", region=land, data={"meet": True}))


def left(scene, one: dict) -> int:
    """Day one, not day zero, is what the calendar calls the first day."""
    return -(scene.world.now // DAY + 1) % one["nights"]


def nights(many: int) -> str:
    return "a night" if many == 1 else f"{many} nights"


def stock(scene) -> list[dict]:
    """The same four all night, less what anybody in this world has taken away."""
    visit, world = scene.party["data"]["market"], scene.world
    title, day = visit["title"], visit["day"]
    sold = {row["name"] for row in world.rows("SELECT name FROM thing WHERE kind='item' AND json_extract(data,'$.market')=? AND json_extract(data,'$.day')=?", title, day)}
    dice = Random(f"{world.reign} {title} {day}")
    land = scene.land["key"]
    laid = dice.sample(every(land)[title]["goods"], 4)
    if dice.random() < .5:
        grade = max(1, treasures.carried(every(land)[title]["levels"][0]))
        key = manuals.choose(dice, manuals._every("techniques", grade), land, "shop")
        book = treasures.made(manuals.passed_on(dice, "techniques", key))
        laid[-1] = book | dict(price=book["worth"], cost=mortal.coins(book["worth"]), secret=book["about"])
    price = sagas.prices(scene)
    return [item | dict(price=cost, cost=mortal.coins(cost)) if (cost := price(item["name"], item["price"])) != item["price"] else item
            for item in laid if item["name"] not in sold]


def buys(scene) -> dict[str, str]:
    return {item["name"]: mortal.coins(paid) + (f" + {mortal.coins(trade)} in trade" if trade else "") for item in scene.items(scene.actor["id"])
            if treasures.tradable(item) and "cargo" not in item["data"] and ("treasure" in item["data"] or item["data"].get("worth")) for paid, trade in [purse.counter(scene, item)]}


def cards(scene, towns: list[dict]) -> list[dict]:
    visit = scene.party["data"].get("market")
    markets = known(scene)
    for town in towns:
        town["meets"] = []
        for title, one in markets.items():
            if one["town"] != town["title"]:
                continue
            row = {"title": title, "where": one["where"], "nights": one["nights"], "left": left(scene, one)}
            if visit and visit["title"] == title:
                row["goods"] = [{"name": item["name"], "cost": item["cost"], "money": bool(item["price"]), "can": item["price"] <= purse.funds(scene, "CC")} for item in stock(scene)]
                row["buys"] = buys(scene)
            town["meets"].append(row)
    return towns


def page(scene) -> str:
    land = scene.land["key"]
    if visit := scene.party["data"].get("market"):
        one = every(land)[visit["title"]]
        goods = "\n".join(f"- {item['name']}: {item['cost']}. Secret: {item['secret']}" for item in stock(scene))
        keeper, looks, secret = one["keeper"].split(" | ")
        return THERE.format(**(one | {"keeper": f"{keeper}. {looks}", "goods": goods}), secret=secret)
    town = families.town(scene)
    return "\n".join(HEARD.format(**one, when=f"in {nights(many)}" if (many := left(scene, one)) > 1 else "tomorrow night" if many else "tonight") for one in every(land).values() if one["town"] == town)


def meant(scene) -> dict:
    if "market" in scene.party["data"]:
        return {"Go home": ("homeward", "leave home return back away out depart", "leave the night market")} | {
            item["name"]: ("buy", f"buy {item['name']}", item["cost"]) for item in stock(scene) if item["price"]} | {
            f"Sell {name}": ("sell", f"sell {name}", worth) for name, worth in buys(scene).items()}
    if scene.stays or great.busy(scene):
        return {}
    town = families.town(scene)
    return {title: ("market", f"{title} night market", f"in {nights(many)}: wait for it and go there" if (many := left(scene, one)) else "go there tonight") for title, one in known(scene).items() if one["town"] == town}


def go(scene, marks: list[dict], title: str) -> str:
    world, land = scene.world, scene.land["key"]
    if scene.leads or title not in meant(scene):
        return ""
    one = every(land)[title]
    name, looks, secret = one["keeper"].split(" | ")
    keeper = roads._same(world, "person", land, name)
    who = keeper["id"] if keeper else world.add("person", name, looks, hidden=secret, region=land, place=scene.place["id"], data={"level": one["levels"][1]})
    world.learns(scene.ids, who)
    hears(scene, title)
    waits = ""
    if many := left(scene, one):
        scene.passes(world.now + many * DAY)
        waits = WAITS.format(nights=nights(many).capitalize(), town=one["town"], who=listed(scene.living))
    day = world.now // DAY
    world.set("clock", max(world.now, day * DAY + 21 * HOUR))
    pace.begins(scene, {})
    scene.party["data"]["market"] = {"title": title, "day": day, "keeper": who}
    return GO.format(**one, waits=waits, who=listed(scene.living), low=one["levels"][0], high=one["levels"][1])


def ware(visit, item):
    if "data" in item:
        return {"name": item["name"], "about": item["about"], "data": item["data"] | {"market": visit["title"], "day": visit["day"]}}
    return {"name": item["name"], "about": f"Bought at {visit['title']}.", "hidden": item["secret"], "data": {"market": visit["title"], "day": visit["day"], "worth": item["price"]}}


def take(scene, marks: list[dict], item: dict) -> str:
    """Money is counted here; a thing or a deed has already been agreed in the passage."""
    visit, one, name, cost = scene.party["data"]["market"], scene.actor, item["name"], item["price"]
    if not purse.charge(scene, marks, cost, "CC", name):
        return f"({one['name']} cannot pay {item['cost']} for {name}. The seller keeps it.)"
    if cost >= mortal.COINS["GT"]:
        visit["shown"] = True
    got = scene.world.add("item", holder=one["id"], region=scene.land["key"], **ware(visit, item))
    scene.world.learns([one["id"]], got)
    marks.append({"type": "got", "text": f"{one['name']} now carries: {name}"})
    return f"({one['name']} has bought {name} for {item['cost']}. Tell how it changes hands.)"


def sell(scene, marks: list[dict], name: str) -> str:
    visit, one = scene.party["data"]["market"], scene.actor
    if name not in buys(scene):
        return ""
    item = next(item for item in scene.items(one["id"]) if item["name"] == name)
    paid = purse.sold(scene, marks, item)
    scene.world.change(item["id"], f"Sold by {one['name']} at {visit['title']}", holder=visit["keeper"])
    if "treasure" in item["data"] or item["data"]["worth"] >= mortal.COINS["GT"]:
        visit["shown"] = True
    return f"({one['name']} has sold {name} for {paid}, no questions asked. Tell how it changes hands.)"


def home(scene, marks: list[dict], words: str, ask) -> str:
    visit = scene.party["data"].pop("market")
    one, who = every(scene.land["key"])[visit["title"]], listed(scene.living)
    scene.on_time(marks, "1 hour")
    if not hidden.falls(.5 if visit.get("shown") else .25):
        return HOME.format(**one, who=who)
    care = visit.get("guarded") or words and ask(CAREFUL, f"What they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES"
    level = mortal.chance.randint(*one["levels"])
    foe = scene.strangers()[0].rpartition(", ")[0]
    pace.begins(scene, {"threat": {"new": [(foe, level)], "wants": one["after"], "now": True}})
    if care:
        scene.party["data"]["threat"]["guarded"] = True
    return STOP.format(**one, who=who, foe=foe.partition(",")[0], strength=danger.stands(level), care=" Their precaution gives them warning." if care else "")
