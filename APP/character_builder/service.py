from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any

from app.core import CORE_PACK_ID, Database, FoundryError
from app.power_band import DEFAULT_POWER_BAND
from catalog.coverage import Stage1CatalogCoverageService
from catalog.service import CatalogService, _exact_pack_version_matches, current_core_pack
from canonical_catalog import CanonicalCatalogAuthorityService
from content_packs.service import ContentPackManager
from project_store.service import BUILDER_DEFAULT_LOCK_SOURCE, ProjectStore
from non_aspect_authority import NonAspectAuthorityService
from non_aspect_authority.service import _TRUSTED_INITIAL_CREATION_BOUNDARY
from non_aspect_authority.foundation_mechanics import INITIAL_FOUNDATION_MECHANICS_POLICY
from app.foundation_cl_gate import refuse_foundation_below_acquisition_cl
from path_method_authority import (
    CANONICAL_PATH_IDS,
    compatibility_envelope,
    canonicalize_path_ids,
    method_path_compatibility,
    no_compatible_method_error,
)
from character_builder.insight_authority import classify_insight_authority, resolve_insight_occurrences
from catalog_choice_authority import (
    CATALOG_GRANT_ORIGIN_EXPLICIT,
    CATALOG_GRANT_ORIGIN_FIELD,
    CATALOG_GRANT_ORIGIN_PROJECTION,
    COMMITTED_CATALOG_CHOICE_FIELD,
)

ABILITY_ORDER = ("STR", "DEX", "CON", "INT", "WIS", "CHA")
POINT_BUY_COSTS = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
POINT_BUY_BUDGET = 27

CATEGORY_CONFIG: tuple[dict[str, Any], ...] = (
    {"slot_id": "path_choice", "label": "Advancing Path Requirements", "kind": "multi", "max": 3},
    # A character may bind one Subpath/Tradition to each selected Path.  The
    # owner surface and the Stage 1 envelope both preserve this as an ordered
    # multi-selection; the per-Path uniqueness rule is checked below rather
    # than collapsing the selection to one global "primary" Subpath.
    {"slot_id": "subpath_choice", "label": "Subpaths or Traditions", "kind": "multi", "max": 3},
    {"slot_id": "background_choice", "label": "Background", "kind": "single", "max": 1},
    {"slot_id": "background_aspect_choice", "label": "Background Aspect", "kind": "single", "max": 1},
    {"slot_id": "background_talent_choice", "label": "Background Talent", "kind": "single", "max": 1},
    {"slot_id": "origin_insight_choice", "label": "Origin Insight", "kind": "single", "max": 1},
    {"slot_id": "method_choice", "label": "Cultivation Method", "kind": "single", "max": 1},
    {"slot_id": "foundation_choice", "label": "Foundation", "kind": "single", "max": 1},
    # Planning preferences are ordered hints, not an acquisition budget.  The
    # authoritative catalog and Stage 2 legal budget control actual Aspect
    # acquisitions; this surface must not impose an arbitrary fixed count.
    {"slot_id": "aspect_priorities", "label": "Additional Aspects", "kind": "multiple", "max": None},
    {"slot_id": "advancement_skeleton", "label": "Talent Priorities", "kind": "multiple", "max": None},
    {"slot_id": "insight_priorities", "label": "Additional Insights", "kind": "multiple", "max": 8},
    {"slot_id": "item_priorities", "label": "Items and Equipment", "kind": "multiple", "max": 8},
)

INTENT_OPTION_SLOTS = {
    "subpath_choice",
    "aspect_priorities",
    "advancement_skeleton",
    "insight_priorities",
}


def _version_key(value: str) -> tuple[Any, ...]:
    parts = re.split(r"([0-9]+)", value)
    return tuple(int(part) if part.isdigit() else part.casefold() for part in parts)


def _normalized_visible_name(value: str) -> str:
    return " ".join(str(value or "").casefold().split())


def _authority_disposition(choice: dict[str, Any]) -> str:
    coverage = choice.get("authority_coverage")
    if not isinstance(coverage, dict):
        return ""
    return str(coverage.get("disposition") or coverage.get("authority_disposition") or "").strip().casefold()


def _dedupe_choice_rows(choices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse only exact repeated IDs, preserving the first authoritative row."""
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for choice in choices:
        choice_id = str(choice.get("choice_id") or "")
        if not choice_id or choice_id in seen:
            continue
        seen.add(choice_id)
        result.append(choice)
    return result


def _build_aspect_talent_index(categories: list[dict[str, Any]]) -> dict[str, Any]:
    """Build exact source-backed mappings and a two-direction authority audit."""
    by_slot = {category["slot_id"]: category for category in categories}
    aspects = by_slot.get("aspect_priorities", {}).get("choices", [])
    talents = by_slot.get("advancement_skeleton", {}).get("choices", [])
    aspect_by_id = {choice["choice_id"]: choice for choice in aspects}
    talent_by_id = {choice["choice_id"]: choice for choice in talents}
    aspect_ids = set(aspect_by_id)
    talent_ids = set(talent_by_id)

    forward: dict[str, set[str]] = {talent_id: set() for talent_id in talent_ids}
    for aspect_id, aspect in aspect_by_id.items():
        for related_id in aspect.get("related_choice_ids") or []:
            if related_id in talent_ids:
                forward[related_id].add(aspect_id)

    reverse: dict[str, set[str]] = {talent_id: set() for talent_id in talent_ids}
    for talent_id, talent in talent_by_id.items():
        for related_id in talent.get("related_choice_ids") or []:
            if related_id in aspect_ids:
                reverse[talent_id].add(related_id)

    by_aspect: dict[str, list[str]] = {aspect_id: [] for aspect_id in sorted(aspect_ids)}
    by_talent: dict[str, list[str]] = {}
    ambiguous: list[dict[str, Any]] = []
    unmapped: list[str] = []
    multi_aspect = 0
    for talent_id in sorted(talent_ids):
        direct = forward[talent_id]
        backref = reverse[talent_id]
        conflicting = bool(direct and backref and direct != backref)
        candidates = sorted(direct | backref)
        talent = talent_by_id[talent_id]
        if conflicting:
            talent["mapping_status"] = "ambiguous"
            talent["aspect_choice_ids"] = []
            talent["candidate_aspect_choice_ids"] = candidates
            ambiguous.append({
                "talent_choice_id": talent_id,
                "forward_aspect_choice_ids": sorted(direct),
                "reverse_aspect_choice_ids": sorted(backref),
            })
            by_talent[talent_id] = []
        elif candidates:
            talent["mapping_status"] = "mapped"
            talent["aspect_choice_ids"] = candidates
            talent["candidate_aspect_choice_ids"] = candidates
            by_talent[talent_id] = candidates
            if len(candidates) > 1:
                multi_aspect += 1
            for aspect_id in candidates:
                by_aspect[aspect_id].append(talent_id)
        else:
            talent["mapping_status"] = "unmapped"
            talent["aspect_choice_ids"] = []
            talent["candidate_aspect_choice_ids"] = []
            by_talent[talent_id] = []
            unmapped.append(talent_id)

    per_aspect: dict[str, dict[str, Any]] = {}
    zero = one = multiple = 0
    declared_excluded = declared_missing = 0
    authority_summary: dict[str, Any] = {}
    for aspect_id, talent_choice_ids in by_aspect.items():
        talent_choice_ids.sort(key=lambda talent_id: (
            _normalized_visible_name(talent_by_id[talent_id].get("name")), talent_id,
        ))
        aspect = aspect_by_id[aspect_id]
        aspect["talent_choice_ids"] = list(talent_choice_ids)
        coverage = aspect.get("authority_coverage") if isinstance(aspect.get("authority_coverage"), dict) else {}
        if not authority_summary and isinstance(aspect.get("authority_summary"), dict):
            authority_summary = dict(aspect["authority_summary"])
        declared_excluded += len(coverage.get("declared_relation_excluded_ids") or [])
        declared_missing += len(coverage.get("declared_relation_missing_ids") or [])
        count = len(talent_choice_ids)
        zero += int(count == 0)
        one += int(count == 1)
        multiple += int(count > 1)
        disposition = str(coverage.get("disposition") or ("covered_multiple" if count > 1 else "covered_one" if count == 1 else "source_authority_gap"))
        per_aspect[aspect_id] = {
            "aspect_choice_id": aspect_id,
            "aspect_name": aspect.get("canonical_name") or aspect.get("name") or aspect_id,
            "selectable_talent_count": count,
            "source_candidate_count": int(coverage.get("source_candidate_count") or 0),
            "disposition": disposition,
            "declared_relation_excluded_ids": list(coverage.get("declared_relation_excluded_ids") or []),
            "declared_relation_missing_ids": list(coverage.get("declared_relation_missing_ids") or []),
            "honest_label": (
                f"{count} source-authorized Talent{'s' if count != 1 else ''}"
                if count else "Authority gap — no source-confirmed selectable Talents"
            ),
        }
        aspect["coverage_disposition"] = disposition
        aspect["coverage_label"] = per_aspect[aspect_id]["honest_label"]

    audit = {
        "source_talent_candidates_examined": int(authority_summary.get("source_talent_candidates_examined") or len(talent_ids)),
        "genuine_selectable_talent_count": len(talent_ids),
        "rejected_non_talent_row_count": int(authority_summary.get("rejected_non_talent_rows") or 0),
        "rejected_by_reason": dict(authority_summary.get("rejected_by_reason") or {}),
        "unresolved_talent_candidate_count": int(authority_summary.get("unresolved_talent_candidates") or 0),
        "aspect_count": len(aspect_ids),
        "talent_count": len(talent_ids),
        "mapped_count": len(talent_ids) - len(unmapped) - len(ambiguous),
        "ambiguous_count": len(ambiguous),
        "unmapped_count": len(unmapped),
        "multi_aspect_count": multi_aspect,
        "aspects_zero_talents": zero,
        "aspects_one_talent": one,
        "aspects_multiple_talents": multiple,
        "declared_relations_to_excluded_records": declared_excluded,
        "declared_relations_to_missing_records": declared_missing,
    }
    return {
        "schema_version": "TianxiaFoundry.AspectTalentIndex.v2",
        "authority_method": "exact pinned-source heading roles and exact stable Aspect IDs; no fuzzy or label inference",
        "by_aspect": by_aspect,
        "by_talent": by_talent,
        "per_aspect_coverage": per_aspect,
        "unassigned_talent_ids": sorted(set(unmapped) | {row["talent_choice_id"] for row in ambiguous}),
        "ambiguous_talents": ambiguous,
        "audit": audit,
    }


def _qualify_duplicate_visible_names(categories: list[dict[str, Any]], index: dict[str, Any]) -> None:
    aspect_category = next((row for row in categories if row["slot_id"] == "aspect_priorities"), None)
    aspect_names = {
        choice["choice_id"]: str(choice.get("name") or choice["choice_id"])
        for choice in (aspect_category or {}).get("choices", [])
    }
    for category in categories:
        groups: dict[str, list[dict[str, Any]]] = {}
        for choice in category.get("choices", []):
            groups.setdefault(_normalized_visible_name(choice.get("name")), []).append(choice)
        for rows in groups.values():
            if len(rows) < 2:
                continue
            qualifiers: dict[str, int] = {}
            provisional: dict[str, str] = {}
            for choice in rows:
                canonical = str(choice.get("name") or choice["choice_id"])
                aspect_ids = choice.get("aspect_choice_ids") or choice.get("candidate_aspect_choice_ids") or []
                if aspect_ids:
                    qualifier = " / ".join(aspect_names.get(aspect_id, aspect_id) for aspect_id in aspect_ids)
                else:
                    qualifier = f"{choice.get('pack_id') or 'authority'} {choice.get('pack_version') or ''}".strip()
                provisional[choice["choice_id"]] = qualifier
                qualifiers[qualifier] = qualifiers.get(qualifier, 0) + 1
                choice["canonical_name"] = canonical
            for choice in rows:
                qualifier = provisional[choice["choice_id"]]
                if qualifiers[qualifier] > 1:
                    qualifier = f"{qualifier} · {choice['choice_id']}"
                choice["source_qualifier"] = qualifier
                choice["name"] = f"{choice['canonical_name']} — {qualifier}"


ORIGIN_PROFICIENCY_UNTYPED_REASON = (
    "The Factory cannot type one of this Origin's proficiency options yet; only Origins whose proficiency options are skills, printed tools, printed trades, or campaign languages can be locked."
)


def _subpath_hover(row: dict[str, Any]) -> str:
    """What a Subpath or Tradition is about, for its hover text (owner 2026-09-27: Body Refining subpaths showed only
    their names while Spirit Awakening's Traditions described themselves). Traditions print a role; Qi and Body Subpaths
    print their identity, their loop and the Aspects they work with."""
    identity = row.get("identity") or {}
    if identity.get("primary_role"):
        return str(identity["primary_role"])
    parts = [str(identity.get(key)).strip().rstrip(".") for key in ("primary_identity", "primary_loop") if identity.get(key)]
    text = ". ".join(part[:1].upper() + part[1:] for part in parts)
    synergies = [str(item) for item in identity.get("aspect_synergies") or [] if item]
    if synergies:
        text = f"{text}. Aspects: {', '.join(synergies)}" if text else f"Aspects: {', '.join(synergies)}"
    return (text + ".") if text and not text.endswith(".") else text or str(identity.get("identity") or row.get("display_name") or "")

# Documented form defaults (APP/static/index.html guidedLevel/guidedPower and
# app.js creationMode). A value equal to its default is not owner input.
BUILDER_FORM_DEFAULT_TARGET_CL = 15
BUILDER_FORM_DEFAULT_POWER_BAND = DEFAULT_POWER_BAND
BUILDER_FORM_DEFAULT_CREATION_MODE = "quick"


def _user_lock(field: str, value: Any, *, builder_default: bool = False) -> dict[str, Any]:
    """One user lock written at creation. builder_default marks a lock the builder
    computed or defaulted (not typed by the owner) so Start Over does not count it."""
    lock: dict[str, Any] = {"field": field, "value": value}
    if builder_default:
        lock["source"] = BUILDER_DEFAULT_LOCK_SOURCE
    return lock


class CharacterBuilderService:
    """Owner-facing character-sheet intake over the immutable catalog.

    This service stores human selections as blueprint locks. It does not convert
    them into advancement events or mechanics. Stage 1 remains the untrusted-AI
    planning boundary, while the local catalog remains the only source of IDs.
    """

    _OPTIONS_CACHE: dict[tuple[str, str], dict[str, Any]] = {}

    def _options_identity(self) -> tuple[str, str]:
        from app.core import sha256_json
        with self.db.connection() as conn:
            build = conn.execute("SELECT build_id,source_hash,record_count,unresolved_count FROM catalog_builds ORDER BY created_at DESC LIMIT 1").fetchone()
            packs = [
                dict(row)
                for row in conn.execute(
                    """SELECT p.pack_id,p.version,p.pack_hash,p.lifecycle_state,p.authority,
                              COALESCE(r.trust_state,'') AS trust_state
                       FROM content_packs p
                       LEFT JOIN content_pack_install_receipts r
                         ON r.pack_id=p.pack_id AND r.version=p.version AND r.canonical_content_hash=p.pack_hash
                       ORDER BY p.pack_id,p.version"""
                )
            ]
        identity = sha256_json({"build": dict(build) if build else None, "packs": packs})
        return str(self.db.settings.db_path.resolve()), identity

    def __init__(self, db: Database):
        self.db = db
        self.coverage = Stage1CatalogCoverageService(db)
        self.catalog = CatalogService(db)
        self.canonical_catalog = CanonicalCatalogAuthorityService(db.settings.root_dir)
        self.packs = ContentPackManager(db)
        self.projects = ProjectStore(db)


    def _current_core_version(self) -> str:
        """The installed core identity; CORE_PACK_VERSION is only its declared part."""
        with self.db.connection() as conn:
            row = current_core_pack(conn)
        if row is None:
            raise FoundryError("CORE_PACK_NOT_INSTALLED", "The canonical core rules pack is not installed.")
        return row["version"]

    def _aspect_owner_coverage(self) -> dict[str, dict[str, Any]]:
        return {
            row["display_name"]: {
                "disposition": "covered",
                "source_candidate_count": row["talent_count"],
                "genuine_selectable_talent_count": row["talent_count"],
            }
            for row in self.canonical_catalog.list_aspects()["records"]
        }

    @staticmethod
    def _zero_talent_unavailable_reason(disposition: str) -> str:
        if disposition == "source_confirms_no_selectable_talent_heading":
            return "Not currently creator-ready — no canonical selectable talent authority"
        return "Not currently creator-ready — source talent candidates remain unprojected by accepted canonical authority"

    def _canonicalize_aspect_talent_options(self, categories: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Replace owner-facing Aspect/Talent categories with compiled CAT3 authority."""
        core_version = self._current_core_version()
        authority_status = self.canonical_catalog.status()
        if not authority_status.get("ready"):
            raise FoundryError(
                "CHARACTER_CREATOR_CANONICAL_AUTHORITY_BLOCKED",
                "Character creation requires the validated CAT3 canonical Aspect/Talent authority.",
                details=authority_status,
                status_code=503,
            )
        aspect_rows = self.canonical_catalog.list_aspects()["records"]
        talent_rows = self.canonical_catalog.list_talents()["records"]
        owner_coverage = self._aspect_owner_coverage()
        by_slot = {row["slot_id"]: row for row in categories}
        aspect_category = by_slot["aspect_priorities"]
        talent_category = by_slot["advancement_skeleton"]
        aspect_choices: list[dict[str, Any]] = []
        for row in aspect_rows:
            coverage = deepcopy(owner_coverage.get(row["display_name"]) or {})
            talent_count = int(row.get("talent_count") or 0)
            coverage_disposition = str(coverage.get("disposition") or ("covered" if talent_count else "source_candidates_unprojected"))
            creator_ready = talent_count > 0
            unavailable_reason = None if creator_ready else self._zero_talent_unavailable_reason(coverage_disposition)
            aspect_choices.append({
                "choice_id": row["canonical_aspect_id"],
                "name": row["display_name"],
                "canonical_name": row["display_name"],
                "description": row["short_description"],
                "short_description": row["short_description"],
                "full_description": row.get("full_description") or row["short_description"],
                "content_type": "aspect",
                "minimum_cl": None,
                "pack_id": CORE_PACK_ID,
                "pack_version": core_version,
                "related_choice_ids": [talent["canonical_talent_id"] for talent in talent_rows if talent["owning_canonical_aspect_id"] == row["canonical_aspect_id"]],
                "aliases": deepcopy(row["aliases"]),
                "source_reference": deepcopy(row["source_reference"]),
                "source_pack": row["source_pack"],
                "creator_disposition": row["creator_disposition"],
                "prerequisite_summary": row["prerequisite_summary"],
                "selectable_talent_count": talent_count,
                "source_candidate_count": int(coverage.get("source_candidate_count") or talent_count),
                "coverage_disposition": coverage_disposition,
                "creator_ready": creator_ready,
                "planning_priority_available": creator_ready,
                "automatic_planning_available": creator_ready,
                "creator_acquisition_available": creator_ready,
                "free_grant_available": creator_ready,
                "unavailable_reason": unavailable_reason,
                "browse_rules_visible": True,
                "automatic_base_abilities": deepcopy(row["automatic_base_abilities"]),
                "resolved_automatic_base_abilities": deepcopy(row.get("resolved_automatic_base_abilities") or row["automatic_base_abilities"]),
                "automatic_base_ability_package": deepcopy(row.get("automatic_base_ability_package") or {}),
                "canonical_authority": True,
                "virtual_canonical_authority": True,
                "authority_coverage": {"disposition": "canonical_owner_projection"},
                "authority_summary": {"status": "CAT3_COMPILED", "stable_id": row["canonical_aspect_id"]},
            })
        talent_choices: list[dict[str, Any]] = []
        for row in talent_rows:
            talent_choices.append({
                "choice_id": row["canonical_talent_id"],
                "name": row["display_name"],
                "canonical_name": row["display_name"],
                "description": row["short_description"],
                "short_description": row["short_description"],
                "full_description": row["full_description"],
                "content_type": "talent",
                "minimum_cl": row["minimum_cl"],
                "pack_id": CORE_PACK_ID,
                "pack_version": core_version,
                "related_choice_ids": [row["owning_canonical_aspect_id"]],
                "aspect_choice_ids": [row["owning_canonical_aspect_id"]],
                "mapping_status": "mapped",
                "owning_canonical_aspect_id": row["owning_canonical_aspect_id"],
                "owning_canonical_aspect_name": row["owning_canonical_aspect_name"],
                "source_reference": deepcopy(row["source_reference"]),
                "acquisition_route": deepcopy(row["acquisition_route"]),
                "selection_disposition": row["selection_disposition"],
                "restriction_status": row["restriction_status"],
                "typed_constraints": deepcopy(row["typed_constraints"]),
                "prerequisite_evaluation_status": row["prerequisite_evaluation_status"],
                "creator_selectability_can_be_evaluated_safely": row["creator_selectability_can_be_evaluated_safely"],
                "unresolved_reason": row["unresolved_reason"],
                "access_category": row["access_category"],
                "acquisition_provenance_required": row["acquisition_provenance_required"],
                "planning_priority_available": True,
                "creator_ready": bool(row["creator_selectability_can_be_evaluated_safely"]),
                "restricted": row["access_category"] != "Open",
                "canonical_authority": True,
                "virtual_canonical_authority": True,
                "authority_coverage": {"disposition": "canonical_owner_projection"},
                "authority_summary": {"status": "CAT3_COMPILED", "stable_id": row["canonical_talent_id"]},
            })
        aspect_category.update({"status": "offered", "choices": aspect_choices, "canonical_count": len(aspect_choices), "projection": "CAT3_CANONICAL"})
        talent_category.update({"status": "offered", "choices": talent_choices, "canonical_count": len(talent_choices), "projection": "CAT3_CANONICAL"})
        index = {
            "schema": "TianxiaFoundry.CanonicalAspectTalentIndex.v1",
            "by_aspect": {row["canonical_aspect_id"]: sorted([talent["canonical_talent_id"] for talent in talent_rows if talent["owning_canonical_aspect_id"] == row["canonical_aspect_id"]]) for row in aspect_rows},
            "by_talent": {row["canonical_talent_id"]: [row["owning_canonical_aspect_id"]] for row in talent_rows},
            "unassigned_talent_ids": [],
            "ambiguous_talent_ids": [],
            "per_aspect_coverage": {
                choice["choice_id"]: {
                    "talent_count": choice["selectable_talent_count"],
                    "selectable_talent_count": choice["selectable_talent_count"],
                    "source_candidate_count": choice["source_candidate_count"],
                    "coverage_disposition": choice["coverage_disposition"],
                    "creator_ready": choice["creator_ready"],
                    "planning_priority_available": choice["planning_priority_available"],
                    "creator_acquisition_available": choice["creator_acquisition_available"],
                    "free_grant_available": choice["free_grant_available"],
                    "unavailable_reason": choice["unavailable_reason"],
                    "honest_label": (f"{choice['selectable_talent_count']} canonical Talent{'s' if choice['selectable_talent_count'] != 1 else ''}" if choice["creator_ready"] else choice["unavailable_reason"]),
                }
                for choice in aspect_choices
            },
            "audit": {
                "aspect_count": len(aspect_rows), "talent_count": len(talent_rows), "mapped_talent_count": len(talent_rows),
                "unassigned_talent_count": 0, "ambiguous_talent_count": 0, "multi_aspect_talent_count": 0,
                "owner_hidden_source_authority_gap_count": 0, "owner_hidden_source_authority_gap_ids": [],
                "catalog_aspect_candidate_count": len(aspect_rows),
            },
        }
        return categories, index

    def _choice_records(self, selectable_ids: set[str]) -> dict[str, dict[str, Any]]:
        if not selectable_ids:
            return {}
        placeholders = ",".join("?" for _ in selectable_ids)
        with self.db.connection() as conn:
            current_core = current_core_pack(conn) or {}
            rows = conn.execute(
                f"""SELECT record_id,
                           json_extract(data_json, '$.display_name') AS display_name,
                           json_extract(data_json, '$.display_projection.short_description') AS short_description,
                           json_extract(data_json, '$.summary') AS summary,
                           json_extract(data_json, '$.content_type') AS content_type,
                           json_extract(data_json, '$.legality.minimum_cl') AS minimum_cl,
                           json_extract(data_json, '$.content_binding.pack_id') AS pack_id,
                           json_extract(data_json, '$.content_binding.pack_version') AS pack_version,
                           json_extract(data_json, '$.source.path') AS source_path,
                           json_extract(data_json, '$.source.source_hash') AS source_hash,
                           json_extract(data_json, '$.source.anchor') AS source_anchor,
                           json_extract(data_json, '$.publication_state') AS publication_state,
                           json_extract(data_json, '$.dependencies') AS dependencies_json,
                           json_extract(data_json, '$.compatibility.factory.raw_projection.raw_record.authority_coverage') AS authority_coverage_json,
                           json_extract(data_json, '$.compatibility.factory.raw_projection.raw_record.authority_summary') AS authority_summary_json,
                           json_extract(data_json, '$.raw_record') AS raw_record_json,
                           json_extract(data_json, '$.compatibility.factory.raw_projection') AS raw_projection
                    FROM catalog_records
                    WHERE selected_authority=1 AND record_id IN ({placeholders})
                    ORDER BY record_id,
                             CASE WHEN pack_id=? AND pack_version=? THEN 0 ELSE 1 END,
                             row_id""",
                [*sorted(selectable_ids), CORE_PACK_ID, current_core.get("version")],
            ).fetchall()
        result: dict[str, dict[str, Any]] = {}
        insight_occurrences: dict[str, list[dict[str, Any]]] = {}
        # This reader feeds unscoped new-character options only. Use the same
        # canonical/dependency bindings that creation will lock, rather than
        # combining current source occurrences with retained pack versions.
        # Unselected extension packs keep their existing menu semantics.
        current_bindings = {
            lock["pack_id"]: lock["version"]
            for lock in self._resolved_pack_locks({})
        }
        for row in rows:
            if (
                row["pack_id"] in current_bindings
                and row["pack_version"] != current_bindings[row["pack_id"]]
            ):
                continue
            result.setdefault(row["record_id"], {
                "record_id": row["record_id"],
                "display_name": row["display_name"],
                "description": str(row["short_description"] or row["summary"] or "")[:600],
                "content_type": row["content_type"],
                "minimum_cl": row["minimum_cl"],
                "pack_id": row["pack_id"],
                "pack_version": row["pack_version"],
                "related_choice_ids": json.loads(row["dependencies_json"] or "[]"),
                "authority_coverage": json.loads(row["authority_coverage_json"] or "{}"),
                "authority_summary": json.loads(row["authority_summary_json"] or "{}"),
            })
            raw_record = json.loads(row["raw_record_json"] or "{}")
            if not raw_record:
                raw_projection = json.loads(row["raw_projection"] or "{}")
                raw_record = raw_projection.get("raw_record") if isinstance(raw_projection, dict) else {}
            if row["content_type"] in {"cultivation_insight", "origin_insight", "insight"}:
                base_reference = {
                    "source_file": row["source_path"],
                    "source_file_sha256": row["source_hash"],
                    "source_anchor": row["source_anchor"],
                    "source_status": row["publication_state"],
                }
                nested_occurrences = raw_record.get("source_occurrences") if isinstance(raw_record, dict) else None
                if isinstance(nested_occurrences, list) and nested_occurrences:
                    for nested in nested_occurrences:
                        # CAT3's generated authority stores occurrence payloads
                        # as flattened R2 records.  Accept the older nested
                        # ``{raw_record, source_reference}`` envelope too so
                        # the runtime remains compatible with prior sealed
                        # projections without weakening source identity.
                        nested_raw = (
                            deepcopy(nested.get("raw_record") or nested)
                            if isinstance(nested, dict) else {}
                        )
                        if not nested_raw:
                            continue
                        # The R2 occurrence remains the source text authority;
                        # compiled CAT3 metadata supplies the explicit type and
                        # hierarchy used by the owner surface.
                        for key in (
                            "insight_authority_type", "insight_group", "hierarchy_path",
                            "owning_canonical_aspect_ids", "owning_canonical_aspect_id",
                            "source_prerequisites_text", "compiled_prerequisite_ledger",
                            "repeatable_maximum", "canonical_insight_id", "compiler_version",
                        ):
                            if key in raw_record:
                                nested_raw[key] = deepcopy(raw_record[key])
                        nested_reference = deepcopy(nested.get("source_reference") or {}) if isinstance(nested, dict) else {}
                        if isinstance(nested, dict):
                            for target_key, source_keys in {
                                "source_file": ("source_file", "path"),
                                "source_file_sha256": ("source_file_sha256", "source_hash"),
                                "source_record_id": ("source_record_id", "record_id", "canonical_id"),
                                "source_record_sha256": ("source_record_sha256",),
                                "source_status": ("source_status",),
                                "source_anchor": ("source_anchor", "anchor"),
                            }.items():
                                if target_key in nested_reference:
                                    continue
                                for source_key in source_keys:
                                    if str(nested.get(source_key) or "").strip():
                                        nested_reference[target_key] = nested[source_key]
                                        break
                        nested_reference = {**base_reference, **nested_reference}
                        insight_occurrences.setdefault(row["record_id"], []).append({
                            "raw_record": nested_raw,
                            "source_reference": nested_reference,
                        })
                else:
                    insight_occurrences.setdefault(row["record_id"], []).append({
                        "raw_record": raw_record,
                        "source_reference": base_reference,
                    })
        group_map = {
            "General": ("general_insights", "General Insights"),
            "General Cultivation": ("general_cultivation_insights", "General Cultivation Insights"),
            "Aspect": ("aspect_insights", "Aspect Insights"),
            "Path": ("path_insights", "Path Insights"),
            "Technique-Forging": ("technique_forging_insights", "Technique-Forging Insights"),
            "Metatechnique": ("metatechnique_insights", "Metatechnique Insights"),
            "Companion": ("companion_insights", "Companion Insights"),
            "Narrative / Secret": ("narrative_secret_insights", "Narrative / Secret Insights"),
            "Method": ("method_insights", "Method Insights"),
            "Foundation": ("foundation_insights", "Foundation Insights"),
            "Background-Origin": ("background_origin_insights", "Background / Origin Insights"),
            "Item-Equipment": ("item_equipment_insights", "Item / Equipment Insights"),
            "Special": ("special_insights", "Special Insights"),
            "Unresolved": ("unresolved_insights", "Unresolved Insights"),
        }
        for record_id, occurrences in insight_occurrences.items():
            resolved = resolve_insight_occurrences(occurrences, record_id=record_id)
            authority = classify_insight_authority(
                resolved["raw_record"], record_id=record_id,
                source_reference=resolved["source_reference"],
            )
            authority["source_occurrences"] = resolved["source_occurrences"]
            authority["source_occurrence_count"] = resolved["source_occurrence_count"]
            authority["collision_disposition"] = resolved["collision_disposition"]
            choice = result[record_id]
            if not resolved["resolved"]:
                authority.update({
                    "authority_type": "Unresolved",
                    "classification_code": "UNRESOLVED_DUPLICATE_INSIGHT_ID",
                    "reason": "Multiple current source records use this Insight identifier; it remains unavailable until the source resolves the collision.",
                })
                choice["planning_priority_available"] = False
                choice["unavailable_reason"] = "This Insight has conflicting source records and is not currently available."
            group, label = group_map[authority["authority_type"]]
            choice["insight_group"] = group
            choice["insight_group_label"] = label
            choice["insight_hierarchy"] = deepcopy(authority.get("hierarchy_path") or [])
            choice["insight_facets"] = deepcopy(authority.get("owning_canonical_aspect_ids") or [])
            choice["insight_authority"] = authority
        return result

    def _legacy_talent_findings(self) -> dict[str, dict[str, Any]]:
        with self.db.connection() as conn:
            current_core = current_core_pack(conn) or {}
            rows = conn.execute(
                """SELECT record_id,display_name,content_type,
                          json_extract(data_json, '$.compatibility.factory.raw_projection.raw_record.r6_6_5_source_role') AS source_role,
                          json_extract(data_json, '$.compatibility.factory.raw_projection.raw_record.r6_6_5_source_role_reason') AS source_role_reason
                   FROM catalog_records
                   WHERE pack_id=? AND pack_version=? AND selected_authority=0
                     AND json_extract(data_json, '$.compatibility.factory.raw_projection.raw_record.r6_6_5_source_role') IS NOT NULL
                   ORDER BY record_id""",
                (CORE_PACK_ID, current_core.get("version")),
            ).fetchall()
        return {
            row["record_id"]: {
                "choice_id": row["record_id"],
                "name": row["display_name"],
                "content_type": row["content_type"],
                "source_role": row["source_role"],
                "finding": row["source_role_reason"] or "This prior flat selection is not a source-authorized generic Talent.",
                "resolution": "Remove or replace manually; no automatic substitution was performed.",
            }
            for row in rows
        }

    @staticmethod
    def _plain_blocked_message(category: dict[str, Any]) -> str:
        reasons = category.get("blocked_reasons") or []
        if reasons:
            return str(reasons[0].get("message") or "No selectable authority is installed for this category.")
        return "No selectable authority is installed for this category."

    def _decorate_non_aspect_options(self, categories: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        core_version = self._current_core_version()
        authority = NonAspectAuthorityService(self.db)
        by_slot = {row["slot_id"]: row for row in categories}

        path_rows = {row["path_id"]: row for row in authority.path_catalog()["records"]}
        path_category = by_slot.get("path_choice")
        if path_category is not None:
            existing = {row["choice_id"]: row for row in path_category.get("choices", [])}
            choices = []
            for path_id, record in path_rows.items():
                base = deepcopy(existing.get(path_id) or {})
                base.update({
                    "choice_id": path_id, "name": record["display_name"],
                    "description": record["path_profile"]["primary_roles"], "content_type": "path",
                    "pack_id": CORE_PACK_ID, "pack_version": core_version,
                    "minimum_cl": 1, "ns1r_authority": record, "canonical_non_aspect_authority": True,
                })
                choices.append(base)
            path_category["choices"] = choices
            path_category["status"] = "offered"
            path_category["kind"] = "multi"
            path_category["max"] = 3
            path_category["label"] = "Advancing Path Requirements"
            path_category["selection_semantics"] = "owner_required_advancing_paths"
            path_category["authority_contract"] = {
                "schema": "TianxiaFoundry.PathTrackAuthorityContract.v1",
                "canonical_path_ids": list(CANONICAL_PATH_IDS),
                "min_selections": 0,
                "max_selections": 3,
                "level_zero_tracks": "all_three_present_dormant",
                "selected_path_meaning": "Paths the Method must support and advance; not ownership of tracks.",
            }

        subpath_category = by_slot.get("subpath_choice")
        if subpath_category is not None:
            installed_choices = {choice["choice_id"]: choice for choice in subpath_category.get("choices", [])}
            subpath_category["choices"] = [{
                "choice_id": row["canonical_id"], "name": row["display_name"],
                "description": _subpath_hover(row),
                "content_type": row["option_type"], "option_type": row["option_type"],
                "owning_path_name": row["owning_path_name"],
                # Subpath ownership is an explicit typed relation.  It is not
                # a generic catalog relationship and must never be recovered
                # from dependencies or a related-choice list at validation.
                "owning_path_id": row["owning_path_id"],
                "owning_path_choice_ids": [row["owning_path_id"]],
                "parent_relationships": [{"relation": "path_ownership", "record_id": row["owning_path_id"]}],
                "minimum_cl": int(row.get("minimum_cl") or 3),
                "pack_id": installed_choices.get(row["canonical_id"], {}).get("pack_id", CORE_PACK_ID),
                "pack_version": installed_choices.get(row["canonical_id"], {}).get("pack_version", core_version),
                "access": deepcopy(row["access"]), "ns1r_authority": deepcopy(row), "canonical_non_aspect_authority": True,
            } for row in authority.subpath_catalog()["records"]]
            subpath_category["status"] = "offered"
            subpath_category["kind"] = "multi"
            subpath_category["max"] = 3
            subpath_category["label"] = "Subpaths or Traditions"

        method_category = by_slot.get("method_choice")
        if method_category is not None:
            method_category["choices"] = [{
                "choice_id": row["method_id"], "name": row["name"],
                "description": ((authority.methods[row["method_id"]].get("owner_readable") or {}).get("full_description") if isinstance(authority.methods[row["method_id"]].get("owner_readable"), dict) else authority.methods[row["method_id"]].get("owner_readable")) or authority.methods[row["method_id"]].get("source_text") or "",
                "content_type": "method", "minimum_cl": None,
                "pack_id": CORE_PACK_ID, "pack_version": core_version,
                "related_choice_ids": [],
                 "initial_creation_selectable": bool(row.get("initial_creation_selectable")),
                 "initial_creation_unavailable_reason": row.get("initial_creation_unavailable_reason"),
                 "method_planning": deepcopy(row["method_planning"]),
                  "method_access": {
                       "schema": "TianxiaFoundry.MethodAccessProjection.v1",
                       "initial_creation_selectable": bool(row.get("initial_creation_selectable")),
                       "direct_access": bool(row.get("initial_creation_selectable")),
                       "access_required": not bool(row.get("initial_creation_selectable")),
                       "route_configurable": bool(row.get("route_configurable")),
                       "access_authorized": bool(row.get("access_authorized")),
                       "exact_access_record_present": bool(row.get("exact_access_record_present")),
                       "access_tier": (row.get("method_planning") or {}).get("access_tier"),
                      "access_text": (row.get("method_planning") or {}).get("access_text") or "",
                      "exact_selection_available": bool((row.get("method_planning") or {}).get("exact_selection_available")),
                      "exact_lock_configurable": bool((row.get("method_planning") or {}).get("exact_selection_available")),
                      "owner_route_options": deepcopy((row.get("method_planning") or {}).get("owner_route_options") or []),
                  },
                   "direct_access": bool(row.get("initial_creation_selectable")),
                   "access_required": not bool(row.get("initial_creation_selectable")),
                   "route_configurable": bool(row.get("route_configurable")),
                   "access_authorized": bool(row.get("access_authorized")),
                   "exact_access_record_present": bool(row.get("exact_access_record_present")),
                   "access_tier": (row.get("method_planning") or {}).get("access_tier"),
                  "access_text": (row.get("method_planning") or {}).get("access_text") or "",
                  "owner_route_options": deepcopy((row.get("method_planning") or {}).get("owner_route_options") or []),
                  "exact_selection_available": bool((row.get("method_planning") or {}).get("exact_selection_available")),
                  "exact_lock_configurable": bool((row.get("method_planning") or {}).get("exact_selection_available")),
                  "ns1r_disposition": deepcopy(row["disposition"]), "ns1r_authority": deepcopy(row),
                 "canonical_non_aspect_authority": True,
             } for row in authority.method_catalog(initial_creation=True)["records"]]
            for choice in method_category["choices"]:
                choice["related_choice_ids"] = [
                    {"BODY_REFINING": "tianxia.path.body_refining", "QI_CULTIVATION": "tianxia.path.qi_cultivation", "SPIRIT_AWAKENING": "tianxia.path.spirit_awakening"}[grant["path_id"]]
                    for grant in choice["ns1r_authority"]["explicit_ap_grants"] if grant["grants_attainment_points"]
                ]
            method_category["status"] = "offered"
            method_category["selection_semantics"] = "method_acquisition_and_primary_method_authority"

        foundation_category = by_slot.get("foundation_choice")
        if foundation_category is not None:
            foundation_category["choices"] = [{
                "choice_id": row["foundation_id"], "name": row["display_name"], "description": authority.foundation_owner_description(row),
                "owner_description": authority.foundation_owner_description(row), "advanced_description": row["summary"],
                "content_type": "foundation", "minimum_cl": None,
                "pack_id": CORE_PACK_ID, "pack_version": core_version,
                "related_choice_ids": [
                    {"BODY_REFINING": "tianxia.path.body_refining", "QI_CULTIVATION": "tianxia.path.qi_cultivation", "SPIRIT_AWAKENING": "tianxia.path.spirit_awakening"}[pid]
                    for pid in row["compatible_path_ids"]
                ],
                "repair_practice_names": deepcopy(row["repair_practice_names"]),
                "canonical_non_aspect_authority": True, "selectable": True,
            } for row in authority.foundation_catalog()["orthodox"]]
            foundation_category["status"] = "offered"
            foundation_category["theoretical_chakra_count_excluded"] = 32

        background_category = by_slot.get("background_choice")
        background_aspect_category = by_slot.get("background_aspect_choice")
        background_talent_category = by_slot.get("background_talent_choice")
        origin_insight_category = by_slot.get("origin_insight_choice")
        if isinstance(origin_insight_category, dict) and origin_insight_category.get("choices"):
            # Stage 1 never presents an Origin whose printed proficiency
            # mechanics the typed grammar cannot resolve (tool, kit, language
            # or trade options); say so here instead of letting the owner
            # lock it and fail at request assembly.  The grammar needs the
            # full catalog record (text plus source evidence), not the choice.
            from character_creation.starting_proficiency_authority import origin_starting_proficiency_unresolved

            origin_ids = [choice.get("choice_id") for choice in origin_insight_category["choices"] if isinstance(choice, dict)]
            origin_records: dict[str, dict[str, Any]] = {}
            with self.db.connection() as conn:
                placeholders = ",".join("?" for _ in origin_ids)
                for row in conn.execute(f"SELECT record_id, data_json FROM catalog_records WHERE record_id IN ({placeholders})", origin_ids):
                    try:
                        origin_records[row["record_id"]] = json.loads(row["data_json"])
                    except (TypeError, ValueError):
                        continue
            for choice in origin_insight_category["choices"]:
                record = origin_records.get(choice.get("choice_id")) if isinstance(choice, dict) else None
                if isinstance(record, dict) and origin_starting_proficiency_unresolved(choice["choice_id"], record):
                    choice["planning_priority_available"] = False
                    choice["unavailable_reason"] = ORIGIN_PROFICIENCY_UNTYPED_REASON
        background_authority = authority.backgrounds
        route_authority_by_id: dict[str, dict[str, Any]] = {}
        insight_authority_by_id: dict[str, dict[str, Any]] = {}
        insight_authority_by_name: dict[str, list[dict[str, Any]]] = {}
        for background_id, background in background_authority.items():
            exact = authority.background_route_authority.get(background_id, {})
            for route in exact.get("route_options", []):
                route_authority_by_id[route["background_route_record_id"]] = {
                    **deepcopy(route), "background_id": background_id,
                }
            for insight in exact.get("origin_insight_options", []):
                enriched_insight = {
                    **deepcopy(insight), "background_id": background_id,
                    "background_source": deepcopy(background.get("source") or {}),
                }
                insight_authority_by_id[insight["origin_insight_choice_id"]] = enriched_insight
                insight_authority_by_name.setdefault(
                    _normalized_visible_name(insight["display_name"]), []
                ).append(enriched_insight)

        def decorate_background_origin_choice(
            choice: dict[str, Any], exact_insights: list[dict[str, Any]],
        ) -> None:
            """Attach the dedicated Background-Origin authority to its canonical choice.

            The background pack stores one canonical Origin record per visible
            name, while the route authority stores background-specific option
            IDs.  The owner surface must retain the canonical choice identity
            and expose every exact background binding without conflating that
            route identity with an ordinary Insight preference.
            """
            if not exact_insights:
                return
            background_ids = sorted({row["background_id"] for row in exact_insights})
            choice["insight_group"] = "background_origin_insights"
            choice["insight_group_label"] = "Background / Origin Insights"
            choice["insight_authority"] = {
                "schema": "TianxiaFoundry.InsightSourceAuthority.v1",
                "record_id": choice["choice_id"],
                "authority_type": "Background-Origin",
                "binding_records": [{
                    "authority_type": "Background-Origin",
                    "field": "background",
                    "binding_id": background_id,
                    "binding_role": "controlling",
                } for background_id in background_ids],
                "prerequisites": "",
                "preference_only": True,
                "classification_code": "EXPLICIT_BACKGROUND_ORIGIN_INSIGHT_AUTHORITY",
                "reason": "The accepted Background authority explicitly lists this suggested Origin Insight.",
                "source_reference": {
                    "source_file": "non_aspect_authority/authority/Background_Core_Authority_v1.json",
                    "source_status": "accepted_authority",
                    "source_record_id": choice["choice_id"],
                    "background_ids": background_ids,
                    "source_occurrences": [{
                        "background_id": row["background_id"],
                        **deepcopy(row["background_source"]),
                    } for row in exact_insights],
                },
            }
            choice["ns1r_exact_origin_insight_authority"] = deepcopy(exact_insights)
            choice["canonical_non_aspect_authority"] = True

        # Preserve the accepted CAT2 option inventories exactly. NS1R-R1 only
        # decorates those records with the shared authority needed for exact
        # route validation; it must not rebuild, duplicate, or broaden them.
        if background_category is not None:
            for choice in background_category.get("choices", []):
                background_id = choice["choice_id"]
                if background_id in background_authority:
                    choice["ns1r_background_core_authority"] = deepcopy(background_authority[background_id])
                    choice["ns1r_exact_route_authority"] = deepcopy(authority.background_route_authority[background_id])
                    choice["canonical_non_aspect_authority"] = True
        if background_talent_category is not None:
            for choice in background_talent_category.get("choices", []):
                route = route_authority_by_id.get(choice["choice_id"])
                if route is not None:
                    choice["ns1r_exact_route_authority"] = deepcopy(route)
                    choice["background_route_record_id"] = route["background_route_record_id"]
                    choice["record_commitment_sha256"] = route["record_commitment_sha256"]
                    choice["canonical_non_aspect_authority"] = True
        if background_aspect_category is not None:
            for choice in background_aspect_category.get("choices", []):
                exact_routes = []
                for background_id, exact in authority.background_route_authority.items():
                    exact_routes.extend(
                        {**deepcopy(route), "background_id": background_id}
                        for route in exact.get("route_options", [])
                        if route.get("background_aspect_choice_id") == choice["choice_id"]
                    )
                choice["ns1r_exact_route_authority"] = {"route_options": exact_routes}
                choice["canonical_non_aspect_authority"] = True
        if origin_insight_category is not None:
            for choice in origin_insight_category.get("choices", []):
                exact_insights = insight_authority_by_name.get(_normalized_visible_name(choice["name"]), [])
                exact_by_route_id = insight_authority_by_id.get(choice["choice_id"])
                if exact_by_route_id is not None and exact_by_route_id not in exact_insights:
                    exact_insights = [exact_by_route_id, *exact_insights]
                decorate_background_origin_choice(choice, exact_insights)

        insight_category = by_slot.get("insight_priorities")
        if insight_category is not None:
            for choice in insight_category.get("choices", []):
                exact_insights = insight_authority_by_name.get(_normalized_visible_name(choice["name"]), [])
                if choice.get("content_type") == "origin_insight" and exact_insights:
                    decorate_background_origin_choice(choice, exact_insights)
            insight_category["grouped_projection"] = "typed_insight_metadata"
            insight_category["groups"] = [
                {"id": "general_insights", "label": "General Insights"},
                {"id": "general_cultivation_insights", "label": "General Cultivation Insights"},
                {"id": "aspect_insights", "label": "Aspect Insights"},
                {"id": "path_insights", "label": "Path Insights"},
                {"id": "technique_forging_insights", "label": "Technique-Forging Insights"},
                {"id": "metatechnique_insights", "label": "Metatechnique Insights"},
                {"id": "companion_insights", "label": "Companion Insights"},
                {"id": "narrative_secret_insights", "label": "Narrative / Secret Insights"},
                {"id": "method_insights", "label": "Method Insights"},
                {"id": "foundation_insights", "label": "Foundation Insights"},
                {"id": "background_origin_insights", "label": "Background / Origin Insights"},
                {"id": "item_equipment_insights", "label": "Item / Equipment Insights"},
                {"id": "special_insights", "label": "Special Insights"},
                {"id": "unresolved_insights", "label": "Unresolved Insights"},
            ]

        return categories, authority.authority_status()

    def options(self) -> dict[str, Any]:
        cache_key = self._options_identity()
        cached = self._OPTIONS_CACHE.get(cache_key)
        if cached is not None:
            return deepcopy(cached)
        coverage = self.coverage.build()
        by_slot = {category["slot_id"]: category for category in coverage["categories"]}
        selectable_ids = {
            record_id
            for config in CATEGORY_CONFIG
            for record_id in (
                by_slot.get(config["slot_id"], {}).get(
                    "intent_selectable_record_ids" if config["slot_id"] in INTENT_OPTION_SLOTS else "selectable_record_ids"
                ) or []
            )
        }
        records = self._choice_records(selectable_ids)
        categories: list[dict[str, Any]] = []
        hidden_authority_gap_aspects: list[dict[str, Any]] = []
        for config in CATEGORY_CONFIG:
            category = by_slot.get(config["slot_id"])
            if not category:
                categories.append({
                    **config,
                    "status": "blocked_missing_authority",
                    "blocked_message": "This category is not available in the installed rules yet.",
                    "choices": [],
                })
                continue
            choices: list[dict[str, Any]] = []
            choice_key = "intent_selectable_record_ids" if config["slot_id"] in INTENT_OPTION_SLOTS else "selectable_record_ids"
            for record_id in category.get(choice_key) or []:
                record = records.get(record_id)
                if not record:
                    continue
                choices.append({
                    "choice_id": record_id,
                    "name": record.get("display_name") or record_id,
                    "description": record.get("description") or "",
                    "content_type": record.get("content_type"),
                    "minimum_cl": record.get("minimum_cl"),
                    "pack_id": record.get("pack_id"),
                    "pack_version": record.get("pack_version"),
                    "related_choice_ids": record.get("related_choice_ids") or [],
                    "authority_coverage": record.get("authority_coverage") or {},
                    "authority_summary": record.get("authority_summary") or {},
                    "insight_group": record.get("insight_group"),
                    "insight_group_label": record.get("insight_group_label"),
                    "insight_hierarchy": deepcopy(record.get("insight_hierarchy") or []),
                    "insight_facets": deepcopy(record.get("insight_facets") or []),
                    "insight_authority": deepcopy(record.get("insight_authority")),
                    "planning_priority_available": record.get("planning_priority_available", True),
                    "unavailable_reason": record.get("unavailable_reason"),
                })
            if config["slot_id"] == "aspect_priorities":
                # Source-authority-gap rows remain in the catalog and evidence, but
                # they are unresolved labels rather than proven owner-selectable
                # Aspects. The disposition is authoritative; names are never used
                # as a blacklist, alias, or fuzzy merge signal.
                hidden_authority_gap_aspects.extend(
                    deepcopy(choice) for choice in choices
                    if _authority_disposition(choice) == "source_authority_gap"
                )
                choices = [choice for choice in choices if _authority_disposition(choice) != "source_authority_gap"]
            choices = _dedupe_choice_rows(choices)
            choices.sort(key=lambda item: (_normalized_visible_name(item["name"]), item["choice_id"]))
            categories.append({
                **config,
                "status": "offered" if choices else "blocked_missing_authority",
                "blocked_message": None if choices else self._plain_blocked_message(category),
                "selection_semantics": "blueprint_intent_only" if config["slot_id"] in INTENT_OPTION_SLOTS else "strict_authority",
                "choices": choices,
            })
        categories, canonical_aspect_talent_index = self._canonicalize_aspect_talent_options(categories)
        categories, non_aspect_authority_status = self._decorate_non_aspect_options(categories)
        insight_category = next((row for row in categories if row["slot_id"] == "insight_priorities"), None)
        if insight_category is not None:
            for choice in insight_category.get("choices", []):
                if not choice.get("insight_authority"):
                    choice["insight_group"] = "unresolved_insights"
                    choice["insight_group_label"] = "Unresolved Insights"
                    choice["insight_authority"] = {
                        "schema": "TianxiaFoundry.InsightSourceAuthority.v1",
                        "record_id": choice["choice_id"],
                        "authority_type": "Unresolved",
                        "binding_records": [],
                        "prerequisites": "",
                        "preference_only": True,
                        "classification_code": "UNRESOLVED_INSIGHT_CLASSIFICATION",
                        "reason": "No explicit typed Insight source-authority record was available.",
                        "source_reference": {},
                    }
        path_category = next((row for row in categories if row["slot_id"] == "path_choice"), {"choices": []})
        subpath_category = next((row for row in categories if row["slot_id"] == "subpath_choice"), {"choices": []})
        path_ids = {choice["choice_id"] for choice in path_category.get("choices", [])}
        path_subpath_index: dict[str, list[str]] = {path_id: [] for path_id in sorted(path_ids)}
        for subpath in subpath_category.get("choices", []):
            # ``owning_path_id`` is the sole ownership authority.  The
            # choice-id list is a presentation mirror and must not become a
            # fallback when the explicit source field is absent or corrupt.
            owner_path_id = subpath.get("owning_path_id")
            owning_path_ids = [owner_path_id] if owner_path_id in path_ids else []
            subpath["owning_path_choice_ids"] = owning_path_ids
            for path_id in owning_path_ids:
                path_subpath_index[path_id].append(subpath["choice_id"])
        for path_id in path_subpath_index:
            path_subpath_index[path_id].sort()

        aspect_talent_index = canonical_aspect_talent_index
        _qualify_duplicate_visible_names(categories, aspect_talent_index)
        from character_creation.acquisition_choices import definitions as acquisition_definitions
        result = {
            "schema_version": "TianxiaFoundry.CharacterSheetOptions.v3",
            "acquisition_choices": acquisition_definitions(),
            "initial_foundation_acquisition_cl": INITIAL_FOUNDATION_MECHANICS_POLICY["acquisition_cl"],
            "point_buy": {
                "budget": POINT_BUY_BUDGET,
                "abilities": list(ABILITY_ORDER),
                "minimum": min(POINT_BUY_COSTS),
                "maximum": max(POINT_BUY_COSTS),
                "costs": {str(score): cost for score, cost in POINT_BUY_COSTS.items()},
                "auto_allowed": True,
            },
            "categories": categories,
            "aspect_talent_index": aspect_talent_index,
            "path_subpath_index": path_subpath_index,
            "category_rules": {
                "subpath_choice": {
                    "requires_slot": "path_choice",
                    "empty_prompt": "Choose at least one Path before choosing Subpaths or Traditions.",
                    "relationship_authority": "exact stable owning_path_id from authenticated Subpath authority",
                    "max_selections": 3,
                    "max_per_owning_path": 1,
                    "binding_field": "owning_path_choice_ids",
                    "general_unlock_note": "Subpath availability follows the Path rules; no individual CL is shown unless the record has an authoritative minimum_cl.",
                }
            },
            "legacy_talent_findings": self._legacy_talent_findings(),
            "canonical_catalog_authority": self.canonical_catalog.status(),
            "non_aspect_authority": non_aspect_authority_status,
            "background_only_routes": self.canonical_catalog.diagnostics()["background_only_routes"],
            "quarantined_authority_records": self.canonical_catalog.diagnostics()["quarantined"],
            "coverage_report_hash": coverage["report_hash"],
            "owner_surface_counts": {
                "canonical_aspects": len(next(row for row in categories if row["slot_id"] == "aspect_priorities")["choices"]),
                "canonical_talents": len(next(row for row in categories if row["slot_id"] == "advancement_skeleton")["choices"]),
                "automatic_base_components": sum(len(row.get("automatic_base_abilities") or []) for row in next(row for row in categories if row["slot_id"] == "aspect_priorities")["choices"]),
                "resolved_automatic_base_components": sum(len(row.get("resolved_automatic_base_abilities") or []) for row in next(row for row in categories if row["slot_id"] == "aspect_priorities")["choices"]),
                "zero_talent_aspects": sum(1 for row in next(row for row in categories if row["slot_id"] == "aspect_priorities")["choices"] if not row.get("creator_ready")),
                "quarantined_records": int(self.canonical_catalog.diagnostics()["quarantined"]["count"]),
            },
            "honest_limit": "Manual selections are hard locks. Aspect and talent priorities are non-authoritative planning preferences; canonical acquisitions are created only by validated Stage 2 authority.",
        }
        # Remove stale entries for this database, then retain only the exact
        # catalog/pack identity used to build these options.
        for key in list(self._OPTIONS_CACHE):
            if key[0] == cache_key[0] and key != cache_key:
                self._OPTIONS_CACHE.pop(key, None)
        self._OPTIONS_CACHE[cache_key] = deepcopy(result)
        return result

    def method_compatibility(self, selected_path_ids: list[str] | None = None) -> dict[str, Any]:
        """Return validator-confirmed Methods with access status kept separate.

        The browser must not reproduce the Method/Path predicate from visible
        option metadata.  This operation deliberately delegates canonical Path
        validation and compatibility to the same shared authority used by the
        Builder and returns the complete compatible Method inventory.  Initial
        acquisition access is exposed as metadata and is enforced separately
        when an exact Method is selected.
        An empty requirement is legal: the Method route may choose the
        advancing Paths later.
        """
        required = canonicalize_path_ids(selected_path_ids or [])
        authority = NonAspectAuthorityService(self.db)
        catalog = authority.method_catalog(initial_creation=True)
        envelope = compatibility_envelope(required, catalog["records"])
        records = {
            row["method_id"]: row
            for row in catalog["records"]
            if isinstance(row, dict) and isinstance(row.get("method_id"), str)
        }
        display_names = dict(zip(
            CANONICAL_PATH_IDS,
            ("Body Refining", "Qi Cultivation", "Spirit Awakening"),
        ))
        confirmed = []
        for method_id in envelope["compatible_method_ids"]:
            row = records.get(method_id)
            if not row:
                continue
            granted = list(envelope["method_granted_path_ids"].get(method_id) or [])
            planning = row.get("method_planning") or {}
            direct_access = bool(row.get("initial_creation_selectable"))
            access_required = not direct_access
            exact_selection_available = bool(planning.get("exact_selection_available"))
            route_configurable = bool(row.get("route_configurable"))
            access_authorized = bool(row.get("access_authorized"))
            exact_access_record_present = bool(row.get("exact_access_record_present"))
            confirmed.append({
                "method_id": method_id,
                "name": row.get("name") or method_id,
                "supported_path_ids": granted,
                "supported_paths": [display_names.get(path_id, path_id) for path_id in granted],
                "initial_creation_selectable": direct_access,
                "direct_access": direct_access,
                "direct_access_status": "DIRECT_ACCESS" if direct_access else "ACCESS_REQUIRED",
                "route_configurable": route_configurable,
                "access_authorized": access_authorized,
                "exact_access_record_present": exact_access_record_present,
                "access_required": access_required,
                "access_status": "direct" if direct_access else "owner_route_or_evidence_required",
                "access_tier": planning.get("access_tier"),
                "access_text": str(planning.get("access_text") or ""),
                "owner_route_options": deepcopy(planning.get("owner_route_options") or []),
                "owner_description": str(
                    (planning.get("access_text") or "")
                ).strip(),
                "exact_selection_available": exact_selection_available,
                "exact_lock_configurable": exact_selection_available,
                "requirements": {
                    "direct_access": direct_access,
                    "access_required": access_required,
                    "access_tier": planning.get("access_tier"),
                    "access_text": str(planning.get("access_text") or ""),
                    "route_configurable": route_configurable,
                    "access_authorized": access_authorized,
                    "exact_access_record_present": exact_access_record_present,
                    "owner_route_options": deepcopy(planning.get("owner_route_options") or []),
                    "exact_selection_available": exact_selection_available,
                    "exact_lock_configurable": exact_selection_available,
                },
            })
        return {
            "schema": "TianxiaFoundry.CharacterBuilderMethodCompatibility.v1",
            "selected_path_ids": required,
            "selected_paths": [display_names.get(path_id, path_id) for path_id in required],
            "compatible_methods": confirmed,
            "authority": {
                "schema": envelope["schema"],
                "selection_semantics": envelope["selection_semantics"],
                "predicate": envelope["method_compatibility_predicate"],
                "level_zero_track_semantics": deepcopy(envelope["level_zero_track_semantics"]),
                "authority_snapshot_sha256": authority.authority_snapshot_hash,
            },
        }

    @staticmethod
    def validate_point_buy(scores: dict[str, int | None] | None) -> dict[str, Any]:
        supplied = scores or {}
        extra = sorted(set(supplied) - set(ABILITY_ORDER))
        if extra:
            raise FoundryError(
                "CHARACTER_SHEET_ABILITY_UNKNOWN",
                "The character sheet contains an unknown ability.",
                details={"unknown_abilities": extra},
            )
        fixed: dict[str, int] = {}
        automatic: list[str] = []
        for ability in ABILITY_ORDER:
            value = supplied.get(ability)
            if value is None:
                automatic.append(ability)
                continue
            if isinstance(value, bool) or value not in POINT_BUY_COSTS:
                raise FoundryError(
                    "CHARACTER_SHEET_POINT_BUY_SCORE_INVALID",
                    "Ability scores must be Auto or a legal 27-point-buy value from 8 through 15.",
                    details={"ability": ability, "value": value},
                )
            fixed[ability] = int(value)
        spent = sum(POINT_BUY_COSTS[value] for value in fixed.values())
        if spent > POINT_BUY_BUDGET:
            raise FoundryError(
                "CHARACTER_SHEET_POINT_BUY_OVER_BUDGET",
                "The chosen ability scores cost more than the 27-point-buy budget.",
                details={"points_spent": spent, "budget": POINT_BUY_BUDGET},
            )
        if not automatic and spent != POINT_BUY_BUDGET:
            raise FoundryError(
                "CHARACTER_SHEET_POINT_BUY_INCOMPLETE",
                "When every ability is fixed, the scores must use exactly 27 points. Leave at least one ability on Auto to let the Factory finish the allocation.",
                details={"points_spent": spent, "points_remaining": POINT_BUY_BUDGET - spent},
            )
        return {
            "budget": POINT_BUY_BUDGET,
            "fixed_scores": fixed,
            "auto_abilities": automatic,
            "points_spent": spent,
            "points_remaining": POINT_BUY_BUDGET - spent,
            "completion": "owner_complete" if not automatic else "factory_to_complete",
        }

    @staticmethod
    def _validated_gear_preferences(values: list[str] | None) -> list[str]:
        """Owner-preferred weapons and armour: catalog gear IDs, in order, no repeats."""
        from factory_authoring.starting_kits import gear_catalog

        allowed = {row["item_id"] for row in gear_catalog()}
        result = list(dict.fromkeys(value for value in values or [] if isinstance(value, str) and value))
        unknown = [value for value in result if value not in allowed]
        if unknown:
            raise FoundryError(
                "CHARACTER_SHEET_GEAR_PREFERENCE_INVALID",
                "Preferred gear must be weapons, armour or shields from the mundane catalog.",
                details={"item_ids": unknown},
            )
        return result

    def _validated_selections(
        self, submitted: dict[str, list[str]] | None, *, target_cl: int = 20,
        access_source_records: list[dict[str, Any]] | None = None,
    ) -> tuple[dict[str, list[str]], dict[str, dict[str, Any]]]:
        submitted = submitted or {}
        options = self.options()
        by_slot = {category["slot_id"]: category for category in options["categories"]}
        unknown_slots = sorted(set(submitted) - set(by_slot))
        if unknown_slots:
            raise FoundryError(
                "CHARACTER_SHEET_CATEGORY_UNKNOWN",
                "The character sheet contains an unknown selection category.",
                details={"unknown_categories": unknown_slots},
            )
        normalized: dict[str, list[str]] = {}
        selected_choices: dict[str, dict[str, Any]] = {}
        for slot_id, values in submitted.items():
            if not isinstance(values, list):
                raise FoundryError("CHARACTER_SHEET_SELECTION_INVALID", "Character-sheet selections must be lists.", details={"category": slot_id})
            unique = []
            for value in values:
                if not isinstance(value, str) or not value:
                    raise FoundryError("CHARACTER_SHEET_SELECTION_INVALID", "A character-sheet choice ID is invalid.", details={"category": slot_id, "choice_id": value})
                if value in unique:
                    if slot_id == "path_choice":
                        raise FoundryError("NS1R_DUPLICATE_PATH_ID", "Duplicate Path IDs are not permitted and are never silently normalized.", details={"category": slot_id, "choice_id": value})
                    if slot_id == "method_choice":
                        raise FoundryError("NS1R_DUPLICATE_METHOD_ID", "Duplicate Method IDs are not permitted and are never silently normalized.", details={"category": slot_id, "choice_id": value})
                    # Preserve the accepted CAT2 behavior for flat non-Path selections: store one stable ID.
                    continue
                unique.append(value)
            category = by_slot[slot_id]
            maximum = category.get("max")
            if maximum is not None and len(unique) > int(maximum):
                raise FoundryError(
                    "CHARACTER_SHEET_TOO_MANY_CHOICES",
                    "Too many choices were locked in one character-sheet section.",
                    details={"category": slot_id, "maximum": maximum, "actual": len(unique)},
                )
            offered = {choice["choice_id"]: choice for choice in category["choices"]}
            unavailable = [choice_id for choice_id in unique if choice_id not in offered]
            if unavailable:
                legacy_findings = options.get("legacy_talent_findings") or {}
                legacy = [legacy_findings[choice_id] for choice_id in unavailable if choice_id in legacy_findings]
                if slot_id == "advancement_skeleton" and legacy:
                    raise FoundryError(
                        "CHARACTER_SHEET_LEGACY_NON_TALENT_SELECTION",
                        "A saved flat Talent selection now has an explicit non-Talent or unresolved source classification. The draft was not rewritten and no replacement was inferred.",
                        details={"category": slot_id, "choice_ids": unavailable, "findings": legacy},
                    )
                raise FoundryError(
                    "CHARACTER_SHEET_CHOICE_UNAVAILABLE",
                    "One or more selected choices are not available in the installed authoritative rules.",
                    details={"category": slot_id, "choice_ids": unavailable},
                )
            blocked = [choice_id for choice_id in unique if offered[choice_id].get("planning_priority_available") is False]
            if blocked:
                raise FoundryError(
                    "CHARACTER_SHEET_CHOICE_SOURCE_CONFLICT",
                    offered[blocked[0]].get("unavailable_reason") or "That choice is not currently available.",
                    details={"category": slot_id, "choice_ids": blocked},
                )
            if unique:
                normalized[slot_id] = unique
                for choice_id in unique:
                    selected_choices[choice_id] = offered[choice_id]
        path_ids = normalized.get("path_choice", [])
        if path_ids:
            canonicalize_path_ids(path_ids)
        subpath_ids = normalized.get("subpath_choice", [])
        if subpath_ids and not path_ids:
            raise FoundryError(
                "CHARACTER_SHEET_SUBPATH_REQUIRES_PATH",
                "Choose at least one Path before choosing a Subpath or Tradition.",
                details={"subpath_id": subpath_ids[0]},
            )
        if path_ids and subpath_ids:
            selected_path_set = set(path_ids)
            subpath_by_owner: dict[str, str] = {}
            for subpath_id in subpath_ids:
                subpath = selected_choices[subpath_id]
                owning_path_ids = {
                    subpath.get("owning_path_id")
                } if isinstance(subpath.get("owning_path_id"), str) else set()
                matched = sorted(selected_path_set & owning_path_ids)
                if len(matched) != 1:
                    raise FoundryError(
                        "CHARACTER_SHEET_PATH_SUBPATH_MISMATCH",
                        "That Subpath or Tradition must belong to exactly one selected Path.",
                        details={
                            "selected_path_ids": sorted(selected_path_set),
                            "subpath_id": subpath_id,
                            "allowed_path_ids": sorted(owning_path_ids),
                        },
                    )
                owner = matched[0]
                if owner in subpath_by_owner:
                    raise FoundryError(
                        "NS1R_MULTIPLE_SUBPATHS_FOR_ONE_PATH",
                        "Each Path may have only one current Subpath or Tradition.",
                        details={"path_id": owner, "selection_ids": [subpath_by_owner[owner], subpath_id]},
                    )
                subpath_by_owner[owner] = subpath_id

        background_ids = normalized.get("background_choice", [])
        if background_ids:
            background = selected_choices[background_ids[0]]
            allowed = set(background.get("related_choice_ids") or [])
            for slot_id in ("background_aspect_choice", "background_talent_choice", "origin_insight_choice"):
                incompatible = [choice_id for choice_id in normalized.get(slot_id, []) if choice_id not in allowed]
                if incompatible:
                    raise FoundryError(
                        "CHARACTER_SHEET_BACKGROUND_CHOICE_MISMATCH",
                        "That Background does not offer the selected Aspect, Talent, or Origin Insight.",
                        details={"background_id": background_ids[0], "category": slot_id, "choice_ids": incompatible},
                    )
        aspect_ids = normalized.get("background_aspect_choice", [])
        talent_ids = normalized.get("background_talent_choice", [])
        if background_ids and (aspect_ids or talent_ids):
            background_authority = NonAspectAuthorityService(self.db).background_route_authority[background_ids[0]]
            exact_routes = background_authority.get("route_options", [])
            supplied_aspect = aspect_ids[0] if aspect_ids else None
            supplied_talent = talent_ids[0] if talent_ids else None
            valid_partial = any(
                (not supplied_aspect or route["background_aspect_choice_id"] == supplied_aspect)
                and (not supplied_talent or route["background_talent_choice_id"] == supplied_talent)
                for route in exact_routes
            )
            if not valid_partial:
                raise FoundryError(
                    "CHARACTER_SHEET_BACKGROUND_ROUTE_MISMATCH",
                    "The selected Background Aspect and Talent are not one exact published Background route.",
                    details={
                        "background_id": background_ids[0],
                        "selected_pair": (supplied_aspect, supplied_talent),
                        "allowed_pairs": sorted(
                            (route["background_aspect_choice_id"], route["background_talent_choice_id"])
                            for route in exact_routes
                        ),
                    },
                )
        if aspect_ids and talent_ids:
            talent = selected_choices[talent_ids[0]]
            if aspect_ids[0] not in set(talent.get("related_choice_ids") or []):
                raise FoundryError(
                    "CHARACTER_SHEET_BACKGROUND_TALENT_ASPECT_MISMATCH",
                    "That Background Talent belongs to a different Background Aspect.",
                    details={"aspect_id": aspect_ids[0], "talent_id": talent_ids[0]},
                )
        # Shared initial-creator evaluator: target CL and build prerequisites
        # gate Subpaths/Traditions. Access labels are recorded provenance, not
        # a requirement for a preexisting database row.
        access_source_records = deepcopy(access_source_records or [])
        for subpath_id in subpath_ids:
            subpath = selected_choices[subpath_id]
            minimum_cl = int(subpath.get("minimum_cl") or 3)
            if target_cl < minimum_cl:
                raise FoundryError(
                    "NS1R_SUBPATH_CL3_REQUIRED",
                    f"{subpath.get('name') or subpath_id} requires Cultivation Level {minimum_cl}+.",
                    details={"selection_id": subpath_id, "target_cl": target_cl, "minimum_cl": minimum_cl},
                )
            access = subpath.get("access") or {}
            subpath["acquisition_provenance"] = {
                "schema": "TianxiaFactory.AcquisitionProvenance.v1",
                "canonical_content_id": subpath_id,
                "content_type": "Spirit Tradition" if subpath.get("option_type") == "tradition" else f"{subpath.get('owning_path_name') or 'Path'} Subpath",
                "access_category": access.get("canonical_category") or access.get("printed_category") or "Open",
                "source": "initial-character-creation",
                "recorded": True,
            }
        method_ids = normalized.get("method_choice", [])
        for method_id in method_ids:
            method_choice = selected_choices[method_id]
            disposition = method_choice.get("ns1r_disposition") or {}
            compatibility = method_path_compatibility(path_ids, method_choice)
            if not compatibility["granted_path_ids"]:
                raise FoundryError(
                    "NS1R_METHOD_NO_LEGAL_PATH",
                    "The selected Cultivation Method grants no legal starting Path for initial creation.",
                    details={"method_id": method_id},
                )
            if compatibility["missing_path_ids"]:
                raise FoundryError(
                    "NS1R_METHOD_GATED_AP_ROUTE_BLOCKED",
                    "The selected Cultivation Method does not support every required advancing Path.",
                    details={
                        "method_id": method_id,
                        "required_path_ids": compatibility["required_path_ids"],
                        "proposed_method_granted_path_ids": compatibility["granted_path_ids"],
                        "unsupported_path_ids": compatibility["missing_path_ids"],
                    },
                )
            if not method_choice.get("initial_creation_selectable") and not any(
                row.get("authority_type") == "method_access" and row.get("method_id") == method_id
                for row in access_source_records
            ):
                raise FoundryError(
                    "NS1R_METHOD_ACCESS_REQUIRED",
                    "This Method is not freely selectable; exact acquisition or access authority is required.",
                    details={"method_id": method_id, "disposition": disposition},
                )
        foundation_ids = normalized.get("foundation_choice", [])
        # Refuse before any lock is frozen: a Foundation is only acquirable at
        # the published acquisition CL, so a lower target can never be completed.
        refuse_foundation_below_acquisition_cl(
            target_cl=target_cl,
            acquisition_cl=INITIAL_FOUNDATION_MECHANICS_POLICY["acquisition_cl"],
            foundation_ids=foundation_ids,
            details={"foundation_ids": foundation_ids},
        )
        if path_ids and foundation_ids:
            foundation_choice = selected_choices[foundation_ids[0]]
            supported_paths = set(foundation_choice.get("related_choice_ids") or [])
            unsupported_paths = sorted(set(path_ids) - supported_paths)
            if unsupported_paths:
                raise FoundryError(
                    "NS1R_FOUNDATION_ACTIVE_PATH_UNSUPPORTED",
                    "The selected Foundation does not support every selected starting Path expression.",
                    details={"foundation_id": foundation_ids[0], "unsupported_path_ids": unsupported_paths, "supported_path_ids": sorted(supported_paths)},
                )
        return normalized, selected_choices

    def _validated_planning_preferences(
        self, aspect_priority_ids: list[str] | None, talent_priority_ids: list[str] | None,
    ) -> tuple[dict[str, list[str]], dict[str, dict[str, Any]]]:
        options = self.options()
        by_slot = {row["slot_id"]: row for row in options["categories"]}
        aspects = {row["choice_id"]: row for row in by_slot["aspect_priorities"]["choices"]}
        talents = {row["choice_id"]: row for row in by_slot["advancement_skeleton"]["choices"]}

        def unique_ids(values: list[str] | None, label: str) -> list[str]:
            result: list[str] = []
            for value in values or []:
                if not isinstance(value, str) or not value:
                    raise FoundryError("CHARACTER_PLANNING_PREFERENCE_INVALID", f"A {label} priority ID is invalid.", details={"choice_id": value})
                if value not in result:
                    result.append(value)
            return result

        aspect_ids = unique_ids(aspect_priority_ids, "Aspect")
        talent_ids = unique_ids(talent_priority_ids, "talent")
        unavailable_aspects = [
            {"aspect_id": aspect_id, "name": aspects.get(aspect_id, {}).get("name") or aspect_id, "reason": aspects.get(aspect_id, {}).get("unavailable_reason") or "Not available in accepted canonical authority."}
            for aspect_id in aspect_ids
            if aspect_id not in aspects or not aspects[aspect_id].get("planning_priority_available")
        ]
        if unavailable_aspects:
            raise FoundryError(
                "CHARACTER_PLANNING_ASPECT_NOT_CREATOR_READY",
                f"{unavailable_aspects[0]['name']} cannot be used as a character-planning priority: {unavailable_aspects[0]['reason']}",
                details={"aspects": unavailable_aspects, "focus_field": "sheetAspectAdd"},
            )
        unavailable_talents = [
            {"talent_id": talent_id, "name": talents.get(talent_id, {}).get("canonical_name") or talents.get(talent_id, {}).get("name") or talent_id, "reason": "Restricted content is not selectable as a planning priority."}
            for talent_id in talent_ids
            if talent_id not in talents or not talents[talent_id].get("planning_priority_available")
        ]
        if unavailable_talents:
            raise FoundryError(
                "CHARACTER_PLANNING_TALENT_NOT_AVAILABLE",
                f"{unavailable_talents[0]['name']} cannot be used as a planning priority: {unavailable_talents[0]['reason']}",
                details={"talents": unavailable_talents, "focus_field": "sheetTalentOptions"},
            )
        orphaned = [
            {"talent_id": talent_id, "talent_name": talents[talent_id].get("canonical_name") or talents[talent_id].get("name") or talent_id, "required_aspect_id": talents[talent_id].get("owning_canonical_aspect_id"), "required_aspect_name": talents[talent_id].get("owning_canonical_aspect_name")}
            for talent_id in talent_ids
            if talents[talent_id].get("owning_canonical_aspect_id") not in aspect_ids
        ]
        if orphaned:
            raise FoundryError(
                "CHARACTER_PLANNING_TALENT_REQUIRES_ASPECT_PRIORITY",
                f"Prioritize {orphaned[0]['required_aspect_name']} before prioritizing {orphaned[0]['talent_name']}.",
                details={"talents": orphaned, "focus_field": "sheetAspectAdd"},
            )
        preferences = {}
        if aspect_ids:
            preferences["aspect_priority_ids"] = aspect_ids
        if talent_ids:
            preferences["talent_priority_ids"] = talent_ids
        records = {choice_id: aspects[choice_id] for choice_id in aspect_ids}
        records.update({choice_id: talents[choice_id] for choice_id in talent_ids})
        return preferences, records

    def _validate_creator_ready_acquisitions(self, canonical_aspect_ids: list[str]) -> None:
        if not canonical_aspect_ids:
            return
        aspect_choices = {row["choice_id"]: row for row in next(row for row in self.options()["categories"] if row["slot_id"] == "aspect_priorities")["choices"]}
        blocked = [
            {"aspect_id": aspect_id, "name": aspect_choices.get(aspect_id, {}).get("name") or aspect_id, "reason": aspect_choices.get(aspect_id, {}).get("unavailable_reason") or "No legal free talent authority is available."}
            for aspect_id in canonical_aspect_ids
            if aspect_id not in aspect_choices or not aspect_choices[aspect_id].get("creator_acquisition_available")
        ]
        if blocked:
            raise FoundryError(
                "CANONICAL_ASPECT_NOT_CREATOR_READY",
                f"{blocked[0]['name']} cannot be acquired in character creation: {blocked[0]['reason']}",
                details={"aspects": blocked},
            )

    @staticmethod
    def _project_lock_values(project: dict[str, Any]) -> dict[str, Any]:
        return {
            lock.get("field"): lock.get("value")
            for lock in project.get("user_locks", [])
            if isinstance(lock, dict) and isinstance(lock.get("field"), str)
        }

    @staticmethod
    def _project_envelope(project_result: dict[str, Any]) -> dict[str, Any]:
        project = deepcopy(project_result.get("project") or project_result)
        if isinstance(project_result.get("project"), dict):
            for key in ("project_id", "revision", "working_name"):
                if key in project_result:
                    project[key] = deepcopy(project_result[key])
        return project

    def _normal_first_cycle_catalog_choices(
        self, locks: dict[str, Any],
    ) -> tuple[list[str], dict[str, str], list[str]]:
        """Choose one complete initial route from server-owned CAT3 authority.

        Planning preferences are only ordering hints. The returned choices are
        revalidated by ``_catalog_choice_lock`` before they become the
        immutable revision-bound lock consumed by Character Creation.
        """
        target_cl = locks.get("target_cl")
        if not isinstance(target_cl, int) or not 1 <= target_cl <= 20:
            raise FoundryError(
                "CG1_NORMAL_FIRST_CYCLE_TARGET_INVALID",
                "The normal first-cycle catalog plan requires a typed target CL.",
                status_code=409,
            )

        preferences = locks.get("character_sheet.planning_preferences") or {}
        preferred_aspect_ids = list(preferences.get("aspect_priority_ids") or [])
        preferred_talent_ids = list(preferences.get("talent_priority_ids") or [])
        aspect_rows = self.canonical_catalog.list_aspects()["records"]
        aspect_by_id = {row["canonical_aspect_id"]: row for row in aspect_rows}
        ordered_aspect_ids: list[str] = []
        for aspect_id in [*preferred_aspect_ids, *(row["canonical_aspect_id"] for row in aspect_rows)]:
            canonical_id = self.canonical_catalog.resolve_aspect_id(aspect_id)
            if canonical_id and canonical_id not in ordered_aspect_ids:
                ordered_aspect_ids.append(canonical_id)

        selected_aspect_id: str | None = None
        selected_aspect_talents: list[dict[str, Any]] = []
        free_talent_id: str | None = None
        for aspect_id in ordered_aspect_ids:
            if aspect_id not in aspect_by_id:
                continue
            aspect = self.canonical_catalog.get_aspect(aspect_id)
            talents = list(aspect.get("talents") or [])
            talent_by_id = {row.get("canonical_talent_id"): row for row in talents}
            preferred_for_aspect = [
                talent_by_id[talent_id]
                for talent_id in preferred_talent_ids
                if talent_id in talent_by_id
            ]
            preferred_ids = {row.get("canonical_talent_id") for row in preferred_for_aspect}
            ordered_talents = preferred_for_aspect + [
                row for row in talents
                if row.get("canonical_talent_id") not in preferred_ids
            ]
            free = next(
                (
                    row for row in ordered_talents
                    if row.get("free_aspect_talent_eligible") is True
                    and row.get("access_category") == "Open"
                    and row.get("creator_selectability_can_be_evaluated_safely") is True
                    and isinstance(row.get("minimum_cl"), int)
                    and row["minimum_cl"] <= 1
                ),
                None,
            )
            if free is not None:
                selected_aspect_id = aspect_id
                selected_aspect_talents = ordered_talents
                free_talent_id = free["canonical_talent_id"]
                break

        if not selected_aspect_id or not free_talent_id:
            raise FoundryError(
                "CG1_NORMAL_FIRST_CYCLE_PLAN_UNAVAILABLE",
                "The current canonical catalog cannot supply a legal first-cycle Aspect and free Talent.",
                status_code=409,
            )

        locked_choices = locks.get("character_sheet.locked_choices") or {}
        selected_non_aspect_ids = sorted({
            str(choice_id)
            for values in locked_choices.values()
            if isinstance(values, list)
            for choice_id in values
            if isinstance(choice_id, str) and choice_id
        })
        context = {
            "target_cl": target_cl,
            "acquired_aspect_ids": [selected_aspect_id],
            "free_talent_grants": {selected_aspect_id: free_talent_id},
            "path_ids": selected_non_aspect_ids,
            "subpath_or_tradition_ids": selected_non_aspect_ids,
            "method_ids": selected_non_aspect_ids,
            "foundation_or_feature_ids": selected_non_aspect_ids,
            "character_feature_ids": selected_non_aspect_ids,
        }
        selected_talent_ids = {free_talent_id}
        ordinary_talent_ids: list[str] = []
        priority_ids = [
            talent_id for talent_id in preferred_talent_ids
            if talent_id != free_talent_id
            and any(row.get("canonical_talent_id") == talent_id for row in selected_aspect_talents)
        ]
        priority_id_set = set(priority_ids)
        ordered_progression = priority_ids + [
            row["canonical_talent_id"] for row in selected_aspect_talents
            if row.get("canonical_talent_id") not in {free_talent_id, *priority_id_set}
        ]
        talent_by_id = {
            row["canonical_talent_id"]: row
            for row in selected_aspect_talents
            if row.get("canonical_talent_id")
        }
        for effective_cl in range(1, target_cl + 1):
            chosen: str | None = None
            for talent_id in ordered_progression:
                if talent_id in selected_talent_ids:
                    continue
                talent = talent_by_id[talent_id]
                if (
                    talent.get("access_category") != "Open"
                    or talent.get("creator_selectability_can_be_evaluated_safely") is not True
                    or not isinstance(talent.get("minimum_cl"), int)
                    or talent["minimum_cl"] > effective_cl
                ):
                    continue
                try:
                    self.canonical_catalog.validate_grant_plan_for_initial_creation(
                        **context,
                        ordinary_talent_ids=[*ordinary_talent_ids, talent_id],
                    )
                except FoundryError as exc:
                    if exc.status_code >= 500:
                        raise
                    continue
                chosen = talent_id
                break
            if chosen is None:
                raise FoundryError(
                    "CG1_NORMAL_FIRST_CYCLE_PLAN_UNAVAILABLE",
                    "The current canonical catalog cannot supply one legal ordinary Talent for every first-cycle CL.",
                    details={"target_cl": target_cl, "effective_cl": effective_cl, "aspect_id": selected_aspect_id},
                    status_code=409,
                )
            ordinary_talent_ids.append(chosen)
            selected_talent_ids.add(chosen)

        return [selected_aspect_id], {selected_aspect_id: free_talent_id}, ordinary_talent_ids

    def _resolved_pack_locks(self, selected_choices: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
        packs = self.packs.list()
        # New projects lock one deterministic current version per pack ID.
        # Historical versions remain installed and readable for projects that
        # already locked them; they are not silently migrated.
        usable = [
            pack for pack in packs
            if pack.get("record_count", 0) > 0
            and pack.get("lifecycle_state", "published") == "published"
            and (pack.get("authority") == "canonical" or pack.get("selectable"))
        ]
        by_key = {(pack["pack_id"], pack["version"]): pack for pack in usable}
        by_id: dict[str, list[dict[str, Any]]] = {}
        for pack in usable:
            by_id.setdefault(pack["pack_id"], []).append(pack)
        for candidates in by_id.values():
            candidates.sort(key=lambda pack: _version_key(pack["version"]), reverse=True)

        required: dict[str, str] = {}
        for pack_id, candidates in by_id.items():
            canonical = [pack for pack in candidates if pack.get("authority") == "canonical"]
            if canonical:
                required[pack_id] = canonical[0]["version"]
        # The core identity is the installed published row, not the highest
        # version string: its content digest does not order by recency.
        with self.db.connection() as conn:
            current_core = current_core_pack(conn)
        if current_core and (CORE_PACK_ID, current_core["version"]) in by_key:
            required[CORE_PACK_ID] = current_core["version"]

        for choice in selected_choices.values():
            key = (str(choice.get("pack_id") or ""), str(choice.get("pack_version") or ""))
            if key not in by_key:
                raise FoundryError(
                    "CHARACTER_SHEET_CHOICE_PACK_UNAVAILABLE",
                    "A selected character choice belongs to a rules pack that cannot be locked for a new project.",
                    details={"choice_id": choice["choice_id"], "pack_id": key[0], "version": key[1]},
                )
            candidates = by_id.get(key[0], [])
            canonical = [pack for pack in candidates if pack.get("authority") == "canonical"]
            selected_version = canonical[0]["version"] if canonical else candidates[0]["version"]
            current = required.get(key[0])
            if current is None or (key[0] != CORE_PACK_ID and _version_key(selected_version) > _version_key(current)):
                required[key[0]] = selected_version

        queue = list(sorted(required))
        visited: set[str] = set()
        while queue:
            pack_id = queue.pop(0)
            if pack_id in visited:
                continue
            visited.add(pack_id)
            version = required[pack_id]
            pack = by_key.get((pack_id, version))
            if not pack:
                raise FoundryError(
                    "CHARACTER_SHEET_PACK_UNAVAILABLE",
                    "A required rules pack is unavailable.",
                    details={"pack_id": pack_id, "version": version},
                )
            for dependency in pack.get("manifest", {}).get("dependencies", []):
                if not isinstance(dependency, dict) or dependency.get("optional"):
                    continue
                dep_id = str(dependency.get("pack_id") or "")
                version_range = str(dependency.get("version_range") or "")
                candidates = [candidate for candidate in by_id.get(dep_id, []) if _exact_pack_version_matches(candidate["version"], version_range)]
                if not candidates:
                    raise FoundryError(
                        "CHARACTER_SHEET_PACK_DEPENDENCY_MISSING",
                        "A selected choice requires another installed rules pack that is unavailable.",
                        details={"pack_id": dep_id, "version_range": version_range},
                    )
                chosen = candidates[0]["version"]
                existing = required.get(dep_id)
                if existing is not None and not _exact_pack_version_matches(existing, version_range):
                    raise FoundryError(
                        "CHARACTER_SHEET_PACK_DEPENDENCY_CONFLICT",
                        "One current pack version cannot satisfy all exact project dependencies.",
                        details={"pack_id": dep_id, "locked_version": existing, "required_range": version_range},
                    )
                if existing is None:
                    required[dep_id] = chosen
                    queue.append(dep_id)
        if not required:
            raise FoundryError("CHARACTER_SHEET_RULES_UNAVAILABLE", "No ready-to-use authoritative rules pack is installed.")
        return [{"pack_id": pack_id, "version": required[pack_id]} for pack_id in sorted(required)]

    @staticmethod
    def _resolved_background_routes(
        locked_choices: dict[str, list[str]], supplied: dict[str, Any], *, authority: NonAspectAuthorityService,
    ) -> dict[str, Any]:
        background_ids = locked_choices.get("background_choice") or []
        if not background_ids:
            if supplied:
                raise FoundryError("NS1R_BACKGROUND_ROUTE_WITHOUT_BACKGROUND", "Background route IDs cannot be supplied without a selected Background.")
            return {}
        background_id = background_ids[0]
        exact = authority.background_route_authority[background_id]
        routes = deepcopy(supplied)
        talent_ids = locked_choices.get("background_talent_choice") or []
        aspect_ids = locked_choices.get("background_aspect_choice") or []
        insight_ids = locked_choices.get("origin_insight_choice") or []

        selected_route = None
        requested_route_id = routes.get("background_route_record_id")
        requested_talent_id = talent_ids[0] if talent_ids else routes.get("background_talent_choice_id")
        for route in exact["route_options"]:
            if requested_route_id and route["background_route_record_id"] == requested_route_id:
                selected_route = route
                break
            if requested_talent_id and route["background_talent_choice_id"] == requested_talent_id:
                selected_route = route
                break
        if selected_route is not None:
            if talent_ids and talent_ids[0] != selected_route["background_talent_choice_id"]:
                raise FoundryError(
                    "NS1R_BACKGROUND_TALENT_ROUTE_MISMATCH",
                    "The selected Background Talent does not match the exact Background route record.",
                    details={"background_id": background_id, "selected_talent_id": talent_ids[0], "route": selected_route},
                )
            if aspect_ids and aspect_ids[0] != selected_route["background_aspect_choice_id"]:
                raise FoundryError(
                    "NS1R_BACKGROUND_ASPECT_ROUTE_MISMATCH",
                    "The selected Background Aspect does not match the exact Background route record.",
                    details={"background_id": background_id, "selected_aspect_id": aspect_ids[0], "route": selected_route},
                )
            routes["background_route_record_id"] = selected_route["background_route_record_id"]
            routes["background_talent_choice_id"] = selected_route["background_talent_choice_id"]
            routes["background_aspect_choice_id"] = selected_route["background_aspect_choice_id"]
        elif talent_ids or requested_route_id:
            raise FoundryError(
                "NS1R_BACKGROUND_ROUTE_ID_INVALID",
                "The selected Background route does not exist in the exact accepted CAT2 authority.",
                details={"background_id": background_id, "background_route_record_id": requested_route_id, "background_talent_choice_id": requested_talent_id},
            )

        if insight_ids:
            routes["origin_insight_choice_id"] = insight_ids[0]
        routes.setdefault("equipment_authority_id", exact["equipment_authority_id"])
        routes.setdefault("skills_authority_id", exact["skills_authority_id"])
        routes.setdefault("tools_languages_trades_authority_id", exact["tools_languages_trades_authority_id"])
        return routes

    def commit_catalog_choices(
        self,
        project_id: str,
        *,
        acquired_aspect_ids: list[str],
        free_talent_grants: dict[str, str],
        ordinary_talent_ids: list[str],
        builder_computed: bool = False,
    ) -> dict[str, Any]:
        """Freeze exact typed acquisitions before any creation compilation.

        This input contains choices only.  It has no evidence, issuance route,
        trusted flag, or client-authored authority object.  The server validates
        the records and prerequisites before appending a one-shot immutable lock.

        builder_computed is True when the builder derived the plan itself (the
        normal wizard's first-cycle plan). Such a lock is a builder default, so
        Start Over does not count it as owner input. A commit that records no
        acquisition at all is also a builder default.
        """
        project = self.projects.get_project(project_id)["project"]
        lock = self._catalog_choice_lock(
            self._project_lock_values(project),
            acquired_aspect_ids=acquired_aspect_ids,
            free_talent_grants=free_talent_grants,
            ordinary_talent_ids=ordinary_talent_ids,
            builder_computed=builder_computed,
        )
        return self._commit_catalog_choice_lock(project_id, lock)

    def _catalog_choice_lock(
        self,
        locks: dict[str, Any],
        *,
        acquired_aspect_ids: list[str],
        free_talent_grants: dict[str, str],
        ordinary_talent_ids: list[str],
        builder_computed: bool = False,
    ) -> dict[str, Any]:
        """Validate exact acquisitions and derive the lock before writing it."""
        target_cl = locks.get("target_cl")
        if not isinstance(target_cl, int) or not 1 <= target_cl <= 20:
            raise FoundryError(
                "CATALOG_CHOICE_LOCK_TARGET_CL_MISSING",
                "The project must have an immutable typed target CL before catalog choices can be frozen.",
                status_code=409,
            )
        self._validate_creator_ready_acquisitions(acquired_aspect_ids)
        selected_non_aspect_ids = sorted({
            str(choice_id)
            for values in (locks.get("character_sheet.locked_choices") or {}).values()
            if isinstance(values, list)
            for choice_id in values
        })
        plan = self.canonical_catalog.validate_grant_plan_for_initial_creation(
            target_cl=target_cl,
            acquired_aspect_ids=acquired_aspect_ids,
            free_talent_grants=free_talent_grants,
            ordinary_talent_ids=ordinary_talent_ids,
            path_ids=selected_non_aspect_ids,
            subpath_or_tradition_ids=selected_non_aspect_ids,
            method_ids=selected_non_aspect_ids,
            foundation_or_feature_ids=selected_non_aspect_ids,
            character_feature_ids=selected_non_aspect_ids,
        )
        return {
            "field": COMMITTED_CATALOG_CHOICE_FIELD,
            "value": plan,
            "source": (
                BUILDER_DEFAULT_LOCK_SOURCE
                if builder_computed or not (acquired_aspect_ids or free_talent_grants or ordinary_talent_ids)
                else "server-validated-canonical-choice-commit"
            ),
        }

    def _commit_catalog_choice_lock(self, project_id: str, lock: dict[str, Any]) -> dict[str, Any]:
        updated = self.projects.append_user_locks(
            project_id, [lock], _require_unstarted_character_creation=True,
        )
        from character_creation.choice_snapshot import materialize_choice_snapshot
        snapshot_project = self._project_envelope(updated)
        return {
            "schema": "TianxiaFoundry.CanonicalCatalogChoiceCommit.v1",
            "project_id": project_id,
            "project_revision": updated["project"]["revision"],
            "grant_plan": deepcopy(lock["value"]),
            "typed_choice_snapshot": materialize_choice_snapshot(snapshot_project),
            "evidence_issued": False,
        }

    def commit_normal_first_cycle_catalog_choices(self, project_id: str) -> dict[str, Any]:
        """Freeze the normal wizard's first-cycle plan before any run starts."""
        project_result = self.projects.get_project(project_id)
        project = project_result["project"]
        locks = self._project_lock_values(project)
        committed = locks.get(COMMITTED_CATALOG_CHOICE_FIELD)
        if isinstance(committed, dict):
            accounting = committed.get("grant_accounting")
            if (
                committed.get("schema") != "TianxiaFactory.CanonicalGrantPlan.v1"
                or committed.get("ready") is not True
                or committed.get("target_cl") != locks.get("target_cl")
                or not isinstance(committed.get("acquired_canonical_aspect_ids"), list)
                or not isinstance(accounting, dict)
                or not isinstance(accounting.get("free_aspect_talent_grants"), list)
                or not isinstance(accounting.get("ordinary_talent_ids"), list)
            ):
                raise FoundryError(
                    "CG1_COMMITTED_CATALOG_CHOICE_PLAN_INVALID",
                    "The existing normal-wizard canonical catalog choice lock is invalid.",
                    status_code=409,
                )
            from character_creation.choice_snapshot import materialize_choice_snapshot
            return {
                "schema": "TianxiaFoundry.CanonicalCatalogChoiceCommit.v1",
                "project_id": project_id,
                "project_revision": project["revision"],
                "grant_plan": deepcopy(committed),
                "typed_choice_snapshot": materialize_choice_snapshot(self._project_envelope(project_result)),
                "evidence_issued": False,
                "idempotent": True,
            }

        return self._commit_catalog_choice_lock(project_id, self.normal_first_cycle_catalog_lock(locks))

    def normal_first_cycle_catalog_lock(self, locks: dict[str, Any]) -> dict[str, Any]:
        """Derive the same first-cycle lock for a new project or an edited brief."""
        legacy = locks.get("character_sheet.canonical_grant_plan")
        accounting = legacy.get("grant_accounting") if isinstance(legacy, dict) else None
        if isinstance(legacy, dict) and (
            legacy.get("acquired_canonical_aspect_ids")
            or (accounting or {}).get("free_aspect_talent_grants")
            or (accounting or {}).get("ordinary_talent_ids")
        ):
            acquired_aspect_ids = list(legacy.get("acquired_canonical_aspect_ids") or [])
            free_talent_grants = {
                row["aspect_id"]: row["talent_id"]
                for row in (accounting or {}).get("free_aspect_talent_grants") or []
                if isinstance(row, dict) and row.get("aspect_id") and row.get("talent_id")
            }
            ordinary_talent_ids = list((accounting or {}).get("ordinary_talent_ids") or [])
        else:
            acquired_aspect_ids, free_talent_grants, ordinary_talent_ids = self._normal_first_cycle_catalog_choices(locks)
        return self._catalog_choice_lock(
            locks,
            acquired_aspect_ids=acquired_aspect_ids,
            free_talent_grants=free_talent_grants,
            ordinary_talent_ids=ordinary_talent_ids,
            builder_computed=True,
        )

    def validate_creation_form(
        self,
        *,
        working_name: str,
        concept: str,
        target_cl: int,
        power_band: str,
        source_reference: str | None,
        creation_mode: str,
        ability_scores: dict[str, int | None] | None,
        selections: dict[str, list[str]] | None,
        aspect_priority_ids: list[str] | None = None,
        talent_priority_ids: list[str] | None = None,
        method_planning_mode: str | None = None,
        method_preference_id: str | None = None,
        method_route_choice: str | None = None,
        method_learning_note: str | None = None,
        canonical_aspect_ids: list[str] | None = None,
        aspect_free_talent_grants: dict[str, str] | None = None,
        ordinary_talent_ids: list[str] | None = None,
        access_source_records: list[dict[str, Any]] | None = None,
        background_route_ids: dict[str, str] | None = None,
        generation_route: str = "player",
        gear_preference_ids: list[str] | None = None,
        autogen_seed: str | None = None,
        feature_choices: dict[str, str] | None = None,
        acquisition_choices: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Validate the guided form and project its complete owner lock list."""
        requested_working_name = str(working_name or "").strip()
        requested_concept = str(concept or "").strip()
        project_working_name = requested_working_name or "AI-proposed character"
        if generation_route not in {"player", "ai_bootstrap"}:
            raise FoundryError(
                "CHARACTER_SHEET_GENERATION_ROUTE_INVALID",
                "The character generation route must be player or ai_bootstrap.",
                details={"generation_route": generation_route},
            )
        point_buy = self.validate_point_buy(ability_scores)
        submitted_selections = deepcopy(selections or {})
        selected_method_ids = list(submitted_selections.get("method_choice") or [])
        # Compatibility for existing callers and accepted PR #7 fixtures: a
        # submitted Method choice before this planning field existed is the
        # same explicit hard lock, never an implicit preference or acquisition.
        legacy_method_lock = method_planning_mode is None and bool(selected_method_ids)
        method_planning_mode = str(method_planning_mode or ("HARD_LOCK" if selected_method_ids else "AUTO")).upper()
        if method_planning_mode not in {"AUTO", "PREFERENCE", "EXACT", "HARD_LOCK"}:
            raise FoundryError("CHARACTER_METHOD_PLANNING_MODE_INVALID", "Choose for me, prefer a Method, or use an exact Method.")
        if method_planning_mode == "AUTO":
            submitted_selections.pop("method_choice", None)
            method_preference_id = None
        elif method_planning_mode == "PREFERENCE":
            submitted_selections.pop("method_choice", None)
            if not method_preference_id:
                raise FoundryError("CHARACTER_METHOD_PREFERENCE_REQUIRED", "Choose one Method preference or use Auto.")
        elif len(selected_method_ids) != 1:
            raise FoundryError("CHARACTER_METHOD_EXACT_CHOICE_REQUIRED", "Choose exactly one Method to use.")
        elif not legacy_method_lock:
            # The new owner hard lock is planning authority. It must not create
            # an acquired/Primary Method before the complete plan compiles.
            submitted_selections.pop("method_choice", None)
        legacy_aspect_priorities = submitted_selections.pop("aspect_priorities", [])
        legacy_talent_priorities = submitted_selections.pop("advancement_skeleton", [])
        effective_aspect_priorities = list(aspect_priority_ids or legacy_aspect_priorities)
        effective_talent_priorities = list(talent_priority_ids or legacy_talent_priorities)
        locked_choices, selected_choice_records = self._validated_selections(
            submitted_selections, target_cl=target_cl, access_source_records=access_source_records
        )
        authority_service = NonAspectAuthorityService(self.db)
        required_path_ids = locked_choices.get("path_choice", [])
        path_method_contract = compatibility_envelope(
            required_path_ids,
            authority_service.method_catalog(initial_creation=True)["records"],
        )
        if required_path_ids and not path_method_contract["compatible_method_ids"]:
            raise no_compatible_method_error(required_path_ids)
        planning_preferences, preference_choice_records = self._validated_planning_preferences(
            effective_aspect_priorities, effective_talent_priorities
        )
        exact_method_access_plan = None
        if method_planning_mode in {"EXACT", "HARD_LOCK"} and not legacy_method_lock:
            methods = {row["choice_id"]: row for row in next(row for row in self.options()["categories"] if row["slot_id"] == "method_choice")["choices"]}
            method_id = selected_method_ids[0]
            method = methods.get(method_id)
            if method is None:
                raise FoundryError("NS1R_METHOD_ID_UNKNOWN", "The selected Method is not available.", details={"method_id": method_id})
            authority = method.get("method_planning") or {}
            compatibility = method_path_compatibility(required_path_ids, method)
            if compatibility["missing_path_ids"]:
                raise FoundryError(
                    "CHARACTER_SHEET_METHOD_PATH_MISMATCH",
                    "The selected Method does not support every required advancing Path.",
                    details={
                        "method_id": method_id,
                        "required_path_ids": compatibility["required_path_ids"],
                        "proposed_method_granted_path_ids": compatibility["granted_path_ids"],
                        "unsupported_path_ids": compatibility["missing_path_ids"],
                    },
                )
            exact_method_access_plan = authority_service.resolve_initial_method_access(
                method_id,
                route_choice=method_route_choice,
                owner_annotation=method_learning_note,
            )
            planning_preferences["method_exact_choice_id"] = method_id
        if method_preference_id:
            methods = {row["choice_id"]: row for row in next(row for row in self.options()["categories"] if row["slot_id"] == "method_choice")["choices"]}
            if method_preference_id not in methods:
                raise FoundryError("NS1R_METHOD_ID_UNKNOWN", "The Method preference is not accepted authority.", details={"method_id": method_preference_id})
            planning_preferences["method_preference_id"] = method_preference_id
        pack_locks = self._resolved_pack_locks({**selected_choice_records, **preference_choice_records})
        # Legacy character-sheet categories are blueprint intent, not acquisition
        # events. Only the explicit CAT2 grant fields may create/count canonical
        # Aspect and talent grants. This preserves existing projects while keeping
        # automatic, free-grant, and ordinary acquisition accounting fail-closed.
        explicit_grant_submission = any(
            value is not None
            for value in (canonical_aspect_ids, aspect_free_talent_grants, ordinary_talent_ids)
        )
        acquired_aspects = list(canonical_aspect_ids or [])
        ordinary_talents = list(ordinary_talent_ids or [])
        free_grants = dict(aspect_free_talent_grants or {})
        self._validate_creator_ready_acquisitions(acquired_aspects)
        exact_non_aspect_ids = sorted({choice_id for values in locked_choices.values() for choice_id in values})
        canonical_context = {
            "target_cl": target_cl,
            "acquired_aspect_ids": acquired_aspects,
            "free_talent_grants": free_grants,
            "ordinary_talent_ids": ordinary_talents,
            # Exact IDs are harmless in more than one typed set; the shared
            # evaluator checks equality against the predicate's controlling ID.
            "path_ids": exact_non_aspect_ids,
            "subpath_or_tradition_ids": exact_non_aspect_ids,
            "method_ids": exact_non_aspect_ids,
            "foundation_or_feature_ids": exact_non_aspect_ids,
            "character_feature_ids": exact_non_aspect_ids,
        }
        canonical_grant_plan = self.canonical_catalog.validate_grant_plan_for_initial_creation(
            **canonical_context
        ) if explicit_grant_submission else self.canonical_catalog.creator_projection_for_initial_creation(**canonical_context)
        canonical_character_projection = self.canonical_catalog.owner_projection_for_character(canonical_grant_plan)
        from character_creation.acquisition_choices import FIELD, validate as validate_acquisition_choices
        acquired_choices = validate_acquisition_choices(
            [choice_id for values in locked_choices.values() for choice_id in values], acquisition_choices)
        preferred_record_ids = [choice_id for values in locked_choices.values() for choice_id in values]
        preferred_record_ids.extend(planning_preferences.get("aspect_priority_ids", []))
        preferred_record_ids.extend(planning_preferences.get("talent_priority_ids", []))
        # A typed source is owner input. The form's default ("Original character")
        # and a blank source are builder defaults.
        source_typed_by_owner = bool(str(source_reference or "").strip()) and source_reference != "Original character"
        # Ability scores the owner fixed. Auto-only point buy is a builder default.
        ability_typed_by_owner = bool(point_buy.get("fixed_scores"))
        # Aspect and talent acquisitions the owner chose. Same test as the commit path
        # (_commit_normal_first_cycle_catalog_choices). An explicit submission with
        # nothing in it is not owner input.
        grants_typed_by_owner = bool(acquired_aspects or free_grants or ordinary_talents)
        user_locks: list[dict[str, Any]] = [
            _user_lock("character.identity.display_name", requested_working_name or None),
            _user_lock("concept", requested_concept),
            _user_lock("source_reference", source_reference or "Original character", builder_default=not source_typed_by_owner),
            # Level, power band and mode are owner-editable form fields. Only the
            # documented form default is a builder default; any other value was
            # chosen by the owner and is owner input.
            _user_lock("target_cl", target_cl, builder_default=target_cl == BUILDER_FORM_DEFAULT_TARGET_CL),
            _user_lock("power_band", power_band, builder_default=power_band == BUILDER_FORM_DEFAULT_POWER_BAND),
            _user_lock("character_sheet.creation_mode", creation_mode, builder_default=creation_mode == BUILDER_FORM_DEFAULT_CREATION_MODE),
            _user_lock("character_sheet.generation_route", generation_route, builder_default=True),
            _user_lock("character_sheet.ability_point_buy", point_buy, builder_default=not ability_typed_by_owner),
            _user_lock("character_sheet.locked_choices", deepcopy(locked_choices)),
            _user_lock("character_sheet.planning_preferences", deepcopy(planning_preferences)),
            _user_lock("character_sheet.method_planning_mode", method_planning_mode, builder_default=True),
            _user_lock("character_sheet.method_access_plan", deepcopy(exact_method_access_plan), builder_default=True),
            _user_lock("character_sheet.canonical_grant_plan", deepcopy(canonical_grant_plan), builder_default=not grants_typed_by_owner),
            _user_lock(
                CATALOG_GRANT_ORIGIN_FIELD,
                (
                    CATALOG_GRANT_ORIGIN_EXPLICIT
                    if explicit_grant_submission
                    else CATALOG_GRANT_ORIGIN_PROJECTION
                ),
                builder_default=not grants_typed_by_owner,
            ),
            _user_lock("character_sheet.canonical_character_projection", deepcopy(canonical_character_projection), builder_default=True),
            _user_lock("character_sheet.non_aspect_access_sources", deepcopy(access_source_records or [])),
            _user_lock("character_sheet.path_method_compatibility", deepcopy(path_method_contract), builder_default=True),
        ]
        if acquired_choices:
            user_locks.append({"field": FIELD, "value": acquired_choices})
        if preferred_record_ids:
            user_locks.append({"field": "preferred_record_ids", "value": preferred_record_ids})
        gear_preferences = self._validated_gear_preferences(gear_preference_ids)
        if gear_preferences:
            user_locks.append({"field": "character_sheet.gear_preferences", "value": gear_preferences})
        if autogen_seed is not None:
            from character_creation.creative_controller import seeded_picker

            if not seeded_picker.valid_seed(autogen_seed):
                raise FoundryError("CHARACTER_SHEET_AUTOGEN_SEED_INVALID", "A seed is 1-64 letters, digits, dots, dashes, colons or underscores.")
            user_locks.append({"field": seeded_picker.SEED_LOCK_FIELD, "value": autogen_seed})
        # A Defensive Discipline (and any other CL1 build choice) answered at creation is recorded on the sheet. A
        # client that sends answers must answer every pick its locked Paths offer, so a form can never half-answer;
        # the same resolver as level-up rejects unknown, non-owned or non-offered picks before anything is saved. A
        # client that sends no answers at all (automation, quick creation) creates the character with the feature
        # unchosen: the compiler reads the weakest printed save and the table offers the pick later.
        if feature_choices is not None and (creation_mode != "quick" or locked_choices.get("path_choice")):
            from character_creation.feature_choices import creation_features, creation_refusal, menu, resolve as resolve_feature_choices

            picks = {str(key): str(value) for key, value in feature_choices.items()}
            offered = creation_features(locked_choices.get("path_choice", []))
            unanswered = [row for row in menu(offered) if row["feature_id"] not in picks]
            if unanswered:
                raise FoundryError("CHARACTER_FEATURE_CHOICE_REQUIRED", creation_refusal(unanswered[0]), status_code=409)
            resolve_feature_choices(offered, picks, required=True)
            if picks:
                user_locks.append({"field": "character_sheet.feature_choices", "value": picks})
        non_aspect = {
            "target_cl": target_cl,
            "path_ids": required_path_ids,
            "method_id": (locked_choices.get("method_choice") or [None])[0],
            "foundation_id": (locked_choices.get("foundation_choice") or [None])[0],
            "background_id": (locked_choices.get("background_choice") or [None])[0],
            "access_source_records": access_source_records or [],
            "path_attainment_by_id": {path_id: target_cl for path_id in required_path_ids},
            "subpath_ids": locked_choices.get("subpath_choice", []),
            "background_route_ids": self._resolved_background_routes(
                locked_choices, background_route_ids or {}, authority=authority_service,
            ),
        }
        return {
            "working_name": project_working_name,
            "quality_target": power_band,
            "pack_locks": pack_locks,
            "choice_pack_ids": sorted({
                row["pack_id"] for row in (*selected_choice_records.values(), *preference_choice_records.values())
            }),
            "user_locks": user_locks,
            "non_aspect": non_aspect,
            "character_sheet": {
                "creation_mode": creation_mode,
                "generation_route": generation_route,
                "ability_point_buy": point_buy,
                "locked_choices": locked_choices,
                "planning_preferences": planning_preferences,
                "method_planning_mode": method_planning_mode,
                "canonical_grant_plan": canonical_grant_plan,
                "canonical_character_projection": canonical_character_projection,
                "path_method_compatibility": path_method_contract,
                "auto_completion_required": {
                    "ability_scores": bool(point_buy["auto_abilities"]),
                    "unfilled_categories": [config["slot_id"] for config in CATEGORY_CONFIG if config["slot_id"] not in locked_choices],
                },
                "stage": "blueprint_intent_only",
            },
        }


    def creation_non_aspect_state(
        self, project_id: str, choices: dict[str, Any], *, persist: bool,
    ) -> dict[str, Any]:
        authority = NonAspectAuthorityService(self.db)
        initialize = authority.initialize_for_project if persist else authority.validate_initial_state
        return initialize(
            project_id, **choices, trusted_initial_creation=True,
            _initial_creation_authority=_TRUSTED_INITIAL_CREATION_BOUNDARY,
        )

    def create_project(self, *, project_id_override: str | None = None, **form: Any) -> dict[str, Any]:
        draft = self.validate_creation_form(**form)
        with self.db.transaction(atomic=True):
            result = self.projects.create_project(
                working_name=draft["working_name"],
                pack_locks=draft["pack_locks"],
                quality_target=draft["quality_target"],
                user_locks=draft["user_locks"],
                source_evidence=[],
                builder_persistence_state="temporary",
                project_id_override=project_id_override,
            )
            non_aspect_state = self.creation_non_aspect_state(
                result["project_id"], draft["non_aspect"], persist=True,
            )
        return {**result, "character_sheet": {**draft["character_sheet"], "non_aspect_state": non_aspect_state}}
