"""Forged Techniques as designs: one idea, the job it does in a fight, and the pieces that serve it.

The creation page, the dice, the local AI and the Grow tab all make a technique here. A design holds ids:
{"name", "idea", "job", "picture", "primary", "form", "secondaries", "augments", "drawbacks", "choices"}.
What a piece costs and which jobs it serves is data (combat/rules/forged_techniques.json and the printed tables);
whether it does anything in this technique is asked of the compiler, and what the technique is worth of the character's own numbers.
"""
from __future__ import annotations

import random as chance
import re
from collections import Counter
from functools import cached_property, lru_cache
from itertools import islice
from typing import Any, Iterable

from character_creation.constructed_arts import forging_authority as printed
from character_creation.constructed_arts.forge_design import design_issues
from character_creation.constructed_arts.forged_technique import _action_type, construct_forged_technique, delivered_design, design_mechanics
import path_keys
from combat import action_text, forged, rider_value, table_advance, wheel_moves
from combat.effect_harm import classify_effect
from combat.factory_compiler import compile_character
from combat.table_levelup import ROOT
from combat.status_text import printed_rules
from combat.typed_executor import static_formula
from creation.menus import does
from factory_authoring.typed_mechanics import dice_for_cl

Design = dict[str, Any]
FIRST = {"primary": "", "form": "", "secondaries": [], "augments": [], "drawbacks": [], "choices": {}, "name": "", "idea": "", "job": "", "picture": ""}
LISTS = ("secondaries", "augments", "drawbacks")  # in this order: an Augment may work on what a second art brings
PIECES = ("primary", "form", *LISTS, "choices")
HINDRANCES = ("minor_hindrance", "major_condition", "severe_hindrance")
DAMAGE = ("damage", "extra_damage")
#: Pieces that say when it is used, not what it does.
WHEN = ("reaction_activation", "bonus_action_activation", "once_per_short_rest", "once_per_long_rest")
#: How much of what foes deal is of these kinds; any other kind is one part in ten.
COMMON = {"bludgeoning": 0.3, "piercing": 0.3, "slashing": 0.3}
#: Average number of foes an area of this size catches: one, and one more for each so many feet.
CROWD = {"cone": 20, "line": 40}
HIT, FAIL = 0.65, 0.6


def arts_of(designs: Iterable[Design]) -> set[str]:
    """The arts these techniques are made of; another technique of the same person is made of others."""
    return {key for design in designs for key in (design["primary"], *design["secondaries"])}


def crowd(area: dict[str, Any] | None) -> float:
    if not area or not area.get("size_ft"):
        return 1.0
    if isinstance(area["size_ft"], str):
        return 2.0  # a printed size that grows with its user
    return min(3.0, 1 + area["size_ft"] / CROWD.get(area["shape"], 15) * ((area.get("width_ft") or 5) / 5) ** 0.5)


WRAPS = {"attack", "save", "zone", "extra_targets", "on_event", "half_damage", "if_missed_by", "ignore_resistance", "move_to_aim"}


def deed(row: dict[str, Any]) -> str:
    """What this effect does, without the other effects it carries."""
    kind, mine = row.get("type"), row.get("applies_to") in ("self", "ally", "allies_in_area")
    if kind == "condition":
        return row.get("condition")
    if kind in ("movement", "forced_movement"):
        return "move_self" if mine else "move_foe"
    if kind == "speed" and not mine:
        return "slowed"
    return "self_damage" if kind == "damage" and row.get("applies_to") == "self" else kind


def done(rows: Iterable[dict[str, Any]]) -> set[str]:
    """What these effects do to people, one word for each kind of thing: restrained, slowed, move_foe, move_self, heal, damage."""
    return {deed(row) for row in forged._walk(rows) if row.get("type") not in WRAPS}


def kinds(rows: Iterable[dict[str, Any]]) -> set[str]:
    """The same, with things that come to the same for the one they happen to under one word."""
    same = forged.rules()["same_deed"]
    return {same.get(deed, deed) for deed in done(rows)}


@lru_cache(maxsize=None)
def deeds(aspect_id: str) -> Counter[str]:
    """What the printed arts of an Aspect do, as shares of its arts: chains restrain, water pushes, shadows step away."""
    arts = [row for row in design_mechanics().values() if row.get("aspect_id") == aspect_id and row.get("effects")]
    found = Counter(deed for art in arts for deed in done(forged._printed(art)))
    return Counter({deed: count / len(arts) for deed, count in found.items()})


def smithy(sheet: dict[str, Any], talent_rows: Iterable[dict[str, Any]], owner: str, *, gm: bool = False) -> Forge:
    """Where the character of this sheet forges."""
    return Forge(sheet, talent_rows, owner, gm=gm)


class Forge:
    """What one character can forge."""

    def __init__(self, sheet: dict[str, Any], talent_rows: Iterable[dict[str, Any]], owner: str, *, gm: bool = False) -> None:
        self.rules, self.table, self.mechanics = printed.load_forging_authority(ROOT), forged.rules(), design_mechanics()
        self.request = table_advance.forge_request(sheet, {}, talent_rows, project_id=owner, mechanics=self.mechanics)
        self.cl, self.room = self.request["cl"], self.request["pb"]
        self.wheel_values = next((wheel_moves.form_values(level, self.room) for path, level in table_advance.path_levels(sheet).items()
                                  if path_keys.PATHS[path]["index"].get("wheels")), {})
        self.open = self.cl >= int(self.rules["access"]["minimum_cl"])
        self.places = 99 if gm else self.room if self.open else 0
        self.realm = printed.realm_for_cl(self.cl)
        self.limit = int(printed.realm_complexity_limit(self.rules, self.realm)["maximum_complexity"]) if self.open else 0
        self.most_aspects = printed.recommended_maximum_aspects(self.rules, self.realm) if self.open else 0
        self.aspects = {row["aspect_id"]: row["display_name"] for row in self.request["known_aspects"]}
        self.sources = {row["talent_id"]: row for row in self.request["known_talents"] if (self.mechanics.get(row["talent_id"]) or {}).get("effects")}
        self.forms = {row["form_id"]: row for row in self.rules["base_forms"] if row["starting_cp"] is not None}
        self.augments = {row["augment_id"]: row for row in self.rules["augments"] if row["augment_id"] in self.table["augments"]}
        self.drawbacks = {row["drawback_id"]: row for row in self.rules["drawbacks"] if row["drawback_id"] in self.table["drawbacks"]}
        self._sheet, self._done = sheet, {}

    @cached_property
    def bundle(self) -> dict[str, Any]:
        """The combat numbers and weapons used to assess a design."""
        return compile_character(self._sheet, actor_id=self.request["project_id"], only_owned=True)

    @property
    def numbers(self) -> dict[str, Any]:
        return self.bundle["actor_numbers"]

    @cached_property
    def easy_cp(self) -> int:
        """What a technique may cost before it asks for something in return."""
        return max(2, self._sheet["ability_scores_and_statistics"]["primary_resource"]["maximum"] // 8)

    @cached_property
    def near(self) -> dict[str, float]:
        """How near each Aspect is to this character: the first one above all."""
        first = self._sheet["aspects_and_talents"]["aspect_record_ids"]
        return {key: 1.6 if key == first[0] else 1.2 if key in first[:2] else 1.0 for key in self.aspects}

    @cached_property
    def weapon(self) -> dict[str, Any]:
        """The weapon in hand: its average damage and the modifier it is used with."""
        mods = self.numbers["ability_mods"]
        rows = [row["row"] for row in self.bundle["weapons"] if row["row"].get("damage")]
        if not rows:
            return {"name": "bare hands", "mod": mods["STR"], "damage": 1 + mods["STR"], "far": False}
        row = rows[0]
        far = "Ammunition" in (row.get("properties") or "")
        mod = max(mods["STR"], mods["DEX"]) if "Finesse" in (row.get("properties") or "") else mods["DEX" if far else "STR"]
        count, sides = map(int, re.match(r"(\d+)d(\d+)", row["damage"]).groups()) if re.match(r"\d+d\d+", row["damage"]) else (1, 1)
        return {"name": row["name"], "mod": mod, "damage": count * (sides + 1) / 2 + mod + int(row.get("refinement") or 0), "far": far}

    # ------------------------------------------------------------------ the rules of a design

    def cost(self, design: Design) -> dict[str, int]:
        """CP and Complexity as printed: the form, each further art, the Augments, less the Drawbacks."""
        cp, complexity = forged.price(self.rules, self.forms[design["form"]], design["primary"], design["secondaries"], [self.augments[key] for key in design["augments"]],
                                      [self.drawbacks[key] for key in design["drawbacks"]], self.mechanics)
        return {"full": cp["final"] + cp["drawback_reduction"], "cp": cp["final"], "saved": cp["drawback_reduction"], "complexity": complexity["final"]}

    def design_of(self, technique: dict[str, Any]) -> Design:
        """The design a finished technique was built from; one that was made without a job has the job it does."""
        design = {**{key: technique.get(key) or "" for key in ("name", "idea", "job", "picture", "technique_id")}, "primary": technique["primary_aspect_effect"]["talent_id"], "form": technique["base_form"]["form_id"],
                  "secondaries": [row["talent_id"] for row in technique["secondary_aspect_effects"]], "augments": [row["augment_id"] for row in technique["augments"]],
                  "drawbacks": [row["drawback_id"] for row in technique["drawbacks"]], "choices": technique.get("table_choices") or {}}
        return {**design, "job": design["job"] or self.job(design)}

    def job(self, design: Design) -> str:
        """The job it does: an answer waits for its moment, any other technique does what it is best at, first of all among the jobs of its form."""
        suits = self.table["forms"][design["form"]]["serves"]
        points = {job: self.serves(design, job) for job in self.table["jobs"] if job != "answer"}
        return "answer" if self.reacts(design) else max(points, key=lambda job: (points[job] > 0, job in suits, points[job]))

    def rough(self, design: Design) -> dict[str, Any]:
        """The design in the shape of a finished record, for the compiler."""
        return {
            "name": design["name"], "technique_id": "draft", "base_form": {"form_id": design["form"], "display_name": self.forms[design["form"]]["display_name"]},
            "primary_aspect_effect": {"talent_id": design["primary"]}, "secondary_aspect_effects": [{"talent_id": key} for key in design["secondaries"]],
            "augments": [{"augment_id": key} for key in design["augments"]], "drawbacks": [{"drawback_id": key} for key in design["drawbacks"]],
            "limits": [key for key in design["drawbacks"] if key.startswith("once")], "action_type": _action_type(design["form"], set(design["augments"])),
            "table_choices": design["choices"], "design_policy": "single_resolution_v1"}

    def compiled(self, design: Design) -> dict[str, Any] | None:
        key = (design["primary"], design["form"], *(tuple(design[kind]) for kind in LISTS), frozenset(design["choices"].items()))
        if key not in self._done:
            made = delivered_design(self.rough(design))
            self._done[key] = made and {**made, "effects": forged.reached(made["effects"], self.cl)}
        return self._done[key]

    def reacts(self, design: Design) -> bool:
        return design["form"] == "counter" or "reaction_activation" in design["augments"]

    def problem(self, design: Design) -> str:
        """Why the technique cannot be made like this, in plain words; empty when it can."""
        if {"bonus_action_activation", "reaction_activation"} <= set(design["augments"]) or design["form"] == "counter" and "bonus_action_activation" in design["augments"]:
            return "It can be quick or a reaction, not both."
        for key in design["augments"]:
            if not printed.realm_at_least(self.realm, self.augments[key]["minimum_realm"]):
                return f"Needs the {self.augments[key]['minimum_realm']} Realm."
        cost = self.cost(design)
        if cost["complexity"] > self.limit:
            return f"Too complex: {cost['complexity']} of {self.limit}."
        aspects = [self.sources[key]["aspect_id"] for key in (design["primary"], *design["secondaries"])]
        if len(set(aspects)) < len(aspects):
            return "One effect per Aspect."
        if len(aspects) > self.most_aspects:
            return f"At most {self.most_aspects} Aspects in one technique."
        if cost["saved"] > self.room or cost["saved"] < sum(int(self.drawbacks[key]["cp_reduction"]) for key in design["drawbacks"]):
            return "It already costs as little as it can."
        if {"once_per_short_rest", "once_per_long_rest"} <= set(design["drawbacks"]):
            return "Once per Long Rest already includes the Short Rest."
        for key in design["secondaries"]:
            pair = design["form"], design["primary"], key
            if pair not in self._done:
                self._done[pair] = forged.secondary_fit(*pair, self.mechanics, self.table)
            fits, why = self._done[pair]
            if not fits:
                return why
        mechanic = self.compiled(design)
        if mechanic is None:
            return "This effect answers a trigger of its own." if self.reacts(design) else "This form cannot carry that effect."
        if self.table["forms"][design["form"]]["delivery"] in ("attack", "area", "zone") and all(row.get("applies_to") == "self" for row in mechanic["effects"]):
            return "This form reaches others, and this effect only helps you."
        if design["form"] == "ward" and all(row["type"] == "temp_hp" and row.get("formula") == self.table["forms"]["ward"].get("temp_hp_formula", "pb") for row in mechanic["effects"]):
            return "This form has nothing of that effect to give."
        if any(row["type"] == "zone" and not row.get("triggers") for row in mechanic["effects"]):
            return "Ground or air that stays works on foes, and this effect does nothing to them."
        if any(row["type"] == "save" and not action_text._outcomes(row["on_fail"], {"numbers": self.numbers, "duration": {}, "area": {}}) for row in mechanic["effects"]):
            return "This form has nothing of that effect to give."
        if action_text.forged_untold(mechanic, self.numbers, design["choices"].get("trigger", "")):
            return "Part of that effect only works in its own art."
        return "This form cannot carry that effect with one roll." if design_issues(mechanic) else ""

    def idle(self, design: Design) -> bool:
        """A new piece can make an earlier one redundant. Each must change what the technique does."""
        said = self.text(design)
        for kind in LISTS:
            for key in design[kind]:
                if key not in WHEN:
                    without = {**design, kind: [each for each in design[kind] if each != key]}
                    if self.compiled(without) is not None and self.text(without) == said:
                        return True
        return False

    def refuses(self, design: Design) -> str:
        """Like ``problem``, and every piece has to do something."""
        return self.problem(design) or ("Adds nothing to this technique." if self.idle(design) else "")

    def why_not(self, design: Design) -> list[str]:
        """Why this character cannot have this finished design, in sentences."""
        if not self.open:
            return ["Techniques are forged from the Foundation Realm on."]
        if not {design["primary"], *design["secondaries"]} <= set(self.sources):
            return ["You no longer have the art it is made of."]
        return list(filter(None, [self.refuses(design)]))

    # ------------------------------------------------------------------ what it is worth in a fight

    @cached_property
    def swing(self) -> float:
        """The damage of one good action at this level: the measure everything that is not damage is held against."""
        return 5 + self.cl + max(self.numbers["key_mod"], self.weapon["mod"])

    def worth(self, design: Design) -> dict[str, float]:
        """{"damage", "control", "help"} of one use, in hit points, with this character's numbers."""
        mechanic = self.compiled(design)
        key = f"worth {id(mechanic)}"
        if key not in self._done:
            quick = 1.2 if "bonus_action_activation" in design["augments"] else 1.0
            self._done[key] = {part: points * quick for part, points in self.measure(mechanic["effects"], mechanic.get("area"), bool(mechanic.get("weapon_delivery"))).items()}
        return self._done[key]

    def measure(self, rows: list[dict[str, Any]], area: dict[str, Any] | None = None, weapon: bool = False) -> dict[str, float]:
        """What these effects do on average. Holding somebody twice holds him no better: each kind of control counts once, a second kind half."""
        sums, control = Counter(), Counter()
        self._add(sums, control, rows, 1.0, crowd(area), weapon)
        if any(row.get("type") == "ignore_resistance" for row in forged._walk(rows)):
            sums["damage"] *= 1.12
        sums["control"] += sum(points / 2 ** at for at, points in enumerate(sorted(control.values(), reverse=True)))
        for trigger in (trigger for row in rows if row.get("type") == "zone" for trigger in row.get("triggers") or []):
            sums.update({part: 0.6 * points for part, points in self.measure(trigger["effects"], area, weapon).items()})  # what stays works again, on some of them
        return {part: sums[part] for part in ("damage", "control", "help")}

    def _add(self, sums: Counter[str], control: Counter[str], rows: Iterable[dict[str, Any]], odds: float, foes: float, weapon: bool) -> None:
        point = self.swing / rider_value.FAMILY_CAPS["condition_or_mode"]
        for row in rows or []:
            kind, mine = row.get("type"), row.get("applies_to") in ("self", "ally", "allies_in_area") or classify_effect(row) is False
            if kind in DAMAGE:
                amount = odds * self.amount(row)
                sums["help" if mine else "damage"] += -amount if mine else amount * foes
            elif kind == "attack":
                hit = min(0.95, HIT + 0.05 * (self.weapon["mod"] - self.numbers["key_mod"])) if weapon else HIT
                sums["damage"] += odds * hit * self.weapon["damage"] * weapon
                self._add(sums, control, row.get("on_hit"), odds * hit, foes, weapon)
                self._add(sums, control, row.get("on_miss"), odds * (1 - hit), foes, weapon)
            elif kind == "save":
                self._add(sums, control, row.get("on_fail"), odds * FAIL, foes, weapon)
                if any(each.get("type") == "half_damage" for each in row.get("on_success") or []):
                    sums["damage"] += odds * (1 - FAIL) * foes * sum(self.amount(each) for each in row["on_fail"] if each.get("type") in DAMAGE) / 2
            elif kind in ("zone", "ignore_resistance"):
                continue  # reckoned in measure()
            elif kind == "extra_targets":
                extra = self.measure(row.get("effects") or [], None, weapon)
                sums.update({part: 0.9 * odds * points for part, points in extra.items()})
            elif kind == "if_missed_by":
                self._add(sums, control, row.get("effects"), odds / 2, foes, weapon)
            elif kind == "move_to_aim":
                sums["help"] += 0.3 * self.swing
            elif kind in ("temp_hp", "healing"):
                sums["help"] += odds * self.amount(row) * (foes if row.get("applies_to") == "allies_in_area" else 1)
            elif mine:
                often = sum(COMMON.get(str(each).lower(), 0.1) for each in row["damage_types"]) if kind == "resistance" and row.get("damage_types") else 1
                brief = 0.3 if re.search(r"end_of_(current_)?turn", str(row.get("duration"))) else 1  # gone before anybody else moves
                sums["help"] += min(1, often) * brief * odds * point * (rider_value.estimate_rider_utility({"effects": [row], "numbers": self.numbers}, target_kind="SELF", lasting=False)
                                                or 3 * (kind in ("movement", "resistance", "ac_bonus"))) * row.get("turns", 1) ** 0.7
            elif row.get("effects"):
                self._add(sums, control, row["effects"], odds / 2, foes, weapon)
            else:
                points = rider_value.estimate_rider_utility({"effects": [row], "numbers": self.numbers}, target_kind="HOSTILE_ENTITY", lasting=False)
                points *= odds * foes * point * row.get("turns", 1) ** 0.7 * (1.4 if row.get("repeat_save") else 1)
                name = deed(row)
                key = self.table["same_deed"].get(name, name)
                control[key] = max(control[key], points)

    def amount(self, row: dict[str, Any]) -> float:
        """The average of a printed amount with this character's numbers; 0 when only the fight can tell."""
        dice = dice_for_cl(row.get("dice_by_cl"), self.cl) or row.get("dice") or {}
        count = self.numbers["pb"] if dice.get("count") is None else dice["count"]
        count = self.wheel_values.get(count, count)
        printed = (static_formula(each, self.numbers)[0] or 0 for each in (row.get("formula"), dice.get("bonus_formula")))
        return (count * (dice["sides"] + 1) / 2 if "sides" in dice else 0) + int(dice.get("bonus") or 0) + int(row.get("flat") or 0) + sum(printed)

    COUNTS = {  # how much of each part the job asks for
        "close": {"damage": 1, "control": 1, "help": 0.3}, "finish": {"damage": 1, "control": 0.4, "help": 0.3}, "sweep": {"damage": 1, "control": 0.7, "help": 0.2},
        "hold": {"damage": 0.3, "control": 1.5, "help": 0}, "shelter": {"help": 1.8}, "answer": {"damage": 1, "control": 1, "help": 1.5}}
    MUST = {"close": ("damage",), "finish": ("damage",), "sweep": ("damage",), "hold": ("control",), "shelter": ("help",), "answer": ()}

    def serves(self, design: Design, job: str) -> float:
        """How well the technique does this job; 0 when it does not."""
        if design["primary"] not in self.sources or not self.compiled(design):
            return 0.0  # its art was given up, or the pieces do nothing together any more
        parts = self.worth(design)
        if any(parts[part] <= 0 for part in self.MUST[job]):
            return 0.0
        total = sum(parts[part] * share for part, share in self.COUNTS[job].items())
        if job == "close" and (self.weapon["far"] or self.weapon["mod"] < self.numbers["key_mod"] - 1):
            total *= 0.5  # who fights from afar seldom wants to stand among them
        return max(0.0, total) * self.near.get(self.sources[design["primary"]]["aspect_id"], 1.0)

    # ------------------------------------------------------------------ making good ones

    @cached_property
    def natures(self) -> dict[str, dict[str, float]]:
        """What each art of this character is worth as it is printed."""
        return {key: self.measure(forged._printed(self.mechanics[key]), self.mechanics[key].get("area")) for key in self.sources}

    @cached_property
    def leaning(self) -> dict[str, float]:
        """How much this character's own arts and weapon ask for a technique of each job."""
        lean = Counter()
        for key, parts in self.natures.items():
            mechanic, near = self.mechanics[key], self.near.get(self.sources[key]["aspect_id"], 1.0)
            if (mechanic.get("activation") or {}).get("economy") == "reaction":
                lean["answer"] += near
            elif parts["help"] > parts["damage"] + parts["control"]:
                lean["shelter"] += near
            elif parts["control"] > parts["damage"]:
                lean["hold"] += near
            elif parts["damage"]:
                lean["sweep" if mechanic.get("area") else "finish"] += near
        total, near = sum(lean.values()), not self.weapon["far"] and self.weapon["mod"] >= self.numbers["key_mod"] - 1
        lean["close"] += total * (0.3 if near else 0.1)  # who carries a blade wants to get there
        lean["finish"] += total * 0.15
        lean["answer"] += total * 0.1
        return dict(lean)

    def asks(self, key: str, job: str) -> float:
        """How much of what this art does by itself is what the job is about."""
        points = sum(self.natures[key][part] * share for part, share in self.COUNTS[job].items())
        return max(0.0, points) * self.near.get(self.sources[key]["aspect_id"], 1.0)

    def like(self, design: Design, deed: str) -> float:
        """How much an effect of this kind belongs to the technique's own Aspects."""
        aspects = [self.sources[key]["aspect_id"] for key in (design["primary"], *design["secondaries"])]
        return max(deeds(key)[deed] / (1 + at) for at, key in enumerate(aspects))

    def with_piece(self, design: Design, kind: str, key: str) -> tuple[Design, float] | None:
        """The design with one more piece and how well that piece suits its Aspects; None when it does not belong.
        A piece belongs when it does something the technique does not do yet, or makes stronger what it does."""
        grown, suits = {**design, kind: [*design[kind], key], "choices": dict(design["choices"])}, 1.0
        rule, has = self.table["augments"].get(key, {}) if kind == "augments" else {}, kinds(self.compiled(design)["effects"])
        same = self.table["same_deed"]
        if kind == "secondaries":
            if self.brings[key] & has - {"damage"}:
                return None
            suits = self.near.get(self.sources[key]["aspect_id"], 1.0)
        elif rule.get("like"):
            suits = 4 * self.like(design, rule["like"]) if rule["like"] not in has else 0
        elif rule.get("choices"):
            fresh = [deed for deed in rule["choices"] if same.get(deed, deed) not in has]
            best = max(fresh, key=lambda deed: self.like(design, deed), default=None)
            suits, grown["choices"][key] = 4 * self.like(design, best) if best else 0, best
        return (grown, suits) if suits > 0 and self.keeps(grown) else None

    def keeps(self, design: Design) -> bool:
        """A Strike stays a blow of the weapon: what would turn it into a saving throw belongs to another form."""
        return design["form"] != "strike" or any(row["type"] == "attack" for row in (self.compiled(design) or {"effects": []})["effects"])

    @cached_property
    def brings(self) -> dict[str, set[str]]:
        """What each art gives a technique that a player can be told about."""
        typed = {"numbers": self.numbers, "duration": {}, "area": {}, "forged_from": True}
        carried = {key: forged.payload(self.mechanics[key]) for key in self.sources}
        return {key: {deed for row in forged._walk([*each["effects"], *each["own"]]) if row.get("type") not in WRAPS and action_text._outcome(row, typed) for deed in kinds([row])}
                for key, each in carried.items() if not each.get("rejected") and self.gives[key]}

    @cached_property
    def gives(self) -> dict[str, str]:
        """What each art gives a technique, in one sentence."""
        typed, said = {"numbers": self.numbers, "duration": {}, "area": {}, "forged_from": True}, {}
        for key in self.sources:
            carried = forged.payload(self.mechanics[key])
            words = [*action_text._outcomes(carried["effects"], typed), *action_text._outcomes(carried["own"], typed, who="you")]
            text = action_text._join(words)
            said[key] = text and text[0].upper() + text[1:] + "."
        return said

    @cached_property
    def fitting(self) -> set[str]:
        """The arts at least one form can carry."""
        def carries(key: str, form: str) -> bool:
            design = {**FIRST, "primary": key, "form": form}
            return not self.problem({**design, "choices": {"trigger": self.trigger(form)}} if self.reacts(design) else design)

        return {key for key in self.sources if self.brings.get(key) and any(carries(key, form) for form in self.forms)}

    def grown(self, design: Design, random: chance.Random, apart: Iterable[Design] = ()) -> Design:
        """The design with the pieces that make it better at its job, up to the Realm's Complexity limit."""
        job, table = design["job"], self.table["augments"]
        heavy = {key for other in apart for key in other["augments"] if int(self.augments[key]["complexity"]) > 1}  # what another technique already turns on
        used = arts_of(apart)
        others = [key for key in self.brings if key not in used and self.asks(key, job)]
        others, most = random.sample(others, min(8, len(others))), 1 if self.limit < 8 else 2  # one idea bears one further Aspect, a great one two
        while (complexity := self.cost(design)["complexity"]) < self.limit:
            now, better = self.serves(design, job), []
            pieces = [("augments", key) for key in self.augments if job in table[key]["serves"] and key not in design["augments"] and key not in heavy]
            pieces += [("secondaries", key) for key in others if len(design["secondaries"]) < most]
            for kind, key in pieces:
                made = self.with_piece(design, kind, key)
                if made and not self.problem(made[0]):
                    gain = (self.serves(made[0], job) - now) * min(2.0, 0.5 + made[1]) / (self.cost(made[0])["complexity"] - complexity)
                    if gain > 0.03 * now:
                        better.append((gain, made[0]))
            better.sort(key=lambda row: -row[0])
            best = list(islice((row for row in better if not self.idle(row[1])), 4))
            if not best:
                break
            design = random.choices([row[1] for row in best], [row[0] for row in best])[0]
        return self.eased(design)

    def eased(self, design: Design) -> Design:
        """A technique that asks much of the pool takes one Drawback that belongs to it."""
        if self.cost(design)["cp"] <= self.easy_cp:
            return design
        fitting = {"self_damage": 4 * self.like(design, "self_damage"), "backlash": 0.5, "once_per_short_rest": 0.3}
        for key in sorted(fitting, key=fitting.get, reverse=True):
            made = {**design, "drawbacks": [key]}
            if fitting[key] and not self.refuses(made):
                return made
        return design

    def starts(self, job: str, random: chance.Random, apart: Iterable[Design] = (), look: int = 4) -> list[Design]:
        """``look`` arts that have it in them to do this job, each on a fresh art, preferring a form not already used."""
        arts, taken = arts_of(apart), {each["form"] for each in apart}
        forms = [key for key in self.forms if job in self.table["forms"][key]["serves"]]
        worth = {key: self.asks(key, job) for key, brings in self.brings.items() if brings and key not in arts}
        order = sorted((key for key in worth if worth[key]), key=lambda key: random.random() ** (1 / worth[key]), reverse=True)  # the better, the sooner
        found = []
        for primary in order:
            made = []
            for form in forms:
                design = {**FIRST, "job": job, "primary": primary, "form": form, "augments": ["reaction_activation"] if job == "answer" and form != "counter" else []}
                if job == "answer":
                    design["choices"] = {"trigger": self.trigger(form)}
                if not self.problem(design) and self.keeps(design) and (points := self.serves(design, job)):
                    made.append((points * random.uniform(0.6, 1.4), design))
            if made:
                found.append(max(made, key=lambda row: (row[1]["form"] not in taken, row[0]))[1])
            if len(found) == look:
                break
        return found

    def trigger(self, form: str) -> str:
        """The first printed trigger that suits the form: a shield comes when somebody is hit, a blow when somebody misses."""
        kinds = {"ward": "ally_hit", "strike": "missed", "projection": "hit"}
        return next(key for key, reading in self.table["triggers"].items() if reading[0]["kind"] == kinds.get(form, "hit"))

    def best(self, job: str, random: chance.Random, *, apart: Iterable[Design] = (), count: int = 1, look: int = 4, least: float = 0.25) -> list[Design]:
        """The best finished designs for one job, each on an art of its own and for each CP worth ``least`` of a good action."""
        apart = list(apart)
        made = [self.grown(design, random, apart) for design in self.starts(job, random, apart, max(look, count))]
        made = [design for design in made if sum(self.worth(design).values()) >= least * self.swing * self.cost(design)["cp"]]
        full = {id(design): self.cost(design)["complexity"] / self.limit for design in made}
        return [self.named(design, apart) for design in sorted(made, key=lambda design: -self.serves(design, job) * full[id(design)])[:count]]

    def compose(self, count: int, random: chance.Random, have: Iterable[Design] = ()) -> list[Design]:
        """``count`` techniques in all, each with a job and an art of its own."""
        have = list(have)
        return [*have, *self.sketches(count - len(have), random, have)]

    def sketches(self, count: int, random: chance.Random, have: Iterable[Design] = ()) -> list[Design]:
        """Good designs for ``count`` jobs that this character's arts ask for, striking and other jobs by turns, all on arts of their own."""
        have, found = list(have), []
        count = min(count, self.room - len(have))
        for least in (0.25, 0.15, 0):  # what is hardly worth its CP only where nothing better can be made
            jobs = {job: lean for job, lean in self.leaning.items() if job not in {design["job"] for design in [*have, *found]}}
            while jobs and len(found) < count:
                strikes = Counter(self.strikes(design["job"]) for design in [*have, *found])
                turn = [job for job in jobs if strikes[self.strikes(job)] <= strikes[not self.strikes(job)]] or [*jobs]
                job = random.choices(turn, [jobs[job] for job in turn])[0]
                del jobs[job]
                found += self.best(job, random, apart=[*have, *found], least=least)
        return found

    def strikes(self, job: str) -> bool:
        return "damage" in self.MUST[job]

    def choices(self, count: int, random: chance.Random, have: Iterable[Design] = (), each: int = 3) -> list[list[Design]]:
        """For each of ``count`` techniques up to ``each`` good designs to choose from. What one offers, no other does."""
        have, rows = list(have), [[design] for design in self.sketches(count, random, have)]
        for row in rows:
            others = [*have, *(design for other in rows if other is not row for design in other)]
            taken, own = {design["job"] for design in others}, row[0]["job"]
            near = [job for job in self.leaning if job not in (*taken, own) and (not others or self.strikes(job) == self.strikes(own))]
            for job in [*sorted(near, key=lambda job: random.random() ** (1 / self.leaning[job]), reverse=True), own]:
                made = self.best(job, random, apart=others, count=each)
                row += [design for design in made if not any(design["primary"] == other["primary"] for other in row)][:each - len(row) if job == own else 1]
                row[each:] = []
        return rows

    def turns(self, design: Design, random: chance.Random, apart: Iterable[Design] = (), taken: Iterable[str] = (), count: int = 3) -> dict[str, Design]:
        """The same technique with one thing in it turned into another that does as much for its job, by what changes. ``taken``: what other techniques of this person turn to."""
        ways, same = [], self.table["same_deed"]
        for key in (key for key in design["augments"] if key not in WHEN):
            now, rest = design["choices"].get(key), {**design, "augments": [each for each in design["augments"] if each != key]}
            has = kinds((self.compiled(rest) or {"effects": []})["effects"])
            ways += [(f"{word} instead of {now}".replace("_", " "), {**design, "choices": {**design["choices"], key: word}})
                     for word in self.table["augments"][key].get("choices", ()) if word != now and same.get(word, word) not in has]
            ways += [(f"{self.augments[other]['display_name'].lower()} instead of {self.augments[key]['display_name'].lower()}", grown[0])
                     for other, rule in self.table["augments"].items() if other not in (*WHEN, *design["augments"]) and design["job"] in rule["serves"]
                     and self.compiled(rest) and (grown := self.with_piece(rest, "augments", other))]
        now, rest = design["secondaries"][-1:], {**design, "secondaries": design["secondaries"][:-1]}
        others = [key for key in self.brings if key not in arts_of([design, *apart])]
        others = random.sample(others, min(8, len(others)))
        ways += [(f"{self.sources[key]['display_name']} " + (f"instead of {self.sources[now[0]]['display_name']}" if now else "in it as well"), grown[0])
                 for key in others if self.compiled(rest) and (grown := self.with_piece(rest, "secondaries", key))]
        found = {}
        for said, made in random.sample(ways, len(ways)):
            if len(found) < count and said.split(" instead of ")[0] not in taken and not self.refuses(made) and self.keeps(made) and self.serves(made, design["job"]) > 0.8 * self.serves(design, design["job"]):
                found[said] = made
        return found

    def change(self, design: Design, said: str, made: Design) -> str:
        """One of the ``turns`` with what it brings."""
        new = [self.gives[key] for key in made["secondaries"] if key not in design["secondaries"]] + [self.table["augments"][key]["line"] for key in made["augments"] if key not in design["augments"]]
        return " ".join([f"{said}{': ' * bool(new)}", *new]).replace("  ", " ")

    # ------------------------------------------------------------------ saying it

    def seen(self, design: Design, key: str) -> str:
        """What an Augment or a Drawback adds to the picture."""
        row = self.table["augments"].get(key) or self.table["drawbacks"][key]
        return dict(zip(row["choices"], row["seen"]))[design["choices"].get(key, row["default"])] if key in HINDRANCES else row["seen"]

    def named(self, design: Design, apart: Iterable[Design] = ()) -> Design:
        """Name, idea and picture said from the pieces, where nobody wrote better ones."""
        art, form = self.sources[design["primary"]]["display_name"], self.table["forms"][design["form"]]
        heavy = sorted((key for key in design["augments"] if key != "reaction_activation"), key=lambda key: -int(self.augments[key]["complexity"]))
        turns = [*(self.table["augments"][key]["turn"] for key in heavy), form["turn"]]
        turn = next((turn for turn in turns if not any(turn in other["name"] for other in apart)), form["turn"])
        made = " laced with ".join(filter(None, [art, " and ".join(self.sources[key]["display_name"] for key in design["secondaries"])]))
        picture = " ".join([form["seen"].format(art=made), *(self.seen(design, key) for key in (*design["augments"], *design["drawbacks"]))])
        return {**design, "name": design["name"] or f"{art}, {turn}", "picture": design["picture"] or picture, "idea": design["idea"] or f"{made}, {form['how']}, {self.table['jobs'][design['job']]['aim']}."}

    # ------------------------------------------------------------------ the builder

    def answer(self, design: Design | None, *, job: str = "", have: Iterable[Design] = ()) -> dict[str, Any]:
        """What the builder shows: some good techniques to begin with, or one design and everything that may be changed about it."""
        have = list(have)
        head = {"places": self.places, "jobs": [{"id": key, **row} for key, row in self.table["jobs"].items()]}
        if design is not None:
            design = self.fitted(design)
            return {**head, "design": self.shown(design, have), "groups": self.groups(design)}
        used, found = {each["job"] for each in have}, []
        for each in [job] if job else sorted([key for key in self.leaning if key not in used] or self.leaning, key=self.leaning.get, reverse=True):
            found += self.best(each, chance, apart=[*have, *found], count=4 if job else 1, least=0 if job else 0.25)
        offers: list[dict[str, Any]] = []
        for each in found:  # no two named alike
            offers.append(self.shown({**each, "name": "", "idea": "", "picture": ""}, [*have, *offers]))
        return {**head, "suggestions": offers}

    def fitted(self, design: Design) -> Design:
        """The design after a change: every piece that still does something in it stays, the others go."""
        made = {**FIRST, **design, "secondaries": [], "augments": [], "drawbacks": [], "choices": {key: word for key, word in design["choices"].items() if key == "trigger"}}
        if self.reacts(made):
            made["choices"].setdefault("trigger", self.trigger(made["form"]))
        if self.problem(made):
            ways = [{**made, "form": key} for key in self.forms]
            made = max((way for way in ways if not self.problem(way)), key=lambda way: (self.serves(way, made["job"]), self.serves(way, "finish")), default=made)
        for kind in LISTS:
            for key in design[kind]:
                choice = design["choices"].get(key) or self.table["augments"].get(key, {}).get("default")
                grown = {**made, kind: [*made[kind], key], "choices": {**made["choices"], **({key: choice} if choice else {})}}
                if not self.refuses(grown):
                    made = grown
        if self.reacts(made):
            made["choices"].setdefault("trigger", self.trigger(made["form"]))
        else:
            made["choices"].pop("trigger", None)
        if self.compiled(made) and (self.reacts(made) != (made["job"] == "answer") or not self.serves(made, made["job"])):
            made["job"] = self.job(made)
        return made

    def shown(self, design: Design, have: Iterable[Design] = ()) -> dict[str, Any]:
        """The design as a player reads it: what it does, what it costs, what it is made of, and why it does not work where it does not."""
        if not {design["primary"], *design["secondaries"]} <= set(self.sources):
            return {**design, "own": {key: design[key] for key in ("name", "idea", "picture")}, "why_not": self.why_not(design), "lines": [], "use": "Technique", "cost": "", "made_of": []}
        cost = self.cost(design)
        own = self.named({**design, "name": "", "idea": "", "picture": ""}, [each for each in have if each["name"] != design["name"]])
        return {**design, **{key: design[key].strip() or own[key] for key in ("name", "idea", "picture")}, "own": {key: own[key] for key in ("name", "idea", "picture")}, "why_not": self.why_not(design),
                "lines": self.text(design) if self.compiled(design) else [], "use": self.rough(design)["action_type"].title(), "cost": f"{cost['cp']} CP, Complexity {cost['complexity']} of {self.limit}",
                "made_of": self.made_of(design)}

    def made_of(self, design: Design) -> list[str]:
        """The names of its pieces."""
        rows = [self.forms[design["form"]], *(self.augments[key] for key in design["augments"]), *(self.drawbacks[key] for key in design["drawbacks"])]
        return [self.sources[key]["display_name"] for key in (design["primary"], *design["secondaries"])] + [row["display_name"] for row in rows]

    def groups(self, design: Design) -> list[dict[str, Any]]:
        """Every piece this technique could be made of, what it costs, and why it does not fit where it does not."""
        def row(key: str, name: str, line: str, chosen: bool, why: str = "", **more: Any) -> dict[str, Any]:
            return {"id": key, "name": name, "line": line, "chosen": chosen, "why_not": "" if chosen else why, **more}

        def arts(why: Any, chosen: Any, more: Any = lambda key: {}) -> list[dict[str, Any]]:
            rows = [row(key, each["display_name"], does(printed_rules()[key]), key in chosen, why(key), gives=self.gives[key], group=self.aspects[each["aspect_id"]], **more(key))
                    for key, each in self.sources.items() if self.brings.get(key)]
            near = {self.aspects[key]: weight for key, weight in self.near.items()}
            return sorted(rows, key=lambda each: (-near[each["group"]], each["group"], each["name"]))

        def listed(kind: str, key: str) -> str:
            return "" if key in design[kind] else self.refuses({**design, kind: [*design[kind], key]})

        bare = {**design, "secondaries": [], "augments": [], "drawbacks": []}
        price = lambda each: f"{each['cp']} CP, {each['complexity']} Complexity"
        own = lambda key: forged.own_cp(self.mechanics[key])
        rows = {
            "primary": arts(lambda key: "" if key in self.fitting else "No form can carry what it does.", [design["primary"]], lambda key: {"price": f"{own(key)} CP on its own"}),
            "form": [row(key, each["display_name"], self.table["forms"][key]["line"], key == design["form"], self.problem({**bare, "form": key}),
                         price=price({"cp": max(each["starting_cp"], own(design["primary"])), "complexity": each["complexity"]})) for key, each in self.forms.items()],
            "augments": [row(key, each["display_name"], self.table["augments"][key]["line"], key in design["augments"], listed("augments", key), price=price(each),
                             **({"choices": [{"id": word, "name": word.replace("_", " ").capitalize()} for word in self.table["augments"][key]["choices"]],
                                 "choice": design["choices"].get(key)} if key in HINDRANCES else {})) for key, each in self.augments.items()],
            "secondaries": [each for each in arts(lambda key: listed("secondaries", key), design["secondaries"], lambda key: {"price": price({"cp": forged.second_cp(design["form"], self.mechanics[key]), "complexity": 1})}) if each["group"] != self.aspects[self.sources[design["primary"]]["aspect_id"]]],
            "drawbacks": [row(key, each["display_name"], self.table["drawbacks"][key]["line"], key in design["drawbacks"], listed("drawbacks", key), price=f"saves {each['cp_reduction']} CP")
                          for key, each in self.drawbacks.items()]}
        only = all(each["why_not"] for each in rows["form"] if not each["chosen"]) and f"{self.sources[design['primary']]['display_name']} can only be used like this. Choose another art for another form."
        about = {"form": ("How it is used", only or "", True), "primary": ("The art it is made of", "", True), "augments": ("What makes it stronger", "", False),
                 "secondaries": ("An art of another Aspect in it", "Everything it does joins in, its damage too.", False), "drawbacks": ("What it asks in return", "Makes it cheaper, never simpler.", False)}
        found = [{"key": key, "title": title, "hint": hint, "one": one, "rows": rows[key]} for key, (title, hint, one) in about.items()]
        if self.reacts(design):
            found.insert(1, {"key": "choices.trigger", "title": "What sets it off", "hint": "", "one": True,
                             "rows": [row(key, key, "", key == design["choices"]["trigger"]) for key in self.table["triggers"]]})
        return found

    def text(self, design: Design) -> list[str]:
        """What it does, line by line, in the words of the fight button."""
        return action_text.forged_told(self.rough(design), self.compiled(design), self.numbers)

    def built(self, design: Design, known: int = 0) -> dict[str, Any]:
        """The finished record, from the same constructor as every other Forged Technique."""
        concept = {"name": design["name"], "intent": None, "base_form": design["form"], "primary_talent_id": design["primary"],
                   "secondary_talent_ids": design["secondaries"], "augment_ids": design["augments"], "drawback_ids": design["drawbacks"], "table_choices": design["choices"]}
        technique = construct_forged_technique(self.rules, {**self.request, "seed": f"table:{self.request['project_id']}:{design['name']}", "known_forged_technique_count": known, "concept": concept},
                                               generator_version=3)
        return {**technique, **{key: design[key] for key in ("idea", "job", "picture")}}
