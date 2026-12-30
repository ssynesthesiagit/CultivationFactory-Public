"""The great days of a season, for whoever has qi: a run of bouts, and a sale. What opens for a day is an errand (standing.py), and a war
has a file of its own (war.py).

The land's file says what is held for each standing, where and by whom. The game draws the prize and the lots, and who comes: the
cultivators of the town, and strangers who stay in the world afterwards. The bouts are fought like any other (fight.py): eight, or as
many as the land's file says, up to sixty-four, go against each other, two by two, until one is left, and what is not before the player's eyes is fought
out meanwhile. The player goes in, or only watches, and players who go in together are in different halves of the field, so that they meet if both of them get that far. In the sale others want the same things and have a limit, which only the game knows; whoever is outbid may not
leave it at that. The game master gets every step of it settled, and tells it.
"""
from __future__ import annotations

import re

from . import caves, days, doors, halls, jungle, mind, mortal, sales, standing, treasures, war, wilds
from .world import DAY, HOUR, clock_label, counted

STEPS = ("war", "hall", "cave", "door", "seat")  # what a character may be in the middle of, each under its name in their record
NEAR = 8  # so many of those in the ring stand around it from the beginning, and whoever comes from elsewhere steps up when it is their turn
TOLD = 4  # and so many bouts of a round are spoken of by name
STAYS = 12 * HOUR  # nobody waits longer for somebody who has walked off
WANTED = (.2, 1.2)  # how much of its price another one would pay for a thing in the sale
OPENS = .5  # where the bidding for it begins

ENTERS = """({name} has put their name down for {event}, at {at}. {rules}
{pairs}
Write how {name} comes in, what the place is like, who watches, and how {foe} looks {name} over. No blow falls yet.)"""
ENTERS_TOO = """({name} has put their name down for {event} as well, and the lots have been drawn again. The first round now:
{pairs}
Write how {name} steps up and gives their name, what those around them say to it, and how {foe} looks {name} over. No blow falls yet.)"""
LOOKS_ON = """({name} has come to watch {event}, at {at}. {rules}
{pairs}
Write how {name} comes in and finds a place, what it is like there, who else watches and what they say of those who fight today, and how {front} and {foe}, who go first, walk in. No blow falls yet.)"""
RULES = "It is {clock}. {about} {many} go against each other, and whoever wins goes on against the next winner, until one is left. That one takes home the {prize} The first round:"
PAID = " {host} has {pay} written down for {name}."
STANDS_YET = " In a ring that is enough: whoever has more left in them goes on, and everybody sees that it is {front}."
LOSES = " With that {name} is out of {event}, and {foe} goes on."
NEXT = " {between}. Then {front} and {foe} are next, and the passage ends as those two face each other. No blow of theirs falls yet."
MEANWHILE = """ The others have not been idle.{results} {foe} goes on against {front}, and this is how it went between {foe} and {other}:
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
        if what == "sale" and jungle.inside(scene):
            continue
        if what in kind and (world.setting("held") or {}).get(kind[what]["at"]) != at // DAY:
            event = sales.event(world, scene.land["key"], kind[what], at) if what == "sale" else kind[what]
            known = set().union(*(wilds._heard(scene, hero) for hero in scene.living)) if "hall" in event else ()
            offered = days.offered(world, what, event["at"], at, scene.land["key"], scene.actor["body"]["level"], known)
            talk = event["about"] + f" {counted(size(kind[what])).capitalize()} go in, and one is left." * (what == "bouts")
            return {**{key: event[key] for key in ("name", "at", "about")}, "talk": talk, "what": what, "left": left, "prize": offered[-1], "offered": offered}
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
    if _enters(scene):
        return {f"Fight in {scene.party['data']['ring']['event']}": ("bouts", "bouts ring enter fight name down too", "")}
    if busy(scene) or waits(scene) or not (day := coming(scene)) or day["left"] or day["what"] == "opening" or not standing.home(scene):
        return {}
    where = f"{day['name']} {day['at']} "
    if day["what"] == "sale":
        return {day["name"]: ("sale", where + "sale auction bid", "")}
    if day["what"] == "war":
        return {f"Go out to {day['name']}": ("war", where + "war battle fight line out join stand", "")}
    return {f"Fight in {day['name']}": ("bouts", where + "bouts ring enter fight name", ""), f"Watch {day['name']}": ("bouts", where + "bouts ring watch look", "")}


def _own(one: dict) -> dict | None:
    """What this character has steps to take in: a war, a school, a bout for a room or one at the gate of a house."""
    return next((one["data"][each] for each in STEPS if each in one["data"]), None)


def _shared(scene) -> dict | None:
    """What is there for everybody who has come: a sale, or a tournament."""
    return scene.party["data"].get("sale") or scene.party["data"].get("ring")


def busy(scene) -> dict | None:
    """What the party is in the middle of, all of them together or one with the others beside them."""
    return _shared(scene) or next(filter(None, map(_own, scene.players)), None)


def waits(scene) -> dict | None:
    """The character whose next fight, in the ring, in a war, in a school, for a room or at a gate, waits for them, whatever they and their friends do before it. In the ring, two others wait for whoever has come to watch."""
    now, ring = scene.party["data"].get("fight", {}), "ring" in scene.party["data"]
    there = lambda one: any(one["id"] in side for side in now["sides"]) or one["id"] == now["who"]
    return next((one for one in (scene.actor, *scene.players) if now and there(one) and (ring or {*STEPS} & one["data"].keys())), scene.actor if now and ring else None)


FIRST = "One bout at a time: somebody here has one before them already."  # those who are together have one place for a bout that waits


# Who comes, and who leaves

def _gather(scene, event: dict, levels: list[int], marks: list[dict], buyers=None) -> dict:
    """Everybody comes together."""
    world = scene.world
    world.set("clock", max(world.now, world.now // DAY * DAY + event["hour"] * HOUR))
    days.over(world, event["at"], world.now // DAY)  # it may go on past midnight, and nobody else holds it then
    scene.on_go(marks, event["at"])
    homes = {key: world.thing(key)["place"] for key in buyers} if buyers else {each["id"]: each["place"] for each in standing.company(scene, levels)}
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
    event = standing.of(scene)[what]
    return sales.event(scene.world, scene.land["key"], event, scene.world.now) if what == "sale" else event


CALLS = {
    "plain": "Anything goes until one side is down.",
    "first_blood": "The first to draw blood wins. Hands off the moment you see red.",
    "ring_out": "One foot on the outer line and you lose.",
    "hold_ten": "The first side I name has to last ten rounds. Bring them down before the tenth ends or they win.",
    "no_weapons": "Leave your weapons here. Fight barehanded until one side falls.",
    "no_qi": "Keep your qi banked. Fight until one side falls.",
    "two_on_two": "Two a side. Both must fall before the other pair can claim it.",
}


def custom(scene):
    if (ring := scene.party["data"].get("ring")) and "custom" in ring["held"]:
        return ring["held"]["custom"]
    event = scene.land["standing"]["disciple" if scene.rank == "disciple" else "sectless"]["bouts"]
    return event.get("duel", event["custom"])


def call(scene):
    ring, says = scene.party["data"].get("ring"), CALLS[custom(scene)]
    return f'{ring["held"]["host"]} calls out, "{says}"' if ring else f"A bout, as people hold them here. {says}"


def size(event: dict) -> int:
    """How many go in, which is twice as many for every further round."""
    return event.get("field", days.FIELD)


def _rounds(ring: dict) -> int:
    return len(ring["field"]).bit_length() - 1


def still(ring: dict) -> list[int]:
    """The players who are still in it."""
    return [one for one in ring["plays"] if one not in ring["out"]]


def _enters(scene) -> bool:
    """Whether this character may still put their name down where others of the party have come: before the first bout, and if it is held for those of their standing and their realm."""
    ring, kind = scene.party["data"].get("ring"), standing.of(scene) or {}
    return bool(ring) and not ring["out"] and scene.actor["id"] not in ring["plays"] and kind.get("bouts", {}).get("name") == ring["event"] and standing.rungs(scene)[0] == ring["low"] and "storm" not in scene.actor["data"]


def enter(scene, marks: list[dict], how: str) -> str:
    """The character puts their name down, or has come to watch. Those who go in are of the character's realm, whatever their own level."""
    world, one, plays, first = scene.world, scene.actor, not how.startswith("Watch"), "ring" not in scene.party["data"]
    if first:
        event, low, prize = _event(scene, "bouts"), standing.rungs(scene)[0], coming(scene)["prize"]
        levels = days.field(size(event), low)[:size(event) - plays]
        ring = {**_gather(scene, event, levels[:NEAR - plays], marks), "held": event, "low": low, "prize": prize, "plays": [], "out": []}
        scene.party["data"]["ring"] = ring | {"comes": [*ring["guests"], *(each["id"] for each in days.comers(world, scene.land, event, levels[NEAR - plays:]))]}
    ring = scene.party["data"]["ring"]
    ring["plays"] += [one["id"]] * plays
    _deal(ring)
    if first and ring["held"]["custom"] == "two_on_two":
        ring["partners"] = [each["id"] for each in days.partners(world, scene.land, ring["held"], days.field(size(ring["held"]), ring["low"]))]
    front, foe = _next(scene)
    name = lambda each: each["name"] if each["kind"] == "player" else f"{each['name']} ({each['about'].rstrip('.')})"
    pairs = sorted(zip(ring["field"][::2], ring["field"][1::2]), key=lambda pair: not {*pair} & {*ring["plays"]})
    team = lambda who: " and ".join(name(world.thing(each)) for each in _team(ring, who))
    told = [f"- {team(each)} against {team(other)}" for each, other in pairs[:TOLD]]
    if more := len(pairs) - len(told):
        told.append(f"- and {counted(more)} more bouts")
    if plays:
        foe = world.thing(ring["field"][ring["field"].index(one["id"]) ^ 1])
    return (LOOKS_ON if not plays else ENTERS if first else ENTERS_TOO).format(name=one["name"], event=ring["event"], at=ring["held"]["at"], front=front["name"], foe=foe["name"], pairs="\n".join(told),
        rules=RULES.format(many=counted(len(ring["field"])).capitalize(), clock=clock_label(world.now), about=ring["held"]["about"] + " " + call(scene), prize=treasures.told([ring["prize"]])))


def _deal(ring: dict) -> None:
    """The lots. Those who play together are as far apart as it goes, and whoever comes meets them the later, the stronger they are."""
    many = size(ring["held"])
    seats = [int(f"{number:0{many.bit_length() - 1}b}"[::-1], 2) for number in range(len(ring["plays"]))]
    others = sorted({*range(many)} - {*seats}, key=lambda at: (min((at ^ seat).bit_length() for seat in seats or [0]), at))
    dealt = dict(zip([*seats, *others], [*ring["plays"], *ring["comes"]]))
    ring["field"] = [dealt[at] for at in range(many)]
    ring["front"] = ring["field"][0]


def _eyes(ring: dict) -> list[int]:
    """Whose way the players see: their own as long as they are in it, and then that of whoever has won last before them."""
    return still(ring) or [ring["front"]]


def _halves(ring: dict) -> list[tuple[int, list[list[int]]]]:
    """Every bout on those ways: its round, and who is left on either side to go into it, whoever we follow first. Of several, the one who has got there already comes last, and waits for the others."""
    field, eyes, out = ring["field"], {*_eyes(ring)}, []
    for number in range(_rounds(ring)):
        half = 2 ** number
        for start in sorted({field.index(one) // (2 * half) * 2 * half for one in eyes}):
            sides = [[one for one in field[at:at + half][::-1] if one not in ring["out"]] for at in (start, start + half)]
            out.append((number, sorted(sides, key=lambda side: not eyes & {*side})))
    return out


def _bout(ring: dict) -> tuple[int, list[list[int]]] | None:
    """The next one of them that is still to be fought."""
    return next((each for each in _halves(ring) if all(each[1])), None)


def _team(ring, one):
    return [one, ring["partners"][ring["field"].index(one)]] if "partners" in ring else [one]


def _next(scene) -> list[dict]:
    """Two more step up."""
    world, data = scene.world, scene.party["data"]
    ring = data["ring"]
    ring["round"], sides = _bout(ring)
    ring["until"] = world.now + STAYS
    pair = [world.thing(one) for (one,) in sides]
    teams = [_team(ring, one["id"]) for one in pair]
    for one in map(world.thing, sum(teams, [])):
        if one["kind"] == "person" and one["place"] is None:  # they have waited their turn somewhere in the crowd
            world.change(one["id"], place=scene.place["id"])
            world.learns(scene.ids, one["id"])
            ring["homes"][one["id"]] = None
    data["fight"] = {"who": next((one["id"] for one in (scene.actor, *pair) if [one["id"]] in sides and one["id"] in ring["plays"]), scene.actor["id"]), "sides": teams, "bout": True}
    return pair


def meanwhile(scene) -> tuple[list, list]:
    """Who else fights it out: those whose end is told together with what the player sees next, and those of later on.
    Of each group in the ring one is left, and meets whoever has won before the player's eyes. In a war, whoever stands further along."""
    whose, ring = (waits(scene) or scene.actor)["data"], scene.party["data"].get("ring")
    if "war" in whose:
        return whose["war"]["knots"][1:], []
    if not ring:
        return [], []
    groups = lambda bouts: [[_team(ring, one) for one in side] for _, sides in bouts for side in sides if len(side) > 1 and not {*side} & {*_eyes(ring)}]
    first = groups(filter(None, [_bout(ring)]))
    return first, [each for each in groups(_halves(ring)) if each not in first]


def ahead(sides: list[list[dict]], fought: dict) -> int:
    """Which side goes on where somebody has to: the one that has won, or, if neither fell, the one that has more left of its strength."""
    health = lambda each: each["hp"] / each["full"]
    left = [sum(health(fought["each"][one["id"]]) for one in side) for side in sides]
    return int(left[1] > left[0]) if fought["won"] is None else fought["won"]


def falls(scene, sides: list[list[dict]], bout: dict) -> None:
    """One of the two in the ring goes on, and the other one is out of it."""
    if ring := scene.party["data"].get("ring"):
        won = ahead(sides, bout)
        ring["front"] = sides[won][0]["id"]
        ring["out"].append(sides[1 - won][0]["id"])


def fought(scene, marks: list[dict], front: dict, last: dict, bout: dict) -> tuple[str, str]:
    """After a bout, ``front`` goes on and ``last`` is out: against whoever is left of those who fought beside it, or home with the prize. Returns how that went, and what else is to be told."""
    world, one, ring = scene.world, scene.actor, scene.party["data"]["ring"]
    event, plays = ring["held"], front["id"] in ring["plays"]
    words = {"name": front["name"], "event": event["name"], "host": event["host"], "prize": treasures.told([ring["prize"]]), "front": front["name"]}
    told = ""
    if bout["won"] is None:
        told = STANDS_YET.format(**words)
        marks.append({"type": "", "text": f"{front['name']} has more left and goes on"})
    if plays:
        whose = scene.beside(front["id"])
        kind = standing.of(whose)
        standing.pay(whose, marks, kind["pay"][ring["round"] + 1], event["name"])
        told += PAID.format(pay=f"{kind['pay'][ring['round'] + 1]} {kind['unit']}", **words)
    if last["id"] in ring["plays"]:
        told += LOSES.format(**words | {"name": last["name"], "foe": front["name"]})
    ends = [(each["sides"][each["on"]][0], each["sides"][not each["on"]][0]) for each in bout["beside"]]
    ring["out"] += [loser["id"] for _, loser in ends]
    if not _bout(ring):
        del scene.party["data"]["ring"]
        _part(scene, ring)
        world.learns(scene.ids, days.takes(world, front, ring["prize"], "bouts", {**event, "foe": last["name"]}, world.now))
        if plays:
            marks.append({"type": "got", "text": f"{front['name']} has won {event['name']} and now carries: {ring['prize']['name']}"})
        return told + (WINS if plays else CROWNS).format(**words), ""
    if plays:
        mortal.rest(front, event.get("healed", False))
    world.set("clock", world.now + HOUR)
    (first, second), between = (each["name"] for each in _next(scene)), event["between"] if front is one else "An hour goes by"
    if not ends:
        return told + NEXT.format(between=between, front=first, foe=second), ""
    foe, other = (each["name"] for each in ends[-1])
    return told + MEANWHILE.format(front=first, foe=foe, other=other, story=bout["beside"][-1]["story"], results="".join(f" {winner['name']} beat {loser['name']}." for winner, loser in ends[:-1][-TOLD:]), between=between), ALSO.format(foe=foe, other=other, name=one["name"])


# The sale

def visit(scene, marks: list[dict]) -> str:
    """The character comes to the sale. What each thing is worth to somebody else is settled before the first bid."""
    world, one, event = scene.world, scene.actor, _event(scene, "sale")
    offered = coming(scene)["offered"]
    for lot in offered:
        if lot["data"].get("treasure", {}).get("kind") == "slip":
            lot["consigned"] = treasures.lay(world, lot, None, scene.land["key"])
    buyers = dict(sales.bidders(scene, event)) if "hall" in event else {}
    sale = scene.party["data"]["sale"] = _gather(scene, event, [] if buyers else standing.levels(scene, 3), marks, buyers)
    sale["lot"] = 0
    if buyers:
        rivals = sales.auction(event, sale, offered, buyers)
    else:
        sale["lots"] = [{**each, "asked": max(1, round(standing.cost(scene, each["worth"]) * OPENS)), "rival": mortal.chance.choice(sale["guests"]), "limit": round(standing.cost(scene, each["worth"]) * mortal.chance.uniform(*WANTED))} for each in offered]
        rivals = "; ".join(f"{world.thing(guest)['name']}, {world.thing(guest)['about']}" for guest in sale["guests"])
    return SALE.format(name=one["name"], event=event["name"], at=event["at"], clock=clock_label(world.now), about=event["about"], rivals=rivals, lot=treasures.told(sale["lots"][:1]))


def _buyers(scene) -> list[dict]:
    """The players here whom the sale is held for. It takes only what people of their standing pay with."""
    mine, buy = scene.actor, []
    venue = scene.world.thing(scene.party["data"]["sale"]["at"])["name"]
    for scene.actor in scene.living:
        buy += [scene.actor] * ((standing.of(scene) or {}).get("sale", {}).get("at") == venue)
    scene.actor = mine
    return buy


def bids(scene, words: str, ask) -> str:
    """How much the player's own words bid on what is being sold now."""
    if "sale" not in scene.party["data"] or not NUMBER.search(words) or scene.actor not in _buyers(scene):
        return ""
    said = ask(BIDS, f"What they do: {words}\nAnswer:", FIGURE)
    return said if said.isdigit() else ""


def bid(scene, marks: list[dict], says: str) -> str:
    """One thing is sold: to the character who goes higher than anybody else, for a step more than the next one; or to somebody else. Friends who want to buy as well are
    waited for until each has named their most, or somebody names theirs a second time."""
    world, one, sale, unit = scene.world, scene.actor, scene.party["data"]["sale"], standing.of(scene)["unit"]
    lot = sale["lots"][sale["lot"]]
    named, again = lot.setdefault("bids", {}), str(one["id"]) in lot.get("bids", {})
    named[str(one["id"])] = min(int(says), int(standing.has(scene)))
    buyers = {str(each["id"]): each for each in _buyers(scene)}
    if not again and buyers.keys() - named.keys():
        return ""
    rival, asked, limit, step = world.thing(lot["rival"]), lot["asked"], lot["limit"], max(1, lot["asked"] // 20)
    goes = sorted(((buyers[each], up_to) for each, up_to in named.items() if each in buyers), key=lambda row: -row[1])
    against = [f"{each['name']} went along up to {up_to} and had to let it go" if up_to >= asked else f"{each['name']} did not bid" for each, up_to in goes]
    best, up_to = goes[0]
    if up_to >= asked and up_to > limit:
        paid = max(asked, min(up_to, max(limit, *(most for _, most in goes[1:]), 0) + step))
        scene.actor = best
        standing.pay(scene, marks, -paid, lot["name"])
        world.learns([best["id"]], treasures.lay(world, lot, best["id"], scene.land["key"]))
        marks.append({"type": "got", "text": f"{best['name']} now carries: {lot['name']}"})
        others = against[1:] + [f"{rival['name']} went along up to {limit} and had to let it go"] * (limit >= asked)
        came = f"was opened at {asked} {unit}, and {best['name']} has it for {paid}, and has it in their hands now. {'. '.join(others) or 'Nobody else wanted it'}."
        if limit >= asked:
            envies(scene, rival, lot["name"])
        if "type" in lot:
            came += f" {sales.won(scene, lot)} Secret: {lot['hidden']}"
            if limit >= asked:
                came += f" {rival['name']} lost. {lot['loses']}"
        scene.actor = one
    elif limit >= asked:
        world.learns(scene.ids, days.takes(world, rival, lot, "sale", _event(scene, "sale"), world.now))
        came = f"was opened at {asked} {unit}, and {rival['name']} has it for {max(asked, up_to + step)}. {'. '.join(against)}."
    else:
        if "consigned" in lot:
            world.change(lot["consigned"], holder=rival["id"])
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
        return war.now(scene, one)
    if "hall" in one["data"]:
        return halls.now(scene, one)
    if "seat" in one["data"]:
        return f"{one['name']} has a bout for a seat at {one['data']['seat']['event']}. No blow falls yet."
    if "cave" in one["data"]:
        return caves.now(scene, one)
    if "door" in one["data"]:
        return doors.now(scene, one)
    if ring := scene.party["data"].get("ring"):
        pair = [world.thing(side[0]) for side in scene.party["data"]["fight"]["sides"]]
        front, foe = (each["name"] for each in pair)
        return (WAITS if [each["kind"] for each in pair] == ["player", "person"] else STANDS).format(front=front, foe=foe, event=ring["event"], name=front)
    if sale := scene.party["data"].get("sale"):
        return LOOKS.format(event=sale["event"], lot=treasures.told([sale["lots"][sale["lot"]]]))
    if (after := one["data"].pop("followed", None)) and not (foe := world.thing(after["who"]))["state"]:
        with world.saving():
            world.change(foe["id"], place=scene.place["id"])
        scene.party["data"]["threat"] = {"who": foe["id"], "wants": f"{foe['name']} wants the {after['what']}, which {one['name']} has now."}
        return FOLLOWS.format(foe=foe["name"], what=after["what"], name=one["name"])
    return ""


def waited(scene) -> None:
    """What others have lived through since the last passage here takes nothing off the time that a push, a bout or a lot waits."""
    data, now = scene.party["data"], scene.world.now
    gone = now - max(data["last"], data.get("waited", 0))
    for this in filter(None, (_shared(scene), *(one["data"].get(what) for one in scene.players for what in (*STEPS, "field")))):
        this["until"] += gone
        data["waited"], scene.away = now, 0  # a turn that has to be asked again counts it once


def after(scene) -> list[dict]:
    """Whoever has left the place, or let half a day go by, is out of it, and friends go everywhere together."""
    mine, marks = scene.actor, []
    for scene.actor in scene.players:
        marks += _out(scene)
    scene.actor = mine
    return marks


def _out(scene) -> list[dict]:
    data, shared, gone = scene.actor["data"], _shared(scene), scene.actor["state"]
    now = _own(scene.actor) or data.get("field") or (not gone or scene.actor["id"] in still(scene.party["data"].get("ring", {"plays": []}))) and shared  # it goes on for the others when one of them is dead
    return leaves(scene) if now and (gone or scene.place["id"] != now["at"] or scene.world.now >= now["until"]) else []


def leaves(scene, stay: bool = False) -> list[dict]:
    """The character turns their back on whatever they are in the middle of. What is there for everybody goes on as long as others ``stay``."""
    data, shared = scene.party["data"], None if stay else _shared(scene)
    war.parts(scene)
    if not (now := _own(scene.actor) or shared or scene.actor["data"].get("field")):
        return []
    marks = []
    if "war" in scene.actor["data"]:
        war.ends(scene)
    if field := scene.actor["data"].pop("field", None):
        _part(scene, field)
        if field is now:  # it was over, and they have only stayed until now
            return []
    elif "hall" in scene.actor["data"]:
        halls.leaves(scene, marks)
    elif "seat" in scene.actor["data"]:
        data.pop("fight")
        return [{"type": "gone", "text": f"The bout at {scene.actor['data'].pop('seat')['event']} is forfeited"}]
    elif "cave" in scene.actor["data"]:
        return [caves.leaves(scene)]
    elif "door" in scene.actor["data"]:
        return [doors.leaves(scene)]
    elif "sale" in data:
        for lot in now["lots"][now["lot"]:]:
            if "consigned" in lot:
                scene.world.change(lot["consigned"], holder=lot["rival"])
        _part(scene, data.pop("sale"))
    else:
        ring, _ = data.pop("ring"), data.pop("fight")
        _part(scene, ring)
        left = [scene.world.thing(one) for one in reversed(ring["field"]) if one not in (*ring["out"], *ring["plays"])]
        if left[1:]:
            paired = [scene.world.thing(_team(ring, one["id"])[1]) for one in left] if "partners" in ring else []
            days.bouts(scene.world, scene.land, ring["held"], ring["prize"], left, scene.world.now, paired)
        elif left:  # it was the last bout, and the other one has won it
            days.takes(scene.world, left[0], ring["prize"], "bouts", {**ring["held"], "foe": scene.actor["name"]}, scene.world.now)
    return [{"type": "gone", "text": f"{now['event']} has gone on without {scene.actor['name']}"}, *marks]


def view(scene) -> dict | None:
    """What the page shows of it."""
    data, shown = scene.actor["data"], lambda each: {"name": treasures.label(each), "text": each["about"] if "type" in each else treasures.text(each)}
    if own := next((each["data"]["war"] for each in (scene.actor, *scene.players) if "war" in each["data"]), None):
        return war.view(own)
    if ring := scene.party["data"].get("ring"):
        mine, seat = scene.actor["id"], ring["field"].index
        return {"name": ring["event"], "number": ring["round"] + 1, "of": _rounds(ring), "prize": shown(ring["prize"]), "enters": _enters(scene),
                "meets": [{"name": one["name"], "round": (seat(one["id"]) ^ seat(mine)).bit_length()} for one in scene.living if one["id"] != mine and {one["id"], mine} <= {*still(ring)}]}
    if sale := scene.party["data"].get("sale"):
        lot, buyers = sale["lots"][sale["lot"]], _buyers(scene)
        named, shows = lot.get("bids", {}), {"name": sale["event"], "lot": shown(lot), "asked": lot["asked"], "number": sale["lot"] + 1, "of": len(sale["lots"])}
        return shows | ({"unit": standing.of(scene)["unit"], "has": int(standing.has(scene)), "most": named.get(str(scene.actor["id"])), "named": [one["name"] for one in buyers if one is not scene.actor and str(one["id"]) in named],
                         "waits": [one["name"] for one in buyers if one is not scene.actor and str(one["id"]) not in named]} if scene.actor in buyers else {})
    if not (day := coming(scene)):
        return None
    return {**{key: day[key] for key in ("what", "name", "at", "left")}, "about": day["talk"], "when": _when(day["left"]), "prize": day["prize"] and shown(day["prize"]),
            "open": not day["left"] and day["what"] != "opening" and standing.home(scene) and not waits(scene) and not scene.leads and "storm" not in data}
