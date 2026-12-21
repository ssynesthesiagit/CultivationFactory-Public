"""Immortal Art sources shared by every Subpath of the three native Paths.

These adapters authenticate native P2A features separately from P2B Subpath
children. They grant no acquisition: callers must prove the locked Path and
its causal progression. Existing Subpath constructions retain their identities.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from app.core import FoundryError, canonical_json, sha256_bytes, sha256_json
from .sources import bible_provenance, dao_aspect_section, native_source_catalog, published_section

NATIVE_COMMITMENT_KIND = "native_path_progression_commitment_v1"
_APP = Path(__file__).resolve().parents[2]
NATIVE_SOURCE_IDS = tuple(native_source_catalog(_APP)["features"])


def _invalid(message: str, **details: Any) -> FoundryError:
    return FoundryError("IMMORTAL_ART_NATIVE_SOURCE_INVALID", message, details=details, status_code=409)


def native_feature_hash(parent_id: str, parent_hash: str, feature: Mapping[str, Any]) -> str:
    if (not isinstance(parent_id, str) or not isinstance(parent_hash, str)
            or len(parent_hash) != 64 or any(c not in "0123456789abcdef" for c in parent_hash)
            or not isinstance(feature, Mapping)):
        raise _invalid("A native feature requires an exact parent commitment.")
    return sha256_json({"schema": NATIVE_COMMITMENT_KIND, "parent_record_id": parent_id,
                        "parent_record_hash": parent_hash, "feature": dict(feature)})


def native_placeholder_surface(source: Mapping[str, Any], action: Mapping[str, Any]) -> dict[str, Any]:
    """Exclude authenticated Bible quotations from the authored-action placeholder check."""
    fid = source.get("record_id", "")
    expected = native_source_catalog(_APP)["features"].get(fid)
    snapshot = (source.get("progression") or {}).get("feature_snapshot") or {}
    if expected is None or snapshot != expected:
        raise _invalid("The quoted native feature is not the pinned complete source.")
    quoted = published_section(None, expected["source"])
    mechanics = action.get("source_mechanics") or {}
    procedure = action.get("normalized_procedure")
    if (not quoted or source.get("published_text") != quoted or mechanics.get("published_section") != quoted
            or not isinstance(procedure, list) or len(procedure) != 1
            or procedure[0].strip() != quoted.strip()):
        raise _invalid("Native source quotations must retain the entire authenticated section.")
    result = deepcopy(dict(action))
    result["source_mechanics"].pop("published_section")
    result["normalized_procedure"] = []
    if isinstance(result.get("effect"), dict) and result["effect"].get("text") == quoted:
        result["effect"].pop("text")
    return result


def native_feature_snapshot(root_dir: Path, factory_root: Path | None, feature_id: str) -> dict[str, Any]:
    """Read the build-time snapshot of the authenticated grant and Bible section."""
    feature = native_source_catalog(root_dir)["features"].get(feature_id)
    if feature is None:
        raise _invalid("No complete native source adapter is registered.", feature_id=feature_id)
    return deepcopy(feature)


def _action(feature: Mapping[str, Any], path_cl: int) -> dict[str, Any]:
    fid = feature["canonical_id"]
    text = published_section(None, feature["source"])
    if not text:
        raise _invalid("The native action has no authenticated quotation.", feature_id=fid)
    raw = deepcopy(feature["action"])
    # The printed Bible passage is the only effect text; typed values from the profile stay beside it.
    raw["effect"] = {**(raw.get("effect") or {}), "text": text}
    for level, cost in raw.pop("cost_from_cl", {}).items():
        if path_cl >= int(level):
            raw["resource_cost"] = cost
    if area := raw.pop("scaled_area", None):
        bands = area["size_ft_by_cl"]
        size = next((feet for low, _, feet in reversed(bands) if path_cl >= low), bands[0][2])
        raw["area"] = f"{size}-foot {area['shape']} originating from you"
    return {
        "activation": raw["action_type"].title(), "trigger": "on activation", "trigger_frequency": "once per activation",
        "save_or_check": "none", "attack_roll": "none", "dc_basis": "none", "area": None,
        "success": "Resolve the complete published native procedure and its printed result bands.",
        "failure": "Apply the complete published native failure and immunity rules.",
        "success_by_5": "none", "failure_by_5": "none",
        "counterplay": "Preserve all source target, immunity, concealment and suppression restrictions.",
        "cleanup": "End the native effect at its printed duration; Factor layers track their own printed durations.",
        **raw,
        "source_tags": feature["tags"],
        "normalized_procedure": [text], "cross_references": [row["dependency_id"] for row in feature["dependencies"]],
        "source_mechanics": {"feature_id": fid, "published_section": text, "owning_path_cl": path_cl},
    }


def native_source_row(root_dir: Path, factory_root: Path | None, *, feature_id: str,
                      parent_record: Mapping[str, Any], owning_path_cl: int,
                      construction_cl: int) -> dict[str, Any]:
    feature = native_feature_snapshot(root_dir, factory_root, feature_id)
    pid = feature["native_authority"]["owner_path_id"]
    grant = feature["granted_at_cl"]
    if (parent_record.get("record_id") != pid or parent_record.get("content_type") != "path"
            or type(owning_path_cl) is not int or grant > owning_path_cl or grant > construction_cl):
        raise _invalid("The source must be attained by its exact acquired native Path.", feature_id=feature_id)
    authority = ((parent_record.get("compatibility") or {}).get("factory") or {}).get("stage2_authority") or {}
    grant_ids = (authority.get("progression_by_cl", {}).get(str(grant)) or {}).get("feature_record_ids") or []
    if feature_id not in grant_ids:
        raise _invalid("The locked Path progression does not grant this native feature.", feature_id=feature_id)
    return _source_from_feature(feature, parent_record["record_hash"], owning_path_cl)


def _source_from_feature(feature: Mapping[str, Any], parent_hash: str, path_cl: int) -> dict[str, Any]:
    fid = feature["canonical_id"]
    pid = feature["native_authority"]["owner_path_id"]
    child_hash = native_feature_hash(pid, parent_hash, feature)
    grant, source = feature["granted_at_cl"], feature["source"]
    factor = feature["factor"]
    progression = {"feature_record_id": fid, "parent_record_id": pid, "parent_record_hash": parent_hash,
        "owning_path_id": pid, "parent_path_id": pid, "granted_at_cl": grant,
        "source": deepcopy(source), "feature_snapshot": deepcopy(feature),
        "feature_record_hash_kind": NATIVE_COMMITMENT_KIND}
    action = _action(feature, path_cl)
    return {"record_id": fid, "record_hash": child_hash, "feature_record_hash_kind": NATIVE_COMMITMENT_KIND,
        "display_name": feature["display_name"], "content_type": "path_feature", "acquired": True,
        "acquired_at_cl": grant, "owning_path_id": pid, "path_id": pid,
        "source_package_id": pid, "source": {k: source[k] for k in ("source_id", "path", "anchor", "source_hash")},
        "source_tags": deepcopy(feature["tags"]), "supported_factor_ids": [factor], "credible_bridges": [],
        "progression": progression, "action_surface": action, "published_text": action["source_mechanics"]["published_section"],
        "acquisition": {"kind": "native_path_feature", "parent_record_id": pid, "parent_record_hash": parent_hash,
            "feature_record_id": fid, "feature_record_hash": child_hash, "acquired_at_cl": grant},
        "factor_adapters": {factor: {"source_record_id": fid, "source_record_hash": child_hash,
            "parent_record_id": pid, "parent_record_hash": parent_hash, "source_section_sha256": source["section_sha256"]}},
        "source_dependencies": deepcopy(feature["dependencies"])}


def validate_native_source(root_dir: Path, factory_root: Path | None, source: Mapping[str, Any], path_cl: int) -> None:
    """Re-derive mechanics as well as commitments; self-consistent edits fail."""
    from .immortal_art import _normalize_source

    feature = native_feature_snapshot(root_dir, factory_root, source.get("record_id", ""))
    progression = source.get("progression") or {}
    expected = _source_from_feature(feature, progression.get("parent_record_hash"), path_cl)
    normalized = _normalize_source(expected, 0, path_kind=feature["native_authority"]["owner_path_id"].split(".")[-1],
                                   target_cl=path_cl, owning_path_cl=path_cl)
    if canonical_json(source) != canonical_json(normalized):
        raise _invalid("The complete native source differs from independently re-derived authority.")


def native_factor_application(aspect: Mapping[str, Any], factor: Mapping[str, Any],
                              source: Mapping[str, Any], base: Mapping[str, Any]) -> dict[str, Any]:
    fid = source.get("record_id", "")
    spec = native_source_catalog(_APP)["features"].get(fid)
    binding = (source.get("factor_adapters") or {}).get(factor["factor_id"]) or {}
    if (spec is None or factor["factor_id"] != spec["factor"]
            or binding.get("source_record_id") != fid or binding.get("source_record_hash") != source.get("record_hash")):
        raise _invalid("The native source does not authenticate this Factor.")
    # Include definitions and counterplay, not just a table cell referring to
    # an undefined Package or Fettered Movement. These come from the pinned
    # Bible Dao Divinity sections for the selected Aspect.
    bible_headings = {
        "temporary_hp_fortification": ("2. Defined Terms", "3. Shared Fortification Chassis", "4.1 Temporary HP Fortification"),
        "speed_reduction": ("3. Defined Terms", "4.1 Fettered Movement"),
        "detect_presence": ("4.1 Detect Presence",),
    }
    headings = bible_headings.get(factor["factor_id"])
    if headings is None:
        raise _invalid("The native source factor has no pinned Bible section.", factor_id=factor["factor_id"])
    display_name = str(aspect.get("display_name") or "")
    try:
        picked = [dao_aspect_section(display_name, heading) for heading in headings]
    except (KeyError, ValueError) as exc:
        raise _invalid("The native source factor has no pinned Bible section.", factor_id=factor["factor_id"], aspect=display_name) from exc
    rules = "\n\n".join(section.text for section in picked)
    rules_sha256 = sha256_bytes(rules.encode("utf-8"))
    aspect_source = aspect.get("source") if isinstance(aspect.get("source"), Mapping) else {}
    aspect_source_id = aspect_source.get("source_id")
    factor_source = bible_provenance(picked[0], aspect_source_id if isinstance(aspect_source_id, str) else None)
    factor_source.update({"line_end": picked[-1].line_end, "section_sha256": rules_sha256})
    start, end = picked[0].line_start, picked[-1].line_end
    refinements = {
        "temporary_hp_fortification": {"temporary_hp": "PBd6", "duration": "1 minute", "stacking": "Does not stack with the same source", "cleanup": "Ends when depleted, dispelled or expired"},
        "speed_reduction": {"binding_save": "Strength saving throw against art save DC", "failed_save": "Speed reduced by 10 feet × PB for 1 minute", "failure_by_5": "Speed becomes 0 until start of binder's next turn", "successful_save": "No additional Speed reduction", "counterplay": "Action Break Attempt against Binding DC; retain the published suppression/break result bands"},
        "detect_presence": {"category": "ordinary spiritual afflictions listed by Soul Gaze on its legal target", "check": "Revelation Check against highest relevant DC", "success": "Whether at least one legal affliction is present", "success_by_5": "Rough number or strongest presence category", "success_by_10": "Strongest source category", "duration": "Instantaneous information; no continuing tracking"},
    }
    factor_rules = {"source": factor_source, "line_start": start, "line_end": end,
                    "text": rules, "sha256": rules_sha256}
    return {**deepcopy(dict(base)), "mode": "native_path_source_factor_v1",
        "factor_rules": factor_rules,
        "effective_effect": {"base_source_effect": deepcopy(source["action_surface"]["effect"]),
            "factor_chassis": factor["mechanical_chassis"], "factor_refinement": {**refinements[factor["factor_id"]], **spec["factor_effect"]},
            "factor_rules": deepcopy(factor_rules)},
        "source_specific_mechanics": deepcopy(source["action_surface"]["source_mechanics"])}
