from __future__ import annotations

import json
import re
import unicodedata
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable, Mapping

from app.core import FoundryError
from aspect_component_authority import build_aspect_automatic_component_authority
from rule_files import rule_json


CANONICAL_STATUS = "CAT3_P1R_CANONICAL_CATALOG_SOURCE_READY_FOR_INDEPENDENT_REVIEW"
AUTHORITY_RELATIVE_PATH = Path("catalog_authority") / "cat3" / "generated" / "catalog_authority.v1.json"
EXPECTED_SCHEMA = "Tianxia.CAT3.CanonicalCatalogAuthority.v1"
EXPECTED_ASPECTS = 85
REALM_ENTRY_CL = {"Mortal": 1, "Foundation": 5, "Core Formation": 10, "Nascent Soul": 15, "Immortal": 20}


def _authored_insights() -> list:
    """Body Refining supplements. A stale authority pin is a build error, surfaced by name, never an empty list.

    This is the strict lookup: it is called only where a Body Refining Insight id is resolved, so the
    named build error cannot break an unrelated character's catalog (BRS1F25 lead review).
    """
    try:
        from factory_authoring.body_refining_variants import authored_insights

        return authored_insights()
    except ValueError as exc:
        raise FoundryError(
            "CANONICAL_BODY_REFINING_PIN_STALE",
            "The Body Refining version authority does not verify against its pinned hash or source. Update the pin in factory_authoring/body_refining_variants.py to the checked-in authority.",
            details={"cause": str(exc), "authority": "authority/Tianxia_Body_Refining_Variants_R1.json"},
            status_code=500,
        ) from exc


def _supplement_listing() -> list:
    """Body Refining supplements for a catalog listing, or none while the authority pin is stale.

    A listing serves every character's Grow screen, so it must not fail over a Body Refining build
    error: the CAT3 records are still served, the supplements are simply absent, and get_insight keeps
    naming CANONICAL_BODY_REFINING_PIN_STALE whenever a Body Refining Insight is actually looked up.
    """
    try:
        return _authored_insights()
    except FoundryError:
        return []


def _normalize_name(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value)).replace("’", "'").replace("‘", "'").replace("â€™", "'").replace("â€˜", "'")
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def _first_line(value: str) -> str:
    return next((line.strip() for line in value.splitlines() if line.strip()), "")


def structural_realm_requirement(predicate: Mapping[str, Any], talent: Mapping[str, Any]) -> int | None:
    """Resolve a duplicated realm reference from its exact typed source clause.

    CAT3 retained some realm phrases both as a realm predicate and as a named
    structural reference. The latter is the same prerequisite, not a separate
    feature acquisition. Require the companion's exact clause, alternative,
    wording and provenance; other structural requirements remain untouched.
    """
    if predicate.get("kind") != "structural_authority" or predicate.get("scope") != "acquisition":
        return None
    aspect = talent.get("owning_canonical_aspect_id")
    if not isinstance(aspect, str) or not aspect.startswith("tianxia.aspect."):
        return None
    if not predicate.get("clause_id") or not predicate.get("alternative_id") or not predicate.get("source_provenance"):
        return None
    matches = []
    for other in talent.get("typed_prerequisites") or []:
        realm = other.get("value")
        if other.get("kind") != "realm" or realm not in REALM_ENTRY_CL:
            continue
        phrase = f"{realm} Realm"
        target = "tianxia.structural." + aspect.removeprefix("tianxia.aspect.") + "." + _normalize_name(phrase).replace(" ", "_")
        if (predicate.get("target_id") == target and predicate.get("display_name") == phrase
                and predicate.get("raw_text") == phrase and other.get("raw_text") == phrase
                and all(other.get(key) == predicate.get(key) for key in
                        ("clause_id", "alternative_id", "scope", "source_provenance"))):
            matches.append(REALM_ENTRY_CL[realm])
    return matches[0] if len(matches) == 1 else None


def _realm_for_cl(target_cl: int) -> str:
    if target_cl >= 20:
        return "Immortal"
    if target_cl >= 15:
        return "Nascent Soul"
    if target_cl >= 10:
        return "Core Formation"
    if target_cl >= 5:
        return "Foundation"
    return "Mortal"


def _base_ability_row(row: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(row)
    # The generated CAT3 registry deliberately retains compiler diagnostics for
    # audit/recovery.  They are not part of the owner-facing automatic
    # component packet, however, and some historical diagnostics contain the
    # literal placeholder marker.  Keep the source identity/classification
    # fields while excluding only those QA prose fields from runtime
    # projections and grant locks; the generated registry itself remains
    # untouched and its record commitment is still carried below.
    result.pop("source_matrix_implementation_path", None)
    source_matrix = result.get("source_matrix")
    if isinstance(source_matrix, dict):
        source_matrix.pop("implementation_path", None)
    result["owning_canonical_aspect_id"] = row.get("mapped_canonical_aspect_id")
    result["base_ability_id"] = row.get("runtime_component_id") or row.get("candidate_record_id")
    result["source_row_id"] = row.get("source_row_id") or row.get("candidate_record_id")
    result["source_reference"] = deepcopy(row.get("source_provenance") or {})
    result["automatic_grant"] = True
    result["owner_removable"] = False
    result["counts_as_talent_choice"] = False
    result["counts_as_advancement_talent"] = False
    result["counts_as_training_talent"] = False
    return result


class CanonicalCatalogAuthorityService:
    """Sole CAT3 runtime reader and exact prerequisite evaluator."""

    _GLOBAL_DATA_CACHE: dict[tuple[str, int, int], dict[str, Any]] = {}

    def __init__(self, root_dir: Path, *, evidence_resolver: Callable[[str, str], dict[str, Any]] | None = None):
        self.root_dir = Path(root_dir).resolve()
        self.authority_path = self.root_dir / AUTHORITY_RELATIVE_PATH
        self._loaded: dict[str, Any] | None = None
        self._evidence_resolver = evidence_resolver

    def _load(self) -> dict[str, Any]:
        if self._loaded is not None:
            return self._loaded
        if not self.authority_path.is_file():
            raise FoundryError(
                "CANONICAL_CATALOG_AUTHORITY_MISSING",
                "The compiled CAT3 canonical catalog authority is missing.",
                details={"path": str(self.authority_path)}, status_code=503,
            )
        stat = self.authority_path.stat()
        cache_key = (str(self.authority_path), stat.st_size, stat.st_mtime_ns)
        cached = self._GLOBAL_DATA_CACHE.get(cache_key)
        if cached is not None:
            self._loaded = cached
            return cached
        try:
            document = rule_json(self.authority_path)
        except (OSError, json.JSONDecodeError) as exc:
            raise FoundryError(
                "CANONICAL_CATALOG_AUTHORITY_INVALID",
                "The compiled CAT3 canonical catalog authority cannot be read.",
                details={"path": str(self.authority_path)}, status_code=503,
            ) from exc
        if document.get("schema") != EXPECTED_SCHEMA:
            raise FoundryError(
                "CANONICAL_CATALOG_SCHEMA_INVALID",
                "The compiled catalog schema is not the accepted CAT3 schema.",
                details={"declared": document.get("schema"), "required": EXPECTED_SCHEMA}, status_code=503,
            )
        counts = document.get("counts") or {}
        aspects = document.get("aspects") or []
        talents = document.get("talents") or []
        memberships = document.get("memberships") or []
        insights = document.get("insights") or []
        aspect_base_ability_authority = document.get("aspect_base_ability_authority") or []
        aspect_by_id = {row["canonical_aspect_id"]: row for row in aspects}
        talent_by_id = {row["canonical_talent_id"]: row for row in talents}
        insight_by_id = {row["canonical_insight_id"]: row for row in insights if row.get("canonical_insight_id")}
        if len(insight_by_id) != len(insights):
            raise FoundryError("CANONICAL_INSIGHT_DUPLICATE_ID", "Compiled CAT3 authority contains duplicate canonical Insight IDs.", status_code=503)
        if len(aspect_by_id) != len(aspects) or len(talent_by_id) != len(talents):
            raise FoundryError("CANONICAL_CATALOG_DUPLICATE_ID", "Compiled CAT3 authority contains duplicate canonical IDs.", status_code=503)
        by_aspect: dict[str, list[str]] = {aspect_id: [] for aspect_id in aspect_by_id}
        for edge in memberships:
            by_aspect[edge["canonical_aspect_id"]].append(edge["canonical_talent_id"])
        alias_to_id = {_normalize_name(row["display_name"]): row["canonical_aspect_id"] for row in aspects}
        for row in document.get("aspect_aliases_and_noncanonical_labels") or []:
            if row.get("canonical_aspect_id"):
                alias_to_id[_normalize_name(row["label"])] = row["canonical_aspect_id"]
        for row in aspects:
            for alias in row.get("aliases") or []:
                alias_to_id[_normalize_name(alias)] = row["canonical_aspect_id"]
        migration_to_id = {
            row["legacy_id"]: row["canonical_id"]
            for row in document.get("stable_id_migrations") or []
            if row.get("record_type") == "talent" and row.get("legacy_id") and row.get("canonical_id")
        }
        legacy_non_talent_by_id = {
            row["record_id"]: row for row in document.get("legacy_non_talent_findings") or [] if row.get("record_id")
        }
        # "<Talent> Stat Block" entries are creature or formation descriptions
        # that belong to their parent talent (Corpse Servant, Grave Formation);
        # the compendium authored them as talent rows but they are not
        # selectable talents (Aspect Compendium; backend plan R2). Classify
        # them exactly like the compiler's own legacy non-talent findings so
        # every consumer (wizard picker, coverage, grant plan) agrees.
        stat_block_ids = [row["canonical_talent_id"] for row in talents if str(row.get("display_name") or "").endswith(" Stat Block")]
        if stat_block_ids:
            moved = {talent_id: talent_by_id[talent_id] for talent_id in stat_block_ids}
            for talent_id, row in moved.items():
                parent_name = str(row.get("display_name") or "")[: -len(" Stat Block")].strip()
                legacy_non_talent_by_id.setdefault(talent_id, {
                    "record_id": talent_id,
                    "display_name": row.get("display_name"),
                    "legacy_source_aspect_name": row.get("owning_canonical_aspect_name"),
                    "finding": "stat_block_component_of_parent_talent",
                    "parent_talent_display_name": parent_name,
                    "source_citation": deepcopy(row.get("source_provenance")),
                })
                talent_by_id.pop(talent_id, None)
                aspect_id = row.get("owning_canonical_aspect_id")
                if aspect_id in by_aspect:
                    by_aspect[aspect_id] = [value for value in by_aspect[aspect_id] if value != talent_id]
            talents = [row for row in talents if row["canonical_talent_id"] not in moved]
            counts = dict(counts)
            for key in ("canonical_talents", "ordinary_talents", "memberships"):
                if isinstance(counts.get(key), int):
                    counts[key] = counts[key] - len(moved)
        base_by_aspect: dict[str, list[dict[str, Any]]] = {aspect_id: [] for aspect_id in aspect_by_id}
        base_source_rows_by_component: dict[str, list[dict[str, Any]]] = {}
        seen_components: set[str] = set()
        for row in document.get("automatic_base_abilities") or []:
            aspect_id = row.get("mapped_canonical_aspect_id")
            projected = _base_ability_row(row)
            component_id = projected.get("base_ability_id")
            base_source_rows_by_component.setdefault(str(component_id), []).append(projected)
            if aspect_id in base_by_aspect and component_id not in seen_components:
                base_by_aspect[aspect_id].append(projected)
                seen_components.add(str(component_id))
        base_package_by_aspect: dict[str, list[dict[str, Any]]] = {aspect_id: [] for aspect_id in aspect_by_id}
        base_package_source_rows_by_component: dict[str, list[dict[str, Any]]] = {}
        seen_package_components: set[str] = set()
        for row in aspect_base_ability_authority:
            aspect_id = row.get("mapped_canonical_aspect_id")
            projected = _base_ability_row(row)
            component_id = str(projected.get("base_ability_id"))
            base_package_source_rows_by_component.setdefault(component_id, []).append(projected)
            if aspect_id in base_package_by_aspect and component_id not in seen_package_components:
                base_package_by_aspect[aspect_id].append(projected)
                seen_package_components.add(component_id)
        if len(base_package_by_aspect) != EXPECTED_ASPECTS or any(not rows for rows in base_package_by_aspect.values()):
            raise FoundryError(
                "CANONICAL_ASPECT_BASE_PACKAGE_INVALID",
                "Every canonical Aspect must expose a non-empty source-bound automatic base package.",
                details={"empty_aspect_ids": sorted(aspect_id for aspect_id, rows in base_package_by_aspect.items() if not rows)}, status_code=503,
            )
        loaded = {
            "document": document, "source": document.get("source_authority") or {}, "counts": counts,
            "aspects": aspects, "talents": talents, "aspect_by_id": aspect_by_id,
            "talent_by_id": talent_by_id, "by_aspect": by_aspect, "alias_to_id": alias_to_id,
            "migration_to_id": migration_to_id, "legacy_non_talent_by_id": legacy_non_talent_by_id,
            "insights": insights, "insight_by_id": insight_by_id,
            "base_by_aspect": base_by_aspect, "base_source_rows_by_component": base_source_rows_by_component,
            "base_package_by_aspect": base_package_by_aspect,
            "base_package_source_rows_by_component": base_package_source_rows_by_component,
        }
        self._GLOBAL_DATA_CACHE[cache_key] = loaded
        self._loaded = loaded
        return loaded

    def status(self) -> dict[str, Any]:
        try:
            data = self._load()
        except FoundryError as exc:
            return {"ready": False, "status": "CANONICAL_CATALOG_AUTHORITY_BLOCKED", "error": exc.to_dict()["error"], "canonical_aspect_count": 0, "canonical_talent_count": 0}
        counts = data["counts"]
        return {
            "schema": "TianxiaFactory.CanonicalCatalogAuthorityStatus.v1", "ready": True,
            "status": CANONICAL_STATUS, "compiler_version": data["document"]["compiler_version"],
            "bible_pin": data["source"].get("source_pack") or "", "bible_stamp": data["source"].get("source_version") or "",
            "canonical_aspect_count": counts["canonical_aspects"], "canonical_talent_count": counts["canonical_talents"],
            "canonical_membership_count": counts["memberships"], "ordinary_talent_count": counts["ordinary_talents"],
            "restricted_or_secret_talent_count": counts["restricted_or_secret_talents"],
            "background_only_route_count": counts["background_only_routes"], "quarantined_count": counts["quarantined_records"],
            "automatic_base_ability_source_row_count": counts["automatic_base_ability_records"],
            "automatic_base_ability_unique_count": counts["automatic_base_ability_unique_components"],
            "resolved_aspect_base_ability_source_component_count": counts.get("resolved_aspect_base_ability_source_components", 0),
            "resolved_aspect_base_ability_unique_count": counts.get("resolved_aspect_base_ability_unique_components", 0),
            "resolved_aspect_base_ability_aspect_count": counts.get("resolved_aspect_base_ability_aspects", 0),
            "canonical_insight_count": counts.get("canonical_insights", len(data["insights"])),
            "selectable_insight_count": counts.get("selectable_insights", sum(row.get("selectable") is True for row in data["insights"])),
            "insight_source_occurrence_count": counts.get("insight_source_occurrences", sum(len(row.get("source_occurrences") or []) for row in data["insights"])),
            "unresolved_acquisition_talent_count": counts.get("unresolved_acquisition_talents", 0),
            "fencing_alias_target": data["alias_to_id"].get(_normalize_name("Fencing")),
            "harvesting_alias_target": data["alias_to_id"].get(_normalize_name("Harvesting and Gathering")),
            "authority_commitment_sha256": data["document"]["registry_commitment_sha256"],
            "raw_catalog_preserved": True, "owner_projection_ready": True,
        }

    def resolve_aspect_id(self, value: str) -> str | None:
        if not isinstance(value, str) or not value.strip():
            return None
        data = self._load()
        return value if value in data["aspect_by_id"] else data["alias_to_id"].get(_normalize_name(value))

    def resolve_talent_id(self, value: str) -> str | None:
        data = self._load()
        if value in data["talent_by_id"]:
            return value
        migrated = data["migration_to_id"].get(value)
        return migrated if migrated in data["talent_by_id"] else None

    def _aspect_row(self, row: dict[str, Any], *, include_full: bool = False) -> dict[str, Any]:
        data = self._load()
        result = deepcopy(row)
        legacy_package = deepcopy(data["base_by_aspect"].get(row["canonical_aspect_id"], []))
        resolved_package = deepcopy(data["base_package_by_aspect"].get(row["canonical_aspect_id"], []))
        # The historical field remains the compact P1A compatibility surface;
        # the resolved package is the source-bound owner-facing authority for
        # all 85 Aspects.  ``get_aspect`` promotes it into the main field.
        result["automatic_base_abilities"] = resolved_package if include_full else legacy_package
        result["resolved_automatic_base_abilities"] = resolved_package
        result["automatic_component_authority"] = build_aspect_automatic_component_authority(
            row["canonical_aspect_id"],
            resolved_package,
            source_identity={
                "source_path": row["source_provenance"].get("source_path"),
                "source_hash": row["source_provenance"].get("source_file_sha256"),
                "source_anchor": row["source_provenance"].get("source_anchor"),
                "source_record_commitment_sha256": row.get("record_commitment_sha256"),
            },
        )
        result["automatic_base_ability_package"] = deepcopy(row.get("automatic_base_ability_package") or {
            "status": "resolved_source_bound", "component_count": len(resolved_package),
        })
        result["short_description"] = _first_line(row.get("full_description") or "")
        result["source_reference"] = deepcopy(row["source_provenance"])
        result["source_pack"] = row["source_provenance"]["source_pack"]
        result["stable_id"] = row["canonical_aspect_id"]
        result["creator_disposition"] = "selectable_with_prerequisites"
        result["prerequisite_summary"] = "Available once the character meets its requirements."
        if not include_full:
            result.pop("full_description", None)
            result.pop("full_exact_source_text", None)
        return result

    def _talent_row(self, row: dict[str, Any]) -> dict[str, Any]:
        result = deepcopy(row)
        result["short_description"] = _first_line(row.get("full_description") or "")
        result["source_reference"] = deepcopy(row["source_provenance"])
        result["acquisition_route"] = deepcopy(row["acquisition_routes"])
        result["selection_disposition"] = "ORDINARY" if row["ordinary_talent"] else "ACCESS_PROVENANCE_REQUIRED"
        result["restriction_status"] = "ordinary" if row["access_category"] == "Open" else "provenance_labeled"
        result["typed_constraints"] = deepcopy(row["typed_prerequisites"])
        result["prerequisite_evaluation_status"] = row["prerequisite_evaluation_status"]
        result["creator_selectability_can_be_evaluated_safely"] = row["creator_selectability_can_be_evaluated_safely"]
        result["unresolved_reason"] = row.get("unresolved_reason")
        return result

    def list_aspects(self, *, q: str | None = None) -> dict[str, Any]:
        data = self._load()
        query = _normalize_name(q or "")
        rows = [
            self._aspect_row(row) for row in data["aspects"]
            if not query or query in _normalize_name(row["display_name"]) or any(query in _normalize_name(alias) for alias in row.get("aliases") or [])
        ]
        return {"schema": "TianxiaFactory.CanonicalAspectCollection.v1", "projection": "canonical_owner_facing", "count": len(rows), "records": rows}

    def list_talents(self, *, q: str | None = None) -> dict[str, Any]:
        data = self._load()
        query = _normalize_name(q or "")
        rows = [
            self._talent_row(data["talent_by_id"][talent_id]) for talent_id in data["talent_by_id"]
            if not query or query in _normalize_name(data["talent_by_id"][talent_id]["display_name"] + " " + data["talent_by_id"][talent_id]["full_description"])
        ]
        rows.sort(key=lambda row: (row["owning_canonical_aspect_name"].casefold(), row["minimum_cl"], row["display_name"].casefold(), row["canonical_talent_id"]))
        return {"schema": "TianxiaFactory.CanonicalTalentCollection.v1", "projection": "canonical_owner_facing", "canonical_aspect_id": None, "count": len(rows), "records": rows}

    @staticmethod
    def _insight_row(row: dict[str, Any], *, include_full: bool = False) -> dict[str, Any]:
        result = deepcopy(row)
        raw = row.get("raw_source_record") or {}
        full_text = next(
            (str(raw.get(key)) for key in ("full_rules_text", "rules_text", "full_description", "description") if isinstance(raw.get(key), str) and raw.get(key).strip()),
            "",
        )
        result["short_description"] = _first_line(full_text)
        result["full_description"] = full_text
        result["source_reference"] = deepcopy(row.get("source_provenance") or {})
        result["source_prerequisites_text"] = raw.get("source_prerequisites_text") or raw.get("prerequisites") or ""
        result["prerequisite_relations"] = deepcopy(row.get("prerequisites") or [])
        result["source_occurrence_count"] = len(row.get("source_occurrences") or [])
        result["owner_selectable"] = row.get("selectable") is True
        result["selection_disposition"] = "selectable" if row.get("selectable") is True else "retained_reference_only"
        if not include_full:
            result.pop("raw_source_record", None)
            result.pop("full_exact_source_text", None)
        return result

    def list_insights(self) -> dict[str, Any]:
        data = self._load()
        query = _normalize_name("")
        # Source-backed supplements fill missing printed records, never replace
        # an existing CAT3 Insight or alter its prerequisites.
        existing = data["insight_by_id"]
        supplements = [row for row in _supplement_listing() if row["canonical_insight_id"] not in existing]
        rows = [
            self._insight_row(row, include_full=True)
            for row in [*data["insights"], *supplements]
            if (not query
                or query in _normalize_name(str(row.get("display_name") or ""))
                or query in _normalize_name(str((row.get("raw_source_record") or {}).get("full_rules_text") or "")))
        ]
        rows.sort(key=lambda row: (str(row.get("insight_authority_type") or "").casefold(), str(row.get("display_name") or "").casefold(), row["canonical_insight_id"]))
        return {"schema": "TianxiaFactory.CanonicalInsightCollection.v1", "projection": "canonical_owner_facing", "count": len(rows), "records": rows}

    def get_aspect(self, value: str) -> dict[str, Any]:
        data = self._load()
        resolved = self.resolve_aspect_id(value)
        if not resolved:
            raise FoundryError("CANONICAL_ASPECT_NOT_FOUND", "That Aspect or alias does not resolve to CAT3 canonical authority.", details={"value": value}, status_code=404)
        aspect = self._aspect_row(data["aspect_by_id"][resolved], include_full=True)
        aspect["talents"] = [self._talent_row(data["talent_by_id"][talent_id]) for talent_id in data["by_aspect"][resolved]]
        aspect["alias_resolution"] = {"input": value, "canonical_aspect_id": resolved, "canonical_display_name": aspect["display_name"]}
        return aspect

    def get_talent(self, talent_id: str) -> dict[str, Any]:
        data = self._load()
        resolved = self.resolve_talent_id(talent_id)
        if not resolved:
            finding = data["legacy_non_talent_by_id"].get(talent_id)
            if finding:
                raise FoundryError(
                    "CANONICAL_LEGACY_NON_TALENT",
                    "That legacy identifier is preserved for review compatibility but is not a selectable Talent.",
                    details={"talent_id": talent_id, "finding": deepcopy(finding)}, status_code=404,
                )
            raise FoundryError("CANONICAL_TALENT_NOT_FOUND", "That Talent is not in CAT3 canonical authority.", details={"talent_id": talent_id}, status_code=404)
        row = self._talent_row(data["talent_by_id"][resolved])
        row["migration_resolution"] = {"input": talent_id, "canonical_talent_id": resolved}
        return row

    def diagnostics(self) -> dict[str, Any]:
        data = self._load()
        source_rows = [_base_ability_row(row) for row in data["document"]["automatic_base_abilities"]]
        runtime_records = [deepcopy(row) for rows in data["base_by_aspect"].values() for row in rows]
        resolved_records = [deepcopy(row) for rows in data["base_package_by_aspect"].values() for row in rows]
        return {
            "schema": "TianxiaFactory.CanonicalCatalogDiagnostics.v1", "status": self.status(),
            "background_only_routes": deepcopy(data["document"]["background_only_routes"]),
            "automatic_base_abilities": {
                "source_row_count": len(source_rows), "unique_component_count": len(runtime_records),
                "source_rows": source_rows, "records": runtime_records,
                "aliases": deepcopy(data["document"].get("automatic_base_ability_aliases") or []),
            },
            "resolved_aspect_base_abilities": {
                "source_component_count": len(data["document"].get("aspect_base_ability_authority") or []),
                "resolved_aspect_count": len(data["base_package_by_aspect"]),
                "unique_component_count": len(resolved_records),
                "records": resolved_records,
            },
            "insights": {
                "record_count": len(data["insights"]),
                "selectable_count": sum(row.get("selectable") is True for row in data["insights"]),
                "source_occurrence_count": sum(len(row.get("source_occurrences") or []) for row in data["insights"]),
                "records": [self._insight_row(row, include_full=False) for row in data["insights"]],
            },
            "stable_id_migrations": deepcopy(data["document"]["stable_id_migrations"]),
            "legacy_non_talent_findings": deepcopy(data["document"]["legacy_non_talent_findings"]),
            "noncanonical_labels": deepcopy(data["document"]["aspect_aliases_and_noncanonical_labels"]),
        }


_TALENT_ASPECT_IDS: dict[str, str] | None = None


def talent_aspect_ids() -> dict[str, str]:
    """Talent id -> owning Aspect id, for every canonical Talent (both id styles)."""
    global _TALENT_ASPECT_IDS
    if _TALENT_ASPECT_IDS is None:
        path = Path(__file__).resolve().parents[1] / "catalog_authority/cat3/generated/matrices/talent_prerequisite_matrix.json"
        owners: dict[str, str] = {}
        for row in json.loads(path.read_text(encoding="utf-8")):
            talent_id = row.get("canonical_talent_id")
            for predicate in row.get("typed_prerequisites") or []:
                if predicate.get("kind") == "owning_aspect" and isinstance(predicate.get("target_id"), str) and isinstance(talent_id, str):
                    owners[talent_id] = predicate["target_id"]
                    break
        _TALENT_ASPECT_IDS = owners
    return _TALENT_ASPECT_IDS
