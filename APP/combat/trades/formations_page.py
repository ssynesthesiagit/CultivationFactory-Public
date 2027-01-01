"""What the Workshop shows of Formations: every rule worked out, every sentence finished. Nothing here changes a record.

``view`` is the whole page, ``offers`` what each Lot on the shelf would do in one place. A thing to do is a row: the act
with its arguments, whether it can be done and, if not, why not. What the character has not found yet says
``known: False`` and no more; ``open_book`` (at the table) shows all of it."""

import json

from . import formations as fo
from .formations import GATES, GRADES, KIND, LOT_GRADES, PHASES, RULES, called, feeds, listed, some, spoken, weight

GATE = {g["name"]: g for g in RULES["gates"]}
VIRTUE = {v["virtue"]: v for v in RULES["virtues_in_gates"]}
DOORS = ("In front of you", "First on the right", "Second on the right", "Third on the right", "Behind you", "Third on the left", "Second on the left", "First on the left")
BANDS = [
    dict(low=-9, high=-3, name="cold", words="Cold: turns a step less, twice the Eye's HP."),
    dict(low=-2, high=-1, name="plain", words="Nothing special."),
    dict(low=0, high=0, name="even", words="Even: hard to read."),
    dict(low=1, high=2, name="plain", words="Nothing special."),
    dict(low=3, high=9, name="hot", words="Hot: turns a step further, half the Eye's HP."),
]


def highest(n, sides):
    return [sides] * n


def filled(text, w):
    """A Virtue's rule with its weight worked out."""
    for old, new in (("`2 × W`", 2 * w), ("`W ÷ 2`", w // 2), ("1 CP, or 2 if `W` is 8 or more", f"{1 + (w >= 8)} CP"), ("`W`", w)):
        text = text.replace(old, str(new))
    return text


class Page:
    def __init__(self, record, sheet, open_book=False):
        self.text = json.dumps(record)
        self.record = json.loads(self.text)
        self.sheet, self.open = sheet, open_book
        self.f = self.record.get("formations", {})
        self.cl, self.pb, self.key = fo.stats(sheet)
        self.room = fo.capacity(sheet)
        self.rank = fo.rank(self.f)

    def has(self, feature):
        return fo.has(self.sheet, feature)

    # Rows

    def row(self, act, title, why=None, lots=None, **more):
        """One thing to do. Without a given ``why`` the act itself is asked, on a copy; ``lots`` names the place a Lot is needed for."""
        args = more.pop("args", {})
        if why is None and lots:
            why = "" if any(o["fits"] for o in self.offers(lots)) else "Nothing on your shelf is right for it."
        elif why is None:
            why = self.no(act, **args)
        return dict(act=act, args=args, title=title, available=not why, why=why or None, **more, **(dict(lots=lots) if lots else {}))

    def no(self, act, /, **args):
        try:
            fo.ACTS[act](json.loads(self.text), self.sheet, highest, **args)
        except ValueError as why:
            return str(why)
        return ""

    def odds(self, dc, night=False):
        """Percent for a Formation Check. ``night``: work that a natural 1 loses."""
        good = min(20 - night, max(0, 21 - dc + self.pb + self.key))
        return dict(dc=dc, chance=5 * good)

    # The array as it lies now

    def array(self, lots):
        """What a fight would make of this arrangement."""
        f = self.f
        torn, kit = f.get("torn", ()), f.get("set", {})
        spirit = kit.get("spirit") if not kit.get("hungry") and "owner" not in kit else None
        lots = {g: l for g, l in lots.items() if l.get("flag") not in torn}
        return fo.balance(lots, spirit=spirit, vein=f["veins"].get(f.get("on_vein"), {}).get("phase"))

    def says(self, gate, l, w):
        """What a Lot adds under this gate."""
        row = VIRTUE[l["virtue"]]
        kind, unkind = filled(row["kind_effect"], w), filled(row["unkind_effect"], w)
        if gate == "Eye":
            return f"Every turn, for you: {kind}"
        if gate in KIND:
            return kind
        if gate == "View":
            return f"Your side: {kind} Enemies who fail a Charisma save: {unkind}"
        hurt = w * (1 + (l["virtue"] == "Kills"))
        return f"Whoever fails takes {hurt} more {fo.DAMAGE[l['phase']].title()}." + ("" if l["virtue"] == "Kills" else f" {unkind}")

    def gate_words(self, gate, active):
        """What the gate does now, with its Lot."""
        l, (n, s) = active.get(gate), fo.gate_dice(self.cl)
        kind = fo.DAMAGE[l["phase"]].title() if l else "Force"
        base = "" if gate == "Eye" else GATE[gate]["card"].format(pb=self.pb, n=n, n2=2 * n, s=s, kind=kind, dc=8 + self.pb + self.key + (l or {}).get("dc", 0))
        return " ".join(x for x in (base, l and self.says(gate, l, l["weight"])) if x)

    def breaker(self, lots, gate):
        """The Phase beside this gate that breaks it."""
        order = [g for g in GATES if g in lots]
        i = order.index(gate)
        return next(p for p in (lots[order[i - 1]]["phase"], lots[order[(i + 1) % len(order)]]["phase"]) if fo.breaks(p, lots[gate]["phase"]))

    def placed(self, gate, l, lots):
        """(fits, words) for this Lot under this gate, the rest of ``lots`` as it is."""
        old, was = lots, self.array(lots)
        lots = {**lots, gate: l}
        if len(lots) > self.room:
            return False, f"Your arrays take {some(self.room, 'Lot')}, and all of them are buried."
        if gate == "Eye" and len(lots) < 9:
            return False, "Only the ninth Lot goes under the Eye."
        now = self.array(lots)
        if gate != "Eye" and gate not in now["active"]:
            return False, f"{self.breaker(lots, gate)} breaks the {l['phase']} beside it."
        mine = now["active"].get(gate) or dict(l, weight=weight(l), dc=0)
        words = [f"Weight {mine['weight']}{', fed' * bool(mine['dc'])}. {self.says(gate, mine, mine['weight'])}"]
        others = [g for g in GATES if g in old and g != gate]
        for text, gates in (("Silences", [g for g in others if g in was["active"] and g not in now["active"]]), ("Wakes", [g for g in others if g not in was["active"] and g in now["active"]]),
                            ("Feeds", [g for g in others if g in now["active"] and now["active"][g]["dc"] > was["active"].get(g, {"dc": 1})["dc"]])):  # fmt: skip
            if gates:
                words.append(f"{text} {listed(gates)}.")
        if now["closed"] and not was["closed"]:
            words.append("Closes the circle: the Eye can't be hurt until a Node breaks.")
        for name in now["crossings"]:
            if name not in was["crossings"]:
                words.append(f"Across the Eye: {name}." if self.found(name) else "Something answers across the Eye.")
        band, before = self.band(now), self.band(was)
        if band["name"] != before["name"] and band["name"] in ("cold", "hot"):
            words.append(f"Makes the array {band['name']}.")
        return True, " ".join(words)

    def found(self, crossing):
        return self.open or crossing in self.f.get("crossings", ())

    def band(self, r):
        value = max(-9, min(9, r["temper"] or 0))
        return next(b for b in BANDS if b["low"] <= value <= b["high"]) if r["temper"] is not None else dict(name="plain", words="Counts from three Lots on.")

    def gauge(self, r):
        lots = self.f["arrangement"].values()
        value = sum(l["temper"] for l in lots)
        metal = r["temper"] == 0 and value and len(lots) >= 3
        now = self.band(r)
        return dict(value=max(-9, min(9, value)), low=-9, high=9, ends=["cold", "hot"], bands=BANDS, now=now["name"],
                    words="The one in your flags counts it as even: hard to read." if metal else now["words"])  # fmt: skip

    def gate_page(self, gate, r):
        l = self.f["arrangement"].get(gate)
        page = dict(gate=gate, side="eye" if gate == "Eye" else "kind" if gate in KIND else "view" if gate == "View" else "unkind", lots=gate)
        if gate != "Eye":
            page.update(line=GATE[gate]["line"], rule=GATE[gate]["effect"])
        if not l:
            return dict(page, lot=None, words=self.gate_words(gate, {}) if gate != "Eye" else "The ninth Lot lies here, and it works for you alone.")
        torn = l.get("flag") in self.f.get("torn", ())
        silent = gate != "Eye" and gate not in r["active"]
        active = r["active"] if gate != "Eye" else {"Eye": dict(l, weight=weight(l))}
        why = "The flag is torn. One long sleep mends it." if torn else silent and f"{self.breaker({g: x for g, x in self.f['arrangement'].items() if g != 'Eye'}, gate)} breaks it, so this Lot does nothing here."
        left = l.get("expires") and l["expires"] - self.f["day"]
        return dict(page, lot=l, name=called(l), flag=l.get("flag"), silent=bool(silent or torn), fed=bool(active.get(gate, {}).get("dc")), weight=active.get(gate, {}).get("weight"),
                    why=why or None, words=self.gate_words(gate, {} if torn else active), lasts=f"Good for {some(left, 'more day')}." if left else "For life." if "flag" in l else "It stays good.",
                    acts=[self.row("arrange", "Dig it up", args=dict(clear=[gate]))])  # fmt: skip

    def links(self, r):
        """What runs between two gates: along the ring one Lot feeds or breaks the next, and a Crossing goes through the middle."""
        lots = {g: self.f["arrangement"][g] for g in GATES if g in self.f["arrangement"]}
        ring, rows = [*zip(lots, [*lots][1:] + [*lots][:1])], []
        for one, other in {frozenset(pair): pair for pair in ring if pair[0] != pair[1]}.values():
            for a, b in ((one, other), (other, one)):
                if (fed := feeds(lots[a]["phase"], lots[b]["phase"])) or fo.breaks(lots[a]["phase"], lots[b]["phase"]):
                    rows.append({"from": a, "to": b, "kind": "feeds" if fed else "breaks", "onward": a == one})
        pairs = [set(row["pair"].split(" · ")) for row in RULES["crossings"]]
        return rows + [{"from": a, "to": b, "kind": "crossing"} for a, b in zip(GATES, GATES[4:]) if a in r["active"] and b in r["active"] and {r["active"][a]["virtue"], r["active"][b]["virtue"]} in pairs]

    def array_page(self):
        r = self.array(self.f["arrangement"])
        crossings = [dict(known=True, name=row["name"], pair=row["pair"], effect=row["effect"], now=row["name"] in r["crossings"], met=row["name"] in self.f.get("crossings", ())) if self.found(row["name"]) else dict(known=False) for row in RULES["crossings"]]
        return dict(
            room=self.room, buried=len(self.f["arrangement"]), gates=[self.gate_page(g, r) for g in (*GATES, *(["Eye"] if self.room == 9 else []))], temper=self.gauge(r),
            circle="The circle is closed: the Eye can't be hurt until a Node breaks." if r["closed"] else None, crossings=crossings,
            answers=any(not self.found(name) for name in r["crossings"]), wins=self.f.get("wins", 0) if self.f.get("winning") == self.f["arrangement"] else 0,
            links=self.links(r), vein=self.f.get("on_vein") or None, veins=[self.row("arrange", place, args=dict(on_vein=place)) for place, v in self.f["veins"].items() if "tapped" in v],
        )  # fmt: skip

    # What each Lot would do in one place

    def offers(self, place):
        if place == "flag":
            return [dict(index=i, **self.food(l)) for i, l in enumerate(self.record["lots"])]
        if place == "spirit":
            phase = self.f["set"].get("spirit")
            return [dict(index=i, fits=bool(phase) and feeds(l["phase"], phase), words=f"{l['phase']} feeds {phase}." if phase and feeds(l["phase"], phase) else f"It doesn't eat {l['phase']}.") for i, l in enumerate(self.record["lots"])]
        rest = {g: l for g, l in self.f["arrangement"].items() if g != place}
        rows = []
        for i, l in enumerate(self.record["lots"]):
            fits, words = self.placed(place, l | l.get("seems", {}), rest)
            rows.append(dict(index=i, fits=fits, words=words))
        for key in fo.eaten(self.f) if "set" in self.f else ():
            lies = next((g for g, l in rest.items() if l.get("flag") == key), None)
            if key in self.f.get("torn", ()):
                fits, words = False, "Torn. One long sleep mends it."
            else:
                fits, words = self.placed(place, fo._borne(self.f, key), {g: l for g, l in rest.items() if g != lies})
            rows.append(dict(flag=key, fits=fits, words=f"Your flag{f', now under {lies}' if lies else ''}. {words}"))
        return rows

    def food(self, l):
        if l["step"] < 2:
            return dict(fits=False, words="A flag doesn't eat anything Common.")
        odds = self.odds(GRADES[l["step"] - 1]["dc"], True)
        return dict(fits=True, words=f"DC {odds['dc']} the first night, {odds['chance']}%. Weighs {weight(l)} for life, and up to {weight(l) + 5} after four nights.")

    # The flags

    def flags_page(self):
        kit = self.f["set"]
        torn, flags = self.f.get("torn", ()), []
        for i in range(self.room):
            l, key = kit["flags"].get(str(i)), str(i)
            under = next((g for g, x in self.f["arrangement"].items() if x.get("flag") == key), None)
            if l:
                flags.append(dict(flag=key, lot=l, name=called(l), words=f"Weight {weight(fo._borne(self.f, key))} for life.", under=under, torn=key in torn, acts=[self.row("burn", "Burn it", args=dict(flag=key), price="A week of work")]))
            elif key in kit["flags"]:
                flags.append(dict(flag=key, lot=None, words="Ash.", acts=[self.row("mend", "Buy a new one", args=dict(flag=key), price="200 GT")]))
            else:
                flags.append(dict(flag=key, lot=None, words="It has never eaten.", acts=[self.row("feed", "Feed it", "One flag is in the ground already." if "feeding" in self.f else None, args=dict(flag=key), lots="flag")]))
        sheds = [self.row("take_up", s["name"], args=dict(index=i)) for i, s in enumerate(self.f.get("sets", ()))]
        return dict(name=kit["name"], kind=kit["kind"], material=kit["material"], owner=kit.get("owner"), flags=flags, spirit=self.spirit_page(kit), others=sheds,
                    words=f"They belong to {kit['owner']}, and tell anybody who asks. Every Lot in them weighs 2 less for you." if "owner" in kit else None)  # fmt: skip

    def spirit_page(self, kit):
        phase = kit.get("spirit")
        if not phase:
            need = 3 - len(fo.eaten(self.f))
            return dict(known=False, words=f"{spoken(need).capitalize()} more flag{'s' * (need != 1)}, and somebody opens their eyes." if need > 0 else None)
        row, hungry = RULES["spirits"][phase], kit.get("hungry", 0)
        wants = PHASES[PHASES.index(phase) - 1]
        days = kit["treated"] + 30 - self.f["day"]
        turns = 1 + (len(fo.eaten(self.f)) >= 7) + self.has("ninth_seat")
        mood = ("It works for its owner." if "owner" in kit else f"{row['favour'].format(eye=2 * self.cl)} Once in a fight it turns the ring itself, up to four steps.".replace("Once", ("Once", "Twice", "Three times")[turns - 1]) if not hungry
                else "It sulks: no turning, no favour." if hungry < 3 else "It has gone hungry for too long. In your next array the gates touch your friends too, until it has eaten.")  # fmt: skip
        return dict(known=True, phase=phase, nature=row["nature"], words=mood, wants=f"It wants a {wants} Lot" + (f" within {some(days, 'day')}." if days > 0 else " now."), hungry=hungry, act=self.row("treat", "Feed it", lots="spirit"))

    # The risky work: what has happened, what each choice can win and lose, what stopping gives

    def panel(self):
        if "raid" in self.f:
            return self.raid_panel()
        job = self.f.get("feeding")
        if not job:
            return None
        l, n = job["lot"], job["night"] + 1
        odds = self.odds(GRADES[l["step"] - 1]["dc"] + 3 * (n - 1), True)
        burns = 5 * max(1, min(20, odds["dc"] - 10 - self.pb - self.key))
        lose = f"The Lot is ash. In {burns} of 100 nights like this the flag burns as well."
        w, ask = weight(l), job.get("ask") if n == 3 else None
        if ask:
            request = RULES["requests"][ask - 1]
            words = request["price"].replace("twice your PB", str(2 * self.pb)) + " Take this off yourself." * (ask in (2, 4, 5))
            choices = [
                self.row("feed", f"Give it: {request['name'].lower()}", "", args=dict(action="pay"), words=words, gone="What you give stays given, even if the flag burns tonight.", win=f"Weight {w + 3}.", lose=f"{lose} What you gave is gone.", asks="payment" if ask in (2, 4, 5) else None, **odds),
                self.row("feed", "Refuse, and leave it in", "", args=dict(action="stay"), win=f"Weight {w + 1}.", lose=lose, **odds),
            ]
        elif n == 3:
            choices = [self.row("feed", "Leave it in for a third night", "", win=f"Weight {w + 1}, and 2 more if you give it what it asks for.", lose="First it asks for something. You may refuse.", **odds)]
        else:
            choices = [self.row("feed", f"Leave it in for a {('first', 'second', 'third', 'fourth')[n - 1]} night", "", win=f"Weight {w + (n > 1)}.", lose=lose, **odds)]
        counts = [x["phase"] for x in (*fo.eaten(self.f).values(), l)]
        most = [p for p in PHASES if p in counts and counts.count(p) == max(map(counts.count, counts))]
        wakes = most if len(counts) >= 3 and not self.f["set"].get("spirit") else []
        stop = self.row("feed", "Pull it out", "", args=dict(action="pull"), gives=f"{called(l)[0].upper()}{called(l)[1:]}, weight {w}, for life." + (" The set opens its eyes." if wakes else ""))
        return dict(title="Feeding a flag", so_far=job["log"], choices=choices, stop=stop, wakes=wakes if len(wakes) > 1 else None)

    def doors(self, ring, step):
        """The name of each door as far as the walker can know it: a door they went through is sure, a reading may have lied."""
        known = {int(k): v for k, v in ring["known"].items() if k != "backwards"}
        sure = [int(k) for k in ring["seen"]] or [*known]
        if not sure:
            return [None] * 8
        ways = [ring["known"]["backwards"]] if "backwards" in ring["known"] else [False, True] if step >= 3 else [False]
        layouts = []
        for back in ways:
            facing = GATES.index(known[sure[0]]) - (sure[0] if back else -sure[0])
            layout = [fo.through(dict(facing=facing, backwards=back), i) for i in range(8)]
            if all(layout[i] == known[i] for i in sure):
                layouts.append(layout)
        return [" or ".join(dict.fromkeys(names)) for names in zip(*layouts)]

    def raid_panel(self):
        r, s, g, ring = fo.raid(self.f)
        so_far, stop = r["log"], None if r["escape"] else self.row("leave", "Turn round and go home", gives="The doors stay as they are.")
        if ring:
            read = self.row("read", "Read the doors", price="An hour", win="The name of the door in front of you.", lose="Nothing. Or a name, and it is wrong." if not self.has("tomb_opener") else "Nothing.", **self.odds(g["dc"]))
            doors = [self.row("door", title, "", args=dict(right=i), name=name, known=name is not None) for i, (title, name) in enumerate(zip(DOORS, self.doors(ring, s["step"])))]
            return dict(title=f"Ring {r['ring']} of {g['rings']}", place=r["place"], so_far=so_far, choices=[read], doors=doors, stop=stop)
        what = (("close", 0, "Close it", "It sleeps for an hour, and everybody can walk through."), ("rob", 3, "Rob it", f"One to four {GRADES[s['step'] - 1]['grade']} Lots, and perhaps a page. It closes for good."),
                ("take", 6, "Take it", "It is yours, and touches whom you tell it to touch." + (" Whoever it kept comes out." if s.get("lost") else "")))  # fmt: skip
        lose = "Death touches everybody at the Eye. If you miss by five, you stand outside again and the owner knows your face."
        choices = [self.row("eye", title, args=dict(act=act), win=win, lose=lose, **self.odds(g["dc"] + more)) for act, more, title, win in what]
        if s.get("lodged"):
            choices.append(self.row("eye", f"Take it, and leave {s['lodged']} here", args=dict(act="take", leave=True), win="It is yours, and you are rid of the gate that lives in you.", lose=lose, **self.odds(g["dc"] + 6)))
        return dict(title="The Eye", place=r["place"], so_far=so_far, choices=choices, stop=stop)

    # Pages

    def page_card(self, name, d):
        grade = GRADES[d["step"] - 1]["grade"]
        if "lots" in d:
            law = " ".join(f"{g}: {called(l)}." for g, l in d["lots"].items())
            return dict(name=name, grade=grade, own=True, author=d["author"], law=law, price="Free")
        law, wish = (d[key].replace("`", "").replace("*", "") for key in ("law", "wish_effect"))
        return dict(name=name, grade=grade, law=law, wish=f"{d['wish_virtue']} under {d['wish_gate']}: {wish}", price=f"{d['cp']} CP", wicked=d["wicked"])

    def pages_page(self, r):
        f, known, desk, shop, dark = self.f, [], [], [], 0
        ready, spent = f["ready"], f.get("spent", {}).get("pages", ())
        for name, d in f["known"].items():
            d = RULES["diagrams"].get(name, d)
            on = name in ready
            late = self.cl < d.get("min_cl", 1) and f"You can lay it from level {d['min_cl']} on."
            act = self.row("diagram", "Put it away" if on else "Keep it ready", late or None, args=dict(action="ready", names=[n for n in ready if n != name] if on else [*ready, name]))
            wish = "lots" not in d and r["active"].get(d["wish_gate"], {}).get("virtue") == d["wish_virtue"]
            known.append(dict(self.page_card(name, d), known=True, ready=on, spent=name in spent, wished=wish, acts=[act]))
        for name in dict.fromkeys(n for n in f["pages"] if n not in f["known"]):
            d = RULES["diagrams"][name]
            days = some(d["step"], "day")
            desk.append(dict(self.page_card(name, d), known=True, acts=[self.row("diagram", "Study it", args=dict(action="learn", name=name), price=days, win="It is yours for life.", lose="A week until you can look at it again.", **self.odds(GRADES[d["step"] - 1]["dc"]))]))
        for name, d in RULES["diagrams"].items():
            if name in f["known"] or name in f["pages"]:
                continue
            if self.rank >= fo.SOLD_FROM[d["step"] - 1]:
                shop.append(dict(self.page_card(name, d), known=True, acts=[self.row("diagram", "Buy the page", args=dict(action="buy", name=name), price=f"{5 * 10 ** (d['step'] - 1):,} GT")]))
            else:
                dark += 1
        return dict(ready=len(ready), may_keep=self.rank, known=known, desk=desk, shop=shop, others=dict(known=False, count=dark), writing=self.writing_page(), letter=self.letter())

    def letter(self):
        why = "Nobody writes letters to you yet. That begins with the fifth rank." if self.rank < 5 else "You have had your letter for this year." if self.f.get("exchange", -365) + 365 > self.f["day"] else ""
        return self.row("diagram", "Trade a page by letter", why, args=dict(action="exchange"), asks="pages")

    def writing_page(self):
        """Writing down what has won three fights: which Lots can go into the ink, and what each step risks."""
        f = self.f
        won = {g: l for g, l in f["arrangement"].items() if f.get("winning", {}).get(g) == l and "flag" not in l} if f.get("wins", 0) >= 3 else {}
        gates = [dict(gate=g, name=called(l), **self.odds(GRADES[l["step"] - 1]["dc"], True)) for g, l in won.items()]
        few = "First win three fights with the same Lots in the same gates." if f.get("wins", 0) < 3 else None
        rows = [self.row("write", "Begin a page", few or ("" if len(won) >= 3 else "It takes three Lots that are no flags."), asks="gates:3", price="Ten days and three Lots", win="A diagram of your own, for no CP and for ever.",
                         lose="The three Lots are gone.", words="The best of the three Lots sets the DC.")]  # fmt: skip
        for name, d in f["known"].items():
            if 3 <= len(d.get("lots", ())) < 9:
                free = [g for g in won if g not in d["lots"]]
                rows.append(self.row("write", f"Two more Lots for {name}", few or ("" if len(free) >= 2 else "You need two more Lots that have won three fights."), args=dict(name=name), asks="gates:2", gates=free,
                                     price="Ten days and two Lots", win=f"A page with {some(len(d['lots']) + 2, 'Lot')}.", lose="The two Lots are gone. The page stays as it is.", **self.odds(d["dc"] + 3, True)))  # fmt: skip
        return dict(gates=gates, rows=rows)

    # Veins, great works, people

    def vein_page(self, place, v):
        f = self.f
        if not v["step"]:
            return dict(place=place, known=True, words="No vein lies here.", acts=[])
        size = RULES["vein_sizes"][v["step"] - 1]
        if not v.get("found"):
            return dict(place=place, known=False, words="Something is down there.", acts=[self.row("vein", "Look again", args=dict(place=place, action="survey"), price="A day", **self.odds(size["dc"]))])
        page = dict(place=place, known=True, size=size["name"], phase=v["phase"], virtue=v["virtue"], acts=[], so_far=[v["told"]] if "told" in v else [])
        if v.get("cut"):
            return dict(page, words="Torn out. The ground is dead.")
        at = dict(place=place)
        if "income" in v:
            row = RULES["vein_visitors"][v["visitor"]]
            half, whole = f"{v['income'] // 2} AP this month", f"{v['income']} AP this month"
            choices = [(True, row["accept"], half), (False, row["refuse"], whole)] if "accept" in row else [(False, "Share out the month", whole)]
            page["acts"] = [self.row("vein", title, "", args=dict(at, action="settle", accept=yes), gives=gives, asks="sleepers") for yes, title, gives in choices]
        else:
            if "tapped" in v:
                page["acts"].append(self.row("vein", "See who came", args=dict(at, action="month"), gives=f"{size['ap_month'] // (2 if v.get('shared') else 1)} AP for up to five sleepers"))
            else:
                page["acts"].append(self.row("vein", "Tap it", args=dict(at, action="tap"), price="Seven days", win=f"{size['ap_month']} AP every month.", lose="A month until you can try again, and somebody may notice.", **self.odds(size["dc"], True)))
            bend = self.no("vein", **at, action="bend", destination="…")
            page["acts"].append(self.row("vein", "Bend it", bend, args=dict(at, action="bend"), asks="destination", price="Ninety days", win=f"It moves up to {size['bend_miles']} miles.", lose="Ninety days, and it lies where it lay.", **self.odds(size["dc"] + 3, True)))
            page["acts"].append(self.row("vein", "Cut it out", args=dict(at, action="cut"), price="One night", win=f"{size['lss_cut']:,} LSS. Then no kind gate touches you any more, in no array.", lose="A night.", **self.odds(size["dc"], True)))
        left = v.get("due", f["day"]) - f["day"]
        words = f"Tapped. The month is over in {some(left, 'day')}." if left > 0 else "Tapped. The month is over." if "tapped" in v else "It runs free."
        return dict(page, words=words)

    def works_page(self):
        f, rows = self.f, []
        for kind, plan in RULES["projects"].items():
            if self.has(plan["talent"]):
                price = f"{plan['parts']}, {plan['gt']:,} GT or {plan['lss']} LSS, {'a year' if plan['days'] == 365 else some(plan['days'], 'day')}"
                star = [dict(star=key, words=words) for key, words in RULES["astrolabe"].items()] if plan["gt"] == 5000 and self.has("star_vein_astrolabe") else []
                rows.append(self.row("build", kind, "", args=dict(kind=kind), price=price, words="Take the Core and the Anchors off yourself.", asks="place", star=star, city=plan["gt"] == 5000 and self.rank >= 7))
        going = [dict(name=w["kind"], place=w["place"], words=f"{some(w['done'] - f['day'], 'day').capitalize()} to go.") for w in f.get("works", ())]
        return dict(acts=rows, going=going, standing=[dict(name=a["kind"], place=place) for place, a in f.get("arrays", {}).items()])

    def body_page(self):
        """What the trade has done to the master."""
        f, home = self.f, {s.get("lodged") for s in self.f["sites"].values()}
        lines = [dict(name=f"{g['name']} lives in you", gives=g["gives"], costs=g["costs"]) for g in RULES["lodged_gates"] if g["name"] in home]
        for p in f.get("payments", ()):
            over = p["ask"] == 1 and p["cl"] < self.cl or p["ask"] == 6 and f["day"] - p["day"] >= 365
            if not over:
                lines.append(dict(name=f"You gave a flag {RULES['requests'][p['ask'] - 1]['name'].lower()}", gives=None, costs=RULES["requests"][p["ask"] - 1]["price"]))
        if f.get("dead"):
            lines.append(dict(name="You cut a vein", gives=None, costs="No kind gate touches you, in no array. Bend a vein of the same size back into the ground you killed."))
        if f.get("debt"):
            lines.append(dict(name="You owe a stake", gives=None, costs="You stand one rank lower until you pay.", act=self.row("settle", "Pay it", args=dict(paid=True))))
        return lines

    def game_page(self):
        game = self.f.get("game")
        if not game:
            return None
        acts = []
        if "turn" not in game:
            acts = [self.row("squares", "You begin", "", args=dict(first=0), paint=game["paint"]), self.row("squares", "They begin", "", args=dict(first=1), paint=game["paint"])]
        elif "winner" not in game and game["turn"]:
            acts = [self.row("squares", "See what they lay", "")]
        elif game.get("winner") == 1 and not self.f.get("debt"):
            acts = [self.row("settle", "Pay", args=dict(paid=True)), self.row("settle", "Don't pay", args=dict(paid=False))]
        words = "Say who begins." if "turn" not in game else ("You have won." if not game["winner"] else "You have lost.") if "winner" in game else "It is their turn." if game["turn"] else "Lay a stone." if any(game["board"]) else "Lay your first stone in the middle."
        return dict(board=game["board"], hands=game["hands"], stakes=game["stakes"], mine=sum(s[0] == 0 for s in game["board"] if s), turn=game.get("turn"), winner=game.get("winner"), words=words, acts=acts)

    # Everything

    def view(self):
        f = self.f
        ranks = [dict(number=i, name=fo.title(i), deed=row["deed"], opens=row["opens"]) for i, row in enumerate(RULES["ranks"], 1)]
        head = dict(rank=dict(now=ranks[self.rank - 1] if self.rank else None, next=ranks[self.rank] if self.rank < 9 else None))
        if "set" not in f:
            lost = "Your flags are gone. Whoever has them will be asked whose they are." if "day" in f else None
            kinds = [dict(kind="flags", words="You set Combat Arrays 30 ft further away."), dict(kind="plate", words=f"When you Pulse, the whole array may move {10 if self.cl >= 10 else 5} ft."), dict(kind="pegs", words="A Prepared Array takes you a minute, and your gates are 2 harder to read.")]
            return dict(head, set=None, words=lost, acts=[self.row("take_up", s["name"], "", args=dict(index=i)) for i, s in enumerate(f.get("sets", ()))] if lost else [self.row("kit", "Take your first flags", "", asks="set", kinds=kinds)])
        r = self.array(f["arrangement"])
        busy, closed = "raid" in f, [place for place, s in f["sites"].items() if "born" in s and not s.get("robbed") and not s.get("owned")]
        acts = [
            self.row("rest", "Rest for an hour", "", gives="Diagrams you have laid are ready again." if f.get("spent") else None),
            self.row("rest", "Sleep", "", args=dict(long=True), gives="Torn flags are whole again." if f.get("torn") else None),
            self.row("advance", "Work for a month", "You are in the middle of something." if busy else "" if self.rank else "Nobody hires you yet.", args=dict(days=30, paid=True), gives=f"{5 * self.rank ** 2} GT" if self.rank else None),
            self.row("vein", "Look for a vein", "", args=dict(action="survey"), asks="place", price="A day"),
            self.row("enter", "Go back into a standing array", "" if closed else "You know of none that is still closed.", asks="place", places=closed),
        ]
        if self.has("stand_where_i_tell_you"):
            acts.append(self.row("drill", "Drill your people", "", asks="people", price="A day" if self.has("drillmaster") else "Seven days"))
        if self.has("the_sky_is_a_lid"):
            acts += [self.row("sky", c, args=dict(choice=c, lands=["…", "…"]), price="A year, once in your life", asks="lands" if c == "Turn it" else None) for c in RULES["sky"]]
        return dict(
            head, day=f["day"], set=self.flags_page(), array=self.array_page(), panel=self.panel(), pages=self.pages_page(r), acts=acts, drilled=f["drilled"],
            veins=[self.vein_page(place, v) for place, v in f["veins"].items()], works=self.works_page(), body=self.body_page(), game=self.game_page(),
            lots=[dict(index=i, name=l["name"], weight=weight(l), kind=filled(VIRTUE[l["virtue"]]["kind_effect"], weight(l)), unkind=filled(VIRTUE[l["virtue"]]["unkind_effect"], weight(l)), lasts=some(l["expires"] - f["day"], "day") if "expires" in l else None) for i, l in enumerate(self.record["lots"])],
            sites={k: dict(radius=60 + 10 * ((f["day"] - s["born"]) // 365), grade=LOT_GRADES[s["step"] - 1], lodged=s.get("lodged"), lost=[p["name"] for p in s.get("lost", ())], owned=bool(s.get("owned"))) for k, s in f["sites"].items() if "born" in s},
        )  # fmt: skip


def view(record, sheet, open_book=False):
    """The whole Formations page. ``open_book``: show also what the character has not found (at the table, not in the Story)."""
    return Page(record, sheet, open_book).view()


def offers(record, sheet, place, open_book=False):
    """What each Lot on the shelf would do in ``place``: a gate by its name, ``Eye``, ``flag`` (to be eaten) or ``spirit`` (the
    monthly Lot). A gate also asks the flags that have eaten: those rows have ``flag`` instead of ``index``."""
    return Page(record, sheet, open_book).offers(place)
