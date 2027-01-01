"""The Way of the Harvest between fights: orders, the pear, the Herbal's rites, and what the page shows.

Every act is ``(record, sheet, dice, **choice)`` and returns a receipt: ``message`` (one sentence for
the player), ``done``, ``rolls``, ``gained`` and ``spent`` Lots, ``days`` that have passed, and where they
apply ``pay``, ``earn``, ``harm``, ``encounter``, ``events`` (what happened meanwhile) and ``secret``
(what the player must not be told). A journey may pass the plain sheet: cl, pb, key or gathering,
talents, insights, paths and variant by name, charisma, persuasion, strength, dexterity, constitution.
"""

import copy

from .harvest_garden import DC, TABLE, UNIQUE, Garden, growing, neighbours, need
from .harvest_taking import AGES, AIMS, HANDS, NATURES, No, beast, grade, seen, square
from .lots import PHASES, QUALITIES, VIRTUES, breaks, feeds

SEASONS = ("spring", "summer", "autumn", "winter")


class Harvest(Garden):
    # Odd Orders --------------------------------------------------------------------------------

    def order(self, name, recipe_dc=None):
        unique = name in UNIQUE
        need(not unique or self.sheet.get("unique", {}).get(name, "there") == "there", "Somebody has used it up. There is no other.")
        dc = 28 if unique else recipe_dc - 10 if recipe_dc else 24
        self.h.setdefault("orders", []).append(dict(name=name, dc=dc, unique=unique, leads=0, heard=0))
        return "You begin to ask around."

    def hunt(self):
        need(self.h.get("orders"), "You are not looking for anything.")
        return self.h["orders"][-1]

    def ask(self, persuasion=False):
        order = self.hunt()
        need("prices" not in order, "You have found it. It is a matter of the price now.")
        self.spend_days(30)
        found = self.check(order["dc"], skill="persuasion" if persuasion else "gathering") >= 0
        if found:
            self.lead(order, 1 + self.has("World-Root Courtesy"))
        text = "Somebody has heard of somebody who has seen it." if found else "A month of questions, and you learn nothing new."
        if self.roll(6) == 1:
            order["heard"] += 1
            text += " Somebody else has heard what you are looking for, and the price goes up."
        return text

    def lead(self, order, n=1):
        order["leads"] += n
        if self.has("Heavenly Material Recognition") and order["unique"]:
            order.setdefault("first_price", self.roll(8))

    def name_it(self):
        """Name-the-Harvest Mandate: the thing of an Odd Order, or the source before you for an hour."""
        need(self.has("Name-the-Harvest Mandate"), "You have not learned to call things by their name.")
        if self.h.get("orders"):
            order = self.hunt()
            need(not order.get("named"), "You have named it in this hunt.")
            need(self.once("mandate", "long"), "You need a Long Rest before you can name another.")
            order["named"] = True
            self.lead(order)
            return "You say its name aloud, and somewhere it turns its head."
        s = self.living()
        need(self.once("mandate", "long"), "You need a Long Rest before you can name another.")
        self.h["mandate"] = dict(name=s["name"], day=self.day)
        return "You say its name aloud, and it stands a little clearer before you."

    def rumour(self):
        need(self.has("Heavenly Material Recognition"), "Nobody tells you such things.")
        need(self.once("rumour", 365), "You have heard your rumour for this year.")
        if not (self.h.get("orders") and self.hunt()["unique"]):
            self.order(self.pick([k for k in UNIQUE if self.sheet.get("unique", {}).get(k, "there") == "there"]))
        order = self.hunt()
        self.lead(order)
        self.out.update(name=order["name"], place=UNIQUE[order["name"]]["place"])
        return "You hear of one thing of which there is only one."

    def go(self):
        order = self.hunt()
        need("prices" not in order, "You are standing in front of it.")
        need(order["leads"] >= (3 if order["unique"] else 1), "You do not know where to go yet.")
        if order["leads"] < 3 and self.roll(6) > 2 * order["leads"]:
            order["leads"] = 0
            return "It is perfect, and it is false. You have to begin again."
        numbers = [order["first_price"]] if "first_price" in order else []
        while len(numbers) < 1 + order["heard"]:
            numbers.append(self.roll(8))
        order["prices"] = numbers
        self.out["prices"] = [TABLE["orders"][n - 1]["text"] for n in numbers]
        return "It is the real thing, and it belongs to somebody."

    def settle_price(self, bed=None, life=False, tell=True):
        """Pay the first price still open: ``bed``: the plant they choose, or any, ``life``: a year of it in place of work."""
        order = self.hunt()
        need(order.get("prices"), "Nobody has named a price yet.")
        row = TABLE["orders"][order["prices"][0] - 1]
        if "plant" in row and not (self.g and any(map(growing, self.g["beds"]))):
            row = TABLE["orders"][0]  # No garden to choose from: they take the stones.
        if "order" in row and not order.pop("brought", False):
            self.h["orders"].append(dict(name=f"something like {order['name']}", dc=row["order"], unique=False, leads=0, heard=0, within=True))
            return "They want another thing of this kind. You begin to ask around again."
        if "lead" in row:
            need(order["leads"] > 3 or order.get("truth"), "You do not know the truth about their dead yet.")
            order.pop("truth", None)
        if "gt" in row:
            self.put("pay", gt=row["gt"])
        elif "lose" in row:
            self.out["must_lose"] = "One Pear, Two Ladders, before witnesses"
        elif "plant" in row:
            if bed is None:
                bed = self.pick([i for i, p in enumerate(self.g["beds"]) if growing(p)])
            self.calm(self.plant(bed))
            self.lose(self.plant(bed), bed)
        elif "or_life" in row:
            if life:
                self.put("pay", life=row["or_life"])
            else:
                self.spend_days(row["days"])
        elif "tell" in row and not tell:
            self.account(-3)
        order["prices"].pop(0)
        if order["prices"]:
            return "You pay, and they have one more wish."
        return self.brought(order)

    def truth(self, persuasion=False):
        """One more lead, for the truth about a dead relative."""
        order = self.hunt()
        need(order.get("prices") and "lead" in TABLE["orders"][order["prices"][0] - 1], "Nobody has asked you for that.")
        self.spend_days(30)
        if self.check(order["dc"], skill="persuasion" if persuasion else "gathering") < 0:
            return "A month among old neighbours, and nobody wants to remember."
        order["truth"] = True
        return "You know now how they died. You would rather have been told something else."

    def brought(self, order):
        self.h["orders"].pop()
        self.out["fulfilled"] = order["name"]
        if order["unique"]:
            self.gain(dict(UNIQUE[order["name"]], name=order["name"]), own=False)
        if order.get("within"):
            self.hunt()["brought"] = True
            return "You have what they asked for in exchange."
        return "You carry it home, and it is yours."

    def use(self, name):
        """What a thing that exists once does, when somebody finally does it."""
        index = next((i for i, item in enumerate(self.lots) if item["name"] == name), None)
        bed = next((b for b in (self.g or {}).get("beds", ()) if b and b["name"] == name), None)
        need(index is not None or bed, "You do not have it.")
        row = UNIQUE[name].get("use", {})
        why = self.cannot_use(name, index is None)
        need(not why, why)
        if "every" in row:
            self.once(name, row["every"])
        if "timer" in row:
            self.h["egg"] = self.day + row["timer"]
        if row.get("spent"):
            self.spend(index)
            self.out["used_up"] = name
        if row.get("ripens"):
            self.ripen(dict(UNIQUE[name], name="A leaf that was somebody else's", quality="Normal"))
        for key in ("world", "rest", "ends"):
            if key in row:
                self.out[key] = row[key]
        return row["message"]

    def cannot_use(self, name, planted):
        row = UNIQUE[name].get("use", {})
        if "message" not in row:
            return "It does what it does where it stands."
        if "every" in row and not self.free(name, row["every"]):
            return "Once a year, and you have had it."
        if "timer" in row and self.h.get("egg"):
            return "It is warm."
        if row.get("spent") and planted:
            return "Take it out of its bed first."

    # One Pear, Two Ladders ---------------------------------------------------------------------

    def pear(self, climb, rival_climb=None, rival_bonus=None, stake=None):
        """One round. Left out, the rival's choice is made for them, and their bonus is that of your visitor."""
        game = self.h.setdefault("pear", dict(worth=1, score=[0, 0], fallen=0))
        if stake is not None:
            need("stake" not in game and not game["fallen"], "The baskets are on the grass already.")
            game["stake"] = self.spend(stake)
        w, score = game["worth"], game["score"]
        if rival_bonus is None:
            rival_bonus = self.gathering()
        if rival_climb is None:
            rival_climb = self.roll(6) <= 2 * w
        if not climb and not rival_climb:
            game["worth"] = w + 1
            if self.roll(6) >= w + 1:
                return "You both wait, and the pear gets a little riper."
            text = "You both wait, and the wind has it."
        elif climb and rival_climb:
            lead = self.check(0) - self.roll(20) - rival_bonus
            if lead:
                score[lead < 0] += w
            text = "You both climb. " + ("You are faster." if lead > 0 else "They are faster." if lead else "You both reach it, and it falls.")
        else:
            there = (self.check(10 + 2 * w) if climb else self.roll(20) + rival_bonus - 10 - 2 * w) >= 0
            score[bool(climb) != there] += w - (not there)
            who = "You climb alone" if climb else "You watch them climb alone"
            text = f"{who}, and " + ("the pear is picked." if there else "the ladder falls.")
        game.update(fallen=game["fallen"] + 1, worth=1)
        self.out["score"] = list(score)
        if game["fallen"] < 3 or score[0] == score[1]:
            return text + " There is another pear."
        won = self.out["won"] = score[0] > score[1]
        del self.h["pear"]
        if won and "stake" in game:
            self.lots.append(game["stake"])
            self.gain(self.random_lot(None, game["stake"]["step"]), own=False)
        return text + (" You have won." if won else " You have lost, and you shake hands.")

    # The Herbal and the care of Lots -----------------------------------------------------------

    def study(self, index):
        need(self.has("Ten-Thousand Herb Catalogue"), "You would not know what to write down.")
        self.out["minutes"] = 60
        self.enter(seen(self.lots[index]), studied=True)
        return "You draw it from all sides and write down what it wants."

    def ledger(self):
        s = self.here()
        need(self.has("Field Ledger"), "You keep no ledger.")
        book = self.h.setdefault("ledger", [])
        need(s["site"] not in book, "It is in your ledger.")
        need(len(book) < (3 + self.pb) * (1 + self.has("Sect Supply Officer")), "Your ledger is full.")
        book.append(s["site"])
        return "You write down where it stands, in a hand that only you can read."

    def room(self, item):
        """How much of your sealing one Lot takes up."""
        light = (item["step"] == 1 and self.has("Drying Shed Method")) or (item["phase"] == "Water" and self.has("Dew Jar Method"))
        return 0.5 if light else 1

    def seal(self, indices):
        need(sum(self.room(self.lots[i]) for i in indices) <= self.gathering_base(), "You cannot seal so many at once.")
        for i in indices:
            item = self.lots[i]
            repaired = 1 if self.has("Spirit-Sealing Wax") else 0
            if self.has("Jade-Seal Preserver"):
                repaired = 3 if self.cl >= 10 else 2
            if item["quality"] == "Bruised" and item["step"] <= repaired:
                item["quality"] = "Normal"
            span = self.seal_days()
            if span and item["step"] <= 2 and self.has("Spirit-Sealing Wax"):
                span *= 2
            if item["step"] in (4, 5) and self.has("Heaven-Sealed Vault"):
                span = None
            item["sealed"] = span and self.day + span
        self.out.update(minutes=10, masked=self.has("Spirit Vault Bundle"))
        return "You seal them, one after the other, and press your thumb into the wax."

    def gathering_base(self):
        return max(1, self.pb + self.sheet["key"] if "key" in self.sheet else self.sheet.get("gathering", self.pb))

    def shift(self, indices, way):
        """A week in a dew jar makes a Lot one Temper colder, in a drying shed one warmer. Once for each Lot."""
        need(self.has("Drying Shed Method" if way == "warm" else "Dew Jar Method"), "You have nothing to hang it in.")
        for i in indices:
            fits, why = self.test(way, self.lots[i])
            need(fits, why)
        self.spend_days(7)
        for i in indices:
            self.lots[i]["temper"] += 1 if way == "warm" else -1
            self.lots[i]["shifted"] = True
        return "After a week in the shed it is warmer to the touch." if way == "warm" else "After a week in the jar it is cooler to the touch."

    def tag(self, index, craft):
        need(self.has("Ingredient Compatibility"), "You can't tell what it would be best for.")
        self.lots[index]["tag"] = craft
        return "You tie a note to it that says what it is best for."

    def pack(self, indices, name):
        need(self.has("Essence-Thread Packing"), "You have not learned to bind them.")
        for i in indices:
            self.lots[i]["packet"] = name
        return "You bind them together with a thread of essence, in the order in which they will burn."

    def sell(self, index, favour=False):
        """A fair buyer. ``favour``: to your sect, for favours and access instead of stones."""
        item = self.lots[index]
        fits, why = self.test("sell", item)
        need(fits, why)
        trusted = self.variant == "Sect Tithe" or self.has("Sect Supply Officer")
        need(not favour or trusted, "Your sect does not trade in favours with you.")
        if item["step"] == 1 and self.has("Market Bundle"):
            self.market()
            fair = self.check(12)
            if fair < 0:
                return "Nobody at the market offers a fair price today."
            if fair >= 5:
                self.event("You hear a rumour with it.", rumour=True)
        item = self.spend(index)
        value = self.value(item)
        if favour:
            self.h["tithe"] = max(0, self.h.get("tithe", 0) - 10)
            self.put("earn", favour=value)
            return "You hand it in, and somebody writes your name on a list."
        if self.h.get("buyer") == dict(month=self.day // 30, virtue=item["virtue"]):
            value *= 1.5
            self.h["buyer"]["virtue"] = None
        self.put("earn", gt=value)
        return "You hand it over and count what you get for it."

    def value(self, item):
        return self.worth(item["step"]) * (0.75, 1, 1.25, 1.5)[QUALITIES.index(item["quality"])]

    def market(self):
        """Once a month you know a buyer for one Virtue."""
        need(self.has("Market Bundle"), "You know nobody at the market.")
        if self.h.get("buyer", {}).get("month") != self.day // 30:
            self.h["buyer"] = dict(month=self.day // 30, virtue=VIRTUES[self.roll(12) % 12])
        self.out["buyer"] = self.h["buyer"]["virtue"]
        return "Somebody at the market tells you what they are looking for."

    def forage(self):
        need(self.has("Camp Gatherer") or self.has("Thousand-Mile Forager"), "You find enough for yourself and no more.")
        fed = 2 * self.pb + self.sheet.get("key", 0) if self.has("Camp Gatherer") else 1
        self.out.update(feeds=fed, full_pace=self.has("Thousand-Mile Forager"))
        return "You come back with your arms full, and everybody eats."

    def salvage(self, site, name, level, creature="Construct", damage=""):
        """Battlefield Recovery Method, ten minutes: one Lot of what fought or broke there, Rare at the most, once from each place."""
        need(self.has("Battlefield Recovery Method"), "You see scrap, and nothing in it that you could keep.")
        fields = self.h.setdefault("fields", [])
        need(site not in fields, "You have been through this field. The rest is scrap.")
        fields.append(site)
        self.out["minutes"] = 10
        s = beast(name, creature, level, damage=damage)
        self.gain(dict(s, step=min(3, s["step"])))
        return "You turn over what is left, and one thing in it is still good."

    def poultice(self, index):
        fits, why = self.test("poultice", self.lots[index])
        need(fits, why)
        self.spend(index)
        self.out.update(allies=self.pb, advantage=["Poison", "Disease", "travel Exhaustion"])
        return "You chew it, curse, and press it on whoever needs it."

    def pocket(self):
        """Secret-Realm Gatherer: one living plant out of each pocket world, at its full age."""
        s = self.living()
        need(self.has("Secret-Realm Gatherer") and s["pocket"], "This one would not live through the move.")
        need(s["kind"] == "plant", "This one would not live through the move.")
        worlds = self.h.setdefault("pockets", [])
        need(s["pocket"] not in worlds, "You have taken your one plant out of this world.")
        worlds.append(s["pocket"])
        self.cutting(s, s["years"])
        self.lose(s)
        return "You carry it out with all its years, and behind you the door is smaller."

    def doorstep(self, key):
        need(self.rank == 9, "Nobody would bring you that.")
        need(key in self.h.get("herbal", {}), "That square of your Herbal is empty.")
        need(self.once("doorstep", 365), "You have had your morning for this year.")
        self.gain(dict(self.h["herbal"][key], step=5), "Pure", own=False)
        return "In the morning it lies on your doorstep."

    def step_home(self):
        need(self.rank >= 8 and self.g, "You have no roots to go home by.")
        need(self.once("home", 30), "You have gone home by your roots this month.")
        self.out.update(region=self.g["region"], companions=self.pb)
        return "You touch a leaf you know, and step out among your own beds."

    def leaf(self):
        """Ripe, and Aware of It."""
        need(self.has("Ripe, and Aware of It") and leaf_left(self.h), "There is nothing on you to eat.")
        need(not self.h.get("leaf") or self.once("leaf", "long"), "You need a Long Rest before you can spare another.")
        eat_leaf(self.h)
        self.put("earn", hp_share=0.5, cp=4 * self.pb)
        return "You eat a leaf of yourself. It tastes of the well."

    def rest(self, kind="long", sun=True, beside=None, resist=None):
        """A rest is over. ``sun``: an hour of it since the last one. ``beside``: the site where you slept."""
        self.h["short"] = self.h.get("short", 0) + 1
        if kind == "short":
            return "You rest for an hour."
        self.h["long"] = self.h.get("long", 0) + 1
        for item in [i for i in self.lots if i.get("until") == "rest"]:
            true = {k: v for k, v in item.items() if k not in ("seems", "until")}
            item.clear()
            item.update(true)
            self.event("You count again. What you have is only its neighbour.", lot=item)
        for i in reversed(range(len(self.lots))):
            item = self.lots[i]
            if item["quality"] == "Bruised" and not kept(item, self.day):
                self.spend(i)
                self.event(f"The bruised {item['name']} has gone bad.")
        grief = self.h.get("grief", [])
        if beside in grief:
            self.h["grief"] = [site for site in grief if site != beside]
            self.event("You sit with it until it gets light. The weight is gone.", exhaustion=-grief.count(beside))
        if not sun and (self.h.get("leaf") or self.h.get("body")):
            self.put("harm", exhaustion=1)
        body = self.h.get("body") or {}
        if body.get("virtue") == "Feeds":
            self.out["temporary_hp"] = dict(amount=self.cl * (1 + (body["step"] >= 5)), allies=self.pb)
        if body.get("virtue") == "Turns" and resist:
            self.h["resist"] = resist
        self.out["removes_exhaustion"] = self.balance(self.region) > -6 and not self.h.get("grief")
        if self.balance(self.region) == 9:
            self.by_the_fire()
            return "In the night something has come and sat down by your fire."
        return "You sleep."

    def by_the_fire(self):
        step = 3 + (self.rank >= 5) + (self.rank >= 8)
        self.find("Somebody by the fire", self.region, site=f"{self.region}:fire:{self.day}", step=step, kind="plant")
        s = self.h["source"]
        s.update(at_hour=True, favoured=True, simple=False)
        self.account(-6)

    # What a Lot of yours would do --------------------------------------------------------------

    def test(self, place, item):
        """Whether a Lot fits a place, and what it would do there, in words. See ``offers``."""
        kind, _, bed = place.partition(":")
        return getattr(self, "for_" + kind)(seen(item), bed if bed == "body" else int(bed) if bed else None)

    def for_hour(self, item, _):
        s = self.here()
        takes = TABLE["hours"][s["hour"]].get("takes") if "hour" in s["known"] else None
        if not takes:
            return False, "Nothing you bring hurries its hour."
        if (feeds if takes == "feeds" else breaks)(item["phase"], s["phase"]):
            return True, "Its hour comes at once."
        return False, "It wants to be fed." if takes == "feeds" else "It wants to be hurt."

    def for_lie(self, item, _):
        s = self.here()
        if not self.has("Lie to It About the Time"):
            return False, "You have not learned to lie to it."
        if not feeds(item["phase"], s["phase"]):
            return False, "It does not feed it."
        if item["step"] < s["step"] - 1:
            return False, "It is too poor to be believed."
        return True, "It believes that its hour has come."

    def for_price(self, item, _):
        s = self.here()
        if not feeds(item["phase"], s["phase"]):
            return False, "It does not feed it."
        if item["step"] != s["step"] - 1:
            return False, f"It wants a {grade(s['step'] - 1)} one."
        return True, "It takes this and holds still."

    def for_feed(self, item, bed):
        s = self.plant(bed)
        if s.get("project"):
            if item["phase"] in TABLE["projects"].get(s["project"], {}).get("eats", ()):
                return True, "It keeps the fire for a year."
            return False, "It does not burn."
        if s.get("fed") == self.day // 30:
            return False, "It has been fed this month."
        years = self.fed_years(item, s)
        if years <= 0:
            return False, "It would take years away." if years else "It doesn't eat this."
        edge = self.edge(s, bed is not None)
        ripe = " It will ripen." if edge and s["years"] + years >= AGES[edge - 1] else ""
        return True, f"+{years:,} year{'s' * (years > 1)}.{ripe}"

    for_bed = for_feed

    def for_deepen(self, item, _):
        want = TABLE["depths"][self.g["depth"]]["bury"]
        if item["step"] != want["step"]:
            return False, f"The Ground wants {grade(want['step'])} Lots."
        if want["pure"] and item["quality"] not in ("Pure", "Perfect"):
            return False, "The Ground wants Pure ones."
        return True, f"The {item['phase']} Lot."

    def for_winter(self, item, _):
        if item["step"] < self.winter_step():
            return False, f"It wants {grade(self.winter_step())} or better."
        if item["phase"] not in self.scarce():
            return False, f"Your beds hold {item['phase']}. It wants what they lack."
        return True, "The Ground is quiet until next winter."

    def for_wages(self, item, _):
        return (True, "A year's wages.") if item["step"] >= 3 else (False, "It wants a Rare one.")

    def for_place(self, item, _):
        if item["name"] not in UNIQUE:
            return False, "That has no need of a bed."
        return True, UNIQUE[item["name"]]["effect"]

    def for_family(self, item, _):
        return True, "They go home content."

    def for_sell(self, item, _):
        if item["step"] == 6:
            return False, "Nobody has the money, and nobody would admit it."
        value = self.value(item)
        buyer = self.h.get("buyer") == dict(month=self.day // 30, virtue=item["virtue"])
        words = f"{value * 100:g} ST." if value < 1 else f"{value * (1.5 if buyer else 1):g} GT."
        return True, words + (" Your buyer pays half as much again." if buyer else "")

    def for_warm(self, item, _, step=1):
        if item.get("shifted"):
            return False, "It has been shifted once."
        if item["temper"] == 2 * step:
            return False, "It can't get any hotter." if step > 0 else "It can't get any colder."
        return True, f"It becomes {TEMPER[item['temper'] + step]}."

    def for_cool(self, item, _):
        return self.for_warm(item, _, -1)

    def for_poultice(self, item, _):
        if not self.has("First-Aid Poultice"):
            return False, "You do not know how."
        return (True, "A poultice for everybody near you.") if item["step"] == 1 else (False, "That would be a waste.")

    def for_seal(self, item, _):
        if kept(item, self.day):
            return False, "It is sealed."
        span = self.seal_days()
        return True, f"It keeps for {span} days." if span else "It keeps for good."

    def for_study(self, item, _):
        if square(item) in self.h.get("herbal", {}):
            return False, "You have that square."
        return True, "It fills a square of your Herbal."


TEMPER = {2: "Hot", 1: "Warm", 0: "Even", -1: "Cool", -2: "Cold"}


# What a fight sees of the record -----------------------------------------------------------------


def kept(item, day):
    return "sealed" in item and (item["sealed"] is None or item["sealed"] >= day)


def leaf_left(h):
    """A leaf of yourself to eat: always while you are a source, once a year when you no longer are."""
    return bool(h.get("leaf")) or h.get("ate") != h.get("day", 0) // 365


def eat_leaf(h):
    h["ate"] = h.get("day", 0) // 365


def sealed(record, quality):
    day = record.get("harvest", {}).get("day", 0)
    return [i for i, item in enumerate(record["lots"]) if item["quality"] == quality and kept(item, day)]


def stock(record, label):
    """How many of them the harvester has to spend in a fight."""
    h = record.get("harvest", {})
    if label == "Heirloom":
        return sum(growing(p) and bool(p.get("heirloom")) for p in h.get("ground", {}).get("beds", ()))
    if label == "Beast Promise":
        return len(h.get("promises", ()))
    if label == "Own Leaf":
        return int(leaf_left(h))
    return len(sealed(record, label.split()[0]))


def consume(record, slug):
    """What a fight has used up."""
    h = record["harvest"]
    if slug == "heirloom":
        beds = h["ground"]["beds"]
        beds[next(i for i, p in enumerate(beds) if growing(p) and p.get("heirloom"))] = None
    elif slug == "beast_promise":
        h["called"] = h["promises"].pop(0)
    elif slug == "own_leaf":
        eat_leaf(h)
    else:
        record["lots"].pop(sealed(record, slug.split("_")[0].title())[0])


def gain(record, won):
    """What a fight has brought in: a Lot of a creature, or a promise given again."""
    if won["item"] == "promise":
        record["harvest"].setdefault("promises", []).insert(0, record["harvest"]["called"])
        return
    kind = next((name for name in TABLE["creatures"] if name.split()[0].lower() in won["kinds"]), "Giant")
    source = beast(won["name"], kind, won["level"], won["movement"], resists=[value.title() for value in won["resists"]])
    Harvest(record, {"cl": won["cl"], "pb": won["pb"]}, None).gain(source, won["quality"], improve=0)


def into_fight(record, cl, pb):
    """{id: ability record} of what the trade has made of the harvester's own body, and of the kinds it has dressed."""
    h = record.get("harvest", {})
    about = {"activation": {"economy": "passive"}, "cost": [], "range": {"kind": "self"}, "duration": {"kind": "instant"}, "effects": []}
    own = dict(about, name="What You Have Dressed", field_rules={"dressed": [name.split()[0].lower() for name in h.get("dressed", ())]})
    found = {"item.harvest.own": own}
    if h.get("leaf"):
        own["effects"] = TABLE["rooted"]["ripened"]["effects"]
    if plant := h.get("body"):
        twice = 1 + (plant["step"] >= 5)

        def filled(row):
            """``*n``: a number of the table, doubled from Legendary Grade on; ``pb`` is the bearer's."""
            if isinstance(row, dict):
                return {key: filled(value) for key, value in row.items()}
            if isinstance(row, list):
                return [filled(value) for value in row]
            if row == "$resist":
                return h.get("resist", "")
            if isinstance(row, str) and row.startswith("*"):
                return twice * (pb if row == "*pb" else int(row[1:]))
            return row

        found["item.harvest.plant"] = {**about, "name": plant["name"], **filled(TABLE["rooted"][plant["virtue"]])}
        breaker = next(phase for phase in PHASES if breaks(phase, plant["phase"]))
        own["blocks"] = [{"block": "defense", "defenses": [{"kind": "taken_more", "amount": "pb", "damage_types": TABLE["rooted"]["deals"][breaker]}]}]
    return found


# The acts ----------------------------------------------------------------------------------------

# Acts of one piece of risky work: what they say is kept there, for the page to show.
LOGGED = {"read", "wait", "hide", "price", "pay", "night", "settle", "pull"}
BELOW = {"dig", "prop", "deeper", "follow", "decide"}


def act(name):
    method = getattr(Harvest, name)

    def run(record, sheet, dice, qi=0, foundation=False, **choice):
        work = Harvest(record, sheet, dice, qi, foundation)
        try:
            message = method(work, **choice)
        except No as no:
            return dict(work.out, message=str(no), done=False)
        at = None
        if name in LOGGED:
            bed = choice.get("bed")
            at = work.h.get("source") if bed is None else work.h.get("body") if bed == "body" else work.g["beds"][bed]
        elif name in BELOW:
            at = work.h["veins"][choice.get("name") or work.region]
        if at is not None:
            at["log"] = [*at.get("log", ()), message][-8:]
        return dict(work.out, message=message, done=True)

    run.__doc__ = method.__doc__
    return run


ACTS = {
    name: act(name)
    for name in (
        "find survey read hide wait price pay feed night settle pull stop scripture "
        "advance breakthrough rest claim deepen sow graft place lift lay collect wages fence title guard fold flow swap "
        "winter cross harvest collar recover climb restore seek dig prop deeper follow decide heart quicken bury leave "
        "order ask name_it rumour go settle_price truth use pear "
        "study ledger seal shift tag pack sell market forage salvage poultice pocket doorstep step_home leaf"
    ).split()
}


def offers(record, sheet, place):
    """What each Lot of the player would do in one place.

    ``place``: hour, lie, price, feed (the source before you), ``bed:2`` or ``bed:body`` (feed a bed), ``wages:2``,
    deepen, winter, place, family, sell, warm, cool, poultice, seal or study.
    """
    work = Harvest(record, sheet, None)
    return [dict(zip(("fits", "words"), work.test(place, item)), index=i) for i, item in enumerate(work.lots)]


# The page ----------------------------------------------------------------------------------------


TAKES_DAYS = {"claim", "wait", "seek", "dig", "prop", "deeper", "heart", "quicken", "ask", "truth"}


OLDER = "You will be a year older, for good."
ONCE = "There is only one in the world, and this uses it up."


def years_words(years):
    return "of this year" if years < 1 else f"{int(years):,} year{'s' * (int(years) > 1)} old"


class Page(Harvest):
    """What the harvester can see and do, worded and worked out, for the page to lay out."""

    def row(self, act, title, why=None, **more):
        """One thing to do: the act and its arguments, whether it can be done and, if not, why not."""
        if act in TAKES_DAYS and not why and self.ripening():
            why = "Something of yours is ripening."
        return dict(act=act, args=more.pop("args", {}), title=title, available=not why, why=why, **more)

    def view(self):
        rank, balance = self.rank, self.balance(self.region)
        ranks = TABLE["ranks"]
        now = next(b for b in TABLE["account"] if b["low"] <= balance <= b["high"])
        book = self.h.get("herbal", {})
        s = self.h.get("source")
        if s:
            self.renew(s)
        return dict(
            day=self.day,
            season=SEASONS[self.season % 4],
            region=self.region,
            rank=dict(number=rank, name=ranks[rank - 1]["name"] if rank else None, next=ranks[rank] if rank < 9 else None),
            account=dict(value=balance, low=-9, high=9, bands=TABLE["account"], now=now["name"], words=now["words"]),
            herbal=dict(count=len(book), next=next((n for n in (30, 75, 150, 300) if n > len(book)), None), squares=book, named=self.h.get("named", {})),
            source=s and self.source_page(s),
            ground=self.ground_page(),
            veins=[self.vein_page(name, v) for name, v in self.h.get("veins", {}).items()],
            order=self.order_page(),
            pear=self.h.get("pear"),
            cuttings=[dict(c, words=f"{grade(c['step'])}, {years_words(c['years'])}") for c in self.h.get("cuttings", ())],
            promises=self.h.get("promises", []),
            body=self.h.get("body"),
            leaf=self.h.get("leaf"),
            status=self.status_page(balance),
            acts=self.acts_page(balance),
        )

    def status_page(self, balance):
        """Finished lines about the harvester."""
        h, lines = self.h, []
        if h.get("leaf"):
            lines.append("You have ripened. You need an hour of sun each day and no food.")
        if h.get("body"):
            lines.append(f"A {h['body']['name']} grows in you. You need an hour of sun each day.")
        if h.get("grief"):
            lines.append("You carry somebody's grief. Spend a night beside the one it came from.")
        if h.get("cure"):
            lines.append(f"A plant in the open is taking your leaf over. {h['cure'] - self.day} days to go.")
        if h.get("tithe", 0) >= 10:
            lines.append("Your sect waits for its tithe: one Lot in ten.")
        for p in h.get("stolen", ()):
            lines.append(f"Your {p.get('title') or p['name']} is somewhere to the {p['direction']}.")
        held = [i["name"] for i in self.lots] + [b["name"] for b in (self.g or {}).get("beds", ()) if b]
        lines += [UNIQUE[n]["use"]["carried"] for n in held if "carried" in UNIQUE.get(n, {}).get("use", {})]
        return dict(lines=lines, sheltered=balance >= 6, companions=10 if balance >= 6 else 0, needs_food=not h.get("leaf"))

    # The source before you

    def source_page(self, s):
        known = s["known"]
        seen_facts = {k: dict(known=True, value=known[k]) if k in known else dict(known=False) for k in ("step", "phase", "temper", "virtue", "years", "nature", "hour", "guardian")}
        if s["dead"]:
            seen_facts = {k: dict(known=True, value=s[k]) for k in ("step", "phase", "temper")}
        sign = None if s["dead"] else NATURES[s["nature"]]["sign"]
        back = self.back(s) if s.get("done") else None
        return dict(
            name=s["name"], site=s["site"], facts=seen_facts, sign=sign, basket=s["basket"], panel=self.panel(s), acts=self.source_acts(s),
            gone=bool(s.get("done")), again=back and max(0, back - self.day), hidden=bool(s.get("hidden")), at_hour=bool(s.get("at_hour")),
        )  # fmt: skip

    def source_acts(self, s):
        if s["dead"] or s.get("done") or s.get("visitor") or s.get("nights"):
            return []
        dc = DC[s["step"]] if "step" in s["known"] else None
        greeted = self.balance(self.region) >= 3 and self.free("greeted", 1)
        rows = [
            self.row("read", "Read it", "You have read it today." if s.get("read_day") == self.day else None, price="Ten minutes", chance=100 if greeted else None)
        ]
        if s["pulls"]:
            return rows
        if not s["simple"]:
            hour = s["known"].get("hour")
            wait = "This is its hour." if s.get("at_hour") else None if hour else "You do not know which hour it likes."
            rows.append(self.row("wait", "Wait for its hour", wait, price=hour and f"{hour.capitalize()}: {TABLE['hours'][hour]['wait']}"))
            if hour and "takes" in TABLE["hours"][hour]:
                rows.append(self.row("wait", "Bring it what it wants", wait, lots="hour"))
            if self.has("Lie to It About the Time"):
                rows.append(self.row("wait", "Lie to it about the time", "This is its hour." if s.get("at_hour") else None, args=dict(lie=True), lots="lie"))
            if s["known"].get("nature") in ("Person", "Haggler"):
                rows.append(self.row("price", "Ask for its price"))
                for i, words in enumerate(self.priced(s) if "prices" in s else ()):
                    takes = TABLE["prices"][s["prices"][i] - 1]
                    more = dict(lots="price") if "lot" in takes else dict(gone=OLDER) if "life" in takes else {}
                    rows.append(self.row("pay", words, "You have paid." if s.get("paid") else None, args=dict(price=i), **more))
        if s["kind"] == "plant":
            chance = dict(chance=self.odds(dc)) if dc else {}
            rows.append(self.row("hide", "Hide it for a year", "You have hidden it." if s.get("hidden") else None, **chance))
            rows.append(self.row("feed", "Feed it", "It has been fed this month." if s.get("fed") == self.day // 30 else None, lots="feed"))
            rows.append(self.row("feed", "Give it a year of your life", args=dict(life=1), price="A year of your life for ten of its own", gone=OLDER))
            if s["pocket"] and self.has("Secret-Realm Gatherer"):
                done = s["pocket"] in self.h.get("pockets", ())
                rows.append(self.row("pocket", "Carry it out of this world alive", "You have taken your one plant out of this world." if done else None))
        if s["known"].get("step") == 6 and self.has("One Leaf, One World Harvest Scripture"):
            rows.append(self.row("scripture", "Take one leaf and no more"))
        if self.has("Field Ledger"):
            rows.append(self.row("ledger", "Write it into your ledger", "It is in your ledger." if s["site"] in self.h.get("ledger", ()) else None))
        return rows

    def believed(self, s):
        """The source as the player knows it: what they have not found out does not show in the odds."""
        nature = s["known"].get("nature")
        return dict(s, nature=nature or "Still", hand=s.get("hand") if nature else None)

    def panel(self, s, bed=None):
        """Work with a risk in it: what has happened, what each choice can win and lose, and what stopping gives."""
        args = {} if bed is None else dict(bed=bed)
        so_far = s.get("log", [])
        if s.get("done"):
            return None
        if self.may(s):
            what = TABLE["settled"]
            lots = {"give": dict(lots="family")}
            odds = dict(persuade=self.odds(DC[s["step"]], skill="charisma"))
            choices = [
                self.row("settle", what[c][0], args=dict(args, choice=c), chance=odds.get(c), **lots.get(c, {})) for c in self.may(s)
            ]
            return dict(title=TABLE["visitors"][str(s["visitor"])]["text"] if s.get("visitor") else "You owe the family one Lot.", so_far=so_far, choices=choices, stop=None)
        if s.get("nights"):
            who = s.get("forecast")
            coming = None if who is None else TABLE["visitors"].get(str(who), {}).get("text", TABLE["nobody"])
            left = {1: "One more night.", 2: "Two more nights.", 3: "Three nights."}[s["nights"]]
            old = grade(s["step"] - 1)
            watched = "You have watched it tonight." if s.get("seen") == self.day else None
            return dict(
                title=f"{left} At the last dawn it is {grade(s['step'])}.",
                so_far=so_far,
                coming=coming,
                choices=[
                    self.row("night", "Cover it", watched, args=dict(args, choice="cover"), chance=self.odds(DC[s["step"]]), dc=DC[s["step"]], win="Tonight's visitor walks past.", lose="They are here, and they saw you do it."),
                    self.row("night", "Meet them", watched, args=dict(args, choice="meet"), win="You see who it is.", lose="You see who it is."),
                ],
                stop=self.row("night", "Cut early", args=dict(args, choice="early"), gives=f"One Pure {old} Lot. The plant is spent."),
            )
        return self.taking_panel(s, so_far) if bed is None else None

    def taking_panel(self, s, so_far):
        told = s["dead"] or "step" in s["known"]
        nature = None if s["dead"] else s["known"].get("nature")
        answer = "" if s["dead"] or s["simple"] else NATURES[nature]["risk"] if nature else "It answers, and you do not know how."
        as_known = s if s["dead"] else self.believed(s)
        gift = s["kind"] == "beast" and not s["dead"]
        first = "Pure" if gift else "Normal"
        wins = dict(
            first=f"One {first} Lot. " + ("Perfect" if gift and self.cl >= 15 else "Pure") + " if you beat it by five.",
            cleaner="One Lot you hold goes up one Quality.",
            more=f"One more {first} Lot.",
            alive=f"A cutting with a {'quarter' if self.rank >= 3 else 'tenth'} of its years.",
            root="Two more Lots. The source is dead, and the land takes note.",
        )
        lose = "You hold nothing." if not s["pulls"] else "Nothing more." if self.has("Sovereign Clean Cut") else "The last Lot you took is Bruised."
        choices = []
        for aim, why in self.aims(s).items():
            hands = HANDS if aim == "first" and not s["dead"] and not s["simple"] and not s.get("paid") and "free_hand" not in s else (None,)
            for hand in hands:
                more = dict(win=wins[aim])
                if not told and hand:
                    more = dict(words=HANDS[hand])
                elif told:
                    terms = self.terms(as_known, aim, hand or s.get("hand"))
                    more.update(dc=terms["dc"], chance=100 if aim == "first" and (s.get("paid") or self.h.get("restored")) else self.odds(**terms))
                args = dict(aim=aim) | (dict(hand=hand) if hand else {})
                choices.append(self.row("pull", hand or AIMS[aim], why, args=args, lose=f"{lose} {answer}".strip(), **more, **(dict(gone="The source dies of it, and nothing grows here again.") if aim == "root" else {})))
        words = None if told else f"{'' if 'win' in choices[0] else wins['first'] + ' '}You haven't read it, so you can't know the odds."
        held = len(s["basket"])
        stop = held and self.row("stop", "Enough", gives=f"You keep what you hold: {held} Lot{'s' * (held > 1)}." + (" The land thinks better of you." if s["pulls"] == 1 and s["step"] >= 3 and not s["dead"] else ""))
        return dict(title=s["name"], words=words, so_far=so_far, choices=choices, methods=self.methods_page(s), stop=stop or None)

    def methods_page(self, s):
        """What can be added to a first pull."""
        if s["pulls"]:
            return []
        rows = [dict(arg=dict(method=key), title=skill, cp=cp) for key, (skill, cp) in self.METHODS.items() if self.has(skill)]
        if self.has("Source-Sparing Harvest"):
            rows.append(dict(arg=dict(spare=True), title="Source-Sparing Harvest", harder=5))
        if self.has("Herb-Gatherer's Foundation") and self.free("foundation", "short"):
            rows.append(dict(arg=dict(foundation=True), title="Herb-Gatherer's Foundation"))
        if "qi_cultivation" in self.paths:
            rows.append(dict(arg=dict(qi=self.pb), title="Qi-Scent Gathering", cp=self.pb))
        return rows

    # Your Ground

    def ground_page(self):
        g = self.g
        if not g:
            return dict(acts=[self.row("claim", "Call a piece of earth yours", self.only_dead() or (None if self.rank else "Bring in one Lot of each Phase first."))])
        d, depths = g["depth"], TABLE["depths"]
        below = depths[d] if d < 9 else None
        rates = {i: rate for i, _, rate in self.slots()}
        acts = [
            self.row("deepen", f"Deepen it: {below['name']}" if below else "Deepen it", self.cannot_deepen(), lots="deepen", price=below and f"One {'Pure ' * below['bury']['pure']}{grade(below['bury']['step'])} Lot of each Phase, and a season"),
            self.row("fold", "Unroll it here" if g.get("folded") else "Roll it up", None if g.get("folded") or (self.has("The Garden Folds") and d >= 3) else "You have not learned to fold it." if d >= 3 else "It is too shallow to roll up."),
        ]
        hungry = g.get("wants") or g["hunger"]
        if g.get("caught"):
            what = dict(basket="Keep their basket", release="Let them go", keep="Put them to work for a year")
            acts += [self.row("collar", title, args=dict(choice=c)) for c, title in what.items()]
        plants = [p for p in g["beds"] if growing(p)]
        wall = dict(watch=self.watch())
        if plants and not g["inside"] and not g.get("folded"):
            wall["chance"] = min(95, max(0, 5 * (13 + self.watch() - 2 * max(plants, key=lambda p: p["years"])["step"])))
        return dict(
            name=g["name"], region=g["region"], depth=d, depth_name=depths[d - 1]["name"], speed=self.speed(), slowed=self.slowed(),
            deepening=g.get("deepening") and g["deepening"] - self.day,
            beds=[self.bed_page(i, b, rates.get(i, 0)) for i, b in enumerate(g["beds"])],
            winter=dict(hungry=bool(hungry), wants=self.scarce(), grade=grade(self.winter_step()), words=self.hunger_words(hungry), act=self.row("winter", "Feed the Ground", None if hungry else "It is not hungry.", lots="winter")),
            guardian=g.get("guardian"), wall=wall, acts=acts,
            crosses=self.crosses_page(), borders=self.borders(),
        )  # fmt: skip

    def hunger_words(self, hungry):
        if not hungry:
            return "The Ground is content."
        phases = self.scarce()
        return f"It wants one {grade(self.winter_step())} Lot of {'any Phase' if len(phases) == len(PHASES) else ' or '.join(phases)}."

    def bed_page(self, i, b, rate):
        if not b:
            things = [dict(name=k, years=v["years"], available=self.g["depth"] >= v.get("depth", 1)) for k, v in TABLE["projects"].items()]
            acts = [self.row("sow", "Plant something", args=dict(bed=i), price="25 ST for a Common seed"), self.row("lay", "Lay something in it that needs time", args=dict(bed=i), things=things)]
            if any(l["name"] in UNIQUE for l in self.lots):
                acts.append(self.row("place", "Give it to something that exists once", args=dict(bed=i), lots="place"))
            return dict(bed=i, empty=True, acts=acts)
        page = dict(bed=i, empty=False, name=b.get("title") or b["name"], words=years_words(b.get("years", 0)), acts=[])
        at = dict(bed=i)
        if b.get("project"):
            wants = TABLE["projects"].get(b["project"], {})
            old = wants.get("years", 0)
            page.update(project=b["project"], part=min(1, b["years"] / old) if old else None, words=f"{int(b['years'])} of {old} years" if old else years_words(b["years"]), fuel=b.get("fuel", 0) if "eats" in wants else None)
            page["acts"].append(self.row("collect", "Take it out", None if b["years"] >= old else "It has not lain there for long enough.", args=at))
            if "eats" in wants:
                page["acts"].append(self.row("feed", "Keep the fire in", args=at, lots=f"bed:{i}"))
            return page
        page.update(facts={k: b[k] for k in ("step", "phase", "temper", "virtue") if k in b})
        if not growing(b):
            page["words"] = UNIQUE[b["name"]]["effect"] if b.get("unique") else "It gives one stone a year and feeds both its neighbours."
            if b.get("unique"):
                page["acts"].append(self.row("lift", "Take it out", args=at))
            return page
        _, fed, broken = neighbours(self.g["beds"], i)
        sees = self.has("Ten-Thousand-Year Ripeness") or self.has("Medicine Mountain Map")
        days = self.until_edge(b, rate)
        page.update(
            part=min(1, (b["years"] - AGES[b["step"] - 1]) / (AGES[b["step"]] - AGES[b["step"] - 1])) if b["step"] < len(AGES) else 1,
            grade=grade(b["step"]), fed=fed, broken=broken, nature=b.get("nature"), heirloom=bool(b.get("heirloom")), fence=bool(b.get("fence")),
            ripens=int(days) if sees and days < (float("inf") if self.has("Ten-Thousand-Year Ripeness") else 31) else None,
            border="Fed and broken: ordinary Speed, better Quality." if fed and broken else "Fed by a neighbour: double Speed." if fed else "Broken by a neighbour: half Speed, better Quality." if broken else None,
            panel=self.panel(b, i),
        )  # fmt: skip
        odds = dict(chance=self.odds(**self.picking(b)), dc=DC[b["step"]])
        page["acts"] += [
            self.row("feed", "Feed it", "It has been fed this month." if b.get("fed") == self.day // 30 else self.cannot_pick(b, True), args=at, lots=f"bed:{i}"),
            self.row("harvest", "Pick one Lot", self.cannot_pick(b), args=at, **odds),
            self.row("harvest", "Uproot it for three", self.cannot_pick(b, True), args=dict(at, uproot=True), gone="The plant is gone then, and its bed is empty.", **odds),
        ]
        if b.get("nature") == "Runner" and not b.get("fence"):
            page["acts"].append(self.row("fence", "Put a fence around it", args=at))
        if b.get("nature") == "Person":
            page["acts"].append(self.row("wages", "Pay its wages", "It has been paid." if b.get("paid") else None, args=at, lots=f"wages:{i}"))
            page["acts"].append(self.row("guard", "Ask it to keep watch", args=dict(at, name=b["name"])))
        if b.get("heirloom"):
            page["acts"].append(self.row("lift", "Lift it at its full age", self.cannot_pick(b, True), args=at))
        return page

    def borders(self):
        """Which bed feeds or breaks the one beside it."""
        beds, rows = self.g["beds"], []
        for i, j in {tuple(sorted((i, (i + 1) % len(beds)))) for i in range(len(beds))}:
            for a, b in ((i, j), (j, i)):
                one, other = beds[a], beds[b]
                if one and growing(other) and "phase" in one and a != b:
                    kind = "feeds" if one.get("feeds_both") or feeds(one["phase"], other["phase"]) else "breaks" if breaks(one["phase"], other["phase"]) else None
                    rows += [{"from": a, "to": b, "kind": kind}] if kind else []
        return rows

    def crosses_page(self):
        """Every pair of neighbours and what their child can be."""
        beds, rows = self.g["beds"], []
        pairs = {tuple(sorted((i, (i + 1) % len(beds)))) for i in range(len(beds))}
        for one, other in sorted(pairs):
            if one == other or not (growing(beds[one]) and growing(beds[other])):
                continue
            a, b = beds[one], beds[other]
            phases, virtues = self.between(a, b)
            temper = max(-2, min(2, a["temper"] + b["temper"]))
            children = [dict(phase=p, temper=temper, virtue=v) for p in phases for v in virtues or VIRTUES]
            for c in children:
                c["name"] = known = self.known_name(c)
                c["words"] = known or "Nobody has a name for this one."
            dc = DC[max(a, b, key=lambda p: p["years"])["step"]]
            rows.append(self.row("cross", f"{a['name']} and {b['name']}", self.cannot_cross(one, other), args=dict(beds=[one, other]), by_dice=not virtues, children=children, dc=dc, chance=self.odds(dc, disadvantage=self.variant == "Wild Herb-Seeker"), win="A child in an empty bed.", lose="Both lose a tenth of their years, and something else may come up."))
        return rows

    # Below, and far away

    def vein_page(self, name, v):
        at, step = dict(name=name), v["step"]
        dead = None if v["breath"] else "There is only gravel in the dead vein."
        page = dict(name=name, gallery=step, grade=grade(step), phase=v["phase"], virtue=v["virtue"], breath=v["breath"], recovers=v["breath"] >= 4, so_far=v.get("log", []))
        if v.get("asks") == "sounds":
            texts = [next(r["text"] for r in TABLE["underground"] if n <= r["to"]) for n in v["sounds"]]
            page["choices"] = [self.row("follow", text, args=dict(at, index=i)) for i, text in enumerate(texts)]
        elif v.get("asks"):
            take = "Take it and fight" if v["asks"] == "door" else "Stay"
            page["choices"] = [self.row("decide", take, args=dict(at, take=True)), self.row("decide", "Leave", args=dict(at, take=False))]
        else:
            less = v.get("prop", 0)
            last = step == 6
            page["choices"] = [
                self.row("dig", "Dig", dead, args=at, dc=DC[step], chance=self.odds(DC[step]), win=f"One {grade(step)} stone, and it loses Breath.", lose="A week of rubble."),
                self.row("prop", "Prop", dead or ("It is propped." if less else None), args=at, win="The next step down is safer."),
                self.row("deeper", "Go deeper", dead or ("There is nothing below this." if last else None), args=at, win=None if last else f"{grade(step + 1)} stones.", lose=None if last else "Water, bad air, the roof, or somebody who lives there.", chance=None if last else min(100, max(0, round(100 * (4 - step + less) / 12)))),
            ]
            if last:
                page["choices"].append(self.row("heart", "Take the Heart", dead, args=at, win="One Perfect Secret stone. The vein is dead."))
            if self.has("A Vein in the Third Bed"):
                page["choices"].append(self.row("quicken", "Take it Alive", dead or self.cannot_graft_vein(v), args=at, dc=DC[step] + 4, chance=self.odds(DC[step] + 4)))
        return page

    def order_page(self):
        if not self.h.get("orders"):
            return None
        o = self.h["orders"][-1]
        sure = {0: 0, 1: 33, 2: 67}.get(o["leads"], 100)
        enough = o["leads"] >= (3 if o["unique"] else 1)
        page = dict(name=o["name"], leads=o["leads"], place=UNIQUE[o["name"]]["place"] if o["unique"] else None, within=len(self.h["orders"]) - 1)
        if "prices" in o:
            first = TABLE["orders"][o["prices"][0] - 1]
            page["prices"] = [TABLE["orders"][n - 1]["text"] for n in o["prices"]]
            why = "You do not know the truth yet." if "lead" in first and not o.get("truth") and o["leads"] <= 3 else None
            page["choices"] = [self.row("settle_price", "Pay the first of them", why, **(dict(gone="They choose one of your plants, and you don't get it back.") if "plant" in first else {}))]
            if "or_life" in first:
                page["choices"].append(self.row("settle_price", "Pay with a year of your life", args=dict(life=True), gone=OLDER))
            if "lead" in first:
                page["choices"].append(self.row("truth", "Ask about their dead", price="A month", chance=self.odds(o["dc"]), dc=o["dc"]))
            return page
        if "first_price" in o:
            page["prices"] = [TABLE["orders"][o["first_price"] - 1]["text"]]
        page["choices"] = [
            self.row("ask", "Ask around", price="A month", dc=o["dc"], chance=self.odds(o["dc"])),
            self.row("ask", "Talk to people", price="A month", args=dict(persuasion=True), dc=o["dc"], chance=self.odds(o["dc"], skill="persuasion")),
            self.row("go", "Go and get it", None if enough else "You do not know where to go yet.", chance=sure, win="The real thing, and somebody it belongs to.", lose="A false one. The hunt begins again."),
        ]
        if self.has("Name-the-Harvest Mandate"):
            page["choices"].append(self.row("name_it", "Say its name", "You have named it in this hunt." if o.get("named") else None if self.free("mandate", "long") else "You need a Long Rest first."))
        return page

    def acts_page(self, balance):
        """What can be done wherever you are."""
        rows = [
            self.row("seek", "Look for a vein", self.only_dead(), price="A week of walking", dc=18, chance=self.odds(18)),
            self.row("pear", "One Pear, Two Ladders", price="One Lot as a stake, by custom"),
        ]
        if balance < 0:
            rows.append(self.row("bury", "Bury Spirit Stones", None if self.free("buried " + self.region, 30) else "The land has had its stones this month.", price="50 GT"))
        for name, r in TABLE["surveys"].items():
            if self.has(name):
                rows.append(self.row("survey", r["title"], None if self.free(name + self.region, r["every"]) else "You have found what there is for now.", args=dict(kind=name)))
        for skill, name, title, key, every in (
            ("Market Bundle", "market", "Ask at the market", None, 0),
            ("Heavenly Material Recognition", "rumour", "Listen for a rumour", "rumour", 365),
        ):
            if self.has(skill):
                rows.append(self.row(name, title, None if not key or self.free(key, every) else "You have heard your rumour for this year."))
        if self.rank >= 8 and self.g:
            rows.append(self.row("step_home", "Go home by your roots", None if self.free("home", 30) else "You have done that this month."))
        if self.rank == 9:
            rows.append(self.row("doorstep", "Say the name of a square", None if self.free("doorstep", 365) else "You have had your morning for this year."))
        if self.has("Camp Gatherer") or self.has("Thousand-Mile Forager"):
            rows.append(self.row("forage", "Look for food for everybody"))
        if self.has("Ripe, and Aware of It"):
            rows.append(self.row("leaf", "Eat a leaf of yourself", None if leaf_left(self.h) else "There is nothing on you to eat."))
        if self.variant == "Rooted Hand":
            rows.append(dict(self.row("graft", "Let a cutting grow in you", None if self.h.get("cuttings") else "You have no cutting."), cuttings=[*range(len(self.h.get("cuttings", ())))]))
        if self.h.get("leaf"):
            rows.append(dict(self.row("leave", "Plant one of your own Grade in the open"), cuttings=[i for i, c in enumerate(self.h.get("cuttings", ())) if c["step"] == self.h["leaf"]["step"]]))
        beds = [b for b in (self.g or {}).get("beds", ()) if b]
        for item in [*self.lots, *beds]:
            use = UNIQUE.get(item["name"], {}).get("use", {})
            if "title" in use:
                why = self.cannot_use(item["name"], item in beds)
                rows.append(self.row("use", use["title"], why, args=dict(name=item["name"]), win=UNIQUE[item["name"]]["effect"], **(dict(gone=ONCE) if use.get("spent") else {})))
        if self.has("What Was Taken Can Be Planted") and self.g:
            done = "It can be done once in a life." if self.h.get("restored") or "rite" in self.g else None
            rows.append(self.row("restore", "Bury the last of something", done or (None if self.g["depth"] >= 9 else "The Ground is not awake enough for this."), price="Ten years"))
        return rows


def view(record, sheet):
    """The whole trade as the page shows it. Changes nothing."""
    return Page(copy.deepcopy(record), sheet, None).view()
