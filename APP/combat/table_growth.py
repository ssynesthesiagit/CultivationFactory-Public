"""Campaign Insight and Immortal Art entries in the single table growth record.

Acquisition adapters only: combat benefits remain in the Insight compiler and
combat/immortal.py. Non-level Insights never award the level-selection +1.
"""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core import FoundryError
from stage2.insight_authority import compile_insight_stage2_authority, insight_resources
from stage2.formulas import evaluate_formula
from . import immortal, table_advance as ta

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


def insight_choice(record_id: str, sheet: dict[str, Any], choice: str) -> dict[str, Any]:
    """Resolve a typed choice using character-owned options, never a client
    parameter dictionary. A sole legal pool is unambiguous; multiple pools
    require an explicit player choice."""
    rule = choice_rules().get(record_id)
    if rule is None:
        return {"parameters": {}, "reasons": [], "needs_choice": False}
    if rule["kind"] != "active_path_resource":
        reject("The rules for this Insight's choice are unavailable.")
    resource = (sheet.get("ability_scores_and_statistics") or {}).get("primary_resource") or {}
    active = {str(row.get("name") or "").lower() for row in resource.get("definitions") or []}
    active.add(str(resource.get("name") or "").lower())
    active &= {"qi", "stamina", "resonance"}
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


def insight_status(record: dict[str, Any], sheet: dict[str, Any], *, choice: str = "") -> dict[str, Any]:
    """CAT3 minimum, typed prerequisites, repeat maximum and explicit GM boundary.

    CAT3 preserves untyped story prerequisites. They require a recorded GM
    confirmation, never an implicit success. Alternative groups supersede
    duplicate flat relations to their members in the legacy catalogue.
    """
    have = ta.known(sheet)
    raw = record.get("raw_source_record") or {}
    rule = insight_rule(record)
    picked = insight_choice(record["canonical_insight_id"], sheet, choice)
    reasons, manual = list(picked["reasons"]), []
    if not record.get("selectable"):
        reasons.append("This Insight is reference-only, not a selectable Insight.")
    if have["cl"] < rule["minimum_cl"]:
        reasons.append(f"Needs cultivation level {rule['minimum_cl']}.")
    present = set(insight_ids(sheet)) | have["aspects"] | have["talents"] | set(have["paths"])
    paths = sheet.get("path_and_subpath") or {}
    present.update(paths.get("subpath_record_ids") or [])
    for key in ("subpath_record_id", "tradition_record_id"):
        if paths.get(key):
            present.add(paths[key])
    relations = rule["typed_prerequisites"]
    grouped = {key for row in relations if row.get("kind") == "any_of" for key in row.get("value") or []}
    for row in relations:
        target, kind = row.get("target_id"), row.get("kind")
        if kind != "any_of" and target in grouped:
            continue
        if kind == "any_of":
            if not present.intersection(row.get("value") or []):
                reasons.append("Needs one of: " + ", ".join(str(v).split(".")[-1].replace("_", " ") for v in row.get("value") or []))
        elif kind in {"aspect", "path", "talent", "insight", "subpath_or_tradition"}:
            if target not in present:
                reasons.append("Needs " + str(row.get("display_name") or target).split(".")[-1].replace("_", " ").replace("-", " ") + ".")
        else:
            manual.append(str(row.get("raw_text") or row.get("value") or raw.get("prerequisites") or "the printed story prerequisite"))
    # A typed relation list may cover only part of the printed prerequisites.
    # Keep unrepresented clauses behind GM confirmation even in mixed records.
    if raw.get("prerequisites"):
        from character_creation.insight_build_policy import unverified_prerequisites
        manual.extend(unverified_prerequisites({"full_rules_text": raw.get("full_rules_text")}, present))
    count = insight_ids(sheet).count(record["canonical_insight_id"])
    maximum = rule["repeatability"]["maximum"]
    if maximum is not None and count >= maximum:
        reasons.append("Already known; this Insight cannot be taken again." if maximum == 1 else f"This Insight can be taken only {maximum} times.")
    # CAT3 has no typed vocabulary for these authored selections. Require an
    # explicit choice plus GM confirmation of its printed eligibility.
    repeat_text = str(raw.get("repeatable") or "")
    if "choose" in repeat_text.lower():
        if not choice.strip():
            reasons.append("Record the choice required by this Insight: " + repeat_text)
        manual.append("Confirm this choice follows the Insight's printed rule: " + repeat_text)
        previous = (sheet.get("aspects_and_talents") or {}).get("cultivation_insight_occurrences") or []
        # Re-choosing is not itself a distinctness rule: only the printed
        # requirement to choose a different option forbids a duplicate.
        if "choose a different" in repeat_text.casefold() and choice.strip() and any(
            row.get("insight_id") == record["canonical_insight_id"]
            and row.get("choice", "").strip().casefold() == choice.strip().casefold()
            for row in previous
        ):
            reasons.append("Choose a different option for this repeated Insight.")
    return {"legal": not reasons and not manual, "gm": bool(manual) and not reasons,
            "needs_choice": picked["needs_choice"], "parameters": picked["parameters"],
            "reasons": reasons + [f"GM confirmation needed: {v}" for v in manual]}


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
