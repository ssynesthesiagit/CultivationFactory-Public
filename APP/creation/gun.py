"""The Book of Jars as choices for the keeper, at creation and at the table."""
from collections import Counter
from functools import cache
from itertools import combinations
from random import Random, choice
import re

from combat import inner_land, status_text
from combat.factory_compiler import _every_row, _expected_damage
from combat.living_sources import INDEX, MORTAL, PATH, awake_rows, band, depth, grow, makers, part_rolls, places, rank_at, rank_of, standing, told
from combat.tempers import rule as temper_rule
from combat.wheel_moves import fill_form, rank_values
from factory_authoring.path_access import TYPED
from rule_files import rule_json

BOOK = TYPED.parent / "bible/08_book_of_jars"
KINDS = rule_json(TYPED)["gun"]
MOVES = rule_json(TYPED)["moves"]
CALLS = rule_json(TYPED)["mechanics"]
SUPPORTERS = next(row["stock_rule"]["supporters"] for row in CALLS.values() if "supporters" in row.get("stock_rule", {}))
RANKS = INDEX["ranks"]
IMMORTAL_LEVELS = (21, 23, 26, 28, 31, 33, 36, 38)
SECOND_HEART = 15
DEPTHS = {"Shallow": "Lose your proficiency bonus in Nectar. Refine Gun and win them over with Advantage.",
          "Middling": "Your Nectar is unchanged.", "Deep": "Add your proficiency bonus to maximum Nectar.",
          "Bottomless": "Add twice your proficiency bonus to maximum Nectar."}


# ---------------------------------------------------------------- the book

@cache
def families():
    """Every family with the sentence that opens its page."""
    shelves = {kind["family"] for kind in KINDS.values()}
    books = [page.read_text().split("\n\n", 2) for page in sorted(BOOK.glob("*.md"))]
    return [{"name": name, "line": line.replace("\n", " ")} for title, line, *_ in books if (name := title.removeprefix("## ")) in shelves]


def printed(key):
    """The words of a call, without its name."""
    return status_text.printed_rules()[key].partition("\n")[2]


def call_text(key, rank):
    """What a Gun of this rank does, with the numbers it has there."""
    own = KINDS[key]["rank"]
    grown = max(0, rank - own) if own <= MORTAL else 0
    return status_text.plain(told(printed(key), own, min(rank, MORTAL), grown))


@cache
def _book():
    from .menus import jobs
    return {key: {"id": key, "name": kind["name"], "group": kind["family"], "line": call_text(key, kind["rank"]), "rank": kind["rank"],
                  "cl": RANKS[kind["rank"] - 1], "jobs": jobs(key)} for key, kind in sorted(KINDS.items(), key=lambda row: row[1]["rank"])}


@cache
def kinds(rank=MORTAL):
    """The Gun a keeper of this rank may choose, each with its family, rank, call and the jobs it does."""
    return [row for key, row in _book().items() if row["rank"] <= min(rank, MORTAL) and not KINDS[key].get("access")]


@cache
def immortals():
    return [row for key, row in _book().items() if row["rank"] > MORTAL and not KINDS[key].get("access")]


def shelf():
    """Every Gun there is, also those nobody can choose."""
    return [*_book().values()]


def moves():
    """The written moves: what each does, and which Gun or how many of which Gun it needs."""
    return [{"id": key, "name": move["name"], "line": status_text.plain(move["text"]), "needs": move["needs"]} for key, move in MOVES.items()]


def can_make(kinds):
    """The written moves that a set of Gun is enough for."""
    stock = {str(i): {"kind": key, "rank": 1} for i, key in enumerate(kinds)}
    return [key for key, move in MOVES.items() if makers(move, stock)]


def capacity(level):
    from proficiency_bonus import proficiency_bonus
    return proficiency_bonus(level) + max(0, level - 14) if level >= 7 else 0


# ---------------------------------------------------------------- the dantian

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
        return dict(result, opened=True, gun_level=1)
    if hits:
        return dict(result, opened=False, guest_dies=True, exhaustion=3, halve_pools_months=1,
                    spring_closed=True, failures=failures + 1, next_dc=dc + 2)
    return dict(result, opened=False, dead=True)


def level_of(sheet):
    return sheet["identity"].get("path_levels", {}).get(PATH, sheet["identity"]["cultivation_level"])


def called(row):
    """A base ability that does something when a Gun is called, unlike a printed rule or a standing skill."""
    return bool(row["effects"]) or row["activation"]["economy"] not in ("passive", "special")


def roads(sheet):
    """The living guest and each base ability from which a Heart can hatch."""
    from combat.table_advance import base_ability_index, known
    return {"guests": [{"id": row["id"], "name": row["name"]} for row in kinds(1)],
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
    feeds = {"GUN"} if pours else {"GUN", *(CANONICAL_TO_COMPACT[p] for p in have["paths"])}
    method = next(m for m in source().methods.values() if {r["path_id"] for r in m["explicit_ap_grants"]
                  if r["grants_attainment_points"]} == feeds)
    mid = method["method_id"]
    at = ta.now()
    record = table_method.recorded(ta.normalized(saved), {
        "from_method_id": table_method.primary_id(sheet), "method_id": mid, "name": method["name"], "cl": cl,
        "source": "teacher", "note": "At the spring", "opportunity": "downtime training", "completed": True,
        "free_replacement": False, "gm": False, "reasons": [], "at": at})
    before = {k: v for k, v in record.items() if k != "levels" and k not in ta.BESIDE_LEVELS}
    guests = [guest, *(companions if companions is not None else
                       [row["id"] for row in kinds(1) if row["id"] != guest][:3 if pours else 4])]
    stock = [jar(kind, choice, heart=not pours and i == 0) for i, kind in enumerate(guests)]
    if pours:
        heart = next(row for row in roads(sheet)["hearts"] if not base or row["id"] == base)
        aspect = heart["aspect"]
        known = sheet["aspects_and_talents"]["learned_talent_record_ids"]
        carried = [t for t in (known if talents is None else talents) if t in known and CALLS.get(t, {}).get("aspect_id") == aspect]
        stock.append({"kind": aspect, "aspect": aspect, "base": heart["id"], "talents": carried[:5],
                      "rank": 1, "awake": True, "heart": True, "temper": choice(INDEX["tempers"])})
    record["talents"] = [*record["talents"], *({"id": kind, "cl": cl, "source": "level", "gm": False, "at": at} for kind in guests)]
    record.update(gun=settled(stock, 1), spring={"road": road, "depth": depth, "at": cl})
    record["levels"].append({"cl": cl, "at": at, "source": "level", "before": before,
        "add_path": {"path_id": PATH, "key_ability": key, "access": "primary_method", "method_id": mid, "source_id": mid},
        "path_levels": {**ta.path_levels(sheet), PATH: 1}, "subpaths": {}, "feature_choices": {},
        "features": [{"id": f["canonical_id"], "name": f["display_name"]} for f in INDEX["features"] if f["minimum_cl"] == 1],
        "talents": [{"id": kind, "name": KINDS[kind]["name"]} for kind in guests], "after_key": ta.overlay_key(record)})
    return record


def brimming(choices):
    from combat.spiritual_bodies import BODIES
    return choices.get("spiritual_body") and BODIES[choices["spiritual_body"][0].split(":")[0]].get("kin")


def birth(draft):
    choices = draft["choices"]
    depth = choices.get("depth", ["Middling"])[0]
    return {"depth": "Brimming" if brimming(choices) else reading(draft.get("id")) if depth == "read" else depth,
            "clan_families": choices.get("clan_families", [])}


# ---------------------------------------------------------------- the jars

def will(rank):
    """The DC to win over a wild Gun, or one that remembers another keeper."""
    return 7 + 3 * rank


def jar(kind, pick, *, heart=False):
    return {"kind": kind, "rank": KINDS[kind]["rank"], "awake": True, "heart": heart, "temper": pick(INDEX["tempers"])}


@cache
def duty(key):
    """What a Gun is awake for: to hurt, else the first other job its call does, else nothing a fight needs."""
    from .menus import jobs
    call = CALLS[key]
    if call["activation"]["economy"] == "action" and _expected_damage(fill_form(call["effects"], rank_values(min(call.get("rank", 1), MORTAL))), {}):
        return "hurt"
    return next((job for job in jobs(key) if job != "strike"), "other") if call["effects"] or "worn" in call else ""


def settled(stock, level, more=0):
    """Who is awake: of those the keeper wants awake the highest ranks first, and of each rank two that hurt and one for
    every other duty before any more of the same, until the Places are full."""
    told, turn = Counter(), {}
    for i in sorted(range(len(stock)), key=lambda i: (-rank_of(stock[i], level), not stock[i]["heart"])):
        what = duty(stock[i].get("base", stock[i]["kind"]))
        turn[i] = told[what] // (2 if what == "hurt" else 1) if what else len(stock)
        told[what] += 1
    order = sorted(turn, key=turn.get)
    up = awake_rows({"gun": [stock[i] for i in order], "places": more}, level, KINDS)
    return [{**row, "awake": up.get(order.index(i), False)} for i, row in enumerate(stock)]


def fits(stock, row, level, more):
    """Whether there is room for one more Gun to be awake."""
    rows = [*(one for one in stock if one["awake"]), {**row, "awake": True}]
    up = awake_rows({"gun": rows, "places": more}, level, KINDS)
    return len(up) == len(rows) and all(up.values())


def won(choices, cl):
    """The Gun that one level of Gun brings."""
    slots = [f"gun:{cl}", f"more_gun:{cl}", f"immortal_gun:{cl}"]
    hearts = choices.get("heart", [])
    return [*(hearts[:1] if cl == 1 else hearts[1:] if cl == SECOND_HEART else []),
            *(choices.get("clan_gun", []) if cl == 1 else []), *(key for slot in slots for key in choices.get(slot, []))]


def gain(stock, choices, cl, seed, more=0):
    """The jars after this level of Gun: what it brought, and who became a Heart."""
    rng, hearts = Random(f"{seed} {cl}"), choices.get("heart", [])
    stock = [*map(dict, stock), *(jar(key, rng.choice, heart=key in hearts) for key in won(choices, cl))]
    for at, slot, change in ((SECOND_HEART, "second_heart", {"heart": True}), (RANKS[MORTAL], "immortal_heart", {"immortal": True})):
        if at == cl and slot in choices:
            next(row for row in stock if row["kind"] == choices[slot][0]).update(change)
    return settled(stock, cl, more)


def stock(choices, level, seed):
    rows = []
    for cl in range(1, level + 1):
        rows = gain(rows, choices, cl, seed)
    return rows


def first(walk):
    """What a keeper is born with and into: the dantian, the Heart Gun and the clan that breeds the first jars."""
    level, top = walk.level, min(rank_at(walk.level), MORTAL)
    if not brimming(walk.wanted):
        picked = walk.wanted.get("depth") or ["read"]
        found = reading(walk.draft.get("id")) if picked == ["read"] else picked[0]
        walk.show("dao", "depth", "Depth of the dantian", picked, [
            {"id": "read", "name": "Let it be read", "line": "The elders look once: a d20 decides."},
            *({"id": name, "name": name, "line": line} for name, line in DEPTHS.items())], 1, lambda _: None, False, None,
                  line=f"{found}. {DEPTHS[found]}")
    walk.menus.spiritual_body(walk)
    pick(walk, "dao", "heart", "Heart Gun", level, needs=1 + (level >= SECOND_HEART),
         line=f"Always awake, and it takes no Place. It keeps step with you and is of rank {top} now.")
    breeds = Counter(row["group"] for row in kinds(1))
    clan = walk.slot("dao", "clan_families", "The two families of your clan",
                     [{"id": row["name"], "name": row["name"], "line": row["line"]} for row in families() if breeds[row["name"]]], needs=2)
    bred = [row for row in kinds(1) if row["group"] in clan]
    walk.have["talents"].update(walk.slot("dao", "clan_gun", "Three Gun from your clan", bred, needs=min(3, len(bred)) if clan else 3,
                                          why=lambda key: "Already yours." if key in walk.have["talents"] else None, line="Rank 1. This is what the clan breeds and gives to its young."))


def pick(walk, chapter, name, label, cl, *, needs=1, optional=False, **more):
    """One choice out of the Book of Jars for this level of Gun."""
    immortal = name.startswith("immortal_gun")

    def why(key):
        return "Already yours." if key in walk.have["talents"] else f"Needs level {RANKS[KINDS[key]['rank'] - 1]}." if KINDS[key]["rank"] > rank_at(cl) else None

    picked = walk.slot(chapter, name, label, [row for row in immortals() if row["rank"] <= rank_at(cl)] if immortal else kinds(rank_at(cl)),
                       needs=needs, why=why, optional=optional, shared="immortal_gun" if immortal else "gun", level=cl, **more)
    walk.have["talents"].update(picked)


def teach(walk, cl):
    """What other Paths learn at a level, a keeper wins as Gun."""
    if cl == 1:
        pick(walk, "arts", "gun:1", "Gun", 1, needs=3, line="The first three: one came with your Background, one from the trial, one you won yourself. Every later level brings one, with room for five more.")
    else:
        pick(walk, "arts", f"gun:{cl}", f"Gun of level {cl}", cl)
    if cl == SECOND_HEART and hasattr(walk, "sheet"):
        walk.slot("arts", "second_heart", "Second Heart Gun", [_book()[row["kind"]] for row in walk.sheet["gun"] if not row["heart"]], level=cl)
    pick(walk, "arts", f"more_gun:{cl}", f"More Gun at level {cl}", cl, needs=5, optional=True)
    if cl in IMMORTAL_LEVELS:
        pick(walk, "arts", f"immortal_gun:{cl}", f"Immortal Gun of level {cl}", cl, line="There is only one of each in the world.")


def jars(sheet, practice=True):
    """Only the owner sees the jars. Never attach this list to another player's view of a beast."""
    stock, level, more = sheet["gun"], level_of(sheet), sheet.get("places", 0)
    top, rooms = rank_at(level), places(sheet, level, KINDS)
    awake = awake_rows(sheet, level, KINDS)
    used = [0, 0]
    cards = []
    for i, row in enumerate(stock):
        key, temper, rank = row["kind"], row["temper"], rank_of(row, level)
        card = {"id": i, "rank": rank, "heart": row["heart"], "awake": awake.get(i, False), "grown_in": False, "temper": {"name": temper, "text": temper_rule(temper)}}
        cards.append(card)
        if row.get("aspect"):
            from combat.borrowed_abilities import talent_level
            card.update(name=CALLS[row["base"]]["name"], family=key.split(".")[-1].title(), part="Hatched from an Aspect",
                        base=", ".join(CALLS[k]["name"] for k in (row["base"], *row["talents"]) if k == row["base"] or talent_level(CALLS[k]) <= level))
            continue
        kind = KINDS[key]
        grown = kind["manner"] == "Grown in"
        card.update(name=kind["name"], family=kind["family"], grown_in=grown, part=part(key, rank), base=call_text(key, rank), look=kind["look"])
        if row.get("hunger"):
            card.update(hunger=row["hunger"], food=kind["eats"])
        if row["heart"] or grown:
            continue
        takes, pool = 1 + (rank > top), rank > MORTAL
        if card["awake"]:
            used[pool] += takes
            card.update(action="sleep", label="Put to sleep")
        elif row.get("hunger") != "Starved" and fits(stock, row, level, more):
            card.update(action="wake", label="Wake" if takes == 1 else "Wake, for two Places")
        if practice:
            card["can_bind"] = rank <= MORTAL
            if rank < min(top, MORTAL) and (pairs := [j for j, other in enumerate(stock) if i != j and other["kind"] == key and other["rank"] == rank and not other["heart"]]):
                form = raised(row)
                card.update(raise_with=pairs, raise_label="Two alike: raise to " + (KINDS[form["kind"]]["name"] if form["kind"] != key else f"rank {form['rank']}"))
    title = f"Places {used[0]}/{rooms[0]}" + (f", immortal {used[1]}/{rooms[1]}" if rooms[1] else "")
    result = {"title": title, "list": cards, "depth": sheet["path_and_subpath"]["depth"],
              "standing": standing(stock, sheet["aspects_and_talents"]["learned_talent_record_ids"], KINDS).most_common()}
    if practice:
        result["recipes"] = [{**_book()[key], "uses": uses, "from": [KINDS[stock[i]["kind"]]["name"] for i in uses]}
                             for key, kind in KINDS.items() if (uses := used_up(kind.get("made", ()), stock))]
    if "land" in sheet:
        result["land"] = landscape(sheet)
    if capacity(level) or sheet.get("joined_moves"):
        bench = Joined(level, stock, inner_land.opened(sheet), sheet.get("joined_moves", 0))
        result["joined"] = {"places": bench.places, "designs": [bench.shown(move) for move in sheet["path_and_subpath"].get("joined_moves", [])]}
    return result


def used_up(made, stock):
    """The jars a recipe uses up, the lowest first and no Heart. None when one is missing."""
    uses = []
    for key in made:
        fits = [i for i, row in enumerate(stock) if row["kind"] == key and not row["heart"] and i not in uses]
        if not fits:
            return None
        uses.append(min(fits, key=lambda i: (stock[i]["awake"], stock[i]["rank"])))
    return uses


def raised(row):
    """One rank higher, and its next form once it is as high as that form is found."""
    rank, form = row["rank"] + 1, KINDS[row["kind"]].get("next")
    kind = form if form and KINDS[row["kind"]]["rank"] <= KINDS[form]["rank"] <= rank else row["kind"]
    return {**row, "kind": kind, "rank": rank}


def change(sheet, action, ids, temper=None):
    """Return the new roster and moves together. Raising keeps every reference to either jar; what a recipe used up is in no move."""
    stock = [dict(row) for row in sheet["gun"]]
    moves = sheet["path_and_subpath"].get("joined_moves", [])
    level, more = level_of(sheet), sheet.get("places", 0)
    i, gone = ids[0], []
    if action in ("combine", "spend"):
        gone = used_up(KINDS[i]["made"], stock) if action == "combine" else ids
        moves = [move for move in moves if "written" in move or not {move["lead"], *move["supporters"]} & {*gone}]
    elif action == "raise":
        i, j = sorted(ids)
        stock[i].update(raised(stock[i]), temper=temper, awake=stock[i]["awake"] or stock[j]["awake"])
        gone = [j]
    elif action == "heart":  # the weakest Heart gives way; out of the blood it is again what it was
        old = min((row for row in stock if row["heart"] and not row.get("aspect")), key=lambda row: (bool(row.get("immortal")), row["rank"]))
        old["heart"], stock[i]["heart"] = False, True
        if old.pop("immortal", None):
            stock[i]["immortal"] = True
        stock = settled(stock, level, more)
    elif action in ("wake", "sleep"):
        stock[i]["awake"] = action == "wake"
    if gone:
        stays = [n for n in range(len(stock)) if n not in gone]
        stock = [stock[n] for n in stays]
        place = {n: at for at, n in enumerate(stays)}  # where each jar stands now
        moves = [move if "written" in move else {**move, "lead": place.get(move["lead"], i), "supporters": [place.get(n, i) for n in move["supporters"]]} for move in moves]
    if action in ("add", "combine"):
        new = jar(ids[0], choice)
        stock.append({**new, "awake": fits(stock, new, level, more)})
    return stock, moves


def part(key, rank):
    """What this Gun adds to a Joined Move, with the dice it rolls at this rank."""
    kind = KINDS[key]
    return re.sub(r"\b\d+(?=d\d+)", lambda n: str(int(n[0]) * part_rolls(kind, rank)), kind["part_text"].replace("`", ""))


# ---------------------------------------------------------------- moves of several Gun

class Joined:
    """The same design goes from the bench to the fight. Slots identify individual Gun, including sleeping ones."""
    def __init__(self, level, stock, land=None, more=0):
        self.rare = inner_land.realm(level) - 1 if land else 0
        self.places = capacity(level) + more
        self.limit = band(SUPPORTERS, level)
        self.stock = [{**row, "rank": rank_of(row, level)} for row in stock]
        self.counts = Counter(row["kind"] for row in self.stock)
        self.leads = [i for i, row in enumerate(self.stock) if not row.get("aspect") and CALLS[row["kind"]]["activation"]["economy"] == "action" and "worn" not in CALLS[row["kind"]]]
        self.leads.sort(key=lambda i: (self.stock[i]["awake"], self.hurts(i)), reverse=True)
        self.written = {key: made for key, move in MOVES.items() if (made := makers(move, {str(i): row for i, row in enumerate(self.stock)}))}

    def hurts(self, i):
        """What the call deals on average in the mouth of this Gun."""
        row = self.stock[i]
        call, rank = CALLS[row["kind"]], min(row["rank"], MORTAL)
        if call["rank"] <= MORTAL:
            call = grow(call, max(0, rank - call["rank"]))
        return _expected_damage(fill_form(call["effects"], rank_values(rank)), {})

    def name(self, i):
        row = self.stock[i]
        return (CALLS[row["base"]] if row.get("aspect") else KINDS[row["kind"]])["name"] + (f" · rank {row['rank']}" if self.counts[row["kind"]] > 1 else "")

    def price(self, i, lead):
        """What a supporter adds: Honey behind an immortal lead, else Nectar."""
        if self.stock[lead]["rank"] > MORTAL:
            return int(self.stock[i]["rank"] > MORTAL)
        return 1 + (self.stock[i]["rank"] > 2)

    def part(self, i):
        row = self.stock[i]
        return "Hatched from an Aspect" if row.get("aspect") else part(row["kind"], row["rank"])

    def call(self, i):
        return call_text(self.stock[i]["kind"], self.stock[i]["rank"])

    def why_not(self, design):
        if "written" in design:
            return [] if design["written"] in self.written else [f"It needs {MOVES[design['written']]['needs_text']}."]
        if design["lead"] not in self.leads:
            return ["Choose a Gun whose call takes an Action."]
        supporters = design["supporters"]
        if not 1 <= len(supporters) <= self.limit:
            return [f"Choose 1 to {self.limit} supporters." if self.limit > 1 else "Choose one supporter."]
        slots = [design["lead"], *supporters]
        if any(i >= len(self.stock) for i in slots) or len({self.stock[i]["kind"] for i in slots}) != len(slots):
            return ["Each Gun must be a different kind that you own."]
        if any(self.stock[i].get("aspect") for i in supporters):
            return ["An Aspect Heart has no printed Part."]
        rare = sum(self.stock[i]["rank"] > MORTAL for i in supporters)
        if rare and (self.stock[slots[0]]["rank"] <= MORTAL or rare > self.rare):
            return [f"An immortal lead can take up to {self.rare} immortal supporters."]
        return []

    def shown(self, design):
        if "written" in design:
            move = MOVES[design["written"]]
            head, _, words = move["text"].partition(". ")
            *use, cost = (word.rpartition("**")[2].strip() or word.strip("*") for word in head.split(" | "))
            own = {"name": move["name"], "idea": move["name"], "picture": ""}
            return {**design, "supporters": [], **{field: design.get(field) or value for field, value in own.items()}, "own": own,
                    "use": " · ".join([*use, "once per scene"]), "cost": cost, "lines": [status_text.plain(words)], "why_not": self.why_not(design),
                    "made_of": [self.name(int(i)) for i in self.written.get(design["written"], ())]}
        i, supporters = design["lead"], sorted(design["supporters"])
        row = self.stock[i]
        immortal, call = row["rank"] > MORTAL, CALLS[row["kind"]]
        proposal = f"{self.name(supporters[0]).split()[0]} {call['name'].split()[-1]}" if supporters else call["name"]
        own = {"name": proposal, "idea": call["name"], "picture": ""}
        prices = [0 if immortal and row["heart"] else sum(cost["amount"] for way in call["cost"] for cost in way), *(self.price(j, i) for j in supporters)]
        reach = re.search(r"\*\*(?:Range|Area):\*\* ([^|\n.]+)", printed(row["kind"]))
        return {**design, "supporters": supporters, **{field: design.get(field) or value for field, value in own.items()}, "own": own,
                "use": f"Action · {reach[1].strip() if reach else 'Self'} · once per scene", "cost": f"{sum(prices)} {'Honey' if immortal else 'Nectar'}: " + " + ".join(map(str, prices)),
                "made_of": [self.name(j) for j in [i, *supporters]], "why_not": self.why_not(design),
                "lines": [f"{self.name(i)}: {self.call(i)}", *(f"{self.name(j)}: {self.part(j)}" for j in supporters)]}

    def design(self, move):
        """What a draft keeps of a move."""
        shown = self.shown(move)
        return {k: shown[k] for k in ("name", "written", "lead", "supporters", "job", "picture", "idea") if k in shown}

    def suggestions(self, job="", have=(), rng=None, most=3):
        from .menus import jobs
        kind_of = lambda key: "many" if "many" in jobs(key) else "strike" if "strike" in jobs(key) else "guard"
        taken = [{k: old.get(k) for k in ("written", "lead", "supporters")} for old in have]
        fresh = lambda move: {k: move.get(k) for k in ("written", "lead", "supporters")} not in taken and (not job or move["job"] == job)
        up = lambda slots: all(self.stock[int(i)]["awake"] for i in slots)
        written = [move for key in sorted(self.written, key=lambda key: (up(self.written[key]), MOVES[key]["rank"]), reverse=True) if fresh(move := {"written": key, "supporters": [], "job": MOVES[key]["job"]})][:(most + 1) // 2]
        offers, count, busy = [], min(self.limit, len(self.counts) - 1), Counter()
        for i in self.leads[:most * 4] if count else ():
            team, ready = [], sorted((j for j in range(len(self.stock)) if j != i and not self.stock[j].get("aspect") and (self.stock[j]["rank"] > MORTAL) <= (self.stock[i]["rank"] > MORTAL)),
                                     key=lambda j: (not self.stock[j]["awake"], busy[j], self.price(j, i), rng.random() if rng else 0))
            for j in ready:
                if len(team) < count and self.stock[j]["kind"] not in {self.stock[k]["kind"] for k in (i, *team)}:
                    team.append(j)
            move = {"lead": i, "supporters": sorted(team), "job": kind_of(self.stock[i]["kind"])}
            if not self.why_not(move) and fresh(move):
                offers.append(move)
                busy.update(team)  # the next one is carried by others
        if rng:
            rng.shuffle(offers)
        seen = Counter()

        def turn(move):
            seen[move["job"]] += 1
            return seen[move["job"]]
        offers.sort(key=turn)  # one of each job before a second one of any
        return [*written, *offers][:most]

    def answer(self, design=None, *, job="", have=()):
        result = {"places": self.places, "jobs": [{"id": "strike", "name": "One enemy"}, {"id": "many", "name": "Many enemies"},
                                                {"id": "guard", "name": "Protect or move"}]}
        if design is None:
            return {**result, "suggestions": [self.shown(move) for move in self.suggestions(job, have, Random())]}
        design = dict(design)
        if source := design.pop("source", None):
            kind, _, key = source.partition(":")
            design = {k: v for k, v in design.items() if k not in ("written", "lead")} | ({"written": key, "supporters": []} if kind == "written" else {"lead": int(key)})
        sources = [{"id": f"written:{key}", "group": "Written moves", "name": MOVES[key]["name"], "line": status_text.plain(MOVES[key]["text"]), "chosen": design.get("written") == key} for key in self.written]
        sources += [{"id": f"lead:{i}", "group": "Your own", "name": self.name(i), "price": "" if self.stock[i]["awake"] else "asleep now", "line": self.call(i), "chosen": i == design.get("lead")} for i in self.leads]
        groups = [{"key": "source", "title": "Who leads", "one": True, "rows": sources}]
        if "written" not in design:
            lead, supporters = design["lead"], design["supporters"]
            used = {self.stock[i]["kind"] for i in [lead, *supporters]}
            joins = []
            for i, row in enumerate(self.stock):
                chosen = i in supporters
                reason = "" if chosen else "This kind already has a Part." if row["kind"] in used else "All supporters chosen." if len(supporters) >= self.limit else ""
                price = ("" if row["awake"] else "asleep now · ") + f"rank {row['rank']}, {self.price(i, lead)} {'Honey' if self.stock[lead]['rank'] > MORTAL else 'Nectar'}"
                joins.append({"id": i, "name": self.name(i), "price": price, "line": self.part(i), "chosen": chosen, "why_not": reason})
            groups.append({"key": "supporters", "title": "Who joins", "hint": f"Up to {self.limit}, each of a different kind. Each adds its Part and half again as many dice.", "rows": joins})
        return {**result, "design": self.shown(design), "groups": groups}


# ---------------------------------------------------------------- the Inner Land

def heart_name(row):
    return CALLS[row["base"]]["name"] if row.get("aspect") else KINDS[row["kind"]]["name"]


def land_choices(walk, cl):
    """New choices only. Previous harvests and allocations stay in the growth record."""
    original = getattr(walk, "sheet", {})
    old = original.get("land", {})

    def choose(name, title, items, count=1):
        return walk.slot("arts", name, title, [{"id": k, "name": k, "line": v} for k, v in items.items()],
                         needs=count, level=cl)
    depth = original["path_and_subpath"]["depth"] if original else birth({**walk.draft, "choices": walk.choices})["depth"]
    if cl == RANKS[MORTAL]:
        hearts = [*(row for row in original.get("gun", ()) if row["heart"]), *({"kind": key} for key in walk.choices.get("heart", []) + walk.choices.get("second_heart", []))]
        walk.slot("arts", "immortal_heart", "The Heart that becomes immortal", [{"id": row["kind"], "name": heart_name(row)} for row in hearts], level=cl)
    for i in range(0 if cl == 21 else inner_land.fields(depth, cl - 1), inner_land.fields(depth, cl)):
        choose(f"field:{cl}:{i}", f"Field {i+1}", inner_land.BOOK["fields"])
    if cl in (26, 31):
        picked = old.get("laws", []) + walk.choices.get("laws:26", [])
        choose(f"laws:{cl}", "Laws of the Closed Valley", {k: v for k, v in inner_land.BOOK["laws"].items() if k not in picked}, 2 if cl == 26 else 1)
    eligible = {family: f"{n} Gun" for family, n in sorted(standing((), walk.have["talents"], KINDS).items()) if n >= 6}
    for i in range(4 if cl == 21 else 1):
        picked = choose(f"grain:{cl}:{i}", f"Grain at level {cl} · 2 points", eligible)
        if not picked:
            continue
        family = picked[0]
        if family in old.get("damage", {}) or f"defense:{family}" in walk.choices:
            continue
        types = sorted({t for key in walk.have["talents"] if key in KINDS and KINDS[key]["family"] == family
                        for e in _every_row(CALLS[key]) for t in e.get("damage_types", []) if t != "all"})
        if types:
            choose(f"defense:{family}", f"{family} · damage type", {t: t.title() for t in types})


def growing(land, choices, cl):
    from copy import deepcopy
    land = deepcopy(land) if land else {"fields": [], "grain": {}, "damage": {}, "laws": [], "open": "Inner Land"}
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
    land["laws"].extend(choices.get(f"laws:{cl}", []))
    return land


def landscape(sheet):
    land = sheet["land"]
    return {**land, "uses": inner_land.BOOK["fields"], "choices": inner_land.BOOK["laws"],
            "honey": inner_land.honey(land, sheet["identity"]["proficiency_bonus"]),
            "two_fires": any(key != PATH and cl >= 21 for key, cl in sheet["identity"].get("path_levels", {}).items())}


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
