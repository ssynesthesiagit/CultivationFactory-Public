"""The Way of the Harvest, first part: the character at work, reading a source and taking from it.

A source being worked lies in ``record["harvest"]["source"]``, all others in ``["sites"]``.
What a Taking brings stays in the source's own ``basket`` until the Taking is over and only
then goes into ``record["lots"]``, so nothing in the record ever refers to a place in that list.
Every act that takes days lets them pass in the harvester's calendar itself.
"""

import json
from bisect import bisect_right
from math import ceil
from pathlib import Path

from .lots import GRADES, PHASES, QUALITIES, VIRTUES, breaks, feeds

TABLE = json.loads((Path(__file__).parents[1] / "rules/harvest.json").read_text())
MATERIALS, UNIQUE, NATURES = TABLE["materials"], TABLE["unique"], TABLE["natures"]
DC = (0, 12, 15, 18, 22, 28, 34)
AGES = (0, 10, 100, 1000, 10000, 100000)
LEVELS = (1, 5, 10, 15, 21, 31)
HOURS = sorted(TABLE["hours"], key=lambda k: TABLE["hours"][k]["number"])
HANDS = {
    "Blade": "One stroke, clean, and no conversation.",
    "Snare": "Hold it first, then cut.",
    "Word": "Ask, flatter, bargain.",
    "Patience": "Sit beside it until it stops counting you.",
}
AIMS = {
    "first": "Take it",
    "cleaner": "Cleaner",
    "more": "More",
    "alive": "Alive",
    "root": "The Root",
}
DAMAGE = dict(Wood="Piercing", Fire="Fire", Earth="Bludgeoning", Metal="Slashing", Water="Cold")
FACTS = ("step", "phase", "temper", "virtue", "years", "nature")


class No(Exception):
    """You can't do that now, and the sentence says why."""


def need(possible, why):
    if not possible:
        raise No(why)


def grade(step):
    return GRADES[step - 1]


def lot(source, quality="Normal"):
    return {k: source[k] for k in ("name", "step", "phase", "temper", "virtue")} | {"quality": quality}


def better(quality, cl, steps=1):
    return QUALITIES[min(3 if cl >= 15 else 2, QUALITIES.index(quality) + steps)]


def seen(item):
    """A Lot as its owner knows it. A false one looks like what it was taken for."""
    return item | item.get("seems", {})


def square(source):
    return f"{source['phase']} {source['temper']} {source['virtue']}"


def beast(name, creature, level, movement="", damage="", resists=()):
    """What a creature's own nature says about what it gives."""
    row = TABLE["creatures"][creature]
    phase = row["phase"]
    if creature == "Beast":
        phase = {"fly": "Metal", "swim": "Water", "burrow": "Earth"}.get(movement, "Wood")
    elif phase == "see below":
        phase = dict(Fire="Fire", Cold="Water", Lightning="Metal", Thunder="Metal", Acid="Wood", Poison="Wood").get(
            damage, "Earth"
        )
    return dict(
        name=name,
        kind="beast",
        phase=phase,
        step=bisect_right(LEVELS, level),
        temper=2 if "Fire" in resists else -2 if "Cold" in resists else 0,
        virtue=row["virtue"],
        parts=row["parts"],
        gift=row["gift"],
    )


NAMED = {square(v): k for k, v in MATERIALS.items()}


def sheet_values(sheet):
    """The table passes a Factory sheet. A journey may supply the already chosen modifiers."""
    if "identity" not in sheet:
        return sheet
    from ..table_advance import known
    from ..typed_numbers import authority_mechanics

    have, book = known(sheet), authority_mechanics()
    ids = have["talents"] | set(sheet["aspects_and_talents"].get("cultivation_insight_record_ids", ()))
    names = [book[part]["name"] for key in ids if key in book for part in book[key].get("split_into", [key])]
    stats = sheet["ability_scores_and_statistics"]
    mods = {a["ability"]: a["modifier"] for a in stats["abilities"]}
    paths = {p.rsplit(".", 1)[-1] for p in have["paths"]}
    keys = ["WIS", "INT"] + ["CON"] * ("chakra" in paths)
    keys += [sheet["identity"]["key_ability"]] * bool("body_refining" in paths or "Body of Thorns and Spores" in names)
    return {
        **sheet,
        "cl": have["cl"],
        "pb": have["pb"],
        "talents": names,
        "paths": paths,
        "variant": next((n for n in names if n.endswith(" Scripture") and not n.startswith("One Leaf")), None),
        "key": max(mods[k] for k in keys),
        "charisma": mods["CHA"],
        "persuasion": sheet.get("persuasion", mods["CHA"]),
        "constitution": mods["CON"],
        "strength": mods["STR"],
        "dexterity": mods["DEX"],
    }


class Taking:
    def __init__(self, record, sheet, dice, qi=0, foundation=False):
        sheet = sheet_values(sheet)
        self.record, self.h, self.lots = record, record.setdefault("harvest", {}), record["lots"]
        self.sheet, self.dice, self.cl, self.pb = sheet, dice, sheet["cl"], sheet["pb"]
        self.skills = {
            part
            for name in [*sheet.get("talents", ()), *sheet.get("insights", ())]
            for part in name.replace("’", "'").split(" & ")
        }
        self.paths = sheet.get("paths", ())
        self.variant = (sheet.get("variant") or "").removesuffix(" Scripture")
        if self.variant in TABLE["scriptures"]:
            first, level, later = TABLE["scriptures"][self.variant]
            self.skills |= {first, later} if self.cl >= level else {first}
        if "Beast-Core Butcher" in self.skills:
            self.skills.add("Beast-Core Dressing")
        self.out = {"rolls": [], "gained": [], "spent": []}
        # What the player adds to the next Gathering Check.
        self.boost = qi, foundation

    def has(self, skill):
        return skill in self.skills

    @property
    def day(self):
        return self.h.get("day", 0)

    @property
    def season(self):
        return self.day // 365 * 4 + min(3, self.day % 365 // 91)

    @property
    def rank(self):
        return self.h.get("rank", 0)

    @property
    def region(self):
        return self.h.get("region", "home")

    @property
    def g(self):
        return self.h.get("ground")

    # Dice, checks and what they cost -----------------------------------------------------------

    def roll(self, sides, n=1):
        values = self.dice(n, sides)
        self.out["rolls"].append({"sides": sides, "dice": values})
        return sum(values)

    def pick(self, seq):
        return list(seq)[self.roll(len(seq)) - 1]

    def put(self, where, **amounts):
        """Into the receipt: what to ``pay``, what you ``earn``, what ``harm`` comes of it."""
        side = self.out.setdefault(where, {})
        for key, n in amounts.items():
            side[key] = side.get(key, 0) + n if isinstance(n, (int, float)) else n

    def event(self, text, **facts):
        self.out.setdefault("events", []).append(dict(facts, day=self.day, text=text))

    def span(self, every):
        """A number that changes when a day, month or year (in days) turns or a rest ends."""
        return self.h.get(every, 0) if isinstance(every, str) else self.day // every

    def free(self, key, every):
        return self.h.get("used", {}).get(key) != self.span(every)

    def once(self, key, every):
        fresh = self.free(key, every)
        self.h.setdefault("used", {})[key] = self.span(every)
        return fresh

    def gathering(self):
        return self.sheet.get("gathering", self.pb + self.sheet.get("key", 0)) + bisect_right(
            (30, 75, 150), len(self.h.get("herbal", {}))
        )

    def check(self, dc, bonus=0, skill="gathering", advantage=False, disadvantage=False):
        if skill == "gathering":
            bonus += self.gathering()
            (qi, foundation), self.boost = self.boost, (0, False)
            if qi and "qi_cultivation" in self.paths:
                bonus += min(qi, self.pb)
                self.put("pay", cp=min(qi, self.pb))
            if foundation and self.has("Herb-Gatherer's Foundation") and self.once("foundation", "short"):
                bonus += self.roll(6 if self.cl >= 10 else 4)
        else:
            bonus += self.sheet.get(skill, 0)
        die = self.roll(20)
        if advantage != disadvantage:
            die = (max if advantage else min)(die, self.roll(20))
        self.out.update(dc=dc, die=die, total=die + bonus)
        return die + bonus - dc

    def odds(self, dc, bonus=0, skill="gathering", advantage=False, disadvantage=False):
        """The chance of that check in percent, for the page."""
        bonus += self.gathering() if skill == "gathering" else self.sheet.get(skill, 0)
        p = min(20, max(0, 21 + bonus - dc)) / 20
        if advantage != disadvantage:
            p = 1 - (1 - p) ** 2 if advantage else p * p
        return round(100 * p)

    # Rank, account, Lots -----------------------------------------------------------------------

    def promote(self, deed):
        if self.rank + 1 == deed:
            self.h["rank"] = self.out["rank"] = deed

    def balance(self, region):
        value = self.h.get("accounts", {}).get(region, 3 if self.rank >= 7 or self.h.get("restored") else 0)
        return min(0, value) if self.variant == "Other People's Orchards" else value

    def account(self, change, region=None):
        region = region or self.region
        amount = max(3 if self.h.get("restored") else -9, min(9, self.balance(region) + change))
        if self.variant == "Other People's Orchards":
            amount = min(0, amount)
        if amount == 9:
            self.promote(7)
        if amount == -9:
            amount = 0
            if not self.h.get("leaf"):
                self.ripen()
        self.h.setdefault("accounts", {})[region] = self.out["account"] = amount

    def ripen(self, facts=None):
        step = bisect_right(LEVELS, self.cl)
        self.h["leaf"] = lot(facts or self.random_lot("A leaf of yourself", step)) | {"step": step}
        self.out["collected"] = True
        self.event("You wake with a leaf under a fingernail. It does not come off.")

    def random_lot(self, name, step):
        item = dict(
            step=step,
            phase=self.pick(PHASES),
            temper=3 - self.roll(5),
            virtue=VIRTUES[self.roll(12) % 12],
            quality="Normal",
        )
        known = NAMED.get(square(item))
        return item | {"name": name or (known if known and MATERIALS[known]["step"] == step else "Nameless herb")}

    def spend(self, index):
        """A Lot leaves the basket. Only now does its owner learn what a false one was."""
        item = self.lots.pop(index)
        item.pop("until", None)
        if item.pop("seems", None):
            self.event(f"The {item['name']} was not what you took it for.", lot=item)
        self.out["spent"].append(item)
        return item

    def spend_all(self, indices):
        for i in sorted(indices, reverse=True):
            self.spend(i)

    def enter(self, item, studied=False):
        """The Herbal: one square for each Phase, Temper and Virtue."""
        book, key = self.h.setdefault("herbal", {}), square(item)
        if key in book:
            return
        book[key] = lot(item, item["quality"])
        self.out.setdefault("squares", []).append(key)
        if len(book) == 150:
            self.event("A sect of your choice opens its library to you.", library=True)
        if len(book) == 300:
            left = [k for k in UNIQUE if self.sheet.get("unique", {}).get(k, "there") == "there"]
            self.event("On the inside of the cover there is one more square.", unique=left[0], place=UNIQUE[left[0]]["place"])
        if studied:
            return
        if len({v["phase"] for v in book.values()}) == 5:
            self.promote(1)
        if key not in NAMED and key not in self.sheet.get("strains", {}):
            self.h.setdefault("named", {})[key] = self.out["named"] = item["name"]
            self.promote(5)
        if item["step"] >= 3:
            self.merit(50 * item["step"])

    def merit(self, ap):
        """Once a season. In a year that would bring far more than that year's pills, once."""
        earned = self.h.get("herbal_ap", {})
        paid = earned.get("amount", 0) if earned.get("year") == self.day // 365 else 0
        if earned.get("season") == self.season or (paid and paid + ap > self.sheet.get("annual_pill_ap", 0) * 1.25):
            return
        self.h["herbal_ap"] = dict(year=self.day // 365, season=self.season, amount=paid + ap)
        self.put("earn", ap=ap)

    def gain(self, source, quality="Normal", improve=0, own=True, basket=None):
        item = lot(source, better(quality, self.cl, improve))
        (self.lots if basket is None else basket).append(item)
        self.out["gained"].append(item)
        if own:
            self.enter(item)
            if item["step"] >= 3 and self.variant == "Sect Tithe":
                self.h["tithe"] = self.h.get("tithe", 0) + 1
        return item

    # Sources -----------------------------------------------------------------------------------

    def find(
        self,
        name,
        region="home",
        site=None,
        step=None,
        kind="plant",
        years=None,
        guardian=None,
        creature=None,
        level=None,
        dead=False,
        hunted=False,
        movement="",
        damage="",
        resists=(),
        read_on_death=False,
        ripeness="Ripe",
        pocket=None,
        **facts,
    ):
        here = self.h.get("source")
        site = site or f"{region}:{name}"
        need(dead or creature == "Humanoid" or not self.only_dead(), self.only_dead())
        need(
            not (dead and self.variant == "Mortal Agrarian" and (step or bisect_right(LEVELS, level)) > 1),
            "You leave the cores of monsters to others.",
        )
        need(not here or here["site"] != site, "You are standing in front of it.")
        self.h["region"] = region
        if creature == "Humanoid":
            self.account(-18)
            return "You have taken from a person, and the land saw it."
        sites = self.h.setdefault("sites", {})
        if here:
            self.walk_away(here)
            sites[here["site"]] = here
        if site in sites:
            self.h["source"] = s = sites.pop(site)
            self.renew(s)
            return f"You are back at the {s['name']}."
        s = dict(
            kind=kind, creature=creature, level=level, dead=dead, read_on_death=read_on_death, guardian=guardian,
            ripeness=ripeness, pocket=pocket, site=site, region=region, pulls=0, basket=[], known={},
        )  # fmt: skip
        if name in MATERIALS:
            s |= MATERIALS[name] | {"name": name} | ({"step": step} if step else {})
        elif creature:
            s |= beast(name, creature, level, movement, damage, resists)
        else:
            s |= self.random_lot(name, step)
        s |= facts
        if dead:
            s["simple"] = False
            if hunted:
                self.account(-s["step"])
        else:
            self.alive(s, years)
        self.h["source"] = s
        return f"You stand before the {name}."

    def only_dead(self):
        return "You only dress what is already dead." if self.variant == "Beast-Carver" else None

    def alive(self, s, years=None):
        """What a living source has: a will, an Hour, a guardian and years."""
        if "nature" not in s:
            s["nature"], s["hour"] = self.pick(NATURES), self.pick(HOURS)
        if years is None:
            low = AGES[s["step"] - 1]
            years = low
            if s["kind"] == "plant" and s["step"] < 6:
                years += (AGES[s["step"]] - low) * self.roll(100) // 100
        s["years"] = years
        if s["kind"] == "plant":
            s["step"] = bisect_right(AGES, years)
        printed = s["name"] in MATERIALS
        s["simple"] = s["step"] == 1 or (
            s["step"] == 2 and (s["nature"] == "Still" if printed else self.roll(6) > 2)
        )
        if s["guardian"] is None:
            s["guardian"] = self.roll(6)
        if s["kind"] == "weather" and self.has("Even the Weather Has a Stem"):
            s["at_hour"] = True
        if printed:
            self.learn(s, "phase", "temper", "virtue", "nature", "hour")
        if s["kind"] == "plant" and self.has("Common Herbcraft"):
            self.learn(s, "phase", "temper")
        if s["step"] <= 2 and self.has("Spirit-Herb Appraisal"):
            self.learn(s, "step", "phase", "temper", "virtue", "years")

    def learn(self, s, *facts):
        s["known"].update({k: s[k] for k in facts})

    def here(self):
        s = self.h.get("source")
        need(s, "You have not found anything to take yet.")
        self.renew(s)
        return s

    def back(self, s):
        """The day on which a source that was taken can be taken again."""
        if s.get("destroyed") or s["dead"]:
            return None
        twice = s["kind"] == "beast" and self.has("Given, Not Taken")
        return s.get("returns") or s["taken"] + (91 if s.get("spared") else 183 if twice else 365)

    def renew(self, s):
        if s.get("done") and (self.back(s) or float("inf")) <= self.day:
            for key in ("log", "done", "ripe", "paid", "lied", "prices", "returns", "spared", "hour_due", "at_hour"):
                s.pop(key, None)
            s.update(pulls=0, at_hour=s["kind"] == "weather" and self.has("Even the Weather Has a Stem"))

    def living(self):
        s = self.here()
        need(not s["dead"], "You can start on the carcass at once.")
        need(not s.get("done"), "You find nothing left to take.")
        return s

    def calm(self, s):
        need(not s.get("visitor"), "You still have a visitor to deal with.")
        need(not s.get("nights"), "You see it is still ripening.")

    def walk_away(self, s):
        if s["pulls"] and not s.get("done"):
            self.finish(s, True)
        if not (s.get("ripe") or s["kind"] == "weather"):
            s.pop("at_hour", None)
            s.pop("hour_due", None)

    def survey(self, kind):
        row = TABLE["surveys"][kind]
        need(self.has(kind), "You have not learned to survey like that.")
        need(self.free(kind + self.region, row["every"]), "You have found what there is to find here for now.")
        self.once(kind + self.region, row["every"])
        low, high = row["steps"]
        names = [k for k, v in MATERIALS.items() if low <= v["step"] <= high]
        found = []
        for _ in range(self.roll(*reversed(row["dice"])) if "dice" in row else 1):
            name = self.pick(names)
            s = dict(MATERIALS[name], name=name, site=f"{self.region}:{name}:{self.day}", region=self.region, guardian=None)
            s |= dict(creature=None, level=None, dead=False, ripeness="Ripe", pocket=None, pulls=0, basket=[], known={})
            self.alive(s)
            self.learn(s, *row.get("known", ()))
            self.h.setdefault("sites", {})[s["site"]] = s
            found.append(dict(name=name, site=s["site"], direction=self.pick(TABLE["compass"]), known=s["known"]))
        self.out.update(found=found, hours=row.get("hours", 0), minutes=row.get("minutes", 0))
        return "You know where to go now."

    def read(self):
        s = self.living()
        need(s.get("read_day") != self.day, "You have read it today. It has nothing to add.")
        s["read_day"] = self.day
        self.out["minutes"] = 10
        catalogue = self.has("Ten-Thousand Herb Catalogue") and s["step"] <= 3
        how = dict(advantage=catalogue or (self.has("Common Herbcraft") and s["step"] == 1))
        dc = DC[s["step"]] - 4
        greeted = self.balance(self.region) >= 3 and self.once("greeted", 1)
        margin = 5 if greeted else self.check(dc, **how)
        if margin < 0 and catalogue and self.once("identify", "long"):
            margin = self.check(dc, **how)
        if margin <= -5:
            s["known"]["nature"] = self.pick(NATURES)
            self.out["secret"] = "The Nature is a mistake, and the player believes it."
            return f"You look it over and are sure of it. This one is a {s['known']['nature']}."
        if margin < 0:
            return NATURES[s["nature"]]["sign"]
        late = [
            k
            for k, seen in (
                ("hour", margin >= 5 or self.rank >= 2),
                ("guardian", margin >= 5 or "spirit_awakening" in self.paths),
            )
            if not seen
        ]
        self.learn(s, *FACTS, *({"hour", "guardian"} - set(late)))
        if late and self.variant == "Wild Herb-Seeker":
            self.learn(s, late[0])
        if self.has("Heavenly Material Recognition") and "price" in NATURES[s["nature"]].get("does", {}):
            self.quote(s)
        self.out["learned"] = s["known"]
        return "You read it from the root to the last leaf."

    # Its Hour ----------------------------------------------------------------------------------

    def wait(self, index=None, lie=False):
        s = self.living()
        self.calm(s)
        need(not s["simple"], "It has no will. You can take it in one clean cut.")
        need(not s.get("at_hour"), "This is its hour.")
        if index is not None:
            fits, why = self.test("lie" if lie else "hour", self.lots[index])
            need(fits, why)
            self.spend(index)
            s.update(at_hour=True, lied=lie)
            if lie:
                self.out["minutes"] = 10
                return "You burn it upwind, and it believes that its hour has come."
            return "It takes what you brought, and you see it loosen."
        need("hour" in s["known"], "You do not know which hour it likes.")
        need(not self.ripening(), "Something of yours is ripening. It will not wait for this.")
        quick = self.has("Sit Down Beside It")
        if "hour_due" not in s:
            row = TABLE["hours"][s["hour"]]
            if "winter" in row:
                days = (273 - self.day % 365) % 365
            else:
                days = row["days"] if "days" in row else self.roll(row["dice"][1], row["dice"][0]) * row.get("times", 1)
            s.update(hour_due=self.day + (ceil(days / 2) if quick else days), week=self.day + 7)
            if quick:
                self.learn(s, "nature")
        begun = self.day
        while self.day < s["hour_due"]:
            self.spend_days(min(s["hour_due"], s["week"]) - self.day)
            self.out["days"] = self.day - begun
            if self.ripening():
                return "You came for its hour, and something of yours has begun to ripen."
            if self.day >= s["week"]:
                s["week"] += 7
                text = self.arrive(s, watching=quick)
                if s.get("visitor"):
                    return text
        s["at_hour"] = True
        return "You have waited it out. Now is its hour."

    def visitor(self, s, waxed=False):
        less = 2 if waxed and self.has("Spirit-Sealing Wax") else int(self.has("Forager's Quiet Step"))
        return self.roll(6) + s["step"] - less

    def arrive(self, s, watching=False, waxed=False):
        number = s.pop("forecast", None) or self.visitor(s, waxed)
        row = TABLE["visitors"].get(str(number))
        if not row or (watching and row.get("beast")):
            return TABLE["nobody"]
        s["visitor"] = number
        return row["text"]

    def quote(self, s):
        if "prices" not in s:
            more = (self.rank >= 6) + self.has("Living Ingredient Negotiation")
            s["prices"] = [self.roll(6) for _ in range(1 + more)]
        self.out["prices"] = self.priced(s)

    def priced(self, s):
        times = s.get("multiplier", 1)
        return [TABLE["prices"][n - 1]["text"] + (f" {times} times over." if times > 1 else "") for n in s["prices"]]

    def price(self):
        s = self.living()
        need(s["nature"] in ("Person", "Haggler"), "You offer to pay and get no answer.")
        need(not s["pulls"], "You have already put a hand on it.")
        self.quote(s)
        return "It names its price. You can pay or walk away."

    def pay(self, price=0, indices=(), done=False):
        """``done`` once the enemy it asked for is dead."""
        s = self.living()
        self.calm(s)
        need("prices" in s, "You have not asked what it wants.")
        row, times = TABLE["prices"][s["prices"][price] - 1], s.get("multiplier", 1)
        if "lot" in row:
            need(len(set(indices)) == times, "It wants more of them than that." if indices else "It wants a Lot.")
            for i in indices:
                fits, why = self.test("price", self.lots[i])
                need(fits, why)
            self.spend_all(indices)
        elif "half_price" in row:
            self.put("pay", gt=self.worth(s["step"]) / 2 * times)
        elif "blood" in row:
            bled = [b for b in self.h.get("bled", ()) if b["until"] > self.day]
            self.h["bled"] = [*bled, dict(share=min(0.75, row["blood"] * times), until=self.day + 7)]
        elif "days" in row:
            self.spend_days(row["days"] * times)
        elif "life" in row:
            self.put("pay", life=times)
        elif not done:
            self.out["encounter"] = dict(level=LEVELS[s["step"] - 1], count=times, enemy_of=s["name"])
            return "It tells you who has to be gone before it opens its hand."
        s["paid"] = True
        return "You pay, and it holds still for you."

    def worth(self, step):
        """A Secret thing has no price of its own. Where a rule needs one, it is ten Legendary ones."""
        return TABLE["values"][step - 1] if step < 6 else 10 * TABLE["values"][4]

    def hide(self):
        s = self.living()
        self.calm(s)
        need(s["kind"] == "plant", "You can only hide what stays where it is.")
        need(not s.get("hidden"), "You have hidden it already.")
        if s["site"] not in self.h.get("ledger", []) and self.check(DC[s["step"]]) < 0:
            return self.arrive(s)
        s["hidden"] = True
        return "You hide it well enough for this year."

    # Years -------------------------------------------------------------------------------------

    def plant(self, bed):
        if bed is None:
            s = self.here()
            need(s["kind"] == "plant" and not s["dead"], "It does not grow by being fed.")
            return s
        s = self.h.get("body") if bed == "body" else self.g["beds"][bed]
        need(s, "There is nothing in this bed.")
        return s

    def feed(self, index=None, life=0, bed=None):
        s = self.plant(bed)
        if "project" in s:
            fits, why = self.test(f"bed:{bed}", self.lots[index])
            need(fits, why)
            self.spend(index)
            s["fuel"] = s.get("fuel", 0) + 1
            return "You bank the fire for another year."
        self.calm(s)
        if life:
            used = self.h.get("life", {})
            total = life + (used.get("years", 0) if used.get("season") == self.season else 0)
            need(total <= 10, "Ten years is the most you can give in a season.")
            self.h["life"] = dict(season=self.season, years=total)
            self.put("pay", life=life)
            years = life * 10
        else:
            need(s.get("fed") != self.day // 30, "It has been fed this month.")
            need(self.fed_years(seen(self.lots[index]), s), "It doesn't eat this.")
            years = self.fed_years(self.spend(index), s)
            s["fed"] = self.day // 30
        self.grow(s, years, bed is not None)
        self.out.update(years=s["years"], step=s["step"])
        if years < 0:
            return "You watch the years run out of it."
        return "You feel the whole country lift its head. It is ripening." if s.get("nights") else "You see new growth."

    def fed_years(self, item, s):
        sign = -1 if breaks(item["phase"], s["phase"]) else int(item["phase"] == s["phase"] or feeds(item["phase"], s["phase"]))
        return sign * TABLE["fed_years"][item["step"] - 1]

    def grow(self, s, years, bed=False):
        """Years go by for a plant. At the edge of a new Grade it stops to ripen."""
        if s.get("fixed"):
            return
        limit = TABLE["depths"][self.g["depth"] - 1]["oldest"] if bed and self.g else 6
        old, felt = s["step"], 4 if bed else 3
        s["years"] = max(0, s["years"] + years)
        step = min(limit, bisect_right(AGES, s["years"]))
        edge = max(old + 1, felt)
        if step >= edge:
            step, s["years"] = edge, AGES[edge - 1]
            if bed and edge == 4 and not s.get("nature"):
                s["nature"] = self.pick(NATURES)
                self.event(f"The {s['name']} has woken up. It is a {s['nature']}.")
            if bed and (self.g or {}).get("folded"):
                s["ripe"] = True
            else:
                s["nights"] = 1 if edge == 3 else 3
                self.event(f"The {s['name']} begins to ripen.", miles=(1, 10, 100, "everywhere")[edge - 3])
                self.foresee(s)
        elif step == limit and bed:
            s["years"] = min(s["years"], AGES[limit - 1])
        s["step"] = step

    def foresee(self, s):
        if self.rank >= 4:
            s["forecast"] = self.visitor(s, waxed=True)

    def night(self, choice, bed=None):
        s = self.plant(bed)
        need(not s.get("visitor"), "You still have a visitor to deal with.")
        need(s.get("nights"), "There is nothing to watch tonight.")
        if choice == "early":
            self.gain(dict(s, step=s["step"] - 1), "Pure")
            self.lose(s, bed)
            return "You cut before it is ready. What you hold is good, and it is not what it would have been."
        need(s.get("seen") != self.day, "You have watched it tonight.")
        s["nights"] -= 1
        s["seen"] = self.day
        if not s["nights"]:
            s.update(ripe=True, at_hour=True)
        if choice == "cover" and self.check(DC[s["step"]]) >= 0:
            s.pop("forecast", None)
            text = "You cover it, and somebody walks past in the dark."
        else:
            text = self.arrive(s, waxed=True)
        if s["nights"]:
            self.foresee(s)
        if not any(p.get("nights") and p.get("seen") != self.day for p in self.ripening()):
            self.out["days"] = self.pass_days(1)
        return text

    def lose(self, s, bed=None):
        """Gone: cut, sold, stolen or eaten."""
        if bed is None:
            s.update(done=True, destroyed=True, taken=self.day)
        elif bed == "body":
            del self.h["body"]
        else:
            self.g["beds"][bed] = None

    def may(self, s):
        if s.get("fight"):
            return ["won", "lost"]
        if s.get("visitor"):
            return TABLE["visitors"][str(s["visitor"])]["may"]
        return ["give"] if s.get("owed") else []

    def settle(self, choice, index=None, bed=None):
        s = self.h["source"] if bed is None else self.plant(bed)
        need(choice in self.may(s), "That is not on offer.")
        row = TABLE["visitors"][str(s["visitor"])] if s.get("visitor") else {}
        text = TABLE["settled"][choice][1]
        if choice in ("fight", "contest"):
            s["fight"] = True
            if choice == "fight":
                foe = row["fight"]
                level = LEVELS[max(0, min(5, s["step"] - 1 + foe.get("grade", 0)))] + foe.get("add", 0)
                self.out["encounter"] = dict(level=level, count=foe.get("count", 1), beast=row.get("beast", False))
            return text
        if choice == "persuade" and self.check(DC[s["step"]], skill="charisma") < 0:
            s["visitor"] = 9
            return "They come to an agreement with each other, and it was your idea. They offer you half its price."
        if choice == "give":
            self.spend(index)
            s.pop("owed", None)
        elif choice == "promise":
            s["owed"] = True
        elif choice == "refuse":
            self.account(-2)
        elif choice == "accept":
            if "half_price" in row:
                self.put("earn", gt=self.worth(s["step"]) / 2)
            else:
                self.gain(self.random_lot(None, s["step"]), own=False)
        s.pop("visitor", None)
        s.pop("fight", None)
        if choice in ("accept", "leave", "lost"):
            self.lose(s, bed)
        return text

    # The pulls ---------------------------------------------------------------------------------

    def aims(self, s):
        """What can be reached for now, and why not."""
        if not s["pulls"]:
            return {"first": None}
        dead = "The dead have no more of that." if s["dead"] else None
        root = dead or ("It is a beast. It has no root." if s["kind"] == "beast" else None)
        if self.variant == "Root-Respecting":
            root = root or "Your Scripture does not let you."
        return {"cleaner": None, "more": None, "alive": dead, "root": root}

    def terms(self, s, aim="first", hand=None, method=None, spare=False, rush=False, thanks=False):
        """The DC, bonus, Advantage and Disadvantage of one pull."""
        first = aim == "first"
        before = s["pulls"] - (aim == "alive" and self.has("Root-Left-Alive Method"))
        dc = DC[s["step"]] + s.get("penalty", 0) + 2 * (s["ripeness"] == "Overripe") + 5 * spare
        dc += before * (3 if self.has("Jade Knife Clean Cut") else 4)
        bonus = 2 * self.has("Clean Sickle Method")
        if not s["dead"] and not s["simple"]:
            dc += 2 * (first and self.balance(self.region) <= -3)
            dc += 2 * (self.h.get("twins", {}).get(f"{self.region}:{s['phase']}", 0) > self.day)
            if s.get("at_hour") or s.get("favoured"):
                bonus += 6 if self.has("Ten-Thousand-Year Ripeness") else 4
            bonus += 4 * self.fit(s, hand)
        mandate = self.h.get("mandate", {})
        return dict(
            dc=dc,
            bonus=bonus,
            advantage=(s["dead"] and first and s["read_on_death"] and self.has("Beast-Core Dressing"))
            or (s["step"] == 1 and s["kind"] == "plant" and self.has("Common Herbcraft"))
            or s["site"] in self.h.get("ledger", [])
            or (s["pocket"] and self.has("Secret-Realm Gatherer"))
            or mandate == dict(name=s["name"], day=self.day)
            or thanks,
            disadvantage=(self.variant == "Mortal Agrarian" and not s["dead"])
            or (self.variant == "Hazard-Taker" and (s["simple"] or s.get("nature") == "Still"))
            or rush,
        )

    def fit(self, s, hand):
        """1 for the right Hand, -1 for the wrong one."""
        row = NATURES[s["nature"]]
        if s.get("favoured") or hand == row["right"]:
            return 1
        forgiven = (
            (self.h.get("leaf") and s["nature"] != "Person")
            or (hand == "Word" and self.has("Living Source Courtesy"))
            or (s["nature"] == "Hider" and self.has("Hidden Herb Scent"))
        )
        return -int(hand == row["wrong"] and not forgiven)

    METHODS = {"jade": ("Jade Knife Clean Cut", 1), "sovereign": ("Sovereign Clean Cut", 8), "cleanse": ("Cleansing at the Source", 3)}

    def quality(self, margin, method, step, want="pure"):
        """What a first cut is worth, or nothing. A finer knife forgives a near miss."""
        fine = method == "jade" or (method == "sovereign" and step in (4, 5))
        if margin < 0:
            return "Normal" if fine and margin >= -5 else None
        if method == "sovereign" and fine and margin >= 5:
            return "Perfect"
        return "Pure" if fine or (margin >= 5 and (want == "pure" or method == "cleanse")) else "Normal"

    def learned(self, method):
        if method:
            skill, cp = self.METHODS[method]
            need(self.has(skill), "You have not learned that cut.")
            self.put("pay", cp=cp)

    def pull(
        self,
        aim="first",
        hand="Blade",
        method=None,
        want="pure",
        index=-1,
        spare=False,
        even=False,
        rush=False,
        thanks=False,
        brace=False,
        hazard=False,
    ):
        """``want``: what beating the DC by 5 brings (pure, extra, spare, secret). ``index``: a place in
        the basket. ``rush``: a clean cut in moments, at Disadvantage, or "paid" for 1 CP."""
        s = self.here()
        need(not s.get("done"), "You find nothing left to take.")
        self.calm(s)
        open_aims = self.aims(s)
        need(aim in open_aims, "You cannot reach for that now.")
        need(not open_aims[aim], open_aims[aim])
        need(aim != "first" or hand != "Patience" or not self.ripening(), "Something of yours is ripening. You have no patience for this.")
        need(not spare or self.has("Source-Sparing Harvest"), "You have not learned to spare it that way.")
        first, dead = aim == "first", s["dead"]
        willed = not dead and not s["simple"]
        if first:
            self.learned(method)
            hand = s["hand"] = "Word" if s.get("paid") else s.pop("free_hand", hand)
            if willed and hand == "Patience":
                self.spend_days(1 if self.has("Sit Down Beside It") else self.roll(4))
                self.calm(s)
        quick = self.has("Quick Field Harvest") and s["step"] <= 2 and s["simple"]
        if rush:
            need(quick, "There is no hurrying this one.")
            if rush == "paid":
                self.put("pay", cp=1)
        self.out["minutes"] = 0 if rush else int(first) if self.has("Quick Field Harvest") and hand != "Patience" else 10
        thanks = thanks and (spare or aim == "alive") and self.has("Ethical Gatherer") and self.once("thanks", "long")
        margin = 0
        if not (first and (s.get("paid") or self.h.get("restored"))):
            margin = self.check(**self.terms(s, aim, s["hand"], method, spare, rush is True, thanks))
        s["pulls"] += 1
        quality = self.quality(margin, method, s["step"], want) if first else None
        if margin < 0:
            return self.slip(s, first, margin, quality, method, brace)
        if dead:
            self.h.setdefault("dressed", {})[s["creature"]] = True
        if aim == "cleaner":
            item = s["basket"][index]
            item["quality"] = better(item["quality"], self.cl)
            text = "You go over it once more, and it is cleaner than it was."
        elif aim == "alive":
            years = s["years"] // (4 if self.rank >= 3 else 10)
            self.cutting(s, years)
            text = "You have a living cutting, wrapped in wet cloth."
        else:
            text = self.reap(s, aim, margin, quality, want, spare, even and method == "cleanse", hazard)
        if s["pulls"] == 3 or aim == "root" or s["simple"]:
            self.finish(s)
        return text

    def part(self, s):
        """What this pull brings. Each pull on a carcass takes a different part."""
        if s["dead"] and "parts" in s:
            n = s["pulls"] - 1
            return dict(s, name=f"{s['creature']}: {s['parts'][n]}", virtue=("Hardens", "Kills", "Wakes")[n])
        return dict(s, name=f"{s['name']}: {s['gift']}") if "gift" in s else s

    def reap(self, s, aim, margin, quality, want, spare, even, hazard):
        first, step = aim == "first", s["step"]
        gift = s["kind"] == "beast" and not s["dead"]
        improve = int(gift) + int(s["guardian"] == 5 and self.variant == "Other People's Orchards")
        count = 1 + (aim == "root")
        if first:
            if margin >= 5:
                count += want == "extra"
                count += step == 1 and s["kind"] == "plant" and self.has("Common Herbcraft")
                count += s["dead"] and self.has("Simple Beast Dressing")
                if want == "secret":
                    self.learn(s, *FACTS, "hour", "guardian")
                s["spared"] = s["simple"] and (want == "spare" or self.has("Clean Sickle Method"))
            hurts = "hurts" in NATURES.get(s.get("nature"), {}).get("does", {}) or s["ripeness"] == "Overripe"
            if hazard and hurts and self.variant == "Hazard-Taker" and self.once("hazard", "short"):
                quality = "Pure"
            count += bool(s.get("ripe"))
            if even:
                s["temper"] = 0
            self.first_taken(s, spare)
        for i in range(count):
            bruised = s["ripeness"] == "Immature"
            item = self.gain(self.part(s), quality if first and not i else "Normal", improve, basket=s["basket"])
            if bruised:
                item["quality"] = "Bruised"
        if first and gift:
            self.gift(s)
        if aim == "root":
            s["destroyed"] = True
            self.account(-18 if s["nature"] == "Person" else -step)
            return "You take the root, and there is nothing behind you now but a hole."
        return "You have more than you hoped for." if count > 1 else "You have it in your hand."

    def first_taken(self, s, spare):
        """The deeds and debts of a first successful pull."""
        if s["guardian"] == 6:
            self.account(-2)
        if s["guardian"] == 5:
            late = 30 if self.has("Formation-Ward Harvest") else 1
            self.h.setdefault("callers", []).append(dict(day=self.day + late, name=s["name"], step=s["step"], region=s["region"]))
        if spare:
            self.account(1)
        if s["dead"] or s["simple"]:
            return
        if s["step"] >= 3 and s.get("at_hour") and NATURES[s["nature"]]["right"] in (s["hand"], "none"):
            self.promote(2)
        if s.get("ripe"):
            self.promote(4)
        if s["nature"] == "Person" and s.get("paid"):
            self.promote(6)

    def gift(self, s):
        """Third gift: its promise. Ninth: the thing it gives to nobody."""
        count = s["gifts"] = s.get("gifts", 0) + 1
        promise, best = (2, 6) if self.has("Sovereign Beast Dressing") else (3, 9)
        if count == promise:
            self.h.setdefault("promises", []).append(s["name"])
            self.event(f"The {s['name']} gives you its promise.")
        if count == best:
            self.gain(dict(self.part(s), step=min(6, s["step"] + 1)), "Pure", basket=s["basket"])
            self.event(f"The {s['name']} gives you the thing it gives to nobody.")

    def cutting(self, source, years):
        """Something alive to plant. It keeps as long as your seals do, in a spirit vault without limit."""
        span = None if self.has("Spirit Vault Bundle") else self.seal_days()
        cut = lot(source) | dict(kind="plant", years=years, step=bisect_right(AGES, years), until=span and self.day + span)
        self.h.setdefault("cuttings", []).append(cut)
        self.out["cutting"] = cut
        return cut

    def seal_days(self):
        return (7, 30, 365, None)[bisect_right((5, 10, 15), self.cl)]

    def slip(self, s, first, margin, quality, method, brace):
        """A failed pull: the Taking is over, and the source answers. One that hands out a false Lot gives nothing else away."""
        row = {} if s["dead"] or s["simple"] else NATURES[s["nature"]]
        lies = "false" in row.get("does", {})
        text = "" if lies else "You cut in the wrong place."
        if first and not quality and s["dead"] and margin >= -5 and s["level"] <= self.cl and self.has("Beast-Core Butcher"):
            quality = "Bruised"
        if quality:
            self.gain(self.part(s), quality, basket=s["basket"])
            text = "You cut in the wrong place and save one Lot all the same."
        elif not first and not lies and not self.has("Sovereign Clean Cut"):
            s["basket"][-1]["quality"] = "Bruised"
            text = "You slip, and bruise the last thing you took."
        if s["ripeness"] == "Overripe":
            self.hurt(s, brace)
            text += " It bursts."
        if row and not (method == "sovereign" and s["step"] in (4, 5)):
            for _ in range(2 if s.get("lied") else 1):
                self.answer(s, brace)
            text += " " + row["answer"]
        self.finish(s, failed=True)
        return text.strip()

    def answer(self, s, brace):
        does = NATURES[s["nature"]].get("does", {})
        if "gone" in does:
            s["returns"] = max(self.day, s.get("returns", 0)) + does["gone"]
            s["penalty"] = 2
        if "false" in does:
            true = lot(s) | {"step": max(1, s["step"] - does["false"])}
            if does["until"] == "rest":
                true["name"] = f"The neighbour of the {s['name']}"
            if not self.has("Spirit-Herb Appraisal"):
                true["seems"] = lot(s, s["basket"][0]["quality"] if s["basket"] else "Normal")
                true["until"] = does["until"]
                self.out["secret"] = f"It is {grade(true['step'])}. The player must not be told."
            s["basket"].append(true)
            self.out["gained"].append(true)
        if "hurts" in does:
            self.hurt(s, brace)
        if "fights" in does:
            fight = self.out.setdefault("encounter", dict(level=LEVELS[s["step"] - 1], count=0, name=s["name"]))
            fight["count"] += 1
        if "company" in does and "encounter" not in self.out and not s.get("visitor"):
            if s["guardian"] in (3, 4):
                self.out["encounter"] = dict(level=LEVELS[s["step"] - 1], count=1, beast=True)
            elif s["guardian"] < 3:
                self.arrive(s)
            else:
                self.event("Whoever keeps an account of this place has heard it.", guardian=s["guardian"])
        if "price" in does:
            s["multiplier"] = s.get("multiplier", 1) * does["price"]
        if "grief" in does:
            self.h.setdefault("grief", []).append(s["site"])
            self.put("harm", exhaustion=1)
        if "twin" in does:
            twins, key = self.h.setdefault("twins", {}), f"{self.region}:{s['phase']}"
            twins[key] = max(self.day, twins.get(key, 0)) + does["twin"]
        if "account" in does:
            self.account(does["account"])

    def hazard_save(self, dc, skill, advantage=False):
        """Your defences against a place that does not want you there."""
        margin = self.check(dc, skill=skill, advantage=advantage or self.has("Body of Thorns and Spores"))
        if margin < 0 and "spirit_awakening" in self.paths and self.once("hazard_again", "long"):
            margin = self.check(dc, skill=skill)
        return margin >= 0

    def hurt(self, s, brace):
        n, sides = TABLE["damage"][s["step"] - 1]
        hit = self.roll(sides, n)
        hit //= 1 + self.hazard_save(DC[s["step"]], "dexterity", s["virtue"] == "Kills" and self.has("Bitter-Spore Caution"))
        hit //= 1 + self.has("Bitter-Spore Caution")
        self.harm(hit, DAMAGE[s["phase"]], brace)

    def harm(self, hit, kind, brace):
        """``brace`` spends 1 CP on each defence that helps."""
        if brace and hit and self.has("Hazardous Harvest") and kind in ("Fire", "Cold"):
            hit //= 2
            self.put("pay", cp=1)
        if brace and hit and self.has("Bitter-Spore Caution"):
            hit = max(0, hit - self.pb - self.sheet.get("key", 0))
            self.put("pay", cp=1)
        self.put("harm", damage=hit, type=kind)

    def stop(self):
        s = self.here()
        need(s["pulls"] and not s.get("done"), "You have taken nothing yet.")
        self.finish(s, True)
        return "You have enough, and you get up."

    def finish(self, s, voluntary=False, failed=False):
        """The Taking is over: what the basket holds is yours."""
        s.update(done=True, taken=self.day)
        self.lots.extend(s["basket"])
        s["basket"] = []
        if s["dead"] or s["simple"] or s["step"] < 3:
            return
        if failed:
            self.h["streak"] = 0
            return
        if voluntary and s["pulls"] == 1:
            self.account(1)
            if self.has("Ethical Gatherer") and self.once("inspired", "long"):
                self.put("earn", inspiration=1)
        if self.rank >= 2:
            self.h["streak"] = self.h.get("streak", 0) + 1
            if self.h["streak"] >= 3:
                self.promote(3)

    def scripture(self):
        s = self.living()
        self.calm(s)
        need(self.has("One Leaf, One World Harvest Scripture") and s["step"] == 6, "This is not what the Scripture is for.")
        for _ in range(3 if self.cl >= 36 else 1):
            self.gain(self.part(s), "Perfect")
        s.update(done=True, taken=self.day, favoured=True)
        return "You take one leaf, and the world it belongs to does not notice. It will remember you kindly."
