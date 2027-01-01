"""The formation master between fights: flags, buried Lots, pages, veins, other people's arrays.

An act takes ``(record, sheet, dice, **choice)``, changes the record and returns a receipt; what is not possible raises
ValueError with the reason in words. What the screen shows is in formations_page.py. The second half of this module is the
compass, which a fight reads too. Distances on the compass are in cells."""

from collections import Counter
from pathlib import Path
import json
import re

from .lots import GRADES as LOT_GRADES, PHASES, QUALITIES, breaks, feeds

RULES = json.loads((Path(__file__).parents[1] / "rules/formations.json").read_text())
GATES = [g["name"] for g in RULES["gates"]]
VIRTUES = [v["virtue"] for v in RULES["virtues_in_gates"]]
KIND = ("Rest", "Life", "Open")
GRADES = RULES["standing_grades"]
DAMAGE = dict(zip(PHASES, ("PIERCING", "FIRE", "BLUDGEONING", "SLASHING", "COLD")))
LASTS = (7, 30, 90, 365)  # days in the ground, Common to Very Rare
SOLD_FROM = (2, 3, 6, 8, 10)  # the rank from which a page of each grade is for sale; nobody sells the last
DEEDS = [
    ("two",),
    ("higher",),
    ("fed", "read"),
    ("four",),
    ("written",),
    ("taken",),
    ("stood",),
    ("dragon",),
    ("legendary", "master"),
]

# ---- words

SMALL = "no one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()


def spoken(n):
    for size, word in ((1000, "thousand"), (100, "hundred")):
        if n >= size:
            return f"{spoken(n // size)} {word}" + (f" {spoken(n % size)}" if n % size else "")
    return SMALL[n] if n < 20 else TENS[n // 10 - 2] + (f"-{SMALL[n % 10]}" if n % 10 else "")


def some(n, thing):
    return f"{spoken(n)} {thing}{'s' * (n != 1)}"


def listed(names):
    names = list(names)
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def tell(*sentences):
    return re.sub(r"(^|[.?] )([a-z])", lambda m: m[1] + m[2].upper(), " ".join(s for s in sentences if s))


def named(l):
    """A Lot as a list names it."""
    return f"{LOT_GRADES[l['step'] - 1]} {l['phase']} · {l['virtue']}"


def _made(phase, virtue):
    """The name of a Lot that is nothing but its Phase and its Virtue."""
    return f"{phase} Lot that {virtue.lower()}"


def called(l, new=False):
    """A Lot as one says it: "the Rare Fire Lot that kills"."""
    if l["name"] != _made(l["phase"], l["virtue"]):
        return l["name"]
    grade = LOT_GRADES[l["step"] - 1]
    return f"{('an' if grade[0] == 'U' else 'a') if new else 'the'} {grade} {l['name']}"


def title(level):
    return RULES["ranks"][level - 1]["name"].split(". ")[1]


# ---- the master


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def rank(f):
    earned = next((i for i, needs in enumerate(DEEDS) if not set(needs) <= set(f.get("deeds", []))), 9)
    return max(0, earned - bool(f.get("debt")))


def _earn(f, deed):
    """A deed is done. Says so if it brings a rank."""
    before = rank(f)
    if deed not in f.setdefault("deeds", []):
        f["deeds"].append(deed)
    return f"People have begun to call you {title(rank(f))}." if rank(f) > before else ""


def witness(record, sheet, dice, *, deed):
    f = record["formations"]
    said = _earn(f, deed)
    return dict(message=said or "There were witnesses, and they will remember it.", rank=rank(f))


def stats(sheet):
    who = sheet["identity"]
    key = next(
        a["modifier"]
        for a in sheet["ability_scores_and_statistics"]["abilities"]
        if a["ability"] == who["key_ability"]
    )
    return who["cultivation_level"], who["proficiency_bonus"], key


def has(sheet, feature):
    talents = sheet.get("aspects_and_talents", {})
    return any(
        feature in key.replace("-", "_")
        for field in ("learned_talent_record_ids", "cultivation_insight_record_ids")
        for key in talents.get(field, [])
    )


def capacity(sheet):
    cl = stats(sheet)[0]
    return min(
        9,
        1
        + sum(cl >= threshold for threshold in (5, 5, 10, 10, 15, 15, 20, 21))
        + has(sheet, "something_in_the_ground"),
    )


def check(sheet, dice, dc):
    _, pb, key = stats(sheet)
    (die,) = dice(1, 20)
    total = die + pb + key
    return dict(die=die, bonus=pb + key, total=total, dc=dc, success=total >= dc)


def lot(step, phase, virtue):
    return dict(name=_made(phase, virtue), step=step, phase=phase, virtue=virtue, temper=0, quality="Normal")


def random_lot(step, dice):
    return lot(step, PHASES[dice(1, 5)[0] - 1], VIRTUES[dice(1, 12)[0] - 1])


def weight(l):
    return 2 * l["step"] + QUALITIES.index(l["quality"]) - 1 + l.get("extra_weight", 0)


def eaten(f):
    """The flags that are a Lot for life: {flag: Lot}."""
    return {key: l for key, l in f["set"]["flags"].items() if l}


def kit(record, sheet, dice, *, name, kind, phase, virtue, material="", pattern=""):
    _need("day" not in record.get("formations", {}), "You already have your flags.")
    record.setdefault("formations", {}).update(
        set=dict(name=name, kind=kind, material=material, flags={}),
        pattern=pattern,
        day=0,
        sites={},
        veins={},
        pages=[],
        known={},
        ready=[],
        arrangement={},
        drilled=[],
    )
    record["lots"].append(lot(1, phase, virtue))
    return dict(message=f"The set is yours, and you call it {name}. With it comes {called(record['lots'][-1], True)}.")


# ---- time


def advance(record, sheet, dice, *, days, paid=False):
    """Days go by. ``paid``: they were paid work."""
    f = record["formations"]
    f["day"] += days
    day, said = f["day"], [f"{some(days, 'day')} go{'es' * (days == 1)} by."]
    gt = days // 30 * 5 * rank(f) ** 2 if paid else 0
    if gt:
        said.append(f"Your work brings you {some(gt, 'gold tael')}.")
    spirit = f.get("set", {})
    if spirit.get("spirit"):
        before, spirit["hungry"] = spirit.get("hungry", 0), max(0, day - spirit["treated"]) // 30
        if spirit["hungry"] > before:
            said.append("The one who lives in your flags is hungry, and sulks." if spirit["hungry"] < 3 else "The one who lives in your flags has gone hungry for too long. Next time it will help itself.")
    stale = [l for l in (*record["lots"], *f["arrangement"].values()) if l.get("expires", day + 1) <= day]
    if stale:
        said.append(f"{some(len(stale), 'Lot')} you had buried {'has' if len(stale) == 1 else 'have'} worn out.")
        record["lots"][:] = [l for l in record["lots"] if l not in stale]
        f["arrangement"] = {g: l for g, l in f["arrangement"].items() if l not in stale}
    for place, v in f["veins"].items():
        if v.get("due", day + 1) <= day and "income" not in v:
            said.append(f"A month is over at your vein. Somebody may have noticed it. That is the one at {place}.")
        if v.get("tapped") is not None and v["step"] == 4 and day - v["tapped"] >= 366:
            said.append(_earn(f, "dragon"))
    for work in [w for w in f.get("works", ()) if w["done"] <= day]:
        f["works"].remove(work)
        f.setdefault("arrays", {})[work["place"]] = dict(kind=work["kind"], star=work["star"])
        said.append(f"The {work['kind']} at {work['place']} stands.")
    return dict(message=tell(*said), gt=gt, days=days, events=said[1:])


def rest(record, sheet, dice, *, long=False):
    """A rest is over: pages, the Life Gate and what Feeds are fresh again, and after a long one the torn flags are mended."""
    f = record["formations"]
    f.pop("spent", None)
    home = {s.get("lodged") for s in f["sites"].values()}
    hours = (2 if "Rest" in home else 8) + 2 * ("Fright" in home) if long else 1
    torn = f.pop("torn", []) if long else []
    return dict(
        message=tell(
            ("You sleep." if hours == 8 else f"You sleep for {some(hours, 'hour')}.") if long else "You rest for an hour.",
            "Somebody called your name half the night." if long and "Fright" in home else "",
            f"By morning {some(len(torn), 'torn flag')} {'is' if len(torn) == 1 else 'are'} whole again." if torn else "",
        ),
        hours=hours,
    )


def _sleepless(record, sheet, dice, step, dc, days, place, party):
    """Work that takes a night or longer: on a natural 1 it is lost, and the ground keeps itself."""
    f = record["formations"]
    advance(record, sheet, dice, days=days)
    result = dict(check(sheet, dice, dc), days=days)
    if result["die"] == 1:
        if not party:
            saves = {
                a["ability"].lower(): a["modifier"] for a in sheet["ability_scores_and_statistics"]["abilities"]
            }
            party = [dict(name=sheet["identity"].get("name", "You"), **saves)]
        gate = RULES["lodged_gates"][dice(1, 8)[0] - 1]
        f["sites"][place] = dict(step=max(step, 2), born=f["day"], lost=[], lodged=gate["name"])
        _stand_before(f, dice, place, party, escape=True)
        result.update(success=False, ground=place, radius=60, lodged=gate, lost=tell(
            "The work is lost. Somewhere near you a gate opens, and you haven't opened one.",
            "The ground has closed into eight doors, and you are in the middle of it with everybody who was near.",
            "One of its gates will go home with you.",
        ))
    return result


# ---- other people's arrays


def _ring(s, n, dice):
    """The nth ring of a standing array. Nobody knows how it lies until somebody stands before it."""
    rings = s.setdefault("rings", [])
    if len(rings) < n:
        rings.append(
            dict(facing=dice(1, 8)[0] - 1, backwards=s["step"] >= 3 and dice(1, 6)[0] <= 2, read=False, known={}, seen=[])
        )
    return rings[n - 1]


def _stand_before(f, dice, place, party, escape=False):
    _ring(f["sites"][place], 1, dice)
    f["raid"] = dict(place=place, party=party, ring=1, escape=escape, log=[])


def raid(f):
    """(the raid, the standing array, what its grade means, the ring before you or None at the Eye)"""
    r = f["raid"]
    s = f["sites"][r["place"]]
    g = GRADES[s["step"] - 1]
    return r, s, g, s["rings"][r["ring"] - 1] if r["ring"] <= g["rings"] else None


def through(ring, right):
    return GATES[(ring["facing"] + (right if ring["backwards"] else -right)) % 8]


def enter(record, sheet, dice, *, place, party, step=None, escape=False):
    f = record["formations"]
    s = f["sites"].setdefault(place, dict(step=step))
    _need(not s.get("robbed"), "That array has closed for good.")
    _need(not s.get("owned"), "It is yours. It lets you in.")
    party = [p for p in party if s.get("ran", {}).get(p["name"]) != f["day"]]
    _need(party, "Nobody of you will go in there again today.")
    _stand_before(f, dice, place, party, escape)
    return dict(message="You stand before eight doors, and they all look alike.")


def leave(record, sheet, dice):
    f = record["formations"]
    _need(not f["raid"]["escape"], "You are in the middle of it. The only way out is through the rings.")
    del f["raid"]
    return dict(message="You turn round and go home. The doors stay as they are.")


def read(record, sheet, dice):
    f = record["formations"]
    r, s, g, ring = raid(f)
    _need(ring, "There are no doors left to read.")
    _need(not ring["read"], "You have read this ring once. It doesn't say more.")
    ring["read"] = True
    result = check(sheet, dice, g["dc"])
    margin, told = result["total"] - g["dc"], None
    if margin >= 0:
        told = GATES[ring["facing"]]
        _earn(f, "read")
        if margin >= 5:
            ring["known"]["backwards"] = ring["backwards"]
    elif margin <= -5 and not has(sheet, "tomb_opener"):
        told = GATES[(ring["facing"] + dice(1, 7)[0]) % 8]
    if told:
        ring["known"].setdefault("0", told)
    message = tell(
        "You study the doors for an hour.",
        f"The one in front of you is {told}." if told else "They still look alike.",
        f"The order runs on to your {'right' if ring['backwards'] else 'left'}." if "backwards" in ring["known"] else "",
    )
    r["log"].append(message)
    return dict(message=message, hours=1, known=ring["known"].copy(), secret=result)


def _touched(f, sheet, dice, gate):
    """A gate of a standing array touches everybody who goes along: (what it did to whom, the sentences)."""
    r, s, g, _ = raid(f)
    rows, me = [], sheet["identity"].get("name")
    save = RULES["gates"][GATES.index(gate)]["save"]
    n, sides = g["dice"]
    for person in r["party"][:]:
        row = dict(name=person["name"])
        rows.append(row)
        if gate == "Life" and not person.get("life"):
            person["life"] = True
            row["healing"] = sum(dice(n, sides))
            if "hp" in person:
                person["hp"] = min(person.get("maximum_hp", float("inf")), person["hp"] + row["healing"])
        if gate == "Rest":
            row["temporary_hp"] = stats(sheet)[1]
        if gate in KIND or gate == "View":
            continue
        total = dice(1, 20)[0] + person[save]
        failed = total < g["save_dc"]
        row.update(save=total, dc=g["save_dc"], failed=failed)
        if gate in ("Death", "Harm"):
            row["damage"] = sum(dice(n * (2 if gate == "Death" else 1), sides)) // (1 if failed else 2)
            if "hp" in person:
                person["hp"] -= row["damage"]
                if person["hp"] <= 0:
                    row["fell"] = True
                    if "lost" in s:
                        s["lost"].append(person)
                        r["party"].remove(person)
        elif gate == "Fright" and failed:
            r["party"].remove(person)
            s.setdefault("ran", {})[person["name"]] = f["day"]
            row["outside_until_tomorrow"] = True

    def who(test):
        return listed("you" if p["name"] == me else p["name"] for p in rows if test(p))

    worst, lightly, fell = who(lambda p: p.get("failed")), who(lambda p: p.get("failed") is False), who(lambda p: p.get("fell"))
    said = [RULES["gates"][GATES.index(gate)]["line"]]
    if gate == "Life" and who(lambda p: "healing" in p):
        said.append(f"It closes wounds on {who(lambda p: 'healing' in p)}.")
    elif gate in ("Death", "Harm"):
        said += [worst and f"It hurts {worst} badly.", lightly and f"It only grazes {lightly}."]
        if fell:
            said.append(f"It keeps {fell}. They are not dead, and they will not get older until somebody takes the Eye." if "lost" in s else f"It leaves {fell} on the ground.")
    elif gate == "Block":
        said.append(f"It holds {worst}, and an hour goes by before you are all through." if worst else "You get through all the same.")
    elif gate == "Fright":
        run = "run" if " and " in worst or worst == "you" else "runs"
        said.append(f"{worst[:1].upper()}{worst[1:]} {run} all the way out, and won't come in again before tomorrow." if worst else "Nobody answers.")
    return dict(gate=gate, party=rows, hours=int(gate == "Block" and bool(worst))), said


def door(record, sheet, dice, *, right):
    """Go through one of the eight doors, counted from the one in front of you to the right."""
    f = record["formations"]
    r, s, g, ring = raid(f)
    _need(ring, "There are no doors left. You are at the Eye.")
    gate = through(ring, right)
    result, said = _touched(f, sheet, dice, gate)
    ring["known"][str(right % 8)] = gate
    ring["seen"] = [*ring["seen"], str(right % 8)]
    if gate == "View":
        ring["known"] = {str(i): through(ring, i) for i in range(8)} | {"backwards": ring["backwards"]}
        ring["seen"] = [str(i) for i in range(8)]
        said.append("You see how this whole ring lies, and choose again.")
    if not r["party"]:
        del f["raid"]
        said.append("Nobody of you is left in there.")
    elif gate in KIND:
        r["ring"] += 1
        if r["ring"] <= g["rings"]:
            _ring(s, r["ring"], dice)
            said.append("Behind it are eight more doors.")
        elif r["escape"]:
            del f["raid"]
            result.update(escaped=True)
            said.append("Behind it is the open country, and you are out.")
        else:
            result.update(eye=True)
            said.append("Behind it is the Eye.")
    elif gate != "View":
        said.append("This was no way in, but now you know its name.")
    message = tell(*said)
    r["log"].append(message)
    return dict(result, message=message)


def eye(record, sheet, dice, *, act, leave=False):
    """``act``: close, rob or take. ``leave``: what this ground once sent home with you stays here."""
    f = record["formations"]
    r, s, g, ring = raid(f)
    _need(not ring, "First you have to reach the Eye.")
    if s.get("last") != f["day"]:
        s.update(last=f["day"], tries=0)
    _need(s["tries"] < 1 + has(sheet, "tomb_opener"), "You have had your try. Come back to it tomorrow.")
    s["tries"] += 1
    result = check(sheet, dice, g["dc"] + {"close": 0, "rob": 3, "take": 6}[act])
    if not result["success"]:
        touched, said = _touched(f, sheet, dice, "Death")
        result.update(touched)
        said.insert(0, "The Eye looks back at you.")
        if result["total"] <= result["dc"] - 5 or not r["party"]:
            s["rings"] = []
            del f["raid"]
            result.update(outside=True, recognized=True)
            said.append("You stand outside again. Every ring has been shuffled, and whoever owns the place knows your face.")
        message = tell(*said)
        r["log"].append(message)
        return dict(result, message=message)
    del f["raid"]
    if act == "rob":
        loot = [random_lot(s["step"], dice) for _ in range(dice(1, 4)[0])]
        record["lots"].extend(loot)
        s["robbed"] = True
        page = None
        if dice(1, 6)[0] == 6:
            pages = [name for name, d in RULES["diagrams"].items() if d["step"] == min(s["step"], 5)]
            page = pages[dice(1, len(pages))[0] - 1]
            f["pages"].append(page)
        result.update(lots=loot, page=page, message=tell(
            f"The array closes for good. You dig up {listed(called(l, True) for l in loot)}.",
            page and f"The Eye was wrapped in a page. It is called {page}.",
        ))
    elif act == "take":
        s["owned"] = True
        back = s.pop("lost", [])
        said = ["The Eye is yours. It touches whom you tell it to touch."]
        if back:
            said.append(f"{listed(p['name'] for p in back)} walk{'s' * (len(back) == 1)} out of a door, not a day older.")
        if leave and "lodged" in s:
            said.append(f"You leave {s.pop('lodged')} where it came from, and go home lighter.")
        if s["step"] >= 4:
            said.append(_earn(f, "taken"))
        result.update(released=back, message=tell(*said))
    else:
        result.update(hours=1, message="The array falls asleep for an hour. Everybody can walk through, in both directions.")
    return result


# ---- the flags


def _ash(f, key):
    """A flag is gone for good, and with it what was given to it in a name."""
    f["set"]["flags"][key] = None
    f["arrangement"] = {g: l for g, l in f["arrangement"].items() if l.get("flag") != key}
    freed = [p for p in f.get("payments", ()) if p["flag"] == key and p["ask"] == 2]
    for p in freed:
        f["payments"].remove(p)
    return "And you remember whose name it was." if freed else ""


def _fed(f, key, l, phase):
    """The flag is this Lot from now on. Three of them wake the one who lives in the set."""
    spirit = f["set"]
    spirit["flags"][key] = l
    said = [f"The flag is {called(l)} now, for the rest of your life."]
    counts = Counter(x["phase"] for x in eaten(f).values())
    if sum(counts.values()) >= 3 and not spirit.get("spirit"):
        most = [p for p in PHASES if counts[p] == max(counts.values())]
        spirit.update(spirit=phase if phase in most else most[0], treated=f["day"], hungry=0)
        said.append(f"It is the third, and the set opens its eyes. {RULES['spirits'][spirit['spirit']]['wakes']}")
    return [*said, _earn(f, "fed")]


def feed(
    record, sheet, dice, *, index=None, flag=None, action="stay", payment="", phase=None, place="Camp", party=None
):
    """One night of a feeding. ``index``: the Lot that begins it. ``action``: stay, pay (what the flag asked for; ``payment``
    says whose name, which treasure, what secret) or pull. ``phase``: who wakes, if the flags have eaten two Phases alike."""
    f = record["formations"]
    if index is not None:
        flags = f["set"]["flags"]
        free = [i for i in range(capacity(sheet)) if str(i) not in flags]
        _need("feeding" not in f, "One flag is in the ground already.")
        _need(free, "None of your flags is hungry. You have as many as your arrays take Lots.")
        _need(record["lots"][index]["step"] >= 2, "A flag doesn't eat anything Common.")
        f["feeding"] = dict(flag=str(free[0] if flag is None else flag), lot=record["lots"].pop(index), night=0, log=[])
    job = f["feeding"]
    l, key, n = job["lot"], job["flag"], job["night"] + 1
    if action == "pull":
        _need(job["night"], "It hasn't eaten yet.")
        del f["feeding"]
        return dict(message=tell("You pull the flag out of the ground.", *_fed(f, key, l, phase)), weight=weight(l))
    years = 0
    said = [f"You bury {called(l)} together with a flag at dusk, and stay awake beside them."] if n == 1 else []
    if n == 3:
        if "ask" not in job:
            job["ask"] = dice(1, 6)[0]
            request = RULES["requests"][job["ask"] - 1]
            message = f"On the third night the flag asks for something. {request['asks']}"
            job["log"].append(message)
            return dict(request=request, message=message)
        if action == "pay":
            cost = dict(ask=job["ask"], payment=payment, flag=key, day=f["day"], cl=stats(sheet)[0])
            if job["ask"] == 1:
                cost["max_hp"] = -2 * stats(sheet)[1]
            years = int(job["ask"] == 3)
            f.setdefault("payments", []).append(cost)
            l["extra_weight"] = 2 + l.get("extra_weight", 0)
            said.append(RULES["requests"][job["ask"] - 1]["paid"])
        else:
            said.append("You shake your head, and the flag says nothing.")
    result = _sleepless(record, sheet, dice, l["step"], GRADES[l["step"] - 1]["dc"] + 3 * (n - 1), 1, place, party or [])
    result.update(years_lost=years)
    if not result["success"]:
        del f["feeding"]
        burned = result["total"] <= result["dc"] - 10
        said.append("The flag spits the Lot out as ash" + (", and burns with it." if burned else "."))
        if burned:
            said.append(_ash(f, key))
            result.update(burned=True)
        return dict(result, message=tell(*said, result.pop("lost", "")))
    job["night"] = n
    l["extra_weight"] = l.get("extra_weight", 0) + int(n > 1)
    said.append(("The first night is over, and the flag has eaten.", "The second night is over. The flag has grown heavier.", "The third night is over. The flag has grown heavier.", "The fourth night is over, and no flag eats more than that.")[n - 1])
    job["log"].append(tell(*said))
    if n == 4:
        del f["feeding"]
        said += _fed(f, key, l, phase)
    return dict(result, message=tell(*said), weight=weight(l), next_dc=result["dc"] + 3 if n < 4 else None)


def mend(record, sheet, dice, *, flag):
    """A new flag for one that burned."""
    flags = record["formations"]["set"]["flags"]
    _need(str(flag) in flags and flags[str(flag)] is None, "Only a burned flag needs replacing.")
    del flags[str(flag)]
    return dict(gt=-200, message="You pay two hundred gold taels for a new flag. It has never eaten.")


def burn(record, sheet, dice, *, flag):
    """Only fire and a week of work destroy a flag for good."""
    f = record["formations"]
    _need(str(flag) in eaten(f), "This flag has never eaten. There is nothing in it to burn.")
    advance(record, sheet, dice, days=7)
    return dict(days=7, message=tell("It takes a week and a great deal of wood, and then the flag is gone.", _ash(f, str(flag))))


def treat(record, sheet, dice, *, index):
    """The monthly Lot of the one who lives in the flags."""
    f = record["formations"]
    spirit, l = f["set"], record["lots"][index]
    _need(spirit.get("spirit"), "Nobody lives in your flags yet.")
    _need(feeds(l["phase"], spirit["spirit"]), f"It doesn't eat {l['phase']}.")
    record["lots"].pop(index)
    spirit.update(hungry=0, treated=f["day"])
    return dict(message=f"The one who lives in your flags eats {called(l)}, and is content for a month.")


def lose(record, sheet, dice):
    """Somebody has taken the set. The receipt holds it for whoever has it now."""
    f = record["formations"]
    gone = f.pop("set")
    gone.setdefault("owner", sheet["identity"].get("name", ""))
    f["arrangement"] = {g: l for g, l in f["arrangement"].items() if "flag" not in l}
    f.pop("torn", None)
    return dict(set=gone, message=f"Your flags are gone. Whoever has {gone['name']} now will be asked whose it is, and it will tell.")


def gain(record, sheet, dice, *, set):
    """A set of flags comes to you, your own or somebody else's."""
    f = record["formations"]
    mine = set.get("owner") == sheet["identity"].get("name", "")
    got = {k: v for k, v in set.items() if k != "owner" or not mine}
    if "set" in f:
        f.setdefault("sets", []).append(got)
    else:
        f["set"] = got
    return dict(message=f"{got['name']} is yours again." if mine else f"You have {got['name']} now. It works for you, but it isn't yours, and it tells anybody who asks.")


def take_up(record, sheet, dice, *, index):
    """Carry another of the sets you have."""
    f = record["formations"]
    _need("feeding" not in f, "One of your flags is still in the ground.")
    f["arrangement"] = {g: l for g, l in f["arrangement"].items() if "flag" not in l}
    f["set"], f["sets"][index] = f["sets"][index], f["set"]
    f.pop("torn", None)
    return dict(message=f"You roll up {f['sets'][index]['name']} and take {f['set']['name']}.")


# ---- Lots in the ground


def _borne(f, key):
    """A flag as a Lot of an array: somebody else's weighs less for you."""
    l = f["set"]["flags"][key]
    less = dict(extra_weight=l.get("extra_weight", 0) - 2) if "owner" in f["set"] else {}
    return dict(l, flag=key, **less)


def arranged(record, lots={}, flags={}, clear=()):
    """The arrangement with these gates changed and every other left as it is. Lots are still on the shelf."""
    f = record["formations"]
    moved = {str(i) for i in flags.values()}
    new = {g: l for g, l in f["arrangement"].items() if g not in clear and l.get("flag") not in moved}
    new |= {g: _borne(f, str(i)) for g, i in flags.items()}
    new |= {g: record["lots"][i] for g, i in lots.items()}
    return new


def arrange(record, sheet, dice, *, lots={}, flags={}, clear=(), on_vein=None):
    """Bury Lots ({gate: place on the shelf}) and flags ({gate: flag}), or dig gates out again. ``on_vein``: the vein your
    next arrays stand on ("" for none)."""
    f = record["formations"]
    new, room = arranged(record, lots, flags, clear), capacity(sheet)
    _need(len(new) <= room, f"Your arrays take {some(room, 'Lot')} and no more.")
    _need("Eye" not in new or len(new) == 9, "Only the ninth Lot goes under the Eye.")
    back = [l for g, l in f["arrangement"].items() if "flag" not in l and new.get(g) is not l]
    for l in (record["lots"][i] for i in lots.values()):
        l.pop("seems", None)
        if l["step"] <= 4:
            l.setdefault("expires", f["day"] + LASTS[l["step"] - 1] * (1 + has(sheet, "mud_on_the_knees")))
    buried = {id(l) for l in new.values()}
    record["lots"][:] = [l for l in record["lots"] if id(l) not in buried] + back
    f["arrangement"] = new
    if on_vein is not None:
        f["on_vein"] = on_vein
    quick = has(sheet, "mud_on_the_knees")
    changed = [f"{called(new[g])} lies under {'the Eye' if g == 'Eye' else g}." for g in (*lots, *flags)]
    out = [f"You dig up what was under {listed(clear)}."] if clear else []
    return dict(
        message=tell(*out, *changed, "It takes you a minute." if quick else "It takes you an hour, and your knees are wet."),
        minutes=1 if quick else 60,
    )


def taste(record, sheet, dice, *, index):
    """Mud on the Knees: the five facts of any Lot."""
    _need(has(sheet, "mud_on_the_knees"), "You don't know how to taste a stone.")
    l = record["lots"][index]
    l.pop("seems", None)
    temper = {2: "hot", 1: "warm", 0: "even", -1: "cool", -2: "cold"}[l["temper"]]
    return dict(message=f"You put it on your tongue. It is {LOT_GRADES[l['step'] - 1]} {l['phase']}, {temper}, {l['quality'].lower()}, and it {l['virtue'].lower()}.")


# ---- pages


def diagram(record, sheet, dice, *, action, name="", names=(), page=None):
    """``action``: buy, find, learn, ready (``names``: all that you keep) or exchange (``name`` for one of ``names``).
    ``page``: somebody else's own diagram, as their record has it."""
    f = record["formations"]
    if action == "exchange":
        _need(rank(f) >= 5, "Nobody writes letters to you yet. That begins with the fifth rank.")
        _need(f.get("exchange", -365) + 365 <= f["day"], "You have had your letter for this year.")
        (other,) = names
        _need(f["known"][name]["step"] == RULES["diagrams"][other]["step"], "They want a page of the same grade.")
        f["pages"].append(other)
        f["exchange"] = f["day"]
        return dict(message=f"You send {name} by letter, and after some weeks {other} comes back.")
    if action == "ready":
        _need(len(names) <= rank(f), f"At your rank you keep {some(rank(f), 'diagram')} ready.")
        f["ready"] = list(names)
        return dict(message=f"When you wake up you have {listed(names)} ready." if names else "You keep no diagram ready.")
    data = page or RULES["diagrams"][name]
    step = data["step"]
    if action in ("buy", "find"):
        _need(action == "find" or step < 5, "Nobody sells a page like this and lives in the same town afterwards.")
        _need(action == "find" or rank(f) >= SOLD_FROM[step - 1], "Nobody sells you a page like this yet.")
        f["pages"].append(name)
        gt = -5 * 10 ** (step - 1) if action == "buy" else 0
        return dict(message=tell(f"You have the page. It is called {name}.", gt and f"It costs you {some(-gt, 'gold tael')}."), gt=gt)
    _need(name in f["pages"], "You don't have that page.")
    _need(f.setdefault("retry", {}).get(name, 0) <= f["day"], "You need a few days away from this page.")
    advance(record, sheet, dice, days=step)
    result = dict(check(sheet, dice, GRADES[step - 1]["dc"]), days=step)
    if result["success"]:
        f["known"][name] = data
        message = f"You study the page for {some(step, 'day')}, and then you have it in your hands. {name} is yours for life."
    else:
        f["retry"][name] = f["day"] + 7
        message = f"You study the page for {some(step, 'day')}, and it means less than before. In a week you can look at it again."
    return dict(result, message=message)


def victory(record, sheet, dice, *, people=(), won=True):
    """A fight is over. ``people``: who stood on your side; after three fights they count as drilled."""
    f = record["formations"]
    if won and f["arrangement"]:
        if f["arrangement"] != f.get("winning"):
            f.update(winning=f["arrangement"].copy(), wins=0)
        f["wins"] += 1
    shared, new = f.setdefault("shared", {}), []
    for name in people:
        shared[name] = shared.get(name, 0) + 1
        if shared[name] >= 3 and name not in f["drilled"]:
            new.append(name)
    f["drilled"] += new
    wins = f.get("wins", 0)
    return dict(message=tell(
        f"You have won {some(wins, 'fight')} with your Lots lying as they lie now." if won and wins else "The fight is over.",
        "You could write this down." if won and wins == 3 else "",
        new and f"{listed(new)} know{'s' * (len(new) == 1)} where to stand when you say so.",
    ), drilled=new)


def drill(record, sheet, dice, *, people):
    """Days together in the yard, until everybody knows their place in an Array Made of People."""
    f = record["formations"]
    days = 1 if has(sheet, "drillmaster") else 7
    advance(record, sheet, dice, days=days)
    f["drilled"] += [name for name in people if name not in f["drilled"]]
    return dict(days=days, message=f"You drill for {some(days, 'day')}. {listed(people)} know{'s' * (len(people) == 1)} where to stand now.")


def write(record, sheet, dice, *, name, gates, place="Desk", party=None):
    """Write three Lots of an arrangement that has won three fights down, or two more into a page of your own."""
    f = record["formations"]
    prior = f["known"].get(name, {}).get("lots", {})
    _need(f.get("wins", 0) >= 3, "First win three fights with the same Lots in the same gates.")
    _need(len(prior) < 9, "There is no room left on this page.")
    _need(len(set(gates)) == (2 if prior else 3), f"It takes {'two more' if prior else 'three'} Lots.")
    extra = {g: f["arrangement"].get(g) for g in gates}
    for g, l in extra.items():
        _need(l and f["winning"].get(g) == l, f"{g} has not won three fights as it lies now.")
        _need("flag" not in l, "A flag doesn't go into the ink.")
        _need(g not in prior, f"{g} is on the page already.")
    layout = prior | extra
    best = max(l["step"] for l in layout.values())
    dc = f["known"][name]["dc"] + 3 if prior else GRADES[best - 1]["dc"]
    for g in gates:
        del f["arrangement"][g]
    result = _sleepless(record, sheet, dice, best, dc, 10, place, party or [])
    if not result["success"]:
        kept = "What you had on the page stays." if prior else "You have no page."
        return dict(result, message=tell("The ink runs, and the Lots are gone with it.", kept, result.pop("lost", "")))
    f["known"][name] = dict(
        step=min(l["step"] for l in layout.values()), lots=layout, cp=0, dc=dc, author=sheet["identity"].get("name")
    )
    said = f"You write for ten days, and {some(len(extra), 'Lot')} go{'es' * (len(extra) == 1)} into the ink. " + (
        f"{name} has {some(len(layout), 'Lot')} now." if prior else f"You have a page of your own, and it is called {name}."
    )
    return dict(result, message=tell(said, _earn(f, "written") if len(layout) >= 5 else ""))


# ---- great works


def build(record, sheet, dice, *, kind, place, stones=False, city=False, star=None):
    """Begin a Sect or Heavenly Grand Formation. ``stones``: paid in Low Spirit Stones. ``city``: a city pays, from the
    seventh rank on. ``star``: what the Astrolabe adds, a key of its table."""
    f, plan = record["formations"], RULES["projects"][kind]
    _need(has(sheet, plan["talent"]), f"You haven't learned to lay a {kind}.")
    _need(not city or rank(f) >= 7 and plan["gt"] == 5000, "Cities pay for the Grand Formations of a Hall-Raiser, and for nothing else.")
    _need(star is None or has(sheet, "star_vein_astrolabe") and plan["gt"] == 5000, "You can't read the hour of the stars for this.")
    price = 0 if city else int(plan["lss" if stones else "gt"] * (3 if star == "cheaper" else 4) / 4 + .5)
    f.setdefault("works", []).append(dict(kind=kind, place=place, done=f["day"] + plan["days"], star=star))
    paid = "The city pays." if city else f"The materials cost you {some(price, 'Low Spirit Stone' if stones else 'gold tael')}."
    return dict({"lss" if stones else "gt": -price}, days=plan["days"], parts=plan["parts"],
                message=tell(f"You lay the first stone at {place}.", paid, f"It will take {'a year' if plan['days'] == 365 else some(plan['days'], 'day')}."))


# ---- dragon veins


def visitor(f, sheet, dice, v):
    roll = dice(1, 20)[0]
    total = roll + 2 * v["step"] + 5 * (f["day"] - v.get("bent", -365) < 365) - 2 * v.get("watch", 0)
    total += v.pop("penalty", 0) - 3 * has(sheet, "house_on_a_vein")
    kind = sum(total > n for n in (12, 16, 19, 22, 25, 28))
    v["visitor"] = kind
    row, poor = RULES["vein_visitors"][kind], dice(1, 6)[0] if kind == 1 else 0
    v["told"] = tell(row["told"].format(poor=spoken(poor)).replace("one poor cultivators ask", "one poor cultivator asks"))
    return dict(roll=roll, total=total, visitor=row["effect"], kind=kind, poor=poor, message=v["told"])


def _reach(f, sheet, place, v):
    """The vein is found, alive, and the master knows how to touch it."""
    _need(v.get("found"), "First find its bed.")
    _need(not v.get("cut"), "There is nothing left of this vein.")
    _need(has(sheet, "vein_tapping_anchors"), "You need Vein-Tapping Anchors for this.")


def vein(
    record, sheet, dice, *, place, action, destination="", miles=0, party=None, ancestor=False, sleepers=(), accept=False
):
    """``action``: survey, tap, month (who came), settle (``accept`` what they asked for, or not), bend or cut."""
    f = record["formations"]
    veins = f["veins"]
    if action == "survey":
        if place not in veins:
            roll = 101 if ancestor else dice(1, 100)[0]
            veins[place] = dict(step=sum(roll > n for n in (50, 85, 96, 99, 100)), survey=roll)
            new = True
        else:
            new = False
        v = veins[place]
        _need(new or v["step"] and not v.get("found"), "You have walked this country already.")
        _need(f["day"] >= v.get("retry", 0), "You were here not long ago. Give it a month.")
        advance(record, sheet, dice, days=1)
        if not v["step"]:
            return dict(message="You walk all day with cord and compass. There is no vein here.", survey=v["survey"], days=1)
        size = RULES["vein_sizes"][v["step"] - 1]
        result = dict(check(sheet, dice, size["dc"]), days=1)
        if result["success"]:
            v.update(random_lot(v["step"], dice), found=True)
            message = f"You walk all day, and then the cord pulls. Under you lies a {size['name']} of {v['phase']}, and it {v['virtue'].lower()}."
        else:
            v["retry"] = f["day"] + 30
            message = "You walk all day. Something is down there, and you can't find its bed. In a month you can look again."
        return dict(result, survey=v["survey"], vein=v.copy(), message=message)
    v = veins[place]
    size = RULES["vein_sizes"][v["step"] - 1]
    if action == "month":
        _need("income" not in v, "Somebody is still waiting for your answer.")
        _need(v.get("due", f["day"] + 1) <= f["day"], "The month isn't over yet.")
        v["due"] += 30
        v["income"] = size["ap_month"] // (2 if v.get("shared") else 1)
        return visitor(f, sheet, dice, v)
    if action == "settle":
        _need("income" in v, "Nobody is waiting for an answer.")
        _need(1 <= len(sleepers) <= 5, "One to five people can sleep there.")
        income, kind = v.pop("income"), v.pop("visitor")
        v.pop("told", None)
        if kind == 1 and accept:
            v["watch"] = True
        if kind == 4 and not accept:
            v["penalty"] = 5
        if kind == 3 and accept:
            v["shared"] = True
        if kind in (1, 3, 4) and accept:
            income //= 2
        each = income // len(sleepers)
        answer = {
            (1, True): "You take them in. From now on they keep watch.",
            (1, False): "You send them away, and they bow before they go.",
            (3, True): "From now on you share the vein by halves.",
            (4, True): "You pay half, and the paper goes away.",
            (4, False): "You refuse. They will be back with somebody who reads louder.",
        }.get((kind, accept), "")
        return dict(ap={p: each for p in sleepers}, message=tell(answer, f"The month at the vein brings {spoken(each)} AP to everybody who slept there."))
    _reach(f, sheet, place, v)
    _need(action == "tap" or stats(sheet)[0] >= 10, "You are not strong enough to move a vein. That begins at the tenth level.")
    if action == "tap":
        _need("tapped" not in v, "Your array stands on it already.")
        _need(f["day"] >= v.get("retry", 0), "It is still restless. Try next month.")
    if action == "bend":
        _need(destination and destination != place, "Say where it should go.")
        _need(miles <= size["bend_miles"], "You can't move it that far.")
        _need(not veins.get(destination, {}).get("found") or veins[destination].get("cut"), "A vein lies there already.")
    result = _sleepless(
        record, sheet, dice, v["step"], size["dc"] + 3 * (action == "bend"), {"tap": 7, "bend": 90, "cut": 1}[action], place, party or []
    )
    lost = result.pop("lost", "")
    if action == "tap":
        if result["success"]:
            v.update(tapped=f["day"], due=f["day"] + 30)
            return dict(result, message="You work for seven days, and then the array stands on the vein and hums. Plants begin to lean towards it.")
        v["retry"] = f["day"] + 30
        came = visitor(f, sheet, dice, v) if result["total"] <= size["dc"] - 5 else {}
        if came:
            v.pop("visitor"), v.pop("told")
        return dict(result, **{k: x for k, x in came.items() if k not in ("total", "message")},
                    message=tell("You work for seven days, and the vein slips away under your anchors. Try again next month.", came and "Somebody has noticed.", came.get("message"), lost))
    if not result["success"]:
        return dict(result, message=tell("You work for ninety days, and the vein lies where it lay." if action == "bend" else "You pull all night, and it doesn't come.", lost))
    if action == "cut":
        v.update(cut=True)
        for key in ("tapped", "due"):
            v.pop(key, None)
        f.setdefault("dead", {})[place] = v["step"]
        return dict(result, lss=size["lss_cut"], miles=size["dead_miles"], years=size["dead_years"], message=tell(
            f"You tear it out in one night, and in the morning you hold {some(size['lss_cut'], 'Low Spirit Stone')}.",
            "The ground around you is dead. From now on no kind gate will touch you, in no array, not in your own."))
    v["bent"] = f["day"]
    f.setdefault("barren", {})[place] = f["day"] + 1095
    veins[destination] = veins.pop(place)
    healed = f.get("dead", {}).get(destination) == v["step"]
    if healed:
        del f["dead"][destination]
    return dict(result, barren_until=f["day"] + 1095, message=tell(
        f"After ninety days the vein runs under {destination}. Where it used to be, nothing will ripen for three years, and it points at you.",
        healed and "The ground you killed drinks. Somewhere there is a bench in the shade for you again."))


# ---- nine squares


def neighbours(i):
    return [j for j in range(9) if abs(j // 3 - i // 3) + abs(j % 3 - i % 3) == 1]


def lay(board, side, cell, phase):
    """The board after this stone, and what it took."""
    board = [s and [*s] for s in board]
    board[cell] = [side, phase]
    taken = [
        i
        for i in neighbours(cell)
        if (stone := board[i])
        and stone[0] != side
        and breaks(phase, stone[1])
        and not any(board[j] and board[j][0] != side and feeds(board[j][1], stone[1]) for j in neighbours(i))
    ]
    for i in taken:
        board[i][0] = side
    return board, taken


def best_stone(board, hands, side, deep=True):
    """(what it is worth, cell, Phase) of the best stone, with the answer to it in mind."""
    empty = [i for i in range(9) if not board[i]] if any(board) else [4]

    def worth(cell, phase):
        after, taken = lay(board, side, cell, phase)
        answer = best_stone(after, hands, 1 - side, False)[0] if deep and not all(after) else 0
        return 1 + 2 * len(taken) - answer

    return max((worth(cell, phase), cell, phase) for cell in empty for phase in dict.fromkeys(hands[side]))


def squares(
    record, sheet, dice, *, opponent=None, stakes="", first=None, paint=None, cell=None, phase=None, opponent_rank=0
):
    """Nine squares for a stake. You are side 0. First with an ``opponent`` (their sheet); then, if you may, ``first`` (who
    begins) and ``paint`` (one stone into another Phase); then a ``cell`` and a ``phase`` for each stone. Without a cell the
    side whose turn it is lays the stone that looks best."""
    f = record["formations"]
    if opponent is not None:
        a, b = check(sheet, dice, 0), check(opponent, dice, 0)
        if a["total"] == b["total"]:
            return dict(message="You both see the same thing in the dust. Begin again.", rolls=[a, b])
        winner, far = int(a["total"] < b["total"]), abs(a["total"] - b["total"]) >= 10
        f["game"] = dict(chooser=winner, paint=far, board=[None] * 9, hands=[list(PHASES), list(PHASES)], stakes=stakes, rank=opponent_rank)
        if winner:
            f["game"]["turn"] = 1
        return dict(rolls=[a, b], chooser=winner, message="They see further than you, and they begin." if winner else tell(
            "You see further than they do, and you say who begins.", far and "You may also paint one of your stones."))
    game = f["game"]
    if first is not None:
        _need("turn" not in game, "The game has begun.")
        if paint:
            _need(game["paint"], "You didn't see far enough to paint a stone.")
            hand = game["hands"][0]
            hand[hand.index(paint[0])] = paint[1]
        game["turn"] = first
        return dict(message="They begin." if first else "You begin.")
    _need("turn" in game, "First say who begins.")
    _need("winner" not in game, "All nine squares are full.")
    side = game["turn"]
    if cell is None:
        _, cell, phase = best_stone(game["board"], game["hands"], side)
    _need(not game["board"][cell], "There is a stone on that square already.")
    _need(any(game["board"]) or cell == 4, "The first stone goes in the middle.")
    game["hands"][side].remove(phase)
    game["board"], taken = lay(game["board"], side, cell, phase)
    game["turn"] = 1 - side
    took = f" and take{'s' * side} {some(len(taken), 'stone')}" if taken else ""
    said = f"The other side lays {phase}{took}." if side else f"You lay {phase}{took}."
    if not all(game["board"]):
        return dict(message=said, taken=taken, cell=cell, phase=phase)
    mine = sum(s[0] == 0 for s in game["board"])
    game["winner"] = int(mine < 5)
    risen = _earn(f, "master") if mine > 4 and game["rank"] >= 8 else ""
    return dict(taken=taken, cell=cell, phase=phase, winner=game["winner"], message=tell(
        said, f"All nine squares are full, and {spoken(mine)} are yours.", "You win." if mine > 4 else "You lose.", risen))


def settle(record, sheet, dice, *, paid):
    """Whether you pay what you lost, now or later."""
    f = record["formations"]
    f["debt"] = not paid
    return dict(message="You pay, and nobody can say anything against you." if paid else "You don't pay, and it gets around. Until you do, you stand one rank lower.")


def sky(record, sheet, dice, *, choice, lands=()):
    f = record["formations"]
    _need("sky" not in f, "You have laid your hand on the ring once. There is no second time.")
    _need(stats(sheet)[0] >= 40 and has(sheet, "the_sky_is_a_lid"), "You look up and see weather.")
    _need(len(eaten(f)) >= 9, "It takes nine flags that have eaten.")
    _need(choice != "Turn it" or len(lands) == 2, "Name two lands.")
    advance(record, sheet, dice, days=365)
    f["sky"] = dict(choice=choice, lands=list(lands), day=f["day"])
    return dict(message=f"You work for a year under the open sky, and then you lay your hand on the ring. {RULES['sky'][choice]}", world=f["sky"], tell_table=True, days=365)


# ---- the compass

DIRECTIONS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
OFFSETS = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]


def direction(dx, dy):
    """Which eighth of the compass: an index of DIRECTIONS."""
    a, b = abs(dx), abs(dy)
    if a > 2 * b:
        return 2 if dx > 0 else 6
    if b > 2 * a:
        return 0 if dy > 0 else 4
    return (1 if dy > 0 else 3) if dx > 0 else (7 if dy > 0 else 5)


def gate_at(dx, dy, rest, dir, swap=()):
    if not dx and not dy:
        return None
    gate = GATES[((direction(dx, dy) - rest) * dir) % 8]
    return swap[1 - swap.index(gate)] if gate in swap else gate


def balance(lots, broken=(), spirit=None, vein=None):
    order = [g for g in GATES if g in lots and g not in broken]
    phases = [lots[g]["phase"] for g in order]
    active = {}
    for i, g in enumerate(order):
        near = (phases[i - 1], phases[(i + 1) % len(order)])
        if any(breaks(p, phases[i]) for p in near):
            continue
        fed = any(p and feeds(p, phases[i]) for p in (*near, vein))
        active[g] = dict(lots[g], weight=weight(lots[g]) + 2 * fed, dc=int(fed))
    closed = (
        not broken
        and len(set(phases)) == 5
        and any(
            all(p == seq[i - 1] or feeds(seq[i - 1], p) for i, p in enumerate(seq))
            for seq in [phases, phases[::-1]]
        )
    )
    crossing = [
        row["name"]
        for row in RULES["crossings"]
        if any(
            {active[a]["virtue"], active[b]["virtue"]} == set(row["pair"].split(" · "))
            for a, b in zip(GATES, GATES[4:])
            if a in active and b in active
        )
    ]
    temper = sum(l["temper"] for g, l in lots.items() if g not in broken)
    return dict(
        active=active,
        closed=closed,
        crossings=crossing,
        hooks=[row["hook"] for row in RULES["crossings"] if row["name"] in crossing],
        temper=0 if spirit == "Metal" else temper if len(lots) - len(broken) >= 3 else None,
    )


def gate_dice(cl):
    return [1 + sum(cl >= level for level in (5, 10, 15, 20, 26, 31, 36)), 10 if cl >= 21 else 8]


def ring(cl, dc, lots, rest=0, dir=1, swap=(), spirit=None, vein=None):
    return dict(
        cl=cl,
        dc=dc,
        lots=lots,
        rest=rest,
        dir=dir,
        swap=swap,
        spirit=spirit,
        vein=vein,
        dice=gate_dice(cl),
        nodes={},
        broken=[],
        touched={},
        death=[],
        life=[],
        knows={},
        **balance(lots, spirit=spirit, vein=vein),
    )


def eye_hp(r, hp):
    hp += (2 + 2 * (r["spirit"] == "Earth")) * r["cl"]
    heat = r["temper"] or 0
    return hp // 2 if heat >= 3 else hp * 2 if heat <= -3 else hp


def touch(r, who, gate, enemy, save, roll, *, radiant=False, outer=False):
    """Resolve one entry. Save and roll use the caller's own dice and event stream.

    ``outer``: a gate of the outer of two rings, a gate of its own without a Lot."""
    if gate == "Eye":
        l = r["lots"]["Eye"]
        return dict(gate=gate, damage=0, healing=0, virtue=l["virtue"], weight=weight(l))
    dark = gate == "Life" and r.get("doorless")  # a second Death Gate
    kind = gate in KIND and not dark
    if not gate or not enemy and not kind and gate != "View":
        return
    hits = r["touched"].setdefault(who, [])
    if (name := "outer " * outer + gate) in hits:
        return
    hits.append(name)
    known = r["knows"].setdefault(who, [])
    if gate not in known:
        known.append(gate)
    if gate == "View":
        r["knows"][who] = GATES.copy()
    l = {} if outer else r["active"].get(gate, {})
    n, sides = r["dice"]
    n += int(radiant)
    if r.get("override") == "enemy" and enemy:
        n *= 2
    effect = dict(gate=gate, damage=0, healing=0)
    if gate == "Life" and kind and r["life"].count(who) < max(law.get("life_touches", 1) for law in [{}, *r.get("laws", ())]):
        effect["healing"] = roll(n, sides)
        r["life"].append(who)
    if gate == "Death" or dark:
        if who in r["death"] and not r.get("override") and "one" not in r:
            gate = "Harm"
        else:
            gate = "Death"
            r["death"].append(who)
    if enemy and not kind and (gate != "View" or l):
        dc = r["dc"] + l.get("dc", 0)
        failed = not save(RULES["gates"][GATES.index(gate)]["save"], dc)
        effect.update(failed=failed, dc=dc)
        if gate in ("Death", "Harm"):
            effect["damage"] = roll(n * (2 if gate == "Death" else 1), sides) // (1 if failed else 2)
        if failed and gate != "View" and l:
            effect["damage"] += l["weight"] * (2 if l["virtue"] == "Kills" else 1)
        if failed:
            effect["condition"] = gate
    if l and effect.get("failed", True):
        effect.update(virtue=l["virtue"], weight=l["weight"])
    effect["kind"] = "RADIANT" if radiant else DAMAGE.get(l.get("phase"), "FORCE")
    return effect


ACTS = {
    act.__name__: act
    for act in (
        kit, advance, rest, witness, enter, leave, read, door, eye, feed, mend, burn, treat, lose, gain, take_up, arrange, taste,
        diagram, victory, drill, write, build, vein, squares, settle, sky,
    )
}

from .formations_page import offers, view  # noqa: E402, F401  (the page reads the acts above)
