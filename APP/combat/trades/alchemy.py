"""Alchemy between the fights: what a character's record remembers, and every act that changes it.

An act takes ``(record, sheet, dice, **choice)`` and returns what happened: ``message`` tells it to the player, the
numbers stand beside it. Money, CP, damage, AP and elapsed time in a receipt are settled by the caller. An act that is
not possible raises ValueError with the reason in words. What the screen shows is in alchemy_page.py, what a fight does
with the record in combat/furnace.py.
"""

import json
import re
from math import ceil
from pathlib import Path

import path_keys
from ..ability_scores import ability_modifiers
from ..table_advance import known, rule_json
from .lots import GRADES as GRADE, PHASES, VIRTUES, breaks, feeds

RULES = json.loads((Path(__file__).parents[1] / "rules/alchemy.json").read_text())
AUTHORITY = Path(__file__).parents[2] / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
CELLS = {(r["virtue"], r["step"]): r for r in RULES["virtues"]}
FIRES = RULES["fires"]
GRADES = RULES["grades"]
RECIPES = RULES["recipes"]
SEATS = ("Lord", "Minister", "Assistant", "Envoy")
POTS = {1: ("Pan", 0, "ST", -2), 2: ("Travel Cauldron", 50, "ST", 0), 3: ("Bronze Pill Cauldron", 50, "GT", 1), 4: ("Spirit Furnace", 500, "GT", 2)}
REFINED = dict(Mends="power", Opens="power", Kills="dc", Binds="dc", Feeds="ap")  # what a pill gains unasked when it turns out fine


# ---- Words ------------------------------------------------------------------------------------------

SMALL = "no one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()


def spoken(n):
    for size, word in ((10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            return f"{spoken(n // size)} {word}" + (f" {spoken(n % size)}" if n % size else "")
    return SMALL[n] if n < 20 else TENS[n // 10 - 2] + (f"-{SMALL[n % 10]}" if n % 10 else "")


def some(n, thing):
    return f"{spoken(int(n))} {thing}{'s' * (n != 1)}"


def span(hours):
    for size, word in ((8760, "year"), (24, "day"), (1, "hour")):
        if hours >= size and (hours % size == 0 or hours >= 24):
            return some(round(hours / size), word)
    return some(max(1, round(hours * 60)), "minute")


def money(price, currency):
    return some(int(price), {"GT": "gold tael", "ST": "silver tael"}[currency])


def listed(names):
    names = list(names)
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def tell(*sentences):
    text = " ".join(s for s in sentences if s)
    return re.sub(r"(^|[.!?] )([a-z])", lambda m: m[1] + m[2].upper(), text)


def phrase(p):
    """What a pill does, finished for its card."""
    tier, kind = p["tier"], RULES["phases"][p["phase"]]["damage"]
    n, sides = p["dice"] or (0, 0)
    dice = str(n * sides + p["bonus"]) if p["maximum"] else f"{n}d{sides}" + f"+{p['bonus']}" * (p["bonus"] > 0)
    if p["mistake"]:
        text = mistake(RULES["mistakes"][p["virtue"]], p["lean"], tier).replace("Twice the Hit Points", f"{dice} HP").replace("the printed dice", dice)
        text = re.sub("do not age: .* by Grade", lambda _: f"do not age for {clock(_hours(p)[0])}", text)
    elif p["recipe"]:
        text = RECIPES[p["recipe"]]["effect"]
    elif not tier:
        text = "It only warms you"
    else:
        cell = CELLS[p["virtue"], tier]
        time = p["duration"] / 600
        text = cell["says"].format(dice=dice, kind=kind, points=int(cell["points"] * p["scale"]), ap=f"{p['ap']:,}",
                                   time=f"{p['duration']} rounds" if p["duration"] < 10 else clock(time))
    more = [f"burns whoever eats it for {p['step']}d6"] * (p["lean"] in (2, 3)) + ["starts a turn late"] * (p["lean"] in (-2, -3))
    if p.get("second"):
        more.append(phrase(p["second"]))
    return "; ".join([text.rstrip("."), *more])


def clock(hours):
    size, word = next((size, word) for size, word in ((8760, "year"), (24, "day"), (1, "hour"), (1 / 60, "minute")) if hours >= size * 0.999)
    n = round(hours / size)
    return f"{n:,} {word}{'s' * (n != 1)}"


def mistake(row, lean, tier, number=str):
    """A line of the Table of Mistakes, with the tier in the place of T."""
    text = re.sub(r"\bT(?=d8)", str(tier), row["hot" if lean > 0 else "cold"].replace("`", ""))
    return re.sub(r"\bT( [a-z]+)s\b|\bT\b", lambda m: number(tier) + (m[1] + "s" * (tier > 1) if m[1] else ""), text)


# ---- The character ------------------------------------------------------------------------------------


def _slug(key):
    return key.split("#")[-1].split(".")[-1].lower().replace("-", "_").replace("’", "").replace("'", "")


def _has(sheet, talent):
    """Whether the character has this talent, Insight or version: a record of several talents gives all of them."""
    block = sheet.get("aspects_and_talents", {})
    have = known(sheet)
    rows = rule_json(AUTHORITY)["mechanics"]
    keys = {*have["talents"], *block.get("cultivation_insight_record_ids", [])}
    for key in [*keys]:
        keys |= {k for k, level in rows.get(key, {}).get("version", {}).get("brings", {}).items() if have["cl"] >= level}
    return any(talent in _slug(part) for key in keys for part in (rows.get(key, {}).get("split_into") or [key]))


def _key(sheet):
    mods = ability_modifiers(sheet)
    key = path_keys.sheet_key(sheet)
    return mods.get(key if key in ("CON", "WIS") or _has(sheet, "body_as_cauldron") else "INT", 0)


def _pot(step, name="", scars=0, **more):
    return dict(step=step, name=name, scars=scars, cracks=0, spirit="", made=0, **more)


def _state(record, sheet):
    have = known(sheet)
    way = "tianxia.aspect.alchemy" in have["aspects"]
    if "alchemy" not in record:
        rank = 1 + sum(have["cl"] >= n for n in (5, 10, 15)) if way else 0
        record["alchemy"] = dict(
            rank=rank, deeds=list(range(1, rank + 1)), day=0, clock=0, waits={}, used={}, once=[], towns={},
            stove=[None] * 4, flame=None, furnace=_pot(3 if _has(sheet, "street_doctor") else 2), shed=[], slow=[], works={}, hall="",
            book=[], pairs=[], mistakes=[], pages=[], halves=[], formulas=[],
            fires=[], found=[], failures={}, held=[], burns=[], escaped=[], spirits=[],
            pills=[], belt=[], active=[], impurity=0, dry=0, saturation=0, dregs=0, credits=0, exhaustion=0,
        )  # fmt: skip
    a = record["alchemy"]
    if way and not a["rank"]:
        _deed(a, 1)
    if _has(sheet, "married_to_the_flame") and not _hands(a):
        a["furnace"] = _pot(6, body=True, broken=[])
    return a


def _hands(a):
    """The body that cooks between its own hands, if that is what the furnace is."""
    return a["furnace"] and a["furnace"].get("body") and a["furnace"]


def _deed(a, n):
    if n not in a["deeds"]:
        a["deeds"].append(n)
    while a["rank"] + 1 in a["deeds"]:
        a["rank"] += 1


def _risen(a, rank):
    """The sentence for a Rank that was just reached."""
    return f"People have begun to call you {RULES['ranks'][a['rank'] - 1]['name']}." if a["rank"] > rank else ""


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _check(sheet, dice, dc, cp=0, bonus=0, mode=0, floor=1):
    h = known(sheet)
    _require(0 <= cp <= h["pb"], "You cannot put that much into one check.")
    rolls = dice(1 + bool(mode), 20)
    floor = max([floor, *(rule["minimum_die"] for mark in sheet.get("lifetime_marks", []) if (rule := mark["record"]["lifetime"]).get("skill") == "alchemy")])
    total = max(floor, (min if mode < 0 else max)(rolls)) + h["pb"] + _key(sheet) + cp + bonus
    return dict(rolls=rolls, total=total, dc=dc, margin=total - dc, cp=cp)


def _active(f, day):
    return not f["hungry"] and f["out"] <= day


def _lines(f, which):
    return [f.get(which, f["name"])] + [name for key, name in f["kept"] if key == which]


def _spirit(pot):
    return pot["spirit"] if pot and not pot.get("sulks") else ""


def _home(a, living=False):
    """The Pill Spirits that stand at the furnace with you."""
    return [s for s in a["spirits"] if s["until"] is None and not living or s["until"] and s["until"] >= a["day"]]


def _bears(a, sheet):
    p = a["furnace"]
    return known(sheet)["pb"] if p.get("body") else 2 * (p["step"] - 1)


def _facts(seats):
    return [[s["phase"], s["temper"], s["virtue"] if i in (0, 3) else None] for i, s in enumerate(seats)]


def _grade_at(cl):
    return 1 + sum(cl >= n for n in (5, 10, 15, 20, 31))


def _pinch(lots, lot):
    """Take one pinch of this kind from the shelf. A Lot holds five."""
    same = next((l for l in lots if all(l[k] == lot[k] for k in ("name", "phase", "temper", "virtue", "step"))), None)
    if same:
        same["pinches"] = same.get("pinches", 5) - 1
        if not same["pinches"]:
            lots.remove(same)
    return same


# ---- At the stove --------------------------------------------------------------------------------------


def seat(record, sheet, dice, *, place, lot=None):
    """Seat a Lot (0 Lord, 1 Minister, 2 Assistant, 3 Envoy) or take it back; ``place="fire"`` chooses the fire."""
    a = _state(record, sheet)
    _require("work" not in a, "Your furnace is busy.")
    if place == "fire":
        _require(lot is None or _active(a["fires"][lot], a["day"]), "That fire does nothing for you now.")
        a["flame"] = lot
        return dict(message="You cook on charcoal." if lot is None else f"{a['fires'][lot]['name']} moves under the pot.")
    back, new = a["stove"][place], None
    if lot is not None:
        new = record["lots"][lot]
        why = _unfit(a, sheet, place, new)
        _require(not why, why)
        record["lots"].pop(lot)
    if back:
        record["lots"].append(back)
    a["stove"][place] = new
    return dict(message=f"You put {new['name']} in the {SEATS[place]}'s seat." if new else f"You clear the {SEATS[place]}'s seat.")


def _unfit(a, sheet, i, lot):
    """Why this Lot can't sit in seat ``i``, or ""."""
    step, pot, cl = lot["step"], a["furnace"] or {}, known(sheet)["cl"]
    lord = a["stove"][0]
    if pot.get("name") == "The Honest Kettle" and lot["virtue"] == "Kills":
        return "The Honest Kettle rings and will not hold it."
    if i:
        if lord and step > lord["step"]:
            return "Higher than the Lord. It won't serve."
        return "Too far below the Lord." if lord and step < lord["step"] - 1 else ""
    if lot.get("pinches", 5) < 5:
        return "A Lord must be whole, and some of this is gone."
    if step > 2 and _has(sheet, "field_alchemist") and not a.get("unlocked"):
        return "A field alchemist makes Common and Uncommon pills."
    if step > 4 and _has(sheet, "street_doctor") and not a.get("doctor"):
        return "Nobody trusts a street doctor with this before they have cured a Very Rare illness."
    if step > 2 and not _has(sheet, "advanced_pill_forging" if step < 5 else "heaven_defying"):
        return f"You have not learned to make {GRADE[step - 1]} pills."
    if step == 6 and cl < 21:
        return "A Secret pill needs somebody of the Void Realm."
    return "A Secret pill needs a Spirit Furnace." if step == 6 and pot.get("step", 0) < 4 else ""


def _page_of(a, lots):
    """The named page that asks for exactly these four things, if it is yours."""
    for name in a["pages"]:
        page = RECIPES.get(name, {})
        if "seats" in page and page["step"] == lots[0]["step"] and all(s.items() <= l.items() for s, l in zip(page["seats"], lots)):
            return name
    return ""


def _sealed(pot):
    return pot["name"] == "The Closed One" and not pot.get("opened")


def _begin(a, sheet, *, high=False, name="", batch=1, rapid=False, revolution=False, shift=None, enhance="", delay=0, low_hp=False, supper=False):
    """The work that would stand on the fire now."""
    h, pot = known(sheet), a["furnace"]
    _require(a["rank"], "You have not learned the Way of Alchemy.")
    _require("work" not in a, "Something is already on your fire.")
    _require(pot, "You have no furnace.")
    _require(not _sealed(pot), "The lid of this furnace has never come off.")
    _require(_spirit(pot) != "The Coward" or not low_hp, "The Coward will not work while somebody so badly hurt is in the room.")
    _require(all(a["stove"]), "Put a Lot in every seat.")
    lots = [dict(lot) for lot in a["stove"]]
    for i, lot in enumerate(lots):
        why = _unfit(a, sheet, i, lot)
        _require(not why, why)
    step = lots[0]["step"]
    most = (2 if a["hall"] else 1) * h["pb"]
    _require(batch == 1 or _has(sheet, "batch_refinement"), "You have not learned to cook more than one dose.")
    _require(1 <= batch <= most, f"You can watch over {some(most, 'dose')} at most.")
    _require(not revolution or step >= 3 and _has(sheet, "nine_revolution"), "The nine revolutions are for Rare pills and better, and have to be learned.")
    _require(not rapid or step <= 2 and _has(sheet, "rapid_refinement"), "You can hurry only Common and Uncommon pills, once you have learned how.")
    _require(not rapid or a["used"].get("rapid", 0) < h["pb"], "You have hurried enough pots for one day.")
    _require(not enhance or _has(sheet, "enhanced_pill_effect"), "You have not learned to enhance a pill.")
    _require(0 <= delay <= 7 * step, "The soup cannot wait that long.")
    if shift:
        i, delta = shift
        _require(_has(sheet, "ingredient_substitution") and abs(lots[i]["temper"] + delta) <= 2, "You cannot change the Temper of this Lot.")
        lots[i]["temper"] += delta
    powers, temper, stage, flame = [], 0, 0, ""
    if a["flame"] is not None and _active(a["fires"][a["flame"]], a["day"]):
        f = a["fires"][a["flame"]]
        powers, temper, stage, flame = _lines(f, "furnace"), FIRES[f["name"]]["temper"], f["stage"], f["name"]
    _require("The Lamp Among the Corpses" in powers or not any(lot.get("ashes") for lot in lots), "Only The Lamp Among the Corpses cooks with ashes.")
    grade = GRADES[step - 1]
    hours = grade["hours"] * (1.5 if batch > 1 else 1) / (2 if high else 1) / (4 if rapid else 1) / (2 if a["hall"] and step <= 2 else 1)
    if "The Ember From Before" in powers:
        hours /= 10
    second = None
    if a.get("virtue", {}).get("name") == lots[0]["virtue"]:
        lots[0]["virtue"], second = a["virtue"]["virtues"]
    recipe = _page_of(a, lots)
    return dict(
        next="assistant", seats=lots, step=step, name=recipe or name or lots[0]["name"], recipe=recipe, second=second,
        high=high, dares=int(high), dc=grade["dc"] + {"Normal": 0, "Bruised": 2, "Pure": -1, "Perfect": -2}[lots[0]["quality"]] + 2 * bool(shift),
        hours=1 if supper else hours, flame=flame, powers=powers, temper=temper, stage=stage, batch=batch, rapid=rapid,
        revolution=revolution, enhance=enhance, delay=delay, cp=batch - 1 + 2 * rapid + {"": 0, "power": 2, "duration": 3, "dc": 4, "saturation": 4}[enhance],
    )  # fmt: skip


def fire(record, sheet, dice, *, seats=None, flame=None, **how):
    """Light the fire under what is seated, or under the four Lots named in ``seats``."""
    a = _state(record, sheet)
    if seats:
        chosen = [record["lots"][i] for i in seats]
        record["lots"] += [lot for lot in a["stove"] if lot]
        a.update(stove=chosen, flame=flame)
        record["lots"] = [lot for lot in record["lots"] if not any(lot is c for c in chosen)]
    w = _begin(a, sheet, **how)
    for lot in a["stove"][1:]:
        lot["pinches"] = lot.get("pinches", 5) - 1
    record["lots"] += [lot for lot in a["stove"][1:] if lot["pinches"]]
    a.update(stove=[None] * 4, work=w)
    if w["rapid"]:
        a["used"]["rapid"] = a["used"].get("rapid", 0) + 1
    scrub = int(_spirit(a["furnace"]) == "The Nag")
    years = int("The Ember From Before" in w["powers"])
    return dict(
        message=tell(
            f"You light {'a high' if w['high'] else 'a low'} fire, and {w['name']} will want {span(w['hours'])}.",
            "The fire takes a year of your life for it." if years else "",
            "You scrub the pot for an hour first, because it asks you to." if scrub else "",
        ),
        hours=w["hours"] + scrub, dc=w["dc"] + 2 * w["high"], cp=w["cp"], years_lost=years, heart_demon=any(lot.get("ashes") for lot in w["seats"]),
    )  # fmt: skip


def _lean(a, w, late):
    """How far the pill leans, and what each thing in the pot adds to it."""
    l, m, s, e = w["seats"]
    parts = [[l["name"], l["temper"]], [m["name"], m["temper"]], [s["name"] + ", twice" * late, s["temper"] * (1 + late)], [e["name"], e["temper"]]]
    parts += [[w["flame"], w["temper"]]] * bool(w["flame"]) + [["High fire", 1]] * w["high"]
    lean = sum(x for _, x in parts)
    if breaks(m["phase"], l["phase"]):
        parts.append(["The Minister breaks the Lord", -2 if lean < 0 else 2])
    lean = sum(x for _, x in parts)
    if a["furnace"]["name"] == "Two-Thirds of a Dragon" and abs(lean) == 1:
        parts.append(["Two-Thirds of a Dragon", -lean])
        lean = 0
    return lean, parts


def _strength(w, lean):
    l, m = w["seats"][:2]
    if m["phase"] == l["phase"] or feeds(m["phase"], l["phase"]) or lean in (2, 3):
        return "Strong"
    return "Thin" if feeds(l["phase"], m["phase"]) else "plain"


def _ring(w):
    l, m, s, e = (lot["phase"] for lot in w["seats"])
    return feeds(e, s) and feeds(s, m) and feeds(m, l)


def _cooking(a, sheet, w, late):
    """What the check under the cup is made with."""
    pot = a["furnace"]
    bonus = (0 if pot.get("body") else POTS[pot["step"]][3]) + 2 * _has(sheet, "pill_hall_traditionalist")
    if _has(sheet, "pill_appraisal_furnace_mastery"):
        bonus = max(bonus, 0) + 2
    if not w["high"]:
        bonus += 2 * ((_spirit(pot) == "The Nag") + ("Grandmother's Coal" in w["powers"]))
    return dict(dc=w["dc"] + 2 * (w["dares"] + late), bonus=bonus, mode=bool(_home(a)) - w["revolution"], floor=5 if "The Judge's Lamp" in w["powers"] else 1)


def _at(a, stage, why="Your furnace has not come to that."):
    _require(a.get("work", {}).get("next") == stage, why)
    return a["work"]


def assistant(record, sheet, dice, *, late=False, cp=0):
    a = _state(record, sheet)
    w = _at(a, "assistant")
    lean, parts = _lean(a, w, late)
    check = _check(sheet, dice, cp=cp, **_cooking(a, sheet, w, late))
    w.update(next="lid", late=late, lean=lean, parts=parts, strength=_strength(w, lean), ring=_ring(w), dares=w["dares"] + late, check=check)
    hums = "The Choir" in w["powers"]
    return dict(
        message=tell(
            f"You {'hold the Assistant back until the last moment' if late else 'put the Assistant in early'} and close the lid. You do not know yet what is under it.",
            ("The Choir hums, and the pill has taken." if check["margin"] >= 0 else "The Choir falls silent. The pill has not taken.") if hums else "",
        ),
        cp=cp, dc=check["dc"], lean=lean, success=check["margin"] >= 0 if hums else None,
    )  # fmt: skip


def lid(record, sheet, dice, *, lift):
    a = _state(record, sheet)
    w = _at(a, "lid")
    w.update(next="last", lift=lift, dares=w["dares"] + (not lift))
    margin = w["check"]["margin"]
    saves = any(l["name"] == w["seats"][1]["name"] for l in record["lots"])
    seen = (
        "The pill is good, and the steam takes a line with it." if margin >= 0
        else "The lid comes up on ash." if margin <= -6
        else "It has nearly taken. A second pinch of the Minister will save it." if saves
        else "It has not quite taken, and you have no second pinch of the Minister."
    )  # fmt: skip
    return dict(message=f"You lift the lid. {seen}" if lift else "You leave the lid shut and keep every line you may have.",
                check=w["check"] if lift else None, choices=_last_choices(w, sheet))  # fmt: skip


def _last_choices(w, sheet):
    return [0] + [dc + 2 * w["dares"] for dc in (8, 13, 18, 23)[: 4 if _has(sheet, "nine_or_nothing") else 3]]


def _last_bonus(a, w):
    return ceil(a["rank"] / 2) + w["stage"] - a["furnace"]["cracks"] + 2 * ("Metal" in a["burns"]) - (w["batch"] - 1) // 2


def _cap(sheet, lean):
    return min(6 if _has(sheet, "street_doctor") else 9, {0: 9, 1: 6}.get(abs(lean), 3))


def _standing(a, w, margin):
    """The lines that the pill has before the Last Roll."""
    p, powers = a["furnace"], w["powers"]
    if margin < 0 or w.get("rescued"):
        return 1
    lines = min(6, 1 + (max(10, margin) if w["revolution"] else margin) // 3) + w["high"] + w["ring"] + (p["scars"] >= 9)
    lines += 2 * ("The Furnace-Eater" in powers) + 2 * (p["name"] == "Madam Sieve")
    lines += _spirit(p) == "The Gourmet" and not any(r["own"] and r["facts"] == _facts(w["seats"]) for r in a["book"])
    return max(1, lines - (w["lift"] and _spirit(p) != "The Coward"))


def retry(record, sheet, dice):
    a = _state(record, sheet)
    w = _at(a, "last", "There is nothing to do again.")
    _require(_has(sheet, "advanced_pill_forging") and w["lift"] and w["step"] in (3, 4) and w["check"]["margin"] < 0 and "first" not in w,
             "You can begin again once, with a Rare or Very Rare pill that you have seen fail.")  # fmt: skip
    w["first"] = w["check"]
    w["check"] = _check(sheet, dice, cp=w["first"]["cp"], **dict(_cooking(a, sheet, w, False), dc=w["first"]["dc"]))
    good = w["check"]["margin"] >= 0
    return dict(message=f"You pour your breath into the pot and bring it back to the boil. {'This time it takes.' if good else 'It fails again.'}", check=w["check"], cp=5)


def _crack(a, sheet, w, dice, n=1):
    """Open Cracks; past what the furnace can bear it bursts."""
    p = a["furnace"]
    if p["name"] == "The Honest Kettle" or _has(sheet, "street_doctor"):
        return dict(said="")
    p["cracks"] += n
    if p.get("body"):
        p["broken"] += [w["step"]] * n
    if p["cracks"] <= _bears(a, sheet):
        return dict(cracks=p["cracks"], said=f"{'You take' if p.get('body') else 'The furnace takes'} {some(n, 'new Crack')}.")
    phase = w.get("burn") or w["seats"][0]["phase"]
    if phase not in a["burns"]:
        a["burns"].append(phase)
    if known(sheet)["cl"] >= 21 and not a["fires"]:
        a["found"].append("Your Own")
    if p.get("body"):
        p.update(cracks=0, broken=[])
    else:
        a.update(shard=p, furnace=None)
    dc, flames = w["check"]["dc"], dice(3 * w["step"], 10)
    save = dice(1, 20)[0] + ability_modifiers(sheet).get("DEX", 0)
    return dict(
        burst=dict(dice=flames, save=save, damage=sum(flames) // (2 if save >= dc else 1)), radius=10 * w["step"], dc=dc, burn=phase,
        said=tell(f"Then {'you burst' if p.get('body') else 'the whole furnace bursts'}, and everything within {spoken(10 * w['step'])} feet burns. You keep a Burn of {phase} for life.",
                  "In the wreckage stands a fire that nobody lit, and it is looking at you." if "Your Own" in a["found"] else ""),
    )  # fmt: skip


def last(record, sheet, dice, *, want=0, refined="", broken="half", hide=False, rescue=True, sacrifice=False, credit=False, prodigy=None, burn=""):
    """Stop (``want=0``) or ask for more lines. ``broken`` is what becomes of a near miss: "half", "impurity" or "dregs"."""
    a = _state(record, sheet)
    w, p = _at(a, "last"), a["furnace"]
    h, step, powers, margin = known(sheet), w["step"], w["powers"], w["check"]["margin"]
    _require(want < len(_last_choices(w, sheet)), "You cannot ask for that many lines.")
    _require(not burn or _has(sheet, "burned_twice"), "You cannot choose your Burns.")
    _require(not credit or a["credits"], "There is nothing set aside in your ledger.")
    _require(not sacrifice or _home(a, living=True), "No living Pill Spirit stands at your furnace.")
    twin = None
    if prodigy is not None:
        twin = record["lots"][prodigy]
        _require(_has(sheet, "alchemical_prodigy") and step <= 2 + (h["cl"] >= 10) and not a["used"].get("prodigy"), "You cannot make two of this pill today.")
        _require(twin["step"] == step and _facts([twin])[0] == _facts(w["seats"])[0], "The second pill needs a Lord like the first.")
    w["burn"], clean = burn, p.pop("clean", False)
    receipt, said = dict(check=w["check"], hours=w["hours"]), []
    if margin < 0 and sacrifice:
        a["spirits"].remove(_home(a, living=True)[0])
        margin, w["rescued"] = 0, True
        said.append("Your Pill Spirit looks at you once and climbs into the pot. What had failed is whole.")
    elif margin < 0 and credit:
        margin = min(-1, margin + 2)
        a["credits"] -= 1
    if -5 <= margin < 0 and w["lift"] and rescue and _pinch(record["lots"], w["seats"][1]):
        margin, w["rescued"] = 0, True
        said.append("A second pinch of the Minister saves it.")
    if margin < 0:
        if not w["lift"]:
            said.append("You lift the lid at last, and there is nothing in there to put lines on.")
        if margin <= -6:
            del a["work"]
            return dict(receipt, message=tell(*said, "The Lots are ruined, and the pot bites back at you."), backlash=dice(step, 6), less=h["pb"] * clean)
        if broken == "dregs":
            del a["work"]
            a["dregs"] = min(h["pb"], a["dregs"] + 1)
            return dict(receipt, message=tell(*said, "You scrape out one dose of Bitter Dregs."), dregs=a["dregs"])
        w["broken"] = "" if clean else broken
        said.append("You get a pill out of it all the same, and the clean furnace forgives you the rest." if clean else
                    "You get a pill out of it all the same, and it works half as well." if broken == "half" else "You get a pill out of it all the same. It is not clean.")
    lines = _standing(a, w, margin)
    if want and margin >= 0:
        dc, bonus = _last_choices(w, sheet)[want], _last_bonus(a, w)
        rolls = dice(1, 20)
        gambler = _spirit(p) == "The Gambler" and _free(a, "bet")
        if rolls[0] + bonus < dc and ("The Gambler's Match" in powers or gambler):
            rolls += dice(1, 20)
            if "The Gambler's Match" not in powers:
                a["waits"]["bet"], w["cut"] = a["day"] + 30, True
            said.append("The first try slips, and you are given a second.")
        diff = rolls[-1] + bonus - dc
        receipt["last"] = dict(rolls=rolls, total=rolls[-1] + bonus, dc=dc)
        if diff <= -6 and _has(sheet, "burned_twice") and not a["used"].get("burned") and want < 4:
            a["used"]["burned"] = True
            diff = -5
        if diff <= -6 or diff < 0 and want == 4:
            del a["work"]
            crack = dict(said="") if diff > -6 or want == 1 and "The Drowned Sun" in powers else _crack(a, sheet, w, dice)
            said += ["The pill is gone.", crack.pop("said")]
            if diff <= -6:
                receipt["backlash"] = dice(step, 6)
                said.append("The pot bites back at you.")
            return dict(receipt, **crack, message=tell(*said))
        lines = lines + want if diff >= 0 else 1
        said.append("You have them." if diff >= 0 and want > 1 else "You have it." if diff >= 0 else "The lines slide off, and one is left.")
    if twin and margin >= 0:
        record["lots"].remove(twin)
        a["used"]["prodigy"] = True
        w["batch"] += 1
    p["made"] += 1
    over = step > max(2, p["step"] + (p["scars"] >= 6)) and p["step"] < 4
    if over or "The Furnace-Eater" in powers:
        crack = _crack(a, sheet, w, dice, over + ("The Furnace-Eater" in powers))
        said.append(crack.pop("said"))
        receipt.update(crack)
    if "burst" in receipt or p["name"] == "Madam Sieve" and p["made"] % 3 == 0:
        del a["work"]
        return dict(receipt, message=tell(*said, "The pill is gone with it." if "burst" in receipt else "The pill falls through the hole that nobody can find."))
    w.update(lines=max(1, min(_cap(sheet, w["lean"]), lines) - hide), hide=hide, refined=(refined or REFINED.get(w["seats"][0]["virtue"], "duration")) if margin >= 5 else "")
    return receipt | _storm(a, sheet, w, said)


def _storm(a, sheet, w, said):
    """Heaven comes for the best pills; the others are finished."""
    if w["step"] < 5 and (w["step"] < 4 or w["lines"] < 7):
        return _finish(a, sheet, w, said)
    w.update(next="tribulation", bolts=max(1, w["lines"] // 3) - ("What the Lightning Left" in w["powers"]))
    return dict(bolts=w["bolts"], lines=w["lines"], message=tell(
        *said, f"Your pill has {some(w['lines'], 'line')}, and the sky has noticed.",
        f"{some(w['bolts'], 'bolt')} will fall, and somebody has to stand under {'them' if w['bolts'] > 1 else 'it'}." if w["bolts"] else "The fire under your ribs opens its mouth and swallows the only bolt."))  # fmt: skip


def tribulation(record, sheet, dice, *, bearer, dex=0):
    """Who stands under the bolts: "you" or another willing person by name, "furnace" or "pill"."""
    a = _state(record, sheet)
    w = _at(a, "tribulation", "There is no storm over you.")
    n, rank, receipt = w["bolts"], a["rank"], {}
    fall = f"{some(n, 'bolt')} {'come' if n > 1 else 'comes'} down"
    if bearer == "pill":
        w["lines"] -= 3 * n
        said = [f"{fall} on the pill."]
    elif bearer == "furnace":
        receipt = _crack(a, sheet, w, dice, n)
        said = [f"{fall} on {'your own body' if _hands(a) else 'the furnace'}.", receipt.pop("said")]
    else:
        rolls = []
        for _ in range(n):
            save = dice(1, 20)[0] + dex
            damage = dice({4: 5, 5: 8, 6: 12}[w["step"]], 10)
            rolls.append(dict(save=save, dice=damage, damage=sum(damage) // (2 if save >= w["check"]["dc"] else 1)))
        receipt = dict(bearer=bearer, bolts=rolls, dc=w["check"]["dc"])
        said = [f"{fall}, and {'you stand' if bearer == 'you' else bearer + ' stands'} under {'them' if n > 1 else 'it'}."]
    if w["lines"] <= 0 or "burst" in receipt:
        del a["work"]
        return dict(receipt, message=tell(*said, "Only soot is left of the pill."))
    _deed(a, 7)
    w["lines"] = min(6 if _has(sheet, "street_doctor") else 9, w["lines"] + 1)
    return receipt | _finish(a, sheet, w, [*said, "The pill comes through with one line more.", _risen(a, rank)])


def _product(w, sheet):
    l, _, _, e = w["seats"]
    v, road, step, lines, lean = l["virtue"], e["virtue"], w["step"], w["lines"], w["lean"]
    if v == "Kills" and "The White Quiet" in w["powers"]:
        v = "Mends"
    pb, grade, cell = known(sheet)["pb"], GRADES[step - 1], CELLS[v, step]
    band = RULES["lines"][(lines - 1) // 2]
    recipe = RECIPES.get(w["recipe"], {})
    wrong = abs(lean) >= 4 and (step > 1 or road != "Feeds")  # a Common broth only warms you, whatever went wrong
    lasting = v == "Turns" and lean < 0 if wrong else recipe.get("lasting", False) if recipe else cell["permanent"] or v == "Feeds"
    quality = 0 if lasting else lines
    tier = min(6, step + (quality == 9)) - (road == "Feeds")
    cell = CELLS[v, max(1, tier)]
    scale = {"Strong": 1.5, "Thin": 0.5, "plain": 1}[w["strength"]]
    refined = w["refined"]
    factor = scale * RULES["roads"][road]["factor"] * (0.5 if w.get("broken") == "half" else 1)
    if w["enhance"] == "power" and v in ("Mends", "Opens"):
        factor *= 1.5
    dice = cell["dice"]
    if wrong:
        dice = dice if lean > 0 and v in ("Mends", "Kills") else []
        factor = RULES["roads"][road]["factor"] * (2 if v == "Mends" and lean > 0 else 1)
    elif recipe or not tier:
        dice = []
    duration = (cell["duration"] or 0) * scale * (2 if quality >= 5 else 1) * (2 if lean in (-2, -3) else 1)
    duration *= (2 if road == "Stills" else 1) * (1.5 if refined == "duration" else 1) * (2 if w["enhance"] == "duration" else 1)
    richer = 1.25 if scale == 1.5 or refined == "ap" else 0.5 if scale == 0.5 else 1
    save = 8 + pb + _key(sheet)
    return dict(
        name=w["name"], recipe=w["recipe"], virtue=v, step=step, tier=tier, phase=l["phase"], temper=l["temper"], strength=w["strength"],
        road=road, lean=lean, lines=lines, band=band["name"], maker=None if w["hide"] else sheet["identity"].get("name"),
        effect=recipe.get("effect") or cell["effect"], price=2 * grade["cost"] * band["factor"] if grade["cost"] else None, currency=grade["currency"],
        dice=[int(dice[0] * factor), dice[1]] if dice else [], bonus=pb * ((quality >= 3) + (refined == "power" and v in ("Mends", "Opens"))),
        maximum=quality >= 7, disadvantage=quality >= 5, duration=int(duration), mistake=wrong,
        base_dc=save, dc=save + (refined == "dc") + 2 * (w["enhance"] == "dc"), scale=factor,
        saturation=int(lasting and refined != "saturation" and w["enhance"] != "saturation"), hits=3 if "The Smith's Widow" in w["powers"] else 1,
        impurity=(w.get("broken") == "impurity") + any(lot.get("ashes", False) for lot in w["seats"]), delay=w["delay"], cut=w.get("cut", False),
        hard_to_notice="The Marsh Candle" in w["powers"], any_phase="Fever Without a Patient" in w["powers"],
        ap=int([0, 50, 150, 400, 1000, 3000, 10000][tier] * richer) if v == "Feeds" and not wrong and not recipe else 0,
    )  # fmt: skip


def _finish(a, sheet, w, said):
    pill, rank, ap = _product(w, sheet), a["rank"], 0
    if w["second"]:
        pill["second"] = _product(dict(w, seats=[dict(w["seats"][0], virtue=w["second"]), *w["seats"][1:]]), sheet)
    lines, facts, pair = w["lines"], _facts(w["seats"]), [pill["virtue"], pill["road"]]
    if pill["mistake"]:
        wrong = [pill["virtue"], "hot" if pill["lean"] > 0 else "cold"]
        a["mistakes"] += [wrong] * (wrong not in a["mistakes"])
    if "formula" not in w and not w.get("broken"):
        if pair not in a["pairs"] and not pill["mistake"]:
            a["pairs"].append(pair)
            ap = 25 * w["step"]
        if not any(page["facts"] == facts for page in a["book"]):
            a["book"].append(dict(name=w["name"], facts=facts, lots=[lot["name"] for lot in w["seats"]], sold=[], pill=pill, own=True))
        for deed, done in ((2, sum(r["own"] for r in a["book"]) >= 5), (3, lines >= 5), (9, lines == 9 and w["step"] >= 4)):
            if done:
                _deed(a, deed)
    doses = 12 if a["furnace"]["name"] == "The Bathtub of General Oh" else w["batch"] * (2 if w["revolution"] else 1)
    if w["step"] <= 2 and doses < 12:
        doses += (w["refined"] == "dose") + ("The Baker's Grudge" in w["powers"])
    fee = pill["price"] / 10 if a["furnace"].get("lent") and a["furnace"]["step"] == 4 and pill["price"] else 0
    said = [
        *said,
        f"You take out {'a pill that is not the one you wanted' if pill['mistake'] else pill['name'] if doses == 1 else some(doses, 'dose') + ' of ' + pill['name']}"
        + ("." if "formula" in w else f", and count {some(lines, 'line')}."),
        "The ashes will speak of it. They always do." if any(lot.get("ashes") for lot in w["seats"]) else "",
        _risen(a, rank),
    ]  # fmt: skip
    receipt = dict(pill=pill, ap=ap, doses=doses, fee=fee)
    if lines >= 7 and w["step"] >= 3 or w["recipe"] == "The Patient Assassin":
        w.update(next="catch", pill=pill, doses=doses)
        return dict(receipt, message=tell(*said, "It opens its eyes, looks at you and makes for the window."), dc=10 + lines)
    a["pills"].extend(dict(pill) for _ in range(doses))
    del a["work"]
    return dict(receipt, message=tell(*said))


def catch(record, sheet, dice, *, helpers=()):
    """``helpers``: the Dexterity bonus of each other person in the room, in turn."""
    a = _state(record, sheet)
    w = _at(a, "catch", "Nothing is running away from you.")
    dc, totals = 10 + w["lines"], []
    for bonus in [known(sheet)["pb"] + ability_modifiers(sheet).get("DEX", 0), *helpers]:
        totals.append(dice(1, 20)[0] + bonus)
        if totals[-1] >= dc:
            break
    caught = totals[-1] >= dc
    if caught:
        a["pills"].extend(dict(w["pill"]) for _ in range(w["doses"]))
    else:
        a["escaped"].append(dict(pill=w["pill"], until=a["day"] + 30))
    del a["work"]
    how = "You close your hand around it." if len(totals) == 1 else "You miss it, and somebody behind you does not."
    return dict(message=how if caught else "It slips between everybody's fingers and is out of the window. Whoever finds it in the next thirty days can eat it.", totals=totals, dc=dc, caught=caught)


# ---- The furnace ---------------------------------------------------------------------------------------

SPIRITS = [s["name"] for s in RULES["spirits"]]


def _wait(a, key, days, why):
    """Something that comes only once in so many days."""
    _require(a["day"] >= a["waits"].get(key, 0), why)
    a["waits"][key] = a["day"] + days


def _free(a, key):
    return a["day"] >= a["waits"].get(key, 0)


def furnace(record, sheet, dice, *, step=2, name="", shard=False, borrow=False, shed=None):
    """Buy a furnace, borrow one, cast one around the shard of your last, receive a famous one by ``name``, or fetch one from the shed."""
    a = _state(record, sheet)
    _require("work" not in a, "Your furnace is busy.")
    _require(not _hands(a), "You refine between your hands. No furnace will have you.")
    _require(not shard or a.get("shard"), "You have no shard of an old furnace.")
    _require(not borrow or a["rank"] >= step, "Nobody lends you a furnace like that yet.")
    title, price, currency, _ = POTS[step]
    if shed is not None:
        new, price, said = a["shed"].pop(shed), 0, "You carry it back to the stove."
    elif name in RULES["famous_furnaces"]:
        scars = {"Madam Sieve": 41, "The Honest Kettle": 0}.get(name, 9)
        new, price, said = _pot(2 if name == "The Honest Kettle" else 4, name, scars), 0, f"{name} stands on your stove."
        if scars:
            new["spirit"] = SPIRITS[dice(1, 6)[0] - 1]
    elif shard:
        old = a.pop("shard")
        new, said = _pot(step, old["name"], old["scars"]), f"The shard goes into the cast, and {old['name'] or 'the old furnace'} opens its eyes in a new belly."
        new["spirit"] = old["spirit"]
    elif borrow:
        new, price, said = _pot(step, lent=True), 0, f"They lend you a {title}." + " A tenth of every finished pill's price is theirs." * (step == 4)
    else:
        new, said = _pot(step), f"A {title} stands on your stove. It is only a pot so far."
    if a["furnace"] and not a["furnace"].get("lent"):
        a["shed"].append(a["furnace"])
    a["furnace"] = new
    return dict(message=said, furnace=new, price=price, currency=currency)


def mend(record, sheet, dice, *, lot=None, name="", clean=False):
    """Close one Crack with a Lot, or (``clean``) with a quiet hour once a month. A scarred furnace can be given a name."""
    a = _state(record, sheet)
    p = a["furnace"]
    if lot is None and not clean:
        _require(p["scars"] and not p["name"], "It has not earned a name yet.")
        p["name"] = name
        return dict(message=f"From now on it is {name}.", furnace=p)
    _require(p["cracks"], "Nothing in it is broken.")
    said, days = "The Crack closes and leaves no Scar.", 0
    if clean:
        _require(_has(sheet, "clean_furnace_method"), "You have not learned to do that without metal or clay.")
        _wait(a, "clean", 30, "That works once a month.")
    else:
        l = record["lots"][lot]
        why = _patches(a, l)
        _require(not why, why)
        record["lots"].pop(lot)
        days = 1
        if p.get("body"):
            p["broken"].remove(l["step"])
            said = f"You spend a day in bed with {l['name']}, and a Crack in you closes."
        else:
            p["scars"] += 1
            p["name"] = p["name"] or name
            said = f"You work {l['name']} into the Crack for a day. What is left of it is a Scar."
            if p["scars"] == 1:
                said += f" It has earned a name: {name}." if name else " It has earned a name."
            if p["scars"] == 3:
                p["spirit"] = SPIRITS[dice(1, 6)[0] - 1]
                said += f" At night something in the furnace clears its throat. {p['spirit']} is awake. {RULES['spirits'][SPIRITS.index(p['spirit'])]['told']}"
            said += {6: " It takes Lords now that it was never built for.", 9: " Everything that you cook in it has one more line from now on."}.get(p["scars"], "")
    p["cracks"] -= 1
    return dict(message=said, days=days, furnace=p)


def _patches(a, lot):
    """Why this Lot can't close a Crack, or ""."""
    p = a["furnace"]
    if p.get("body"):
        return "" if lot["virtue"] == "Mends" and lot["step"] in p["broken"] else f"Your body wants something that Mends, {' or '.join(GRADE[s - 1] for s in sorted(set(p['broken'])))}."
    return "" if lot["phase"] in ("Metal", "Earth") and lot["step"] == p["step"] else f"The furnace wants Metal or Earth, {GRADE[p['step'] - 1]}."


def unseal(record, sheet, dice):
    """Try the lid of The Closed One."""
    a = _state(record, sheet)
    p = a["furnace"]
    _require(_sealed(p), "There is no lid here that will not open.")
    fire = next((f["stage"] for f in a["fires"] if _active(f, a["day"])), 0)
    die = dice(1, 20)[0]
    total = die + ceil(a["rank"] / 2) + fire - p["cracks"] + 2 * ("Metal" in a["burns"])
    p["opened"] = total >= 25
    return dict(message="The lid comes off. For the first time in nine hundred years it is quiet in there. Then somebody, or something, breathes in." if p["opened"] else "The lid does not move. Whatever is in there knocks back.",
                die=die, total=total, dc=25, years_lost=1)  # fmt: skip


# ---- Fires ----------------------------------------------------------------------------------------------


def _sought(a, step):
    """The fires of this Grade that can still be asked after."""
    def open_to(name):
        lost = a["failures"].get(name, [])
        return name not in a["found"] + a["held"] and len(lost) < 3 and (not lost or a["day"] >= lost[-1] + 365)

    return [name for name, f in FIRES.items() if f["step"] == step and step < 6 and open_to(name)]


def find(record, sheet, dice, *, step=0, name="", cp=0):
    """A month of asking where people are afraid of a light: after a fire of this Grade, or after one that you know by name."""
    a = _state(record, sheet)
    step = FIRES[name]["step"] if name else step
    there = [n for n in _sought(a, step) if name in ("", n)]
    _require(there, "Nobody has anything left to tell you about a fire like that.")
    result = _check(sheet, dice, GRADES[step - 1]["dc"], cp)
    ember = result["rolls"][0] == 20 and known(sheet)["cl"] >= 21 and "The Ember From Before" not in a["held"] + a["found"]
    said = "You ask for a month, and the trail goes cold."
    if result["margin"] >= 0:
        name = name or there[dice(1, len(there))[0] - 1 if len(there) > 1 else 0]
        a["found"].append(name)
        said = f"You ask for a month, and then you know where one burns. {FIRES[name]['place']} They call it {name}."
    if ember:
        a["found"].append("The Ember From Before")
        said += " On the way home you meet something that is older than daylight. It looks as surprised as you are."
    return dict(result, message=said, fire=name if result["margin"] >= 0 else None, ember=ember, days=30)


def _eats(a, lot, fire, step):
    """Why this fire will not take this Lot, or ""."""
    if lot["virtue"] != fire["eats"]:
        return f"It eats what {fire['eats']}."
    return "" if lot["step"] == step else f"It wants something {GRADE[step - 1]}."


def tame(record, sheet, dice, *, name, lot=None, cp=0, refused=False, keep="fight", replace=0):
    """Put your hand into a fire that you have found. ``keep``: the line that the winner takes if another already lives in you."""
    a = _state(record, sheet)
    rule = FIRES[name]
    _require(name in a["found"], "You do not know where it burns.")
    if refused:
        return dict(message="It looks at you and wants nothing to do with you. Nothing happens. It does not even burn you.")
    why = _eats(a, record["lots"][lot], rule, rule["step"])
    _require(not why, why)
    result = _check(sheet, dice, GRADES[rule["step"] - 1]["dc"], cp)
    record["lots"].pop(lot)
    a["found"].remove(name)
    if result["margin"] < 0:
        lost = a["failures"].setdefault(name, [])
        lost.append(a["day"])
        return dict(result, message=f"It burns you to the elbow and is gone{' for good' if len(lost) == 3 else ' for a year'}.", damage=dice(2 * rule["step"], 10))
    f, rank = dict(name=name, stage=1, kept=[], hungry=0, fed=a["day"], out=0, eats=rule["eats"]), a["rank"]
    _deed(a, 4)
    a["held"].append(name)
    said = f"{name} moves in under your ribs." + " You should name an heir for it." * (name == "Grandmother's Coal")
    if len(a["fires"]) > _has(sheet, "married_to_the_flame"):
        f, contest, more = _fight(a, sheet, dice, a["fires"].pop(), f, keep, replace)
        result["contest"] = contest
        said += more
    a["fires"].append(f)
    return dict(result, message=tell(said, _risen(a, rank)), fire=f)


def _fight(a, sheet, dice, old, new, keep, replace):
    """Two fires and one hearth."""
    contest = [roll + 2 * f["stage"] for roll, f in zip(dice(2, 20), (old, new))]
    winner, loser = (old, new) if contest[0] >= contest[1] else (new, old)
    if winner["stage"] < 5 and known(sheet)["cl"] >= int(RULES["fire_stages"][winner["stage"]]["cl"]):
        winner["stage"] += 1
    if len(winner["kept"]) == 3:
        winner["kept"].pop(replace)
    winner["kept"].append([keep, loser["name"]])
    return winner, contest, f" There is room for one only. {winner['name']} wins, and keeps something that {loser['name']} knew."


def feed(record, sheet, dice, *, lot, flame=0, rise=False):
    """Still a fire's hunger, or (``rise``) bring it to its next stage."""
    a = _state(record, sheet)
    f = a["fires"][flame]
    stage = f["stage"] + rise
    _require(stage <= 5 and known(sheet)["cl"] >= int(RULES["fire_stages"][stage - 1]["cl"]), "Your Realm can't hold it any higher.")
    _require(rise or stage > 2, "It asks for nothing yet.")
    why = _eats(a, record["lots"][lot], f, stage if rise else stage - 2)
    _require(not why, why)
    record["lots"].pop(lot)
    f.update(stage=stage, hungry=0, fed=a["day"])
    return dict(message=f"{f['name']} eats, and rises. It is a {RULES['fire_stages'][stage - 1]['name']} now." if rise else f"{f['name']} has eaten.", stage=stage)


def offend(record, sheet, dice, *, flame=None, amends=False):
    """You did what your fire refuses, or (without ``flame``) denied the spirit of your furnace what it wants. ``amends``: you gave it after all."""
    a = _state(record, sheet)
    if flame is None:
        a["furnace"]["sulks"] = not amends
        return dict(message=f"{a['furnace']['spirit']} {'is on your side again' if amends else 'sulks and will not help you'}.")
    f = a["fires"][flame]
    days = 1 if _has(sheet, "well_kept_hearth") else 30
    f["out"] = a["day"] + days
    return dict(message=f"{f['name']} goes out. It will be back in {span(24 * days)}.", days=days)


def inherit(record, sheet, dice, *, eats, furnace, fight):
    """Take in the fire that stands in the wreckage: what it eats, and its two lines from fires that you have held."""
    a = _state(record, sheet)
    _require("Your Own" in a["found"], "Nothing stands in the wreckage.")
    _require(furnace in a["held"] and fight in a["held"], "Choose from fires that you have held.")
    a["found"].remove("Your Own")
    a["held"].append("Your Own")
    a["fires"].append(dict(name="Your Own", stage=1, kept=[], hungry=0, fed=a["day"], out=0, eats=eats, furnace=furnace, fight=fight))
    return dict(message="It comes to you out of the wreckage and needs no asking. This one is yours.")


def heir(record, sheet, dice, *, name):
    a = _state(record, sheet)
    _require(any("Grandmother's Coal" in [f["name"], *(k for _, k in f["kept"])] for f in a["fires"]), "You keep no fire that asks for an heir.")
    a["heir"] = name
    return dict(message=f"The coal will go to {name}.")


def death(record, sheet, dice):
    """The alchemist has died: who has the coal now."""
    a = _state(record, sheet)
    coal = any(f["name"] == "Grandmother's Coal" for f in a["fires"])
    if not coal:
        return dict(message="Your fires go looking for somebody else." if a["fires"] else "Your furnace goes cold.", heir=None, fires=[f["name"] for f in a["fires"]])
    gone = "heir" not in a
    return dict(message="The coal goes out for good. You named no heir." if gone else f"The coal is in {a['heir']}'s kitchen by morning.", heir=a.get("heir"), lost_for_good=gone)


def ashes(record, sheet, dice, *, cl, phase, temper, virtue):
    """The ashes of a person, as a Lot for The Lamp Among the Corpses."""
    a = _state(record, sheet)
    _require(any("The Lamp Among the Corpses" in _lines(f, "furnace") for f in a["fires"]), "No fire of yours would touch that.")
    lot = dict(name="the ashes of a person", step=_grade_at(cl), phase=phase, temper=temper, virtue=virtue, quality="Normal", ashes=True)
    record["lots"].append(lot)
    return dict(message="You sweep them together and tell them what they will be. They do not object.", lot=lot)


# ---- Time ------------------------------------------------------------------------------------------------


def _less(a, n):
    """Impurity leaves you. Somebody who was Ripe and is clean again never forgets it."""
    a["ripe"] = a.get("ripe", False) or a["impurity"] >= 12
    a["impurity"] = max(0, a["impurity"] - n)
    a["recovered"] = a.get("recovered", False) or a["ripe"] and not a["impurity"]


def advance(record, sheet, dice, *, days=0, hours=0, watched=True):
    """Time passes. ``watched``: somebody slept beside your slow pots every night. ``events`` says what came of it."""
    a = _state(record, sheet)
    old, passed, events = a["day"], 24 * days + hours, []
    whole, a["clock"] = divmod(a["clock"] + passed, 24)
    days = int(whole)
    now = a["day"] = old + days
    months = now // 30 - old // 30
    earned = {"GT": 0, "ST": 0}
    for sold in (s for page in a["book"] for s in page["sold"] if a["rank"] >= 5 and not s.get("beaten")):
        earned[sold["currency"]] += sold["price"] * ((now - sold["day"]) // 365 - (old - sold["day"]) // 365)
    events += [f"Your pages have earned you {money(n, c)}." for c, n in earned.items() if n]
    a["dry"] += days
    lost = min(a["impurity"], a["dry"] // 7)
    a["dry"] %= 7
    if lost:
        _less(a, lost)
        events.append("Without pills, some of the stain in you has gone.")
    a["exhaustion"] = max(0, a["exhaustion"] - days) if a["exhaustion"] > 0 else a["exhaustion"]
    for eaten in a["active"]:
        waits = min(eaten["wait"], passed)
        eaten["wait"] -= waits
        eaten["hours"] -= passed - waits
    a["active"] = [e for e in a["active"] if e["hours"] > 0]
    kept = _has(sheet, "well_kept_hearth")
    for f in a["fires"][:]:
        if f["stage"] < 3:
            continue
        before, f["hungry"] = f["hungry"], (now - f["fed"]) // (365 if kept else 30)
        if f["hungry"] >= 3:
            a["fires"].remove(f)
            events.append(f"{f['name']} has been hungry for too long, and leaves you.")
        elif f["hungry"] > before:
            events.append(f"{f['name']} is hungry and will do nothing for you until it has eaten.")
    for e in a["escaped"][:]:
        if now >= e["until"]:
            a["escaped"].remove(e)
            home = a["furnace"] and not a["furnace"]["cracks"]
            if home:
                a["spirits"].append(_spirit_of(e["pill"], sheet))
            events.append(f"Your runaway {e['pill']['name']} {'sits on the furnace one morning and asks whether it can stay' if home else 'was eaten by nobody. It lives somewhere out there now'}.")
    for s in a["spirits"][:]:
        if s["until"] is not None and now > s["until"]:
            a["spirits"].remove(s)
            events.append(f"The Pill Spirit {s['name']} bows and goes its own way.")
    bets = []
    if months and any("The Gambler's Match" == f["name"] and _active(f, now) for f in a["fires"]):
        bets = [1 if n == 2 else -1 for n in dice(months, 2)]
        events.append("On the first of the month your fire bet a tenth of your money on a coin. " + ("It was right." if sum(bets) > 0 else "It was wrong." if sum(bets) < 0 else "In the end you are where you were."))
    p = a["furnace"] or {}
    if p.get("name") == "Two-Thirds of a Dragon":
        for _ in range(now // 7 - old // 7):
            meal = next((l for l in record["lots"] if l["step"] == 3), None)
            p["hungry"] = meal is None
            if meal:
                record["lots"].remove(meal)
        if now // 7 > old // 7:
            events.append("Your furnace has found nothing Rare to eat, and will not add its pinch." if p["hungry"] else "Your furnace has eaten something Rare from your shelf.")
    if months and _spirit(p) == "The Thief":
        found = dict(name="a pinch of something that is not yours", step=min(p["step"], 1 + dice(1, 4)[0]), phase=PHASES[dice(1, 5)[0] - 1], temper=dice(1, 5)[0] - 3, virtue=VIRTUES[dice(1, 12)[0] - 1], quality="Normal", pinches=1)
        record["lots"].append(found)
        a["visitor"] = min(a.get("visitor", now + 365), now + 365)
        events.append("There is a pinch of something in the pot that you never bought.")
    if now >= a.get("visitor", now + 1):
        del a["visitor"]
        events.append("Somebody stands at your door and asks about a pinch that they are missing.")
    for pot in a["slow"][:]:
        if not watched:
            a["slow"].remove(pot)
            a["shed"].append(pot["furnace"])
            events.append(f"One night nobody slept beside {pot['work']['name']}. It is soup.")
    for kind, until in list(a["works"].items()):
        if old < until <= now:
            events.append(WORKS[kind]["done"])
            if kind in ("sect", "grand"):
                a["hall"] = kind
    message = f"{span(passed)} {'passes' if span(passed).startswith('one ') else 'pass'}."
    return dict(message=tell(message, *events), events=events, impurity_lost=lost, day=now, royalties=earned, bets=bets)


# ---- Belt and rest -----------------------------------------------------------------------------------------


def _loop(a, pill):
    taken = {p["loop"] for p in a["belt"]}
    a["belt"].append(dict(pill, loop=next(i for i in range(len(taken) + 1) if i not in taken)))


def belt(record, sheet, dice, *, pill=None, loop=None):
    """Hang a pill from your box on the belt, or put the one in this loop back into the box."""
    a = _state(record, sheet)
    said = "Your belt is as you left it."
    if loop is not None:
        p = a["belt"].pop(loop)
        a["pills"].append(p)
        said = f"You put {p['name']} back into the box."
    if pill is not None:
        _require(len(a["belt"]) < known(sheet)["pb"], "Every loop is full.")
        said = f"You hang {a['pills'][pill]['name']} on your belt."
        _loop(a, a["pills"].pop(pill))
    return dict(message=said, belt=a["belt"])


def _most_free(cl):
    return 1 + (cl >= 10) + (cl >= 20)


def _grey(page, cl):
    """Why this page can't fill a loop for nothing, or ""."""
    p = page["pill"]
    return "Free pills never Feed." if p["virtue"] == "Feeds" else "A named pill is never free." if p["recipe"] else ""


def free_pill(page, cl):
    """The Grey pill that a rest or the field furnace makes of a page."""
    p = page["pill"]
    step = min(p["step"], _most_free(cl))
    cell, road = CELLS[p["virtue"], step], RULES["roads"][p["road"]]
    dice = [int(cell["dice"][0] * road["factor"]), cell["dice"][1]] if cell["dice"] else []
    return dict(
        p, step=step, tier=step, free=True, lines=1, band="Grey", strength="plain", lean=0, bonus=0, dice=dice, effect=cell["effect"],
        duration=(cell["duration"] or 0) * (1 + (p["road"] == "Stills")), maximum=False, disadvantage=False, price=0, mistake=False,
        impurity=0, hits=1, scale=road["factor"], second=None, dc=p["base_dc"],
    )  # fmt: skip


def rest(record, sheet, dice, *, long=False, pages=None):
    """A rest. ``pages``: the book pages that fill the empty loops after a long one, the last morning's if not given."""
    a = _state(record, sheet)
    h = known(sheet)
    for key in ("cp", "hollow", "manners"):
        a["used"].pop(key, None)
    said = []
    if long:
        a.update(used={}, saturation=0)
        for key in ("pills", "belt"):
            a[key] = [p for p in a[key] if not p.get("free")]
        a["morning"] = a.get("morning", []) if pages is None else list(pages)
        for i in a["morning"][: h["pb"] - len(a["belt"])]:
            _require(not _grey(a["book"][i], h["cl"]), _grey(a["book"][i], h["cl"]))
            _loop(a, free_pill(a["book"][i], h["cl"]))
        said.append("You sleep, and in the morning you fill your belt." if a["morning"] else "You sleep.")
    else:
        said.append("You rest for an hour.")
        if _has(sheet, "clean_furnace_method") and a["furnace"]:
            a["furnace"]["clean"] = True
            if a["furnace"]["cracks"] and _free(a, "clean"):
                said.append(mend(record, sheet, dice, clean=True)["message"])
    benefits = not long or a["impurity"] < 6 or a["dry"] == 0
    return dict(
        message=tell(*said, "" if benefits else "You had no pill yesterday, and the night does nothing for you."), belt=a["belt"], benefits=benefits,
        stock=h["pb"] + _key(sheet) + h["pb"] * (_has(sheet, "sealed_dose") + 2 * _has(sheet, "field_alchemist")),
    )  # fmt: skip


# ---- The market and the book ----------------------------------------------------------------------------------


def _price(p, a):
    return p["price"] * (2 if a["rank"] == 9 else 1)


def sell(record, sheet, dice, *, place, pill=None, page=None, commission=None):
    """Sell a pill in this town or a page in this region. ``commission``: a poison to order, with the victim's CL."""
    a = _state(record, sheet)
    if page is not None:
        entry = a["book"][page]
        p = entry["pill"]
        _require(not any(x["region"] == place for x in entry["sold"]), "You have sold this page here.")
        _require(GRADES[p["step"] - 1]["cost"], "Nobody can name a price for a Secret page.")
        price = 20 * GRADES[p["step"] - 1]["cost"]
        entry["sold"].append(dict(region=place, day=a["day"], price=price, currency=p["currency"]))
        return dict(message=f"The page of {entry['name']} is sold for {money(price, p['currency'])}. Somebody is copying it already.", price=price, currency=p["currency"])
    p = a["pills"][pill]
    _require(p["price"], "Nobody can name a price for this.")
    price, fee = _price(p, a), 0
    if commission is None:
        key = f"{place}/{a['day'] // 30}"
        _require(a["towns"].get(key, 0) < max(1, a["rank"]), "This town has bought its share for the month.")
        a["towns"] = {k: n for k, n in a["towns"].items() if k.endswith(f"/{a['day'] // 30}")}
        a["towns"][key] = a["towns"].get(key, 0) + 1
        said = f"{p['name']} is sold for {money(price, p['currency'])}."
    else:
        price *= 100 if commission > 15 else 10
        said = f"They count out {money(price / 2, p['currency'])} without looking at you. The other half comes when it is done."
    if p["cut"]:
        fee = price / 10
        said += " A tenth of it is the Gambler's."
    a["pills"].pop(pill)
    return dict(message=tell(said), price=price, currency=p["currency"], advance=price if commission is None else price / 2, gambler=fee)


def page(record, sheet, dice, *, name="", half=False, bought=False, copy=None, lost=False, sold_by_other=False, beaten=None, region=""):
    """A named page comes to you (whole or ``half``), or a ``copy`` of somebody's own; or the world has done something with one of yours."""
    a = _state(record, sheet)
    rank, more = a["rank"], {}
    if beaten is not None:
        next(x for x in a["book"][beaten]["sold"] if x["region"] == region)["beaten"] = True
        said = f"Somebody there makes {a['book'][beaten]['name']} with more lines than you. That page pays you nothing any more."
    elif sold_by_other:
        _deed(a, 5)
        said = "Somebody you have never met sells pills from a page that you wrote."
    elif copy is not None:
        a["book"].append(dict(copy, sold=[], own=False))
        said = f"You have {copy['name']} in your book now. So does whoever wrote it."
    elif lost:
        a["pages"].remove(name)
        said = f"The page of {name} is gone."
    else:
        a["halves" if half else "pages"].append(name)
        said = f"You have {'half ' * half}the page of {name}."
        if bought:
            grade = GRADES[RECIPES[name]["step"] - 1]
            more = dict(price=20 * grade["cost"], currency=grade["currency"])
            said += f" It costs you {money(more['price'], more['currency'])}."
    return dict(more, message=tell(said, _risen(a, rank)), rank=a["rank"])


def _shopping(a, recipe="", page=None):
    """What a prescription asks for, as Lots."""
    if recipe:
        r = RECIPES[recipe]
        return [dict(s, step=r["step"], quality="Normal") for s in r["seats"]], r["step"]
    entry = a["book"][page]
    step = entry["pill"]["step"]
    lots = [dict(name=name, phase=f[0], temper=f[1], virtue=f[2] or "Feeds", step=step, quality="Normal") for name, f in zip(entry["lots"], entry["facts"])]
    return lots, step


def _not_sold(a, step):
    return "No market has anything so rare." if step > 3 else "The pharmacies show you nothing Rare yet." if step == 3 and a["rank"] < 3 else ""


def buy(record, sheet, dice, *, recipe="", page=None, qi=0):
    """Buy what one pill asks for: the Lord whole and a pinch of each other. From Rare on nobody sells the Lord of a named page."""
    a = _state(record, sheet)
    lots, step = _shopping(a, recipe, page)
    why = _not_sold(a, step)
    _require(not why, why)
    _require(not qi or step <= 2 and qi <= known(sheet)["pb"] and any("qi_cultivation" in p for p in known(sheet)["paths"]), "Your breath can't stand in for these.")
    grade, odd = GRADES[step - 1], bool(recipe) and step >= 3
    price = grade["cost"] * (0.75 if odd else 1) * (1.25 if _has(sheet, "poison_furnace") and lots[0]["virtue"] == "Mends" else 1)
    price = 0 if _has(sheet, "street_doctor") and step <= 2 else max(0, price - 25 * qi)
    got = [lots[0]] * (not odd) + [dict(l, pinches=1) for l in lots[1:]]
    record["lots"] += got
    said = f"You have everything for {recipe or a['book'][page]['name']}, for {money(price, grade['currency'])}." if price else "People give you what you need and will not hear of money."
    return dict(message=said + f" All but the Lord: {lots[0]['name']} is on no market, and somebody will have to be sent for it." * odd,
                price=price, currency=grade["currency"], cp=qi, missing=lots[0]["name"] if odd else None)  # fmt: skip


def honour(record, sheet, dice, *, rank):
    """Once a year, what a Rank from 7 to 9 opens: 7 a Legendary Lot offered at its price, 8 a power's favour, 9 a pupil with a Legendary Lot."""
    a = _state(record, sheet)
    _require(a["rank"] >= rank, "Nobody thinks of you for that yet.")
    _wait(a, f"honour{rank}", 365, "That comes once a year.")
    return dict(
        message={7: "Somebody offers you a Legendary Lot before anybody else has heard of it.", 8: "A power of your region owes you a favour: a pardon, free passage, or a Legendary Lot.",
                 9: "Somebody stands before your door with a Legendary Lot and asks to be taught."}[rank],
        offer={7: "lot for its price", 8: "favour", 9: "pupil with a lot"}[rank], step=5, price=1000 if rank == 7 else 0, currency="GT",
    )  # fmt: skip


def duel(record, sheet, dice, *, opponent_rank, ours, theirs, stake, witnesses=9, supper=False):
    """Two stoves: each side ``{"lines", "high", "cracked"}``. The Polite Supper: each side ``{"alive", "left"}``."""
    a = _state(record, sheet)
    _require(supper or witnesses >= 9, "A duel needs nine witnesses.")

    def score(side):
        if supper:
            return (side["alive"] and not side["left"], False)
        return (-1, False) if side["cracked"] else (side["lines"], side["high"])

    mine, other, rank = score(ours), score(theirs), a["rank"]
    won = mine > other
    if won and opponent_rank >= 5 and not supper:
        _deed(a, 6)
    said = ("You are still sitting when the tea is served." if supper else "You have won, and nine people saw it.") if won else "You shake hands and hate each other." if mine == other else "You have lost."
    return dict(message=tell(said, _risen(a, rank)), won=won, draw=mine == other, stake=stake, rank=a["rank"])


# ---- The physician and the poisoner ----------------------------------------------------------------------------

TEMPER = {2: "Hot", 1: "Warm", 0: "Even", -1: "Cool", -2: "Cold"}


def illness(record, sheet, dice, *, name="", cl=1, poison=None):
    """Somebody is ill with this, or with a ``poison``. ``cl``: theirs, or that of whoever laid the curse."""
    a = _state(record, sheet)
    if poison:
        case = {k: poison[k] for k in ("step", "phase", "temper", "name")}
    else:
        row = next(r for r in RULES["illnesses"] if r["name"] == name)
        step = {"Hidden Injury": 2 + sum(cl >= n for n in (10, 15, 20)), "Qi Deviation": 3 + (cl >= 10) + (cl >= 20), "A curse laid by a person": _grade_at(cl)}.get(name) or GRADE.index(row["grade"]) + 1
        case = dict(name=name, step=step, phase=PHASES[(dice(1, 10)[0] - 1) // 2], temper=[2, 1, -1, -2][dice(1, 4)[0] - 1])
    a["patient"] = dict(case, wrong=0)
    return dict(message=f"They are ill with {row.get('told', name) if name else case['name']}. Nobody has read it yet.", name=case["name"])


def fingers(record, sheet, dice, *, facts=("step", "phase"), cp=0):
    """Three Fingers on a wrist. ``facts``: the two that you want to know."""
    a = _state(record, sheet)
    _require("patient" in a, "Nobody here is ill.")
    case = a["patient"]
    check = _check(sheet, dice, 10 + 3 * case["step"], cp)
    domains = {"step": range(1, 7), "phase": PHASES, "temper": (-2, -1, 0, 1, 2)}
    answer = {k: case[k] for k in (domains if check["margin"] >= 5 else facts)}
    if check["margin"] < 0:
        k = facts[dice(1, 2)[0] - 1]
        answer[k] = domains[k][(domains[k].index(answer[k]) + 1) % len(domains[k])]
    case["read"] = answer
    told = dict(step=lambda v: f"it is {GRADE[v - 1]}", phase=lambda v: f"it is of {v}", temper=lambda v: f"it runs {TEMPER[v]}")
    return dict(message=f"You hold the wrist and count: {listed(told[k](v) for k, v in answer.items())}.", facts=answer, cp=cp, minutes=10, range=30 if _has(sheet, "across_the_room") else 0)


def _cures(case, p):
    return (p["virtue"] == "Mends" and not p.get("mistake") and p["step"] >= case["step"] and p["lean"] == -case["temper"]
            and (breaks(p["phase"], case["phase"]) or p.get("any_phase", False)))  # fmt: skip


def cure(record, sheet, dice, *, pill):
    a = _state(record, sheet)
    _require("patient" in a, "Nobody here is ill.")
    case, p, rank = a["patient"], a["pills"].pop(pill), a["rank"]
    step, doctor = case["step"], _has(sheet, "street_doctor")
    if not _cures(case, p):
        case["wrong"] += 1
        dying = case["wrong"] >= 3
        return dict(message="That was the wrong pill, and it hurts them." + " They fall down and hardly breathe." * dying, cured=False, damage=dice(step, 10), dying=dying)
    del a["patient"]
    if step == 5:
        _deed(a, 8)
    if doctor and step == 4:
        a["doctor"] = True
    if doctor and step == 6:
        a.update(rank=9, deeds=list(range(1, 10)))
    days = [0, 0, 7, 30, 365, -1][step - 1]
    days = ceil(days / 4) if doctor else days
    if a["exhaustion"] != -1 and (days == -1 or days > a["exhaustion"]):
        a["exhaustion"] = days
    tired = f"It has gone out through your hands, and you will be tired {'for the rest of your life' if days == -1 else 'for ' + span(24 * days)}." if days else ""
    return dict(message=tell(f"{case['name']} leaves them.", "They are ten years younger." if case["name"] == "Old age" else "", tired, _risen(a, rank)),
                cured=True, exhaustion_days=a["exhaustion"], years_back=10 * (case["name"] == "Old age"))  # fmt: skip


def transfer(record, sheet, dice, *, consent=True, draw=0):
    """Hand the exhaustion of a cure to somebody with a touch, or ``draw`` their Impurity into yourself."""
    a = _state(record, sheet)
    if draw:
        n = min(3, draw)
        a["impurity"] += n
        return dict(message="In a day you draw it out of them and into yourself.", days=1, drawn=n)
    _require(a["exhaustion"], "You carry nothing that you could hand on.")
    days, a["exhaustion"] = a["exhaustion"], 0
    return dict(message="They nod, and take it from you." if consent else "You touch their shoulder and wish them well. They will wonder why they are so tired. You will not.", days_carried=days, heart_demon=not consent)


def poison(record, sheet, dice, *, pill, passive):
    """Put a poison into somebody's soup. ``passive``: the better of their passive Perception and Insight."""
    a = _state(record, sheet)
    p = a["pills"][pill]
    _require(p["road"] == "Hides", "They would taste this. It has to be cooked for the soup.")
    a["pills"].pop(pill)
    if passive - 5 * p["hard_to_notice"] >= p["dc"]:
        return dict(message="They lift the spoon, look at it, and put it down.", noticed=True)
    illness(record, sheet, dice, poison=p)
    a["patient"].update(poison=p, starts=a["day"] + p["delay"])
    return dict(message=f"The bowl comes back empty. {'It will wait for ' + span(24 * p['delay']) + '.' if p['delay'] else 'It begins now.'}", noticed=False, starts=a["day"] + p["delay"])


def onset(record, sheet, dice, *, con):
    """The poison begins: the victim's save, with their Constitution bonus."""
    a = _state(record, sheet)
    case = a["patient"]
    _require(a["day"] >= case["starts"], "The poison is still waiting.")
    p = case.pop("poison")
    rolls = dice(1 + p["disadvantage"], 20)
    total = min(rolls) + con
    saved = total >= p["dc"]
    result = dict(rolls=rolls, total=total, dc=p["dc"], saved=saved)
    if p["dice"]:
        n, s = p["dice"]
        result["damage"] = ((n * s if p["maximum"] else sum(dice(n, s))) + p["bonus"]) // (1 + saved)
    if saved:
        del a["patient"]
        return dict(result, message="They are sick for an hour and never learn why.")
    return dict(_named(p, sheet, dice), **result, message="It begins, and it does what it was made for.")


# ---- Eating ----------------------------------------------------------------------------------------------------


def _named(p, sheet, dice):
    """What the page of a named pill gives, as facts for whoever settles it."""
    rule = {} if p["mistake"] else RECIPES.get(p["recipe"], {}).get("result", {})
    found = {k: v for k, v in rule.items() if k not in ("once", "hours")}
    if "damage" in rule:
        found["rolls"] = dice(*rule["damage"])
    if rule.get("pb_checks"):
        found["bonus"] = known(sheet)["pb"]
    return found


def _does(p, sheet, dice):
    """The numbers of one swallowed pill."""
    out = dict(effect=p["effect"], ap=p["ap"]) | _named(p, sheet, dice)
    if p["dice"]:
        n, s = p["dice"]
        rolls = [s] * n if p["maximum"] else dice(n, s)
        out.update(dice=rolls, amount=sum(rolls) + p["bonus"] + _key(sheet) * (p["virtue"] == "Mends" and _has(sheet, "medicine_saint")))
    if p["lean"] in (2, 3):
        out["fire"] = dice(p["step"], 6)
    if p.get("second"):
        out["second"] = _does(p["second"], sheet, dice)
    return out


def _told(p):
    """What the eater feels."""
    if p["mistake"]:
        return "That was not the pill you wanted. " + mistake(RULES["mistakes"][p["virtue"]]["told"], p["lean"], p["tier"], spoken)
    recipe = RECIPES.get(p["recipe"], {})
    said = recipe.get("told") or recipe.get("effect") or (RULES["swallowed"][p["virtue"]] + "." if p["tier"] else "It only warms you.")
    return said + " It burns all the way down." * (p["lean"] in (2, 3))


def _hours(p):
    """How long a pill eaten now stays in the body: hours, and how long it waits first."""
    if p["road"] in ("Wakes", "Turns") and not p["mistake"]:
        return {"Wakes": 24, "Turns": 1}[p["road"]], 0
    if p["mistake"]:
        side = "hot" if p["lean"] > 0 else "cold"
        last = re.search(r"T (minute|hour|day)s", RULES["mistakes"][p["virtue"]][side])
        hours = p["tier"] * {"minute": 1 / 60, "hour": 1, "day": 24}[last[1]] if last else 24 * 10 ** (p["step"] - 1) if (p["virtue"], side) == ("Stills", "cold") else 0
    else:
        hours = RECIPES.get(p["recipe"], {}).get("result", {}).get("hours", p["duration"] / 600)
    return hours, int(p["road"] == "Stills")


def eat(record, sheet, dice, *, pill, extra=False):
    """Swallow a pill between the fights. ``extra``: the one that an Alchemical Constitution takes without a save."""
    a = _state(record, sheet)
    p = a["pills"][pill]
    named = "" if p["mistake"] else p["recipe"]
    once = RECIPES.get(named, {}).get("result", {}).get("once")
    _require(not once or named not in a["once"], "That pill works once in a life, and you have had yours.")
    _require(p["virtue"] != "Opens" or named or not a["used"].get("cp"), "Rest first. Your meridians take no more from a pill.")
    a["pills"].pop(pill)
    a["dry"], gain, receipt, wasted = 0, p["impurity"], {}, False
    if p["saturation"]:
        prior = a["saturation"]
        a["saturation"] += 1
        gain += bool(prior)
        if prior and extra and _has(sheet, "alchemical_constitution") and not a["used"].get("extra"):
            a["used"]["extra"] = True
        elif prior:
            rolls = dice(2 if a.get("recovered") else 1, 20)
            receipt = dict(rolls=rolls, total=max(rolls) + ability_modifiers(sheet).get("CON", 0), dc=10 + 2 * prior)
            wasted = receipt["total"] < receipt["dc"]
    stain = gain if a.get("pure_until", 0) <= a["day"] else 0
    a["impurity"] += stain
    more = "It leaves a stain in you." if stain else ""
    if wasted:
        return dict(receipt, ap=0, impurity=stain, message=tell("You are full of pills. This one passes through you and does nothing.", more))
    if p["virtue"] == "Kills" and "Water" in a["burns"]:
        return dict(receipt, ap=0, impurity=stain, message="You taste nothing, and nothing happens. No poison has any business with you.")
    if once:
        a["once"].append(named)
    if p["virtue"] == "Opens" and p["dice"] and not p["mistake"]:
        a["used"]["cp"] = True
    if p["mistake"] and p["virtue"] == "Feeds" and p["lean"] < 0:
        a["pure_until"] = a["day"] + p["step"]
    hours, wait = _hours(p)
    if hours >= 1 / 6:
        a["active"].append(dict(pill=p, hours=hours, wait=wait))
    sleeps = {"Wakes": "It lies down in you and waits for your blood.", "Turns": "Nothing happens to you. Somebody is going to be sorry."}.get(p["road"], "") if not p["mistake"] else ""
    if "ends" in RECIPES.get(named, {}).get("result", {}) and "impurity" in RECIPES[named]["result"]["ends"]:
        _less(a, a["impurity"])
    return dict(receipt, **_does(p, sheet, dice), hours=hours, impurity=stain, message=tell(sleeps or _told(p), more))


def give(record, sheet, dice, *, pill):
    """Hand a pill to somebody: what it does to them, for whoever keeps their record."""
    a = _state(record, sheet)
    p = a["pills"].pop(pill)
    hours, wait = _hours(p)
    return dict(_does(p, sheet, dice), message=f"You give {p['name']} away.", pill=p, hours=hours, waits=wait, impurity=p["impurity"], saturation=p["saturation"])


def raw(record, sheet, dice, *, lot):
    """With the Wood Burn, a raw Lot mends you."""
    a = _state(record, sheet)
    _require("Wood" in a["burns"], "Nobody can live on that.")
    item = record["lots"].pop(lot)
    rolls = dice(item["step"], 8)
    return dict(message=f"You eat {item['name']} raw, and the moss in your scar stirs.", rolls=rolls, hp=sum(rolls))


def purify(record, sheet, dice, *, burn=None):
    """A Purification Formula for yourself: some Impurity, or a Burn with both its halves."""
    a = _state(record, sheet)
    _require(_has(sheet, "purification_formula"), "You have not learned this formula.")
    if burn:
        a["burns"].remove(burn)
        said = f"The Burn of {burn} heals, and what it gave you goes with it."
    else:
        _less(a, dice(1, 4)[0])
        said = "The formula draws the stain out of you." if not a["impurity"] else "The formula draws some of the stain out of you."
    return dict(message=said, gt=50, cp=5, impurity=a["impurity"])


def hollow(record, sheet, dice):
    a = _state(record, sheet)
    _require(a["impurity"] >= 9, "You are not hollow enough for that.")
    _require(not a["used"].get("hollow"), "It fills again when you have rested.")
    a["used"]["hollow"] = True
    return dict(message="The hollow in you fills by itself.", restore_cp=2 * known(sheet)["pb"])


def inspect(record, sheet, dice, *, lot=None, pill=None, taste=False, distance=0, food=None, passive=0, dc=0):
    """Study a Lot of yours or somebody's ``pill``, ``taste`` a crumb of it, or (Table Manners) look at ``food`` that you are offered."""
    a = _state(record, sheet)
    if food is not None:
        _require(_has(sheet, "table_manners"), "You eat what you are given.")
        _require(not a["used"].get("manners"), "You have been polite once already. Rest first.")
        a["used"]["manners"] = True
        unseen = passive < 8 + known(sheet)["pb"] + _key(sheet)
        return dict(message="You know what is in it" + (", and you could hand it back without anybody noticing." if unseen else ", and they are watching your hands."), food=food, unnoticed=unseen)
    if lot is not None:
        l = record["lots"][lot]
        nose = _has(sheet, "apothecarys_nose") and distance <= 30 and l["step"] <= 4
        if nose or _has(sheet, "pill_appraisal_furnace_mastery") and not distance and l["step"] <= 3:
            return dict(message=f"One breath, and you know all there is to know about {l['name']}.", lot=l)
        pill = l
    elif taste:
        _require(a["rank"] >= 2, "To you it tastes of pill.")
        _require("Water" not in a["burns"], "You have not tasted anything since your furnace burst.")
        mine = pill["maker"] != sheet["identity"].get("name") and any(r["own"] and r["name"] == pill["name"] for r in a["book"])
        hand = f"{pill['maker']} made it." if pill["maker"] else "Whoever made it hid their hand."
        return dict(message=tell(f"A crumb is enough. Its Lord {pill['virtue']}, and it runs {TEMPER[max(-2, min(2, pill['lean']))]}.", hand, "And it is your page that they made it from." if mine else ""),
                    yours=mine, **{k: pill[k] for k in ("virtue", "lean", "maker")})  # fmt: skip
    eyes = _has(sheet, "pill_master")
    advantage = eyes or _has(sheet, "pill_appraisal_furnace_mastery")
    if advantage and pill["step"] <= 2:
        return dict(message=f"You recognise it: {pill['name']}.", minutes=1 if eyes else 10, item=pill)
    check = _check(sheet, dice, dc or GRADES[pill["step"] - 1]["dc"], mode=int(advantage))
    good = check["margin"] >= 0
    return dict(check, message=f"You turn it in the light until you are sure: {pill['name']}." if good else "You turn it in the light, and it tells you nothing.", item=pill if good else None)


# ---- Spirits, halls and long work -----------------------------------------------------------------------------------

WORKS = dict(
    sect=dict(gt=500, days=30, done="Your pill hall opens its doors."),
    grand=dict(gt=5000, days=365, done="Your Grand Pill Hall stands. Armies will ask for it by name."),
    well=dict(gt=0, days=1095, done="The well is deep enough. It waits for its pill."),
)


def _spirit_of(p, sheet, until=None):
    return dict(name=p["name"], ac=15, hp=4 * known(sheet)["cl"], fly=30, until=until)


def awaken(record, sheet, dice, *, pill, living=False):
    """Wake a pill. ``living``: bind it for seven days, so that it can also give itself for a failed pill."""
    a = _state(record, sheet)
    p = a["pills"][pill]
    _require(p["step"] >= 3, "Only a Rare pill or a better one has anybody in it.")
    _require(p["lines"] >= 7 or _has(sheet, "pill_spirit_creation"), "You have not learned to wake a pill that sleeps.")
    _require(not living or p["step"] >= 4 and _has(sheet, "living_pill_spirit"), "Only a Very Rare pill can be bound like that, by somebody who has learned it.")
    _require(not living or not _home(a, living=True), "One living spirit is bound to you already.")
    result = dict(cp=0)
    if p["lines"] < 7:
        result = dict(_check(sheet, dice, 20 + p["step"]), cp=6)
        if result["margin"] < 0:
            return dict(result, message="You call it by its name, and it sleeps on.")
    spirit = _spirit_of(p, sheet, a["day"] + 7 if living else None)
    a["pills"].pop(pill)
    a["spirits"].append(spirit)
    return dict(result, message=tell(f"{p['name']} opens its eyes and asks what there is to do."), spirit=spirit)


def hall(record, sheet, dice, *, grand=False):
    """Found a Sect Pill Hall, or make it a Grand one."""
    a = _state(record, sheet)
    kind = "grand" if grand else "sect"
    _require(_has(sheet, "grand_pill_hall" if grand else "sect_pill_hall"), "You have not learned to run such a hall.")
    _require(kind not in a["works"], "It is yours already.")
    _require(not grand or a["hall"] == "sect", "It grows out of a Sect Pill Hall.")
    work = WORKS[kind]
    a["works"][kind] = a["day"] + work["days"]
    return dict(message=f"You pay {money(work['gt'], 'GT')}, and the builders begin. It will take {span(24 * work['days'])}.", gt=work["gt"], ready=a["works"][kind])


def order(record, sheet, dice, *, kind, page=None, lot=None):
    """What a Grand Pill Hall does: ``pills`` from a page in bulk, ``supply`` of an army, ``relief`` of an epidemic, ``pupils``, or to ``keep`` a Heavenly Material."""
    a = _state(record, sheet)
    _require(a["hall"] == "grand", "That takes a Grand Pill Hall.")
    if kind == "keep":
        _require("stored" not in a, "The vault holds one thing only.")
        a["stored"] = record["lots"].pop(lot)
        return dict(message=tell(f"{a['stored']['name']} lies in the vault of your hall. Nothing will spoil it there."), stored=a["stored"])
    if kind == "pills":
        entry, doses = a["book"][page], 2 * known(sheet)["pb"]
        step = entry["pill"]["step"]
        _require(step <= 3 and not entry["pill"]["recipe"], "The hall cooks Common, Uncommon and Rare pills from your own pages.")
        _wait(a, "bulk", 30, "The stoves of your hall are busy for the rest of this month.")
        p, grade = free_pill(dict(pill=dict(entry["pill"], virtue=entry["facts"][0][2])), 20), GRADES[step - 1]
        p.pop("free")
        a["pills"] += [dict(p, price=2 * grade["cost"]) for _ in range(doses)]
        return dict(message=f"By the end of the month your hall has made {some(doses, 'plain dose')} of {entry['name']}.", doses=doses, price=doses * grade["cost"], currency=grade["currency"], days=30)
    return dict(message=dict(supply="Wagons with your mark go out to the army.", relief="Your people carry their boxes into the sick quarter and begin to count pulses.", pupils="New faces sweep the ashes in your hall.")[kind], hall=kind)


def invest(record, sheet, dice, *, gt):
    """Write a purchase into the Pill Sovereign's Ledger."""
    a = _state(record, sheet)
    _require(_has(sheet, "pill_sovereign"), "You keep no such ledger.")
    _require(gt >= 100, "The ledger takes no note of less than a hundred gold taels.")
    a["credits"] = min(known(sheet)["pb"], a["credits"] + 1)
    return dict(message="You write the purchase into your ledger.", credits=a["credits"], gt=gt)


def slow(record, sheet, dice):
    """Leave the pot on the fire for years. It needs somebody beside it every night and one Lot of its Grade each year."""
    a = _state(record, sheet)
    w = _at(a, "assistant", "Only a pot that has just been lit can stay on the fire.")
    _require(not _hands(a), "You can't hold your hands together for ten years.")
    a["slow"].append(dict(work=w, furnace=a["furnace"], since=a["day"], fed=0))
    del a["work"]
    a["furnace"] = None
    return dict(message=tell(f"{w['name']} stays on the fire. Somebody has to sleep beside it from now on, every night."))


def _aged(a, pot):
    """The full years that count, and the Grades that they have given."""
    years = min((a["day"] - pot["since"]) // 365, pot["fed"])
    return years, min(6 - pot["work"]["step"], (years >= 10) + (years >= 100))


def tend(record, sheet, dice, *, pot, lot=None):
    """Give a slow pot its Lot for a year or, without one, bring it back to the stove and go on with it."""
    a = _state(record, sheet)
    p = a["slow"][pot]
    w = p["work"]
    if lot is not None:
        _require(record["lots"][lot]["step"] == w["step"], f"The pot wants something {GRADE[w['step'] - 1]}.")
        l = record["lots"].pop(lot)
        p["fed"] += 1
        return dict(message=tell(f"{l['name']} goes into the pot. It has been fed for {some(p['fed'], 'year')}."), fed=p["fed"])
    _require("work" not in a, "Something else is on your fire.")
    years, up = _aged(a, p)
    w["dc"] += GRADES[w["step"] + up - 1]["dc"] - GRADES[w["step"] - 1]["dc"]
    w["step"] += up
    a["slow"].remove(p)
    if a["furnace"]:
        a["shed"].append(a["furnace"])
    a.update(furnace=p["furnace"], work=w)
    return dict(message=f"You sit down before the old pot again after {some(years, 'year')}. " + (f"What is in there has become {GRADE[w['step'] - 1]}." if up else "What is in there is what it was."), years=years, step=w["step"])


def well(record, sheet, dice, *, pill=None):
    """The Town Well: begin to dig, and after three years lower the pill into it."""
    a = _state(record, sheet)
    if pill is None:
        a["works"]["well"] = a["day"] + WORKS["well"]["days"]
        return dict(message="You begin to dig. It will take three years.", ready=a["works"]["well"])
    p = a["pills"][pill]
    _require(a["day"] >= a["works"].get("well", a["day"] + 1), "The well is not deep enough yet.")
    _require(p["step"] == 5 and p["virtue"] == "Mends" and p["road"] == "Feeds" and not p["mistake"], "It wants a Legendary broth that Mends.")
    a["pills"].pop(pill)
    del a["works"]["well"]
    a["well_until"] = a["day"] + 3650
    return dict(message="On the first day of the year you lower the pill into the water. For ten years nobody who drinks here falls ill with anything that a good doctor could not cure, and every child born here will be a little tougher than its parents.",
                until=a["well_until"], illness_below=4, children_constitution=1)  # fmt: skip


def _slow_check(a, sheet, dice, dc, cp):
    """The one check of a recipe that knows no dares."""
    powers = [line for f in a["fires"][:1] if _active(f, a["day"]) for line in _lines(f, "furnace")]
    terms = _cooking(a, sheet, dict(dc=dc, dares=0, high=False, revolution=False, powers=powers), False)
    return _check(sheet, dice, cp=cp, **terms), powers


def _family(name):
    return RECIPES[name]["formula"].get("chosen")


def _untaught(a, sheet, name):
    """Why this great formula can't be made, or ""."""
    f = RECIPES[name]["formula"]
    if not _has(sheet, f["talent"]) or _family(name) and name not in a["formulas"]:
        return "You have not learned this formula."
    if f.get("page") and name not in a["pages"]:
        return "You need its lost scripture."
    if f.get("limit") == "life" and "made " + name in a["once"]:
        return "You have made yours. There is one in a life."
    if not _free(a, "great") and f.get("limit") == 365:
        return "You have made a pill like this within the year."
    pot = a["furnace"] or {}
    return "" if pot.get("body") or pot.get("step", 0) >= 4 else "It needs a Spirit Furnace."


def learn(record, sheet, dice, *, name):
    """Choose the formula that Heaven-Defying Pill or Eternal Pill Formula teaches you. One for each."""
    a = _state(record, sheet)
    _require(_family(name) and _has(sheet, RECIPES[name]["formula"]["talent"]), "Nobody has taught you that.")
    _require(not any(_family(n) == _family(name) for n in a["formulas"]), "You have chosen already.")
    a["formulas"].append(name)
    return dict(message=f"You learn the {name} by heart, and burn what you wrote down.")


def formula(record, sheet, dice, *, name, cp=0, again=False):
    """One of the great pills of a talent: one check, and a bolt for a Legendary one. ``again``: 5 CP for a second try at a Very Rare one."""
    a = _state(record, sheet)
    _require("work" not in a, "Something is already on your fire.")
    why = _untaught(a, sheet, name)
    _require(not why, why)
    r = RECIPES[name]
    f, grade = r["formula"], GRADES[r["step"] - 1]
    check, powers = _slow_check(a, sheet, dice, f["dc"], cp)
    costs = dict(cp=cp, price=grade["cost"], currency=grade["currency"], hours=f["hours"], heavenly_material=r["step"] == 5)
    if check["margin"] < 0 and again and r["step"] == 4:
        check, powers = _slow_check(a, sheet, dice, f["dc"], cp)
        costs["cp"] += 5
    if f.get("limit") == 365:
        a["waits"]["great"] = a["day"] + 365
    if check["margin"] <= -6:
        return dict(costs, message=f"You have worked for {span(f['hours'])}, and it is ash. The pot bites back at you.", check=check, backlash=dice(r["step"], 6))
    if f.get("limit") == "life":
        a["once"].append("made " + name)
    itself = [dict(name=name, phase="Earth", temper=0, virtue=v, step=r["step"], quality="Normal") for v in ("Turns", "Mends", "Mends", "Mends")]
    w = a["work"] = dict(seats=itself, step=r["step"], name=name, recipe=name, formula=name, second=None, powers=powers, batch=1, revolution=False, enhance="", delay=0, lean=0, strength="plain",
                         lines=1, hide=False, refined="", check=check, broken="impurity" if check["margin"] < 0 else "")  # fmt: skip
    said = [f"You have worked for {span(f['hours'])}, and something lies in the pot."] + ["It is not clean."] * (check["margin"] < 0)
    return dict(costs, check=check) | _storm(a, sheet, w, said)


def shelf(record, sheet, dice, *, name, cp=0, volumes=False, lose=0):
    """A recipe of the Last Shelf, with its three things in your hands. ``volumes``: your finished book fills in half a page. ``lose``: which thing goes if it fails."""
    a = _state(record, sheet)
    r, half = RULES["last_shelf"][name], name not in a["pages"]
    why = _shelved(a, sheet, name)
    _require(not why, why)
    _require(not volumes or half and len(a["pairs"]) == 144 and not a.get("volumes"), "Your book can do that once in your life, when nothing is missing from it.")
    if volumes:
        a["volumes"] = True
    check, _ = _slow_check(a, sheet, dice, r["dc"] + 6 * (half and not volumes), cp)
    receipt = dict(check=check, cp=cp, hours=r["hours"])
    if check["margin"] < 0:
        gone = r["things"] if check["margin"] <= -10 else [r["things"][lose]]
        if check["margin"] <= -10:
            a["furnace"] = None if not _hands(a) else a["furnace"]
        return dict(receipt, message=tell(f"You have worked for {span(r['hours'])}, and there is nothing to show for it.", "Everything that you brought is gone, and your furnace with it." if len(gone) > 1 else f"You have lost this: {gone[0]}."), lost=gone)
    a["halves" if half else "pages"].remove(name)
    return dict(receipt, message=f"The lid lifts. One bolt falls on the furnace. When you can see again, {name} lies in the pot.", treasure=name, bolt=dict(dice=dice(12, 10), dc=21, radius=10), effect=r["effect"])


def _shelved(a, sheet, name):
    """Why this recipe of the Last Shelf can't be made, or ""."""
    if name not in a["pages"] + a["halves"]:
        return "You have no page for this."
    if known(sheet)["cl"] < 15 or not a["rank"]:
        return "Nobody below the Nascent Soul Realm has ever finished one."
    return "" if a["furnace"] and (a["furnace"].get("body") or a["furnace"]["step"] >= 4) else "It needs a Spirit Furnace."


def virtue(record, sheet, dice, *, name, virtues, lots):
    """The Thirteenth Virtue: a year, and one Legendary Lot of each of the twelve."""
    a = _state(record, sheet)
    given = [record["lots"][i] for i in lots]
    _require(_has(sheet, "thirteenth_virtue"), "You have not learned how short the list is.")
    _require("virtue" not in a, "You have found yours.")
    _require(len(set(virtues)) == 2, "Choose two Virtues.")
    _require(len(given) == 12 and {l["virtue"] for l in given if l["step"] >= 5} == set(VIRTUES), "It wants all twelve Virtues, each in a Legendary Lot.")
    a["virtue"] = dict(name=name, virtues=list(virtues))
    record["lots"] = [l for i, l in enumerate(record["lots"]) if i not in lots]
    return dict(message=f"After a year you lift the lid. What is in there is neither what {virtues[0]} nor what {virtues[1]}. You call it {name}, and from now on the list has thirteen.", days=365)


def touch(record, sheet, dice, *, lot):
    """Give your own Virtue to a Lot."""
    a = _state(record, sheet)
    item = record["lots"][lot]
    _require("virtue" in a and item["virtue"] in a["virtue"]["virtues"], "It has neither of your two Virtues.")
    item["virtue"] = a["virtue"]["name"]
    return dict(message=f"You touch {item['name']}, and it remembers what you taught it.", lot=item)


ACTS = {
    fn.__name__: fn
    for fn in (
        seat, fire, assistant, lid, retry, last, tribulation, catch, furnace, mend, unseal, find, tame, feed, offend, inherit, heir, death, ashes,
        advance, belt, rest, sell, page, buy, honour, duel, illness, fingers, cure, transfer, poison, onset, eat, give, raw, purify, hollow, inspect,
        awaken, hall, order, invest, slow, tend, well, learn, formula, shelf, virtue, touch,
    )
}  # fmt: skip

from .alchemy_page import offers, view  # noqa: E402, F401  (the page reads the acts above)
