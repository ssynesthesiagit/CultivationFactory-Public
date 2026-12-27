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


def _hit_die(paths: list[str], context: dict[str, Any]) -> tuple[int, int]:
    """Hit points of the largest Hit Die among these Paths: at the first level, and at each later one."""
    return max((evaluate_formula(rules["hp_level1_formula"]["root"], context).value, evaluate_formula(rules["hp_later_formula"]["root"], context).value)
               for rules in (_stage2(published_path_records()[pid]) for pid in paths))


def _grant_path(out: dict[str, Any], pid: str, cl: int, key_ability: str | None) -> None:
    """Initiate a Path: it stands at level 0 and rises from there. Its row records the key ability picked for it (None
    only in a preview). ``cl``: the character's level, whose hit points move to a larger Hit Die at once."""
    current = list(ta.known(out)["paths"])
    if pid in current:
        return
    identity = out.setdefault("identity", {})
    identity["path_ids"] = current + [pid]
    if not isinstance(identity.get("paths"), list):
        identity["paths"] = []
    row = {"path_id": pid, "display_name": published_path_records()[pid]["display_name"], "effective_cl": 0, **({"key_ability": key_ability} if key_ability else {})}
    identity["paths"].append(row)
    identity["path_levels"] = {**ta.path_levels({**out, "identity": {**identity, "path_ids": current}}), pid: 0}
    block = out.get("path_and_subpath")
    if isinstance(block, dict) and isinstance(block.get("path_record_ids"), list):
        block["path_record_ids"] = current + [pid]
        block["paths"] = [*(block.get("paths") or []), dict(row)]
    context = ta._formula_context(out, ta.current_scores(out))
    old, new = _hit_die(current, context), _hit_die([*current, pid], context)
    _add_hit_points(out, new[0] - old[0] + (cl - 1) * (new[1] - old[1]))
    pools = ta.path_pools([pid], _recorded_primary_method(out), context)
    for pool in pools:  # as wide as if the Path had been there through the Mythic Realms before
        for field in ("max", "current"):
            pool[field] += 2 * len({ta.realm_of(level) for level in range(1, cl + 1)} & {*MYTHIC_VITALITY})
    out["ability_scores_and_statistics"]["primary_resource"]["definitions"] += pools


def _add_hit_points(out: dict[str, Any], gain: int) -> dict[str, Any]:
    hp = out["ability_scores_and_statistics"].setdefault("hit_points", {})
    hp["maximum"] = int(hp.get("maximum") or 0) + gain
    if isinstance(hp.get("build_state_current"), int):
        hp["build_state_current"] += gain
    return hp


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


def _held_shared_keys(sheet: dict[str, Any], rising: str) -> set[str]:
    """Shared rule keys already granted by the character's other Paths."""
    granted = set((sheet.get("path_and_subpath") or {}).get("path_feature_record_ids") or [])
    keys: set[str] = set()
    for pid in ta.known(sheet)["paths"]:
        if pid == rising:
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


def _feature_rows(sheet: dict[str, Any], before: dict[str, int], after: dict[str, int], subpaths: dict[str, str],
                  notes: list[str]) -> list[dict[str, Any]]:
    """What the Paths and their Subpaths bring on the way from their levels before to those after. A rule that two Paths
    share is granted once."""
    rows = []
    for pid in sorted(after):
        record, risen = published_path_records()[pid], range(before[pid] + 1, after[pid] + 1)
        by_id, held = {row["canonical_id"]: row for row in _stage2(record)["features"]}, _held_shared_keys(sheet, pid)
        for level in risen:
            for row in (by_id[key] for key in native_path_progressions([record], level)[0]["automatic_feature_record_ids"]):
                if (row.get("shared_rule_id") or row["canonical_id"]) in held:
                    notes.append(f"{row['display_name']} is granted once; the copy from another Path is not added again.")
                else:
                    rows.append(row)
        if pid in subpaths:
            since = before[pid] if pid in entered_subpaths(sheet) else 0
            rows += [row for row in source().subpaths[subpaths[pid]]["feature_progression"] if since < row["granted_at_cl"] <= after[pid]]
    kept, dropped = _dedupe_features(rows)
    notes.extend(dropped)
    return kept


def advance_sheet(sheet: dict[str, Any], levels: list[dict[str, Any]]) -> dict[str, Any]:
    """The sheet with these levels on it, reckoned anew from the one it began with.

    A row says the character's level after it (``cl``); ``path_levels`` that of each Path, where they do not all stand there;
    ``add_path`` initiates one. Hit points, proficiency and Mythic Realms come with the character's level, features, Subpath
    and pool with the Path's. Formula components keep what equipment, Method and Foundation add, and what is spent.
    """
    if not levels:
        return sheet
    out = ta.copy_to_write(sheet)
    scores = ta.current_scores(out)
    for level in levels:
        cl, stood = level["cl"], ta.known(out)["cl"]
        if cl not in (stood, stood + 1):
            reject("Recorded levels must follow one another without gaps.")
        residual_ac = ta.unrelated_ac_bonus(out)
        add = _level_add(level)
        if add:
            problem = _add_problem(out, add, cl)
            if problem:
                reject(problem)
            _grant_path(out, add["path_id"], stood, _add_key(add))
        old = ta._formula_context(out, scores)
        before, after = old["path_levels"], level.get("path_levels") or dict.fromkeys(old["path_levels"], cl)
        selected = {**entered_subpaths(out), **(level.get("subpaths") or {})}
        if any(key not in source().subpaths or source().subpaths[key]["owning_path_id"] not in after for key in selected.values()):
            reject("A recorded Subpath does not belong to this Path.")
        notes: list[str] = []
        rows = _feature_rows(out, before, after, selected, notes)
        identity = out.setdefault("identity", {})
        identity.update(cultivation_level=cl, proficiency_bonus=proficiency_bonus(cl), realm=ta.realm_of(cl), realm_display=f"{ta.realm_of(cl)} Realm", path_levels=dict(after))
        for row in [*(identity.get("paths") or []), *((out.get("path_and_subpath") or {}).get("paths") or [])]:
            row["effective_cl"] = after.get(row.get("path_id"), cl)
        context = ta._formula_context(out, scores)
        block = out.setdefault("ability_scores_and_statistics", {})
        if cl > stood:
            gain = max(1, _hit_die([*after], context)[1]) + MYTHIC_VITALITY.get(ta.realm_of(cl), 0)
            hp = _add_hit_points(out, gain)
            hp.setdefault("progression", {}).setdefault("levels", []).append({"cl": cl, "gain": gain, "maximum": hp["maximum"]})
        ta._recompute_resources(block, old, context)
        if ta.realm_of(cl) in MYTHIC_VITALITY and ta.realm_of(cl) != ta.realm_of(stood):  # each Mythic Realm widens every pool by 2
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
        build = resolve_feature_choices(rows, level.get("feature_choices") or {}, required=False)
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


def features_of_lower_paths(sheet: dict[str, Any]) -> dict[str, int]:
    """The features of the Paths that stand lower than the character, each with the level of its Path: it goes by that."""
    schools, cl = entered_subpaths(sheet), ta.known(sheet)["cl"]
    return {row["canonical_id"]: level for pid, level in ta.path_levels(sheet).items() if level < cl
            for row in [*_stage2(published_path_records()[pid])["features"], *(source().subpaths[schools[pid]]["feature_progression"] if pid in schools else ())]}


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
