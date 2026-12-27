"""The great days of a season, for whoever has qi: a run of bouts, and a sale. What opens for a day is an errand (standing.py), and a war
has a file of its own (war.py).

The land's file says what is held for each standing, where and by whom. The game draws the prize and the lots, and who comes: the
cultivators of the town, and strangers who stay in the world afterwards. The bouts are fought like any other (fight.py): eight, or as
many as the land's file says, up to sixty-four, go against each other, two by two, until one is left, and what is not before the player's eyes is fought
out meanwhile. The player goes in, or only watches. In the sale others want the same things and have a limit, which only the game knows; whoever is outbid may not
leave it at that. The game master gets every step of it settled, and tells it.
"""
from __future__ import annotations

import re

from . import caves, days, doors, halls, mind, mortal, standing, treasures, war
from .world import DAY, HOUR, clock_label, counted

STEPS = ("ring", "war", "hall", "cave", "door")  # what a character may be in the middle of, each under its name in their record
NEAR = 8  # so many of those in the ring stand around it from the beginning, and whoever comes from elsewhere steps up when it is their turn
TOLD = 4  # and so many bouts of a round are spoken of by name
STAYS = 12 * HOUR  # nobody waits longer for somebody who has walked off
WANTED = (.2, 1.2)  # how much of its price another one would pay for a thing in the sale
OPENS = .5  # where the bidding for it begins

ENTERS = """({name} has put their name down for {event}, at {at}. {rules}
{pairs}
Write how {name} comes in, what the place is like, who watches, and how {foe} looks {name} over. No blow falls yet.)"""
LOOKS_ON = """({name} has come to watch {event}, at {at}. {rules}
{pairs}
Write how {name} comes in and finds a place, what it is like there, who else watches and what they say of those who fight today, and how {front} and {foe}, who go first, walk in. No blow falls yet.)"""
RULES = "It is {clock}. {about} {many} go against each other, two by two, each bout until one is down, and whoever wins goes on against the next winner, until one is left. That one takes home the {prize} The first round:"
PAID = " {host} has {pay} written down for {name}."
STANDS_YET = " In a ring that is enough: whoever has more left in them goes on, and everybody sees that it is {front}."
LOSES = " With that {name} is out of {event}, and {foe} goes on."
NEXT = """ The others have not been idle.{results} {foe} goes on against {front}, and this is how it went between {foe} and {other}:
{story}
{between}, and the passage ends as {front} and {foe} face each other. No blow of theirs falls yet."""
ALSO = " In a last paragraph of its own come three or four sentences on the bout between {foe} and {other}, which {name} only watches: those two strike at each other and nobody else."
WINS = " That was the last bout, and {name} has won {event}. {host} hands over the {prize} From now on {name} has it, and nobody takes it from them here. Show who hates that."
CROWNS = " That was the last bout. {front} has won {event}, and {host} hands over the {prize} Show what {front} does with that, and how the place empties."
WAITS = "({foe} stands in the ring of {event} and waits for {name}. Nobody strikes in this passage; the bout begins when {name} steps in.)"
STANDS = "({front} and {foe} stand in the ring of {event} and wait for the sign. Nobody strikes in this passage.)"
SALE = """({name} has come to {event}, at {at}. It is {clock}. {about} {rivals} have come to buy as well. Write how {name} comes in and finds a place, who else is there and how they look at each other. At the end the first thing is brought: {lot} Nobody bids yet.)"""
BID = "({event} goes on. The {lot} {came} Write the bidding as it is done here, what it looks like up close, and what those who did not get it do with their faces. {after})"
THEN = "Then the next thing is brought: {lot} Stop there; nobody bids on it yet."
CLOSES = "That was the last of it, and the lamps are put out."
LOOKS = "({event} is at this, and nobody bids on it in this passage: {lot})"
FOLLOWS = "({foe}, who wanted the {what} and went away without it, has followed {name}, and will take it by force or by threat. This passage brings them, close and concrete. Stop at the moment before {name} decides.)"
BIDS = """You read what a player says their character does in a sale and answer one question: up to how much does the character bid now, as a number? NOTHING if they only look, talk, wait or ask.

""" + "\n\n".join(f"What they do: {does}\nAnswer: {answer}" for does, answer in (
    ("I raise my hand. Thirty.", "30"), ("I ask who owned it", "NOTHING"), ("I go up to 45 merit for the lamp and no further", "45"), ("I look at the two who are bidding", "NOTHING"),
    ("I lay a hundred and twenty tallies on the scale", "120"), ("I say that I paid 12 for a better one last year", "NOTHING")))
FIGURE = 'root ::= "NOTHING" | [1-9] [0-9]? [0-9]? [0-9]? [0-9]?'
NUMBER = re.compile(r"\d|\b(?:bid|offer|raise|tall(?:y|ies)|merit|gold|taels?|(?:thir|four|fif|six|seven|eigh|nine)teen|t(?:en|welve|wenty)|(?:thir|for|fif|six|seven|eigh|nine)ty|hundred)\b", re.I)


def coming(scene) -> dict | None:
    """The next great day for somebody of this standing, and how many days are left until then."""
    world, kind, data = scene.world, standing.of(scene), scene.actor["data"]
    if not kind or "bouts" not in kind or scene.city:
        return None
    for left in range(days.SEASON):
        what = days.great(at := world.now + left * DAY)
        if what == "opening" and (opens := standing.opening(scene, at)) and opens["title"] not in data.get("served", []):
            return {"what": what, "left": left, "name": opens["title"], "at": opens["place"], "about": opens["about"], "talk": opens["about"], "prize": None}
        if what == "war" and (world.setting("held") or {}).get((this := war.breaks(world, scene.land, at))["place"]) != at // DAY:
            return {"what": what, "left": left, "name": this["event"], "at": this["place"], "about": this["about"], "talk": this["before" if left else "about"], "prize": None}
        if what in kind and (world.setting("held") or {}).get(kind[what]["at"]) != at // DAY:
            offered = days.offered(world, what, kind[what]["at"], at)
            talk = kind[what]["about"] + f" {counted(size(kind[what])).capitalize()} go in, and one is left." * (what == "bouts")
            return {**{key: kind[what][key] for key in ("name", "at", "about")}, "talk": talk, "what": what, "left": left, "prize": offered[-1], "offered": offered}
    return None


def _when(left: int) -> str:
    return "today, until midnight" if not left else "tomorrow" if left == 1 else f"in {left} days"


def page(scene) -> str:
    """What people talk about where the character lives, for the game master."""
    if busy(scene) or not standing.of(scene) or not standing.home(scene) or not (day := coming(scene)):
        return ""
    best = f" The best of what is there: {treasures.told([day['prize']])}" if day["prize"] else ""
    return f"WHAT EVERYBODY HERE WAITS FOR\n{day['name']}, {_when(day['left'])}, at {day['at']}: {day['talk']}{best}"


def meant(scene) -> dict[str, tuple[str, str, str]]:
    """What is held today, for words that go there: its name, the kind of turn it is, what it may be called, and no price."""
    if busy(scene) or waits(scene) or not (day := coming(scene)) or day["left"] or day["what"] == "opening" or not standing.home(scene):
        return {}
    where = f"{day['name']} {day['at']} "
    if day["what"] == "sale":
        return {day["name"]: ("sale", where + "sale auction bid", "")}
    if day["what"] == "war":
        return {f"Go out to {day['name']}": ("war", where + "war battle fight line out join stand", "")}
    return {f"Fight in {day['name']}": ("bouts", where + "bouts ring enter fight name", ""), f"Watch {day['name']}": ("bouts", where + "bouts ring watch look", "")}


def _own(one: dict) -> dict | None:
    """What this character has steps to take in: a tournament, a war, a school, a bout for a room or one at the gate of a house."""
    return next((one["data"][each] for each in STEPS if each in one["data"]), None)


def busy(scene) -> dict | None:
    """What the party is in the middle of. A sale is there for all of them, and the rest is one's own, with the others beside them."""
    return scene.party["data"].get("sale") or next(filter(None, map(_own, scene.players)), None)


def waits(scene) -> dict | None:
    """The character whose next fight, in the ring, in a war, in a school, for a room or at a gate, waits for them, whatever they and their friends do before it."""
    whose = scene.party["data"].get("fight", {}).get("who")
    return next((one for one in scene.players if one["id"] == whose and {*STEPS} & one["data"].keys()), None)


FIRST = "One bout at a time: somebody here has one before them already."  # those who are together have one place for a bout that waits


# Who comes, and who leaves

def _gather(scene, event: dict, levels: list[int], marks: list[dict]) -> dict:
    """Everybody comes together."""
    world = scene.world
    world.set("clock", max(world.now, world.now // DAY * DAY + event["hour"] * HOUR))
    days.over(world, event["at"], world.now // DAY)  # it may go on past midnight, and nobody else holds it then
    scene.on_go(marks, event["at"])
    homes = {each["id"]: each["place"] for each in standing.company(scene, levels)}
    guests = list(homes)
    if host := world.named(event["host"], "person"):
        homes[host["id"]] = host["place"]
    for each in homes:
        world.change(each, place=scene.place["id"])
        world.learns(scene.ids, each)
    return {"event": event["name"], "at": scene.place["id"], "until": world.now + STAYS, "guests": guests, "homes": homes}


def _part(scene, now: dict) -> None:
    """It is over, and whoever came goes home. Those who came against the town have none here."""
    world = scene.world
    for guest, home in now["homes"].items():
        if (one := world.thing(int(guest)))["place"] == now["at"] and not one["state"]:
            world.change(one["id"], place=home) if home or "comes" in one["data"] else war.off(world, one)


# The bouts

def _event(scene, what: str) -> dict:
    return standing.of(scene)[what]


def size(event: dict) -> int:
    """How many go in, which is twice as many for every further round."""
    return event.get("field", days.FIELD)


def _rounds(ring: dict) -> int:
    return len(ring["field"]).bit_length() - 1


def enter(scene, marks: list[dict], how: str) -> str:
    """The character puts their name down, or has come to watch. Those who go in are of the character's realm, whatever their own level, and the further on, the stronger those who are left."""
    world, one, event = scene.world, scene.actor, _event(scene, "bouts")
    prize, plays, low = coming(scene)["prize"], not how.startswith("Watch"), standing.rungs(scene)[0]
    levels = days.field(size(event), low)[:size(event) - plays]
    ring = {**_gather(scene, event, levels[:NEAR - plays], marks), "round": 0, "prize": prize}
    field = [one] * plays + [world.thing(guest) for guest in ring["guests"]] + days.comers(world, scene.land, event, levels[NEAR - plays:])
    one["data"]["ring"] = ring | {"field": [each["id"] for each in field], "front": field[0]["id"]}
    _next(scene, field[1])
    known = lambda each: each["name"] if each is one else f"{each['name']} ({each['about'].rstrip('.')})"
    pairs = [f"- {known(first)} against {known(other)}" for first, other in zip(field[:2 * TOLD:2], field[1::2])]
    if len(field) > 2 * TOLD:
        pairs.append(f"- and {counted(len(field) // 2 - TOLD)} more bouts")
    return (ENTERS if plays else LOOKS_ON).format(name=one["name"], event=event["name"], at=event["at"], front=field[0]["name"], foe=field[1]["name"], pairs="\n".join(pairs),
                                                  rules=RULES.format(many=counted(len(field)).capitalize(), clock=clock_label(world.now), about=event["about"], prize=treasures.told([prize])))


def _next(scene, foe: dict) -> None:
    if foe["place"] is None:  # they have waited their turn somewhere in the crowd
        scene.world.change(foe["id"], place=scene.place["id"])
        scene.world.learns(scene.ids, foe["id"])
        scene.actor["data"]["ring"]["homes"][foe["id"]] = None
    scene.party["data"]["fight"] = {"who": scene.actor["id"], "sides": [[scene.actor["data"]["ring"]["front"]], [foe["id"]]], "bout": True}


def meanwhile(scene) -> tuple[list, list]:
    """Who else fights it out: those whose end is told together with what the player sees next, and those of later on.
    Of each group in the ring one is left, and meets whoever has won before the player's eyes. In a war, whoever stands further along."""
    whose = (waits(scene) or scene.actor)["data"]
    if "war" in whose:
        return whose["war"]["knots"][1:], []
    ring = whose.get("ring")
    groups = [[[each] for each in ring["field"][2 ** number:2 ** (number + 1)]] for number in range(ring["round"] + 1, _rounds(ring))] if ring else []
    return groups[:1], groups[1:]


def ahead(sides: list[list[dict]], fought: dict) -> int:
    """Which side goes on where somebody has to: the one that has won, or, if neither fell, the one that has more left of its strength."""
    left = [each["hp"] / each["full"] for each in (fought["each"][one["id"]] for (one, *_) in sides)]
    return int(left[1] > left[0]) if fought["won"] is None else fought["won"]


def fought(scene, marks: list[dict], front: dict, sides: list[list[dict]], bout: dict) -> tuple[str, str]:
    """After a bout of these two, ``front`` goes on: against whoever is left of those who fought beside it, or home with the prize. Returns how that went, and what else is to be told."""
    world, one, kind, event, ring = scene.world, scene.actor, standing.of(scene), _event(scene, "bouts"), scene.actor["data"]["ring"]
    words = {"name": one["name"], "event": event["name"], "host": event["host"], "prize": treasures.told([ring["prize"]]), "front": front["name"], "foe": front["name"]}
    played, ring["front"], told = ring["front"] == one["id"], front["id"], ""
    if bout["won"] is None:
        told = STANDS_YET.format(**words)
        marks.append({"type": "", "text": f"{front['name']} has more left and goes on"})
    ring["round"] += 1
    if front is one:
        standing.pay(scene, marks, kind["pay"][ring["round"]], event["name"])
        told += PAID.format(pay=f"{kind['pay'][ring['round']]} {kind['unit']}", **words)
    elif played:
        told += LOSES.format(**words)
    if ring["round"] == _rounds(ring):
        del one["data"]["ring"]
        _part(scene, ring)
        (last,) = next(side for side in sides if side[0]["id"] != front["id"])
        world.learns([one["id"]], days.takes(world, front, ring["prize"], "bouts", {**event, "foe": last["name"]}, world.now))
        if front is one:
            marks.append({"type": "got", "text": f"{one['name']} has won {event['name']} and now carries: {ring['prize']['name']}"})
        return told + (WINS if front is one else CROWNS).format(**words), ""
    ends = [(each["sides"][each["on"]][0], each["sides"][not each["on"]][0]) for each in bout["beside"]]
    foe, other = ends[-1]
    if front is one:
        mortal.rest(one, event.get("healed", False))
    world.set("clock", world.now + HOUR)
    _next(scene, foe)
    return told + NEXT.format(**words | {"foe": foe["name"], "other": other["name"], "story": bout["beside"][-1]["story"], "results": "".join(f" {winner['name']} beat {loser['name']}." for winner, loser in ends[:-1][-TOLD:]),
                                         "between": event["between"] if front is one else "An hour goes by"}), ALSO.format(foe=foe["name"], other=other["name"], name=one["name"])


# The sale

def visit(scene, marks: list[dict]) -> str:
    """The character comes to the sale. What each thing is worth to somebody else is settled before the first bid."""
    world, one, event = scene.world, scene.actor, _event(scene, "sale")
    offered = coming(scene)["offered"]
    scene.party["data"]["sale"] = sale = {**_gather(scene, event, standing.levels(scene, 3), marks), "lot": 0}
    sale["lots"] = [{**each, "asked": max(1, round(standing.cost(scene, each["worth"]) * OPENS)), "rival": mortal.chance.choice(sale["guests"]), "limit": round(standing.cost(scene, each["worth"]) * mortal.chance.uniform(*WANTED))} for each in offered]
    rivals = "; ".join(f"{world.thing(guest)['name']}, {world.thing(guest)['about']}" for guest in sale["guests"])
    return SALE.format(name=one["name"], event=event["name"], at=event["at"], clock=clock_label(world.now), about=event["about"], rivals=rivals, lot=treasures.told(sale["lots"][:1]))


def bids(scene, words: str, ask) -> str:
    """How much the player's own words bid on what is being sold now."""
    if "sale" not in scene.party["data"] or not NUMBER.search(words):
        return ""
    said = ask(BIDS, f"What they do: {words}\nAnswer:", FIGURE)
    return said if said.isdigit() else ""


def bid(scene, marks: list[dict], most: str) -> str:
    """One thing is sold: to the character if they go higher than anybody else, for a step more than that one; or to the other one."""
    world, one, name, sale, unit = scene.world, scene.actor, scene.actor["name"], scene.party["data"]["sale"], standing.of(scene)["unit"]
    lot, up_to = sale["lots"][sale["lot"]], min(int(most), int(standing.has(scene)))
    rival, asked, limit, step = world.thing(lot["rival"]), lot["asked"], lot["limit"], max(1, lot["asked"] // 20)
    if up_to >= asked and up_to > limit:
        paid = max(asked, min(up_to, limit + step))
        standing.pay(scene, marks, -paid, lot["name"])
        world.learns([one["id"]], treasures.lay(world, lot, one["id"], scene.land["key"]))
        marks.append({"type": "got", "text": f"{one['name']} now carries: {lot['name']}"})
        came = f"was opened at {asked} {unit}, and {name} has it for {paid}, and has it in their hands now. " + (f"{rival['name']} went along up to {limit} and had to let it go." if limit >= asked else "Nobody else wanted it.")
        if limit >= asked:
            envies(scene, rival, lot["name"])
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
        _part(scene, scene.party["data"].pop("sale"))
        after = CLOSES
    return BID.format(event=sale["event"], lot=lot["name"], came=came, after=after)


def envies(scene, rival: dict, what: str) -> None:
    """Somebody else wanted what the character has now, and may not leave it at that."""
    world, one = scene.world, scene.actor
    world.feels(rival["id"], one["id"], -2, f"wanted the {what}, which they have now")
    if mind.toward(scene, rival, "weaker") == 0:
        one["data"]["followed"] = {"who": rival["id"], "what": what}


def snatched(scene, name: str) -> dict | None:
    """Somebody runs off with what is being sold."""
    sale = scene.party["data"].get("sale")
    lot = sale and next((each for each in sale["lots"][sale["lot"]:] if each["name"].lower() == name.lower()), None)
    if lot:
        sale["lots"].remove(lot)
        if not sale["lots"][sale["lot"]:]:
            _part(scene, scene.party["data"].pop("sale"))
    return lot


# Between the steps of it

def now(scene) -> str:
    """What the game master has to know of it while the player does something else."""
    one, world = next(filter(_own, (scene.actor, *scene.players)), scene.actor), scene.world
    if "war" in one["data"]:
        return war.now(world, one)
    if "hall" in one["data"]:
        return halls.now(scene, one)
    if "cave" in one["data"]:
        return caves.now(scene, one)
    if "door" in one["data"]:
        return doors.now(scene, one)
    if ring := one["data"].get("ring"):
        front, foe = (world.thing(each)["name"] for (each,) in scene.party["data"]["fight"]["sides"])
        return (WAITS if ring["front"] == one["id"] else STANDS).format(front=front, foe=foe, event=ring["event"], name=one["name"])
    if sale := scene.party["data"].get("sale"):
        return LOOKS.format(event=sale["event"], lot=treasures.told([sale["lots"][sale["lot"]]]))
    if (after := one["data"].pop("followed", None)) and not (foe := world.thing(after["who"]))["state"]:
        with world.saving():
            world.change(foe["id"], place=scene.place["id"])
        scene.party["data"]["threat"] = {"who": foe["id"], "wants": f"{foe['name']} wants the {after['what']}, which {one['name']} has now."}
        return FOLLOWS.format(foe=foe["name"], what=after["what"], name=one["name"])
    return ""


def after(scene) -> list[dict]:
    """Whoever has left the place, or let half a day go by, is out of it, and friends go everywhere together."""
    mine, marks = scene.actor, []
    for scene.actor in scene.players:
        marks += _out(scene)
    scene.actor = mine
    return marks


def _out(scene) -> list[dict]:
    now, gone = _own(scene.actor) or scene.actor["data"].get("field"), scene.actor["state"]
    now = now or not gone and scene.party["data"].get("sale")  # it goes on for the others when one of them is dead
    return leaves(scene) if now and (gone or scene.place["id"] != now["at"] or scene.world.now >= now["until"]) else []


def leaves(scene) -> list[dict]:
    """The character turns their back on whatever they are in the middle of."""
    if not (now := _own(scene.actor) or scene.party["data"].get("sale") or scene.actor["data"].get("field")):
        return []
    marks = []
    if "war" in scene.actor["data"]:
        war.ends(scene)
    if field := scene.actor["data"].pop("field", None):
        _part(scene, field)
        if field is now:  # it was over, and they have only stayed until now
            return []
    elif "ring" in scene.actor["data"]:
        ring, foe = scene.actor["data"].pop("ring"), scene.party["data"].pop("fight")["sides"][1][0]
        _part(scene, ring)
        left = [foe, *([ring["front"]] if ring["front"] != scene.actor["id"] else []), *ring["field"][2 ** (ring["round"] + 1):]]  # whoever is out already does not win it
        event, (last, *more) = _event(scene, "bouts"), [scene.world.thing(each) for each in left]
        if more:
            days.bouts(scene.world, scene.land, event, ring["prize"], [last, *more], scene.world.now)
        else:  # it was the last bout, and the other one has won it
            days.takes(scene.world, last, ring["prize"], "bouts", {**event, "foe": scene.actor["name"]}, scene.world.now)
    elif "hall" in scene.actor["data"]:
        halls.leaves(scene, marks)
    elif "cave" in scene.actor["data"]:
        return [caves.leaves(scene)]
    elif "door" in scene.actor["data"]:
        return [doors.leaves(scene)]
    else:
        _part(scene, scene.party["data"].pop("sale"))
    return [{"type": "gone", "text": f"{now['event']} has gone on without {scene.actor['name']}"}, *marks]


def view(scene) -> dict | None:
    """What the page shows of it."""
    data, shown = scene.actor["data"], lambda each: {"name": treasures.label(each), "text": treasures.text(each)}
    if "war" in data:
        return war.view(data["war"])
    if ring := data.get("ring"):
        return {"name": ring["event"], "number": ring["round"] + 1, "of": _rounds(ring), "prize": shown(ring["prize"])}
    if sale := scene.party["data"].get("sale"):
        lot, unit = sale["lots"][sale["lot"]], standing.of(scene)["unit"]
        return {"name": sale["event"], "lot": shown(lot), "asked": lot["asked"], "unit": unit, "has": int(standing.has(scene)), "number": sale["lot"] + 1, "of": len(sale["lots"])}
    if not (day := coming(scene)):
        return None
    return {**{key: day[key] for key in ("what", "name", "at", "left")}, "about": day["talk"], "when": _when(day["left"]), "prize": day["prize"] and shown(day["prize"]),
            "open": not day["left"] and day["what"] != "opening" and standing.home(scene) and not waits(scene) and not scene.leads and "storm" not in data}
