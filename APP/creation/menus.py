"""What a player can choose from, in player words. The same for every character, so worked out once per process."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from functools import cached_property, lru_cache
from itertools import permutations
from typing import Any

import path_keys
from character_creation import feature_choices
from character_creation.starting_proficiency_authority import build_starting_proficiency_choice_contract
from combat.factory_compiler import TYPED_AUTHORITY
from combat import aspect_versions, manuals, senses, summons
from combat.table_advance import base_ability_index
from combat.table_foundation import fm
from combat.table_levelup import ROOT
from creatures import beast, peoples
from factory_authoring import path_access, treasure_armor, treasure_catalog, treasure_weapons
from factory_authoring.record_display import record_display
from factory_authoring.starting_kits import mundane_goods, path_kit_summary
from non_aspect_authority.service import COMPACT_TO_CANONICAL
from rule_files import rule_json
from stage2.insight_authority import compile_insight_stage2_authority

from . import gun
from .rows import ABILITIES

POWERS = [
    {"id": "supporting", "name": "Supporting character", "line": "Learns one to three extra arts at each level."},
    {"id": "heroic", "name": "Hero", "line": "Learns two to five extra arts at each level."},
    {"id": "rival/boss", "name": "Rival or boss", "line": "Learns five extra arts at each level."},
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


def line(text: str, limit: int = 170) -> str:
    """The first sentence of a printed text."""
    return clip(re.split(r"(?<=[.!?])\s", plain_text(text), maxsplit=1)[0], limit)


def clip(text: str, limit: int = 170) -> str:
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def pool_words(text: str) -> str:
    """What a Method does to the pool, without the printed short forms."""
    for short, words in (("max Path resource", "your pool"), ("+PB", "PB"), ("–", "minus "), ("2 × PB", "twice PB"), ("3 × PB", "three times PB"), ("PB", "your Proficiency Bonus")):
        text = text.replace(short, words)
    return text


def gold(amount: float) -> str:
    return f"{amount:,.10g} gold taels"


def money_words(text: str) -> str:
    """A printed price as this page writes money."""
    return re.sub(r"(\d[\d,.]*) GT\b", lambda found: gold(float(found[1].replace(",", ""))), text)


def treasure_rows(rows: list[dict[str, Any]], key: str, text: str = "text", price: str = "") -> list[dict[str, Any]]:
    """Treasury and Armory entries as options: grade, price and the first words of what each does, past the title it opens with."""
    return [{"id": row[key], "name": row["name"], "line": (f"{gold(row[price])}. " if price else "") + line(re.sub(r"^\*\*[^*]+\*\*\s*", "", row[text])),
             "group": row.get("grade") or row.get("minimum_grade") or ""} for row in rows]


def shelf(kind: str) -> list[dict[str, Any]]:
    """Every treasure or supply there is, the dearest first, with what it is found by: where it is worn, the ability it raises, its Aspects."""
    key, price = treasure_catalog.GOODS[kind]
    rows = sorted(treasure_catalog.goods(kind).values(), key=lambda row: -row[price])
    for option, row in zip(options := treasure_rows(rows, key, price=price), rows):
        worn, raises = row.get("body_slot"), row.get("ability_enhancement")
        option["does"] = row.get("family") or ", ".join(filter(None, [worn, row["attunement_slots"] and "needs attunement"]))
        option["tags"] = [[row["family"]]] if "family" in row else [[worn] if worn else [], [f"Raises {path_keys.ABILITY_NAMES[raises['ability']]}"] if raises else []]
        option["aspects"] = ", ".join(row["aspect_influences"])
    return options


def weapon_line(row: dict[str, Any]) -> str:
    return f"{row['damage']}. {row['properties'] or 'No properties'}." if row.get("damage") else ""


def kit_label(menu: dict[str, Any], before: list[str]) -> str:
    """What a choice of a printed kit is about, where the page itself does not say."""
    kinds, names = {row.get("category") for row in menu["items"]}, {name.split(" (")[0] for name in menu["options"]}
    if "weapon" in kinds:
        return ("A weapon", "A second weapon", "A third weapon", "A fourth weapon")[sum("weapon" in label for label in before)] + (" or a shield" if "shield" in kinds else "")
    return names.pop() if len(names) == 1 else "Choose one"


def insight_text(record: dict[str, Any]) -> str:
    """The printed text; the short Insights of an Aspect's page are one list line there."""
    text = record["raw_source_record"].get("full_rules_text")
    if text:
        return text
    source = record["source_reference"]
    from bible_sections import STORE_PATH, section_store
    chapter = section_store(STORE_PATH)[source["path"]]["1"]["text"]
    name = record["display_name"]
    labels = (f"- **{name}**", f"- **{name} (", f"- **Cultivation Insights:** *{name}*")
    row = next(line for line in chapter.splitlines() if line.startswith(labels))
    return re.split(r":\*+ ", row, maxsplit=1)[1]


def insight_line(record: dict[str, Any]) -> str:
    """The first sentence that says what an Insight does, past its prerequisite and score rise."""
    parts = [part for part in insight_text(record).split("\n\n")
             if not re.match(r"\W*(Prerequisite|Requires|CP are|Cultivation points are|Ability Bonus|Ability Increase|Source CL|Repeatable)\b", part)]
    return line(" ".join(parts))


@lru_cache(maxsize=1)
def core_loops() -> dict[str, str]:
    """What one does with each Aspect, by its printed name."""
    found = {}
    for page in sorted((ROOT / "authority/bible/02_aspects_of_the_dao").glob("*.md")):
        text = page.read_text(encoding="utf-8")
        loop = re.search(r"\*\*Core Loop\*\* \| (.+?) \|$", text, re.M)
        if loop:
            found[re.match(r"# ([^*(\n]+)", text)[1].strip()] = plain_text(loop[1]).rstrip(".") + "."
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


def _rules(text: str) -> list[str]:
    """The lines of an art's printed text past its requirement, action, cost and range."""
    return [row for row in text.split("\n") if row.strip() and not re.match(r"\s*(\*\*[^*]*\*\*[^|]*\|.*|\*\*(Prerequisite|Requires|Cost|Range|Duration|Trigger|Action|Bonus Action|Reaction)\b.*|#.*)$", row)]


def does_line(text: str) -> str:
    """The first sentence of what an art does."""
    return line("\n".join(_rules(text))) or line(text)


def does(text: str) -> str:
    """All an art does, as it is printed, without its table and its closing words."""
    rows = [re.sub(r"^\s*[-•]\s*", "", row) for row in _rules(text) if not re.match(r"\s*(\|.*|\*[^*].*[^*]\*)$", row)]
    return clip(" ".join(map(plain_text, rows)), 700) or line(text)


def arts_in(record_id: str, name: str) -> list[str]:
    """The book prints some arts together under one heading. Their names, where the heading does not say them all."""
    mechanics = rule_json(TYPED_AUTHORITY)["mechanics"]
    parts = [mechanics[key]["name"] for key in (mechanics.get(record_id) or {}).get("split_into") or []]
    arts = [part for part in parts if not part.startswith(name) and not (" & " in part and set(part.split(" & ")) & set(parts))]
    return [] if len(arts) < 2 or name == parts[0] or all(art in name for art in arts) else arts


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


# What a fighter has to be able to do, whoever they are, the most needed first. An art may do several of these.
JOBS = {"strike": "hurts one enemy", "many": "hurts several at once", "guard": "keeps harm away", "move": "gets there or gets away",
        "find": "finds who hides or stands in the dark", "help": "mends or strengthens"}


def finds(row: Any) -> bool:
    """Whether it reveals a concealed creature or gives its location."""
    if isinstance(row, dict):
        kind = senses.rules()["kinds"].get(str(row.get("sense"))) or {}
        return bool("darkness" in kind.get("through", ()) or kind.get("pinpoints") or row.get("pinpoints")
                    or row.get("type") in ("learn_space", "share_sighting") or row.get("pinpoints_in") or row.get("traced")
                    or row.get("suppress_hide") or row.get("exposed_to_team") or row.get("suppress_hide_invisibility_against_source")
                    or {"hidden", "invisible"}.intersection(row.get("no_benefit_from", ()))
                    or any(finds({"sense": name}) for name in row.get("senses", {}))) or any(map(finds, row.values()))
    return isinstance(row, list) and any(map(finds, row))


@lru_cache(maxsize=None)
def jobs(record_id: str) -> list[str]:
    """Which of the JOBS a record does."""
    mechanics = rule_json(TYPED_AUTHORITY)["mechanics"]
    row = mechanics.get(record_id) or {}
    done: set[str] = set()
    for part in (row, *(mechanics[key] for key in row.get("split_into") or [])):
        effects = _effect_types([part.get(key) for key in ("effects", "options", "while_active", "answers")], set())
        does = {name for name, types in PURPOSES if types & effects}
        done |= {job for job, name in (("strike", "Attack"), ("guard", "Protect"), ("move", "Move"), ("help", "Heal")) if name in does}
        if "Attack" in does and part.get("area"):
            done.add("many")
        if finds([part, senses.rules()["grants"].get(record_id)]):
            done.add("find")
    if record_id in allies():
        done.add("help")
    return [job for job in JOBS if job in done]


@lru_cache(maxsize=None)
def stills(record_id: str) -> bool:
    """Whether who wears it can't attack for as long as a fight lasts."""
    mechanics = rule_json(TYPED_AUTHORITY)["mechanics"]
    row = mechanics.get(record_id) or {}
    return any(state.get("rule", {}).get("no_attacks") for key in (record_id, *(row.get("split_into") or [])) if key in mechanics
               for effect in mechanics[key].get("effects") or [] if effect.get("event") == "initiative" for state in effect["effects"])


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

        self.methods = []
        for key, row in authority.methods.items():
            taught = [COMPACT_TO_CANONICAL[grant["path_id"]] for grant in row["explicit_ap_grants"] if grant["grants_attainment_points"]]
            shapes = row["per_path_resource_profiles"]
            words = ". ".join((f"{shape['resource_name']}: " if len(shapes) > 1 else "") + pool_words(line(shape["source_text"])) for shape in shapes)
            turns = "".join(f"{each['name']}: {clip(plain_text(each['text']))} " for each in row["features"][:1])
            self.methods.append({"id": key, "name": row["name"], "line": f"{turns}{words}. {plain(row['acquisition']['access_tier'])}.", "paths": taught,
                                 "narrow": any(shape["delta_proficiency_bonus_units"] < 0 for shape in shapes)})
        taught_paths = {key for method in self.methods for key in method["paths"]}
        self.paths = [{"id": key, "name": row["display_name"], "line": path_keys.PATHS[key]["introduction"]}
                      for key, row in authority.path_profiles.items() if key in taught_paths]
        self.aspects = [{**row, "line": (core_loops().get(row["name"]) or row["line"]) + (f" {kept}." if (kept := path_access.access()[row["id"]].get("access_category")) else ""), "group": self._aspect_group(row["id"])} for row in options("aspect")]
        self.origins = [{**row, "line": plain_text(records[row["id"]]["summary"])} for row in options("origin_insight")]
        self.peoples, self.likenesses, self.hungers = ([{"id": name, "name": name, "line": line} for name, line in rows.items()] for rows in
                                                       ({name: row["line"] for name, row in peoples.peoples().items()}, peoples.likenesses(), peoples.hungers()))
        from combat import spiritual_bodies
        self.spiritual_bodies = list(spiritual_bodies.options())
        self.birth_cores = [{"id": f"{row}.{column}", "name": cell["name"], "line": f"{cell['action']}. {cell['rule']}"}
                            for row, source in beast.ROWS.items() if source["core"] == "demonic" for column, cell in source["cells"].items()]
        self.backgrounds = []
        for row in options("background"):
            source = authority.backgrounds[row["id"]]
            tools = source["tools_languages_trades"]["fixed_proficiencies"]
            self.backgrounds.append({**row, "line": f"{source['wealth_tier'].capitalize()}. {', '.join(source['skills']['fixed_skill_names'] + tools)}. "
                                     f"Teaches {' or '.join(dict.fromkeys(r['background_aspect_name'] for r in self.routes(row['id'])))}."})
        self.talents: dict[str, dict[str, Any]] = {}
        printed = rule_json(TYPED_AUTHORITY.parent / "typed_mechanics/rules_text.json")
        openings = next(row["options"] for row in feature_choices.contracts().values() if row.get("pool") == "open_wheels")
        wheels = {option["id"] for option in openings}
        for row in rules.catalog.list_talents()["records"]:
            if row["automatic_grant"] or row["background_only"]:
                continue
            text = row.get("short_description") or row["full_description"]
            is_open = row["access_category"] == "Open"
            kind = KINDS.search(printed[row["canonical_talent_id"]])
            name = re.sub(r"\s*\*\([^)]*\)\*", "", row["display_name"])
            arts = arts_in(row["canonical_talent_id"], name)
            clause, opening, _ = row["raw_prerequisite_text"].partition(" open")
            if opening:
                every = "all seven Wheels" in clause
                row["required_wheels"] = wheels if every else wheels.intersection(clause.lower().replace(",", "").split())
                row["wheel_count"] = len(wheels) if every else 1
            self.talents[row["canonical_talent_id"]] = {
                "kind": kind[1] if kind else "",
                "record": row, "aspect": row["owning_canonical_aspect_id"], "open": is_open, "minimum": row.get("minimum_cl") or 1,
                "option": {"id": row["canonical_talent_id"], "name": name, "line": ("" if is_open else "Secret Inheritance. ") + (f"Several arts in one: {'; '.join(arts)}." if arts else does_line(row["full_description"])), "whole": bool(arts), "group": row["owning_canonical_aspect_name"],
                           "does": purpose(row["canonical_talent_id"], text)},
            }
        self.talent_options = [row["option"] for row in sorted(self.talents.values(), key=lambda row: (row["option"]["group"], row["minimum"], row["option"]["name"]))]
        self.inheritances = [{**row["option"], "line": f"{row['option']['group']}. {row['option']['line']}", "group": "Secret Inheritances"} for row in self.talents.values() if not row["open"]]
        self.talents_of: dict[str, list[str]] = {}
        for option in self.talent_options:
            self.talents_of.setdefault(self.talents[option["id"]]["aspect"], []).append(option["id"])
        for row in self.aspects:
            if level := self._allies_from(row["id"]):
                row["line"] = f"Brings allies onto the board{f' from level {level}' if level > 1 else ''}. {row['line']}"
        self.insights = {
            row["canonical_insight_id"]: {"record": row, "option": {"id": row["canonical_insight_id"], "name": row["display_name"], "line": insight_line(row)}}
            for row in rules.catalog.list_insights()["records"] if row["selectable"]
        }
        # The versions of each Aspect, with all that is printed: what one gives up stands beside what it brings.
        self.versions: dict[str, list[dict[str, Any]]] = {}
        mechanics = rule_json(TYPED_AUTHORITY)["mechanics"]
        for key, row in aspect_versions.every().items():
            for original, copies in row["version"].get("repeats", {}).items():
                parent = self.talents[original]
                previous = key
                for number, art in enumerate(copies, 2):
                    name = f"{parent['option']['name']} ({number})"
                    required = [{"kind": "talent", "target_id": need, "display_name": self.talents[need]["option"]["name"] if need != key else row["name"]}
                                for need in dict.fromkeys((key, previous))]
                    record = {**parent["record"], "canonical_talent_id": art, "display_name": name, "typed_constraints": required}
                    option = {**parent["option"], "id": art, "name": name}
                    self.talents[art] = {**parent, "record": record, "option": option}
                    self.talent_options.append(option)
                    self.talents_of[parent["aspect"]].append(art)
                    previous = art
            # Individual arts are gift options only, never extra entries in the ordinary talent list.
            for gift in row["version"].get("gives", ()):
                for art in gift["of"]:
                    if "#" in art:
                        parent = self.talents[art.split("#")[0]]
                        name = mechanics[art]["name"]
                        record = {**parent["record"], "canonical_talent_id": art, "display_name": name, "typed_constraints": [], "prerequisite_clauses": []}
                        self.talents[art] = {**parent, "record": record, "open": True, "minimum": gift.get("minimum", {}).get(art, 1),
                                             "option": {"id": art, "name": name, "line": does_line(printed[art]), "does": purpose(art, printed[art]), "group": parent["option"]["group"]}}
            self.versions.setdefault(row["aspect_id"], []).append({"id": key, "name": row["name"], "line": plain_text(re.sub(r"^\W*\*\*[^*]+\*\*\s*", "", printed[key])), "group": records[row["aspect_id"]]["display_name"]})
        self.manuals = [{"id": key, "name": row["name"], "line": f"{manuals.kind(row)}. {row['about']}", "group": next(one["name"] for one in self.aspects if one["id"] == row["aspect"]), "cl": row["cl"]} for key, row in manuals.books().items()]
        self.manuals.sort(key=lambda row: (row["group"], row["cl"], row["name"]))
        # Whoever owns a book can learn a page of it from the level that all its parts are printed at.
        self.techniques = [{"id": row["id"], "name": row["name"], "line": f"{manuals.made_of(row['id'])}. {row['says']}", "group": book["name"], "book": book["id"],
                            "cl": max([manuals.techniques()[row["id"]]["cl"], *(self.talents[part.split("#")[0]]["minimum"] for part in (row["base"], *row.get("with", ())) if part.split("#")[0] in self.talents)])}
                           for book in self.manuals for row in manuals.books()[book["id"]]["techniques"]]
        # The long lists several choices share; what a character may take of them the walk says by id.
        self.lists = {
            "gun": gun.kinds(), "immortal_gun": gun.immortals(),
            "aspects": self.aspects, "backgrounds": self.backgrounds, "origins": self.origins, "talents": self.talent_options,
            "manuals": self.manuals, "techniques": self.techniques, "wondrous": shelf("wondrous"), "consumables": shelf("consumables"),
            "insights": [{**row, "group": "Raise your scores"} for row in SCORE_RISES] + [{**row["option"], "group": "Insights"} for row in self.insights.values()] + self.inheritances,
        }
        self.names = {row["record_id"]: row["display_name"] for row in records.values()}
        self.names.update({row["id"]: row["name"] for row in gun.kinds() + gun.immortals()})
        self.names.update({key: row["option"]["name"] for table in (self.talents, self.insights) for key, row in table.items()})
        self.names.update({row["id"]: row["name"] for row in (*self.spiritual_bodies, *self.methods, *self.manuals, *self.techniques, *(one for rows in self.versions.values() for one in rows))})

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
        if allies().intersection(base_ability_index().get(aspect_id, ())):
            return 1
        stay = {key.partition("#")[0] for key, source in summons.rules()["sources"].items() if source.get("arrives", "start") == "start"}
        first = min((self.talents[key]["minimum"] for key in self.talents_of.get(aspect_id, ()) if key in stay), default=None)
        return first if first and first <= 5 else None

    @staticmethod
    def _aspect_group(aspect_id: str) -> str:
        entry = path_access.access()[aspect_id]
        return ", ".join(path_keys.path_name(path_id) for path_id in entry["primary"])

    def insight_rise(self, insight_id: str) -> dict[str, Any] | None:
        """The score rise an Insight brings: its abilities and amount."""
        row = self.insights.get(insight_id)  # a Secret Inheritance raises no score
        return compile_insight_stage2_authority(row["record"], insight_id).get("ability_change") if row else None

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
        return [{"id": key, "name": row["display_name"], "line": fm.foundation_in_short(row), "group": row.get("grade") or ""} for key, row in fm.verified_foundation_records().items()]


    def spiritual_body(self, walk):
        """Only a deliberate pick, even when the dice fill the rest of the chapter. A keeper has twelve more, beside the depth of the dantian."""
        from combat.spiritual_bodies import BODIES
        keeper = gun.PATH in walk.choices.get("path", ())
        kin = [row for row in self.spiritual_bodies if BODIES[row["id"].split(":")[0]].get("kin")]
        options = (kin if keeper else []) + [row for row in self.spiritual_bodies if row not in kin]
        picked = [row["id"] for row in options if row["id"] in walk.wanted.get("spiritual_body", ())][:1]
        walk.show("dao" if keeper else "origin", "spiritual_body", "Spiritual Body", picked, options, 1, lambda _: None, True, None,
                  line="Twelve rare bodies, the Brimming, lie deeper than Bottomless: three times your proficiency bonus more Nectar, and some of it back every turn. One family of Gun is their kin. The tide inside can kill them." if keeper
                  else "Hardly anyone has one: a gift once a fight, and a price that never sleeps.")

    def does(self, record_id: str) -> dict[str, str]:
        """What a form to pick from does, in a line. Of an ability the longest of its text, past the action, range and cost; of an Aspect
        its own line; of an entry in a chapter ("82_weather.md#Wind Sign") that entry."""
        chapter, _, entry = record_id.partition("#")
        if chapter.endswith(".md"):
            text = (ROOT / "authority/bible/02_aspects_of_the_dao" / chapter).read_text(encoding="utf-8")
            return {"line": clip(plain_text(next(row for row in text.splitlines() if f"**{entry}:**" in row)))}
        if about := next((row["line"] for row in self.aspects if row["id"] == record_id), ""):
            return {"line": about}
        shown = record_display(record_id)
        return {"line": clip(plain_text(max(shown["text"].split("\n"), key=len)))} if shown else {}

    def text(self, record_id: str) -> dict[str, str]:
        if kind := gun.KINDS.get(record_id):
            return {"name": kind["name"], "text": "\n\n".join([kind["look"], f"Eats {kind['eats'][:1].lower()}{kind['eats'][1:]}.", gun.printed(record_id), f"**Part:** {kind['part_text']}"])}
        from combat.spiritual_bodies import BODIES
        if body := BODIES.get(record_id.partition(":")[0]):
            return {"name": self.names[record_id], "text": "\n\n".join(body[key] for key in ("sign", "always", "gift", "price", "mastery"))}
        record = self.rules.records.get(record_id) or {}
        if record.get("content_type") == "background_talent":
            record_id = next(route["canonical_talent_id"] for routes in self.rules.authority.background_route_authority.values()
                             for route in routes["route_options"] if route["background_talent_choice_id"] == record_id)
        shown = record_display(record_id)
        if shown:
            return {"name": record.get("display_name") or shown["title"], "text": money_words(shown["text"]), "html": money_words(shown["html"])}
        if record_id in fm.verified_foundation_records():
            section = fm.foundation_bible_section(fm.verified_foundation_records()[record_id]).text
            return {"name": self.names[record_id], "text": section.split("\n", 1)[1].split("### Compatibility")[0]}
        if record_id.startswith("tianxia.path."):
            chapter = next((ROOT / "authority/bible/01_cultivators_handbook").glob(f"*_{record_id.rpartition('.')[2]}.md")).read_text(encoding="utf-8")
            return {"name": self.names[record_id], "text": chapter.split("\n", 1)[1].split("\n---")[0].strip()}
        if record_id.startswith("tianxia.aspect."):
            taught = [self.text(key) for key in dict.fromkeys(each.split("#")[0] for each in base_ability_index().get(record_id, []))]
            return {"name": self.names[record_id], "text": "\n\n".join(["It teaches you at once:", *(f"### {each['name']}\n{each['text']}" for each in taught)])}
        if record_id in self.rules.authority.methods:
            method = self.rules.authority.methods[record_id]
            return {"name": method["name"], "text": method["text"]}
        if record_id in self.insights:
            return {"name": self.names[record_id], "text": insight_text(self.insights[record_id]["record"])}
        if record_id in manuals.techniques():
            return {"name": self.names[record_id], "text": manuals.text(record_id)}
        if record_id in manuals.books():
            return {"name": self.names[record_id], "text": manuals.contents(record_id)}
        if record_id in self.treasures:
            return {"name": self.treasures[record_id]["name"], "text": self.treasures[record_id].get("text") or self.treasures[record_id]["property_text"]}
        return {"name": record.get("display_name") or "", "text": (record.get("display_projection") or {}).get("full_description") or record.get("summary") or ""}

