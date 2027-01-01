"""What the Workshop shows of Alchemy: every rule worked out, every sentence finished. Nothing here changes a record.

``view`` is the whole page, ``offers`` what each Lot on the shelf would do in one place. A thing to do is a row: the act
with its arguments, whether it can be done and, if not, why not. What the character has not found yet says
``known: False`` and no more; ``open_book`` (at the table) shows all of it.
"""

import json

from . import alchemy as al
from . import health
from .alchemy import CELLS, FIRES, GRADE, GRADES, RECIPES, RULES, SEATS, TEMPER, VIRTUES, clock, known, money, some, spoken
from .harvest import OLDER, ONCE
from .harvest_taking import UNIQUE
from .lots import feeds

BANDS = [  # how far a pill leans
    dict(low=-5, high=-4, name="lost"), dict(low=-3, high=-2, name="cold"), dict(low=-1, high=-1, name="good"), dict(low=0, high=0, name="best"),
    dict(low=1, high=1, name="good"), dict(low=2, high=3, name="hot"), dict(low=4, high=5, name="lost"),
]  # fmt: skip
WHAT_COMES = "It leans so far that it forgets what it was for. Nobody has told you what comes out."


def highest(n, sides):
    return [sides] * n


def verb(virtue):
    return virtue[0].lower() + virtue[1:]


def coins(price, currency):
    return f"{price:,.0f} {currency}"


class Page:
    def __init__(self, record, sheet, open_book=False):
        self.record = json.loads(json.dumps(record))
        self.sheet, self.open = sheet, open_book
        self.a = al._state(self.record, sheet)
        self.text = json.dumps(self.record)
        self.have = known(sheet)
        pages = [p["pill"] for p in self.a["book"]]
        self.lords = {lord for lord, _ in self.a["pairs"]} | {p["virtue"] for p in pages if not p["mistake"]}
        self.roads = {road for _, road in self.a["pairs"]} | {p["road"] for p in pages}

    # Rows

    def row(self, act, title, why=None, lots=None, **more):
        """One thing to do. Without a given ``why`` the act itself is asked, on a copy; ``lots`` names the place that a Lot is needed for."""
        args = more.pop("args", {})
        if why is None and lots:
            why = "" if any(o["fits"] for o in self.offers(lots)) else "Nothing on your shelf is right for it."
        elif why is None:
            why = self.no(act, **args)
        return dict(act=act, args=args, title=title, available=not why, why=why or None, **dict(more, **({"lots": lots} if lots else {})))

    def no(self, act, **args):
        try:
            al.ACTS[act](json.loads(self.text), self.sheet, highest, **args)
        except ValueError as why:
            return str(why)
        return ""

    def odds(self, dc, bonus=0, mode=0, floor=1, cp=0, plain=False):
        """Percent for a success, for a miss by 5 or less and for worse. ``plain``: a roll without the alchemist's skill."""
        bonus += cp + (0 if plain else self.have["pb"] + al._key(self.sheet))

        def at_least(goal):
            p = sum(max(r, floor) + bonus >= goal for r in range(1, 21)) / 20
            return p if not mode else p * p if mode < 0 else 1 - (1 - p) ** 2

        good, near = at_least(dc), at_least(dc - 5)
        return dict(chance=round(100 * good), near=round(100 * near) - round(100 * good), ruined=100 - round(100 * near))

    def fact(self, found, value):
        return dict(known=True, value=value) if found or self.open else dict(known=False)

    # The stove

    def pot(self, stove=None, late=False, **how):
        """What would stand on the fire, as if it had taken with one line."""
        a = dict(self.a, stove=stove or self.a["stove"])
        w = al._begin(a, self.sheet, **how)
        return self.leaning(w, late)

    def leaning(self, w, late):
        lean, parts = al._lean(self.a, w, late)
        return dict(w, lean=lean, parts=parts, strength=al._strength(w, lean), ring=al._ring(w), late=late, lines=1, refined="", hide=True)

    def lean_words(self, lean):
        most = f"{spoken(al._cap(self.sheet, lean))} lines"
        if abs(lean) > 3:
            return "It will not be the pill you wanted."
        return ("Level. Up to " if not lean else "Nearly level. Up to " if abs(lean) == 1 else "") + (
            f"{most}." if abs(lean) < 2 else f"Hot: Strong, but it burns whoever eats it. {most.capitalize()} at most." if lean > 0
            else f"Cold: it starts a turn late and lasts twice as long. {most.capitalize()} at most.")  # fmt: skip

    def gauge(self, w, ghosts=()):
        value = max(-5, min(5, w["lean"]))
        now = next(b["name"] for b in BANDS if b["low"] <= value <= b["high"])
        return dict(value=value, low=-5, high=5, ends=["cold", "hot"], bands=BANDS, now=now, words=self.lean_words(w["lean"]), parts=w["parts"], ghosts=list(ghosts))

    def pill_page(self, w):
        """The head of the stove's panel: what would come out."""
        p = al._product(w, self.sheet)
        lord, side = w["seats"][0]["virtue"], "hot" if p["lean"] > 0 else "cold"
        if p["mistake"]:
            what = self.fact([p["virtue"], side] in self.a["mistakes"], al.phrase(p) + ".")
            what.setdefault("words", "It forgets what it was for." if what["known"] else WHAT_COMES)
            title = "Something else"
        else:
            what = self.fact(w["recipe"] or lord in self.lords, al.phrase(p) + ".")
            if not what["known"]:
                what["words"] = f"You haven't cooked anything that {verb(lord)} yet."
            title = w["recipe"] or f"{p['virtue']}, {GRADE[p['step'] - 1].lower()}"
        road = self.fact(w["seats"][3]["virtue"] in self.roads, RULES["roads"][p["road"]]["effect"])
        if not road["known"]:
            road["words"] = f"You haven't used an Envoy that {verb(p['road'])} yet."
        return dict(title=title, strength=w["strength"].capitalize(), what=what, road=road, ring="The ring is closed: one more line." if w["ring"] else None, phase=p["phase"], most=al._cap(self.sheet, p["lean"]))

    def alone(self, lot):
        """What a Lot does as Lord, by itself."""
        return al.phrase(al._product(dict(
            seats=[lot, lot, lot, dict(lot, virtue="Mends")], step=lot["step"], name=lot["name"], recipe="", second=None, powers=[], batch=1, enhance="", delay=0,
            lean=0, strength="plain", lines=1, refined="", hide=True), self.sheet)) + "."  # fmt: skip

    def seat_offer(self, i, lot):
        a = self.a
        why = al._unfit(a, self.sheet, i, lot)
        if why:
            return dict(fits=False, words=why)
        stove, lord = list(a["stove"]), a["stove"][0]
        stove[i] = lot
        w = None
        if a["furnace"] and not al._sealed(a["furnace"]) and all(stove) and not any(al._unfit(dict(a, stove=stove), self.sheet, j, s) for j, s in enumerate(stove)):
            w = self.pot(stove)
        words = []
        if i == 0:
            words.append(self.pill_page(w)["what"].get("value") or self.pill_page(w)["what"]["words"] if w else self.lord_words(lot))
        elif i == 1 and lord:
            words.append(al._strength(dict(seats=[lord, lot]), 0).capitalize() + (", leans two further." if al.breaks(lot["phase"], lord["phase"]) else "."))
        elif i == 3:
            words.append(self.road_words(lot, short=True))
        if i:
            t = lot["temper"]
            words.append(f"Leans the pill {'hot' if t > 0 else 'cold'} by {spoken(abs(t))}." if t else "Leans it nowhere.")
        if w:
            words += ["Closes the ring."] * w["ring"]
        return dict(fits=True, words=" ".join(words), **(dict(lean=w["lean"], ring=w["ring"]) if w else {}))

    def lord_words(self, lot):
        virtue = self.a.get("virtue", {})
        if lot["virtue"] == virtue.get("name"):
            return f"It does what both {virtue['virtues'][0]} and {virtue['virtues'][1]} do."
        return self.alone(lot) if self.open or lot["virtue"] in self.lords else f"You haven't cooked anything that {verb(lot['virtue'])} yet."

    def road_words(self, lot, short=False):
        if lot["virtue"] not in RULES["roads"]:
            return "Nothing goes down that road."
        text = RULES["roads"][lot["virtue"]]["effect"]
        return (text.split(".")[0] + "." if short else text) if self.open or lot["virtue"] in self.roads else f"You haven't used an Envoy that {verb(lot['virtue'])} yet."

    # What each Lot would do in one place

    def offers(self, place):
        what, _, at = place.partition(":")
        return [dict(self.offer(what, at, lot), index=i) for i, lot in enumerate(self.record["lots"])]

    def offer(self, what, at, lot):
        a, why, words = self.a, "", ""
        if what == "seat":
            return self.seat_offer(int(at), lot)
        if what == "mend":
            why, words = al._patches(a, lot), "It closes one Crack."
        elif what in ("feed", "rise"):
            f = a["fires"][int(at)]
            stage = f["stage"] + (what == "rise")
            why = al._eats(a, lot, f, stage if what == "rise" else stage - 2) if stage <= 5 else "It can't rise any higher."
            words = f"It becomes a {RULES['fire_stages'][min(stage, 5) - 1]['name']}." if what == "rise" else "It is fed for another month."
        elif what == "tame":
            why, words = al._eats(a, lot, FIRES[at], FIRES[at]["step"]), "It will come closer to have this."
        elif what == "tend":
            step = a["slow"][int(at)]["work"]["step"]
            why, words = "" if lot["step"] == step else f"The pot wants something {GRADE[step - 1]}.", "It keeps the pot for a year."
        elif what == "raw":
            words = f"{lot['step']}d8 HP."
        elif what == "touch":
            mine = a["virtue"]
            why, words = "" if lot["virtue"] in mine["virtues"] else "It has neither of your two Virtues.", f"It becomes a Lot that {mine['name']}."
        elif what == "second":
            lord = a["work"]["seats"][0]
            same = all(lot[k] == lord[k] for k in ("step", "phase", "temper", "virtue"))
            why, words = "" if same else "It is not like the Lord in the pot.", "A second pill like the first."
        else:  # twelve: for the Thirteenth Virtue
            why, words = "" if lot["step"] >= 5 else "Not below Legendary.", f"It stands for {lot['virtue']}."
        return dict(fits=not why, words=why or words)

    # The risky work

    def panel(self):
        """What is on the fire: what has happened, what each choice can win and lose, what stopping gives."""
        w = self.a.get("work")
        if w:
            return getattr(self, "at_" + w["next"])(w)
        if not all(self.a["stove"]):
            return None
        why = self.no("fire")
        if why:
            return dict(title="How high is the fire?", so_far=[], choices=[self.row("fire", "Light the fire", why)], stop=None)
        low, high = self.pot(), self.pot(high=True)
        older = "The Ember From Before" in low["powers"]
        last = any(lot["name"] in UNIQUE and (i == 0 or lot.get("pinches") == 1) for i, lot in enumerate(self.a["stove"]))
        gone = " ".join([OLDER] * older + [ONCE] * last)
        price = lambda w: clock(w["hours"]) + ", and a year of your life" * older  # noqa: E731
        rows = [
            self.row("fire", "Low", "", args=dict(high=False), price=price(low), gone=gone, gives=self.lean_words(low["lean"]), lean=low["lean"]),
            self.row("fire", "High", "", args=dict(high=True), price=price(high), gone=gone, gives=f"One more line. {self.lean_words(high['lean'])}", lose="Every DC after this is 2 higher.", lean=high["lean"]),
        ]
        return dict(title="How high is the fire?", so_far=[], choices=rows, stop=None, pill=self.pill_page(low), gauge=self.gauge(low, [high["lean"]]), ways=self.ways(low))

    def ways(self, w):
        """What the talents let you add as you light the fire."""
        has, pb, step = (lambda t: al._has(self.sheet, t)), self.have["pb"], w["step"]
        rows = []
        if has("batch_refinement"):
            rows.append(dict(arg="batch", title="More doses at once", low=1, high=pb * (2 if self.a["hall"] else 1), words="Half as much time again, and 1 CP for each dose more."))
        if has("rapid_refinement") and step <= 2:
            rows.append(dict(arg="rapid", title="Hurry it", words="A quarter of the time, for 2 CP."))
        if has("nine_revolution") and step >= 3:
            rows.append(dict(arg="revolution", title="Nine revolutions", words="Twice as many pills and the best quality, but the check has Disadvantage."))
        if has("ingredient_substitution"):
            rows.append(dict(arg="shift", title="Change the Temper of one Lot by a step", words="The DC is 2 higher.", options=[([i, by], f"{seat} {word}") for i, seat in enumerate(SEATS) for by, word in ((1, "warmer"), (-1, "cooler"))]))
        if has("enhanced_pill_effect"):
            options = dict(power="Half as much again, for 2 CP", duration="Twice as long, for 3 CP", dc="Save DC 2 higher, for 4 CP", saturation="One less Saturation, for 4 CP")
            rows.append(dict(arg="enhance", title="Enhance it", options=options))
        if w["seats"][3]["virtue"] == "Hides":
            rows.append(dict(arg="delay", title="How long it waits in the soup", low=0, high=7 * step, words="In days."))
        return rows

    def done(self, w):
        """The finished lines of what has happened at the stove so far."""
        lines = [f"{'High' if w['high'] else 'Low'} fire: {clock(w['hours'])}."]
        if "late" in w:
            lines.append(f"Assistant {'late' if w['late'] else 'early'}: lean {w['lean']:+d}." if w["lean"] else f"Assistant {'late' if w['late'] else 'early'}: level.")
            if "The Choir" in w["powers"]:
                lines.append("The Choir hums: it has taken." if w["check"]["margin"] >= 0 else "The Choir is silent: it has not taken.")
        if "lift" in w:
            m = w["check"]["margin"]
            lines.append("Lid shut: nobody knows." if not w["lift"] else "Lid lifted: good." if m >= 0 else "Lid lifted: a near miss." if m >= -5 else "Lid lifted: ash.")
        return lines

    def at_assistant(self, w):
        rows, leans = [], []
        for late in (False, True):
            x = self.leaning(w, late)
            leans.append(x["lean"])
            by_cp = [self.odds(**al._cooking(self.a, self.sheet, w, late), cp=cp) for cp in range(self.have["pb"] + 1)]
            rows.append(self.row("assistant", "Late" if late else "Early", "", args=dict(late=late), dc=al._cooking(self.a, self.sheet, w, late)["dc"], **by_cp[0], by_cp=by_cp,
                                 gives=self.lean_words(x["lean"]), lose="Every DC after this is 2 higher." if late else None, lean=x["lean"]))  # fmt: skip
        early = self.leaning(w, False)
        slow = self.row("slow", "Leave it on the fire for years", gives="After ten years it is one Grade higher, after a hundred two.")
        return dict(title="When does the Assistant go in?", so_far=self.done(w), choices=rows, stop=None, others=[slow], spend=dict(arg="cp", low=0, high=self.have["pb"], words="Cultivation Points into the check"),
                    pill=self.pill_page(early), gauge=self.gauge(early, leans[1:]))  # fmt: skip

    def head(self, w):
        shown = dict(w, lines=1, refined="", hide=True)
        return dict(pill=self.pill_page(shown), gauge=self.gauge(w))

    def at_lid(self, w):
        free = al._spirit(self.a["furnace"]) == "The Coward"
        return dict(
            title="Look under the cup?", so_far=self.done(w), stop=None, **self.head(w),
            words=f"You rolled against DC {w['check']['dc']}, and nobody has seen the die.",
            choices=[
                self.row("lid", "Lift the lid", "", args=dict(lift=True), gives="You know. A near miss can be saved.", lose=None if free else "One line, never the last one."),
                self.row("lid", "Leave it shut", "", args=dict(lift=False), gives="You keep every line you may have.", lose="Every DC after this is 2 higher, and a near miss is lost."),
            ],
        )  # fmt: skip

    def at_last(self, w):
        a, lift, margin, cap = self.a, w["lift"], w["check"]["margin"], al._cap(self.sheet, w["lean"])
        bite = f"{w['step']}d6"
        page = dict(title="One more line?", so_far=self.done(w), **self.head(w))
        saved = margin >= -5 and any(l["name"] == w["seats"][1]["name"] for l in self.record["lots"])
        helps = []
        if lift and margin < 0:
            if al._home(a, living=True):
                helps.append(self.row("last", "Let the living spirit climb into the pot", "", args=dict(sacrifice=True), gives="The pill is whole, with one line."))
            if al._has(self.sheet, "advanced_pill_forging") and w["step"] in (3, 4):
                terms = al._cooking(a, self.sheet, w, False)
                helps.append(self.row("retry", "Bring it back to the boil", cp=5, **self.odds(**dict(terms, dc=w["check"]["dc"]), cp=w["check"]["cp"])))
        if lift and margin < 0 and not saved:
            page["title"] = "It has not taken"
            if margin < -5:
                return dict(page, choices=helps, stop=self.row("last", "Clean the pot", "", gives=f"Nothing. The pot bites back for {bite}."))
            ways = dict(half="A pill that works half as well", impurity="A pill that leaves a stain", dregs="One dose of Bitter Dregs")
            return dict(page, choices=[*helps, *(self.row("last", title, "", args=dict(broken=kind)) for kind, title in ways.items())], stop=None)
        lines = min(cap, al._standing(a, w, 0 if margin < 0 and lift else margin))
        if lift:
            page["pill"]["lines"] = lines
        rows = []
        for n, dc in enumerate(al._last_choices(w, self.sheet)[1:], 1):
            full = lift and lines + n > cap
            rows.append(self.row(
                "last", f"{spoken(n).capitalize()} more", f"This lean holds {spoken(cap)} lines at most." if full else "", args=dict(want=n), dc=dc,
                **self.odds(dc, al._last_bonus(a, w), plain=True), win=self.lines_words(w, lines + n) if lift else "You have them." if n > 1 else "You have it.",
                lose=("A miss by five or less leaves one line. Worse, and" if n < 4 else "If you miss,") + f" the pill is gone, the furnace takes a Crack, and the pot bites back for {bite}."))  # fmt: skip
        stop = self.row("last", f"Stop at {some(lines, 'line')}" if lift else "Stop and lift the lid", "", gives=self.lines_words(w, lines) if lift else "What is there is yours.")
        extra = []
        if al._has(self.sheet, "alchemical_prodigy") and w["step"] <= 2 + (self.have["cl"] >= 10) and not a["used"].get("prodigy"):
            extra.append(self.row("last", "Make a second pill of the same work", lots="second"))
        return dict(page, choices=[*rows, *helps], stop=stop, others=extra, hide=dict(arg="hide", title="Hide your hand", words="It costs one line."))

    def lines_words(self, w, lines):
        band, grade = RULES["lines"][(lines - 1) // 2], GRADES[w["step"] - 1]
        price = f" Sells for {coins(2 * grade['cost'] * band['factor'] * (2 if self.a['rank'] == 9 else 1), grade['currency'])}." if grade["cost"] else ""
        return f"{some(lines, 'line').capitalize()}: {band['name']}.{price}"

    def at_tribulation(self, w):
        n, a = w["bolts"], self.a
        p = a["furnace"]
        dice, left = {4: 5, 5: 8, 6: 12}[w["step"]], w["lines"] - 3 * n + 1
        room = al._bears(a, self.sheet) - p["cracks"]
        rows = [
            self.row("tribulation", "You, or somebody willing", "", args=dict(bearer="you"), dc=w["check"]["dc"], lose=f"{some(n, 'bolt').capitalize()} of {dice}d10 Lightning damage, Dexterity save for half."),
            self.row("tribulation", "Your own body" if p.get("body") else "The furnace", "", args=dict(bearer="furnace"), lose=f"{some(n, 'new Crack').capitalize()}. " + ("It bursts." if n > room else f"It can bear {spoken(room)}.")),
            self.row("tribulation", "The pill", "", args=dict(bearer="pill"), lose=f"Three lines for each bolt. {'Only soot is left.' if left < 2 else some(left, 'line').capitalize() + ' in the end.'}"),
        ]  # fmt: skip
        return dict(title="Who stands under the bolts?", so_far=[f"The pill has {some(w['lines'], 'line')}.", f"{some(n, 'bolt').capitalize()} will fall."], choices=rows, stop=None, win="A pill that comes through gains one line.")

    def at_catch(self, w):
        dex = al.ability_modifiers(self.sheet).get("DEX", 0) + self.have["pb"]
        row = self.row("catch", "Catch it", "", dc=10 + w["lines"], chance=self.odds(10 + w["lines"], dex, plain=True)["chance"], win="It is yours.", lose="It is out of the window. Whoever finds it in the next thirty days can eat it.")
        return dict(title="It is running away!", so_far=[f"{w['pill']['name']} has opened its eyes."], choices=[row], stop=None)

    # Cards

    def pill_card(self, i, p, **more):
        price = al._price(p, self.a) if p.get("price") else None
        return dict(index=i, name=p["name"], grade=GRADE[p["step"] - 1], band=p["band"], lines=p["lines"], words=al.phrase(p) + ".", road=RULES["roads"][p["road"]]["effect"],
                    price=price and coins(price, p["currency"]), maker=p["maker"], **more)  # fmt: skip

    def furnace_page(self):
        p = self.a["furnace"]
        buying = [self.row("furnace", f"Buy a {t}", args=dict(step=s), price=coins(cost, cur)) for s, (t, cost, cur, _) in al.POTS.items() if cost]
        buying += [self.row("furnace", f"Borrow a {al.POTS[s][0]}", args=dict(step=s, borrow=True), price="A tenth of every finished pill" if s == 4 else None) for s in (3, 4) if self.a["rank"] >= s]
        if self.a.get("shard"):
            buying += [self.row("furnace", f"Cast the shard into a {t}", args=dict(step=s, shard=True), price=coins(cost, cur)) for s, (t, cost, cur, _) in al.POTS.items() if cost]
        buying += [self.row("furnace", f"Fetch {q['name'] or 'the ' + al.POTS[q['step']][0]} from the shed", args=dict(shed=i)) for i, q in enumerate(self.a["shed"])]
        if not p:
            return dict(name=None, words="There is no furnace on your stove.", acts=buying)
        bears, body = al._bears(self.a, self.sheet), p.get("body")
        spirit = p["spirit"] and next(s for s in RULES["spirits"] if s["name"] == p["spirit"])
        following = next((n for n in (1, 3, 6, 9) if n > p["scars"]), None)
        acts = [self.row("mend", "Mend a Crack", "Nothing in it is broken." if not p["cracks"] else None, lots="mend" if p["cracks"] else None, price="A day")]
        if al._has(self.sheet, "clean_furnace_method"):
            acts.append(self.row("mend", "Close a Crack without a Scar", args=dict(clean=True)))
        if spirit:
            acts.append(self.row("offend", "Give it what it wants" if p.get("sulks") else "Deny it what it wants", args=dict(amends=bool(p.get("sulks")))))
        if p["name"] == "The Closed One" and not p.get("opened"):
            acts.append(self.row("unseal", "Try the lid", price="A year of your life", gone=OLDER))
        return dict(
            name=p["name"] or ("Your own two hands" if body else al.POTS[p["step"]][0].capitalize()), kind=None if body else al.POTS[p["step"]][0], cracks=p["cracks"], bears=bears, scars=p["scars"],
            next_scar=None if body else following, words=RULES["famous_furnaces"].get(p["name"]) or (f"{some(p['cracks'], 'open Crack').capitalize()}. It can bear {spoken(bears)}." if p["cracks"] else "It is whole."),
            spirit=spirit and dict(name=spirit["name"], gives=spirit["gives"] + ".", wants=spirit["wants"] + ".", sulks=bool(p.get("sulks"))), acts=acts + ([] if body else buying),
        )  # fmt: skip

    def fire_card(self, i, f):
        now, food = self.a["day"], f["stage"] - 2
        state = "It is hungry and does nothing for you." if f["hungry"] else f"It is out for {al.span(24 * (f['out'] - now))}." if f["out"] > now else None
        rows = []
        if food > 0:
            rows.append(self.row("feed", "Feed it", lots=f"feed:{i}", args=dict(flame=i)))
        if f["stage"] < 5:
            top = self.have["cl"] < int(RULES["fire_stages"][f["stage"]]["cl"])
            rows.append(self.row("feed", "Let it rise", "Your Realm can't hold it any higher." if top else None, lots=f"rise:{i}", args=dict(flame=i, rise=True)))
        rows.append(self.row("offend", "You did what it refuses", args=dict(flame=i)))
        if f["name"] == "Grandmother's Coal":
            rows.append(self.row("heir", "Name an heir", "", asks="name", now=self.a.get("heir")))
        line = lambda which: [FIRES[n][which][0].upper() + FIRES[n][which][1:] for n in al._lines(f, which)]  # noqa: E731
        return dict(index=i, name=f["name"], stage=RULES["fire_stages"][f["stage"] - 1]["name"], temper=TEMPER[FIRES[f["name"]]["temper"]], eats=f["eats"], state=state, bite=RULES["fire_stages"][f["stage"] - 1]["dice"],
                    furnace=line("furnace"), fight=line("fight"), price=al.tell(FIRES[f["name"]]["price"]), acts=rows)  # fmt: skip

    def fires_page(self):
        a = self.a
        seek = [self.row("find", f"Ask after a fire that is {GRADE[s - 1]}", args=dict(step=s), price="A month", dc=GRADES[s - 1]["dc"], chance=self.odds(GRADES[s - 1]["dc"])["chance"]) for s in range(2, 6)]
        found = []
        for name in a["found"]:
            f = FIRES[name]
            dc = GRADES[f["step"] - 1]["dc"]
            row = self.row("inherit", "Take it in", "", asks=dict(eats=VIRTUES, furnace=a["held"], fight=a["held"])) if name == "Your Own" else self.row("tame", "Put your hand in", lots=f"tame:{name}", args=dict(name=name), dc=dc, chance=self.odds(dc)["chance"], win="It moves in under your ribs.", lose=f"{2 * f['step']}d10 Fire damage, and it is gone for a year.")
            found.append(dict(name=name, grade=GRADE[f["step"] - 1], place=f["place"], refuses=f"It refuses {f['refuses']}", eats=f["eats"], act=row))
        every = [dict(name=n, grade=GRADE[f["step"] - 1], **self.fact(n in a["held"] + a["found"], al.tell(f["furnace"], f["fight"]))) for n, f in FIRES.items()] if self.open else None
        choose = [self.row("seat", "Charcoal", args=dict(place="fire"), chosen=a["flame"] is None)]
        choose += [self.row("seat", f["name"], args=dict(place="fire", lot=i), chosen=a["flame"] == i) for i, f in enumerate(a["fires"])]
        return dict(yours=[self.fire_card(i, f) for i, f in enumerate(a["fires"])], found=found, seek=seek, choose=choose, every=every)

    def shopping(self, **what):
        row = self.row("buy", "Buy what it asks for", args=what)
        if row["available"]:
            bill = al.buy(json.loads(self.text), self.sheet, highest, **what)
            row.update(price=coins(bill["price"], bill["currency"]), lose="All but the Lord, which somebody has to fetch." if bill["missing"] else None)
        return row

    def book_page(self):
        a, cl = self.a, self.have["cl"]
        pages = []
        for i, entry in enumerate(a["book"]):
            p = entry["pill"]
            pages.append(dict(
                self.pill_card(i, p), name=entry["name"], own=entry["own"], sold=[s["region"] for s in entry["sold"]],
                seats=[dict(seat=seat, name=name, phase=f[0], temper=TEMPER[f[1]], virtue=f[2]) for seat, name, f in zip(SEATS, entry["lots"], entry["facts"])],
                free=dict(fits=not al._grey(entry, cl), words=al._grey(entry, cl) or al.phrase(al.free_pill(entry, cl)) + "."),
                acts=[self.shopping(page=i), self.row("sell", "Sell the page", "" if p["price"] else "Nobody can name a price for a Secret page.", args=dict(page=i), asks="place")],
            ))  # fmt: skip
        named = []
        for name in dict.fromkeys(a["pages"] + a["halves"]):
            r = RECIPES.get(name, {})
            if "seats" in r:
                grade = GRADES[r["step"] - 1]
                shelf = [dict(seat=seat, name=s["name"], have=any(s.items() <= l.items() and l["step"] >= r["step"] - 1 for l in self.record["lots"])) for seat, s in zip(SEATS, r["seats"])]
                named.append(dict(name=name, grade=grade["grade"], words=r["effect"], dc=grade["dc"], hours=clock(grade["hours"]), things=shelf, acts=[self.shopping(recipe=name)]))
        return dict(pages=pages, named=named)

    def great_page(self):
        """The great pills of the talents, and the Last Shelf."""
        a, rows = self.a, []
        for name, r in RECIPES.items():
            f = r.get("formula")
            if f and al._has(self.sheet, f["talent"]):
                learnt = name in a["formulas"] or not f.get("chosen")
                taken = not learnt and any(al._family(n) == f["chosen"] for n in a["formulas"])
                if not taken:
                    grade = GRADES[r["step"] - 1]
                    terms = al._cooking(a, self.sheet, dict(dc=f["dc"], dares=0, high=False, revolution=False, powers=[]), False) if a["furnace"] else dict(dc=f["dc"])
                    act = self.row("formula", "Make it", al._untaught(a, self.sheet, name), args=dict(name=name), dc=f["dc"], chance=self.odds(**terms)["chance"], price=f"{clock(f['hours'])} and {coins(grade['cost'], grade['currency'])}", lose=f"Everything is ash, and the pot bites back for {r['step']}d6.")
                    rows.append(dict(name=name, words=r["effect"], grade=grade["grade"], act=act if learnt else self.row("learn", "Learn this one", args=dict(name=name))))
        shelf = []
        for name, r in RULES["last_shelf"].items():
            if name in a["pages"] + a["halves"]:
                half = name not in a["pages"]
                dc = r["dc"] + 6 * half
                book = half and len(a["pairs"]) == 144 and not a.get("volumes")
                acts = [self.row("shelf", "Refine it", al._shelved(a, self.sheet, name), args=dict(name=name), dc=dc, chance=self.odds(dc)["chance"], price=clock(r["hours"]), lose="One of the three things, or all of them and the furnace.")]
                acts += [self.row("shelf", "Let your finished book fill in the rest", al._shelved(a, self.sheet, name), args=dict(name=name, volumes=True), dc=r["dc"], chance=self.odds(r["dc"])["chance"])] * book
                shelf.append(dict(name=name, half=half, words=None if half else r["effect"], things=r["things"][:2] + ([dict(known=False)] if half else r["things"][2:]), acts=acts))
        return dict(formulas=rows, last_shelf=shelf)

    def found_page(self):
        """What the character has found of the two Tables: Lords, roads, Mistakes and the pairs."""
        cells = lambda v: [CELLS[v, step]["effect"] for step in range(1, 7)]  # noqa: E731
        wrong = lambda v, side: [v, side] in self.a["mistakes"]  # noqa: E731
        return dict(
            lords={v: self.fact(v in self.lords, cells(v)) for v in VIRTUES}, roads={v: self.fact(v in self.roads, RULES["roads"][v]["effect"]) for v in VIRTUES},
            mistakes={v: {side: self.fact(wrong(v, side), RULES["mistakes"][v][side]) for side in ("hot", "cold")} for v in VIRTUES},
            pairs=dict(count=len(self.a["pairs"]), of=144, found=self.a["pairs"], words="The first time a pair works in your furnace you gain 25 AP for each tier of the pill."),
        )  # fmt: skip

    def body_page(self):
        a, imp, lines = self.a, self.a["impurity"], []
        for n, text in ((3, "Rosy: your maximum HP is higher, and you smell of cinnamon."), (6, "Bright: +1 on attack rolls and Save DC. A day without a pill is a day without the benefit of a Long Rest."),
                        (9, "Hollow: once between rests your breath fills by itself. Only pills heal you."), (12, "Ripe: +2 AC, and you do not age. Every beast and every alchemist within a mile can smell you.")):  # fmt: skip
            if imp >= n:
                lines.append(text if n < 12 or not al._has(self.sheet, "ripe_and_unpicked") else "Ripe: +2 AC, and you do not age. Nobody smells you.")
        lines += [f"{b}: {RULES['burns'][b]}" for b in a["burns"]]
        if a["exhaustion"]:
            lines.append("You are tired from a cure, " + ("for life." if a["exhaustion"] < 0 else f"for {al.span(24 * a['exhaustion'])} more."))
        lines += [f"{e['pill']['name']}: {'begins in ' + clock(e['wait']) if e['wait'] else clock(e['hours']) + ' left'}." for e in a["active"]]
        acts = []
        if imp >= 9:
            acts.append(self.row("hollow", "Let the hollow fill"))
        if al._has(self.sheet, "purification_formula"):
            acts += [self.row("purify", "Draw out the stain", "" if imp else "There is no stain in you.", price="50 GT and 5 CP")]
            acts += [self.row("purify", f"Heal the Burn of {b}", "", args=dict(burn=b), price="50 GT and 5 CP") for b in a["burns"]]
        if "Wood" in a["burns"]:
            acts.append(self.row("raw", "Eat a raw Lot", lots="raw"))
        return dict(
            impurity=imp, next=next((n for n in (3, 6, 9, 12) if n > imp), None), lines=lines, acts=acts, max_hp=sum(by for by, _ in health({"alchemy": a}, 0, self.have["cl"])),
            attack=int(imp >= 6), save_dc=int(imp >= 6), ac=2 * (imp >= 12), heals_only_from_pills=imp >= 9, breakthrough=-(imp // 2 if al._has(self.sheet, "ripe_and_unpicked") else imp),
            exhaustion=int(a["exhaustion"] != 0) + int(imp > 0 and a["dry"] > 0),
        )  # fmt: skip

    def patient_page(self):
        case = self.a.get("patient")
        if not case:
            return None
        read, words = case.get("read", {}), dict(step=lambda v: GRADE[v - 1], phase=str, temper=TEMPER.get)
        dc = None if "step" not in read else 10 + 3 * read["step"]
        facts = {k: dict(known=True, value=words[k](read[k])) if k in read else dict(known=False) for k in words}
        acts = [self.row("fingers", "Three Fingers", "", price="Ten minutes", asks="facts", chance=dc and self.odds(dc)["chance"], win="You know two of the three, or all of them.", lose="One of the two is wrong, and you do not know which.")]
        acts += [self.row("cure", f"Give them {p['name']}", "", args=dict(pill=i), win="It ends the illness.", lose="It hurts them.") for i, p in enumerate(self.a["pills"]) if p["virtue"] == "Mends"]
        return dict(name=case["name"], facts=facts, words="It wants a pill that Mends, of its Grade or better, whose Phase breaks its own, and that leans exactly the other way.", wrong=case["wrong"], acts=acts)

    def long_work(self):
        """Halls, the well, slow pots, spirits and everything else that takes years."""
        a, has, rows = self.a, (lambda t: al._has(self.sheet, t)), []
        for kind, talent, title in (("sect", "sect_pill_hall", "Found a Sect Pill Hall"), ("grand", "grand_pill_hall", "Make it a Grand Pill Hall")):
            if has(talent) and a["hall"] not in (kind, "grand"):
                work = al.WORKS[kind]
                rows.append(self.row("hall", title, args=dict(grand=kind == "grand"), price=f"{work['gt']:,} GT and {clock(24 * work['days'])}"))
        if a["hall"] == "grand":
            rows += [self.row("order", title, "", args=dict(kind=kind)) for kind, title in (("supply", "Supply an army"), ("relief", "Send relief to the sick"), ("pupils", "Take in pupils"))]
            rows.append(self.row("order", "Cook one of your pages in bulk", "" if al._free(a, "bulk") else "The stoves of your hall are busy for the rest of this month.", args=dict(kind="pills"), asks="page"))
        broth = next((i for i, p in enumerate(a["pills"]) if p["step"] == 5 and p["virtue"] == "Mends" and p["road"] == "Feeds"), None)
        if "well" in a["works"]:
            rows.append(self.row("well", "Lower the broth into the well", "It wants a Legendary broth that Mends." if broth is None else None, args=dict(pill=broth)))
        elif broth is not None:
            rows.append(self.row("well", "Dig a well for a town", "", price="Three years"))
        if has("thirteenth_virtue") and "virtue" not in a:
            rows.append(self.row("virtue", "Look for the thirteenth Virtue", lots="twelve", price="A year, and one Legendary Lot of each of the twelve"))
        elif "virtue" in a:
            rows.append(self.row("touch", f"Teach a Lot to be what {a['virtue']['name']}", lots="touch"))
        if has("pill_sovereign"):
            rows.append(self.row("invest", "Write a purchase into your ledger", "", args=dict(gt=100), now=a["credits"]))
        rows += [self.row("honour", title, args=dict(rank=n)) for n, title in ((7, "See who offers you something Legendary"), (8, "Call in a favour"), (9, "Open the door to a pupil")) if a["rank"] >= n]
        if a["exhaustion"]:
            rows.append(self.row("transfer", "Hand your tiredness on", "", args=dict(consent=True), lose="If they do not know, you carry a Heart Demon."))
        slow = []
        for i, pot in enumerate(a["slow"]):
            years, up = al._aged(a, pot)
            slow.append(dict(name=pot["work"]["name"], grade=GRADE[pot["work"]["step"] + up - 1], words=f"{some(years, 'year').capitalize()} that count.", acts=[
                self.row("tend", "Give it its Lot for a year", lots=f"tend:{i}", args=dict(pot=i)), self.row("tend", "Take it back to the stove", args=dict(pot=i))]))  # fmt: skip
        works = [dict(name=dict(sect="Sect Pill Hall", grand="Grand Pill Hall", well="The well")[k], words=f"{al.span(24 * (until - a['day'])).capitalize()} to go.") for k, until in a["works"].items() if until > a["day"]]
        spirits = [dict(s, words="Helps at the furnace, smells poison, and carries healing." + (f" It stays for {al.span(24 * max(1, s['until'] - a['day']))}, and would give itself for a failed pill." if s["until"] is not None else "")) for s in a["spirits"]]
        return dict(acts=rows, slow=slow, works=works, spirits=spirits, hall=a["hall"] or None)

    def view(self):
        a, w = self.a, self.a.get("work", {})
        rank, ranks = a["rank"], RULES["ranks"]
        lots = []
        for i, l in enumerate(self.record["lots"]):
            lord, envoy = self.lord_words(l), self.road_words(l)
            lots.append(dict(index=i, name=l["name"], as_lord=dict(known=self.open or l["virtue"] in self.lords, words=lord), as_envoy=dict(known=self.open or l["virtue"] in self.roads, words=envoy)))
        pills = []
        for i, p in enumerate(a["pills"]):
            acts = [self.row("eat", "Swallow it", args=dict(pill=i)), self.row("belt", "Hang it on your belt", args=dict(pill=i)), self.row("give", "Give it away", "", args=dict(pill=i)),
                    self.row("sell", "Sell it", "" if p["price"] else "Nobody can name a price for this.", args=dict(pill=i), asks="place")]  # fmt: skip
            if p["road"] == "Hides":
                acts.append(self.row("poison", "Put it into somebody's soup", "", args=dict(pill=i), asks="victim"))
            if p["step"] >= 3 and (p["lines"] >= 7 or al._has(self.sheet, "pill_spirit_creation")):
                sure = p["lines"] >= 7
                acts += [self.row("awaken", "Bind it for seven days" if living else "Wake it", args=dict(pill=i, living=living), price=None if sure else "6 CP", chance=100 if sure else self.odds(20 + p["step"])["chance"]) for living in (False, True) if not living or al._has(self.sheet, "living_pill_spirit")]
            pills.append(self.pill_card(i, p, acts=acts))
        pot = w.get("seats") or a["stove"]
        seats = [dict(seat=name, lot=lot, lots=f"seat:{i}", feeds=bool(i and lot and pot[i - 1] and feeds(lot["phase"], pot[i - 1]["phase"]))) for i, (name, lot) in enumerate(zip(SEATS, pot))]
        empty = dict(title="Put a Lot in every seat", words="The Lord decides what the pill does, the Minister how well, the Assistant keeps the peace, and the Envoy chooses the road.")
        return dict(
            day=a["day"], rank=dict(number=rank, name=ranks[rank - 1]["name"] if rank else None, opens=ranks[rank - 1]["opens"] if rank else None, next=ranks[rank] if rank < 9 else None),
            stove=dict(seats=seats, empty=None if all(a["stove"]) or w else empty), panel=self.panel(), lots=lots, pills=pills,
            belt=dict(room=self.have["pb"], pills=[self.pill_card(i, p, acts=[self.row("belt", "Put it back", args=dict(loop=i))]) for i, p in enumerate(a["belt"])]),
            furnace=self.furnace_page(), fires=self.fires_page(), book=self.book_page(), found=self.found_page(), great=self.great_page(), body=self.body_page(), patient=self.patient_page(), long=self.long_work(),
            dregs=a["dregs"], morning=a.get("morning", []), work={k: v for k, v in w.items() if k != "check" or w.get("lift")},
        )  # fmt: skip


def view(record, sheet, open_book=False):
    """The whole Alchemy page. ``open_book``: show also what the character has not found (at the table, not in the Story)."""
    return Page(record, sheet, open_book).view()


def offers(record, sheet, place, open_book=False):
    """What each Lot on the shelf would do in ``place``.

    ``seat:0`` to ``seat:3`` (Lord, Minister, Assistant, Envoy), ``mend``, ``feed:0`` and ``rise:0`` (a fire of yours),
    ``tame:<fire>``, ``tend:0`` (a slow pot), ``second`` (Alchemical Prodigy), ``raw``, ``touch`` or ``twelve``.
    """
    return Page(record, sheet, open_book).offers(place)
