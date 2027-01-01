"""The Way of the Harvest, second part: the calendar, your Ground, the Galleries and the land's account.

A bed holds ``None`` or one of: a plant (the facts of a Lot and ``years``), a ``project`` that only
needs time, a living ``vein``, or a ``unique`` thing.
"""

from math import ceil, inf

from .harvest_taking import AGES, DC, LEVELS, NAMED, TABLE, UNIQUE, Taking, better, bisect_right, need, square
from .lots import PHASES, VIRTUES, breaks, feeds

WINTER = 3


def growing(bed):
    """A plant, and not one of the other things a bed can hold."""
    return bool(bed) and not (bed.get("project") or bed.get("vein") or bed.get("unique"))


def neighbours(beds, i):
    """How fast the plant grows between its two neighbours, whether one feeds it, whether one breaks it."""
    plant = beds[i]
    beside = [b for b in (beds[i - 1], beds[(i + 1) % len(beds)]) if b and "phase" in b and b is not plant]
    fed = any(b.get("feeds_both") or feeds(b["phase"], plant["phase"]) for b in beside)
    broken = any(not b.get("feeds_both") and breaks(b["phase"], plant["phase"]) for b in beside)
    return 2.0 ** (fed - broken), fed, broken


class Garden(Taking):
    # The calendar ------------------------------------------------------------------------------

    def advance(self, days, away=False):
        """Days on which you do something else. A ripening stops them, unless you are ``away``."""
        need(away or not any(p.get("nights") or p.get("visitor") for p in self.ripening()), "Something of yours is ripening.")
        s = self.h.get("source")
        if s:
            self.walk_away(s)
        passed = self.out["days"] = self.pass_days(days, away)
        self.out["left"] = days - passed
        return "The days go by." if passed == days else "You are called back. Something is ripening."

    def ripening(self):
        """Every plant that could be ripening where you would know of it."""
        plants = [self.h.get("source"), self.h.get("body"), *(self.g["beds"] if self.g else ())]
        return [p for p in plants if p and (p.get("nights") or p.get("visitor"))]

    def slots(self):
        """Each bed with a plant in it, your own body among them, and how many years pass there in a year."""
        if self.g:
            speed = self.speed()
            still = any(b and b["name"] == "The Drop That Would Not Fall" for b in self.g["beds"]) and not self.g.get("flow")
            for i, p in enumerate(self.g["beds"]):
                if growing(p):
                    yield i, p, 0 if still else speed * neighbours(self.g["beds"], i)[0]
        if self.h.get("body"):
            yield "body", self.h["body"], self.speed() if self.g else 1

    def speed(self):
        g = self.g
        return max(TABLE["depths"][g["depth"] - 1]["speed"], 10 if g["inside"] else 0) / 2 ** len(self.slowed())

    def slowed(self):
        """Why the Ground is slower than its depth: each reason halves it."""
        g = self.g
        refused = self.balance(g["region"]) <= -6 and not g["inside"]
        return ["it is hungry"] * bool(g["hunger"]) + ["it is rolled up"] * bool(g.get("folded")) + ["the land wants nothing to do with you"] * refused

    def edge(self, s, bed):
        """The Grade at which this plant will ripen next, if it can."""
        edge = max(s["step"] + 1, 4 if bed else 3)
        limit = TABLE["depths"][self.g["depth"] - 1]["oldest"] if bed and self.g else 6
        return edge if edge <= limit and not s.get("fixed") else None

    def until_edge(self, s, rate, bed=True):
        edge = self.edge(s, bed)
        if not edge or not rate or s.get("nights") or s.get("visitor") or s["kind"] != "plant":
            return inf
        return max(1, ceil((AGES[edge - 1] - s["years"]) * 365 / rate - 1e-6))

    def wild(self):
        """The sources you know of, the one before you first."""
        return [s for s in (self.h.get("source"), *self.h.get("sites", {}).values()) if s and not s["dead"] and not s.get("destroyed")]

    def pass_days(self, days, away=False):
        """Time passes, from one thing that happens to the next. Returns how many days it was."""
        begun, end = self.day, self.day + days
        mine, self.boost = self.boost, (0, False)
        shown = {k: self.out[k] for k in ("dc", "die", "total") if k in self.out}
        g = self.g or {}
        while self.day < end:
            year, inside = divmod(self.day, 365)
            due = [end, (year + 1) * 365, year * 365 + 91 * (inside // 91 + 1) if inside < 273 else end]
            due += [self.day + self.until_edge(p, rate) for _, p, rate in self.slots()]
            due += [self.day + self.until_edge(s, 1, False) for s in self.wild()]
            due += [day for day in (self.h.get("cure"), self.h.get("egg"), g.get("deepening"), g.get("rite", {}).get("day")) if day]
            due += [c["day"] for c in self.h.get("callers", ())]
            day = max(self.day + 1, min(due))
            self.live((day - self.day) / 365)
            before, self.h["day"] = self.season, day
            if self.season != before:
                self.new_season()
            if day % 365 == 0:
                self.new_year()
            self.fall_due()
            if self.ripened(away):
                break
        self.boost = mine
        self.out.update(shown)
        return self.day - begun

    def spend_days(self, days):
        """An act of your own takes days."""
        need(not self.ripening(), "Something of yours is ripening. It will not wait for this.")
        self.out["days"] = self.pass_days(days)

    def live(self, years):
        for s in self.wild():
            if s["kind"] == "plant" and not s.get("nights") and not s.get("visitor"):
                self.grow(s, years)
        for i, p, rate in list(self.slots()):
            if not p.get("nights") and not p.get("visitor"):
                self.grow(p, years * rate, True)
        for p in self.g["beds"] if self.g else ():
            if p and p.get("project"):
                p["years"] += years * self.speed()

    def ripened(self, away):
        """Whether a ripening calls you. Far from you it goes on without you."""
        here = self.ripening()
        if here and not away:
            return True
        far = [s for s in self.h.get("sites", {}).values() if s.get("nights")]
        for s in [*far, *here]:
            bed = next((i for i, p, _ in self.slots() if p is s), None)
            nights = s.pop("nights", 0)
            visitors = [s.pop("visitor")] if s.get("visitor") else []
            while nights and not visitors:
                nights -= 1
                number = self.visitor(s, waxed=True)
                visitors = [number] if str(number) in TABLE["visitors"] else []
            if visitors:
                self.event(f"The {s['name']} ripened while you were away. Somebody else has it.", visitor=visitors[0])
                self.lose(s, bed)
            else:
                s["ripe"] = True
        return False

    def fall_due(self):
        for c in [c for c in self.h.get("callers", ()) if c["day"] <= self.day]:
            self.h["callers"].remove(c)
            self.event(f"Somebody with a ledger comes asking for the {c['name']}.", gt=self.worth(c["step"]), level=LEVELS[c["step"] - 1], region=c["region"])
        if self.h.get("cure", inf) <= self.day:
            del self.h["cure"], self.h["leaf"]
            self.event("In the last night the plant takes your leaf over. You are only a person again.")
        if self.h.get("egg", inf) <= self.day:
            del self.h["egg"]
            self.event(UNIQUE["The Other Half of the Egg"]["use"]["hatches"])
        for cut in [c for c in self.h.get("cuttings", ()) if c.get("until") is not None and c["until"] < self.day]:
            self.h["cuttings"].remove(cut)
            self.event(f"The cutting of the {cut['name']} has dried up.")
        g = self.g or {}
        if g.get("deepening", inf) <= self.day:
            del g["deepening"]
            g["depth"] += 1
            g["beds"].extend([None] * (self.size(g["depth"], g["inside"]) - len(g["beds"])))
            self.event("You put your ear to the ground. It is deeper than it was.", depth=g["depth"])
        if g.get("rite", {}).get("day", inf) <= self.day:
            self.returned(g.pop("rite"))

    def new_season(self):
        if self.has("Pill-Hall Supply Chain"):
            self.gain(self.random_lot(None, 2), own=False)
        if not self.g:
            return
        for i, p, _ in list(self.slots()):
            if p.get("nature") == "Runner" and not p.get("fence"):
                self.lose(p, i)
                self.event(f"The {p['name']} has run away. There was no fence.")
        if self.season % 4 == WINTER and not (self.winter_step() <= 2 and self.has("Companion Gatherers")):
            self.g["wants"] = True

    def new_year(self):
        for region, value in list(self.h.get("accounts", {}).items()):
            self.account((value < 0) - (value > 0), region)
        for v in self.h.get("veins", {}).values():
            v["breath"] += v["breath"] >= 4
        for s in self.wild():
            if s.get("hidden") and s["site"] not in self.h.get("ledger", []) and self.check(DC[s["step"]]) < 0:
                s["hidden"] = False
                number = self.visitor(s)
                if str(number) in TABLE["visitors"]:
                    self.lose(s)
                    self.event(f"Somebody has found the {s['name']} you hid.", visitor=number)
        if self.h.get("leaf") and self.h.get("ate") != self.day // 365 - 1:
            self.gain(self.h["leaf"])
            self.event("You shed a Lot of yourself. It will grow back.")
        if self.g:
            self.garden_year()

    def garden_year(self):
        g, beds = self.g, self.g["beds"]
        income, strains = 0, set()
        for i, p in enumerate(beds):
            if not p:
                continue
            if p["name"] == "The Orphan Vein":
                income += 1000
            elif p.get("vein"):
                self.gain(dict(p, name="Spirit Stone", step=4 if g["depth"] >= 7 else 3))
            elif p.get("project"):
                if "eats" in TABLE["projects"].get(p["project"], {}):
                    p["fuel"] = p.get("fuel", 0) - 1
                    if p["fuel"] < 0:
                        beds[i] = None
                        self.event(f"The fire under {p['name'].lower()} has gone out.")
            elif p.get("nature") == "Person" and not p.pop("paid", False):
                if p.get("asked"):
                    beds[i] = None
                    self.event(f"The {p['name']} has left by the gate. Nobody had paid it.")
                else:
                    p["asked"] = True
                    self.event(f"The {p['name']} asks for its wages, one Rare Lot a year.")
            if growing(beds[i]) and p["step"] >= 3 and square(p) in self.h.get("named", {}):
                strains.add(square(p))
        if self.rank >= 5:
            income += 50 * min(self.pb, len(strains))
        if income:
            self.put("earn", gt=income)
        if g.get("wants"):
            g["hunger"] += 1
            if g["hunger"] == 3:
                self.help_itself()
        g.pop("help", None)
        if not g["inside"] and not g.get("folded"):
            self.thief()

    def help_itself(self):
        g = self.g
        g.update(hunger=0, wants=False)
        plants = [p for p in g["beds"] if growing(p)]
        if g.pop("guardian", None):
            self.event("Your guardian is gone. The Ground was hungry.")
        elif plants:
            oldest = max(plants, key=lambda p: p["years"])
            g["beds"][g["beds"].index(oldest)] = None
            self.event(f"The Ground was hungry. It has eaten the {oldest['name']}.")

    # Thieves -----------------------------------------------------------------------------------

    def watch(self):
        g = self.g
        return g["depth"] + g.get("guardian", {}).get("pb", 0) + 2 * self.has("Sect Medicine-Field Steward") + g.get("help", 0)

    def thief(self):
        g, beds = self.g, self.g["beds"]
        plants = [p for p in beds if growing(p)]
        if not plants:
            return
        oldest = max(plants, key=lambda p: p["years"])
        margin = self.check(8 + 2 * oldest["step"], self.watch(), "watch")
        if self.out["die"] == 1:
            self.stolen(oldest, "Your oldest plant is gone, and there is a polite note.")
        elif margin >= 5:
            g["caught"] = max(1, oldest["step"] - 1)
            self.event("You have a thief by the collar.")
        elif margin >= 0:
            self.event("There are footprints along the wall, and nothing is missing.")
        elif margin > -5:
            self.grow(oldest, -oldest["years"] / 10, True)
            self.event(f"Leaves are missing from the {oldest['name']}.")
        else:
            youngest = min((p for p in plants if p["step"] >= 3), key=lambda p: p["years"], default=oldest)
            self.stolen(youngest, f"The {youngest['name']} is gone. You find a button.")

    def stolen(self, plant, text):
        self.g["beds"][self.g["beds"].index(plant)] = None
        facts = {}
        if plant.get("heirloom"):
            facts["direction"] = self.pick(TABLE["compass"])
            self.h.setdefault("stolen", []).append(dict(plant, direction=facts["direction"]))
        self.event(text, plant=plant["name"], **facts)

    def collar(self, choice):
        need(self.g and self.g.get("caught"), "You have not caught anybody.")
        step = self.g.pop("caught")
        if choice == "basket":
            self.gain(self.random_lot(None, step), own=False)
            return "You keep the basket and let them keep their shoes."
        if choice == "release":
            self.account(1, self.g["region"])
            return "You let them go, and the land sees it."
        self.g["help"] = 2
        return "You hand them a rake. For a year they watch your wall."

    def recover(self, name):
        """You have gone after a stolen Heirloom and brought it back."""
        plant = next((p for p in self.h.get("stolen", ()) if name in (p["name"], p.get("title"))), None)
        need(plant, "Nobody has taken that from you.")
        self.h["stolen"].remove(plant)
        self.h.setdefault("cuttings", []).append(dict(plant, until=None))
        return "You carry it home under your coat, roots and all."

    def climb(self, name, plant, watch):
        need(self.variant == "Other People's Orchards", "You do not climb other people's walls.")
        need(self.once("wall " + name, 365), "You have been over this wall this year.")
        if self.check(8 + watch + 2 * plant["step"], advantage=self.has("Formation-Ward Harvest")) < 0:
            self.out["caught"] = True
            return "They have you by the collar."
        cut = self.cutting(plant, plant["years"])
        cut["quality"] = better(cut["quality"], self.cl)
        return "You go over the wall and come back with it alive, at its full age."

    # Your Ground -------------------------------------------------------------------------------

    def size(self, depth, inside):
        return max(TABLE["depths"][depth - 1]["beds"], 9 if inside else 0) - (self.variant == "Rooted Hand")

    def ground(self):
        need(self.g, "You have no Ground of your own.")
        return self.g, self.g["beds"]

    def empty(self, bed):
        g, beds = self.ground()
        need(not beds[bed], "Something is growing in this bed.")
        return g, beds

    def claim(self, name, inside=False):
        need(not self.g, "You have a Ground. You can have one.")
        need(self.rank >= 1, "Nobody would take you for a gardener yet.")
        need(not self.only_dead(), self.only_dead())
        self.spend_days(1)
        self.h["ground"] = dict(name=name, region=self.region, depth=1, beds=[None] * self.size(1, inside), inside=inside, hunger=0)
        return "You turn the earth until evening, and call it yours."

    def deepen(self, indices):
        g, beds = self.ground()
        why = self.cannot_deepen()
        need(not why, why)
        items = [self.lots[i] for i in indices]
        for item in items:
            fits, why = self.test("deepen", item)
            need(fits, why)
        need(len(items) == 5 and {v["phase"] for v in items} == set(PHASES), "The Ground wants one Lot of each Phase.")
        self.spend_all(indices)
        g["deepening"] = self.day + 91
        return "You bury them in a ring. In a season the Ground will be deeper."

    def cannot_deepen(self):
        depth = self.g["depth"]
        if self.g.get("deepening"):
            return "It is on its way down already."
        if depth >= 9:
            return "It is awake. There is nothing below this."
        if depth >= self.rank:
            return "Your Ground can't be deeper than your Rank."
        if depth >= 3 and self.variant == "Other People's Orchards":
            return "Your Scripture lets it go no deeper."

    def sow(self, bed, name=None, index=None):
        """A Common seed by name, or one of your cuttings by its place among them."""
        g, beds = self.empty(bed)
        if index is not None:
            need(self.h["cuttings"][index]["step"] <= TABLE["depths"][g["depth"] - 1]["oldest"], "It is too old for a Ground this shallow.")
            beds[bed] = dict(self.h["cuttings"].pop(index), until=None)
            return "You press the earth down around it with your thumbs."
        seed = TABLE["materials"][name]
        need(seed["step"] == 1 and seed["kind"] == "plant", "Nobody sells seeds of that.")
        beds[bed] = {k: seed[k] for k in ("phase", "temper", "virtue")} | dict(name=name, kind="plant", step=1, years=0)
        self.put("pay", st=25)
        return "You press the seed in with your thumb."

    def graft(self, index):
        """Rooted Hand: a plant in your own body, set during a Long Rest."""
        need(self.variant == "Rooted Hand", "Your body is not a bed.")
        self.h["body"] = dict(self.h["cuttings"].pop(index), until=None)
        return "You wake with roots between your fingers."

    def place(self, bed, index):
        """Something that exists once gets a bed of its own."""
        g, beds = self.empty(bed)
        need(self.lots[index]["name"] in UNIQUE, "That has no need of a bed.")
        item = self.spend(index)
        if item["name"] == "The Seed Nobody Would Plant":
            beds[:] = [None if growing(b) else b for b in beds]
            self.event("Nothing else is alive in your Ground.")
        beds[bed] = dict(item, unique=True, feeds_both=item["name"] == "The Twelfth Weed")
        self.promote(9)
        return "You bring it home and leave it alive."

    def lift(self, bed):
        """An Heirloom or a thing that exists once comes out of its bed as it is."""
        g, beds = self.ground()
        p = self.plant(bed)
        need(p.get("heirloom") or p.get("unique"), "It would not live through that.")
        if p.get("unique"):
            self.lots.append({k: p[k] for k in ("name", "step", "phase", "temper", "virtue", "quality")})
        else:
            self.calm(p)
            self.h.setdefault("cuttings", []).append(dict(p, until=None))
        beds[bed] = None
        return "You lift it out with all its roots."

    def lay(self, bed, name):
        """Something that only needs time."""
        g, beds = self.empty(bed)
        row = TABLE["projects"].get(name, {})
        need(g["depth"] >= row.get("depth", 1), "The Ground is not deep enough for a tree to grow that old.")
        beds[bed] = dict(name=name, years=0, project=name)
        return "You lay it in the bed and leave it to the years."

    def collect(self, bed):
        g, beds = self.ground()
        p = self.plant(bed)
        need(p.get("project"), "That is a plant. Pick it.")
        row = TABLE["projects"].get(p["project"], {})
        need(p["years"] >= row.get("years", 0), "It has not lain there for long enough.")
        beds[bed] = None
        self.out["ingredient"] = dict(name=row.get("gives", p["name"]), years=int(p["years"]))
        return "You dig it up, and it is as old as it has to be."

    def wages(self, bed, index):
        p = self.plant(bed)
        fits, why = self.test(f"wages:{bed}", self.lots[index])
        need(fits, why)
        self.spend(index)
        p.update(paid=True, asked=False)
        return "You pay it, and it nods and goes back to its bed."

    def fence(self, bed):
        self.plant(bed)["fence"] = True
        return "You put a fence around it, too high to step over."

    def title(self, bed, name):
        p = self.plant(bed)
        need(p.get("heirloom"), "It has not been with you through anything yet.")
        p["title"] = name
        return "You tell it its name."

    def guard(self, name, pb=2, bed=None):
        """``bed``: a plant that has become a Person keeps watch itself."""
        g, beds = self.ground()
        if bed is not None:
            p = self.plant(bed)
            need(p.get("nature") == "Person", "It has no eyes to keep watch with.")
            name, pb = p["name"], 2 + (LEVELS[p["step"] - 1] - 1) // 4
        elif name in self.h.get("promises", ()):
            self.h["promises"].remove(name)
        g["guardian"] = dict(name=name, pb=pb)
        return "From tonight somebody keeps watch."

    def fold(self):
        g, beds = self.ground()
        if g.get("folded"):
            g.update(folded=False, region=self.region)
            self.out["minutes"] = 60
            return "You unroll it, and the beds are where they were."
        need(self.has("The Garden Folds"), "You have not learned to fold it.")
        need(g["depth"] >= 3, "It is too shallow to roll up.")
        g["folded"] = True
        self.out["minutes"] = 60
        return "You roll it up like a mat, beds and fence and all."

    def flow(self):
        g, beds = self.ground()
        g["flow"] = not g.get("flow")
        return "You let the plants grow older." if g["flow"] else "You wish them to stay as they are."

    def swap(self, bed, other):
        g, beds = self.ground()
        beds[bed], beds[other] = beds[other], beds[bed]
        return "You change the two beds."

    def winter_step(self):
        return 1 + (self.g["depth"] >= 4) + (self.g["depth"] >= 7)

    def scarce(self):
        """The Phases your beds hold least of: what the Ground asks for."""
        counts = {phase: sum(growing(b) and b["phase"] == phase for b in self.g["beds"]) for phase in PHASES}
        return [phase for phase in PHASES if counts[phase] == min(counts.values())]

    def winter(self, index):
        g, beds = self.ground()
        need(g.get("wants") or g["hunger"], "The Ground is not hungry.")
        fits, why = self.test("winter", self.lots[index])
        need(fits, why)
        self.spend(index)
        g.update(wants=False, hunger=0)
        return "You bury it, and the Ground is quiet."

    def cross(self, beds, into, name="Nameless herb", phase=None, virtue=None, shift=0, temper=0):
        """``phase`` and ``virtue`` choose where the table leaves a choice. ``shift`` and ``temper``: one step either way, for a crooked gardener."""
        g, rows = self.empty(into)
        why = self.cannot_cross(*beds)
        need(not why, why)
        g["crossed"] = self.season
        a, b = sorted((rows[i] for i in beds), key=lambda p: p["years"])
        if (margin := self.check(DC[b["step"]], disadvantage=self.variant == "Wild Herb-Seeker")) < 0:
            for p in (a, b):
                self.grow(p, -p["years"] / 10, True)
            if margin > -10:
                return "It does not take, and both of them look older and smaller."
            rows[into] = dict(b, name="Something with teeth", nature="Biter")
            self.out["encounter"] = dict(level=LEVELS[b["step"] - 1], count=1, name="Something with teeth")
            return "Something comes up in the empty bed, and it is awake."
        facts = self.child(a, b, phase, virtue, *((shift, temper) if self.has("Crooked Gardener") else (0, 0)))
        years = a["years"] / 10
        known = self.known_name(facts)
        rows[into] = facts | dict(name=known or name, kind="plant", years=years, step=bisect_right(AGES, years))
        self.out["child"] = dict(rows[into], blank=not known)
        return "In the empty bed something comes up that looks like both of them."

    def known_name(self, facts):
        key = square(facts)
        return NAMED.get(key) or self.h.get("named", {}).get(key) or self.sheet.get("strains", {}).get(key)

    def cannot_cross(self, one, other):
        g, rows = self.ground()
        if g.get("crossed") == self.season:
            return "You have crossed two plants this season."
        if not (growing(rows[one]) and growing(rows[other])):
            return "It takes two living plants."
        if (one - other) % len(rows) not in (1, len(rows) - 1):
            return "They have to be neighbours."
        if None not in rows:
            return "There is no empty bed for the child."

    @staticmethod
    def between(a, b):
        """What a cross can give: the Phases and the Virtues to choose from. No Virtue: any of the twelve, by a die."""
        x, y = a["phase"], b["phase"]
        if breaks(x, y) or breaks(y, x):
            phases = [PHASES[(PHASES.index(x if breaks(x, y) else y) + 1) % 5]]
        else:
            phases = list(dict.fromkeys((x, y)))
        u = VIRTUES.index(a["virtue"])
        arc = (VIRTUES.index(b["virtue"]) - u + 6) % 12 - 6
        if arc == -6:
            return phases, []
        return phases, list(dict.fromkeys(VIRTUES[(u + n) % 12] for n in (arc // 2, -(-arc // 2))))

    def child(self, a, b, phase, virtue, shift, temper):
        phases, virtues = self.between(a, b)
        virtue = virtue if virtue in virtues else virtues[0] if virtues else VIRTUES[self.roll(12) % 12]
        shift = max(-1, min(1, shift))
        temper = 0 if shift else max(-1, min(1, temper))
        return dict(
            phase=phase if phase in phases else phases[0],
            temper=max(-2, min(2, a["temper"] + b["temper"] + temper)),
            virtue=VIRTUES[(VIRTUES.index(virtue) + shift) % 12],
        )

    def cannot_pick(self, p, uproot=False):
        if not growing(p):
            return "There is nothing to pick in this bed."
        if p.get("visitor"):
            return "You still have a visitor to deal with."
        if p.get("nights"):
            return "It is still ripening."
        if not uproot and p.get("next", 0) > self.day:
            return "It has not grown back yet."

    def harvest(self, bed, uproot=False, method=None):
        """Pick one Lot and leave the plant, or uproot it for three."""
        p = self.plant(bed)
        why = self.cannot_pick(p, uproot)
        need(not why, why)
        self.learned(method)
        margin = self.check(**self.picking(p))
        quality = self.quality(margin, method, p["step"])
        self.out["minutes"] = 10
        if not quality:
            p["next"] = self.day + 1
            return "You come away from the bed with nothing. Tomorrow is another day."
        broken = bed != "body" and neighbours(self.g["beds"], bed)[2]
        if p.pop("ripe", False):
            self.gain(p, "Normal", broken + bool(p.get("heirloom")))
            self.promote(4)
        for i in range(3 if uproot else 1):
            self.gain(p, quality if not i else "Normal", broken + bool(p.get("heirloom")))
        if uproot:
            self.lose(p, bed)
            return "You take all of it, and the bed is empty."
        p["next"] = self.day + TABLE["picked_again"][p["step"] - 1]
        return "You take what it can spare."

    def picking(self, p):
        return dict(
            dc=DC[p["step"]],
            bonus=2 * self.has("Clean Sickle Method"),
            disadvantage=self.variant in ("Wild Herb-Seeker", "Hazard-Taker"),
        )

    def breakthrough(self):
        """You have reached a new Realm. What stood in your Ground is an Heirloom now."""
        for _, p, _ in self.slots():
            p["heirloom"] = p.get("heirloom", 0) + 1
            if p["heirloom"] >= 3:
                self.promote(8)
        if self.h.get("leaf"):
            self.h["leaf"]["step"] = bisect_right(LEVELS, self.cl)
            self.out["visitors"] = []
            for _ in range(3):
                number = max(6, self.visitor(self.h["leaf"], waxed=True))
                self.out["visitors"].append(dict(TABLE["visitors"][str(number)], number=number, level=LEVELS[self.h["leaf"]["step"] - 1]))
            self.event("For three nights you ripen, and somebody comes for each of them.")
        return "You break through, and everything that grows near you has noticed."

    # What was taken can be planted ---------------------------------------------------------------

    def restore(self, kind, name):
        """Ten years beside one bed. ``kind``: thing, species, vein or strain (a square of your Herbal)."""
        g, beds = self.ground()
        need(self.has("What Was Taken Can Be Planted") and g["depth"] >= 9, "The Ground is not awake enough for this.")
        need(not self.h.get("restored") and "rite" not in g, "It can be done once in a life.")
        need(kind != "strain" or name in self.h.get("herbal", {}), "You have never held that.")
        g["rite"] = dict(kind=kind, name=name, day=self.day + 3650)
        return "You bury the last crumb of it and sit down beside the bed."

    def returned(self, rite):
        kind, name = rite["kind"], rite["name"]
        self.h["restored"] = name
        for region in self.h.get("accounts", {}):
            self.account(0, region)
        if kind == "vein" and name in self.h.get("veins", {}):
            self.h["veins"][name]["breath"] = self.roll(6, 2) + 6
        if kind == "strain":
            known = self.h["herbal"][name]
            self.h.setdefault("cuttings", []).append(dict(known, kind="plant", step=6, years=AGES[5], fixed=True, until=None))
        self.event(f"After ten years {name} is there again. Everything you pass leans a little.", kind=kind, returned=name)

    # Veins -------------------------------------------------------------------------------------

    def week(self, name, *still_asked):
        """A week below. Gives the vein, or nothing if the week went to pumping."""
        v = self.h.get("veins", {}).get(name or self.region)
        need(v, "You know of no vein here.")
        need(v["breath"] > 0, "There is only gravel in the dead vein.")
        need(not v.get("asks"), "You have to decide something down here first.")
        self.spend_days(7)
        return None if v.pop("pump", False) else v

    PUMPED = "You spend the week pumping out water."

    def seek(self, name=None):
        need(not self.only_dead(), self.only_dead())
        need((name or self.region) not in self.h.get("veins", {}), "You know a vein there already. Look somewhere else.")
        self.spend_days(7)
        margin = self.check(18)
        if margin < 0:
            return "You walk for a week and find nothing but hills."
        self.h.setdefault("veins", {})[name or self.region] = dict(
            name="Spirit Stone",
            region=self.region,
            phase=self.pick(PHASES),
            temper=0,
            virtue=VIRTUES[self.roll(12) % 12],
            breath=self.roll(6, 2) + 6,
            step=1 + (margin >= 5),
        )
        return "You put your hand on a rock face, and it is breathing."

    def dig(self, name=None):
        v = self.week(name)
        if not v:
            return self.PUMPED
        margin = self.check(DC[v["step"]])
        if margin < 0:
            return "You dig for a week and bring up rubble."
        self.gain(v, "Pure" if margin >= 5 else "Normal")
        self.breathe_out(v, v["step"])
        return "You bring up one good stone."

    def breathe_out(self, v, n):
        v["breath"] = max(0, v["breath"] - n)
        if not v["breath"]:
            self.account(-3, v["region"])
            self.event("The vein is dead. Wells go flat for ten miles, and everybody there will be told who was down last.", miles=10)

    def prop(self, name=None):
        v = self.week(name)
        if not v:
            return self.PUMPED
        v["prop"] = 4
        return "You set timber and salt, and the gallery stops talking."

    def heart(self, name=None):
        v = self.h.get("veins", {}).get(name or self.region)
        need(v and v["step"] == 6, "The Heart is in the lowest Gallery.")
        v = self.week(name)
        if not v:
            return self.PUMPED
        self.gain(v, "Perfect")
        self.breathe_out(v, v["breath"])
        return "You take the Heart. It goes on beating in your hands for a while."

    def cannot_graft_vein(self, v):
        if not self.has("A Vein in the Third Bed"):
            return "You have not learned to take stone alive."
        if not self.g or self.g["depth"] < 5:
            return "Your Ground is not deep enough for a vein."
        if any(b and b.get("vein") for b in self.g["beds"]):
            return "You have one. It would not like company."
        if v["step"] < 4:
            return "Up here the stone is not alive enough."
        if v["breath"] < 3:
            return "It has too little Breath left."

    def quicken(self, bed, name=None):
        """A vein taken Alive, for a bed of your Ground."""
        v = self.h.get("veins", {}).get(name or self.region)
        need(v, "You know of no vein here.")
        why = self.cannot_graft_vein(v)
        need(not why, why)
        self.empty(bed)
        self.spend_days(91)
        if self.check(DC[v["step"]] + 4) < 0:
            return "A season later it is still a stone."
        self.g["beds"][bed] = {k: v[k] for k in ("name", "phase", "temper", "virtue")} | dict(vein=True, feeds_both=True, step=3)
        self.breathe_out(v, 3)
        return "A season later there is a vein in your bed, and the beds beside it lean over to listen."

    def deeper(self, name=None, brace=False):
        v = self.h.get("veins", {}).get(name or self.region)
        need(v and v["step"] < 6, "There is nothing below this.")
        v = self.week(name)
        if not v:
            return self.PUMPED
        v["step"] += 1
        less = v.pop("prop", 0)
        rolls = [self.roll(12) + v["step"] - less for _ in range(1 + self.has("Miner's Ear"))]
        if len(rolls) > 1:
            v.update(asks="sounds", sounds=rolls)
            return "You hold your breath and hear two things down there. You can choose which to walk toward."
        return self.below(v, rolls[0], brace)

    def follow(self, index, name=None, brace=False):
        v = self.h["veins"][name or self.region]
        need(v.get("asks") == "sounds", "It is quiet down here.")
        del v["asks"]
        return self.below(v, v.pop("sounds")[index], brace)

    def below(self, v, number, brace):
        row = next(r for r in TABLE["underground"] if number <= r["to"])
        step, text = v["step"], row["text"]
        if "save" in row and not self.hazard_save(DC[step], row["save"]):
            if "damage" in row:
                self.harm(self.roll(10, row["damage"] * step), row["type"], brace)
                text += " You are hurt."
            else:
                self.put("harm", exhaustion=row["exhaustion"])
                text += " You come out of it gray and shaking."
        if "fight" in row:
            self.out["encounter"] = dict(level=LEVELS[step - 1], count=1)
        if "lot" in row:
            self.gain(v)
        if "decide" in row:
            v["asks"] = row["decide"]
        v["pump"] = row.get("pump", False)
        v["step"] -= row.get("up", False)
        return text

    def decide(self, take, name=None):
        """Behind the door, or under the eye: ``take`` it and stay, or leave."""
        v = self.h["veins"][name or self.region]
        need(v.get("asks") in ("door", "eye"), "There is nothing to decide down here.")
        what = v.pop("asks")
        if not take:
            return "You close the door again, quietly." if what == "door" else "You are out before the hour is over."
        if what == "door":
            step = min(6, v["step"] + 1)
            self.gain(dict(v, step=step))
            self.out["encounter"] = dict(level=LEVELS[step - 1], count=1)
            return "You take what lies behind the door, and something behind it gets up."
        self.harm(self.roll(10, 20), "Bludgeoning", False)
        return "You stay, and the rock closes."

    # The land's account ------------------------------------------------------------------------

    def bury(self):
        need(self.balance(self.region) < 0, "You owe this land nothing.")
        need(self.once("buried " + self.region, 30), "The land has had its stones this month.")
        self.put("pay", gt=50)
        self.account(1)
        return "You bury good stones in the dark and do not mark the place."

    def leave(self, index):
        """Plant a cutting in the open and leave it there."""
        p = self.h["cuttings"].pop(index)
        if p["step"] >= 3:
            self.account(p["step"])
        if self.h.get("leaf") and p["step"] == bisect_right(LEVELS, self.cl):
            self.h["cure"] = self.day + 365
            return "You plant it in the open. Guard it for a year, and it will take your leaf."
        return "You plant it in the open, and walk away without looking back."
