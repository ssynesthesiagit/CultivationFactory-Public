"""The great days of a season, for whoever has qi: a run of bouts, and a sale. What opens for a day is an errand (standing.py).

The land's file says what is held for each standing, where and by whom. The game draws the prize and the lots, and who comes: the
cultivators of the town, and strangers who stay in the world afterwards. The bouts are fought like any other (fight.py). In the sale
others want the same things and have a limit, which only the game knows; whoever is outbid may not leave it at that. The game master
gets every step of it settled, and tells it.
"""
from __future__ import annotations

import re

from . import days, mind, mortal, standing, treasures
from .world import DAY, HOUR, clock_label

BOUTS = 3
STAYS = 12 * HOUR  # nobody waits longer for somebody who has walked off
WANTED = (.2, 1.2)  # how much of its price another one would pay for a thing in the sale
OPENS = .5  # where the bidding for it begins

ENTERS = """({name} has put their name down for {event}, at {at}. It is {clock}. {about} It is three bouts in a row, each until one is down. Whoever wins all three takes home the {prize} What {name} has to get past, one after the other:
{foes}
Write how {name} comes in, what the place is like, who watches, and how the first of the three looks {name} over. No blow falls yet.)"""
NEXT = " {host} has {pay} written down for {name}. {between}. Then the next one stands there: {foe} {about} Stop there."
WINS = " That was the last of the three, and {name} has won {event}. {host} has {pay} written down for {name}, and hands over the {prize} From now on {name} has it, and nobody takes it from them here. Show who hates that."
LOSES = " With that {name} is out of {event}, and {foe} goes home with the {prize}"
WAITS = "({foe} stands in the ring of {event} and waits for {name}. Nobody strikes in this passage; the bout begins when {name} steps in.)"
SALE = """({name} has come to {event}, at {at}. It is {clock}. {about} {rivals} have come to buy as well. Write how {name} comes in and finds a place, who else is there and how they look at each other. At the end the first thing is brought: {lot} Nobody bids yet.)"""
BID = "({event} goes on. The {lot} {came} Write the bidding as it is done here, what it looks like up close, and what those who did not get it do with their faces. {after})"
THEN = "Then the next thing is brought: {lot} Stop there; nobody bids on it yet."
CLOSES = "That was the last of it, and the lamps are put out."
LOOKS = "({event} is at this, and nobody bids on it in this passage: {lot})"
FOLLOWS = "({foe}, who was outbid for the {what}, has followed {name} and wants it, and will take it by force or by threat. This passage brings them, close and concrete. Stop at the moment before {name} decides.)"
BIDS = """You read what a player says their character does in a sale and answer one question: up to how much does the character bid now, as a number? NOTHING if they only look, talk, wait or ask.

""" + "\n\n".join(f"What they do: {does}\nAnswer: {answer}" for does, answer in (
    ("I raise my hand. Thirty.", "30"), ("I ask who owned it", "NOTHING"), ("I go up to 45 merit for the lamp and no further", "45"), ("I look at the two who are bidding", "NOTHING"),
    ("I lay a hundred and twenty tallies on the scale", "120"), ("I say that I paid 12 for a better one last year", "NOTHING")))
FIGURE = 'root ::= "NOTHING" | [1-9] [0-9]? [0-9]? [0-9]? [0-9]?'
NUMBER = re.compile(r"\d|\b(?:bid|offer|raise|tall(?:y|ies)|merit|gold|taels?|(?:thir|four|fif|six|seven|eigh|nine)teen|t(?:en|welve|wenty)|(?:thir|for|fif|six|seven|eigh|nine)ty|hundred)\b", re.I)


def coming(scene) -> dict | None:
    """The next great day for somebody of this standing, and how many days are left until then."""
    world, kind, data = scene.world, standing.of(scene), scene.actor["data"]
    if not kind or "bouts" not in kind:
        return None
    for left in range(days.SEASON):
        what = days.great(at := world.now + left * DAY)
        if what == "opening" and (opens := standing.opening(scene, at)) and opens["title"] not in data.get("served", []):
            return {"what": what, "left": left, "name": opens["title"], "at": opens["place"], "about": opens["about"], "prize": None}
        if what in kind and (world.setting("held") or {}).get(kind[what]["at"]) != at // DAY:
            offered = days.offered(world, kind[what]["at"], at, scene.actor["body"]["level"])
            return {**{key: kind[what][key] for key in ("name", "at", "about")}, "what": what, "left": left, "prize": offered[-1], "offered": offered}
    return None


def _when(left: int) -> str:
    return "today, until midnight" if not left else "tomorrow" if left == 1 else f"in {left} days"


def page(scene) -> str:
    """What people talk about where the character lives, for the game master."""
    if busy(scene) or not standing.of(scene) or not standing.home(scene) or not (day := coming(scene)):
        return ""
    best = f" The best of what is there: {treasures.told([day['prize']])}" if day["prize"] else ""
    return f"WHAT EVERYBODY HERE WAITS FOR\n{day['name']}, {_when(day['left'])}, at {day['at']}: {day['about']}{best}"


def meant(scene) -> dict[str, tuple[str, str, str]]:
    """What is held today, for words that go there: its name, the kind of turn it is, what it may be called, and no price."""
    if busy(scene) or not (day := coming(scene)) or day["left"] or day["what"] == "opening":
        return {}
    return {day["name"]: (day["what"], f"{day['name']} {day['at']} " + {"bouts": "bouts ring enter fight name", "sale": "sale auction bid"}[day["what"]], "")}


def busy(scene) -> dict | None:
    return scene.actor["data"].get("ring") or scene.actor["data"].get("sale")


# Who comes, and who leaves

def _gather(scene, event: dict, levels: list[int], marks: list[dict]) -> dict:
    """Everybody comes together. For each of these levels there is somebody from the town who is in one piece, or a stranger."""
    world, land, one = scene.world, scene.land, scene.actor
    world.set("clock", max(world.now, world.now // DAY * DAY + event["hour"] * HOUR))
    days.over(world, event["at"], world.now // DAY)  # it may go on past midnight, and nobody else holds it then
    scene.on_go(marks, event["at"])
    low = max(1, one["body"]["level"] // 5 * 5)
    here = [each for each in days.able(world, land, scene.place["id"], low, low // 5 * 5 + 4) if world.now - each["data"].get("fought", -DAY) >= DAY]
    mortal.chance.shuffle(here)
    guests, homes = [], {}
    for level in levels:
        fit = next((each for each in here if mind.level(each) == level and each["id"] not in guests), None)
        if not fit:
            taken = [row["name"] for row in world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")]
            name, words = mortal.stranger(mortal.chance, land, taken, 13 + 4 * level + mortal.chance.randrange(4))
            home = world.named(standing.of(scene).get("mat") or standing.of(scene)["at"], "place")["id"]
            fit = world.thing(world.add("person", name, f"{event['comer']}, {words}", place=home, region=land["key"], data={"level": level}))
        guests.append(fit["id"])
        homes[fit["id"]] = fit["place"]
    if host := world.named(event["host"], "person"):
        homes[host["id"]] = host["place"]
    for each in homes:
        world.change(each, place=scene.place["id"])
        world.learns(scene.ids, each)
    return {"event": event["name"], "at": scene.place["id"], "until": world.now + STAYS, "guests": guests, "homes": homes}


def _part(scene, now: dict) -> None:
    """It is over, and whoever came goes home."""
    world = scene.world
    for guest, home in now["homes"].items():
        if (one := world.thing(int(guest)))["place"] == now["at"] and not one["state"]:
            world.change(one["id"], place=home)


# The bouts

def _event(scene, what: str) -> dict:
    return standing.of(scene)[what]


def enter(scene, marks: list[dict]) -> str:
    """The character puts their name down: three to get past, the easiest first."""
    world, one, event = scene.world, scene.actor, _event(scene, "bouts")
    level, prize = one["body"]["level"], coming(scene)["prize"]
    low = max(1, level // 5 * 5)
    one["data"]["ring"] = ring = {**_gather(scene, event, [max(low, level - 1), level, min(low // 5 * 5 + 4, level + 1)], marks), "won": 0, "prize": prize}
    foes = [world.thing(guest) for guest in ring["guests"]]
    _next(scene, foes[0])
    return ENTERS.format(name=one["name"], event=event["name"], at=event["at"], clock=clock_label(world.now), about=event["about"], prize=treasures.told([prize]),
                         foes="\n".join(f"- {foe['name']}: {foe['about']}" for foe in foes))


def _next(scene, foe: dict) -> None:
    scene.world.change(foe["id"], data={**foe["data"], "level": mind.level(foe)})
    scene.party["data"]["fight"] = {"who": scene.actor["id"], "foe": foe["id"], "bout": True}


def fought(scene, marks: list[dict], foe: dict, won: bool | None) -> str:
    """After a bout: the next one, the prize, or the way out."""
    world, one, kind, event, ring = scene.world, scene.actor, standing.of(scene), _event(scene, "bouts"), scene.actor["data"].get("ring")
    if not ring:
        return ""
    prize, words = ring["prize"], {"name": one["name"], "event": event["name"], "host": event["host"], "prize": treasures.told([ring["prize"]])}
    if not won:
        _lost(scene, foe)
        return LOSES.format(foe=foe["name"], **words)
    ring["won"] += 1
    standing.pay(scene, marks, kind["pay"][ring["won"]], event["name"])
    words["pay"] = f"{kind['pay'][ring['won']]} {kind['unit']}"
    if ring["won"] < BOUTS:
        mortal.rest(one, event.get("healed", False))
        world.set("clock", world.now + HOUR)
        foe = world.thing(ring["guests"][ring["won"]])
        _next(scene, foe)
        return NEXT.format(between=event["between"], foe=foe["name"] + ".", about=foe["about"], **words)
    del one["data"]["ring"]
    _part(scene, ring)
    world.learns([one["id"]], days.takes(world, one, prize, "bouts", event, world.now))
    marks.append({"type": "got", "text": f"{one['name']} has won {event['name']} and now carries: {prize['name']}"})
    return WINS.format(**words)


def _lost(scene, winner: dict) -> None:
    """The character is out, and somebody else has the prize."""
    ring = scene.actor["data"].pop("ring")
    scene.party["data"].pop("fight", None)
    _part(scene, ring)
    days.takes(scene.world, winner, ring["prize"], "bouts", _event(scene, "bouts"), scene.world.now)


# The sale

def visit(scene, marks: list[dict]) -> str:
    """The character comes to the sale. What each thing is worth to somebody else is settled before the first bid."""
    world, one, event = scene.world, scene.actor, _event(scene, "sale")
    offered, level = coming(scene)["offered"], one["body"]["level"]
    one["data"]["sale"] = sale = {**_gather(scene, event, [level] * 3, marks), "lot": 0}
    sale["lots"] = [{**each, "asked": max(1, round(standing.cost(scene, each["worth"]) * OPENS)), "rival": mortal.chance.choice(sale["guests"]), "limit": round(standing.cost(scene, each["worth"]) * mortal.chance.uniform(*WANTED))} for each in offered]
    rivals = "; ".join(f"{world.thing(guest)['name']}, {world.thing(guest)['about']}" for guest in sale["guests"])
    return SALE.format(name=one["name"], event=event["name"], at=event["at"], clock=clock_label(world.now), about=event["about"], rivals=rivals, lot=treasures.told(sale["lots"][:1]))


def bids(scene, words: str, ask) -> str:
    """How much the player's own words bid on what is being sold now."""
    if "sale" not in scene.actor["data"] or not NUMBER.search(words):
        return ""
    said = ask(BIDS, f"What they do: {words}\nAnswer:", FIGURE)
    return said if said.isdigit() else ""


def bid(scene, marks: list[dict], most: str) -> str:
    """One thing is sold: to the character if they go higher than anybody else, for a step more than that one; or to the other one."""
    world, one, name, sale, unit = scene.world, scene.actor, scene.actor["name"], scene.actor["data"]["sale"], standing.of(scene)["unit"]
    lot, up_to = sale["lots"][sale["lot"]], min(int(most), int(standing.has(scene)))
    rival, asked, limit, step = world.thing(lot["rival"]), lot["asked"], lot["limit"], max(1, lot["asked"] // 20)
    if up_to >= asked and up_to > limit:
        paid = max(asked, min(up_to, limit + step))
        standing.pay(scene, marks, -paid, lot["name"])
        world.learns([one["id"]], treasures.lay(world, lot, one["id"], scene.land["key"]))
        marks.append({"type": "got", "text": f"{one['name']} now carries: {lot['name']}"})
        came = f"was opened at {asked} {unit}, and {name} has it for {paid}, and has it in their hands now. " + (f"{rival['name']} went along up to {limit} and had to let it go." if limit >= asked else "Nobody else wanted it.")
        if limit >= asked:
            world.feels(rival["id"], one["id"], -2, f"was outbid by them for the {lot['name']}")
            if mind.does(rival, "weaker", world.bond(rival["id"], one["id"])) == 0:
                one["data"]["followed"] = {"who": rival["id"], "what": lot["name"]}
    elif limit >= asked:
        paid = max(asked, up_to + step)
        world.learns(scene.ids, days.takes(world, rival, lot, "sale", _event(scene, "sale"), world.now))
        came = f"was opened at {asked} {unit}, and {rival['name']} has it for {paid}. " + (f"{name} went along up to {up_to} and let it go." if up_to >= asked else f"{name} did not bid.")
    else:
        came = f"was opened at {asked} {unit}, nobody bid, and it goes back into the chest."
    world.set("clock", world.now + 20)
    sale["lot"] += 1
    if left := sale["lots"][sale["lot"]:]:
        after = THEN.format(lot=treasures.told(left[:1]))
    else:
        _part(scene, one["data"].pop("sale"))
        after = CLOSES
    return BID.format(event=sale["event"], lot=lot["name"], came=came, after=after)


def snatched(scene, name: str) -> dict | None:
    """Somebody runs off with what is being sold."""
    sale = scene.actor["data"].get("sale")
    lot = sale and next((each for each in sale["lots"][sale["lot"]:] if each["name"].lower() == name.lower()), None)
    if lot:
        sale["lots"].remove(lot)
        if not sale["lots"][sale["lot"]:]:
            _part(scene, scene.actor["data"].pop("sale"))
    return lot


# Between the steps of it

def now(scene) -> str:
    """What the game master has to know of it while the player does something else."""
    one, world = scene.actor, scene.world
    if ring := one["data"].get("ring"):
        return WAITS.format(foe=world.thing(ring["guests"][ring["won"]])["name"], event=ring["event"], name=one["name"])
    if sale := one["data"].get("sale"):
        return LOOKS.format(event=sale["event"], lot=treasures.told([sale["lots"][sale["lot"]]]))
    if (after := one["data"].pop("followed", None)) and not (foe := world.thing(after["who"]))["state"]:
        with world.saving():
            world.change(foe["id"], place=scene.place["id"])
        return FOLLOWS.format(foe=foe["name"], what=after["what"], name=one["name"])
    return ""


def after(scene) -> list[dict]:
    """Whoever has left the place, or let half a day go by, is out of it."""
    if not (now := busy(scene)) or scene.place["id"] == now["at"] and scene.world.now < now["until"] and not scene.actor["state"]:
        return []
    if "ring" in scene.actor["data"]:
        _lost(scene, scene.world.thing(now["guests"][-1]))
    else:
        _part(scene, scene.actor["data"].pop("sale"))
    return [{"type": "gone", "text": f"{now['event']} has gone on without {scene.actor['name']}"}]


def view(scene) -> dict | None:
    """What the page shows of it."""
    data, shown = scene.actor["data"], lambda each: {"name": treasures.label(each), "text": treasures.text(each)}
    if ring := data.get("ring"):
        return {"name": ring["event"], "won": ring["won"], "of": BOUTS, "prize": shown(ring["prize"])}
    if sale := data.get("sale"):
        lot, unit = sale["lots"][sale["lot"]], standing.of(scene)["unit"]
        return {"name": sale["event"], "lot": shown(lot), "asked": lot["asked"], "unit": unit, "has": int(standing.has(scene)), "number": sale["lot"] + 1, "of": len(sale["lots"])}
    if not (day := coming(scene)):
        return None
    return {**{key: day[key] for key in ("what", "name", "at", "about", "left")}, "when": _when(day["left"]), "prize": day["prize"] and shown(day["prize"]),
            "open": not day["left"] and day["what"] != "opening" and standing.home(scene) and "errand" not in data and "storm" not in data}
