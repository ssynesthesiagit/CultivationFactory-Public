"""The Book of Jars as choices for the keeper, at creation and at the table."""
from collections import Counter
from functools import cache
from itertools import combinations
from random import Random, choice
import re

from combat import inner_land
from combat.factory_compiler import _every_row, _expected_damage
from combat.living_sources import GRADES, INDEX, PATH, at_grade, band, depth, grow, highest, part_rolls
from combat.tempers import rule as temper_rule
from combat.wheel_moves import fill_form, rank_values
from factory_authoring.path_access import TYPED
from rule_files import rule_json

BOOK = TYPED.parent / "bible/08_book_of_jars"
KINDS = rule_json(TYPED)["living_aspects"]
CALLS = rule_json(TYPED)["mechanics"]
GRADE = {n: grade for grade, n in GRADES.items()}
SUPPORTERS = next(row["stock_rule"]["supporters"] for row in CALLS.values() if "supporters" in row.get("stock_rule", {}))


@cache
def printed():
    pages = {kind["book"]: (BOOK.parent / kind["book"]).read_text() for kind in KINDS.values()}
    words = {}
    for key, kind in KINDS.items():
        page = pages[kind["book"]].split(kind["heading"])[1].split("\n### ")[0].strip()
        words[key] = page
        words[kind["base"]] = page.split("\n\n")[1].replace("*", "").replace("`", "")
        for lesson, row in zip(kind["lessons"], page.split("\n- **")[1:]):
            words[lesson] = row.split(")*", 1)[1].strip().replace("*", "").replace("`", "")
    return words


def kinds(grade, *, starting=True):
    words = printed()
    return [{"id": key, "name": kind["name"], "group": kind["family"], "line": words[kind["base"]].split("\n")[-1]}
            for key, kind in KINDS.items() if CALLS[kind["base"]]["grade"] <= GRADES[grade]
            and not (starting and kind.get("access"))]


@cache
def lessons():
    words = printed()
    return [{"id": key, "name": CALLS[key]["name"], "line": words[key], "group": kind["name"], "cl": CALLS[key]["grade"]}
            for kind in KINDS.values() for key in kind["lessons"]]


def places(level):
    return band(INDEX["places"], level)


def capacity(level):
    from proficiency_bonus import proficiency_bonus
    return proficiency_bonus(level) + max(0, level - 14) if level >= 7 else 0


def reading(seed):
    return depth(Random(seed).randint(1, 20))


def three_nights(level, totals=(), *, failures=0, prepared=False, answers=False, open_night=False, season=False):
    """Story supplies the checks, including any Advantage. With no totals return their terms."""
    dc = 17 + level // 4 + 2 * failures
    result = {"dc": dc, "advantage": [prepared, answers or open_night, season]}
    if not totals:
        return result
    hits = sum(total >= dc for total in totals)
    result["successes"] = hits
    if hits >= 2:
        return dict(result, opened=True, gu_level=1)
    if hits:
        return dict(result, opened=False, guest_dies=True, exhaustion=3, halve_pools_months=1,
                    spring_closed=True, failures=failures + 1, next_dc=dc + 2)
    return dict(result, opened=False, dead=True)


def level_of(sheet):
    return sheet["identity"].get("path_levels", {}).get(PATH, sheet["identity"]["cultivation_level"])


def called(row):
    """A base ability that does something when a Gu is called, unlike a printed rule or a standing skill."""
    return bool(row["effects"]) or row["activation"]["economy"] not in ("passive", "special")


def roads(sheet):
    """The living guest and each base ability from which a Heart can hatch."""
    from combat.table_advance import base_ability_index, known
    return {"guests": [{"id": row["id"], "name": row["name"]} for row in kinds("Wild")],
            "hearts": [{"id": key, "name": CALLS[key]["name"], "aspect": aspect}
                       for aspect in sorted(known(sheet)["aspects"])
                       for key in base_ability_index().get(aspect, ()) if key in CALLS and called(CALLS[key])]}


def come_late(sheet, road, guest, *, saved=None, base=None, key="WIS", depth="Middling", companions=None, talents=None):
    """Append the spring to a finished character's growth. Sleeping attainments stay in its history."""
    from combat import table_advance as ta, table_method
    from combat.table_levelup import source
    from non_aspect_authority.service import CANONICAL_TO_COMPACT
    have = ta.known(sheet)
    cl = have["cl"]
    pours = road == "pour"
    feeds = {"GU"} if pours else {"GU", *(CANONICAL_TO_COMPACT[p] for p in have["paths"])}
    method = next(m for m in source().methods.values() if {r["path_id"] for r in m["explicit_ap_grants"]
                  if r["grants_attainment_points"]} == feeds)
    mid = method["method_id"]
    at = ta.now()
    record = table_method.recorded(ta.normalized(saved), {
        "from_method_id": table_method.primary_id(sheet), "method_id": mid, "name": method["name"], "cl": cl,
        "source": "teacher", "note": "At the spring", "opportunity": "downtime training", "completed": True,
        "free_replacement": False, "gm": False, "reasons": [], "at": at})
    before = {k: v for k, v in record.items() if k != "levels" and k not in ta.BESIDE_LEVELS}
    guests = [guest]
    if companions is None:
        companions = [row["id"] for row in kinds("Wild") if row["id"] != guest][:2 if pours else 3]
    guests.extend(companions)
    stock = [{"kind": kind, "grade": "Wild", "awake": True, "heart": not pours and i == 0,
              "temper": choice(INDEX["tempers"])} for i, kind in enumerate(guests)]
    if pours:
        heart = next(row for row in roads(sheet)["hearts"] if not base or row["id"] == base)
        aspect = heart["aspect"]
        known = sheet["aspects_and_talents"]["learned_talent_record_ids"]
        carried = [t for t in (known if talents is None else talents) if t in known and CALLS.get(t, {}).get("aspect_id") == aspect]
        stock.append({"kind": aspect, "aspect": aspect, "base": heart["id"], "talents": carried[:5],
                      "grade": "Wild", "awake": True, "heart": True, "temper": choice(INDEX["tempers"])})
    first_lesson = next(k for kind in guests for k in KINDS[kind]["lessons"] if CALLS[k]["grade"] == 1)
    record["talents"] = [*record["talents"], {"id": first_lesson, "cl": cl, "source": "level", "gm": False, "at": at}]
    record.update(gu=stock, spring={"road": road, "depth": depth, "at": cl})
    record["levels"].append({"cl": cl, "at": at, "source": "level", "before": before,
        "add_path": {"path_id": PATH, "key_ability": key, "access": "primary_method", "method_id": mid, "source_id": mid},
        "path_levels": {**ta.path_levels(sheet), PATH: 1}, "subpaths": {}, "feature_choices": {},
        "features": [{"id": f["canonical_id"], "name": f["display_name"]} for f in INDEX["features"] if f["minimum_cl"] == 1],
        "talents": [{"id": first_lesson, "name": CALLS[first_lesson]["name"]}], "after_key": ta.overlay_key(record)})
    return record


def striking_lesson(key, level):
    """An opening strike needs neither an existing mark nor a condition on the target."""
    row = CALLS[key]
    return (row["grade"] == level and row["activation"]["economy"] == "action"
            and row.get("target") == {"kind": "enemy"}
            and any(hit["type"] == "damage" for e in row["effects"]
                    for hit in e.get("on_hit", e.get("on_fail", ()))))


@cache
def strikers(grade, heart=False):
    """Prefer a Heart that still hurts on a successful save."""
    return {kind for kind, row in KINDS.items() if any(
        striking_lesson(key, GRADES[grade]) and (not heart or grade == "Wild"
        or any(e.get("type") == "half_damage" for e in _every_row(CALLS[key]["effects"])))
        for key in row["lessons"])}


def brimming(choices):
    from combat.spiritual_bodies import BODIES
    return choices.get("spiritual_body") and BODIES[choices["spiritual_body"][0].split(":")[0]].get("kin")


def first(walk):
    level = walk.level
    top = highest(level)
    lower = highest(max(1, GRADES[top] - 1))
    read = reading(walk.draft.get("id"))
    effects = {"Shallow": "Lose your proficiency bonus in Nectar. Refine Gu and win them over with Advantage.",
               "Middling": "Your Nectar is unchanged.", "Deep": "Add your proficiency bonus to maximum Nectar.",
               "Bottomless": "Add twice your proficiency bonus to maximum Nectar."}
    if not brimming(walk.wanted):
        walk.slot("dao", "depth", "Depth of the dantian", [
            {"id": "read", "name": "Let it be read", "line": "The elders look once, and nobody can change what they see: shallow, middling, deep or bottomless."},
            {"id": "Middling", "name": "Middling", "line": "No gift and no lack. The clan calls you useful."}],
                       line=f"{read}. {effects[read]}" if walk.wanted.get("depth") == ["read"] else effects["Middling"])
    walk.owned = set()
    options = kinds(top)
    if walk.dice and not walk.wanted.get("heart"):
        options = [row for row in options if row["id"] in strikers(top, heart=True)]
    hearts = walk.slot("dao", "heart", "Heart Gu", options, needs=1 + (level >= 15), line=f"{top}. Always awake. Takes no Place.")
    walk.owned.update(hearts)
    families = sorted({row["group"] for row in kinds("Wild")})
    clan = walk.slot("dao", "clan_families", "The two families of your clan", [{"id": f, "name": f} for f in families], needs=2)
    count = 3 if level == 1 else places(level)
    index = 0
    while index < count:
        grade = top if index < 2 else lower
        options = [row for row in kinds(grade) if KINDS[row["id"]]["manner"] != "Grown in"]
        end = 2 if index < 2 and grade != lower else count
        if level == 1 and len(clan) == 2:
            bred = 3 - sum(KINDS[key]["family"] in clan for key in hearts)
            if index < bred:
                options = [row for row in options if row["group"] in clan]
                end = bred
        take = min(len(options), end - index)
        name = f"first_gu:{index}"
        if walk.dice and not walk.wanted.get(name):
            fresh = [row for row in options if row["id"] not in walk.owned]
            if len(fresh) >= take:
                options = fresh
            if grade == top and grade != lower:
                options = [row for row in options if row["id"] in strikers(top)]
            elif len(home := [row for row in options if row["group"] in clan]) >= take:
                options = home  # what the clan breeds
        label = f"{grade} Gu · Place {index + 1}" if take == 1 else f"{grade} Gu · Places {index + 1}–{index + take}"
        walk.owned.update(walk.slot("dao", name, label, options, needs=take))
        index += take
    walk.draft = {**walk.draft, "gu": stock(walk.choices, level, walk.draft.get("id"))}


def stock(choices, level, seed):
    rng = Random(seed)
    top = highest(level)
    lower = highest(max(1, GRADES[top] - 1))
    other = [key for i in range(places(level)) for key in choices.get(f"first_gu:{i}", [])]
    return [{"kind": key, "grade": grade, "awake": True, "heart": heart, "temper": rng.choice(INDEX["tempers"])}
            for heart, grade, key in [*((True, top, key) for key in choices.get("heart", [])),
                                      *((False, top if i < 2 else lower, key) for i, key in enumerate(other))]]


def birth(draft):
    choices = draft["choices"]
    return {"depth": "Brimming" if brimming(choices) else reading(draft.get("id")) if choices.get("depth") == ["read"] else "Middling",
            "clan_families": choices.get("clan_families", [])}


def teach(walk, cl):
    def why(key):
        row = CALLS[key]
        if key in walk.have["talents"]:
            return "Already known."
        if row["aspect_id"] not in walk.owned:
            return f"Needs {KINDS[row['aspect_id']]['name']}."
        if row["grade"] > cl:
            return f"Needs {GRADE[row['grade']]} grade."

    rows = lessons()
    # Only the dice prefer lessons the actual jars can call. A player can train ahead.
    if walk.dice:
        stock = (getattr(walk, "sheet", None) or walk.draft)["gu"]
        ready = {k for jar in stock if not jar.get("aspect") and jar["awake"] for k in KINDS[jar["kind"]]["lessons"]
                 if CALLS[k]["grade"] <= (cl if jar["heart"] else GRADES[jar["grade"]])}

    def take(name, label, needs=1, optional=False):
        options = rows
        if walk.dice and not walk.wanted.get(name):
            usable = [row for row in rows if row["id"] in ready and not why(row["id"])]
            attacks = [row for row in usable if striking_lesson(row["id"], GRADES[highest(cl)])]
            options = needs == 1 and attacks or usable or rows
        picked = walk.slot("arts", name, label, options, needs=needs, why=why, optional=optional, shared="lessons", level=cl,
                           line="A lesson belongs to you, even when its Gu sleeps.")
        walk.have["talents"].update(picked)
        return picked

    if cl == 1:
        take("background_lesson", "Lesson from your Background")
        take("trial_lesson", "Lesson from the Sect Trial")
    available = sum(why(row["id"]) is None for row in rows)
    take(f"lessons:{cl}", f"Lesson of level {cl}", optional=not available)
    if available > 1:
        take(f"extra_lessons:{cl}", f"Extra lessons at level {cl}", 5, True)


def awake_places(stock):
    return sum(row["awake"] and not row["heart"] and KINDS[row["kind"]]["manner"] != "Grown in" for row in stock)


def jars(sheet, practice=True):
    """Only the owner sees the jars. Never attach this list to another player's view of a beast."""
    stock, level = sheet["gu"], level_of(sheet)
    used, limit = awake_places(stock), places(level) + sheet.get("places", 0)
    learned = set(sheet["aspects_and_talents"]["learned_talent_record_ids"])
    words = printed()
    cards = []
    for i, row in enumerate(stock):
        key, temper = row["kind"], row["temper"]
        if row.get("aspect"):
            from combat.borrowed_abilities import talent_level
            cards.append({"id": i, "name": CALLS[row["base"]]["name"], "family": key.split(".")[-1].title(),
                          "grade": highest(level), "heart": True, "awake": True, "grown_in": False,
                          "temper": {"name": temper, "text": temper_rule(temper)}, "part": "Hatched from an Aspect",
                          "base": CALLS[row["base"]]["name"], "lessons": [
                              {"id": k, "name": CALLS[k]["name"], "grade": f"Gu CL {talent_level(CALLS[k])}",
                               "text": "", "known": talent_level(CALLS[k]) <= level} for k in row["talents"]]})
            continue
        kind = KINDS[key]
        grade = highest(level) if row["heart"] else row["grade"]
        grown = kind["manner"] == "Grown in"
        card = {"id": i, "name": kind["name"], "family": kind["family"], "grade": grade,
                "heart": row["heart"], "awake": row["awake"], "grown_in": grown,
                "temper": {"name": temper, "text": temper_rule(temper)}, "part": part(key, grade),
                "base": call_text(kind["base"], grade), "lessons": [
                    {"id": lesson, "name": CALLS[lesson]["name"], "grade": GRADE[CALLS[lesson]["grade"]],
                     "text": graded(lesson, grade), "known": lesson in learned} for lesson in kind["lessons"]]}
        if row.get("hunger"):
            card.update(hunger=row["hunger"], food=words[key].split("**Eats:** ")[1].split(" **")[0])
        if not row["heart"] and not grown:
            if row["awake"]:
                card.update(action="sleep", label="Put to sleep")
            elif used < limit and GRADES[grade] <= level and row.get("hunger") != "Starved":
                card.update(action="wake", label="Wake")
        if practice and not row["heart"] and GRADES[grade] < GRADES[highest(level)]:
            pairs = [j for j, other in enumerate(stock) if i != j and other["kind"] == key and other["grade"] == grade and not other["heart"]]
            if pairs:
                card.update(raise_with=pairs, raise_label=f"Two alike: raise to {next_grade(grade)}")
        cards.append(card)
    result = {"training": "Learn a lesson for a kind you own. Use it when a Gu of the right grade wakes.", "top": 40,
              "places": {"used": used, "of": limit}, "title": f"Places {used}/{limit}", "list": cards,
              "depth": sheet["path_and_subpath"]["depth"], "can": ["wake", "sleep"], "recipes": [], "learn": []}
    if practice:
        result["can"] += ["add", "raise", "learn"]
        occupied = {row["kind"] for row in stock if not row.get("aspect") and KINDS[row["kind"]]["manner"] == "Grown in"}
        result["kinds"] = [row for row in kinds(highest(level), starting=False) if row["id"] not in occupied]
        result["learn"] = [row for row in lessons() if row["id"] not in learned and row["cl"] <= level
                           and any(g["kind"] == CALLS[row["id"]]["aspect_id"] for g in stock)]
    if "land" in sheet:
        result["land"] = landscape(sheet)
    if capacity(level) or sheet.get("joined_moves"):
        bench = Joined(level, stock, learned, inner_land.opened(sheet))
        bench.places += sheet.get("joined_moves", 0)
        result["joined"] = {"places": bench.places, "designs": [bench.shown(move) for move in sheet["path_and_subpath"].get("joined_moves", [])]}
    return result


def next_grade(grade):
    return GRADE[min(value for value in GRADE if value > GRADES[grade])]


def change(sheet, action, ids, temper=None):
    """Return the new roster and moves together. Raising keeps every reference to either jar."""
    stock = [dict(row) for row in sheet["gu"]]
    moves = sheet["path_and_subpath"].get("joined_moves", [])
    level = level_of(sheet)
    i = ids[0]
    if action == "add":
        kind = KINDS[i]
        stock.append({"kind": i, "grade": GRADE[CALLS[kind["base"]]["grade"]], "heart": False,
                      "temper": choice(INDEX["tempers"]), "awake": awake_places(stock) < places(level) + sheet.get("places", 0) or kind["manner"] == "Grown in"})
    elif action == "raise":
        i, j = sorted(ids)
        stock[i].update(grade=next_grade(stock[i]["grade"]), temper=temper, awake=stock[i]["awake"] or stock[j]["awake"])
        stock.pop(j)

        def remap(slot):
            return i if slot == j else slot - (slot > j)
        moves = [{**move, "lead": remap(move["lead"]), "supporters": list(map(remap, move["supporters"]))} for move in moves]
    else:
        stock[i]["awake"] = action == "wake"
    return stock, moves


def part(key, grade):
    if key in inner_land.UNDYING:
        return inner_land.UNDYING[key]["part_text"]
    text = printed()[key].split("**Part:** ")[1].split("\n")[0].replace("`", "")
    rolls = part_rolls(CALLS[KINDS[key]["base"]]["grade"], grade)
    return re.sub(r"\b(\d+)(?=d\d+)", lambda m: str(int(m[1]) * rolls), text)


def reach(source):
    if source in inner_land.UNDYING:
        feet = inner_land.UNDYING[source]["call"].get("range", {}).get("feet")
        return f"{feet} ft" if feet else "Self"
    header = re.search(r"(?:Range|Area): (.+?)(?:\. | \||\n|\.?$)", printed()[source])
    return header[1] if header else f"{CALLS[source]['range']['feet']} ft"


def graded(source, grade):
    own = CALLS[source]["grade"]
    return at_grade(printed()[source], own, grade, 0 if ".base." in source else max(0, part_rolls(own, grade) - 1))


def call_text(source, grade):
    if source in inner_land.UNDYING:
        return inner_land.UNDYING[source]["text"]
    return f"{CALLS[source]['name']}. " + re.sub(r"^(?:[^|.]+\. )?\([^)]+\) ", "", graded(source, grade)).replace("\n", ". ")


class Joined:
    """The same design goes from the bench to the fight. Slots identify individual Gu, including sleeping ones."""
    def __init__(self, level, stock, learned, land=None):
        self.kinds, self.calls = KINDS, CALLS
        self.rare = 0
        if land:
            self.rare = inner_land.realm(level) - 1
            self.kinds = {**KINDS, **inner_land.UNDYING}
            self.calls = {**CALLS, **{k: inner_land.call(k, level, land["grain"]) for k in land["undying"]}}
            stock = inner_land.stock(stock, land)
        for row in stock:
            if row.get("aspect"):
                self.kinds = {**self.kinds, row["kind"]: {"name": CALLS[row["base"]]["name"]}}
        self.places = capacity(level)
        self.limit = band(SUPPORTERS, level)
        self.stock = [{**row, "grade": highest(level) if row["heart"] else row["grade"]} for row in stock]
        self.counts = Counter(row["kind"] for row in self.stock)
        self.leads = []
        for i, row in enumerate(self.stock):
            if row.get("aspect"):
                continue
            kind = self.kinds[row["kind"]]
            for key in [kind["base"], *(key for key in kind["lessons"] if key in learned)]:
                call = self.calls[key]
                if call["grade"] <= GRADES[row["grade"]] and call["activation"]["economy"] == "action" and "worn" not in call:
                    self.leads.append((i, key))

        self.leads.sort(key=lambda lead: -self.hurts(*lead))

    def hurts(self, i, key):
        """What the call deals on average in the mouth of this Gu."""
        row, call = self.stock[i], self.calls[key]
        rank = 5 if row.get("undying") else part_rolls(1, row["grade"])
        if key != self.kinds[row["kind"]].get("base") and not row.get("undying") and (grades := rank - part_rolls(1, GRADE[call["grade"]])):
            call = grow(call, grades)
        return _expected_damage(fill_form(call["effects"], rank_values(rank)), {})

    def name(self, i):
        row = self.stock[i]
        return self.kinds[row["kind"]]["name"] + (f" · {row['grade']}" if self.counts[row["kind"]] > 1 else "")

    def price(self, i, lead):
        """What a supporter adds: Honey behind an Undying lead, else Nectar."""
        if self.stock[lead].get("undying"):
            return int(bool(self.stock[i].get("undying")))
        return 1 + (GRADES[self.stock[i]["grade"]] >= GRADES["Crowned"])

    def part(self, i):
        row = self.stock[i]
        return "Hatched from an Aspect" if row.get("aspect") else part(row["kind"], row["grade"])

    def why_not(self, design):
        if (design["lead"], design["call"]) not in self.leads:
            return ["Choose a call you know that takes an Action."]
        supporters = design["supporters"]
        if not 1 <= len(supporters) <= self.limit:
            return [f"Choose 1 to {self.limit} supporters." if self.limit > 1 else "Choose one supporter."]
        slots = [design["lead"], *supporters]
        if any(i >= len(self.stock) for i in slots) or len({self.stock[i]["kind"] for i in slots}) != len(slots):
            return ["Each Gu must be a different kind that you own."]
        if any(self.stock[i].get("aspect") for i in supporters):
            return ["An Aspect Heart has no printed Part."]
        rare = sum(bool(self.stock[i].get("undying")) for i in supporters)
        if rare and (not self.stock[slots[0]].get("undying") or rare > self.rare):
            return [f"An Undying lead can take up to {self.rare} Undying supporters."]
        return []

    def shown(self, design):
        i, key, supporters = design["lead"], design["call"], sorted(design["supporters"])
        row = self.stock[i]
        call = self.calls[key]["name"]
        proposal = f"{self.name(supporters[0]).split()[0]} {call.split()[-1]}" if supporters else call
        own = {"name": proposal, "idea": call, "picture": ""}
        pool = "Honey" if row.get("undying") else "Nectar"
        prices = [0 if row.get("undying") and row["heart"] else sum(cost["amount"] for way in self.calls[key]["cost"] for cost in way),
                  *(self.price(j, i) for j in supporters)]
        return {**design, "supporters": supporters, **{field: design.get(field) or value for field, value in own.items()}, "own": own,
                "use": f"Action · {reach(key)} · once per scene", "cost": f"{sum(prices)} {pool}: " + " + ".join(map(str, prices)),
                "made_of": [self.name(j) for j in [i, *supporters]], "why_not": self.why_not(design),
                "lines": [f"{self.name(i)}: {call_text(key, row['grade'])}", *(f"{self.name(j)}: {self.part(j)}" for j in supporters)]}

    def suggestions(self, job="", have=(), rng=None, most=3):
        from .menus import jobs
        offers = []
        count = min(self.limit, len(self.counts) - 1)
        if count < 1:
            return offers
        for i, key in self.leads:
            kind = "many" if "many" in jobs(key) else "strike" if "strike" in jobs(key) else "guard"
            for team in sorted(combinations(range(len(self.stock)), count), key=lambda team: sum(self.price(j, i) for j in team)):
                if len({self.stock[j]["kind"] for j in (i, *team)}) != count + 1:
                    continue
                move = {"lead": i, "call": key, "supporters": list(team), "job": kind}
                if not self.why_not(move) and (not job or kind == job) and not any(all(move[k] == old[k] for k in ("lead", "call", "supporters")) for old in have):
                    offers.append(move)
        if rng:
            rng.shuffle(offers)
        selected = []
        for field in ("job", "call", "supporters"):
            for move in offers:
                if not any(move[field] == old[field] for old in selected):
                    selected.append(move)
                    if len(selected) == most:
                        return selected
        return selected

    def answer(self, design=None, *, job="", have=()):
        result = {"places": self.places, "jobs": [{"id": "strike", "name": "One enemy"}, {"id": "many", "name": "Many enemies"},
                                                {"id": "guard", "name": "Protect or move"}]}
        if design is None:
            return {**result, "suggestions": [self.shown(move) for move in self.suggestions(job, have, Random())]}
        design = dict(design)
        if source := design.pop("source", None):
            slot, call = source.split(":", 1)
            design.update(lead=int(slot), call=call)
        lead, supporters = design["lead"], design["supporters"]
        used = {self.stock[i]["kind"] for i in [lead, *supporters]}
        joins = []
        for i, row in enumerate(self.stock):
            chosen = i in supporters
            reason = "" if chosen else "This kind already has a Part." if row["kind"] in used else "All supporters chosen." if len(supporters) >= self.limit else ""
            price = ("" if row["awake"] else "asleep now · ") + f"{row['grade']}, {self.price(i, lead)} {'Honey' if self.stock[lead].get('undying') else 'Nectar'}"
            joins.append({"id": i, "name": self.name(i), "price": price, "line": self.part(i), "chosen": chosen, "why_not": reason})
        return {**result, "design": self.shown(design), "groups": [
            {"key": "source", "title": "Who leads", "one": True, "rows": [
                {"id": f"{i}:{key}", "name": f"{self.name(i)} · {self.calls[key]['name']}", "price": "" if self.stock[i]["awake"] else "asleep now", "line": call_text(key, self.stock[i]["grade"]),
                 "chosen": (i, key) == (lead, design["call"])} for i, key in self.leads]},
            {"key": "supporters", "title": "Who joins", "hint": f"Up to {self.limit}, each of a different kind. Each adds its Part and half again as many dice.", "rows": joins}]}


def heart_name(row):
    return CALLS[row["base"]]["name"] if row.get("aspect") else KINDS[row["kind"]]["name"]


def land_choices(walk, cl):
    """New choices only. Previous harvests and allocations stay in the growth record."""
    original = getattr(walk, "sheet", {})
    old = original.get("land", {})
    jars = original.get("gu") or walk.draft["gu"]
    def choose(name, title, items, count=1):
        return walk.slot("arts", name, title, [{"id": k, "name": k, "line": v} for k, v in items.items()],
                         needs=count, level=cl)
    depth = original["path_and_subpath"]["depth"] if original else birth({**walk.draft, "choices": walk.choices})["depth"]
    if cl == 21:
        walk.slot("arts", "undying_heart", "Undying Heart", [{"id": str(i), "name": heart_name(row)}
                  for i, row in enumerate(jars) if row["heart"]], level=cl)
    first = 0 if cl == 21 else inner_land.fields(depth, cl - 1)
    for i in range(first, inner_land.fields(depth, cl)):
        choose(f"field:{cl}:{i}", f"Field {i+1}", inner_land.BOOK["fields"])
    if cl in (21, 26):
        taken = [*old.get("undying", []), *walk.choices.get("undying:21", [])]
        walk.slot("arts", f"undying:{cl}", "Undying Gu", [{"id": key, "name": row["name"], "line": row["text"]}
                  for key, row in inner_land.UNDYING.items() if key not in taken], level=cl)
    if cl in (26, 31):
        picked = old.get("laws", []) + walk.choices.get("laws:26", [])
        choose(f"laws:{cl}", "Laws of the Closed Valley", {k: v for k, v in inner_land.BOOK["laws"].items() if k not in picked}, 2 if cl == 26 else 1)
    families = inner_land.lessons(walk.have["talents"], CALLS)
    eligible = {k: f"{n} lessons" for k, n in sorted(families.items()) if n >= 6}
    for i in range(4 if cl == 21 else 1):
        picked = choose(f"grain:{cl}:{i}", f"Grain at level {cl} · 2 points", eligible)
        if not picked:
            continue
        family = picked[0]
        if family in old.get("damage", {}) or f"defense:{family}" in walk.choices:
            continue
        kinds = [KINDS[key] for key in walk.owned if key in KINDS and KINDS[key]["family"] == family]
        types = sorted({t for kind in kinds for key in [kind["base"], *kind["lessons"]]
                        for e in _every_row(CALLS[key]) for t in e.get("damage_types", []) if t != "all"})
        if types:
            choose(f"defense:{family}", f"{family} · damage type", {t: t.title() for t in types})


def growing(land, choices, cl):
    from copy import deepcopy
    land = deepcopy(land) if land else {"fields": [], "grain": {}, "damage": {}, "laws": [], "undying": [], "open": "Inner Land"}
    if cl == 21:
        land["heart"] = int((choices.get("undying_heart") or ["0"])[0])
    incoming = sorted((int(k.split(":")[2]), v[0]) for k, v in choices.items() if k.startswith(f"field:{cl}:") and v)
    for i, use in incoming:
        if i == len(land["fields"]):
            land["fields"].append({"use": use, "bare": False, **({"beast": "wolf"} if use == "Wild Corner" else {})})
    for key, values in choices.items():
        if key.startswith(f"grain:{cl}:"):
            for family in values:
                land["grain"][family] = land["grain"].get(family, 0) + 2
                if defense := choices.get(f"defense:{family}"):
                    land["damage"][family] = defense[0]
    land["undying"].extend(choices.get(f"undying:{cl}", []))
    land["laws"].extend(choices.get(f"laws:{cl}", []))
    return land


def landscape(sheet):
    land = sheet["land"]
    return {**land, "uses": inner_land.BOOK["fields"], "choices": inner_land.BOOK["laws"],
            "honey": inner_land.honey(land, sheet["identity"]["proficiency_bonus"]),
            "two_fires": any(key != PATH and cl >= 21 for key, cl in sheet["identity"].get("path_levels", {}).items()),
            "heart_name": heart_name(sheet["gu"][land["heart"]]),
            "rare": [inner_land.UNDYING[key] for key in land["undying"]]}


def alter(sheet, action, body):
    from copy import deepcopy
    land = deepcopy(sheet["land"])
    if action == "field":
        field = land["fields"][body["index"]]
        field["use"] = body["value"]
        if field["use"] == "Wild Corner":
            field.setdefault("beast", "wolf")
    elif action == "law":
        land["laws"][body["index"]] = body["value"]
    elif action == "open":
        land["open"] = body["value"]
    return land
