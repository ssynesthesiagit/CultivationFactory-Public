"""Campaign Insight and Immortal Art entries in the single table growth record.

Acquisition adapters only: combat benefits remain in the Insight compiler and
combat/immortal.py. Non-level Insights never award the level-selection +1.
"""
from __future__ import annotations

from path_keys import CORE_IDS, PATHS, pool_key
from collections import Counter
import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from app.core import FoundryError
from character_creation.starting_proficiency_authority import granted_tool_keys
from stage2.insight_authority import compile_insight_stage2_authority, insight_resources, need_met
from stage2.formulas import evaluate_formula
from . import immortal, table_advance as ta
from .ability_checks import proficiency_rank

ROOT = Path(__file__).resolve().parents[1]


def reject(message: str) -> None:
    raise FoundryError("TABLETOP_GROWTH_NOT_LEGAL", message, status_code=409)


def source_note(value: str) -> str:
    note = str(value or "").strip()
    if not note or len(note) > 240:
        reject("Say where this gain came from, in 1–240 characters (for example, a quest or mentor).")
    return note


def insight_ids(sheet: dict[str, Any]) -> list[str]:
    block = sheet.get("aspects_and_talents") or {}
    occurrences = [row.get("insight_id") or row.get("record_id")
                   for row in block.get("cultivation_insight_occurrences") or []]
    # The ID list and occurrence list are two views, not two acquisitions.
    return occurrences + [key for key in block.get("cultivation_insight_record_ids") or [] if key not in occurrences]


@lru_cache(maxsize=1)
def choice_rules() -> dict[str, Any]:
    """Acquisition input shapes for existing plug-ins, not another benefit implementation."""
    return json.loads((ROOT / "combat/rules/table_growth_choices.json").read_text())


def active_resources(sheet: dict[str, Any]) -> set[str]:
    resource = (sheet.get("ability_scores_and_statistics") or {}).get("primary_resource") or {}
    return {pool_key(str(row.get("name") or "")) for row in [resource, *(resource.get("definitions") or [])]} & CORE_IDS.keys()


def insight_choice(record_id: str, active: set[str], choice: str) -> dict[str, Any]:
    """Resolve a typed choice using character-owned options, never a client
    parameter dictionary. A sole legal pool is unambiguous; multiple pools
    require an explicit player choice."""
    rule = choice_rules().get(record_id)
    if rule is None:
        return {"parameters": {}, "reasons": [], "needs_choice": False}
    if rule["kind"] != "active_path_resource":
        reject("The rules for this Insight's choice are unavailable.")
    selected = choice.strip().lower()
    if not selected and len(active) == 1:
        selected = next(iter(active))
    legal = selected in active
    return {"parameters": {rule["parameter"]: selected} if legal else {},
            "needs_choice": not legal,
            "reasons": [] if legal else [rule["prompt"] + " Available: " + ", ".join(v.title() for v in sorted(active))]}


_INSIGHT_RULES: dict[str, dict[str, Any]] = {}


def insight_rule(record: dict[str, Any]) -> dict[str, Any]:
    """The compiled acquisition rule of a catalogue Insight, compiled once per process."""
    key = record["canonical_insight_id"]
    if key not in _INSIGHT_RULES:
        _INSIGHT_RULES[key] = compile_insight_stage2_authority(record, key)
    return _INSIGHT_RULES[key]


@lru_cache(maxsize=1)
def requirement_names() -> dict[str, str]:
    from canonical_catalog.service import AUTHORITY_RELATIVE_PATH
    from rule_files import rule_json
    from stage2.ability_changes import published_path_records
    from character_creation.feature_choices import contracts
    from .table_levelup import source
    from .typed_numbers import authority_mechanics

    catalog = rule_json(ROOT / AUTHORITY_RELATIVE_PATH)
    names = {key: row["name"] for key, row in authority_mechanics().items()}
    for row in contracts().values():
        if row.get("pool") == "open_wheels":
            names.update({f"open_wheels#{opt['id']}": opt["name"] for opt in row["options"]})
    for kind in ("aspect", "talent", "insight"):
        names.update({row[f"canonical_{kind}_id"]: row["display_name"] for row in catalog[kind + "s"]})
    for records in (published_path_records(), source().subpaths, source().backgrounds):
        names.update({key: row["display_name"] for key, row in records.items()})
    return names


def need_reason(need: dict[str, Any]) -> str:
    """The requirement in words. An option that stands in the list once for each place it fills is enough by itself."""
    names, count = requirement_names(), need.get("count", 1)

    def label(row: Any) -> str:
        if isinstance(row, str):
            return names[row]
        if "proficiency" in row:
            return row["proficiency"] + " proficiency"
        return "{} {}".format(*next(iter(row.items()))).capitalize()

    options = Counter(map(label, need["any_of"]))
    some = [name for name, places in options.items() if places < count]
    words = [name for name in options if name not in some]
    if some:
        words.append(f"{count} × {some[0]}" if len(some) == 1 else f"{count} of " + ", ".join(some))
    return "Needs " + " or ".join(words) + "."


def training(sheet: dict[str, Any]) -> list[str]:
    """Proficiencies on a finished sheet, including the tool chosen at origin and what the Aspects teach by themselves."""
    from character_creation.feature_choices import trainings

    birth = sheet.get("background_and_origin") or {}
    skills = (sheet.get("ability_scores_and_statistics") or {}).get("skills") or []
    names = [row["skill"] for row in skills if proficiency_rank(row) or row.get("proficient")]
    names.extend((birth.get("background") or {}).get("tool_proficiencies") or [])
    if tool := (birth.get("origin_insight") or {}).get("selected_tool"):
        names.append(tool)
    proficiencies = sheet.get("proficiencies") or {}
    for group in ("skills", "tools", "armor", "weapons"):
        names.extend(proficiencies.get(group) or [])
    names.extend(trainings(sheet.get("aspects_and_talents") or {}))
    if "shield" in granted_tool_keys(names):
        names.append("Shields")
    return names


def standing(sheet: dict[str, Any], *, trained: Iterable[str] | None = None) -> dict[str, Any]:
    """What a character brings to the list of Insights: level, scores, resources, and how often it owns each record."""
    from character_creation.feature_choices import pool

    have, paths = ta.known(sheet), sheet.get("path_and_subpath") or {}
    owned = Counter({*have["paths"], *have["aspects"], *have["talents"]})
    for field in ("subpath_record_ids", "path_feature_record_ids"):
        owned.update(paths.get(field) or [])
    owned.update(f"{pool(key)}#{pick['choice']}" for key, pick in (paths.get("feature_build_choices") or {}).items())
    birth = sheet.get("background_and_origin") or {}
    owned.update(birth[field] for field in ("background_record_id", "origin_record_id") if birth.get(field))
    owned.update(insight_ids(sheet))
    owned.update(granted_tool_keys(training(sheet) if trained is None else list(trained)))
    return {"cl": have["cl"], "scores": ta.current_scores(sheet), "resources": active_resources(sheet), "owned": owned}


def insight_status(record: dict[str, Any], stands: dict[str, Any], *, choice: str = "") -> dict[str, Any]:
    """Whether a character that stands there may take this Insight now, and what it lacks."""
    rule, key = insight_rule(record), record["canonical_insight_id"]
    picked = insight_choice(key, stands["resources"], choice)
    from factory_authoring.path_access import lessons_only
    from .typed_numbers import authority_mechanics
    reasons = picked["reasons"]
    if lessons_only(stands["owned"].keys() & PATHS.keys()) and authority_mechanics().get(key, {}).get("grants_aspect"):
        reasons.append("A keeper with no other Path cannot take an Insight that grants access to an Aspect.")
    if stands["cl"] < rule["minimum_cl"]:
        reasons.append(f"Needs cultivation level {rule['minimum_cl']}.")
    stories = []
    for need in record["prerequisites"]:
        if need_met(need, stands["owned"], stands["scores"]):
            continue
        if "story" in need:
            stories.append(need["story"])
        else:
            reasons.append(need_reason(need))
    maximum = rule["repeatability"]["maximum"]
    if maximum is not None and stands["owned"][key] >= maximum:
        reasons.append("Already known; this Insight cannot be taken again." if maximum == 1 else f"This Insight can be taken only {maximum} times.")
    story = "Needs in the story: " + "; ".join(dict.fromkeys(stories)) + "." if stories else ""
    return {"legal": not reasons, "story": story, "needs_choice": picked["needs_choice"], "parameters": picked["parameters"], "reasons": reasons}


def widen_pools(sheet: dict[str, Any], insight_id: str) -> None:
    """What this Insight adds to a Path's pool: a larger maximum, not a refill."""
    primary = (sheet.get("ability_scores_and_statistics") or {}).get("primary_resource") or {}
    for modifier in insight_resources().get(insight_id, ()):
        pool = next((row for row in primary.get("definitions") or [primary] if row.get("resource_id") == modifier["resource_id"]), None)
        if pool is None:
            continue
        value = evaluate_formula(modifier["formula"]["root"], ta._formula_context(sheet, ta.current_scores(sheet))).value
        if not pool.get("authority_components"):
            pool["authority_components"] = [{k: copy.deepcopy(pool[k]) for k in ("base_formula", "formula_trace", "formula_id") if k in pool}]
        pool["authority_components"].append({"role": "insight_delta", "record_id": insight_id, "base_formula": copy.deepcopy(modifier["formula"]), "value": value})
        field = "max" if "max" in pool else "maximum"
        pool[field] += value
        if primary.get("resource_id") in (None, pool["resource_id"]) and pool is not primary:
            primary["maximum"] = pool[field]


def project(sheet: dict[str, Any], table: dict[str, Any]) -> None:
    """Overlay stored acquisitions onto an already copied sheet, in place."""
    block = sheet.setdefault("aspects_and_talents", {})
    sections = sheet.setdefault("selected_record_sections", {})
    for row in table["insights"]:
        key = row["id"]
        ids = block.setdefault("cultivation_insight_record_ids", [])
        if key not in ids:
            ids.append(key)
        occurrences = block.setdefault("cultivation_insight_occurrences", [])
        occurrences.append({"insight_id": key, "name": row["name"], "gained_at_cl": row["cl"],
                            "choice": row.get("choice", ""), "parameters": copy.deepcopy(row.get("parameters") or {}),
                            "source_note": row["note"],
                            "ability_change_applied": row.get("source") == "level", "acquisition_source": row.get("source") or "campaign"})
        sections.setdefault("insights", []).append(
            {"record_id": key, "display_name": row["name"], "full_description": row["text"],
             "acquisition_cl": row["cl"], "one_line_description": "Gained in play: " + row["note"]})
        widen_pools(sheet, key)
    sheet["immortal_arts"] = [row["design"] for row in table["immortal_arts"]]
    for row in table["immortal_arts"]:
        design = row["design"]
        sections.setdefault("other", []).append(
            {"record_id": immortal.key_of(design), "display_name": design["name"], "subsection": "Immortal Art", "acquisition_cl": row["cl"],
             "full_description": design["idea"], "one_line_description": f"Refined in play: {row['note']}" if row["note"] else ""})
