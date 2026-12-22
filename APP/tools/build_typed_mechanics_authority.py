"""Build typed combat authority from canonical and reviewed mechanic sources.

Reads the canonical catalog's exact printed rules text, types it with
``factory_authoring.typed_mechanics`` and writes:
- ``authority/Tianxia_Typed_Mechanics_Authority_R1.json`` (pinned by the
  combat compiler), one record per mechanic.

Central Cultivation Insights bypass inference: only a complete, exact-text
reviewed final can replace their default manual rules.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

APP = Path(__file__).resolve().parents[1]
CATALOG = APP / "catalog_authority/cat3/generated/catalog_authority.v1.json"
sys.path.insert(0, str(APP))

from factory_authoring.typed_mechanics import PARSER_VERSION, type_mechanic  # noqa: E402
from factory_authoring.insight_sources import INSIGHT_KIND, catalog_insight_sources  # noqa: E402
from factory_authoring.trigger_mechanics import seal_trigger_events  # noqa: E402
from combat.origin_acquisition import ORIGIN_RECORDS, origin_id
from non_aspect_authority.subpath_excerpts import bible_line_span, bible_section, bible_section_at_line, bible_sections, resolve_bible
from tools.typed_mechanics_helpers import (
    BASE_ABILITY_SOURCES, REVIEWED_FINAL, _DELIVERY_TYPES, _FINAL_FIELDS,
    _OPTIONAL_SEAMS, _coverage, _source, _typed_for_text, heading_tags, load_finals,
    sources,
)

# Checked splits of a record that prints several abilities under one heading (owner 2026-09-26, "does yin work?":
# Yin's "Marking a Creature" is a bonus action, a reaction and an action).
SPLITS = APP / "authority/typed_mechanics/splits.json"
TRIGGER_READINGS = APP / "authority/typed_mechanics/trigger_readings.jsonl"
# The named resources and marks each Aspect, Foundation, Path and Subpath uses (tools/type_resources.py).
RESOURCE_DEFINITIONS = APP / "authority/typed_mechanics/resource_definitions.jsonl"
_TRACKED_POOLS = {"qi", "cp", "stamina", "resonance", "martial focus"}


def resource_definitions() -> dict[str, dict]:
    """lower-case name -> {"name", "kind", "max", "start", "per_creature", "duration", "evidence", "owners"} (owner
    2026-09-26: "we need the different resources to be generated and placed on characters"). The latest row per
    owner counts; a name two owners define keeps the first with a printed maximum."""
    latest: dict[str, dict] = {}
    if RESOURCE_DEFINITIONS.is_file():
        for line in RESOURCE_DEFINITIONS.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                latest[row["owner"]] = row
    out: dict[str, dict] = {}
    for owner, row in sorted(latest.items()):
        for resource in row.get("resources") or []:
            key = resource["name"].lower()
            if key in _TRACKED_POOLS:
                continue
            current = out.get(key)
            if current is None or (current.get("max") in (None, "none") and resource.get("max") not in (None, "none")):
                out[key] = {**resource, "owners": sorted({*(current or {}).get("owners", []), owner})}
            else:
                current["owners"] = sorted({*current["owners"], owner})
    return dict(sorted(out.items()))
REVIEWS = APP / "authority/typed_mechanics/reviews.json"
# Whole typed records checked against their printed text by hand (the fielded characters' abilities are reviewed one by one).
# Applied last: a record's listed
# fields (effects, options, modifier, activation, riders, range, area, cost, use_limit, duration) replace whatever the
# passes above produced, but only while its text_sha256 still matches the printed text.
# "weapon_delivery": a reviewed entry may null the text-derived delivery (weapon_delivery below) when only one printed option is an
# attack, so the rest of the ability is not made a weapon attack (rider lane C8: Ancestral Ascension's Warrior Authority).
# "min_cl": a printed "Prerequisite: CL N+" gate. It is character construction, not a fight rule, so it is
# enforced at admission (combat/technique_interception.py) instead of staying a GM rider.
# Reviewed metadata that is copied when present and never required, so every existing
# reviewed_final row stays complete. ``notes`` holds what the reviewer wants recorded
# about the record rather than a rule the Game Master still has to rule on: a sentence
# saying the fight already applies the benefit, or why a printed line is out of scope.
# It never becomes a rider, so it can never contradict the manual clauses, and coverage
# counts riders only -- an annotation is not an unapplied rule.
# ``free``: a printed no-action trigger that costs neither an action nor the Reaction (Wax-Tempered Body's Yielding Wax);
# combat/factory_compiler.py compiles it as a free generic row instead of leaving it a passive rider.
# ``zone_pair``: an augment that lets one area carry two of its talents at once, by id: {"zone": <the area's mechanic id>,
# "with": <the talent that must be one of the two>} or {"zone": ..., "any": true} (any two different ones). Read in one
# place, combat/factory_compiler.py _zone_shapes; the surcharge stays the row's own typed cost.
# ``compiled_by_plugin``: a reviewed record whose real printed economy stays in ``activation.economy`` for Command 4,
# while a combat plug-in owns its combat compilation/execution (so factory_compiler skips generic compilation and
# reaction_triggers.distribution excludes it from generic reaction counts).
# ``response_step``: Flowing Response's printed landing distance and which attackers the move ignores (missed
# attackers since the reactor's own Dodge), executed by combat/ext/flowing_river.py.
# ``prerequisite``/``preparation_time``/``rarity``: header metadata the general rider overlay sets from the
# printed header (OLDDATAOD20 freezes values already typed from the passage so the overlay's exact-input
# fingerprints cannot drop them when the typing text changes). ``requires_hearing``: the printed
# "that can hear you" requirement the builder otherwise derives from the typing text.
_FINAL_OPTIONAL_FIELDS = ("reaction_target", "range_scale", "subject_relation", "allow_self_source", "notes", "free", "zone_pair", "compiled_by_plugin", "response_step", "prerequisite", "preparation_time", "rarity", "requires_hearing")
NATIVE_PROFILES = APP / "combat/rules/native_art_profiles.json"
OUTPUT = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
# The printed rules text of every mechanic, for hover text at the table; Factory bookkeeping lines are left out.
RULES_TEXT = APP / "authority/typed_mechanics/rules_text.json"
_BOOKKEEPING_LINE = re.compile(r"^\s*(?:\*\*)?(?:Factory [A-Za-z ]+|Canonical Action Type|Classification)\s*:", re.I)




def _latest_rows(path: Path) -> dict[tuple[str, str], dict]:
    rows: dict[tuple[str, str], dict] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                rows[(row["mechanic_id"], row.get("text_sha256") or "")] = row
    return rows




def merge(mechanic: dict, review: dict | None, source_text: str | None = None) -> dict:
    """Parser output, then the checked review typing for the same printed text, if any."""
    parser_effects = [{**effect, "origin": "parser"} for effect in mechanic["effects"]]
    if review and review.get("replaces_parser"):
        # A checked correction that stands on its own (owner 2026-09-26: Flowing Response's parser read
        # "knocked Prone" out of its own trigger wording and knocked the attacker Prone).
        parser_effects = []
    mechanic = {**mechanic, "effects": parser_effects}
    if review:
        added = [{**effect, "origin": "reviewed"} for effect in review.get("effects", [])]
        mechanic["riders"] = [r for r in review.get("riders", []) if not isinstance(r, str)]  # rider prose is not stored (OLDDATAALL5); coverage stamp below counts it
        if review.get("activation"):
            mechanic["activation"] = {**mechanic["activation"], **review["activation"]}
        for key in ("range", "area", "cost"):  # a review may also correct what the parser read from the header
            if review.get(key) is not None:
                mechanic[key] = review[key]
        status = "checked"
    else:
        added = []
        status = "parser_only"
    mechanic["effects"] = parser_effects + added
    if source_text:
        from factory_authoring.typed_mechanics import apply_cl_scaling

        apply_cl_scaling(mechanic, source_text)
    mechanic["coverage"] = (review or {}).get("automation_coverage") or _coverage(mechanic, typed=bool(mechanic["effects"]))
    mechanic["typing_status"] = status
    return mechanic


_MARK_DURATIONS = {"until_end_of_your_next_turn": "until_end_of_your_next_turn", "until_start_of_your_next_turn": "until_start_of_your_next_turn"}


def _mark_durations(mechanics: dict, resources: dict) -> None:
    """A mark placed without a duration of its own lasts as its definition prints (Astra's audit, 2026-09-26: Yin's and
    Yang's marks end at the end of the marker's next turn, but defaulted to until removed)."""
    durations = {row["name"].lower(): _MARK_DURATIONS[row["duration"]] for row in resources.values()
                 if row.get("kind") == "mark" and row.get("duration") in _MARK_DURATIONS}

    def walk(rows):
        for row in rows or []:
            if isinstance(row, dict):
                if row.get("type") == "mark" and not row.get("duration") and str(row.get("mark") or "").lower() in durations:
                    row["duration"] = {"kind": durations[str(row["mark"]).lower()]}
                for branch in ("on_hit", "on_miss", "on_fail", "on_success", "effects"):
                    walk(row.get(branch))

    for mechanic in mechanics.values():
        walk(mechanic.get("effects"))
        for option in mechanic.get("options") or []:
            walk(option.get("effects"))
        walk((mechanic.get("modifier") or {}).get("effects"))








# Deafened (2024, owner 2026-09-26): an effect whose targets must hear the user ("one creature that can hear you").
_NEEDS_HEARING = re.compile(r"\b(?:that|who) can hear (?:you|it|the)\b|\bable to hear (?:you|it)\b|\bmust (?:be able to )?hear\b", re.I)


def split_run(parent_text: str, text_lines: list[int]) -> str:
    """The printed lines one part of a split record owns (splits.json ``text_lines``); apply_splits and rules_text.json both cut them here."""
    lines = parent_text.split("\n")
    return "\n".join(lines[i] for i in text_lines)


def split_part_texts(texts: dict[str, str], mechanics: dict) -> dict[str, str]:
    """Each split part's own printed lines, keyed "<parent>#<key>", for the parts build_typed_mechanics made (apply_splits skips the rest)."""
    splits = json.loads(SPLITS.read_text(encoding="utf-8")) if SPLITS.is_file() else {}
    return {f"{parent}#{ability['key']}": split_run(texts.get(parent) or "", ability["text_lines"])
            for parent, split in splits.items() for ability in split.get("abilities") or []
            if "text_lines" in ability and f"{parent}#{ability['key']}" in mechanics}


def apply_splits(mechanics: dict, texts: dict) -> None:
    """A record printing several abilities under one heading becomes those abilities (authority/typed_mechanics/
    splits.json, checked against the printed text's hash): each a mechanic of its own ("<parent>#<key>"), and the
    parent lists them in ``split_into`` (empty: nothing of its own to compile), so the compiler uses them instead."""
    splits = json.loads(SPLITS.read_text(encoding="utf-8")) if SPLITS.is_file() else {}
    for parent_id, split in splits.items():
        parent = mechanics.get(parent_id)
        if parent is None or split.get("text_sha256") != parent["source"]["text_sha256"]:
            continue  # the printed text changed since this split was checked: the parent's own typing stands
        if parent.get("kind") == INSIGHT_KIND:
            continue  # Insight modes must be explicit options in their complete reviewed record.
        children = []
        for ability in split.get("abilities") or []:
            child_id = f"{parent_id}#{ability['key']}"
            if ability.get("text_sha256"):
                run = split_run(texts.get(parent_id) or "", ability.get("text_lines", []))
                if hashlib.sha256(run.encode("utf-8")).hexdigest() == ability["text_sha256"]:
                    texts[child_id] = run
                else:
                    raise ValueError(f"split {parent_id}: child {ability['key']}: text_lines do not hash to its text_sha256")
            effects = [{**effect, "origin": "reviewed"} for effect in ability.get("effects") or []]
            riders = [r for r in (ability.get("riders") or []) if not isinstance(r, str)]  # rider prose is not stored (OLDDATAALL5); coverage stamp counts it
            mechanics[child_id] = {
                "mechanic_id": child_id, "name": ability["name"], "kind": parent.get("kind"), "aspect_id": parent.get("aspect_id"),
                "activation": {"economy": ability["economy"], "trigger": (parent.get("activation") or {}).get("trigger"),
                               "requirement": ability.get("requirement"), "source": "split"},
                "effects": effects, "riders": riders, "description": [], "cost": [], "area": None,
                "range": {"kind": "feet", "feet": ability["range_ft"]} if ability.get("range_ft") else {"kind": "self"},
                "duration": parent.get("duration") or {"kind": "instant"}, "source": parent["source"], "split_of": parent_id,
                "coverage": ability.get("automation_coverage") or _coverage({"effects": effects, "riders": riders}), "typing_status": "checked", "structure_source": "reviewed",
                **{key: copy.deepcopy(ability[key]) for key in ("modifier", "free", "once", "once_group", "requires_self_mark", "after", "zone_pair") if key in ability},
            }
            children.append(child_id)
        parent["split_into"] = children


def restructure(mechanic: dict, source_text: str, reviewed: bool) -> dict:
    """Owner 2026-09-25: every ability is delivered properly (attack roll / saving throw) and every talent
    that changes another ability records what it changes (factory_authoring/typed_structure.py)."""
    from factory_authoring.typed_structure import (add_marks_from_text, add_spend_mark_from_text, drop_cost_restatement, fix_misread_effects, mark_deferred,
                                                   gate_extra_damage_on_mark, infer_area_from_text, structure)

    flat = mechanic["effects"]
    mechanic["effects"] = structure(flat, source_text)
    mechanic["structure_source"] = "reviewed" if reviewed else "text"
    modifier = (mechanic.get("modifier") or {}).get("effects")
    # owner 2026-09-26: an area named only in the printed text (factory_authoring/typed_structure.py).
    mechanic["area"] = infer_area_from_text(mechanic, source_text)
    # owner 2026-09-26: marks placed/spent/gated by printed text (factory_authoring/typed_structure.py).
    mechanic["effects"] = add_marks_from_text(mechanic["effects"], source_text)
    mechanic["effects"] = add_spend_mark_from_text(mechanic["effects"], source_text)
    mechanic["effects"] = gate_extra_damage_on_mark(mechanic["effects"], source_text)
    # owner 2026-09-26 tournament: the header cost is charged once, not again as a typed spend.
    mechanic["effects"] = drop_cost_restatement(mechanic["effects"], mechanic.get("cost"))
    if mechanic["activation"].get("economy") in ("action", "bonus_action"):
        mechanic["effects"] = mark_deferred(mechanic["effects"])  # owner 2026-09-26 tournament: later triggers
    mechanic["effects"] = fix_misread_effects(mechanic["effects"], adds_to_technique=False)
    if mechanic.get("modifier"):
        mechanic["modifier"] = {**mechanic["modifier"], "effects": fix_misread_effects(
            drop_cost_restatement(mechanic["modifier"].get("effects") or [], mechanic.get("cost")), adds_to_technique=False)}
    previous_coverage = mechanic.get("coverage")
    mechanic["coverage"] = _coverage(mechanic, typed=bool(mechanic["effects"] or (modifier and modifier.get("effects"))))
    if previous_coverage == "CORE_WITH_RIDERS" and mechanic["coverage"] == "FULL":
        mechanic["coverage"] = previous_coverage  # stamped at merge; rider prose no longer stored (OLDDATAALL5)
    return mechanic








def write_origin_sources(path: Path) -> None:
    """Compile the numbered Origin Insights and their exact Bible locators."""
    records = {}
    for heading, section in bible_sections("01_cultivators_handbook/14_origin_insights.md", level=3).items():
        name = re.sub(r"^\d+\.\s+", "", heading)
        key = origin_id(name)
        if key in records:
            raise ValueError(f"Duplicate Origin Insight ID {key} at {section.rel_path}:{section.line_start}")
        records[key] = {"name": name, "text": section.text, "source_path": "authority/bible/" + section.rel_path,
                        "line_start": section.line_start, "line_end": section.line_end,
                        "file_sha256": section.file_sha256, "section_sha256": section.section_sha256}
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _register_section(sections: dict, section, source_id: str) -> dict:
    path = "authority/bible/" + section.rel_path
    entry = {"line_start": section.line_start, "line_end": section.line_end,
             "source_file_sha256": section.file_sha256, "section_sha256": section.section_sha256}
    existing = sections.setdefault(path, {}).get(str(section.line_start), {})
    sections[path][str(section.line_start)] = {**existing, **entry, "text": section.text}
    return {**entry, "source_id": source_id, "path": path, "anchor": f"line:{section.line_start}",
            "source_hash": section.file_sha256}


def register_bible_section(sections: dict, book: str, heading_or_line: str | int, source_id: str) -> dict:
    """Register one PIN-verified section and return the record's source locator."""
    if type(heading_or_line) is int:
        section = bible_section_at_line(book, heading_or_line)
    else:
        section = bible_section(book, heading_or_line)
    return _register_section(sections, section, source_id)


def register_bible_span(sections: dict, book: str, line_start: int, line_end: int, source_id: str) -> dict:
    """Register one PIN-verified line span (not a heading) and return its locator."""
    return _register_section(sections, bible_line_span(book, line_start, line_end), source_id)


def compile_immortal_feature_sections(sections: dict) -> None:
    """Register the Bible Book 3 sections the Immortal Art adapters quote.

    The construction adapters pin each feature's Bible bounds; the build
    fails if a pin drifts from the pinned Bible, so a Bible edit cannot
    silently strand an Art.  Dependencies: the Severance Mark definition
    (Divide), the Dream Threads definition and the Dreamweaver cultivation
    boundary line (Unreality Bites Back).
    """
    from character_creation.service import _IMMORTAL_FEATURE_SOURCE_ADAPTERS

    books: dict[str, str] = {}
    for feature_id, adapter in _IMMORTAL_FEATURE_SOURCE_ADAPTERS.items():
        resolved = resolve_bible(feature_id, "")
        if resolved is None:
            raise ValueError(f"Immortal Art adapter {feature_id} has no pinned Bible section")
        _text, provenance = resolved
        book = provenance["path"].removeprefix("authority/bible/")
        books[feature_id] = book
        locator = register_bible_section(sections, book, provenance["line"], feature_id)
        pinned = (adapter["line_start"], adapter["line_end"],
                  adapter["source_file_sha256"], adapter["section_sha256"])
        compiled = (locator["line_start"], locator["line_end"],
                    locator["source_file_sha256"], locator["section_sha256"])
        if pinned != compiled:
            raise ValueError(f"Immortal Art adapter {feature_id} pins {pinned} drifted from pinned Bible {compiled}")
    for feature_id, adapter in _IMMORTAL_FEATURE_SOURCE_ADAPTERS.items():
        if not adapter.get("mark_source_id"):
            continue
        locator = register_bible_section(sections, books[feature_id], "Severance Marks", adapter["mark_source_id"])
        pinned = (adapter["mark_line_start"], adapter["mark_line_end"], adapter["mark_section_sha256"])
        compiled = (locator["line_start"], locator["line_end"], locator["section_sha256"])
        if pinned != compiled or locator["source_file_sha256"] != adapter["source_file_sha256"]:
            raise ValueError(f"Severance Mark pins {pinned} drifted from pinned Bible {compiled}")
    dreamweaver = "tianxia.tradition.spirit.dreamweaver.feature.unreality_bites_back"
    if dreamweaver in books:
        book = books[dreamweaver]
        register_bible_section(sections, book, "Dream Threads",
                               "source.tianxia.tradition.spirit.dreamweaver.dream_thread_definition")
        dream = bible_section(book, "01. Dreamweaver")
        hits = [index for index, line in enumerate(dream.text.splitlines())
                if line.startswith("**Cultivation boundary:** Dreamweaver alters")]
        if len(hits) != 1:
            raise ValueError(f"Dreamweaver cultivation boundary line found {len(hits)} times, expected 1")
        boundary_line = dream.line_start + hits[0]
        register_bible_span(sections, book, boundary_line, boundary_line,
                            "source.tianxia.tradition.spirit.dreamweaver.dreamweaver_cultivation_boundary")


def compile_catalog_sections(sections: dict) -> None:
    """Register core Methods, printed tool citations and Book 2 packet sources."""
    book = "04_methods_and_foundations/01_cultivation_methods_catalog.md"
    registry = json.loads((APP / "non_aspect_authority/authority/Tianxia_Methods_Typed_Registry_v0_6.json").read_bytes())
    methods = {row["method_id"]: row for row in registry["methods"]}
    for heading in bible_sections(book, level=3):
        method_id, name = heading.split(" — ", 1)
        method = methods[method_id]
        source = register_bible_section(sections, book, heading, method_id)
        # The remaining Methods already belong to the non-Aspect registry pack.
        if method["status"] == "LEGACY_METHOD_TYPED_CANDIDATE":
            typed = method["source_text"]
            sections[source["path"]][str(source["line_start"])]["core_method"] = {
                "id": method_id, "name": name, "number": method["number"], "source": source,
                **{field: typed[field] for field in (
                    "resource_shape", "resource_shape_key",
                    "breakthrough_shape", "breakthrough_shape_key", "foundation_shape", "foundation_shape_key",
                )},
            }

    # Register the printed sections cited by the Tool Proficiency Registry.
    from character_creation.starting_proficiency_authority import tool_proficiency_registry

    registry = tool_proficiency_registry()
    if registry is None:
        raise ValueError("Cannot register sections for an invalid Tool Proficiency Registry")
    tool_sections = defaultdict(dict)
    for row in [*registry["tools"], *registry.get("trades", [])]:
        record_id = row.get("tool_id") or row.get("trade_id")
        for citation in row["printed_in"]:
            path = citation["source_path"]
            if path.startswith("authority/bible/"):
                tool_sections[path.removeprefix("authority/bible/")][citation["source_anchor"]] = record_id
    for book, anchors in tool_sections.items():
        for heading, section in bible_sections(book, level=3).items():
            record_id = anchors.pop(f"line:{section.line_start}", None)
            if record_id:
                register_bible_section(sections, book, heading, record_id)
        if anchors:
            raise ValueError(f"Missing tool proficiency sections in {book}: {sorted(anchors)}")

    background_book = "01_cultivators_handbook/13_backgrounds.md"
    for heading in bible_sections(background_book, level=3):
        if re.match(r"^\d+\. ", heading):
            register_bible_section(sections, background_book, heading, heading)

    packet_headings = {
        "25_fire.md": {
            "tianxia.aspect.fire": "Way of Fire",
            "FIRE_TAL_FLAME_LASH": "Flame Lash",
            "FIRE_TAL_BURNING_WEAPON": "Burning Weapon",
            "FIRE_TAL_FIRE_WARD": "Fire Ward",
            "FIRE_TAL_COMBUSTIVE_STEP": "Combustive Step",
            "FIRE_TAL_HEAT_HAZE": "Heat Haze *(Conflagration Talent)*",
            "FIRE_TAL_FIREBALL_ART": "Fireball Art",
        },
        "59_scoundrel.md": {
            "tianxia.aspect.scoundrel": "Way of the Scoundrel",
        },
        "71_sword.md": {
            "tianxia.aspect.sword": "Way of the Sword",
            "tianxia.talent.sword.severing_flying_formations_sword_step#sword_qi_step": ("Severing, Flying Formations & Sword-Step", "Sword-Qi Step"),
        },
    }
    # Register every C1A typed-authority source: the pack names its pinned
    # Bible section, so the compiled store is the single place the source
    # hash and anchor are checked.
    from catalog.service import C1A_TYPED_AUTHORITY_PATH

    c1a_pack = json.loads(C1A_TYPED_AUTHORITY_PATH.read_bytes())
    for record_id, entry in c1a_pack.get("records", {}).items():
        source = entry.get("source") or {}
        path = str(source.get("path", ""))
        if not path.startswith("authority/bible/"):
            raise ValueError(f"C1A record {record_id} does not cite a Bible section: {path}")
        locator = register_bible_section(
            sections,
            path.removeprefix("authority/bible/"),
            int(str(source["anchor"]).split(":")[1]),
            record_id,
        )
        if locator["source_hash"] != source.get("source_hash"):
            raise ValueError(f"C1A record {record_id} source hash does not match the Bible section")
        sections[locator["path"]][str(locator["line_start"])].setdefault("c1a_record_ids", []).append(record_id)

    for chapter, entries in packet_headings.items():
        for record_id, title in entries.items():
            heading, inline_name = title if isinstance(title, tuple) else (title, None)
            locator = register_bible_section(sections, "02_aspects_of_the_dao/" + chapter, heading, record_id)
            section = sections[locator["path"]][str(locator["line_start"])]
            if inline_name and not any(line.startswith(f"- **{inline_name} ") for line in section["text"].splitlines()):
                raise ValueError(f"{record_id}: missing inline entry {inline_name!r} under {heading!r}")
            section.setdefault("packet_record_ids", []).append(record_id)


def compile_native_sources(mechanics: dict, sections: dict) -> dict:
    """Join construction choices to compiled combat values and PIN-verified quotations."""
    from app.core import sha256_json
    from factory_authoring.native_path_mechanics import native_path_binding

    specs = json.loads(NATIVE_PROFILES.read_bytes())
    catalog = {"features": {}, "parents": {}}
    indexes = {}

    for fid, spec in specs.items():
        row = mechanics[fid]
        pid = fid.partition(".feature.")[0]
        if pid not in indexes:
            binding = native_path_binding(APP, fid)
            index = json.loads((APP / binding["source"]["path"]).read_bytes())
            indexes[pid] = {f["canonical_id"]: f for f in index["features"]}, binding["source"]["sha256"]
            catalog["parents"][pid] = {
                "record_id": pid, "record_hash": sha256_json(index), "content_type": "path",
                "compatibility": {"factory": {"stage2_authority": {"progression_by_cl": {}}}},
            }
        features, index_hash = indexes[pid]
        feature = features[fid]
        grant, = feature["granted_at_cl"]
        progression = catalog["parents"][pid]["compatibility"]["factory"]["stage2_authority"]["progression_by_cl"]
        progression.setdefault(str(grant), {"feature_record_ids": []})["feature_record_ids"].append(fid)
        name = feature["display_name"]
        source = register_bible_section(sections, spec["book"], f"CL {grant} — {name}", "source.native_path." + fid)
        dependencies = []
        if dep := spec.get("dependency"):
            dep_source = register_bible_section(sections, spec["book"], dep["heading"], dep["id"])
            text = sections[dep_source["path"]][str(dep_source["line_start"])]["text"]
            dependencies.append({"dependency_id": dep["id"], "source": dep_source, "published_text": text})

        action = spec["action"]
        action["action_type"] = row["activation"]["economy"].replace("_", " ")
        cost, = row["cost"][0]
        if "amount" in cost:
            action["resource_cost"] = cost["amount"]
        # Free-text variable costs carry the resource name in their existing construction choice.
        action["resource_name"] = spec["resource_name"] if cost["resource"] == "text" else cost["resource"].title()
        if trigger := row["activation"].get("trigger"):
            action.setdefault("trigger", trigger)
        if row["range"] and row["range"]["kind"] == "feet":
            action["range"] = f"{row['range']['feet']} feet"
        if row["duration"]["kind"] == "minutes":
            amount = row["duration"]["amount"]
            action["duration"] = f"{amount} minute" + ("s" if amount != 1 else "")
        if row["area"]:
            action["scaled_area"] = {key: row["area"][key] for key in ("shape", "size_ft_by_cl")}
        for effect in row["effects"]:
            if effect["type"] == "ac_bonus":
                action.setdefault("effect", {})["ac_bonus"] = effect["flat"]
            if effect["type"] == "damage_modifier":
                dice = effect["dice"]
                action.setdefault("effect", {})["damage_reduction"] = f"{dice['count']}d{dice['sides']}"

        catalog["features"][fid] = {
            "canonical_id": fid, "display_name": name, "granted_at_cl": grant,
            "source_cl_basis": feature["source_cl_basis"], "components": feature["components"],
            "native_authority": {"owner_path_id": pid, "source": {"sha256": index_hash}},
            "source": source, "dependencies": dependencies, "factor": spec["factor"],
            "tags": spec["tags"], "action": action, "factor_effect": spec.get("factor_effect", {}),
        }
    return catalog


def bible_rules_texts(source_rows: list[dict] | None = None, native_texts: dict[str, str] | None = None) -> dict[str, str]:
    """One generator for every played record's displayed text (OLDDATAOD10).

    Each record's text is its pinned Bible passage (``sources()`` attaches it
    as ``bible_text`` through the record's Bible provenance, the same mapping
    ``factory_authoring.insight_sources``-style rows resolve through
    ``resolve_bible``); a record with no Bible passage keeps its source text
    and is named in the lane report, never invented. Source-only options and
    native Path features are already Bible sections and override here. The
    typing texts are untouched: ``rules_text.json`` is written from this. Display
    cards are projected from this text at read time
    (factory_authoring.record_display); no clarified copy is stored.
    """
    texts = {row["id"]: row["text"] for row in (sources() if source_rows is None else source_rows)}
    # Most locators are keyed by record. A standing choice uses its effect key
    # so the table can resolve the same record from the action's typed effect.
    mappings = json.loads((APP / "combat/rules/option_text_sources.json").read_text(encoding="utf-8"))
    for key, spec in mappings.items():
        book = spec["rel_path"]
        parent = bible_section(book, spec["within"]) if "within" in spec else None
        section = bible_section(book, spec["heading"], within=parent)
        text = section.text
        if "item" in spec:
            label = f"- **{spec['item']}:**"
            matches = [line.strip() for line in text.splitlines() if line.lstrip().startswith(label)]
            if len(matches) != 1:
                raise ValueError(f"{key}: expected one {label} in {book}:{section.line_start}")
            text = matches[0]
        texts[spec.get("record", key)] = text
    if native_texts:
        texts.update(native_texts)
    return texts






def seal_built_areas(mechanics_by_key: dict, texts: dict[str, str]) -> None:
    """Seal each mechanic's harmful area scope from its printed text (combat/area_recipients.py)."""
    from combat.area_recipients import seal_mechanic_areas

    for key, mechanic in mechanics_by_key.items():
        seal_mechanic_areas(mechanic, texts.get(key) or texts.get(key.split("#")[0]) or "")


_CL_PREREQUISITE = re.compile(r"\s*Prerequisite:\s*CL\s+(\d+)\+\.?\s*", re.I)


def promote_enforced_cl_prerequisites(mechanics: dict, texts: dict, talents: list) -> None:
    """Promote exact CL headers only where construction and action admission enforce them.

    Reviewed finals are authoritative, including deliberate rider or min_cl overrides.
    Passive features and non-catalog abilities lack the same admission path. Compound
    or unresolved prerequisites remain riders until every clause has an enforced form.
    """
    catalog = {row["canonical_talent_id"]: row for row in talents}
    for key, mechanic in mechanics.items():
        talent = catalog.get(key)
        if not talent or mechanic.get("typing_status") == "reviewed_final" or mechanic.get("modifier") or (mechanic.get("activation") or {}).get("economy") not in {
            "action", "bonus_action", "reaction"
        }:
            continue
        clauses = talent.get("prerequisite_clauses") or []
        if len(clauses) != 1 or clauses[0].get("resolution_status") != "resolved" or clauses[0].get("scope") != "acquisition":
            continue
        header = _CL_PREREQUISITE.fullmatch(clauses[0].get("raw_text") or "")
        if not header or not any(_CL_PREREQUISITE.fullmatch(line) and
                                 int(_CL_PREREQUISITE.fullmatch(line).group(1)) == int(header.group(1))
                                 for line in (texts.get(key) or "").splitlines()):
            continue
        level = int(header.group(1))
        if talent.get("minimum_cl") != level or talent.get("creator_selectability_can_be_evaluated_safely") is not True:
            continue
        predicates = {p["predicate_id"]: p for p in talent.get("typed_prerequisites") or []}
        alternatives = clauses[0].get("alternatives") or []
        if not alternatives or any(not any(
            predicates.get(pid, {}).get("kind") == "minimum_cl"
            and predicates[pid].get("value") == level
            for pid in alternative.get("predicate_ids") or []
        ) for alternative in alternatives):
            continue
        riders = mechanic.get("riders") or []
        retained = [r for r in riders if not (isinstance(r, str) and _CL_PREREQUISITE.fullmatch(r)
                                               and int(_CL_PREREQUISITE.fullmatch(r).group(1)) == level)]
        if len(retained) == len(riders):
            continue
        mechanic["min_cl"] = max(level, int(mechanic.get("min_cl") or 0))
        mechanic["riders"] = retained
        if not retained and mechanic.get("coverage") == "CORE_WITH_RIDERS":
            mechanic["coverage"] = _coverage(mechanic, typed=True)


def drop_source_pointers(node) -> None:
    """Leave ``evidence`` in the built file only where it holds words.

    A reviewed row cites its Bible line there ("APP/authority/bible/<file>.md:<line>"). That citation is for whoever
    reviews the row; the game reads ``evidence`` as wording, so a citation must not reach it.
    """
    if isinstance(node, dict):
        if str(node.get("evidence") or "").startswith("APP/authority/bible/"):
            del node["evidence"]
        for child in node.values():
            drop_source_pointers(child)
    elif isinstance(node, list):
        for child in node:
            drop_source_pointers(child)


def build(*, source_rows: list[dict] | None = None) -> dict:
    """Build current authority.

    The optional final pass binds both exact owner text and the entire preceding
    mechanic. It cannot replace a later Aspect review or consume its own output.
    """
    catalog_bytes = CATALOG.read_bytes()
    catalog = json.loads(catalog_bytes)
    aspect_names = {row["canonical_aspect_id"]: row["canonical_aspect_name"] for row in catalog["memberships"]}
    mechanics: dict[str, dict] = {}
    finals = load_finals()
    all_sources = sources() if source_rows is None else source_rows
    for row in all_sources:
        insight = row.get("kind") == INSIGHT_KIND
        mechanics[row["id"]] = type_mechanic(row["id"], row["name"], "" if insight else row["text"],
                                           kind=row["kind"], aspect_id=row["aspect_id"], source=row["source"])
        if insight:
            # Printed "audited_executable" source labels describe catalogue
            # normalization, not combat implementation. Start every Insight
            # as manual text, with no parser effects or activation.
            mechanics[row["id"]].update({
                "activation": {"economy": "passive", "trigger": None, "requirement": None, "source": "manual_review_required"},
                "effects": [], "riders": [row["text"]], "description": [row["text"]],
                "coverage": "RIDERS_ONLY", "typing_status": "manual_review_required",
                "insight_selectable": row["insight_selectable"],
            })
            # The printed Duration, Concentration and Area headers are read even though the Insight's effects stay
            # manual (Elemental Dominion printed "Concentration: Required" but was typed as a plain instant, and
            # printed a 20-foot cylinder Area that the manual row dropped entirely). The Area header value goes
            # through the same header-text reading every other mechanic's special area uses; prose is not inferred.
            from factory_authoring.typed_mechanics import _duration, parse_header
            from factory_authoring.typed_structure import infer_area_from_text

            printed, _body = parse_header(row["text"].splitlines())
            mechanics[row["id"]]["duration"] = _duration(printed.get("duration"), printed.get("concentration"))
            if printed.get("area"):
                area = infer_area_from_text(
                    {"area": {"shape": "special", "size_ft": None, "text": printed["area"]},
                     "effects": [], "range": None}, "")
                if area and area.get("size_ft") is not None:
                    mechanics[row["id"]]["area"] = area
        if row.get("bible"):
            mechanics[row["id"]]["bible"] = True
        for key in ("path_id", "subpath_id", "foundation_id", "stage", "granted_with"):
            if row.get(key):
                mechanics[row["id"]][key] = row[key]
    texts = {row["id"]: row["text"] for row in all_sources}
    reviews = json.loads(REVIEWS.read_text(encoding="utf-8")) if REVIEWS.is_file() else {}
    # a record whose reviewed_final typing still matches its printed text keeps that typing whole: split_branch_menu_record
    # would give it options its final's effects never mention (the compiler runs an option's tree, not the record's)
    # Typing text is the Bible passage where one exists (OLDDATAOD10 display, OLDDATAOD20
    # rekey): reviewed finals in reviewed_final.d are keyed to that passage's hash, and
    # sources() switches the row text to it, so the typing hash alone admits a final.
    # Records with no passage keep their typing-text key.
    def _final_applies(key: str, final: dict, fallback_text: str) -> bool:
        return final.get("text_sha256") == hashlib.sha256(fallback_text.encode("utf-8")).hexdigest()

    for key, mechanic in list(mechanics.items()):
        if mechanic.get("kind") == INSIGHT_KIND:
            continue  # Only a complete final below can make an Insight executable.
        text_sha = mechanic["source"]["text_sha256"]
        review = reviews.get(key)
        review = review if review and review.get("text_sha256") == text_sha else None
        merged = merge(mechanic, review, source_text=texts.get(key))
        mechanics[key] = restructure(merged, texts.get(key) or "", reviewed=review is not None)
        if texts.get(key):
            from factory_authoring.typed_mechanics import apply_cl_scaling

            apply_cl_scaling(mechanics[key], texts[key])
    resources = resource_definitions()
    marks = [row["name"] for row in resources.values() if row.get("kind") == "mark"]
    pools = [row["name"] for row in resources.values() if row.get("kind") == "pool"]
    if marks:
        from factory_authoring.typed_structure import resources_as_marks

        for mechanic in mechanics.values():  # a mark typed as a resource is a mark (owner 2026-09-26)
            mechanic["effects"] = resources_as_marks(mechanic["effects"], marks, pools)
            if mechanic.get("options"):
                mechanic["options"] = [{**option, "effects": resources_as_marks(option["effects"], marks, pools)} for option in mechanic["options"]]
            if mechanic.get("modifier"):
                mechanic["modifier"] = {**mechanic["modifier"], "effects": resources_as_marks(mechanic["modifier"].get("effects") or [], marks, pools),
                                        **({"options": [{**option, "effects": resources_as_marks(option["effects"], marks, pools)}
                                                        for option in mechanic["modifier"]["options"]]} if mechanic["modifier"].get("options") else {})}
    from factory_authoring.typed_structure import removals_as_removals

    for mechanic in mechanics.values():  # a removed condition is not applied (Astra's audit, 2026-09-26)
        mechanic["effects"] = removals_as_removals(mechanic["effects"])
        if mechanic.get("options"):
            mechanic["options"] = [{**option, "effects": removals_as_removals(option["effects"], option.get("label") or "")}
                                   for option in mechanic["options"]]
    apply_splits(mechanics, texts)
    for mechanic in mechanics.values():
        _save_marks_on_the_saver(mechanic)
        _self_reaction_denials(mechanic)
    _mark_durations(mechanics, resources)
    from factory_authoring.typed_structure import mark_repeat_saves

    for key, mechanic in mechanics.items():  # "repeat the saving throw at the end of each of its turns" (owner 2026-09-26)
        if mechanic.get("kind") == INSIGHT_KIND:
            continue  # No text-derived trigger, delivery, or hearing requirement bypasses the final review.
        text = texts.get(key) or texts.get(key.split("#")[0]) or ""
        mechanic["effects"] = mark_repeat_saves(mechanic["effects"], text)
        if _NEEDS_HEARING.search(text):
            mechanic["requires_hearing"] = True
        if mechanic["activation"].get("economy") in ("action", "bonus_action"):
            from factory_authoring.typed_structure import options_ride_the_hit, weapon_delivery

            delivery = weapon_delivery(text)  # an attack with the character's own weapon (owner 2026-09-27 playtest)
            if delivery:
                mechanic["weapon_delivery"] = delivery
            if mechanic.get("options"):  # "Make an attack ... then choose one rider": every rider rides the hit
                mechanic["options"] = options_ride_the_hit(mechanic["effects"], mechanic["options"], text)
        if mechanic.get("options"):
            mechanic["options"] = [{**option, "effects": mark_repeat_saves(option["effects"], text)} for option in mechanic["options"]]
        if mechanic.get("modifier"):
            mechanic["modifier"] = {**mechanic["modifier"], "effects": mark_repeat_saves(mechanic["modifier"].get("effects") or [], text)}
    for key, final in finals.items():
        # A reviewed split ability shares its parent's exact printed source; the split itself is already hash-checked.
        # Allow full rider overrides for children without copying or inventing a separate printed rules block.
        text = texts.get(key) or texts.get((mechanics.get(key) or {}).get("split_of")) or ""
        if key not in mechanics or not text or not _final_applies(key, final, text):
            print(f"reviewed_final: {key} skipped (unknown id or the printed text changed since review)", file=sys.stderr)
            continue
        if mechanics[key].get("kind") == INSIGHT_KIND:
            source_row = next((row for row in all_sources if row["id"] == key), {})
            _typing_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if not source_row.get("insight_selectable") \
                    or not _typed_for_text(key, _typing_sha, finals):
                print(f"reviewed_final: {key} remains manual (nonselectable or incomplete review)", file=sys.stderr)
                continue
        # Optional metadata is carried without making it mandatory for existing
        # complete reviews: ``reaction_target`` (which
        # reaction the record answers) and ``notes`` (a reviewer's annotation that
        # is not a rule for the Game Master to rule on -- see _FINAL_OPTIONAL_FIELDS).
        for field in (*_FINAL_FIELDS, *_FINAL_OPTIONAL_FIELDS):
            if field in final:
                if final[field] is None:
                    mechanics[key].pop(field, None)
                else:
                    mechanics[key][field] = copy.deepcopy(final[field])
        if mechanics[key].get("kind") != INSIGHT_KIND:
            _save_marks_on_the_saver(mechanics[key])  # a reviewed entry is read the same way (fight audit 2026-09-29)
            _self_reaction_denials(mechanics[key])
        mechanics[key]["typing_status"] = "reviewed_final"
        # Reviews can explicitly withdraw automation without being labelled as
        # an implemented core merely because the entry was reviewed. Preserve
        # the legacy classification for reviews that do not declare coverage.
        coverage = final.get("automation_coverage")
        if coverage is not None and coverage not in {"FULL", "CORE_WITH_RIDERS", "RIDERS_ONLY"}:
            raise ValueError(f"invalid reviewed coverage for {key}: {coverage}")
        computed_coverage = _coverage(mechanics[key], typed=True)
        if computed_coverage == "FULL" and mechanics[key].get("coverage") == "CORE_WITH_RIDERS":
            computed_coverage = mechanics[key]["coverage"]  # stamped upstream; rider prose no longer stored (OLDDATAALL5)
        mechanics[key]["coverage"] = coverage or computed_coverage
        if coverage == "FULL":
            # FULLCOV1: a stamped-FULL reviewed_final row is reviewed as having
            # no riders, but _FINAL_FIELDS no longer carries riders, so the
            # parser's leftover rider lines are still attached to the mechanic
            # and the coverage recomputes below demote it to CORE_WITH_RIDERS.
            # Drop those parser riders; nested riders in the reviewed fields
            # still count, so a FULL stamp over a rider-carrying tree demotes.
            mechanics[key]["riders"] = []
    # A modifier printed "spend 1 CP, 1 Stamina, or expend Martial Focus" is paid one way, not all of them: modifier_from_text reads
    # the alternatives for the modifiers the parser makes, and this reads them from the printed text for a reviewed modifier that
    # keeps the two flags (sw-athletics report 2026-09-28).
    from factory_authoring.typed_structure import modifier_cost_alternatives

    for key, mechanic in mechanics.items():
        if mechanic.get("kind") == INSIGHT_KIND:
            continue  # A reviewed empty cost must not borrow another printed clause's cost.
        modifier = mechanic.get("modifier")
        if modifier and not modifier.get("cost"):
            alternatives = modifier_cost_alternatives(texts.get(key) or "", modifier)
            if alternatives:
                mechanic["modifier"] = {**modifier, "cost": alternatives}
    # A parser row that a model or reviewed row of the same delivery surface already states runs twice, and the parser's copy never
    # ends (fight audit 2026-09-29, "parser duplicate rows"); a reviewed_final mechanic is left exactly as its reviewer wrote it.
    from factory_authoring.typed_structure import (derive_forced_movement_directions, drop_restated_parser_rows,
                                                   movement_that_reduces_forced_movement)

    restated = {key: rows for key, mechanic in mechanics.items() if mechanic.get("kind") != INSIGHT_KIND
                if (rows := drop_restated_parser_rows(mechanic, texts.get(key) or texts.get(key.split("#")[0]) or ""))}
    print(f"parser duplicates: dropped {sum(len(rows) for rows in restated.values())} parser rows that a typed row already states, in "
          f"{len(restated)} mechanics {dict(Counter(row.get('type') for rows in restated.values() for row in rows))}", file=sys.stderr)
    # Which way each push or pull moves its target, read from the printed words (hunt 3, bug 1): the models' rows carry no direction and
    # an undirected row is a push away from the caster, so every "pull" ran as a push.  After the duplicate pass, which compares an
    # undirected row as "away" (a parser row that reads only "Pushed 10 feet away" would stop matching the model's "away from the
    # origin"); a reviewed_final mechanic's rows are read like the rest.
    looked = [(key, row, direction, why) for key, mechanic in mechanics.items() if mechanic.get("kind") != INSIGHT_KIND
              for row, direction, why in derive_forced_movement_directions(mechanic, texts.get(key) or texts.get(key.split("#")[0]) or "")]
    print(f"forced movement: gave {sum(1 for _key, _row, direction, _why in looked if direction)} of {len(looked)} undirected rows the direction "
          f"their printed words settle {dict(Counter(direction for _key, _row, direction, _why in looked if direction))}; left "
          f"{dict(Counter(why for _key, _row, direction, why in looked if not direction))}", file=sys.stderr)
    # "Reduce forced movement affecting you by 10 feet" typed as free movement for the user (hunt 3, bug 7): the engine reduces a push
    # only from a forced_moved reaction, so a standing reduction becomes a GM line and the wrong row goes.
    reductions = {key: rows for key, mechanic in mechanics.items() if mechanic.get("kind") != INSIGHT_KIND
                  if (rows := movement_that_reduces_forced_movement(mechanic))}
    for key in reductions:
        mechanic = mechanics[key]
        previous = mechanic.get("coverage")
        mechanic["coverage"] = _coverage(mechanic, typed=bool(mechanic.get("effects") or mechanic.get("typing_status") == "reviewed_final"
                                                                 or (mechanic.get("modifier") or {}).get("effects")))
        if previous == "CORE_WITH_RIDERS" and mechanic["coverage"] == "FULL":
            # Rider prose is no longer stored (OLDDATAALL5), so a recompute here would
            # upgrade a stamped partial label to FULL on strings being gone alone.
            mechanic["coverage"] = previous
    print(f"forced movement reductions: {sum(len(rows) for rows in reductions.values())} movement rows that only reduce forced movement "
          f"taken out of {len(reductions)} mechanics", file=sys.stderr)
    untyped_talents = sorted(row["canonical_talent_id"] for row in catalog["talents"] if not row.get("full_exact_source_text"))
    # Harmful area recipients: the printed permission is read here, once, from the final rows, and sealed on each area
    # record. Compile and execution read only the seal, so the printed wording cannot change who a harmful area
    # affects (combat/area_recipients.py seal_mechanic_areas). It runs after every rewrite above (CL dice, option splits).
    def seal_areas(mechanics_by_key: dict) -> None:
        from factory_authoring.roll_targets import seal_roll_targets

        # Recipient classification needs roll direction before it builds area policy.
        seal_roll_targets(mechanics_by_key)
        seal_built_areas(mechanics_by_key, texts)

    drop_source_pointers(mechanics)
    seal_areas(mechanics)
    promote_enforced_cl_prerequisites(mechanics, texts, catalog["talents"])
    result = {
        "schema": "TianxiaFoundry.TypedMechanicsAuthority.v1",
        "release": "R1",
        "parser": PARSER_VERSION,
        "catalog_sha256": hashlib.sha256(catalog_bytes).hexdigest(),
        "owner_rulings": {
            "partial": "2026-09-24: automate the typed core; untyped parts are GM-adjudicated riders.",
            "typing": "2026-09-24: deterministic parser first, then the local model for what it leaves.",
        },
        "aspect_names": dict(sorted(aspect_names.items())),
        "resources": resources,
        "talents_without_source_text": untyped_talents,
        "mechanics": dict(sorted(mechanics.items())),
    }
    seal_trigger_events(result["mechanics"], _latest_rows(TRIGGER_READINGS))
    # Reviews and late passes can add riders after the initial classification.
    # Preserve explicit partial labels, but a FULL record must have no rider in
    # any option, modifier, trigger or outcome of its final tree.
    for mechanic in result["mechanics"].values():
        if mechanic["coverage"] == "FULL":
            mechanic["coverage"] = _coverage(mechanic, typed=True)
    from combat.on_hit_data import seal_on_hit

    seal_on_hit(result["mechanics"])
    seal_on_hit(result["mechanics"])
    seal_areas(result["mechanics"])
    for key, mechanic in result["mechanics"].items():
        if tags := heading_tags(texts.get(key) or "", texts.get(mechanic.get("split_of")) or ""):
            mechanic["tags"] = tags
    # Rider prose is not stored authority text (OLDDATATEXT3D): a GM clause
    # reads its Bible entry at compile time through status_text.printed_rules
    # (combat/factory_compiler._gm_lines). Coverage labels above were computed
    # with the riders present and stay unchanged, so a CORE_WITH_RIDERS row
    # does not silently become FULL when its strings go. Non-string rider
    # rows (typed rider effects) are kept. Reviewer ``notes`` annotations are
    # likewise not pin text or typed fields (OLDDATAALL5E), so they do not
    # reach the stored authority either; the compiler already treats a
    # missing notes list as no annotations.
    def _strip_rider_prose(node: Any) -> None:
        if isinstance(node, dict):
            for field, value in list(node.items()):
                if field == "riders" and isinstance(value, list):
                    node[field] = [row for row in value if not isinstance(row, str)]
                    _strip_rider_prose(node[field])
                else:
                    _strip_rider_prose(value)
        elif isinstance(node, list):
            for item in node:
                _strip_rider_prose(item)

    for mechanic in result["mechanics"].values():
        _strip_rider_prose(mechanic)
        if isinstance(mechanic.get("description"), list):
            mechanic["description"] = [row for row in mechanic["description"] if not isinstance(row, str)]
        mechanic.pop("notes", None)
    return result


_GAINS_A_MARK = re.compile(r"^\s*(?:it |the (?:creature|target) )?gains? (?:one|a|an|1) ((?:[A-Z][\w’'-]* )+Mark)s?\.?\s*$", re.I)


def _save_marks_on_the_saver(node: Any) -> None:
    """"Failed Save: ... Gain one Depth Mark." is a mark on the creature that failed, not a resource for the user (fight
    audit 2026-09-29: Abyssal Maw, Gate of the Inner Sea and Poison Domain logged "Gain resource not identified")."""
    if isinstance(node, list):
        for item in node:
            _save_marks_on_the_saver(item)
        return
    if not isinstance(node, dict):
        return
    if node.get("type") == "save":
        for branch in ("on_fail", "on_success"):
            for index, effect in enumerate(node.get(branch) or []):
                found = _GAINS_A_MARK.match(str(effect.get("evidence") or "")) if isinstance(effect, dict) else None
                if found and effect.get("type") == "gain_resource" and not effect.get("resource_id"):
                    node[branch][index] = {"type": "mark", "mark": found.group(1).strip(), "applies_to": "target",
                                           "duration": {"kind": "until_removed"}, "evidence": effect["evidence"],
                                           "origin": "save-mark (build)"}
    for value in node.values():
        if isinstance(value, (dict, list)):
            _save_marks_on_the_saver(value)


_CANNOT_REACT = re.compile(r"\bcannot take (?:actions or )?reactions\b", re.I)
_NO_OA = re.compile(r"\bopportunity attacks?\b", re.I)
_MOVE_FEET = re.compile(r"\bmoves? (?:up to )?(\d+) (?:feet|ft)\b", re.I)


def _self_reaction_denials(node: Any) -> None:
    """"reaction_denied" on the user is kept only for "you cannot take Reactions" (fight audit 2026-09-29: Cauldron
    Guard's "you may use your Reaction", Heart of the Forge's "move 10 feet without provoking Opportunity Attacks" and ~30
    other lines took the user's own Reactions away). "... without provoking Opportunity Attacks" makes the ability's own
    move free of them when it has one, else it stays a GM line; anything else is dropped."""
    if isinstance(node, dict):
        for value in node.values():
            _self_reaction_denials(value)
        return
    if not isinstance(node, list):
        return
    for item in node:
        _self_reaction_denials(item)
    moves = [e for e in node if isinstance(e, dict) and e.get("type") in ("movement", "teleport") and e.get("applies_to") in (None, "self")]
    kept = []
    for effect in node:
        denial = isinstance(effect, dict) and effect.get("applies_to") == "self" and (
            effect.get("type") == "reaction_denied" or (effect.get("type") == "condition" and effect.get("condition") == "reaction_denied"))
        text = str(effect.get("evidence") or "") if isinstance(effect, dict) else ""
        if not denial or _CANNOT_REACT.search(text):
            kept.append(effect)
        elif _NO_OA.search(text) and moves:
            for move in moves:
                move["no_opportunity_attacks"] = True
        elif _NO_OA.search(text) and _MOVE_FEET.search(text):  # "Move 10 feet without provoking" is the move itself
            kept.append({"type": "movement", "applies_to": "self", "distance_ft": int(_MOVE_FEET.search(text).group(1)),
                         "no_opportunity_attacks": True, "evidence": text, "origin": "self-denial (build)"})
        elif _NO_OA.search(text):
            kept.append({"type": "rider", "evidence": f"{text} (the GM's)", "origin": "self-denial (build)"})
    node[:] = kept


def main() -> int:
    # Share the resolved, owner-edited printed rows across all three outputs.
    source_rows = sources()
    data = build(source_rows=source_rows)
    payload = (json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=False) + "\n").encode("utf-8")
    OUTPUT.write_bytes(payload)
    sections = {}
    native = compile_native_sources(data["mechanics"], sections)
    compile_catalog_sections(sections)
    compile_immortal_feature_sections(sections)
    (APP / "combat/rules/bible_sections.json").write_text(
        json.dumps(sections, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (APP / "combat/rules/native_art_sources.json").write_text(
        json.dumps(native, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    native_texts = {}
    for fid, feature in native["features"].items():
        source = feature["source"]
        native_texts[fid] = sections[source["path"]][str(source["line_start"])]["text"]
    texts = bible_rules_texts(source_rows, native_texts)
    texts.update(split_part_texts(texts, data["mechanics"]))  # parts cut the unfiltered parent text, as apply_splits does
    rules_text = {key: "\n".join(line for line in text.splitlines() if not _BOOKKEEPING_LINE.match(line)).strip()
                  for key, text in sorted(texts.items())}
    RULES_TEXT.write_text(json.dumps(rules_text, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")

    write_origin_sources(APP / ORIGIN_RECORDS)
    print(f"{OUTPUT.relative_to(APP)} {len(payload)} bytes sha256={hashlib.sha256(payload).hexdigest()} mechanics={len(data['mechanics'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
