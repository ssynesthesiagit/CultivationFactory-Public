"""What a player can choose from, in player words. The same for every character, so worked out once per process."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from functools import cached_property, lru_cache
from itertools import permutations
from typing import Any

import path_keys
from app.core import FoundryError
from character_creation.constructed_arts.forged_technique import _action_type, validate_forged_design
from character_creation.constructed_arts.forging_authority import load_forging_authority
from character_creation.starting_proficiency_authority import build_starting_proficiency_choice_contract
from combat.factory_compiler import TYPED_AUTHORITY
from combat import summons, table_growth
from combat.table_advance import base_abilities
from combat.table_foundation import fm
from combat.table_levelup import ROOT
from factory_authoring import path_access, treasure_armor, treasure_catalog, treasure_weapons
from factory_authoring.record_display import record_display
from factory_authoring.starting_kits import mundane_goods, path_kit_summary
from non_aspect_authority.service import COMPACT_TO_CANONICAL
from rule_files import rule_json
from stage2.insight_authority import compile_insight_stage2_authority

from .rows import ABILITIES

POWERS = [
    {"id": "supporting", "name": "Supporting character", "line": "Learns one or two extra arts at each level."},
    {"id": "heroic", "name": "Hero", "line": "Learns two extra arts at each level."},
    {"id": "rival/boss", "name": "Rival or boss", "line": "Learns three extra arts at each level."},
]

SCORE_RISES = [{"id": f"{key}:{plus}", "name": f"{path_keys.ABILITY_NAMES[key]} +{plus}"} for plus in (2, 1) for key in ABILITIES]

# Arts of one of these kinds take turns: one Darkness art per Darkness, one Exertion on a blow, one Meld on a creature.
KINDS = re.compile(r"^#+ (?:.*\W)?(Darkness|Meld|Dreamscape|Fragrance|Ashfall|Conflagration|Response|Counter|Manhandle|Blitz|Snipe|Exertion|Motion)"
                   r"(?: Talents\b.*|\)\*.*|[^\w)][^)\n]*\)\*.*)?$", re.M)

# What an art is for: the first kind whose effects it has.
PURPOSES = (
    ("Heal", {"healing", "stabilize", "soul_return", "heal_to_half"}),
    ("Attack", {"attack", "damage", "extra_damage", "granted_weapon_attack", "damage_modifier", "periodic_damage_state"}),
    ("Protect", {"ac_bonus", "resistance", "temp_hp", "negate_attack", "immunity", "hold_at_1hp", "damage_reduction", "remove_condition", "redirect_miss"}),
    ("Move", {"teleport", "movement", "speed", "general_flight", "flight", "creature_passage", "reaction_move", "ignore_difficult"}),
    ("Control", {"condition", "forced_movement", "directed_forced_movement", "reaction_denied", "disadvantage", "contest_against", "stop_movement"}),
    ("Sense", {"gain_sense", "search"}),
)
SENSE = re.compile(r"\b(sense|see|hear|detect|perceive|read)\b", re.I)
CRAFT = re.compile(r"\b(craft|brew|forge|repair|refine|pill|recipe|workshop)\b", re.I)


def plain_text(text: str) -> str:
    """A printed text without its markup."""
    text = re.sub(r"^#+ .*$", "", text or "", flags=re.M)
    text = re.sub(r"^\s*[-•]\s*(?:\*\*[^*]+:\*\*\s*)?", "", text.strip())
    return re.sub(r"\s+", " ", re.sub(r"[*`_#]|\s*---\s*$", "", text)).strip()


PATH_LINES = {
    "Body Refining": "Your body is the weapon. The most hit points, and you strike up close with fists or arms.",
    "Qi Cultivation": "You shape Qi into techniques: strikes from afar, areas, control of the field.",
    "Spirit Awakening": "You speak with what others cannot see: companions, blessings, curses and healing.",
}


def line(text: str, limit: int = 170) -> str:
    """The first sentence of a printed text."""
    text = plain_text(text)
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    return first if len(first) <= limit else first[:limit].rsplit(" ", 1)[0] + "…"


def weapon_line(row: dict[str, Any]) -> str:
    return f"{row['damage']}. {row['properties'] or 'No properties'}." if row.get("damage") else ""


def kit_label(menu: dict[str, Any], before: list[str]) -> str:
    """What a choice of a printed kit is about, where the page itself does not say."""
    kinds, names = {row.get("category") for row in menu["items"]}, {name.split(" (")[0] for name in menu["options"]}
    if "weapon" in kinds:
        return ("A second weapon" if any("weapon" in label for label in before) else "A weapon") + (" or a shield" if "shield" in kinds else "")
    return names.pop() if len(names) == 1 else "Choose one"


def insight_text(record: dict[str, Any]) -> str:
    """The printed text; the short Insights of an Aspect's page are one list line there."""
    text = record["raw_source_record"].get("full_rules_text")
    if text:
        return text
    source = record["source_reference"]
    row = (ROOT / source["path"]).read_text(encoding="utf-8").splitlines()[source["line"] - 1]
    return row.partition(":* ")[2]


def insight_line(record: dict[str, Any]) -> str:
    """The first sentence that says what an Insight does, past its prerequisite and score rise."""
    parts = [part for part in insight_text(record).split("\n\n")
             if not re.match(r"\*\*(Prerequisite|Ability Bonus|Ability Increase|Source CL|Repeatable)\b", part)]
    return line(" ".join(parts))


@lru_cache(maxsize=1)
def core_loops() -> dict[str, str]:
    """What one does with each Aspect, by its printed name."""
    found = {}
    for page in sorted((ROOT / "authority/bible/02_aspects_of_the_dao").glob("*.md")):
        text = page.read_text(encoding="utf-8")
        loop = re.search(r"\*\*Core Loop\*\* \| (.+?) \|$", text, re.M)
        if loop:
            found[re.match(r"# ([^*(\n]+)", text)[1].strip()] = plain_text(loop[1]) + "."
    return found


def _effect_types(value: Any, found: set[str]) -> set[str]:
    if isinstance(value, dict):
        if isinstance(value.get("type"), str):
            found.add(value["type"])
        for item in value.values():
            _effect_types(item, found)
    elif isinstance(value, list):
        for item in value:
            _effect_types(item, found)
    return found


def does_line(text: str) -> str:
    """The first sentence of what an art does, past its printed requirement, action, cost and range."""
    says = [row for row in text.split("\n") if row.strip() and not re.match(r"\s*(\*\*[^*]*\*\*[^|]*\|.*|\*\*(Prerequisite|Requires|Cost|Range|Duration|Trigger|Action|Bonus Action|Reaction)\b.*|#.*)$", row)]
    return line("\n".join(says)) or line(text)


@lru_cache(maxsize=1)
def allies() -> set[str]:
    """Every ability that brings a creature onto the board, with the printed entry it is part of."""
    sources = summons.rules()["sources"]
    found = {source.get("ability") or key for key, source in sources.items()} | {"BEASTMASTERY_BASE_TAMER_PACKAGE", "BEASTMASTERY_BASE_RIDER_PACKAGE"}
    return found | {key.partition("#")[0] for key in found}


def purpose(record_id: str, text: str) -> str:
    mechanics = rule_json(TYPED_AUTHORITY)["mechanics"]
    row = mechanics.get(record_id) or {}
    if record_id in allies():
        return "Summon"
    found: set[str] = set()
    for part in (row, *(mechanics[key] for key in row.get("split_into") or [])):
        _effect_types([part.get(key) for key in ("effects", "options", "while_active", "answers")], found)
    for name, types in PURPOSES:
        if found & types:
            return name
    return "Craft" if CRAFT.search(text) else "Sense" if SENSE.search(text) else "Boost"


def plain(value: str) -> str:
    """"SECT_TEACHER_LINEAGE" as "Sect teacher lineage"."""
    return value.replace("_", " ").capitalize()


class Menus:
    def __init__(self, rules: Any) -> None:
        self.rules = rules
        authority, records = rules.authority, rules.records
        by_type: dict[str, list[dict[str, Any]]] = {}
        for record in records.values():
            by_type.setdefault(record["content_type"], []).append(record)

        def options(kind: str) -> list[dict[str, Any]]:
            rows = [{"id": row["record_id"], "name": row["display_name"], "line": line(row.get("summary") or "")} for row in by_type[kind]]
            return sorted(rows, key=lambda row: row["name"])

        self.paths = [{"id": key, "name": row["display_name"], "line": PATH_LINES[row["display_name"]]} for key, row in authority.path_profiles.items()]
        self.methods = []
        for key, row in authority.methods.items():
            taught = [COMPACT_TO_CANONICAL[grant["path_id"]] for grant in row["explicit_ap_grants"] if grant["grants_attainment_points"]]
            shape = row["source_text"]
            self.methods.append({"id": key, "name": row["name"], "line": line(shape["resource_shape"]) + f". {plain(row['acquisition']['access_tier'])}.", "paths": taught})
        self.aspects = [{**row, "line": core_loops().get(row["name"]) or row["line"], "group": self._aspect_group(row["id"])} for row in options("aspect")]
        self.origins = [{**row, "line": plain_text(records[row["id"]]["summary"])} for row in options("origin_insight")]
        self.backgrounds = []
        for row in options("background"):
            source = authority.backgrounds[row["id"]]
            tools = source["tools_languages_trades"]["fixed_proficiencies"]
            self.backgrounds.append({**row, "line": f"{source['wealth_tier'].capitalize()}. {', '.join(source['skills']['fixed_skill_names'] + tools)}. "
                                     f"Teaches {' or '.join(dict.fromkeys(r['background_aspect_name'] for r in self.routes(row['id'])))}."})
        self.talents: dict[str, dict[str, Any]] = {}
        printed = rule_json(TYPED_AUTHORITY.parent / "typed_mechanics/rules_text.json")
        for row in rules.catalog.list_talents()["records"]:
            if row["automatic_grant"] or row["background_only"]:
                continue
            text = row.get("short_description") or row["full_description"]
            kind = KINDS.search(printed[row["canonical_talent_id"]])
            self.talents[row["canonical_talent_id"]] = {
                "kind": kind[1] if kind else "",
                "record": row, "aspect": row["owning_canonical_aspect_id"], "open": row["access_category"] == "Open", "minimum": row.get("minimum_cl") or 1,
                "option": {"id": row["canonical_talent_id"], "name": re.sub(r"\s*\*\([^)]*\)\*", "", row["display_name"]), "line": does_line(row["full_description"]), "group": row["owning_canonical_aspect_name"],
                           "does": purpose(row["canonical_talent_id"], text)},
            }
        self.talent_options = [row["option"] for row in sorted(self.talents.values(), key=lambda row: (row["option"]["group"], row["minimum"], row["option"]["name"]))]
        self.talents_of: dict[str, list[str]] = {}
        for option in self.talent_options:
            self.talents_of.setdefault(self.talents[option["id"]]["aspect"], []).append(option["id"])
        for row in self.aspects:
            if level := self._allies_from(row["id"]):
                row["line"] = f"Brings allies onto the board{f' from level {level}' if level > 1 else ''}. {row['line']}"
        self.insights = {
            row["canonical_insight_id"]: {"record": row, "option": {"id": row["canonical_insight_id"], "name": row["display_name"], "line": insight_line(row)}}
            for row in rules.catalog.list_insights(include_full=True)["records"] if row["selectable"]
        }
        # The long lists several choices share; what a character may take of them the walk says by id.
        self.lists = {
            "aspects": self.aspects, "backgrounds": self.backgrounds, "origins": self.origins, "talents": self.talent_options,
            "insights": [{**row, "group": "Raise your scores"} for row in SCORE_RISES] + [{**row["option"], "group": "Insights"} for row in self.insights.values()],
        }
        self.names = {row["record_id"]: row["display_name"] for row in records.values()}
        self.names.update({key: row["option"]["name"] for table in (self.talents, self.insights) for key, row in table.items()})
        self.names.update({row["id"]: row["name"] for row in self.methods})

    @cached_property
    def subpath_aspects(self) -> dict[str, set[str]]:
        """The Aspects each Subpath prints as working well with it."""
        ids = {re.sub(r"^Way of (the )?", "", name): key for row in self.aspects for key, name in ((row["id"], row["name"]), (row["id"], path_access.access()[row["id"]]["name"]))}
        return {row["canonical_id"]: {ids[name] for name in row["identity"].get("aspect_synergies") or () if name in ids}
                for path in self.paths for row in self.rules.authority.subpath_catalog(path["id"])["records"]}

    @cached_property
    def beside(self) -> dict[str, Counter]:
        """How many Subpaths name two Aspects side by side."""
        found: dict[str, Counter] = defaultdict(Counter)
        for aspects in self.subpath_aspects.values():
            for one, other in permutations(aspects, 2):
                found[one][other] += 1
        return found

    @cached_property
    def named(self) -> dict[str, Counter]:
        """How many Subpaths of each Path name an Aspect."""
        return {path["id"]: Counter(key for row in self.rules.authority.subpath_catalog(path["id"])["records"] for key in self.subpath_aspects[row["canonical_id"]]) for path in self.paths}

    @cached_property
    def treasures(self) -> dict[str, dict[str, Any]]:
        """Every treasure, material and enchantment by id."""
        found = {}
        for table, lists in ((treasure_catalog.authority(), {"wondrous": "treasure_id", "consumables": "consumable_id"}),
                             (treasure_weapons.authority(), {"materials": "material_id", "enchantments": "enchantment_id"}),
                             (treasure_armor.authority(), {"materials": "material_id", "enhancements": "enhancement_id"})):
            found.update({row[key]: row for name, key in lists.items() for row in table[name]})
        return found

    def _allies_from(self, aspect_id: str) -> int | None:
        """The level from which an Aspect gives companions that stay: by its base abilities, or as one that starts the fight beside you."""
        if allies() & set(base_abilities(aspect_id, rule_json(TYPED_AUTHORITY)["mechanics"])):
            return 1
        stay = {key.partition("#")[0] for key, source in summons.rules()["sources"].items() if source.get("arrives", "start") == "start"}
        first = min((self.talents[key]["minimum"] for key in self.talents_of.get(aspect_id, ()) if key in stay), default=None)
        return first if first and first <= 5 else None

    @staticmethod
    def _aspect_group(aspect_id: str) -> str:
        entry = path_access.access()[aspect_id]
        return ", ".join(path_keys.path_name(path_id) for path_id in entry["primary"])

    def insight_rise(self, insight_id: str) -> dict[str, Any] | None:
        """The score rise an Insight brings: its abilities, amount and limit."""
        return compile_insight_stage2_authority(self.insights[insight_id]["record"], insight_id).get("ability_change")

    def background_skills(self, background_id: str) -> list[str]:
        return self.rules.authority.backgrounds[background_id]["skills"]["fixed_skill_names"]

    def background_abilities(self, background_id: str) -> list[str]:
        return self.rules.authority.backgrounds[background_id]["ability_score_grants"]["modes"][0]["allowed_ability_ids"]

    def routes(self, background_id: str) -> list[dict[str, Any]]:
        return self.rules.authority.background_route_authority[background_id]["route_options"]

    def subpaths(self, path_id: str) -> list[dict[str, Any]]:
        return [{"id": row["canonical_id"], "name": row["display_name"], "line": line(row["identity"].get("primary_identity") or row["identity"].get("primary_loop") or ""), "group": row["access"]["tier"].capitalize()}
                for row in self.rules.authority.subpath_catalog(path_id)["records"]]

    @lru_cache(maxsize=None)
    def origin_skills(self, origin_id: str) -> list[str]:
        selected = {"path_choice": [], "background_choice": [], "origin_insight_choice": [origin_id]}
        contract = build_starting_proficiency_choice_contract(
            path_profiles=self.rules.authority.path_profiles, backgrounds=self.rules.authority.backgrounds,
            choices_by_slot={"path_choice": {}, "background_choice": {}, "origin_insight_choice": {origin_id: self.rules.proficiency_row(origin_id)}},
            allowed_choice_ids_by_slot=selected, campaign_language_source_text="", campaign_language_source={},
        )
        return contract["fields"]["origin_skill_choices_by_origin_id"][origin_id]["allowed_values"]

    def path_skills(self, path_id: str) -> list[str]:
        return self.rules.authority.path_profiles[path_id]["path_profile"]["skills"].split(":", 1)[1].strip().split(", ")

    def kits(self, path_id: str) -> list[dict[str, Any]]:
        return [{"id": key, "name": name, "line": path_kit_summary(path_id, key)} for key, name in (("option_a", "Ready gear"), ("option_b", "Silver to spend"))]

    @cached_property
    def goods(self) -> list[dict[str, Any]]:
        """What silver buys: weapons, armour and shields first, then everything else."""
        groups = {"weapon": "Weapons", "armor": "Armour", "shield": "Shields", "focus": "Focuses"}
        rows = [{"id": row["item_id"], "name": row["name"], "group": groups.get(row["category"], "Other goods"), "price": row["price_cc"],
                 "line": " ".join(filter(None, [f"{row['price_display']}.", weapon_line(row), f"Armor Class {row['armor_class']}." if row.get("armor_class") else ""]))}
                for row in mundane_goods()]
        return sorted(rows, key=lambda row: ([*groups.values(), "Other goods"].index(row["group"]), row["name"]))

    @lru_cache(maxsize=1)
    def foundations(self) -> list[dict[str, Any]]:
        return [{"id": key, "name": row["display_name"], "line": line(fm.foundation_summary(row)), "group": row.get("grade") or ""} for key, row in fm.verified_foundation_records().items()]

    @cached_property
    def forms(self) -> list[dict[str, Any]]:
        """The Base Forms of a Forged Technique; the Ritual has no fixed cost and is worked out in play."""
        return [{"id": row["form_id"], "name": row["display_name"], "line": f"{row['use']}. Costs {row['starting_cp']}.", "cost": row["starting_cp"]}
                for row in load_forging_authority(ROOT)["base_forms"] if row["starting_cp"] is not None]

    @lru_cache(maxsize=None)
    def forge_forms(self, effect_id: str) -> list[str]:
        """The Base Forms that can carry this effect."""
        def carries(form: dict[str, Any]) -> bool:
            try:
                return bool(validate_forged_design({
                    "name": "", "base_form": {"form_id": form["id"], "display_name": form["name"]}, "primary_aspect_effect": {"talent_id": effect_id},
                    "secondary_aspect_effects": [], "augments": [], "drawbacks": [], "cp_cost": {"final": form["cost"]}, "action_type": _action_type(form["id"], set())}))
            except FoundryError:
                return False
        return [form["id"] for form in self.forms if carries(form)]

    @lru_cache(maxsize=None)
    def forge_effect(self, effect_id: str) -> dict[str, Any] | None:
        row = rule_json(TYPED_AUTHORITY)["mechanics"].get(effect_id) or {}
        if not row.get("effects") or not self.forge_forms(effect_id):
            return None
        known = self.talents.get(effect_id)
        return {"id": effect_id, "name": known["option"]["name"] if known else row.get("name") or row["display_name"], "line": known["option"]["line"] if known else "",
                "group": self.names[row["aspect_id"]], "does": purpose(effect_id, "")}

    def forge_effects(self, talents: set[str], aspects: set[str]) -> list[dict[str, Any]]:
        """The known arts and base abilities a Forged Technique can be built on."""
        mechanics = rule_json(TYPED_AUTHORITY)["mechanics"]
        ids = {part for key in talents for part in (mechanics.get(key) or {}).get("split_into") or [key]}
        ids.update(key for aspect_id in aspects for key in base_abilities(aspect_id, mechanics))
        return sorted(filter(None, map(self.forge_effect, ids)), key=lambda row: (row["group"], row["name"]))

    @lru_cache(maxsize=None)
    def immortal_arts(self, paths: tuple[str, ...], cl: int) -> list[dict[str, Any]]:
        """Each Path action a Dao Divinity can raise today."""
        return [
            {"id": f"{source['record_id']}|{dao['aspect_id']}|{factor['factor_id']}", "name": f"{dao['display_name']}: {source['display_name']}", "line": line(factor["mechanical_chassis"]), "group": dao["display_name"]}
            for path_id in paths for source in table_growth.native_sources(path_id, cl) for dao in table_growth.art_authority()["aspects"]
            for factor in dao["factors"] if factor["factor_id"] in source["supported_factor_ids"]]

    def text(self, record_id: str) -> dict[str, str]:
        record = self.rules.records.get(record_id) or {}
        if record.get("content_type") == "background_talent":
            record_id = next(route["canonical_talent_id"] for routes in self.rules.authority.background_route_authority.values()
                             for route in routes["route_options"] if route["background_talent_choice_id"] == record_id)
        shown = record_display(record_id)
        if shown:
            return {"name": record.get("display_name") or shown["title"], "text": shown["text"], "html": shown["html"]}
        if record_id in self.rules.authority.methods:
            method = self.rules.authority.methods[record_id]
            return {"name": method["name"], "text": method["source_text"]["description"]}
        if record_id in self.insights:
            return {"name": self.names[record_id], "text": insight_text(self.insights[record_id]["record"])}
        if record_id in self.treasures:
            return {"name": self.treasures[record_id]["name"], "text": self.treasures[record_id].get("text") or self.treasures[record_id]["property_text"]}
        if record_id.count("|") == 2:
            source_id, dao_id, factor_id = record_id.split("|")
            dao = next(row for row in table_growth.art_authority()["aspects"] if row["aspect_id"] == dao_id)
            factor = next(row for row in dao["factors"] if row["factor_id"] == factor_id)
            return {"name": f"{dao['display_name']}: {factor['display_name']}", "text": f"{factor['mechanical_chassis']}\n\n{self.text(source_id)['text']}"}
        return {"name": record.get("display_name") or "", "text": (record.get("display_projection") or {}).get("full_description") or record.get("summary") or ""}

