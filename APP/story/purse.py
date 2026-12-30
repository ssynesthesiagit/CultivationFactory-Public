"""What the town will pay, what it keeps for a buyer, and what goes out of a purse each season."""
from __future__ import annotations

from functools import lru_cache
import json
import random

from . import jungle, mortal, sagas, treasures
from .world import DAY

# In GT, except where a purse or a counter actually changes hands (copper).
BUDGET = (0, 200, 200, 400, 400, 2400, 2400, 2400, 4400, 4400, 4200, 4200, 4200, 24200, 24200, 24200, 24200, 24200, 142000, 142000, 160000)
GRADE = (0, 200, 2000, 20000, 100000)
PAY = {1: 8, 2: 20, 3: 45, 4: 70, 5: 100, 6: 150}
JOB = (0, 45, 250, 2400, 15000)  # a dangerous job, by the realm of those met on it
TILL = (300, 3000, 15000, 60000, 120000)
WEEK, SEASON = 7 * DAY, 15 * DAY
LIVING, CARE, FREE = .03, .02, .05
DUES, RANK, CREW, GATE = .20, .02, .10, .01
FLOOR, ROOM, QUIET = 3, 20, (0, 20, 100, 1000, 5000)
DEPOSIT, PREMIUM = 5, 1.25
GAIN = (0, 50, 150, 400, 1000)
HEAL = ("", "Nine-Breath Recovery Pill", "Bone-Knitting Jade Paste", "Nine-Revolution Restoration Pill", "Imperial Feast of Returning Spring")
DRAUGHT = (0, 1, 2, 3, 4)
PICK = """A buyer tells a dealer what they want. Choose the closest of the things on the list by what it does, whom it fits and the Way it suits. Answer with its exact name."""


def earned(scene, marks, state, rate, days, work):
    pay, state["fraction"] = divmod(rate * days * DAY + state.get("fraction", 0), SEASON)
    scene.on_coin(marks, scene.actor["name"], f"+{pay} CC", f"for work as {work}")
    return pay


def wages(level, pay):
    grade = treasures.carried(level)
    if not grade:
        return {1: .2, 2: .4, 3: .8}
    return {danger: round(amount * JOB[grade] / PAY[3]) for danger, amount in pay.items()} if grade > 1 else pay


def counter(scene, item, worth=None, sold=False):
    """One purse for the town and a separate appetite for each kind. A week restores one step of each."""
    world, city, data = scene.world, scene.city, item["data"]
    key = f"counter {scene.land['key']} {place(scene)}"
    week = world.now // WEEK
    till = world.setting(key, {})
    size = min(4, city["level"] // 3) if city else {"small": 0, "middling": 1, "great": 2, "vast": 3}.get(scene.land["size"], 1)
    left = till["left"] if till.get("week") == week else 100 * TILL[size]
    kind = data.get("treasure", {}).get("kind")
    sort = kind if kind in ("weapon", "armour", "consumable") else treasures.sort(item) if kind else "goods"
    since, count = till.get(sort, [week, 0])
    count = max(0, count - (week - since))
    if worth is None:
        worth = treasures.price(item) if kind else data["worth"]
    worth = sagas.prices(scene)(item["name"], worth)
    if data.get("worn"):
        worth = worth * 2 // 3
    if data.get("uncared"):
        worth = worth * 9 // 10
    offer = max(1, round(worth * .75 ** count))
    if book := data.get("treasure", {}).get("book"):
        copies = f"copies sold {book['id']}"
        previous = world.setting(copies, 0)
        offer >>= previous
        if sold:
            world.set(copies, previous + 1)
            where = f"books sold {scene.land['key']} {place(scene)}"
            style = book.get("fights") or ", ".join(row["name"] for row in book["techniques"])
            world.set(where, world.setting(where, {}) | {book["id"]: [book["name"], book["by"], style]})
    paid = min(left, offer)
    if sold:
        world.set(key, till | {"week": week, "left": left - paid, sort: [week, count + 1]})
        if (lost := data.get("taken")) and lost["land"] == scene.land["key"] and world.now < lost["until"]:
            scene.actor["data"]["recognised"] = lost | {"item": item["name"]}
    return paid, offer - paid


def beaten(scene, foe):
    for item in treasures.among(scene.items(foe["id"])):
        wear(scene, foe, item)


def wear(scene, foe, item):
    lost = {"who": foe.get("id"), "owner": foe["name"], "land": scene.land["key"], "until": scene.world.now + SEASON}
    scene.world.change(item["id"], data=item["data"] | {"worn": True, "taken": lost})


def budget(one):
    """The last printed budget holds above level twenty too."""
    return 100 * BUDGET[min(20, one["body"]["level"])]


def idle(one):
    return max(0, one["data"]["coin"] - (round(budget(one) * FREE) or 75))


def gained(one):
    data = one["data"]
    return max(0, data["coin"] - data.get("saved", data["coin"]))


def bill(one, items, wall, scene=None):
    level, data = one["body"]["level"], one["data"]
    house = data.get("house")
    living = round(budget(one) * LIVING / (2 if house else 1)) if level else 75
    if scene:
        living = sagas.prices(scene)("food", living)
    care = round(sum(map(treasures.price, items)) * CARE)
    if house:
        dues = round(gained(one) * (DUES + house["court"] * RANK))
    elif data.get("crew"):
        dues = round(gained(one) * CREW)
    else:
        dues = round(budget(one) * GATE) if wall else 0
    return living, care, dues


def first(one):
    """The first season boundary at least a full season after joining a house, or without one after their story began."""
    house = one["data"].get("house")
    return (house["joined"] * DAY if house else one["at"]) // SEASON + 2


def owes(scene, one):
    """What the season takes that has ended while the passage was told, and is not paid for yet."""
    if jungle.inside(scene) or scene.world.now // SEASON < first(one) or scene.world.now // SEASON <= one["data"].get("season", scene.world.now // SEASON):
        return 0
    return min(one["data"]["coin"], sum(bill(one, treasures.among(scene.items(one["id"])), scene.city.get("gate"), scene)))


def clerk(one):
    if house := one["data"].get("house"):
        from . import sect
        home = mortal.region(one["data"]["sect"])["standing"]["disciple"]
        return f"{home['clerk']}, {home['at']} · {sect.rank(one)['name']}'s share"
    return "Crew share" if one["data"].get("crew") else "Gate dues"


def season(scene, one, due=False):
    """Keep count of where they live and what they have ordered. When it is ``due``, settle every boundary crossed, including on a long journey."""
    data, world = one["data"], scene.world
    now = world.now // SEASON
    data.setdefault("saved", data["coin"])
    city = scene.city
    gate = city.get("gate") and city["title"]
    if gate != data.get("settled_in"):
        data.update(settled_in=gate, moved_in=world.now)
    since = data["season"] = max(data.get("season", now), scene.back)  # whoever was not played lived by their work in the meantime
    for order in list(data.get("orders", [])):
        if world.now >= order["end"]:
            release(scene, order, one)
    if now <= since or not due:
        return
    if jungle.inside(scene):
        data.update(season=now, saved=data["coin"], poor=False,
                    reckoning=f"{one['name']} owes a turn on the carrying pole for food and gear.")
        scene.on_promise([], one["name"], "take a turn carrying the sick for the families who fed me")
        return
    if since < first(one) - 1:
        since = data["season"] = first(one) - 1
        data["saved"] = data["coin"]  # earnings in the free season stay theirs
        if now == since:
            return
    items = treasures.among(scene.items(one["id"]))
    cash, credit = data["coin"], data.get("merit", 0)
    income = share = 0
    for boundary in range(since + 1, now + 1):
        income += gained(one)
        living, care, dues = bill(one, items, gate and data["moved_in"] <= boundary * SEASON - DAY, scene)
        share += dues
        merit = min(data.get("merit", 0), dues // 100) if data.get("house") and data.get("pay_merit") else 0
        if merit:
            data["merit"] -= merit
        total = living + care + dues - merit * 100
        poor = total > data["coin"]
        paid = min(total, data["coin"])
        data["coin"] -= paid
        data["saved"] = data["coin"]
        for item in items:
            if bool(item["data"].get("uncared")) != poor:
                item["data"]["uncared"] = poor
                world.change(item["id"], data=item["data"])
    spent = credit - data.get("merit", 0)
    note = f"{one['name']} paid {mortal.coins(cash - data['coin'])}" + (f" and {spent} merit" if spent else "") + (" for the season" if now - since == 1 else f" over {now - since} seasons")
    of_it = ", ".join(f"{what} {mortal.coins(much)}" for what, much in (("gained", income), (clerk(one), share)) if much)
    note = note + (f" ({of_it})" if of_it else "") if cash > data["coin"] or spent else f"{one['name']} had nothing to pay the season with"
    data.update(season=now, poor=poor, reckoning=note + (", visibly hard up, gear neglected" if poor else ""))


def at_home(scene):
    from . import caves, sect, standing
    return sect.home(scene) or standing.of(scene) and standing.home(scene) and caves.held(scene.world, scene.actor)


def beds(scene):
    from . import inns
    if not place(scene) or "market" in scene.party["data"]:
        return {}
    level = scene.actor["body"]["level"]
    prices = inns.beds(scene, level)
    if prices is None:
        if at_home(scene):
            return {}
        prices = {"Common floor": FLOOR, "Private room": ROOM} | ({"Quiet chamber": QUIET[treasures.carried(level)] * 100} if level else {})
    price = sagas.prices(scene)
    return {bed: price("lodging " + bed, cost) for bed, cost in prices.items()}


def sleep(scene, marks, bed, inn=""):
    from . import caves, inns, sect, standing
    one = scene.actor
    if jungle.inside(scene):
        if not scene.out or scene.place["data"].get("country", {}).get("souls"):
            scene.on_time(marks, "1 hour")
            return "They carried dry wood for an hour. A family tied up a hammock beside their own and took the first watch."
        return ""
    if inn:
        scene.on_go(marks, inn)
    if home := inns.home(scene):
        if "quiet" in home["done"] and one["body"]["level"]:
            marks += standing.gain(one, standing.breath(scene, one, chamber=True, hours=2, marks=marks)[0])
        if "bath" in home["done"]:
            one["data"]["pills"] = max(0, one["data"].get("pills", 0) - 1)
        visit = inns.here(scene).get("trouble", "") if mortal.chance.randrange(8) == 0 else ""
        return f"They slept under their own roof for nothing. {visit}"
    if bed and not inns.here(scene, "inns"):
        choices = [row for row in inns.near(scene).values() if row["kind"] == "inns" and (bed != "Quiet chamber" or row["quiet"] != "-")]
        if choices:
            scene.on_go(marks, min(choices, key=lambda row: row["band"])["name"])
    if inns.here(scene, "inns"):
        bed = bed or "Common floor"
    elif at_home(scene):
        if sect.home(scene) and not caves.held(scene.world, one):
            scene.on_go(marks, standing.of(scene)["mat"])
        return "They slept in their own bed for nothing."
    if (price := beds(scene).get(bed)) is None:
        return "They slept where they could." if place(scene) else ""
    if price > one["data"]["coin"]:
        return "They slept where they could, without a coin to spare."
    scene.on_coin(marks, one["name"], f"-{price} CC", bed)
    if bed == "Quiet chamber":
        marks += standing.gain(one, standing.breath(scene, one, chamber=True, hours=2, marks=marks)[0])
    words = f"They took a {bed.lower()} for {mortal.coins(price)}."
    if inn := inns.here(scene, "inns"):
        words += " " + inn[{"Common floor": "common", "Private room": "room", "Quiet chamber": "quiet"}[bed]]
        if bed != "Quiet chamber" and mortal.chance.randrange(4) == 0:
            words += " That night: " + inn["night"]
    return words


def wish(scene, words, ask):
    grade = max(1, treasures.carried(scene.actor["body"]["level"]))
    dice = random.Random(f"{scene.world.reign} {words}")
    there, choices = treasures.there(scene.world), {}
    for kind in ("weapon", "armour", "wondrous", "manual") * 4:
        item = treasures.draw(dice, grade, kind, there | choices.keys(), luck=0, land=scene.land["key"], place="shop")
        if item["name"] not in there:
            choices[item["name"]] = item
    lines = "\n".join(f"{name}: {item['about']}" for name, item in choices.items())
    name = ask(PICK, f"Wanted: {words}\n{lines}\nAnswer:", "root ::= " + " | ".join(json.dumps(key, ensure_ascii=False) for key in choices))
    return choices[name]


def place(scene):
    from . import families
    return "" if jungle.inside(scene) else families.town(scene)


def town(scene):
    return scene.party["data"].get("market", {}).get("title") or place(scene)


def exchange(scene, unit="CC"):
    return scene.actor["data"].get("exchange", {}).get(town(scene), 0) // (100 if unit == "merit" else 1)


def sold(scene, marks, item, worth=None, unit="CC"):
    paid, trade = counter(scene, item, worth, True)
    if unit == "merit":
        paid, trade = paid // 100, trade // 100
    if paid:
        (scene.on_merit if unit == "merit" else scene.on_coin)(marks, scene.actor["name"], f"+{paid} {unit}", f"for {item['name']}")
    if trade:
        scene.actor["data"].setdefault("exchange", {})[town(scene)] = exchange(scene) + trade * (100 if unit == "merit" else 1)
        marks.append({"type": "coin", "text": f"{money(trade, unit)} in trade at {town(scene)}"})
    return money(paid, unit) + (f" and {money(trade, unit)} in trade" if trade else "")


def money(much, unit):
    return f"{much} merit" if unit == "merit" else mortal.coins(much)


def funds(scene, unit):
    return scene.actor["data"].get("merit" if unit == "merit" else "coin", 0) + exchange(scene, unit)


def charge(scene, marks, price, unit, name):
    one = scene.actor
    if price > funds(scene, unit):
        return False
    trade = min(price, exchange(scene, unit))
    if trade:
        one["data"]["exchange"][town(scene)] -= trade * (100 if unit == "merit" else 1)
        marks.append({"type": "coin", "text": f"Traded {money(trade, unit)} for {name}"})
    if price > trade:
        (scene.on_merit if unit == "merit" else scene.on_coin)(marks, one["name"], f"-{price - trade} {unit}", f"for {name}")
    return True


def reserve(scene, marks, item, price, unit="CC", wait=0):
    """Keep the very thing, including an unseen book's contents, out of circulation for a year."""
    one, world, name = scene.actor, scene.world, item["name"]
    first = (price + DEPOSIT - 1) // DEPOSIT
    terms = f"{name} costs {money(price, unit)}, {money(first, unit)} down"
    if not charge(scene, marks, first, unit, name):
        return f"({terms}. They cannot pay that much today.)"
    key = item.get("id") or world.add("item", name, item["about"], hidden=item.get("hidden", ""), region=scene.land["key"], data=item["data"])
    world.change(key, state="reserved")
    one["data"].setdefault("orders", []).append({"id": key, "name": name, "town": town(scene), "unit": unit, "price": price,
        "due": price - first, "ready": world.now + wait * SEASON, "end": world.now + len(scene.land["year"]) * SEASON})
    return f"({terms}. The dealer takes it and sets the piece aside for a year at {town(scene)}." + (f" It comes in {wait} season{'s' * (wait > 1)}." if wait else "") + ")"


def release(scene, order, one):
    one["data"]["orders"].remove(order)
    item = scene.world.thing(order["id"])
    scene.world.change(item["id"], state="" if item["holder"] else "gone")


def instalment(scene, marks, choice):
    key, _, sum_ = choice.partition(" ")
    world, one = scene.world, scene.actor
    order = next(o for o in one["data"]["orders"] if o["id"] == int(key))
    unit, name = order["unit"], order["name"]
    if order["town"] != town(scene) or world.now >= order["end"]:
        return ""
    much = min(order["due"], int(sum_) if sum_ else funds(scene, unit))
    if not charge(scene, marks, much, unit, name):
        return ""
    order["due"] -= much
    if order["due"]:
        return f"({name} is set aside. There is {money(order['due'], unit)} still to pay.)"
    if days := _until(world, order["ready"]):
        return f"({name} is paid for in full. It comes in {days} day{'s' * (days > 1)}.)"
    one["data"]["orders"].remove(order)
    world.change(order["id"], state="", holder=one["id"])
    world.learns([one["id"]], order["id"])
    marks.append({"type": "got", "text": f"{one['name']} now carries: {name}"})
    return f"({name} is paid for in full. The dealer hands it over.)"


def asking(scene, item):
    return sagas.prices(scene)(item["name"], treasures.price(item))


def dealers(scene):
    return [item for person in scene.people() if "wares" in person["data"] for item in treasures.among(scene.items(person["id"]))]


def aside(scene, marks, name):
    from . import meets, standing
    if visit := scene.party["data"].get("market"):
        if item := next((row for row in meets.stock(scene) if row["name"] == name and row["price"]), None):
            return reserve(scene, marks, meets.ware(visit, item), item["price"])
    elif name.isdigit():
        if item := next((row for row in dealers(scene) if row["id"] == int(name)), None):
            return reserve(scene, marks, item, asking(scene, item))
    elif item := standing.shelved(scene, name):
        merit = standing.shop(scene)["unit"] == "merit"
        return reserve(scene, marks, item, item["cost"] if merit else item["worth"], "merit" if merit else "CC")
    return ""


def commission(scene, marks, words, ask):
    item = wish(scene, words, ask)
    return reserve(scene, marks, item, round(item["worth"] * PREMIUM), wait=mortal.chance.randint(1, 3))


def smith(scene, marks, key):
    one = scene.actor
    item = next(row for row in scene.items(one["id"]) if row["id"] == int(key))
    if not item["data"].get("worn") or not charge(scene, marks, treasures.price(item) // 10, "CC", "repairs"):
        return ""
    item["data"].pop("worn")
    scene.world.change(item["id"], data=item["data"])
    return f"(The smith has mended {item['name']}. It is worth its full price again.)"


def _until(world, at):
    return max(0, (at - world.now + DAY - 1) // DAY)


def _balance(order):
    due = order["due"]
    if order["unit"] == "merit":
        return {"owed": f"{due} merit", "scale": 1}
    unit = mortal.coins(due).split()[1]
    scale = mortal.COINS[unit]
    amount = f"{due / scale:.2f}".rstrip("0").rstrip(".")
    return {"owed": f"{amount} {unit}", "unit": unit, "scale": scale}


def view(scene):
    one, world = scene.actor, scene.world
    if jungle.inside(scene):
        return dict(inside=True, season="Food and care go round. Take your turn carrying the sick.", beds={}, orders=[], smith=[], dealers=[], town="", trade="", hand=None)
    items = treasures.among(scene.items(one["id"]))
    living, care, dues = bill(one, items, scene.city.get("gate"), scene)
    here = town(scene)
    hand = scene.party["data"].get("hand")
    return {"trade": exchange(scene) and mortal.coins(exchange(scene)), "hand": hand and hand["owner"] == one["id"] and f"{hand['who']} asks for {mortal.coins(hand['cost'])}",
            "season": f"Each season · Living {mortal.coins(living)} · Care {mortal.coins(care)} · Gained {mortal.coins(gained(one))}" + (f" · {clerk(one)} {mortal.coins(dues)}" if dues or one["data"].get("house") else ""),
            "beds": {name: mortal.coins(cost) for name, cost in beds(scene).items()},
            "orders": [order | _balance(order) | {"here": here == order["town"], "days": _until(world, order["ready"]),
                               "left": _until(world, order["end"])} for order in one["data"].get("orders", [])],
            "smith": [{"name": row["name"], "id": row["id"], "price": mortal.coins(treasures.price(row) // 10)} for row in items if row["data"].get("worn") and here],
            "dealers": [{"name": row["name"], "id": row["id"], "price": mortal.coins(asking(scene, row))} for row in dealers(scene)] if here and "market" not in scene.party["data"] else [],
            "town": here}


def medicine(grade, rich, week):
    """Treasury goods by the dose, and the Handbook's training pills, which have no combat use."""
    def listed(name, use):
        return treasures.made({"kind": "consumable", "item_name": name}, 1) | {"use": use}

    def dose(name, use, amount, text, cost):
        return treasures.made({"kind": "consumable", "name": f"{treasures.GRADES[grade]} {name}", "dose": use, "amount": amount, "text": text, "value_gt": cost}, 1) | {"use": use}

    healing = listed(HEAL[grade], "Heal")
    other = min(4, grade + 1)
    stock = [healing, dose("Cultivation Pill", "Gather attainment", GAIN[grade], f"Gather {GAIN[grade]} attainment. Repeated use leaves dregs.", healing["worth"] / 100),
             dose("Gate Draught", "Break through", DRAUGHT[grade], f"+{DRAUGHT[grade]} on the next breakthrough only. One draught at a time.", GRADE[grade] // 2),
             dose("Cleansing Bath", "Clear the dregs", 1, "Wash out one dose of dregs and ease the harm it did by one step.", GRADE[grade] // 10)]
    more = [listed("Minor Qi-Returning Pill" if grade == 1 else "Meridian-Cleansing Elixir", "Restore qi"),
            listed("Clear-Mind Study Incense", "Meditate"), listed(week.choice(("Firebolt Talisman", "Flame-Tongue Weapon Oil") if grade == 1 else ("Mirror-Reversal Talisman", "Thunder-Escape Talisman") if grade == 2 else ("Imperial Heaven-Splitting Weapon Oil",)), "Fight")]
    if other != grade:
        more.append(listed(HEAL[other], "Heal"))
    return stock + (more if rich else [week.choice(more)])


@lru_cache(maxsize=None)
def hands(land):
    out = []
    for key in ("everywhere", land):
        file = mortal.REGIONS / f"{key}_hands.md"
        if file.exists():
            for entry in file.read_text().split("\n## ")[1:]:
                title, terms, who, asks, *rest = entry.strip().splitlines()
                share, level, kind = terms.split(" | ")
                out.append({"title": title, "share": int(share), "level": int(level), "kind": kind, "who": who, "asks": asks,
                            **dict(line.split(": ", 1) for line in rest)})
    return out


def drawn(scene, at, strangers=True):
    """A piece of good or bad luck comes back in a later scene. Never show the private lines on the page."""
    from . import hidden
    data, land = scene.actor["data"], scene.land["key"]
    if later := next((note for note in data.get("later", []) if note["land"] == land and at >= note["at"]), None):
        return {"text": f"Show what has come of the meeting with {later['who']}: {later['what']}", "returned": later}
    if jungle.inside(scene):
        return
    spare = idle(scene.actor)
    if not spare or data.get("asked_for") == at // SEASON:
        return
    lost = data.get("recognised")
    blood = lost and lost["land"] == land and at < lost["until"]
    if not blood and (not strangers or not hidden.falls(spare / (spare + max(100, budget(scene.actor))))):
        return
    choices = [row for row in hands(land) if row["level"] <= scene.actor["body"]["level"]]
    known = [row for row in choices if row["kind"] == "blood"] if blood else []
    if not (pool := known or [row for row in choices if row["kind"] != "blood"]):
        return
    row = mortal.chance.choice(pool)
    cost = max(1, spare // (0, 10, 5, 3)[row["share"]])
    found = f" They recognise {lost['owner']}'s {lost['item']}." if known else " They have heard of the coin you have to spare."
    return {"text": f"{row['who']}. {row['asks']}{found} The sum is {mortal.coins(cost)}. Stop for the answer. Secret: {row['True']} A clue: {row['Trick']}",
            "hand": {"title": row["title"], "cost": cost, "who": row["who"].split(" | ")[0], "land": land, "owner": scene.actor["id"]}}


def answer(scene, marks, how):
    from . import fight, roads
    hand = scene.party["data"].pop("hand")
    one, world, cost = scene.actor, scene.world, hand["cost"]
    row = next(row for row in hands(hand["land"]) if row["title"] == hand["title"])
    roll, pay, result = None, how == "Pay", "No"
    if how in ("Bargain", "Trick", "Run"):
        skill = {"Bargain": "Persuasion", "Trick": "Deception", "Run": "Athletics"}[how]
        roll = mortal.staked(scene.check(skill, roads.hard(row["level"], one)), how)
        if roll["passed"] and how == "Bargain":
            pay, cost = True, max(1, cost // 2)
        elif roll["passed"]:
            result = "Trick" if how == "Trick" else "No"
    if pay and one["data"]["coin"] >= cost:
        scene.on_coin(marks, one["name"], f"-{cost} CC", f"to {hand['who']}")
        result = "Yes"
    who = world.named(hand["who"], "person", near=scene.place["id"])
    if not who:
        who = world.thing(world.add("person", hand["who"], row["who"].split(" | ", 1)[1], region=hand["land"], place=scene.place["id"], data={"level": row["level"]}))
    world.feels(who["id"], one["id"], 2 if result == "Yes" else -1, hand["title"])
    if how == "Fight" or roll and not roll["passed"] and row["kind"] in ("threat", "theft", "blood"):
        fight.begins(scene, [[one], [who]], "fight")
    if result == "Yes":
        one["data"].setdefault("later", []).append({"at": world.now + SEASON, "land": hand["land"], "who": hand["who"], "what": row[result]})
    paid = mortal.coins(cost) if result == "Yes" else "nothing"
    return roll, f"({how}. {hand['who']} received {paid}. Show the immediate consequence, leave the rest for later: {row[result]})"
