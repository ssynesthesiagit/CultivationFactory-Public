"""Immortal Arts as designs: one idea, the job it does in a fight, and the pieces that serve it.

The creation page, the dice, the local AI and the Grow tab all make an Art here. A design holds ids:
{"name", "idea", "job", "picture", "source", "second_source", "dao", "second_dao", "factors", "burdens"}. The printed sums, what fits and what it does are
combat/immortal.py's; here it is asked which of a character's own abilities is worth raising, by which Divinity, and to what end.
"""
from __future__ import annotations

import re
import random as chance
from collections import Counter
from functools import cache, cached_property
from typing import Any, Iterable

from combat import action_text, immortal, rider_value
from combat.factory_compiler import _expected_damage, compile_character


Design = dict[str, Any]
FIRST = {**immortal.OPTIONAL, "name": "", "idea": "", "job": "", "picture": "", "source": "", "dao": "", "factors": [], "burdens": []}
JOBS = {  # what an Art is for, and how much of harm, hindrance and help that asks
    "find": ("Finding foes", "to uncover those who hide", {"control": 1, "help": 1, "damage": 0.3}),
    "break": ("Breaking wards", "to strip a foe of protection", {"control": 1, "damage": 0.7}),
    "escape": ("Getting clear", "to slip out of reach", {"help": 1, "damage": 0.5}),
    "close": ("Closing in", "to stand among them before they can answer", {"damage": 1, "control": 1, "help": 1}),
    "finish": ("Ending one foe", "to end one foe", {"damage": 1, "control": 0.5, "help": 0.3}),
    "sweep": ("Striking many", "to strike everyone who stands together", {"damage": 1, "control": 0.8, "help": 0.2}),
    "hold": ("Holding them", "to keep them from doing what they came to do", {"damage": 0.3, "control": 1.5, "help": 0}),
    "shelter": ("Sheltering", "to keep your own side standing", {"damage": 0.2, "control": 0.5, "help": 1.8}),
    "answer": ("Answering", "to make every attack on you cost something", {"damage": 1, "control": 1, "help": 1.5}),
}
MUST = {"finish": "damage", "sweep": "damage", "hold": "control", "shelter": "help"}
HIT, FAIL = 0.65, 0.6
SPREAD = ("targets", "friends", "area", "range_times", "die_step", "economy")  # a factor that only carries the others further
WORDS = ("name", "idea", "picture")
DEAR = ("Its refinement", "It costs")  # reasons that a burden can answer
PLAIN = {"once_per_long_rest", "concentration_required", "short_duration", "touch_required"}  # burdens any Divinity could ask for


SPECIAL = {"find": "hold", "break": "hold", "escape": "shelter"}


@cache
def specialties(dao: str, job: str) -> set[str]:
    """Factors that do the job themselves, even on a source that cannot."""
    def fits(does):
        if job == "find":
            return any(row.get("name") == "location_found" for row in immortal._nested(does, "state"))
        if job == "break":
            return any(row.get("select") == "beneficial" for row in does.get("foe", ()) if row["type"] == "end_effect")
        return any(row.get("applies_to") == "self" for row in immortal._nested(does, "teleport"))

    return {key for key, part in immortal.divinities()[dao]["factors"].items()
            if SPECIAL[job] in part["jobs"] and fits(part["does"])}


def crowd(area: dict[str, Any] | None) -> float:
    """How many foes an area usually catches."""
    return min(3.0, 1 + (area.get("size_ft") or 0) / 15) if area else 1.0


def renamed(design: Design, names: dict[str, str]) -> Design:
    """The design with its source called by another name."""
    made = {**immortal.OPTIONAL, **design}
    for field in ("source", "second_source"):
        key, way, option = made[field].partition("@")
        made[field] = names.get(key, key) + way + option
    return made


class Workshop:
    """What one character can raise to an Immortal Art."""

    def __init__(self, sheet: dict[str, Any], names: dict[str, str] = {}) -> None:
        """``names``: what a draft calls the Forged Techniques of its sheet."""
        made = compile_character(sheet, actor_id="draft", only_owned=True)
        self.mechanics, self.who, self.numbers = {(name := names.get(key, key)): {**row, "mechanic_id": name} for key, row in made["mechanics"].items()}, made["who"], made["numbers"]
        self.names = made["aspect_names"]
        self.forged = {names.get(row["technique_id"], row["technique_id"]): row["primary_aspect_effect"]["talent_id"] for row in immortal.techniques(sheet)}
        self.places, _ = immortal.art_slots(sheet)
        block = sheet["aspects_and_talents"]
        self.aspects = block["aspect_record_ids"]
        self.main = self.aspects[0] if self.aspects else ""
        self.weapon = 5 + self.who["mod"] + (4 if self.who["cl"] >= 11 else 0)
        self.swing = 5 + self.who["cl"] + self.who["mod"]  # the damage of one good action: the measure of everything that is not damage
        self.sources = {key: source for mechanic in self.mechanics.values() if "stock" not in mechanic for key in immortal.source_ways(mechanic)  # a Gun teaches no Art
                        if immortal.carries(source := immortal.source_of(key, self.mechanics))}
        self.marks = {row["mark"].replace("_", " ") for mechanic in self.mechanics.values() for row in immortal._walk([*mechanic.values()]) if row.get("type") == "mark"}
        self._made: dict[str, Any] = {}
        self._plain: dict[str, dict[str, float]] = {}

    # ------------------------------------------------------------------ one design

    def source(self, design: Design) -> dict[str, Any] | None:
        source = immortal.source_for(design, self.mechanics)
        return source if source and immortal.carries(source) else None

    def why_not(self, design: Design) -> list[str]:
        return immortal.why_not(design, self.source(design), self.who)

    def art(self, design: Design) -> dict[str, Any] | None:
        key = immortal.key_of(design)
        if key not in self._made:
            self._made[key] = immortal.mechanic_for(design, self.mechanics, self.who, key)
        return self._made[key]

    def shown(self, design: Design, have: Iterable[Design] = ()) -> dict[str, Any]:
        """The design as a player reads it: what it does, what it costs, what it is made of, and why it does not work where it does not."""
        design = {**immortal.OPTIONAL, **design}
        if not self.source(design):  # it was raised from an ability this character let go
            return {**design, "own": {word: design[word] for word in WORDS}, "why_not": self.why_not(design), "lines": [], "use": "", "cost": "", "made_of": []}
        own = self.named({**design, "name": "", "idea": "", "picture": ""}, [each["name"] for each in have if each["name"] != design["name"]])
        source, (dao, factors, burdens) = self.source(design), immortal.pieces(design)
        price = immortal.price(design, source, self.who)
        does, focus = self.gives(source), immortal.focus(source)
        return {**design, **{word: design[word].strip() or own[word] for word in WORDS}, "own": {word: own[word] for word in WORDS}, "why_not": self.why_not(design),
                "lines": [f"{source['name']}, raised by the Dao of {dao['name']}{': ' * bool(does)}{does}.", *immortal.lines(design, source, self.who)[1:]], "use": self.use(design),
                "cost": f"{price['cp']} CP{f' and {focus} Focus' if focus else ''}, Mandate {price['complexity']} (threshold {price['threshold']}), refinement check {price['dc']} (you reach {20 + price['bonus']}), {price['days']} days and {price['gold']} gold",
                "made_of": [*(immortal.source_of(key, self.mechanics)["name"] for key in (design["source"], design["second_source"]) if key),
                            *(f"Dao of {immortal.divinities()[key]['name']}" for key in (design["dao"], design["second_dao"]) if key), *(part["name"] for part in [*factors, *burdens])]}

    def use(self, design: Design) -> str:
        """Action, range and how often, in one line."""
        art = self.art(design)
        if not art:
            return "It does not hold together yet"
        feet, limit = (art.get("range") or {}).get("feet"), {"once_per_long_rest": "once per Long Rest", "once_per_short_rest": "once per Short Rest", "once_per_encounter": "once per fight"}
        how = {"action": "Action", "bonus_action": "Bonus Action", "reaction": "Reaction"}[art["activation"]["economy"]]
        return ", ".join(filter(None, [how, f"{feet} feet" if feet else "", limit.get(str(art.get("use_limit")), "")]))

    def answer(self, design: Design | None, *, job: str = "", have: Iterable[Design] = ()) -> dict[str, Any]:
        """What the builder shows: some good Arts to begin with, or one design and everything that may be changed about it."""
        have = list(have)
        head = {"places": self.places, "jobs": [{"id": key, "name": name, "aim": aim} for key, (name, aim, _) in JOBS.items()]}
        if design is not None:
            design = self.fitted(design)
            return {**head, "design": self.shown(design, have), "groups": self.groups(design)}
        used, found, dice = {each["job"] for each in have}, [], chance.Random()
        for each in [job] if job else sorted(set(self.leaning) - used or self.leaning, key=self.leaning.get, reverse=True):
            found += self.best(each, dice, apart=[*have, *found], count=4 if job else 1)
        return {**head, "suggestions": [self.shown({**each, "name": "", "idea": "", "picture": ""}, have) for each in found]}

    def fitted(self, design: Design) -> Design:
        """The design after a change: every piece that still goes with it stays, the others go."""
        made = {**FIRST, **design, "factors": [], "burdens": []}
        for field in ("source", "second_source"):  # its ability may have learned a choice since: the first one is what it was made with
            if made[field] not in self.sources:
                made[field] = next((key for key in self.sources if key.partition("@")[0] == made[field]), "")
        made["source"] = made["source"] or self.source_rows(made)[0]["id"]
        if made["second_source"] and not self.source(made):
            made["second_source"] = ""
        if made["second_dao"] not in immortal.partners(made["dao"], self.who["cl"]):
            made["second_dao"] = ""
        dao, source = immortal.pieces(made)[0], self.source(made)
        for kind in ("factors", "burdens"):
            for key in design[kind]:
                grown = {**made, kind: [*made[kind], key]}
                if key in dao[kind] and all(reason.startswith(DEAR) for reason in immortal.why_not(grown, source, self.who)):
                    made = grown
        art = self.art(made)
        answers = bool(art) and art["activation"]["economy"] == "reaction"
        if art and (answers != (made["job"] == "answer") or not self.serves(made)):
            made["job"] = "answer" if answers else max((job for job in JOBS if job != "answer"), key=lambda job: self.serves({**made, "job": job}))
        return made

    def groups(self, design: Design) -> list[dict[str, Any]]:
        """Everything the Art could be made of, what it costs, and why it does not fit where it does not."""
        source, dao = self.source(design), immortal.pieces(design)[0]
        fitting, now = self.daos(source), self.why_not(design)
        spoken = lambda part, made: immortal.spoken(part, made, source, self.who)

        def piece(kind: str, part: dict[str, Any]) -> dict[str, Any]:
            chosen = part["id"] in design[kind]
            made = design if chosen else {**design, kind: [*design[kind], part["id"]]}
            why = [] if chosen else [reason for reason in self.why_not(made) if reason not in now or not reason.startswith(DEAR)]
            price = f"{part['cp']} CP, {part['mandate']} Mandate" if kind == "factors" else f"saves {part['cp']} CP and {part['stability']} on the check"
            group = "For role play only" if kind == "factors" and not part["does"] else "What any Dao can add" if part.get("general") else ""
            return {"id": part["id"], "name": part["name"], "line": spoken(part, made), "price": price, "chosen": chosen, "why_not": " ".join(why), "group": group}

        factors = [piece("factors", part) for part in dao["factors"].values() if "does" in part]
        groups = [
            {"key": "source", "title": "The art it is raised from", "hint": "", "one": True, "rows": self.source_rows(design)},
            {"key": "dao", "title": "The Dao that raises it", "hint": "", "one": True, "rows": sorted(
                ({"id": key, "name": each["name"], "line": each["about"], "price": f"{each['cp']} CP, {immortal.mandate(each, source, self.who)} Mandate", "chosen": key == design["dao"], "why_not": "",
                  "group": f"Close to {source['name'].partition(':')[0]}" if key in fitting else "Further away: more pieces are needed to join them"} for key, each in immortal.divinities().items()),
                key=lambda row: (row["group"].startswith("Further"), row["name"]))},
            {"key": "factors", "title": "What the Dao adds", "hint": "Each one makes it harder to refine than the last.", "one": False, "rows": sorted(factors, key=lambda row: ("", "What any Dao can add", "For role play only").index(row["group"]))},
            {"key": "burdens", "title": "What it asks in return", "hint": "", "one": False, "rows": [piece("burdens", part) for part in dao["burdens"].values() if "says" in part]}]

        def optional(key, title, rows):
            return {"key": key, "title": title, "hint": "", "one": True, "rows": [{"id": "", "name": "None", "chosen": not design[key]},
                    *({**row, "chosen": row["id"] == design[key]} for row in rows)]}

        if self.who["cl"] >= 21:
            partners = immortal.partners(design["dao"], self.who["cl"])
            groups.insert(2, optional("second_dao", "A second Dao", (row for row in groups[1]["rows"] if row["id"] in partners)))
        groups.insert(1, optional("second_source", "A second ability", (row for row in groups[0]["rows"] if self.source({**design, "second_source": row["id"]}))))
        return groups

    def source_rows(self, design: Design) -> list[dict[str, Any]]:
        """The abilities an Art can be raised from, the character's own first."""
        rows = [{"id": key, "name": source["name"], "line": self.gives(source), "chosen": key == design["source"], "why_not": "", "group": self.kin(source), "near": self.near(source)}
                for key, source in self.sources.items()]
        near = {row["group"]: max(each["near"] for each in rows if each["group"] == row["group"]) for row in rows}
        return sorted(rows, key=lambda row: (-near[row["group"]], row["group"], row["name"]))

    def kin(self, source: dict[str, Any]) -> str:
        """Where an ability comes from, in a word or two."""
        return {"forged_technique": "Your Forged Techniques", "path_feature": "Your Path", "subpath_feature": "Your Path"}.get(source["kind"]) or self.names.get(source.get("aspect_id"), "Other abilities")

    def gives(self, source: dict[str, Any]) -> str:
        """What a source does, in a few words."""
        effects, area = source["effects"], source.get("area") or {}
        size = f"{area['size_ft']}-foot {action_text._SHAPES.get(area.get('shape'), area.get('shape'))}" if area.get("size_ft") else ""
        whom = {"allies_in_area": "each ally", "enemies_in_area": "each foe"}.get(effects[0].get("applies_to") if effects else None, "each creature")
        does = self._told(effects, {"effects": effects, "numbers": self.numbers, "place": size, "name": source["name"]})
        where = f"{whom} in a {size}" if size and does and not any(row.get("type") == "zone" for row in effects) else ""
        return "; ".join(dict.fromkeys(filter(None, [self.needs(source), where, *does])))

    def _told(self, rows: Iterable[dict[str, Any]], typed: dict[str, Any], start: str = "") -> list[str]:
        """What these rows do, with the roll that decides over it. ``start``: how a save begins inside another sentence."""
        said: list[str] = []
        for row in (row for row in rows or [] if isinstance(row, dict)):
            kind = row.get("type")
            if kind == "attack":
                said += [f"on a hit, {action_text._join(hits)}"] if (hits := self._told(row.get("on_hit"), typed, "it makes a ")) else []
            elif kind == "save":
                fail, good = (self._told(row.get(key), typed, "it makes a ") for key in ("on_fail", "on_success"))
                if row.get("on_fail") and not fail:
                    fail = [f"{typed['name']} takes hold"]
                half = any(each.get("type") == "half_damage" for each in row.get("on_success") or [])
                if fail or good:
                    said.append(f"{start}{action_text._ability(row.get('ability'))} save{' or ' + action_text._join(fail) if fail else ''}{', half damage on a success' if half else ''}{'; on a success, ' + action_text._join(good) if good else ''}".strip())
            elif kind == "zone":
                spec = row.get("zone_spec") or row
                deeds = dict.fromkeys(line for trigger in spec.get("triggers") or [] for line in self._told(trigger.get("effects"), typed))
                said.append(f"a lasting {typed['place'] or 'place'}{': ' + '; '.join(deeds) if deeds else ''}")
            elif kind == "extra_damage":
                hits = [line for line in action_text._outcomes([{**row, "type": "damage", "applies_to": "target"}], typed) if "equal to 0" not in line]
                hits += self._told(row.get("effects"), typed, "it makes a ")
                said += [f"on each hit, {action_text._join(hits)}"] if hits else []
            elif kind != "half_damage":
                said += action_text._outcomes([row], typed) or [line for key in ("effects", "on_hit", "on_fail", "on_success", "then") for line in self._told(row.get(key), typed, start)]
        return action_text._one_blow(said)

    @staticmethod
    def needs(source: dict[str, Any]) -> str:
        """What must be there before the ability works: the mark it starts from, a mark or a state on its target, a kind of creature, a state of its user."""
        plain = lambda words: ", ".join(re.sub(r"resource:\w+\.|\b\d+ ", "", word).replace("|", " or ").replace("_", " ") for word in ([words] if isinstance(words, str) else words) if not word.startswith("not "))
        target, use, effects = source["target"] if isinstance(source.get("target"), dict) else {}, source["activation"], source["effects"]
        start = [row["mark"] for row in effects if row.get("type") == "origin_choice" and row.get("only") and row.get("mark")]
        kinds = dict.fromkeys(kind for row in effects if row.get("only_kind") for kind in (row["only_kind"]["kinds"] if isinstance(row["only_kind"], dict) else row["only_kind"]))
        if start:
            return f"only from where your {plain(start)} already is"
        if target.get("requires_mark"):
            return f"only on one with your {plain(target['requires_mark'])} on it"
        if target.get("requires_state") and target.get("text"):
            return f"only on {target['text'][0].lower()}{target['text'][1:]}"
        if state := target.get("requires_state") or target.get("requires_condition") or [*kinds]:
            return f"only on one that is {plain(state)}" if not kinds else f"only on these: {plain(state)}"
        while_ = use.get("requirement") or plain(use.get("needs") or use.get("requires_state") or [])
        return f"only when this holds: {while_}" if while_ else ""

    # ------------------------------------------------------------------ what it is worth in a fight

    def worth(self, art: dict[str, Any]) -> dict[str, float]:
        """{"damage", "control", "help"} of one use, in hit points, with this character's numbers."""
        sums: Counter[str] = Counter()
        self._add(sums, art["effects"], 1.0, crowd(art.get("area")))
        return {part: max(0.0, sums[part]) for part in ("damage", "control", "help")}

    def _add(self, sums: Counter[str], rows: Iterable[dict[str, Any]], odds: float, foes: float) -> None:
        point = self.swing / rider_value.FAMILY_CAPS["condition_or_mode"]
        for row in rows or []:
            kind, mine = row.get("type"), row.get("applies_to") in ("self", "ally", "allies", "allies_in_area")
            if kind in ("damage", "extra_damage"):
                amount = odds * _expected_damage([row], self.numbers)
                sums["damage"] += -amount if mine else amount * foes
            elif kind == "attack":
                sums["damage"] += odds * HIT * self.weapon * (row.get("weapon") is not None)
                self._add(sums, row.get("on_hit"), odds * HIT, foes)
                self._add(sums, row.get("on_miss"), odds * (1 - HIT), foes)
            elif kind == "save":
                self._add(sums, row.get("on_fail"), odds * FAIL, foes)
                if any(each.get("type") == "half_damage" for each in row.get("on_success") or []):
                    sums["damage"] += odds * (1 - FAIL) * foes * _expected_damage([each for each in row["on_fail"] if each.get("type") in ("damage", "extra_damage")], self.numbers) / 2
            elif kind == "zone":
                spec = row.get("zone_spec") or row
                for trigger in spec.get("triggers") or []:
                    self._add(sums, trigger["effects"], 1.5 * odds, max(1.0, foes, crowd({"size_ft": spec.get("size_ft")})) * 0.7)
                sums["control"] += 3 * point * len(spec.get("inside") or [])
                sums["help" if not (spec.get("triggers") or spec.get("inside")) else "control"] += 3 * point
            elif kind == "extra_targets":
                reached = min(2.5, row["count"] if isinstance(row.get("count"), int) else self.who["pb"])
                self._add(sums, row.get("effects"), 0.8 * odds * reached, 1.0)
            elif kind == "aspect_check":
                self._add(sums, row.get("on_success"), odds / 2, foes)
            elif kind in ("temp_hp", "healing"):
                sums["help"] += odds * _expected_damage([{**row, "type": "damage"}], self.numbers)
            elif row.get("effects"):  # few foes are of the one kind that it is good against
                self._add(sums, row["effects"], odds * (0.15 if kind == "if_creature_kind" else 0.5), foes)
            elif mine:
                sums["help"] += odds * point * (rider_value.estimate_rider_utility({"effects": [row], "numbers": self.numbers}, target_kind="SELF", lasting=False) or 3)
            else:
                sums["control"] += odds * foes * point * (rider_value.estimate_rider_utility({"effects": [{**row, "applies_to": "target"}], "numbers": self.numbers}, target_kind="HOSTILE_ENTITY", lasting=False) or 3)

    def serves(self, design: Design) -> float:
        """How well the Art does its job; 0 when it does not."""
        art = self.art(design)
        if not art:
            return 0.0
        if design["job"] in SPECIAL and not specialties(design["dao"], design["job"]).intersection(design["factors"]):
            return 0.0
        parts = self.worth(art)
        if design["job"] in MUST and parts[MUST[design["job"]]] <= 0 or design["job"] == "answer" and art["activation"]["economy"] != "reaction":
            return 0.0
        return sum(parts[part] * share for part, share in JOBS[design["job"]][2].items()) * (1.2 if art["activation"]["economy"] == "bonus_action" else 1.0)

    # ------------------------------------------------------------------ what belongs to whom

    def near(self, source: dict[str, Any]) -> float:
        """How much an ability is this character's own: its first Aspects, its Path, its own techniques. One that waits for something else first is worth less."""
        need = self.needs(source)
        ready = 1.0 if not need else 0.2 if " your " in need and not any(mark in need for mark in self.marks) else 0.4
        if source["kind"] == "forged_technique":
            return 1.6 * ready
        aspect = source.get("aspect_id")
        return ready * ((1.7 if aspect == self.main else 1.2 if aspect in self.aspects[:3] else 0.8) if aspect else 1.1 if source["kind"] in ("path_feature", "subpath_feature") else 0.5)

    def daos(self, source: dict[str, Any]) -> dict[str, float]:
        """The Divinities that go with an ability: those of its Aspect, best of all where the character's first Aspect says the same."""
        table, own = immortal.rules()["aspects"], set(immortal.rules()["aspects"].get(self.main, ()))
        printed = table.get(source.get("aspect_id") or "", ())
        return {key: 1.5 if key in own else 1.0 for key in printed} if printed else dict.fromkeys(own, 1.0)

    # ------------------------------------------------------------------ making good ones

    def grown(self, design: Design, random: chance.Random, spent: Iterable[str] = ()) -> Design | None:
        """The design with the pieces that make it better at its job, and a price its owner can pay; None when it comes to nothing.
        What the owner's other Arts do already (``spent``) is not done again."""
        dao, best = immortal.pieces(design)[0], 0.0
        job = design["job"]
        bare = 0.0 if job in SPECIAL else self._bare(design)
        serving = [part for part in dao["factors"].values() if part.get("does") and SPECIAL.get(design["job"], design["job"]) in part["jobs"] and (part.get("general") or part["id"] not in spent)]
        while len(design["factors"]) < 3:
            better = []
            for part in serving:
                if not design["factors"] and job in SPECIAL and part["id"] not in specialties(design["dao"], job):
                    continue
                if part["id"] in design["factors"] or design["factors"] and self._again(part, design):
                    continue
                made = self.payable({**design, "factors": [*design["factors"], part["id"]]}, random)
                if made and (points := self.serves(made)) > max(best, bare) * 1.08:
                    better.append(((points - max(best, bare)) * self.belongs(part, design["source"]) / part["mandate"] ** 0.5, points, made))
            if not better:
                break
            better = sorted(better, key=lambda row: -row[0])[:4]
            _, best, design = random.choices(better, [row[0] for row in better])[0]
        return self.eased(design, random) if self.of_its_own(design) else None

    @staticmethod
    def of_its_own(design: Design) -> bool:
        """Whether a piece of its Divinity does something of its own, and not only makes the ability wider or quicker."""
        return any(not part.get("general") and not set(part["does"]) <= {*SPREAD, "needs", "after"} for part in immortal.pieces(design)[1])

    def belongs(self, part: dict[str, Any], key: str) -> float:
        """How much a factor continues what the source does already: what strikes strikes in a new way, what helps helps in a new way."""
        worth, does = self.plain(key), {*part["does"]}
        turned = {"friend", "self", "friends", "allies", "ally"} if worth["damage"] + worth["control"] > worth["help"] else {"foe", "pierce", "targets"}
        return (0.6 if part.get("general") else 0.5 if self._deeds(part) == {"damage"} else 1.0) * (0.3 if does & turned and not does & ({"foe", "friend"} - turned) else 1.0)

    def _bare(self, design: Design) -> float:
        """What the source is worth for the job as it is, without an Art."""
        parts = self.plain(design["source"])
        return sum(parts[part] * share for part, share in JOBS[design["job"]][2].items())

    def plain(self, key: str) -> dict[str, float]:
        """What a source is worth as it is."""
        if key not in self._plain:
            self._plain[key] = self.worth(immortal.source_of(key, self.mechanics))
        return self._plain[key]

    @staticmethod
    def _deeds(part: dict[str, Any]) -> set[str]:
        """What a factor does, one word for each kind of thing."""
        does = part["does"]
        rows = [row for word in ("foe", "friend", "self", "first", "allies", "ally") for row in does.get(word) or []]
        return {row.get("condition") or row.get("name") or row["type"] for row in rows} | {word for word in does if word in (*SPREAD, "field", "wall", "pierce", "answer", "types", "again")}

    def _again(self, part: dict[str, Any], design: Design) -> bool:
        """Whether the design has this already: a second helping is another piece only where the Divinity prints it as one."""
        if part["does"].get("after"):
            return False
        have = {deed for each in immortal.pieces(design)[1] for deed in self._deeds(each)}
        return bool(self._deeds(part) & have - ({"field"} if "DOMAIN" in (design["dao"], design.get("second_dao")) else set()))

    def payable(self, design: Design, random: chance.Random) -> Design | None:
        """The design, with the burdens it takes to refine it at all; None when it cannot be."""
        why = self.why_not(design)
        while why and all(reason.startswith(DEAR) for reason in why):
            heavier = self.burdened(design, random)
            if heavier is None or len(heavier["burdens"]) > 2:
                return None
            design, why = heavier, self.why_not(heavier)
        return None if why else design

    def burdened(self, design: Design, random: chance.Random) -> Design | None:
        """One more burden, out of the same idea: the Divinity's own before those every Divinity could ask for."""
        offered = {}
        for part in immortal.pieces(design)[0]["burdens"].values():
            made = {**design, "burdens": [*design["burdens"], part["id"]]}
            if "does" in part and part["id"] not in design["burdens"] and SPECIAL.get(design["job"], design["job"]) in part["jobs"] and all(
                    reason.startswith(DEAR) for reason in self.why_not(made)):
                offered[part["id"]] = (0.4 if part["id"] in PLAIN else 1.5) * part["stability"]
        if not offered:
            return None
        chosen = random.choices([*offered], [*offered.values()])[0]
        return {**design, "burdens": [*design["burdens"], chosen]}

    def eased(self, design: Design, random: chance.Random) -> Design:
        """An Art that asks much of the pool takes one burden that belongs to it."""
        if design["burdens"] or immortal.price(design, self.source(design), self.who)["cp"] <= self.who["pool"] / 5:
            return design
        made = self.burdened(design, random)
        return made if made and self.serves(made) > 0 else design

    def jobs(self, key: str) -> list[str]:
        """What an Art on this ability can be for: more of what the ability is good at."""
        if not self.gives(self.sources[key]) or "mount" in self.needs(self.sources[key]):
            return []  # nobody could say what is raised here, or it waits for an animal to ride; the player may still choose it
        source, parts = self.sources[key], self.plain(key)
        reacts = source["activation"]["economy"] == "reaction"
        if reacts:
            return ["answer"]
        wide = bool((source.get("area") or {}).get("size_ft")) or any(row["type"] == "zone" for row in source["effects"])
        near = any(row["type"] in ("movement", "teleport") for row in source["effects"]) or bool(parts["damage"]) and 0 < ((source.get("range") or {}).get("feet") or 0) <= 10
        found = []
        if parts["damage"]:
            found += ["sweep"] if wide else ["finish", "sweep"]
            found += ["answer"] if not wide else []
        if parts["control"] or parts["damage"]:
            found.append("hold")
        if near:
            found.append("close")
        if parts["help"] > max(parts["damage"], parts["control"]):
            found.append("shelter")
        return list(dict.fromkeys(found))

    def _called(self, key: str) -> str:
        """What two sources have in common that are parts of one ability; a Forged Technique is part of what it is made from."""
        whole = lambda key: key.partition("#")[0].partition("@")[0]
        return whole(self.forged.get(whole(key), key))

    def delivery(self, design: Design) -> tuple:
        """What a player can do differently with another Art for the same job."""
        art = self.art(design)
        reach, area, target = art.get("range") or {}, art.get("area") or {}, art.get("target") or {}
        saves = frozenset(row.get("ability") for row in immortal._nested(art["effects"], "save"))
        return (art["activation"]["economy"], reach.get("feet") or 0, area.get("shape"), area.get("size_ft"),
                target.get("kind"), saves, any(immortal._nested(art["effects"], "extra_targets")))

    def best(self, job: str, random: chance.Random, *, apart: Iterable[Design] = (), count: int = 1, look: int = 6) -> list[Design]:
        """The best finished Arts for one job, each on a source of its own; none like those ``apart``."""
        apart = list(apart)
        taken, spent = {(self._called(each["source"]), each["dao"]) for each in apart}, {part for each in apart for part in each["factors"]}
        used, raised = Counter(each["dao"] for each in apart), Counter(called for called, _ in taken)
        fresh, again, far = {}, {}, {}
        for key, source in self.sources.items():
            if SPECIAL.get(job, job) not in self.jobs(key):
                continue
            strength, close = (1 + self._bare({**FIRST, "job": job, "source": key}) / self.swing) * self.near(source) ** 2, self.daos(source)
            for dao in immortal.divinities():
                if job in SPECIAL and not specialties(dao, job):
                    continue
                if (self._called(key), dao) not in taken:
                    ways = far if dao not in close else again if raised[self._called(key)] else fresh
                    ways[key, dao] = strength * close.get(dao, 1.0) / (1 + 3 * used[dao]) / (1 + 3 * raised[self._called(key)])
        found: list[tuple[float, Design]] = []
        for ways in (fresh, again, far):  # an ability twice, and then a Divinity further away, only where nothing else serves
            order = [] if found else sorted(ways, key=lambda way: random.random() ** (1 / ways[way]), reverse=True)
            for (key, dao), done in [*((way, spent) for way in order[:look * 3]), *((way, ()) for way in order[:look])]:  # and so with a piece
                if len(found) == look or found and not done and spent:
                    break
                if any(self._called(each["source"]) == self._called(key) for _, each in found):
                    continue
                made = self.grown({**FIRST, "job": job, "source": key, "dao": dao}, random, done)
                if made:
                    found.append((self.serves(made) * ways[key, dao] ** 0.5, made))
        found.sort(key=lambda row: -row[0])
        daos: Counter[str] = Counter()
        for at, (_, design) in enumerate(found):  # each by another Divinity first
            found[at] = (daos[design["dao"]], design)
            daos[design["dao"]] += 1
        deliveries = {self.delivery(each) for each in apart if each["job"] == job}
        new, like = [], []  # one that comes as another Art for this job does only where nothing else is left
        for _, design in sorted(found, key=lambda row: row[0]):
            made = self.fused(design, spent)
            (like if deliveries and self.delivery(made) in deliveries else new).append(made)
            if len(new) == count:
                break
        return [self.named(made, [each["name"] for each in apart]) for made in [*new, *like][:count]]

    def fused(self, design: Design, spent: set[str]) -> Design:
        """Try one piece of another fitting Dao only on the finished suggestions."""
        partners = immortal.partners(design["dao"], self.who["cl"])
        if not partners:
            return design
        best, score = design, self.serves(design) * 1.08
        for key in sorted(partners & self.daos(self.sources[design["source"]]).keys()):
            for part in immortal.divinities()[key]["factors"].values():
                if not part.get("does") or part.get("general") or part["id"] in spent or SPECIAL.get(design["job"], design["job"]) not in part["jobs"] or self._again(part, design):
                    continue
                made = {**design, "second_dao": key, "factors": [*design["factors"], part["id"]]}
                if (points := self.serves(made)) > score:
                    best, score = made, points
        return best

    def swapped(self, design: Design, random: chance.Random, most: int = 2, spent: Iterable[str] = ()) -> list[Design]:
        """The same Art with one piece changed for another that serves it nearly as well."""
        dao, good, found = immortal.pieces(design)[0], self.serves(design), []
        for part in dao["factors"].values():
            if not part.get("does") or part["id"] in design["factors"] or SPECIAL.get(design["job"], design["job"]) not in part["jobs"] or part["id"] in spent and not part.get("general"):
                continue
            for at in range(len(design["factors"])):
                rest = {**design, "factors": [*design["factors"][:at], *design["factors"][at + 1:]], "burdens": []}
                if rest["factors"] and self._again(part, rest):
                    continue
                made = self.payable({**rest, "factors": [*rest["factors"], part["id"]]}, random)
                if made and self.of_its_own(made) and self.serves(made) > good * 0.7:
                    found.append((self.serves(made) * self.belongs(part, design["source"]), part["id"], self.eased(made, random)))
        best = {part: made for _, part, made in sorted(found, key=lambda row: row[0])}
        return [*best.values()][:-most - 1:-1]

    @cached_property
    def leaning(self) -> dict[str, float]:
        """How much this character's own abilities ask for an Art of each job."""
        lean: Counter[str] = Counter()
        for key, source in self.sources.items():
            jobs = self.jobs(key)
            for at, job in enumerate(jobs):
                lean[job] += self.near(source) ** 2 / (1 + at) / len(source.get("options") or [1])
        if self.places > 6:
            for job, base in SPECIAL.items():
                if lean[base]:
                    lean[job] = lean[base] / 2
        return dict(lean)

    def tasks(self, have: Iterable[Design] = ()) -> tuple[list[str], list[str]]:
        """The jobs none of its Arts has yet, and all of them; what the character is best at first."""
        jobs, done = sorted(self.leaning, key=self.leaning.get, reverse=True), {design["job"] for design in have}
        return [job for job in jobs if job not in done], [job for job in jobs if job not in SPECIAL]

    def compose(self, count: int, random: chance.Random, have: Iterable[Design] = ()) -> list[Design]:
        """``count`` Arts in all, each with a job, a source and, where it can, a Divinity of its own."""
        made = list(have)
        first, every = self.tasks(made)
        for jobs in (first, *(list(every) for _ in range(count // len(every) + 1))):  # a job again only when every job is done
            while jobs and len(made) < count:
                job = random.choices(jobs, [self.leaning[job] for job in jobs])[0]
                jobs.remove(job)
                made += self.best(job, random, apart=made)
        return made

    # ------------------------------------------------------------------ saying it

    def lead(self, design: Design) -> dict[str, Any]:
        """The factor the Art is about: the heaviest one that does something of its own."""
        named = immortal.pieces(design)[1]
        return max(named, key=lambda part: (not set(part["does"]) <= {*SPREAD, "needs", "after"}, not part.get("general"), {"damage"} != self._deeds(part), part["mandate"]))

    def named(self, design: Design, apart: Iterable[str] = ()) -> Design:
        """Name, idea and picture said from the pieces, where nobody wrote better ones; ``apart``: the names of the others."""
        art, dao = self.source(design)["name"].partition(":")[0].partition(",")[0], immortal.pieces(design)[0]
        turns = [part["turn"] for part in sorted(immortal.pieces(design)[1], key=lambda part: part is not self.lead(design)) if "turn" in part]
        turn = next((turn for turn in turns if not any(turn in name for name in apart)), turns[0] if turns else "Not Yet Raised")
        return {**design, "name": design["name"] or f"{art}, {turn}", "idea": design["idea"] or f"{art}, {turn.lower()}, {JOBS[design['job']][1]}.",
                "picture": design["picture"] or f"{dao['seen'][0].upper()}{dao['seen'][1:]}."}
