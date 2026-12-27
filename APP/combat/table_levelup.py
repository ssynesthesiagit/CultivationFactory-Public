"""Guided table advancement, using the creation Path/Stage 2 authority.

Only acquisition/projection belongs here. Features still execute through their
existing combat plug-ins. Levels share ButtonStore's growth document with
campaign gains; undo is last-in-first-out and refuses to discard later gains.
"""
from __future__ import annotations

import copy
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core import FoundryError
import path_keys
from character_creation.path_attainment import native_path_progressions
from non_aspect_authority.service import NonAspectAuthorityService
from non_aspect_authority.subpath_excerpts import resolve_bible, subpath_excerpt
from stage2.ability_changes import published_path_records
from stage2.formulas import evaluate_formula
from proficiency_bonus import proficiency_bonus
from rule_files import rule_json
from character_creation.feature_choices import feature_name, menu as feature_menu, owed, resolve as resolve_feature_choices
from character_creation import feature_choices as build_choices
from . import table_advance as ta
from . import table_foundation
from .ability_checks import proficiency_rank
from .armour import UNARMORED_AC_RULE
from .realm_bands import TOP

ROOT = Path(__file__).resolve().parents[1]
# More Hit Points with each level of a Mythic Realm, beside the hit die and Constitution (Bible, Immortal Arts and Mythic, 04, part 3).
MYTHIC_VITALITY = {"Void": 2, "Dao Lord": 2, "Heavenly Emperor": 4, "Primordial": 4, "Transcendence": 6}


def reject(message: str) -> None:
    raise FoundryError("TABLETOP_LEVEL_NOT_LEGAL", message, status_code=409)


@lru_cache(maxsize=1)
def source() -> NonAspectAuthorityService:
    return NonAspectAuthorityService(root_dir=ROOT)


ACCESS_KINDS = ("primary_method", "phb", "gm")


def _stage2(record: dict[str, Any]) -> dict[str, Any]:
    return record["compatibility"]["factory"]["stage2_authority"]


def _level_add(level: dict[str, Any]) -> dict[str, Any] | None:
    return level.get("add_path") or None


def _add_key(add: dict[str, Any]) -> str | None:
    """The added Path's legal key ability pick, or None while it is missing or not allowed."""
    try:
        return path_keys.checked(add["path_id"], add.get("key_ability") or None)
    except FoundryError:
        return None


def _is_path_key(key: str) -> bool:
    return key in published_path_records() and key.count(".") == 2


def _recorded_primary_method(sheet: dict[str, Any]) -> str:
    from .table_method import primary_id
    return primary_id(sheet)


def _add_problem(sheet: dict[str, Any], add: dict[str, Any], cl: int) -> str:
    """Why this Path cannot be added at this level, or an empty string when it can."""
    pid = add["path_id"]
    if not _is_path_key(pid):
        return "That Path is not a published Path."
    if pid in ta.known(sheet)["paths"]:
        return "The character already possesses this Path."
    access = add.get("access")
    if access not in ACCESS_KINDS:
        return "Record the access source for the new Path: Primary Method grant, Cultivator's Handbook source, or GM override."
    if not str(add.get("source_id") or "").strip():
        return "Name the access source for the new Path."
    recorded = str(add.get("method_id") or _recorded_primary_method(sheet))
    if access == "primary_method" and (not recorded or add["source_id"] != recorded):
        return "The Primary Method grant does not match this character's recorded Primary Method."
    if access == "primary_method" and (sheet.get("method") or {}).get("table_acquired") and not add.get("method_id"):
        from non_aspect_authority.service import COMPACT_TO_CANONICAL
        grants = source().methods[recorded]["explicit_ap_grants"]
        if pid not in {COMPACT_TO_CANONICAL[g["path_id"]] for g in grants if g["grants_attainment_points"]}:
            return "Your Primary Method does not grant future advancement to this Path."
    if access == "gm" and not add.get("confirmed"):
        return "Ask the Game Master to confirm the GM override for the new Path."
    try:
        path_keys.checked(pid, add.get("key_ability") or None)
    except FoundryError as exc:
        return exc.message
    if not 2 <= cl <= TOP:
        return f"A Path can only be added at cultivation level 2 through {TOP}."
    return ""


def _grant_path(out: dict[str, Any], pid: str, cl: int, key_ability: str | None) -> None:
    """Add the Path to the sheet; its row records the key ability picked for it (None only in a preview)."""
    current = list(ta.known(out)["paths"])
    if pid in current:
        return
    identity = out.setdefault("identity", {})
    identity["path_ids"] = current + [pid]
    if not isinstance(identity.get("paths"), list):
        identity["paths"] = []
    row = {"path_id": pid, "display_name": published_path_records()[pid]["display_name"], "effective_cl": cl, **({"key_ability": key_ability} if key_ability else {})}
    identity["paths"].append(row)
    block = out.get("path_and_subpath")
    if isinstance(block, dict) and isinstance(block.get("path_record_ids"), list):
        block["path_record_ids"] = current + [pid]
        block["paths"] = [*(block.get("paths") or []), dict(row)]


def _catch_up_entry(record: dict[str, Any], cl: int) -> dict[str, Any]:
    """A Path added at cl takes its core features from CL1 through cl."""
    ids: list[str] = []
    for level in range(1, cl + 1):
        for key in native_path_progressions([record], level)[0]["automatic_feature_record_ids"]:
            if key not in ids:
                ids.append(key)
    return {**native_path_progressions([record], cl)[0], "automatic_feature_record_ids": ids}


def authority(sheet: dict[str, Any], cl: int, add: str = "") -> dict[str, Any]:
    paths = list(dict.fromkeys(ta.known(sheet)["paths"] + ([add] if add else [])))
    records = [published_path_records()[key] for key in paths if key in published_path_records()]
    if not paths or len(records) != len(paths) or not 2 <= cl <= TOP:
        reject(f"Level up needs a published Path and a next cultivation level from 2 through {TOP}.")
    entries = [_catch_up_entry(record, cl) if pid == add else native_path_progressions([record], cl)[0]
               for pid, record in zip(paths, records)]
    entries.sort(key=lambda entry: entry["path_id"])
    milestones: list[dict[str, Any]] = []
    seen: set = set()
    for pid, record in zip(paths, records):
        for row in _stage2(record)["required_milestones"]:
            if row["cl"] == cl or (pid == add and row["feature_kind"] == "subpath_selection" and row["cl"] <= cl):
                # One ASI/Insight per character level, however many Paths share it.
                key = ("advancement", cl) if row["feature_kind"] == "advancement_choice" else (pid, row["feature_kind"], row["cl"])
                if key not in seen:
                    seen.add(key)
                    milestones.append(row)
    return {"entries": entries, "milestones": milestones, "path_records": records}


def entered_subpaths(sheet: dict[str, Any]) -> dict[str, str]:
    block = sheet.get("path_and_subpath") or {}
    ids = list(block.get("subpath_record_ids") or [])
    ids += [block[key] for key in ("subpath_record_id", "tradition_record_id") if block.get(key)]
    return {source().subpaths[key]["owning_path_id"]: key for key in ids if key in source().subpaths}


def _dedupe_features(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    kept, dropped, seen = [], [], set()
    for row in rows:
        key = row.get("shared_rule_id") or row["canonical_id"]
        if key in seen:
            # The first-listed copy is kept; both Paths describe the same rule.
            dropped.append(f"{row['display_name']} is granted once; the duplicate from another Path is not added again.")
            continue
        seen.add(key)
        kept.append(row)
    return kept, dropped


def _held_shared_keys(sheet: dict[str, Any], add: str) -> set[str]:
    """Shared rule keys already granted by the Paths the character holds, other than the Path being added."""
    granted = set((sheet.get("path_and_subpath") or {}).get("path_feature_record_ids") or [])
    keys: set[str] = set()
    for pid in ta.known(sheet)["paths"]:
        if pid == add or pid not in published_path_records():
            continue
        for row in _stage2(published_path_records()[pid])["features"]:
            if row["canonical_id"] in granted:
                keys.add(row.get("shared_rule_id") or row["canonical_id"])
    return keys


def _feature_text(key: str) -> str:
    """Printed feature text from the pinned Bible reader, or an empty string."""
    text = subpath_excerpt(key)
    if text:
        return text
    resolved = resolve_bible(key, "")
    return resolved[0] if resolved else ""


def _feature_rows(sheet: dict[str, Any], cl: int, selected: dict[str, str], add: str = "",
                  notes: list[str] | None = None) -> list[dict[str, Any]]:
    plan = authority(sheet, cl, add)
    held = _held_shared_keys(sheet, add)
    rows = []
    for entry in plan["entries"]:
        by_id = {row["canonical_id"]: row for row in _stage2(published_path_records()[entry["path_id"]])["features"]}
        fresh = [by_id[key] for key in entry["automatic_feature_record_ids"]]
        if entry["path_id"] == add:
            # A Path added later catches up on core features; one shared rule another Path already granted is not granted twice.
            for row in fresh:
                key = row.get("shared_rule_id") or row["canonical_id"]
                if key in held and notes is not None:
                    notes.append(f"{row['display_name']} is granted once; the copy from the added Path is not added again.")
            fresh = [row for row in fresh if (row.get("shared_rule_id") or row["canonical_id"]) not in held]
        rows += fresh
    for key in selected.values():
        subpath = source().subpaths[key]
        if subpath["owning_path_id"] == add:
            rows += [row for row in subpath["feature_progression"] if row["granted_at_cl"] <= cl]
        else:
            rows += [row for row in subpath["feature_progression"] if row["granted_at_cl"] == cl]
    kept, dropped = _dedupe_features(rows)
    if notes is not None:
        notes.extend(dropped)
    return kept


def advance_sheet(sheet: dict[str, Any], levels: list[dict[str, Any]], *, preview: bool = False) -> dict[str, Any]:
    """Reproject level-derived values from the sealed baseline; no saved totals.

    Formula components preserve fixed equipment/Method/Foundation additions and
    resource deficits. HP uses the same fixed later-level formula as Stage 2.
    """
    if not levels:
        return sheet
    out = ta.copy_to_write(sheet)
    scores = ta.current_scores(out)
    for level in levels:
        residual_ac = ta.unrelated_ac_bonus(out)
        old = ta._formula_context(out, scores)
        cl = level.get("cl")
        if type(cl) is not int or cl != old["cl"] + 1:
            reject("Recorded levels must follow one another without gaps.")
        add = _level_add(level)
        if add:
            # Access is required to commit; a preview may still show the Path's options.
            problem = "" if preview else _add_problem(out, add, cl)
            if problem:
                reject(problem)
            _grant_path(out, add["path_id"], cl, _add_key(add))
        pid = add["path_id"] if add else ""
        plan = authority(out, cl, pid)
        selected = entered_subpaths(out)
        selected.update(level.get("subpaths") or {})
        if any(key not in source().subpaths or source().subpaths[key]["owning_path_id"] not in ta.known(out)["paths"]
               for key in selected.values()):
            reject("A recorded Subpath does not belong to this Path.")
        identity = out.setdefault("identity", {})
        identity.update(cultivation_level=cl, proficiency_bonus=proficiency_bonus(cl), realm=ta.realm_of(cl), realm_display=f"{ta.realm_of(cl)} Realm")
        for row in identity.get("paths") or []:
            if row.get("path_id") in ta.known(out)["paths"]:
                row["effective_cl"] = cl
                if "path_cl" in row:
                    row["path_cl"] = cl
                if "cultivation_level" in row:
                    row["cultivation_level"] = cl
        # Every possessed Path carries the same level; the sheet reads this vector for attainment.
        identity.setdefault("path_levels", {})
        if isinstance(identity["path_levels"], dict):
            for owned in ta.known(out)["paths"]:
                identity["path_levels"][owned] = cl
        context = ta._formula_context(out, scores)
        block = out.setdefault("ability_scores_and_statistics", {})
        path_auths = [row["compatibility"]["factory"]["stage2_authority"] for row in plan["path_records"]]
        hp_auth = max(path_auths, key=lambda a: evaluate_formula(a["hp_level1_formula"]["root"], context).value)
        hp_result = evaluate_formula(hp_auth["hp_later_formula"]["root"], context)
        gain = max(1, hp_result.value) + MYTHIC_VITALITY.get(ta.realm_of(cl), 0)
        hp = block.setdefault("hit_points", {})
        hp["maximum"] = int(hp.get("maximum") or 0) + gain
        if isinstance(hp.get("build_state_current"), int):
            hp["build_state_current"] += gain
        hp.setdefault("progression", {}).setdefault("levels", []).append(
            {"cl": cl, "gain": gain, "maximum": hp["maximum"], "formula_trace": hp_result.trace})
        ta._recompute_resources(block, old, context)
        if ta.realm_of(cl) in MYTHIC_VITALITY and ta.realm_of(cl) != ta.realm_of(cl - 1):  # each Mythic Realm widens every pool by 2
            primary = block.get("primary_resource") or {}
            for pool in [primary, *(primary.get("definitions") or [])]:
                for field in ("max", "maximum", "current", "build_state_current"):
                    ta._bump(pool, field, 2)
        delta_pb = context["pb"] - old["pb"]
        if delta_pb:
            for field in ("technique_attack_bonus", "technique_save_dc"):
                ta._bump(block, field, delta_pb)
            for skill in block.get("skills") or []:
                if skill.get("proficient") or skill.get("proficiency"):
                    ta._bump(skill, "bonus", delta_pb * (proficiency_rank(skill) or 1))
            declared = block.get("saving_throw_proficiencies") or []
            saves = block.get("saving_throws")
            if isinstance(saves, dict):
                for ability in declared:
                    if ability in saves:
                        saves[ability] += delta_pb
            elif isinstance(saves, list):
                for row in saves:
                    if row.get("proficient") or row.get("ability") in declared:
                        ta._bump(row, "bonus", delta_pb)
        paths = out.setdefault("path_and_subpath", {})
        paths["subpath_record_ids"] = list(selected.values())
        if len(selected) == 1:
            paths["subpath_record_id"] = next(iter(selected.values()))
        notes: list[str] = []
        rows = _feature_rows(out, cl, selected, pid, notes)
        # Replay of a stored level: a level written before the choice existed has no pick, so it is not required here.
        # prepare() still requires every pick for a new level before it is saved.
        build = {} if preview else resolve_feature_choices(rows, level.get("feature_choices") or {}, required=False)
        paths.setdefault("duplicate_feature_notes", []).extend(notes)
        paths.setdefault("feature_build_choices", {}).update(build)
        feature_ids = paths.setdefault("path_feature_record_ids", [])
        occurrences = paths.setdefault("earned_feature_occurrences", [])
        sections = out.setdefault("selected_record_sections", {}).setdefault("path_features", [])
        for row in rows:
            key = row["canonical_id"]
            if key not in feature_ids:
                feature_ids.append(key)
            occurrences.append({"feature_id": key, "effective_cl": cl, "acquisition_source": "level"})
            sections.append({"record_id": key, "display_name": row["display_name"], "acquisition_cl": cl,
                             "full_description": _feature_text(key)})
        # Keep the native Path level vector and the creator's representative
        # path_progression_by_cl in the same shape as creation.
        paths.setdefault("path_progression_by_cl", {})[str(cl)] = plan["entries"][0]["path_id"]
        paths.setdefault("path_progression_entries_by_cl", {})[str(cl)] = [e["path_id"] for e in plan["entries"]]
        for key in ("path_levels", "path_attainment"):
            if isinstance(paths.get(key), dict):
                for owned in ta.known(out)["paths"]:
                    paths[key][owned] = cl
        armor = block.get("armor_class")
        if isinstance(armor, dict):
            # Existing AC alternatives and newly acquired passive AC features
            # are resolved by the same typed projector used during creation.
            from projector.path_feature_statistics import resolve_armor_class
            pack = rule_json(ROOT / "authority/Tianxia_Core_Character_Baseline_Authority_Pack_R1.json")
            baseline = next(row for row in pack["rules"] if row["rule_id"] == UNARMORED_AC_RULE["rule_id"])
            result = evaluate_formula(baseline["formula"]["root"], context)
            resolved = resolve_armor_class(ta._path_statistic_formulas(), feature_ids,
                baseline_rule=baseline, baseline_value=result.value, baseline_trace=result.trace, context=context)
            armor.update(base_value=resolved["ac_base"], value=resolved["ac_active"] + residual_ac,
                         formula_trace=resolved["ac_generation"]["trace"], generation=resolved["ac_generation"])
        if level.get("foundation"):
            table_foundation.install(out, level["foundation"], cl)
        table_foundation.project(out)
    return out


def pending_feature_choices(sheet: dict[str, Any]) -> list[dict[str, Any]]:
    """Owned features that take a build pick but have none recorded (gained before the pick existed). The options are
    the level-up ones; the pick is recorded through the table's feature-pick action (TabletopService.set_feature_picks)."""
    return feature_menu([{"canonical_id": key, "display_name": feature_name(key)}
                         for key in owed(sheet)], _built(sheet))


def _built(sheet: dict[str, Any]) -> dict[str, Any]:
    return (sheet.get("path_and_subpath") or {}).get("feature_build_choices") or {}


def built_levels(sheet: dict[str, Any]) -> list[dict[str, Any]]:
    """What each level gave while the character was built, in the shape of the levels gained at the table."""
    records = sheet["selected_record_sections"]
    names = {row["record_id"]: row["display_name"] for kind in ("talents", "background_talent") for row in records.get(kind) or []}
    rows, before = [], None
    for level in sheet["advancement_history"]["levels"]:
        after = level["ability_scores_after"]
        rows.append({"cl": level["cl"], "features": [{"name": row["display_name"]} for row in level["earned_feature_occurrences"]],
                     "talents": [{"name": names[key]} for key in level["talent_record_ids_gained"]],
                     "scores": [f"{key} {before[key]} to {value}" for key, value in after.items() if before and before[key] != value],
                     "hit_points": level["hp"]["max_after_level"]})
        before = after
    return rows


def gained_levels(saved: dict[str, Any]) -> list[dict[str, Any]]:
    """The levels gained since the character was built, without what undo needs."""
    return [{key: value for key, value in row.items() if key not in ("before", "after_key")} for row in saved["levels"]]


def undo(saved: dict[str, Any]) -> dict[str, Any]:
    if not saved["levels"]:
        reject("There is no table level to undo.")
    last = saved["levels"][-1]
    current = ta.overlay_key({key: value for key, value in saved.items() if key != "levels"})
    if current != last["after_key"]:
        later_answers = [row for row in saved["feature_choices"] if row not in last["before"].get("feature_choices", [])]
        if later_answers:
            names = "; ".join(build_choices.answer_label(row) for row in later_answers)
            reject("Remove the learning choices recorded after this level in Grow → Added at the table first: "
                   + names + ". Undo will not discard recorded choices.")
        reject("Remove the gains or score changes recorded after this level first. Undo will not discard campaign gains.")
    # Notes and a strained Foundation are not part of the level; keep both as they are now.
    return {**copy.deepcopy(last["before"]), "notes": copy.deepcopy(saved["notes"]), "foundation_status": saved["foundation_status"], "levels": copy.deepcopy(saved["levels"][:-1])}
