"""What goes by the back way, what can be taken on the road, and who wants it back."""
from __future__ import annotations

from functools import lru_cache
from random import Random
import re

from . import atlas, bands, danger, days, families, fight, houses, jungle, mortal, powers, sagas, standing
from .world import DAY, HOUR, named

LEVEL = (0, 0, 2, 5, 10, 18)
ASK = "Ask for work nobody writes down"
SEEK = "smuggle smuggler smuggling illicit illegal contraband shady criminal underworld nobody writes"
HINTS = 1 / 4  # on so many days one can notice in a town that somebody looks for a carrier
HINT = "Somebody here needs a carrier, and only you know it. One small thing may show it today: who is being asked about, or what nobody wants to be seen holding. The offer itself is for somebody who asks around for such work: "
BUYERS = "A fence, a crew in camp or a night market will buy it."
SEARCH = """{guard} stops the party {where}. Use the part of this that fits here: {looks} The party carries {goods}. {hide} The search has only just begun. Show the first move and stop for an answer."""
TAKEN = """Somebody has been watching a load of goods. By the end of this passage have they taken it from its owners?
ALL if they have actually got the load by theft, trickery or force. PART if they got a good share of the goods, handed over out of fear or as a toll. Coins from somebody's purse are no part of the load. PASS if the load has gone on its way for good, or they left it behind. NO if it is still within reach: they watch, follow, talk, warn, hire on, or are caught at it, or a fight is still to come.
They took the key and waited for dark. NO
The last of the carts went by without a sound. PASS
The driver threw them a third of the bales to let him through. PART
The driver counted two coppers into their hand and asked them to mind the wheel. NO
The guard drew her sword and told them to step away from the wagon. NO
They brought the cart round the bend and drove away with the lot. ALL"""


@lru_cache(maxsize=None)
def every(land: str, kind: str) -> dict[str, dict]:
    file = mortal.REGIONS / f"{land}_{kind}.md"
    out = {}
    for title, (line, *rows), wrong in houses.blocks(file.read_text(encoding="utf-8") if file.exists() else ""):
        one = {key.lower(): value for key, value in (row.split(": ", 1) for row in rows)}
        if kind == "runs":
            town, end, goods, bad, pay = line.split(" | ")
            there, _, to = end.rpartition("/")
            one.update(there=there or land, to=one["to"].split(" | "), who=one["who"].split(" | "), end=to, goods=goods, danger=int(bad), pay=int(pay))
        else:
            what, country, town, many, levels, worth = line.split(" | ")
            one.update(what=what, country=country, many=int(many), levels=list(map(int, levels.split())), worth=int(worth), lead=one["lead"].split(" | "))
        out[title] = one | {"land": land, "title": title, "town": town, "wrong": wrong}
    return out


def _town(scene):
    return families.town(scene) if standing.of(scene) else ""


def _runs(scene):
    """The closest to their reach and one harder. Where there is none, or none left, somebody has come over from the next towns. Once somebody has taken one it is gone from every table."""
    town, one, land = _town(scene), scene.actor, scene.land["key"]
    if not town:
        return []
    used = scene.world.setting("runs", [])
    left = [run for title, run in every(land, "runs").items() if title not in used and run["there"] in mortal.LANDS and run["end"] != town]
    at = lambda name: atlas.stands(atlas.towns(land)[name]["at"], scene.world.now)
    here = [run for run in left if run["town"] == town] or sorted(left, key=lambda run: atlas.way(land, at(run["town"]), at(town)))[:3]
    rank = min(5, 1 + one["body"]["level"] // 5 + one["data"].get("runs", 0) // 2)
    near = sorted(here, key=lambda run: (abs(run["danger"] - rank), run["danger"]))
    return near[:1] + [run for run in near[1:] if run["danger"] > near[0]["danger"]][:1]


def _pay(scene, run):
    return run["pay"] * (110 if run["town"] in scene.actor["data"].get("friends_below", []) else 100)


def _reward(run, pay):
    return "a twist of salt" if run["there"] == "jungle" and run["end"] not in jungle.EDGE else mortal.coins(pay)


def _offer(scene, run):
    who, looks, secret = run["who"]
    says = run["what"].format(who=who, name=scene.actor["name"])
    return f"{who}. {looks} Secret: {secret} The offer: {says} Take {run['goods']} to {run['to'][0]} in {run['end']} for {_reward(run, _pay(scene, run))}. {run['hide']}"


def _person(scene, parts, title, **data):
    name, looks, secret = parts
    world, land = scene.world, scene.land["key"]
    if known := world.things("kind='person' AND region=? AND name=? AND json_extract(data,'$.cargo_name')=?", land, name, title):
        return known[0]["id"]
    return world.add("person", name, looks, hidden=secret, place=scene.place["id"], region=land, data=data | {"cargo_name": title})


def loads(scene):
    return [item for one in scene.living for item in scene.items(one["id"]) if "cargo" in item["data"]]


def run_of(item):
    return every(item["region"], "runs")[item["data"]["cargo"]]


def _there(scene, run):
    return scene.land["key"] == run["there"] and _town(scene) == run["end"]


def page(scene):
    out = []
    if search := scene.party["data"].get("threat", {}).get("search"):
        out.append("A search is under way for " + scene.world.thing(search)["name"] + ". " + scene.party["data"]["threat"]["wants"])
    if not scene.leads and "market" not in scene.party["data"]:
        runs = _runs(scene)
        heard = [run for run in runs if run["title"] in scene.actor["data"].get("heard_runs", [])]
        out += ["Offered here, still open: " + _offer(scene, run) for run in heard]
        if runs and not heard and Random(f"{_town(scene)} {scene.world.now // DAY}").random() < HINTS:
            out.append(HINT + _offer(scene, runs[0]))
    for item in loads(scene):
        data = item["data"]
        out.append(f"{item['name']}: {item['about']}")
        if "run" in data:
            run = run_of(item)
            out.append(run["hide"])
            if not search and _there(scene, run):
                who, looks, secret = run["to"]
                out.append(f"{who} waits here. {looks} Secret: {secret} Show what has gone wrong: {data['wrong']}")
    if met := scene.party["data"].get("prey"):
        prey = every(scene.land["key"], "prey")[met["title"]]
        out.append(f"On the way: {prey['see']} In charge: {prey['lead'][0]}. Only once they get close: {met['wrong']} Secret: {prey['load']} {prey['whose']}")
        if title := bands.of(scene.actor):
            out.append(f"The law of {title}: {bands.every(bands.heads(scene.world, title)['land'])[title]['law']}")
    return "\n".join(out)


def meant(scene):
    one, town = scene.actor, _town(scene)
    out = {}
    if "market" not in scene.party["data"] and (runs := _runs(scene)):
        under = atlas.towns(scene.land["key"])[town]["under"]
        out[ASK] = ("cargo", f"{SEEK} {under}", f"seek a smuggling job through the {under}")
        for run in runs:
            if run["title"] in one["data"].get("heard_runs", []):
                out[run["title"]] = ("cargo", f"{run['who'][0]} {run['goods']} {run['end']} take accept carry agree yes job run", f"accept the run to {run['end']}")
    for item in loads(scene):
        if item["holder"] != one["id"]:
            continue
        name, data = item["name"], item["data"]
        if "run" in data:
            run = run_of(item)
            if _there(scene, run):
                out[f"Deliver {name}"] = ("cargo", f"{name} {run['to'][0]} deliver give hand over load goods pay", f"give it to {run['to'][0]} for the agreed pay")
            out[f"Keep {name}"] = ("cargo", "keep mine betray break steal myself", "break the promise and keep the load")
        out[f"Fence {name}"] = ("cargo", "fence buyer underworld sell stolen black market hot", "sell it to somebody who asks no questions")
        out[f"Offer {name} openly"] = ("cargo", "sell offer merchant dealer shop clerk trader", "offer it to an ordinary dealer")
    return out


def _ask(scene, marks, runs):
    world, one, town = scene.world, scene.actor, _town(scene)
    under = atlas.towns(scene.land["key"])[town]["under"]
    friend = next((p for p in scene.people() if world.bond(p["id"], one["id"]) >= 2 and (p["data"].get("under") == under or named(under, p["about"]))), None)
    roll = None
    scene.on_time(marks, "1 hour")
    returning = any(world.bond(person["id"], one["id"]) >= 2 for run in runs for person in world.things("kind='person' AND name=? AND region=?", run["who"][0], run["land"]))
    if not (bands.of(one) or friend or returning or town in one["data"].get("friends_below", [])):
        skill = max(("Deception", "Persuasion", "Investigation"), key=lambda skill: mortal.able(one, skill)[2])
        roll = mortal.staked(scene.check(skill, danger.EASE["fair"], words="ask around"), "to find a smuggler without word reaching the watch")
        if not roll["passed"]:
            standing._heat(scene, 1)
            return roll, f"({one['name']} spent an hour asking the wrong people. The watch in {town} has heard who is looking for the {under}. Show how word got out. Nobody offers work.)"
    for run in runs:
        who = _person(scene, run["who"], run["title"], under=under)
        world.learns(scene.ids, who)
    one["data"]["heard_runs"] = [run["title"] for run in runs]
    return roll, f"(An hour among the {under} brings this work. Tell the first offer in full and mention the other if there is one. Stop for an answer. {' '.join(_offer(scene, run) for run in runs)})"


def _load(scene, marks, name, about, title, worth, **more):
    item = scene.world.add("item", name, about, region=scene.land["key"], holder=scene.actor["id"], data={"cargo": title, "worth": worth, **more})
    scene.world.learns(scene.ids, item)
    marks.append({"type": "got", "text": f"{name}. {about}"})


def _take(scene, marks, run):
    world, one, who, to = scene.world, scene.actor, run["who"][0], run["to"][0]
    pay, name = _pay(scene, run), run["goods"]
    about = f"Forbidden in {run['end']}. Take it to {to} there for {_reward(run, pay)}."
    promise = world.add("promise", f"{one['name']} to {who}", f"Take {name} to {to} in {run['end']}", holder=one["id"], region=run["land"])
    marks.append({"type": "promise", "text": f"To {who}: {about}"})
    sender = _person(scene, run["who"], run["title"])
    _load(scene, marks, name, about, run["title"], pay, run=promise, sender=sender, wrong=mortal.chance.choice(run["wrong"]))
    world.set("runs", [*world.setting("runs", []), run["title"]])
    return f"({who} gives {one['name']} {name}. {about} Show how it is packed. {run['hide']} They can go by any way they like.)"


def _finish(scene, marks, item, kept):
    world, data, run = scene.world, item["data"], run_of(item)
    promise = world.thing(data.pop("run"))
    how = "kept" if kept else "broken"
    days.settled(world, promise, how)
    marks.append({"type": "done", "text": f"Promise {how}: {promise['about']}"})
    if not kept:
        who = world.thing(data["sender"])
        world.feels(who["id"], scene.actor["id"], fight.SWORN, f"kept {item['name']} instead of delivering it")
        data.update(stolen=run["town"], owner=who["name"])
        world.change(item["id"], data=data, about=f"Stolen from {who['name']}. {BUYERS}")
        return f"{run['who'][0]} will come after {scene.actor['name']} for it."
    to = _person(scene, run["to"], run["title"], under=atlas.towns(run["there"])[run["end"]]["under"])
    world.learns(scene.ids, to)
    world.change(item["id"], holder=to, state="delivered", data=data)
    world.feels(to, scene.actor["id"], 2, f"brought {item['name']}")
    one = scene.actor
    one["data"]["runs"] = one["data"].get("runs", 0) + 1
    friends = one["data"].setdefault("friends_below", [])
    friends.extend(town for town in (run["town"], run["end"]) if town not in friends)
    scene.on_coin(marks, one["name"], f"+{data['worth']} CC", f"for bringing {item['name']}")
    more = "" if jungle.inside(scene) else " and will pay more next time"
    return f"{one['name']} gives {item['name']} to {run['to'][0]} and receives {_reward(run, data['worth'])}. Show what came of this: {data['wrong']} In both towns the smugglers owe them an introduction{more}."


def act(scene, marks, choice):
    if choice == ASK:
        return _ask(scene, marks, _runs(scene))
    if run := next((run for run in _runs(scene) if run["title"] == choice), None):
        return None, _take(scene, marks, run)
    verb, _, name = choice.partition(" ")
    item = next(item for item in loads(scene) if item["holder"] == scene.actor["id"] and item["name"] == (name.removesuffix(" openly") if verb == "Offer" else name))
    if verb == "Deliver":
        return None, f"({_finish(scene, marks, item, True)})"
    if verb == "Keep":
        return None, f"({scene.actor['name']} keeps {name}. {_finish(scene, marks, item, False)})"
    return sell(scene, marks, item, verb == "Offer")


# On the road and at the gate

def watched(scene):
    return max((item for item in loads(scene) if "run" in item["data"]), key=lambda item: run_of(item)["danger"], default=None)


def patrol(item, how, many):
    if not item:
        return []
    chance = run_of(item)["danger"] / (200 if how in (atlas.ACROSS, atlas.OPEN) else 40)
    return [(1 - (1 - chance) ** many, {"search": item})]


def stop(scene, item, where):
    run = run_of(item) if "run" in item["data"] else dict(danger=1, looks="The watch checks jade for banned speeches.",
                                                         goods=item["name"], hide="They have not found it yet.")
    if court := powers.hosts(scene.land["key"]).get(run["end"] if where == "on the road" else powers._here(scene)):
        guard = scene.stranger("Guard on search duty", LEVEL[run["danger"]], 0, host=court)
        who = f"{guard['name']}, a dead guard of the {court['sect']},"
        threat = danger.comes(scene, {"who": guard["id"], "wants": run["looks"], "now": True})
    else:
        who = scene.strangers(1)[0].partition(", ")[0]
        threat = danger.comes(scene, {"new": [(f"{who}, on search duty", LEVEL[run["danger"]])], "wants": run["looks"], "now": True})
    scene.party["data"]["threat"] = threat | {"search": item["id"]}
    return SEARCH.format(guard=who, where=where, **run)


def search_jade(scene, where):
    from . import slips
    if item := next((item for item in slips.held(scene) if slips.banned(item, scene.land["key"])), None):
        return stop(scene, item, where)
    return ""


def entry(scene, landing=False):
    gone_by(scene)
    if search := search_jade(scene, "at the gate"):
        return search
    for item in loads(scene):
        if "run" not in item["data"]:
            continue
        run = run_of(item)
        if there := _there(scene, run):
            _person(scene, run["to"], run["title"], under=atlas.towns(run["there"])[run["end"]]["under"])
        if there or landing and scene.land["key"] == run["there"]:
            return stop(scene, item, "on landing" if landing else f"on the way into {run['end']}")
    return ""


def caught(scene, roll, threat, foe):
    """The load is forfeit even if a fight gets them away. Book the loss with the roll."""
    item = scene.world.thing(threat["search"])
    bad = run_of(item)["danger"] if "run" in item["data"] else 1
    roll.update(seized=item["id"], text=f"{roll['text']}. {foe['name']} finds and confiscates {item['name']}")
    if bad >= 4:
        return danger.strikes(scene, roll, foe)
    scene.party["data"].pop("threat")
    if bad == 1:
        if jungle.inside(scene):
            roll["work"] = True
            roll["text"] += ". They spend a day carrying packs"
        elif "run" not in item["data"] and scene.actor["data"]["coin"] < 100:
            roll["gaol"] = True
            roll["text"] += ". They spend a day in gaol"
        else:
            roll["fine"] = min(scene.actor["data"]["coin"], item["data"].get("worth", 1000) // 10)
        if roll.get("fine"):
            roll["text"] += f". The fine is {mortal.coins(roll['fine'])}"
    if bad == 3:
        roll["bounty"] = foe["id"]
        roll["text"] += ". The watch puts a price on their head"
    return ""


def seized(scene, roll):
    item = scene.world.thing(roll["seized"])
    scene.world.change(item["id"], "Confiscated", state="gone")
    scene.marks.append({"type": "gone", "text": f"Confiscated: {item['name']}"})
    if "run" in item["data"]:
        days.settled(scene.world, scene.world.thing(item["data"]["run"]), "broken")
        standing._heat(scene, run_of(item)["danger"])
    if roll.get("gaol") or roll.get("work"):
        scene.on_time(scene.marks, "1 day")
    if fine := roll.get("fine"):
        scene.on_coin(scene.marks, scene.actor["name"], f"-{fine} CC", "in fines")
    if who := roll.get("bounty"):
        scene.world.feels(who, scene.actor["id"], fight.HATE, "caught smuggling goods worth a reward")


# Whoever passes

def wait(scene, wild, passed):
    """Draw by ground and distance. Whoever waits sees the same traffic, whatever their level."""
    land, world, dice = scene.land["key"], scene.world, mortal.chance
    towns = atlas.towns(land)
    choice = [one for title, one in every(land, "prey").items() if one["country"] == wild["country"] and title not in world.setting("robbed", [])]
    if not choice:
        return ""
    def weight(one):
        km = atlas.way(land, wild["at"], atlas.stands(towns[one["town"]]["at"], world.now))
        return 1 / ((100 + km) * (1 + one["levels"][1] / 6))
    prey = dice.choices(choice, [weight(one) for one in choice])[0]
    low, high = prey["levels"]
    guard = [_person(scene, prey["lead"], prey["title"], level=high)]
    world.change(guard[0], place=scene.place["id"])
    for i in range(1, min(prey["many"], fight.SIDE)):
        guard.append(scene.stranger(f"guard on the {prey['what']}", low if i == 1 else dice.randint(low, high), dice.randint(19, 60))["id"])
    scene.party["data"]["prey"] = {"title": prey["title"], "guard": guard, "town": wild["town"], "wrong": dice.choice(prey["wrong"])}
    seen = "The party sees them from cover and has not been seen." if passed else "The people on watch have seen the party."
    return f"{seen} {prey['see']} Show only what can be seen and stop before anybody acts. They may let them pass."


def gone_by(scene):
    for who in scene.party["data"].pop("prey", {}).get("guard", ()):
        scene.world.change(who, place=None)


def took(scene, passage, ask):
    if not (met := scene.party["data"].get("prey")) or "fight" in scene.party["data"]:
        return "NO"
    prey = every(scene.land["key"], "prey")[met["title"]]
    return ask(TAKEN, f"What goes by: {prey['what']}. {prey['load']}\nPassage: {passage}\nAnswer:", 'root ::= "ALL" | "PART" | "PASS" | "NO"')


def _delay(owner, now):
    """When word reaches the owner's people, by what the land says of them."""
    if days := re.search(r"\b(two|three|four|five|six|seven) (?:days|nights)\b", owner, re.I):
        return DAY * ("two three four five six seven".split().index(days[1].lower()) + 2)
    for hour, words in ((6, "dawn|morning|first light|daybreak|sunrise"), (12, "noon"), (18, "dusk|supper|evening|nightfall|sunset")):
        if re.search(words, owner, re.I):
            return (hour * HOUR - now) % DAY or DAY
    if re.search("at once|immediately|within an hour|the moment", owner, re.I):
        return HOUR
    return DAY if re.search("tomorrow|next day", owner, re.I) else DAY // 4


def robbed(scene, marks, result):
    world, one, land = scene.world, scene.actor, scene.land["key"]
    if result == "PASS":
        gone_by(scene)
        return ""
    met = scene.party["data"].pop("prey")
    world.set("robbed", [*world.setting("robbed", []), met["title"]])
    prey = every(land, "prey")[met["title"]]
    worth = prey["worth"] * (50 if result == "PART" else 100)
    name = ("Half the load" if result == "PART" else "The load") + f" from the {prey['what']}"
    owner = prey["whose"]
    share = "Half the following goods were taken." if result == "PART" else "The whole load was taken."
    about = f"Taken from {prey['lead'][0]}. {share} {prey['load']} {BUYERS}"
    law, shares = "", {}
    if title := bands.of(one):
        crew = bands.every(bands.heads(world, title)["land"])[title]
        law = f" Divide it by the law of {title}: {crew['law']}"
        for each in scene.living:
            if bands.of(each) == title:
                shares[str(each["id"])] = bands.SHARES[each["data"]["crew"]["rank"]]
                bands.served(scene.beside(each["id"]), marks, prey["title"])
    _load(scene, marks, name, about, prey["title"], worth, stolen=met["town"], owner=owner, shares=shares)
    standing._heat(scene, 2)
    why = f"robbed {prey['lead'][0]} of {name.lower()}"
    world.feels(met["guard"][0], one["id"], -2, why)
    world.happened(f"{one['name']} {why}.", place=scene.place["id"], region=land, reach="town", about=[one["id"], met["guard"][0]])
    delay = _delay(owner, world.now)
    hunter = scene.stranger("sent to recover stolen goods", prey["levels"][1], mortal.chance.randint(20, 60), world.named(scene.land["start"], "place")["id"], seeks=world.now + delay)
    world.feels(hunter["id"], one["id"], fight.SWORN, f"{why}. {owner}")
    return f" {one['name']} has taken the goods from the {prey['what']}. {share} {prey['load']}{law}"


def sell(scene, marks, item, openly, contact=""):
    world, one, data, town = scene.world, scene.actor, item["data"], _town(scene)
    ruler = powers.ruler(world, scene.land["key"], town) if town else {}
    crew = bands.here(scene)
    market = scene.party["data"].get("market")
    if not (town or crew or market):
        return None, "(There is nobody here who buys stolen goods.)"
    crooked = "demon" in ruler.get("kind", "").lower() or bool(town and ruler["house"] == ruler["under"])
    buyer = contact or (market["title"] if market else crew["title"] if crew else f"the {ruler['under']}")
    roll = None
    taken = run_of(item)["town"] if "run" in data else data["stolen"]
    if not contact and town and town == taken:
        roll = mortal.staked(scene.check("Deception", danger.EASE["hard"]), "to sell the goods without being recognised")
    if (openly and not (market or crew or crooked)) or (roll and not roll["passed"]):
        standing._heat(scene, 2)
        if "run" in data:
            return roll, "The dealer calls the watch. " + stop(scene, item, "at the counter")
        foe = scene.stranger("called to recover stolen goods", 2, 36)
        scene.party["data"]["threat"] = {"who": foe["id"], "wants": f"the return of {item['name']}", "now": True}
        return roll, f"(The dealer recognises stolen goods and calls {foe['name']}, who demands them back. No sale. Stop for an answer.)"
    broke = _finish(scene, marks, item, False) if "run" in data else ""
    if jungle.inside(scene):
        jungle.share(scene, marks, one, f"for {item['name']}")
        world.change(item["id"], f"Given to {buyer}", state="gone")
        marks.append({"type": "gave", "text": f"{item['name']} given to {buyer}"})
        return roll, f"({buyer} takes {item['name']} and passes a twist of salt to {one['name']}. {broke})"
    office = powers.holds(world, scene.land["key"], town) if town else None
    rules = town and any(house.lower() in data["owner"].lower() for house in (ruler["house"], *([office[1]] if office else [])))
    price = data["worth"] * 4 // 5 if contact else data["worth"] // 3 if rules else data["worth"] * 2 // 3 if crooked else data["worth"] // 2
    price = sagas.prices(scene)(f"cargo {item['name']} {item['about']}", price)
    shares = data.get("shares") or {str(one["id"]): 1}
    total = max(bands.SHARES["boss"], sum(shares.values())) if data.get("shares") else 1
    paid_out = []
    for who, share in shares.items():
        paid = round(price * share / total)
        other = world.thing(int(who))
        paid_out.append(f"{other['name']} gets {mortal.coins(paid)}.")
        if int(who) in scene.ids:
            scene.on_coin(marks, other["name"], f"+{paid} CC", f"for {item['name']}")
        else:
            world.change(other["id"], data=other["data"] | {"coin": other["data"]["coin"] + paid})
    world.change(item["id"], f"Sold to {buyer}", state="gone")
    marks.append({"type": "gave", "text": f"{item['name']} sold to {buyer}"})
    part = " The crew divides the price by rank. " + " ".join(paid_out) if data.get("shares") else ""
    trade = f" How they make a living: {ruler['crimes']}" if town and not market else ""
    return roll, f"({one['name']} sells {item['name'].lower()} to {buyer} for {mortal.coins(price)}.{part}{' ' + broke if broke else ''} Show how the deal is made.{trade})"
