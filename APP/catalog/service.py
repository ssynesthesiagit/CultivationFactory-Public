from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from copy import deepcopy
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from canonical_catalog import CanonicalCatalogAuthorityService
from bible_sections import STORE_PATH as BIBLE_SECTION_STORE, section_store
from contracts.canonical import core_catalog_record
from contracts.registry import SchemaRegistry, ContractValidationError
from content_packs.identity import PACK_HASH_SENTINEL
from content_packs.membership import record_shipped_pack
from aspect_component_authority import build_aspect_automatic_component_authority
from stage2.insight_authority import compile_insight_stage2_authority
from creation_training_authority import OPEN_ACCESS_CATEGORIES, CREATION_TRAINING_ASPECT_KIND, CREATION_TRAINING_TALENT_KIND, CREATION_TRAINING_ASPECT_CHANNEL, CREATION_TRAINING_TALENT_CHANNEL

from app.core import (
    CORE_PACK_ID,
    CORE_PACK_VERSION,
    Database,
    FoundryError,
    canonical_json,
    sha256_bytes,
    sha256_file,
    sha256_json,
    sha256_text,
    stored_data_path,
    utcnow,
)

PROJECT_SCHEMA_VERSION = "TianxiaFoundry.CharacterProject.v1"
CATALOG_SCHEMA_VERSION = "TianxiaFoundry.RulesCatalogRecord.v1"
TRUSTED_EXTENSION_STATES = {"trusted_signed", "human_trusted_exact_archive"}
# SemVer with optional build metadata: code-shipped supplement packs install as `<declared>+<content digest>`.
BACKGROUND_PACK_ID = "tianxia.core.backgrounds.origins"
BACKGROUND_PACK_VERSION = "0.7.4"
CAT3_AUTHORITY_PATH = Path(__file__).resolve().parents[1] / "catalog_authority" / "cat3" / "generated" / "catalog_authority.v1.json"
CAT3_SOURCE_DIR = CAT3_AUTHORITY_PATH.parent.parent / "source"
CAT3_INSIGHT_TYPE_MAPPING_PATH = CAT3_SOURCE_DIR / "INSIGHT_TYPE_MAPPING.json"
CAT3_INSIGHT_GROUPING_INVENTORY_PATH = CAT3_SOURCE_DIR / "INSIGHT_GROUPING_INVENTORY.json"
C1A_TYPED_AUTHORITY_PATH = Path(__file__).with_name("typed_authority") / "C1A_Canonical_Typed_Authority_Pack_v1.json"
APP_ROOT = Path(__file__).resolve().parents[1]
# Book 6 of the pinned Bible is the printed source of every core-catalog item and Treasure Set.
ITEM_BIBLE_BOOKS = (
    "06_treasury_and_armory/02_custom_forging_and_materials.md",
    "06_treasury_and_armory/03_consumables_pills_and_talismans.md",
    "06_treasury_and_armory/04_treasures_and_artifacts.md",
)
ITEM_GRADE_TABLE_HEADING = "1. Treasure Grades & Refinement Ceilings"
# Book 1 of the pinned Bible is the printed source of every Origin Insight record.
ORIGIN_INSIGHTS_BOOK = "01_cultivators_handbook/14_origin_insights.md"


def _natural_version_key(value: str) -> tuple[tuple[int, Any], ...]:
    return tuple(
        (0, int(token)) if token.isdigit() else (1, token.casefold())
        for token in re.findall(r"[0-9]+|[A-Za-z]+", value)
    )


def _foundry_version_matches(version: str, version_range: str) -> bool:
    """Recognize the exact/one-sided ranges emitted by current pack tooling."""
    constraint = version_range.strip()
    if constraint.startswith("=="):
        return version == constraint[2:].strip()
    if constraint.startswith(">="):
        minimum = constraint[2:].strip()
        if not minimum:
            raise ValueError(version_range)
        return _natural_version_key(version) >= _natural_version_key(minimum)
    if constraint and not any(char in constraint for char in "<>=!~,* "):
        return version == constraint
    raise ValueError(version_range)


_PROMOTABLE_PREREQUISITE_OPERATORS = {"requires", "one_of", "all_of", "not"}


def _infer_relation_kind(target_id: str) -> str:
    lowered = target_id.lower()
    if target_id.startswith("TAL_") or ".talent." in lowered or ".background_talent." in lowered:
        return "talent"
    if ".aspect." in lowered or ".background_aspect." in lowered:
        return "aspect"
    if ".subpath." in lowered or ".tradition." in lowered:
        return "subpath"
    if ".path." in lowered:
        return "path"
    if target_id.startswith("METHOD-") or ".method" in lowered:
        return "method"
    if "foundation" in lowered:
        return "foundation"
    if ".insight." in lowered or ".origin_insight." in lowered or target_id.startswith("insight."):
        return "insight"
    return "record"


def promote_typed_retained_prerequisites(record: dict[str, Any]) -> bool:
    """Publish typed relations that ingestion parked as retained prerequisites.

    The canonical normalizer only admits a prerequisite relation into the
    ``legality.prerequisites`` contract when it carries a ``kind``.  The
    HF05ZVK talent projections emit fully typed ``{"operator": "requires",
    "target_id": "<record>"}`` relations without one, so 526 of 2,988 talents
    (every talent that requires an earlier talent, e.g. Bone Bastion requires
    Bone Ward) were parked as ``retained_prerequisites`` and coverage blocked
    them from creation with PREREQUISITE_NOT_NORMALIZED.  The Stage 2 and
    delegated validators evaluate ``operator`` and ``target_id`` only, so the
    relation is complete; ``kind`` is inferred from the target identifier.
    Returns True when the record was changed (caller re-hashes it).
    """

    compatibility = record.get("compatibility")
    factory = compatibility.get("factory") if isinstance(compatibility, dict) else None
    retained = factory.get("retained_prerequisites") if isinstance(factory, dict) else None
    if not isinstance(retained, list) or not retained:
        return False
    promoted: list[dict[str, Any]] = []
    still_retained: list[Any] = []
    for item in retained:
        target = item.get("target_id") or item.get("record_id") or item.get("canonical_id") if isinstance(item, dict) else None
        operator = item.get("operator", "requires") if isinstance(item, dict) else None
        if isinstance(item, dict) and isinstance(target, str) and target and operator in _PROMOTABLE_PREREQUISITE_OPERATORS and not item.get("kind"):
            promoted.append({"kind": _infer_relation_kind(target), "target_id": target, "operator": operator})
        else:
            still_retained.append(item)
    if not promoted:
        return False
    legality = record.get("legality")
    if not isinstance(legality, dict):
        legality = {}
        record["legality"] = legality
    existing = legality.get("prerequisites")
    existing = list(existing) if isinstance(existing, list) else []
    known = {(row.get("operator"), row.get("target_id")) for row in existing if isinstance(row, dict)}
    for row in promoted:
        if (row["operator"], row["target_id"]) not in known:
            existing.append(row)
            known.add((row["operator"], row["target_id"]))
    legality["prerequisites"] = existing
    if isinstance(record.get("prerequisites"), list):
        record["prerequisites"] = deepcopy(existing)
    factory["retained_prerequisites"] = still_retained
    return True


def derive_background_packages(record: dict[str, Any]) -> bool:
    """Derive ``background_packages`` for every Background.

    The Backgrounds chapter offers each Background as "Choose one" (Aspect,
    named talent) pairs.  The catalog encodes those pairs only as record
    dependencies: ``tianxia.background_aspect.<key>`` and
    ``tianxia.background_talent.<key>.<talent>``.  Pairs are derived by the
    shared Aspect key.  Returns True when changed.
    """

    if record.get("content_type") != "background":
        return False
    compatibility = record.get("compatibility")
    if not isinstance(compatibility, dict):
        return False
    factory = compatibility.setdefault("factory", {})
    if not isinstance(factory, dict):
        return False
    authority = factory.get("stage2_authority")
    if isinstance(authority, dict) and authority.get("background_packages"):
        return False
    dependencies = [value for value in record.get("dependencies") or [] if isinstance(value, str)]
    aspects = [value for value in dependencies if value.startswith("tianxia.background_aspect.")]
    talents = [value for value in dependencies if value.startswith("tianxia.background_talent.")]
    packages: list[dict[str, str]] = []
    for aspect_id in aspects:
        key = aspect_id.rsplit(".", 1)[-1]
        for talent_id in talents:
            parts = talent_id.split(".")
            if len(parts) >= 4 and parts[2] == key:
                packages.append({"aspect_record_id": aspect_id, "talent_record_id": talent_id})
    if not packages:
        return False
    if not isinstance(authority, dict):
        authority = {}
        factory["stage2_authority"] = authority
    authority["background_packages"] = packages
    return True


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _string_list(value: Any) -> list[str]:
    out: list[str] = []
    for item in _as_list(value):
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        elif isinstance(item, dict):
            for key in ("canonical_id", "record_id", "target_id", "id", "dependency_id"):
                if isinstance(item.get(key), str) and item[key].strip():
                    out.append(item[key].strip())
                    break
    return list(dict.fromkeys(out))


def _summary(raw: dict[str, Any], keys: tuple[str, ...] = ()) -> str:
    for key in keys + (
        "summary",
        "prose_summary",
        "overview",
        "identity",
        "full_rules_text",
        "description",
    ):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:8000]
        if isinstance(value, dict):
            return canonical_json(value)[:8000]
    return ""


def _first_line(value: str) -> str:
    return next((line.strip() for line in value.splitlines() if line.strip()), "")


def _source_anchor(record_id: str, index: int | None = None) -> str:
    return f"record:{record_id}" if index is None else f"record:{record_id}:index:{index}"


def _minimum_cl(raw: dict[str, Any]) -> int | None:
    for key in ("minimum_cl", "granted_at_cl", "cl", "source_cl"):
        value = raw.get(key)
        if isinstance(value, int):
            return value
        if isinstance(value, dict):
            for sub in ("minimum_cl", "base", "normal", "default"):
                if isinstance(value.get(sub), int):
                    return value[sub]
    return None


def _rule_slug(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value).replace("’", "'").replace("‘", "'")
    return re.sub(r"[^a-z0-9]+", "_", folded.casefold()).strip("_")


def _printed_metadata_fields(metadata: str) -> dict[str, str] | None:
    """One printed `**Key:** value · **Key:** value` line, or None when it is prose."""
    fields: dict[str, str] = {}
    for part in metadata.split(" · "):
        match = re.fullmatch(r"\*\*([A-Za-z ]+):\*\* (.+)", part) or re.fullmatch(r"\*([A-Za-z ]+): (.+)\*", part)
        if match is None:
            return None
        fields[match.group(1)] = match.group(2)
    return fields if "Grade" in fields else None


def _printed_grade_table() -> dict[str, tuple[str, int]]:
    """Book 6's printed Treasure Grades table: header word -> (full grade name, rank).

    The table is 06_treasury_and_armory/02_custom_forging_and_materials.md:7-15; its
    printed order is the grade order (Mortal < Spiritual < Saint < Sovereign < Imperial < Immortal).
    """
    from non_aspect_authority.subpath_excerpts import bible_sections

    section = bible_sections(ITEM_BIBLE_BOOKS[0], 2)[ITEM_GRADE_TABLE_HEADING]
    return {
        full.split()[0]: (full, rank)
        for rank, full in enumerate(re.findall(r"^\| \*\*([^*]+)\*\* \|", section.text, re.M))
    }


def _attunement_field(printed: str | None) -> dict[str, Any]:
    """The printed Attunement header as slots; an unprinted one is no attunement."""
    match = re.match(r"(\d+) Attunement Slot", printed or "")
    return {
        "required": bool(match) and int(match.group(1)) > 0,
        "slots": int(match.group(1)) if match else 0,
        "source_text": printed or "",
    }


def _normalize_record(
    *,
    record_id: str,
    content_type: str,
    display_name: str,
    source_path: str,
    source_hash: str,
    raw: dict[str, Any],
    pack_id: str = CORE_PACK_ID,
    pack_version: str = CORE_PACK_VERSION,
    authority: str = "canonical",
    publication_state: str = "published",
    source_anchor: str | None = None,
    summary: str = "",
    dependencies: Iterable[str] = (),
    acquisition_channels: Iterable[str] = (),
    unresolved_notes: Iterable[str] = (),
    selected_authority: bool = True,
) -> dict[str, Any]:
    deps = list(dict.fromkeys(x for x in dependencies if isinstance(x, str) and x))
    channels = list(dict.fromkeys(x for x in acquisition_channels if isinstance(x, str) and x)) or [
        "catalog-defined"
    ]
    return {
        "schema_version": "TianxiaFoundry.CatalogProjection.v1",
        "record_id": record_id,
        "content_type": content_type,
        "display_name": display_name,
        "pack_id": pack_id,
        "pack_version": pack_version,
        "authority": authority,
        "publication_state": publication_state,
        "source": {
            "path": source_path,
            "anchor": source_anchor or _source_anchor(record_id),
            "source_hash": source_hash,
        },
        "summary": summary,
        "minimum_cl": _minimum_cl(raw),
        "realm": raw.get("realm") if isinstance(raw.get("realm"), str) else None,
        "prerequisites": raw.get("prerequisites", []),
        "acquisition_channels": channels,
        "grants": raw.get("grants", []),
        "execution_records": raw.get("execution_templates")
        or raw.get("execution_records")
        or raw.get("mechanics")
        or [],
        "compatibility": raw.get("compatibility", {}),
        "dependencies": deps,
        "supersedes": raw.get("supersedes") or raw.get("superseded_by"),
        "unresolved_normalization_notes": list(unresolved_notes),
        "raw_record": raw,
        "selected_authority": selected_authority,
    }


def _inventory_key(path: Path, factory_root: Path, owner_root: Path) -> str:
    """Stable key for one declared input: factory-relative, app-relative, owner-relative, or external by name."""
    for prefix, base in (("factory", factory_root), ("app", APP_ROOT), ("owner", owner_root)):
        try:
            return f"{prefix}/{path.relative_to(base).as_posix()}"
        except ValueError:
            continue
    return f"external/{path.name}"


def _encoded(record: dict[str, Any]) -> dict[str, str]:
    """Each top-level value of a record as canonical JSON."""
    return {key: canonical_json(value) for key, value in record.items()}


def _joined(encoded: dict[str, str], *without: str) -> str:
    """The canonical JSON of a record, from its encoded values, without the named keys."""
    return "{" + ",".join(f'"{key}":{encoded[key]}' for key in sorted(encoded) if key not in without) + "}"


def _identify_pack(pack_id: str, declared_version: str, projections: list[dict[str, Any]]) -> tuple[str, str]:
    """Label a shipped pack's projections in place; return its installed version and pack hash.

    The version is ``<declared>+<12 hex>``: the hex digests the records the pack
    installs, so changed records install as a new pack row and unchanged ones
    reuse the installed row.  Used for the core pack and every supplement.
    """
    encoded = [_encoded(projection) for projection in projections]
    digests = sorted(sha256_text(_joined(row, "pack_version")) for row in encoded)
    pack_version = f"{declared_version}+{sha256_json(digests)[:12]}"
    for projection, row in zip(projections, encoded):
        projection["pack_version"] = pack_version
        row["pack_version"] = canonical_json(pack_version)
        projection["record_hash"] = sha256_text(_joined(row, "selected_authority"))
    pack_hash = sha256_json({
        "pack_id": pack_id,
        "version": pack_version,
        "projection_hashes": sorted(projection["record_hash"] for projection in projections),
    })
    return pack_version, pack_hash


def current_core_pack(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """The currently published core pack row (`version` and `pack_hash`), or None.

    Core packs install by content identity (see `_identify_pack`), so the
    installed row - not the CORE_PACK_VERSION constant - is the current core identity.
    """
    row = conn.execute(
        "SELECT version,pack_hash FROM content_packs WHERE pack_id=? AND lifecycle_state='published' ORDER BY installed_at DESC,version DESC LIMIT 1",
        (CORE_PACK_ID,),
    ).fetchone()
    if row is None:
        return None
    return {"version": row["version"], "pack_hash": row["pack_hash"]}


def _drop_pack_versions(conn: sqlite3.Connection, pack_id: str, *, keep: str | None = None) -> None:
    """Remove a shipped pack's versions, except ``keep``."""
    stale = [row["version"] for row in conn.execute(
        "SELECT version FROM content_packs WHERE pack_id=? AND version IS NOT ?", (pack_id, keep)).fetchall()]
    for version in stale:
        conn.execute("DELETE FROM catalog_fts WHERE row_id IN(SELECT row_id FROM catalog_records WHERE pack_id=? AND pack_version=?)", (pack_id, version))
        conn.execute("DELETE FROM content_pack_record_membership WHERE pack_id=? AND pack_version=?", (pack_id, version))
        conn.execute("DELETE FROM content_packs WHERE pack_id=? AND version=?", (pack_id, version))


def _publish_pack_version(conn: sqlite3.Connection, pack_id: str, pack_version: str) -> None:
    """Publish the installed row; it replaces the pack's other versions."""
    conn.execute(
        "UPDATE content_packs SET lifecycle_state='published' WHERE pack_id=? AND version=?",
        (pack_id, pack_version),
    )
    _drop_pack_versions(conn, pack_id, keep=pack_version)


FOUNDATIONS_AUTHORITY = APP_ROOT / "non_aspect_authority/authority/Foundation_Runtime_Authority_v0_4C.json"
BACKGROUND_AUTHORITY = APP_ROOT / "non_aspect_authority/authority/Background_Core_Authority_v1.json"
BACKGROUND_ROUTES = APP_ROOT / "catalog_authority/cat1/data/background_origin_talent_routes.v1.json"


def _bind_stage2_authority(record: dict[str, Any], stage2_authority: dict[str, Any]) -> None:
    """Give a projection its Stage 2 authority, on the record and inside its raw source record."""
    compatibility = dict(record["compatibility"])
    compatibility["factory"] = {**compatibility.get("factory", {}), "stage2_authority": stage2_authority}
    record["compatibility"] = compatibility
    record["raw_record"] = {**record["raw_record"], "compatibility": compatibility}


class CoreCatalogImporter:
    """Read-only importer for the structured authority surfaces in HF05ZVK-R1H."""

    def __init__(self, factory_root: Path, *, owner_root: Path | None = None):
        # `factory_root` is kept for existing callers; the importer reads only
        # the pinned Bible and repo authority files, never the old Factory zip.
        self.factory_root = factory_root.resolve()
        self.owner_root = owner_root or Path(__file__).resolve().parents[1]

    def _apply_typed_authority(self, records: Iterable[dict[str, Any]], pack: dict[str, Any], *, supplemental_pack_id: str = CORE_PACK_ID, supplemental_pack_version: str = CORE_PACK_VERSION, emit_supplemental: bool = True) -> Iterable[dict[str, Any]]:
        entries = pack.get("records", {})
        seen: set[str] = set()
        for record in records:
            rid = record["record_id"]
            entry = entries.get(rid)
            projected_raw = (
                (record.get("compatibility") or {}).get("factory", {}).get("raw_projection", {}).get("raw_record")
            ) or {}
            is_cat3 = str(((record.get("raw_record") or projected_raw)).get("compiler_version", "")).startswith("CAT3-")
            if entry:
                merged_stage2_authority = deepcopy(entry["stage2_authority"])
                if is_cat3 and record.get("content_type") == "talent":
                    merged_stage2_authority["access_category"] = projected_raw.get("access_category", "Open")
                    merged_stage2_authority["acquisition_provenance_predicate_ids"] = [
                        p["predicate_id"]
                        for p in projected_raw.get("typed_prerequisites", [])
                        if isinstance(p, dict)
                        and p.get("scope") == "acquisition"
                        and p.get("kind") == "acquisition_provenance"
                        and isinstance(p.get("predicate_id"), str)
                    ]
                    if (
                        projected_raw.get("acquisition_provenance_required") is True
                        and not merged_stage2_authority["acquisition_provenance_predicate_ids"]
                    ):
                        merged_stage2_authority["acquisition_provenance_predicate_ids"] = [
                            f"implicit:{rid}:acquisition_provenance"
                        ]
                _bind_stage2_authority(record, merged_stage2_authority)
                # C1A is a sealed official design-time normalization for only
                # these exact source-bound records. Promote this bounded slice
                # to selectable published authority without changing any other
                # catalog record or parsing prose at runtime.
                record["authority"] = "canonical"
                record["publication_state"] = "published"
                record["selected_authority"] = True
                record["unresolved_normalization_notes"] = []
                allowed_channels = entry["stage2_authority"].get("allowed_channels") or []
                if allowed_channels:
                    record["acquisition_channels"] = list(allowed_channels)
                seen.add(rid)
            elif record.get("content_type") == "path_feature" and isinstance(record.get("minimum_cl"), int):
                _bind_stage2_authority(record, {
                    "authority_complete": True,
                    "allowed_kinds": ["level_advance"],
                    "allowed_channels": ["level-advance"],
                    "minimum_cl": record["minimum_cl"],
                    "level_talent_capacity": 1,
                    "trained_choice_capacity": 3,
                    "rule_id": f"catalog.{rid}.path-progression.v1",
                })
                seen.add(rid)
            elif is_cat3:
                raw = record.get("raw_record") or (
                    (record.get("compatibility") or {}).get("factory", {}).get("raw_projection", {}).get("raw_record")
                ) or {}
                content_type = record.get("content_type")
                stage2_authority: dict[str, Any] | None = None
                if content_type == "aspect":
                    access_category = raw.get("access_category")
                    creation_training_allowed = access_category is None or access_category in OPEN_ACCESS_CATEGORIES
                    allowed_kinds = [
                        "sect_trial_aspect_acquisition",
                        "ai_bootstrap_aspect_acquisition",
                        "aspect_training_attempt",
                    ]
                    allowed_channels = [
                        "sect-trial-cl1-aspect",
                        "ai-bootstrap-free-cl1-aspect",
                        "known-source-training",
                    ]
                    if creation_training_allowed:
                        allowed_kinds.append(CREATION_TRAINING_ASPECT_KIND)
                        allowed_channels.append(CREATION_TRAINING_ASPECT_CHANNEL)
                    stage2_authority = {
                        "authority_complete": True,
                        "allowed_kinds": allowed_kinds,
                        "allowed_channels": allowed_channels,
                        "rule_id": f"cat3.{rid}.aspect-acquisition.v1",
                    }
                elif content_type == "cultivation_insight" and raw.get("selectable") is True:
                    stage2_authority = compile_insight_stage2_authority(raw, rid)
                elif content_type == "talent" and raw.get("creator_selectability_can_be_evaluated_safely") is True:
                    access_category = raw.get("access_category")
                    creation_training_allowed = access_category in OPEN_ACCESS_CATEGORIES
                    stage2_authority = {
                        "authority_complete": True,
                        "allowed_kinds": [
                            "sect_trial_talent_acquisition",
                            "ai_bootstrap_talent_acquisition",
                            "level_talent_acquisition",
                            "talent_training_attempt",
                            "new_aspect_bonus_talent_acquisition",
                        ],
                        "allowed_channels": [
                            "sect-trial-cl1-level-talent",
                            "ai-bootstrap-free-cl1-talent",
                            "level-choice",
                            "known-source-training",
                            "new-aspect-bonus",
                        ],
                        "aspect_id": raw.get("owning_canonical_aspect_id"),
                        "minimum_cl": raw.get("minimum_cl"),
                        "access_category": raw.get("access_category", "Open"),
                        "acquisition_provenance_predicate_ids": [
                            p["predicate_id"]
                            for p in raw.get("typed_prerequisites", [])
                            if isinstance(p, dict)
                            and p.get("scope") == "acquisition"
                            and p.get("kind") == "acquisition_provenance"
                            and isinstance(p.get("predicate_id"), str)
                        ],
                        "rule_id": f"cat3.{rid}.talent-acquisition.v1",
                    }
                    if creation_training_allowed:
                        stage2_authority["allowed_kinds"].append(CREATION_TRAINING_TALENT_KIND)
                        stage2_authority["allowed_channels"].append(CREATION_TRAINING_TALENT_CHANNEL)
                    if (
                        raw.get("acquisition_provenance_required") is True
                        and not stage2_authority["acquisition_provenance_predicate_ids"]
                    ):
                        stage2_authority["acquisition_provenance_predicate_ids"] = [
                            f"implicit:{rid}:acquisition_provenance"
                        ]
                if stage2_authority:
                    _bind_stage2_authority(record, stage2_authority)
                    if content_type == "talent":
                        predicates = [
                            p for p in raw.get("typed_prerequisites", [])
                            if isinstance(p, dict)
                            and p.get("scope") == "acquisition"
                            and p.get("resolution_status") == "resolved"
                            and isinstance(p.get("target_id"), str)
                            and p.get("kind") in {"talent", "path", "subpath_or_tradition", "method", "foundation_or_feature", "character_feature"}
                        ]
                        # The Stage-2 relation contract is conjunctive. Only
                        # publish relations from authored clauses with one
                        # alternative; OR clauses remain governed by the shared
                        # canonical evaluator and are not flattened here.
                        clause_alternatives = {
                            clause_id: {
                                p.get("alternative_id")
                                for p in predicates
                                if p.get("clause_id") == clause_id
                            }
                            for clause_id in {
                                p.get("clause_id") for p in predicates if p.get("clause_id")
                            }
                        }
                        record["prerequisites"] = [
                            {"operator": "requires", "target_id": p["target_id"]}
                            for p in predicates
                            if not p.get("clause_id")
                            or len(clause_alternatives[p.get("clause_id")]) == 1
                        ]
                seen.add(rid)
            yield record
        if not emit_supplemental:
            return
        for rid, entry in sorted(entries.items()):
            supplemental = entry.get("supplemental_record")
            if not supplemental or rid in seen:
                continue
            raw = {"compatibility": {"factory": {"stage2_authority": deepcopy(entry["stage2_authority"])}}}
            yield _normalize_record(
                record_id=rid,
                content_type=supplemental["content_type"],
                display_name=supplemental["display_name"],
                source_path=entry["source"]["path"],
                source_hash=entry["source"]["source_hash"],
                source_anchor=entry["source"]["anchor"],
                raw=raw,
                pack_id=supplemental_pack_id,
                pack_version=supplemental_pack_version,
                summary=supplemental.get("summary", ""),
                dependencies=supplemental.get("dependencies", []),
                acquisition_channels=entry["stage2_authority"].get("allowed_channels", []) or entry["stage2_authority"].get("allowed_kinds", []) or ["grant-only"],
            )

    def records_for_rebuild(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """The core pack's and the Background pack's projections."""
        pack = _json(C1A_TYPED_AUTHORITY_PATH)
        return list(self._core_records(pack)), list(self._background_records(pack))

    def _core_records(self, pack: dict[str, Any]) -> Iterable[dict[str, Any]]:
        base = list(self._paths()) + list(self._subpaths()) + list(self._cat3_talents_and_aspects()) + list(self._foundations()) + list(self._items()) + list(self._methods()) + list(self._source_document_records(pack))
        yield from self._apply_typed_authority(base, pack)

    def _source_document_records(self, pack: dict[str, Any]) -> Iterable[dict[str, Any]]:
        """Source documents C1A binds to an event, but no base reader projects.

        starting_state is bound to the RULES_SOURCE_MANIFEST source-document
        record (tianxia.source.canon.authority.manifest.p2a.json) and C1A
        carries that record's Stage 2 authority. The manifest is not a catalog of
        its own, so emit the record from the C1A source binding instead of
        re-reading the retired reference-source inventory.
        """
        for rid, entry in sorted((pack.get("records") or {}).items()):
            stage2 = entry.get("stage2_authority") or {}
            if entry.get("supplemental_record") or "starting_state" not in (stage2.get("allowed_kinds") or []):
                continue
            source = entry.get("source") or {}
            source_path = str(source.get("path") or "")
            yield _normalize_record(
                record_id=rid,
                content_type="source_document",
                display_name=Path(source_path).name or rid,
                source_path=source_path,
                source_hash=str(source.get("source_hash") or ""),
                source_anchor=source.get("anchor"),
                raw={"path": source_path},
                summary="Reference-only source document bound by the C1A typed authority.",
                acquisition_channels=["not-selectable"],
                authority="reference-only",
                publication_state="validated",
                selected_authority=False,
            )

    def source_inventory_hash(self) -> str:
        paths = [
            CAT3_AUTHORITY_PATH,
            C1A_TYPED_AUTHORITY_PATH,
            *(APP_ROOT / "authority/bible" / book for book in ITEM_BIBLE_BOOKS),
            FOUNDATIONS_AUTHORITY,
            BIBLE_SECTION_STORE,
            CAT3_INSIGHT_TYPE_MAPPING_PATH,
            CAT3_INSIGHT_GROUPING_INVENTORY_PATH,
        ]
        inventory: dict[str, str] = {}
        for source_path in paths:
            try:
                key = str(source_path.relative_to(self.factory_root))
            except ValueError:
                key = f"runtime_authority/{source_path.name}"
            inventory[key] = sha256_file(source_path)
        return sha256_json(inventory)

    def declared_inputs(self) -> list[Path]:
        """THE declared input list: every file the importer may read, and nothing else.

        `catalog_inventory_hash` hashes exactly these files. The guard test in
        tests/test_empyreal_administrator_lock_inventory.py fails if any importer read falls outside
        this list, so a new importer input cannot be left out of the sync check.
        Dynamic inputs (typed-pack sources, tool-proficiency evidence, the Aspect
        manifest's compendium, owner Subpath documents) are declared here too.
        """
        from non_aspect_authority.owner_subpaths import load_owner_subpaths
        from character_creation.starting_proficiency_authority import TOOL_REGISTRY_PATH

        paths: list[Path] = [
            FOUNDATIONS_AUTHORITY,
            *(APP_ROOT / "authority/bible" / book for book in ITEM_BIBLE_BOOKS),
            APP_ROOT / "authority/bible" / ORIGIN_INSIGHTS_BOOK,
            BIBLE_SECTION_STORE,
            APP_ROOT / "non_aspect_authority/authority/Tianxia_Path_Index_Master_P2A.json",
            APP_ROOT / "non_aspect_authority/authority/body_refining.path_index.p2a.json",
            APP_ROOT / "non_aspect_authority/authority/qi_cultivation.path_index.p2a.json",
            APP_ROOT / "non_aspect_authority/authority/spirit_awakening.path_index.p2a.json",
            APP_ROOT / "non_aspect_authority/authority/Tianxia_Subpath_Tradition_Index_Master_P2B.json",
            BACKGROUND_AUTHORITY, BACKGROUND_ROUTES,
            CAT3_AUTHORITY_PATH,
            CAT3_INSIGHT_TYPE_MAPPING_PATH,
            CAT3_INSIGHT_GROUPING_INVENTORY_PATH,
            C1A_TYPED_AUTHORITY_PATH,
            TOOL_REGISTRY_PATH,
        ]
        # Dynamic sources are Bible-prefixed only; every typed-pack and tool
        # registry source on the pinned Bible is declared under APP_ROOT.
        typed_pack = _json(C1A_TYPED_AUTHORITY_PATH)
        for entry in (typed_pack.get("records") or {}).values():
            source_rel = str((entry.get("source") or {}).get("path", ""))
            if source_rel.startswith("authority/bible/"):
                paths.append(APP_ROOT / source_rel)
        registry = _json(TOOL_REGISTRY_PATH)
        for tool in registry.get("tools", []):
            for evidence in tool.get("printed_in", []):
                if evidence["source_path"].startswith("authority/bible/"):
                    paths.append(APP_ROOT / evidence["source_path"])
        _, owner_commitments = load_owner_subpaths(self.owner_root)
        paths.extend(self.owner_root / relative for relative in owner_commitments)
        unique: dict[str, Path] = {}
        for path in paths:
            unique.setdefault(str(path), path)
        return [unique[key] for key in sorted(unique)]

    def catalog_inventory_hash(self) -> str:
        """Hash of exactly the declared input list (see `declared_inputs`).

        Stored on each catalog build. Startup rebuilds whenever the stored value
        differs from this one, so a catalog never silently lags any file it reads.
        """
        inventory: dict[str, str] = {}
        for path in self.declared_inputs():
            key = _inventory_key(path, self.factory_root, self.owner_root)
            inventory[key] = sha256_file(path) if path.is_file() else "MISSING"
        return sha256_json(inventory)

    def _background_records(self, pack: dict[str, Any]) -> Iterable[dict[str, Any]]:
        yield from self._apply_typed_authority(
            list(self._origins()) + list(self._backgrounds()) + list(self._tool_proficiencies()), pack,
            supplemental_pack_id=BACKGROUND_PACK_ID, supplemental_pack_version=BACKGROUND_PACK_VERSION,
            emit_supplemental=False,
        )

    def owner_subpath_supplements(self) -> list[dict[str, Any]]:
        """Each owner-authored Subpath pack as projections with its declared version (no writes)."""
        from non_aspect_authority.owner_subpaths import load_owner_subpaths
        rows, commitments = load_owner_subpaths(self.owner_root)
        supplements = []
        for relative, digest in commitments.items():
            document = _json(self.owner_root / relative)
            pack_id, version = document["pack_id"], document["pack_version"]
            entry_ids = {entry["canonical_id"] for entry in document["entries"]}
            projections = [
                _normalize_record(record_id=row["canonical_id"], content_type="subpath",
                    display_name=row["display_name"], source_path=relative, source_hash=digest,
                    raw=row, summary=str((row.get("identity") or {}).get("primary_role") or row.get("description") or row["display_name"]),
                    dependencies=[row["owning_path_id"]], acquisition_channels=["subpath-selection"],
                    pack_id=pack_id, pack_version=version)
                for row in rows
                if row["canonical_id"] in entry_ids
            ]
            supplements.append({"pack_id": pack_id, "pack_version": version, "projections": projections})
        return supplements

    def _tool_proficiencies(self) -> Iterable[dict[str, Any]]:
        """Project the Tool Proficiency Registry as catalog records.

        Every registry entry is a tool, kit, supplies, utensils or vehicle proficiency.
        """
        from character_creation.starting_proficiency_authority import tool_proficiency_registry

        registry = tool_proficiency_registry()
        for tool in registry["tools"]:
            first = tool["printed_in"][0]
            # The record is the tool itself; registry-wide identity (hash,
            # scope) stays out of it so trade and language additions to the
            # registry never rebind unchanged tool records.
            raw = {**tool, "registry_id": registry["registry_id"]}
            yield _normalize_record(
                record_id=tool["tool_id"],
                content_type="tool_proficiency",
                display_name=tool["display_name"],
                source_path=first["source_path"],
                source_hash=first["source_hash"],
                source_anchor=first["source_anchor"],
                raw=raw,
                summary=(
                    f"Proficiency with {tool['display_name']}: a {tool['kind']} proficiency printed in the campaign's "
                    f"Background, Origin Insight or ItemBook rules"
                    + (" (counts as an artisan's tool)." if tool["artisan"] else ".")
                ),
                acquisition_channels=["starting-proficiency"],
                pack_id=BACKGROUND_PACK_ID,
                pack_version=BACKGROUND_PACK_VERSION,
            )

    def _cat3_talents_and_aspects(self) -> Iterable[dict[str, Any]]:
        """Project the compiled CAT3 registry; never parse Markdown at runtime."""
        authority = CanonicalCatalogAuthorityService(APP_ROOT)._load()["document"]
        source = authority["source_authority"]
        packet_sections = {
            rid: (path, section)
            for path, sections in section_store(BIBLE_SECTION_STORE).items()
            for section in sections.values()
            for rid in section.get("packet_record_ids", ())
        }

        def printed_record(rid, row):
            if rid in packet_sections:
                path, section = packet_sections[rid]
                text = section["text"]
                return ({"source_path": path, "source_hash": section["source_file_sha256"],
                         "source_anchor": f"line:{section['line_start']}", "summary": text},
                        {**row, "full_description": text, "full_exact_source_text": text})
            provenance = row.get("source_provenance") or {}
            return ({"source_path": provenance.get("source_path") or source.get("source_path") or "authority/bible",
                     "source_hash": provenance.get("source_file_sha256") or source.get("source_pack") or "",
                     "source_anchor": provenance.get("source_anchor") or "",
                     "summary": _first_line(row.get("full_description") or "")}, row)

        for aspect in authority["aspects"]:
            component_packet = build_aspect_automatic_component_authority(
                aspect["canonical_aspect_id"],
                deepcopy(aspect.get("resolved_automatic_base_abilities") or aspect.get("automatic_base_abilities") or []),
                source_identity={
                    "source_path": source.get("source_path") or "authority/bible",
                    "source_hash": source.get("source_pack") or "",
                    "source_anchor": aspect["source_provenance"].get("source_anchor") or "",
                    "source_record_commitment_sha256": aspect.get("record_commitment_sha256"),
                },
            )
            citation, raw = printed_record(aspect["canonical_aspect_id"], aspect)
            yield _normalize_record(
                record_id=aspect["canonical_aspect_id"],
                content_type="aspect",
                display_name=aspect["display_name"],
                **citation,
                raw={
                    **raw,
                    "automatic_component_authority": component_packet,
                    "authority_coverage": {"disposition": "cat3_compiled"},
                    "authority_summary": {"status": "CAT3_COMPILED", "stable_id": aspect["canonical_aspect_id"]},
                },
                dependencies=[],
                acquisition_channels=["aspect-acquisition"],
            )
        for talent in authority["talents"]:
            citation, raw = printed_record(talent["canonical_talent_id"], talent)
            yield _normalize_record(
                record_id=talent["canonical_talent_id"],
                content_type="talent",
                display_name=talent["display_name"],
                **citation,
                raw={
                    **raw,
                    "authority_coverage": {"disposition": "cat3_compiled"},
                    "authority_summary": {"status": "CAT3_COMPILED", "stable_id": talent["canonical_talent_id"]},
                    "summary": citation["summary"],
                    "minimum_cl": talent["minimum_cl"],
                },
                dependencies=[talent["owning_canonical_aspect_id"]],
                acquisition_channels=talent["acquisition_routes"],
            )
        for insight in authority.get("insights") or []:
            selectable = bool(insight.get("selectable"))
            source_reference = insight.get("source_provenance") or {}
            raw = dict(insight.get("raw_source_record") or {})
            raw.update({
                "compiler_version": authority["compiler_version"],
                "record_id": insight["canonical_insight_id"],
                "canonical_id": insight["canonical_insight_id"],
                "display_name": insight["display_name"],
                "source_prerequisites_text": raw.get("prerequisites"),
                "prerequisites": insight.get("prerequisites") or [],
                "insight_authority_type": insight["insight_authority_type"],
                "insight_group": insight["insight_group"],
                "hierarchy_path": insight.get("hierarchy_path") or [],
                "owning_canonical_aspect_ids": insight.get("owning_canonical_aspect_ids") or [],
                "owning_canonical_aspect_id": insight.get("owning_canonical_aspect_id"),
                "source_occurrences": insight.get("source_occurrences") or [],
                "source_occurrence_count": insight.get("source_occurrence_count"),
                "source_record_ids": insight.get("source_record_ids") or [],
                "collision_disposition": insight.get("collision_disposition"),
                "restoration_lineage": insight.get("restoration_lineage"),
                "source_authority": insight.get("raw_source_record", {}).get("source_authority") or {},
                "canonical_insight_id": insight["canonical_insight_id"],
            })
            yield _normalize_record(
                record_id=insight["canonical_insight_id"],
                content_type="cultivation_insight",
                display_name=insight["display_name"],
                source_path=source_reference["source_file"],
                source_hash=source_reference["source_file_sha256"],
                source_anchor=source_reference["source_anchor"],
                raw=raw,
                summary=_summary(raw),
                dependencies=_string_list(insight.get("owning_canonical_aspect_ids") or []) + [
                    relation["target_id"] for relation in insight.get("prerequisites") or []
                    if isinstance(relation, dict) and isinstance(relation.get("target_id"), str)
                ],
                acquisition_channels=["cultivation-insight-selection"] if selectable else ["reference-only"],
                unresolved_notes=[] if selectable else ["This retained source concept is not selectable."],
                authority="canonical" if selectable else "reference-only",
                publication_state="published" if selectable else "validated",
                selected_authority=selectable,
            )
        role_to_content_type = {
            "path_expression": "aspect_path_expression",
            "aspect_base_ability": "aspect_base_ability",
            "cultivation_insight": "aspect_cultivation_insight",
            "variant_expression": "aspect_variant_expression",
            "structural_label": "aspect_source_structure",
            "aspect_rule": "aspect_rule",
            "aspect_route_anchor": "aspect_route_anchor",
            "unresolved_candidate": "unresolved_talent_candidate",
            "unresolved_source_heading": "unresolved_talent_candidate",
            "descriptive_or_unclassified": "aspect_source_structure",
        }
        for finding in authority["legacy_non_talent_findings"]:
            role = finding["source_role"]
            raw = {
                **finding,
                "compiler_version": authority["compiler_version"],
                "r6_6_5_source_role": role,
                "r6_6_5_source_citation": finding.get("source_citation") or [],
                "r6_6_5_selectable_talent": False,
            }
            yield _normalize_record(
                record_id=finding["record_id"],
                content_type=role_to_content_type.get(role, "aspect_source_structure"),
                display_name=finding["display_name"],
                source_path=finding.get("source_path") or "",
                source_hash=finding.get("source_hash") or "",
                source_anchor=finding.get("source_anchor"),
                raw=raw,
                authority="unresolved" if role.startswith("unresolved") else "reference-only",
                publication_state="reference-only",
                dependencies=[],
                acquisition_channels=["reference-only"],
                selected_authority=False,
            )

    def _paths(self) -> Iterable[dict[str, Any]]:
        path = APP_ROOT / "non_aspect_authority/authority/Tianxia_Path_Index_Master_P2A.json"
        rel = path.relative_to(APP_ROOT).as_posix()
        data = _json(path)
        source_hash = sha256_file(path)
        for raw in data.get("paths", []):
            rid = raw["canonical_id"]
            yield _normalize_record(
                record_id=rid,
                content_type="path",
                display_name=raw["display_name"],
                source_path=rel,
                source_hash=source_hash,
                raw=raw,
                summary=_summary(raw, ("display_name",)),
                dependencies=_string_list(raw.get("dependencies")),
                acquisition_channels=["path-selection"],
            )
        for detailed_name in (
            "body_refining.path_index.p2a.json",
            "qi_cultivation.path_index.p2a.json",
            "spirit_awakening.path_index.p2a.json",
        ):
            p = APP_ROOT / "non_aspect_authority/authority" / detailed_name
            d = _json(p)
            h = sha256_file(p)
            relp = p.relative_to(APP_ROOT).as_posix()
            from non_aspect_authority.subpath_excerpts import resolve_bible

            for raw in d.get("features", []):
                rid = raw["canonical_id"]
                resolved = resolve_bible(rid, "")
                yield _normalize_record(
                    record_id=rid,
                    content_type="path_feature",
                    display_name=raw.get("display_name", rid),
                    source_path=relp,
                    source_hash=h,
                    raw=raw,
                    summary=(resolved[0] if resolved else "") or raw.get("display_name", rid),
                    dependencies=_string_list(raw.get("shared_rule_id"))
                    + _string_list(raw.get("dependencies")),
                    acquisition_channels=["path-progression"],
                )

    def _subpaths(self) -> Iterable[dict[str, Any]]:
        path = APP_ROOT / "non_aspect_authority/authority/Tianxia_Subpath_Tradition_Index_Master_P2B.json"
        rel = path.relative_to(APP_ROOT).as_posix()
        data = _json(path)
        h = sha256_file(path)
        from non_aspect_authority.subpath_excerpts import resolve_bible

        for raw in data.get("entries", []):
            rid = raw["canonical_id"]
            option_type = str(raw.get("option_type", "subpath")).lower()
            ctype = "tradition" if "tradition" in option_type else "subpath"
            deps = [raw.get("owning_path_id")]
            resolved = resolve_bible(rid, "")
            yield _normalize_record(
                record_id=rid,
                content_type=ctype,
                display_name=raw.get("display_name", rid),
                source_path=rel,
                source_hash=h,
                raw=raw,
                summary=(resolved[0] if resolved else "") or raw.get("display_name", rid),
                dependencies=[x for x in deps if isinstance(x, str)],
                acquisition_channels=["subpath-selection" if ctype == "subpath" else "tradition-selection"],
            )
            for fp in raw.get("feature_progression", []) if isinstance(raw.get("feature_progression"), list) else []:
                if not isinstance(fp, dict):
                    continue
                cl = fp.get("cl")
                features = fp.get("features") or fp.get("feature") or []
                for idx, feature in enumerate(_as_list(features)):
                    if isinstance(feature, dict):
                        fid = feature.get("canonical_id") or feature.get("feature_id")
                        if not fid:
                            fid = f"{rid}.feature.cl{cl}.{idx+1}"
                        name = feature.get("display_name") or feature.get("name") or fid
                        raw_feature = dict(feature)
                    else:
                        name = str(feature)
                        fid = f"{rid}.feature.cl{cl}.{idx+1}"
                        raw_feature = {"name": name, "cl": cl}
                    yield _normalize_record(
                        record_id=fid,
                        content_type=f"{ctype}_feature",
                        display_name=name,
                        source_path=rel,
                        source_hash=h,
                        raw=raw_feature,
                        summary=_summary(raw_feature, ("rules_text", "effect")),
                        dependencies=[rid],
                        acquisition_channels=["subpath-progression"],
                    )

    def _origins(self) -> Iterable[dict[str, Any]]:
        rel = f"authority/bible/{ORIGIN_INSIGHTS_BOOK}"
        path = APP_ROOT / rel
        text = path.read_text(encoding="utf-8")
        source_hash = sha256_file(path)
        matches = list(re.finditer(r"(?m)^###\s+(\d+)\.\s+(.+?)\s*$", text))
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            name = match.group(2).strip()
            section = text[match.start():end].strip()
            # The benefit is the printed prose after the Proficiency line;
            # a printed Benefit label, when present, is part of that prose.
            body = re.sub(r"(?m)^\*\*Proficiency:\*\*.*$", "", section)
            body = "\n".join(body.splitlines()[1:])
            benefit = " ".join(re.sub(r"\*\*Benefit\.\*\*\s*", "", body).split())
            record_id = f"tianxia.origin_insight.{_rule_slug(name)}"
            raw = {
                "number": int(match.group(1)),
                "name": name,
                "benefit": benefit,
                "full_rules_text": section,
            }
            yield _normalize_record(
                record_id=record_id,
                content_type="origin_insight",
                display_name=name,
                source_path=rel,
                source_hash=source_hash,
                source_anchor=f"heading:{match.group(1)}-{_rule_slug(name)}",
                raw=raw,
                summary=raw["benefit"],
                acquisition_channels=["origin-insight-selection"],
                pack_id=BACKGROUND_PACK_ID,
                pack_version=BACKGROUND_PACK_VERSION,
            )

    def _backgrounds(self) -> Iterable[dict[str, Any]]:
        from non_aspect_authority.background_route_links import BACKGROUND_ROUTE_IDS, ROUTE_TARGETS
        from bible_sections import anchored_section

        routes = {r["background_route_record_id"]: r for r in _json(BACKGROUND_ROUTES)["records"]}
        choices = {}
        for row in _json(BACKGROUND_AUTHORITY)["backgrounds"]:
            rid = row["background_id"]
            name = row["display_name"]
            src = row["source"]
            section = anchored_section(src["path"], src["anchor"], BIBLE_SECTION_STORE)
            text = section["text"]
            source = dict(source_path=src["path"], source_hash=src["source_file_sha256"],
                          source_anchor=src["anchor"], pack_id=BACKGROUND_PACK_ID, pack_version=BACKGROUND_PACK_VERSION)
            talent_ids = list(BACKGROUND_ROUTE_IDS[rid])
            aspect_ids = list(dict.fromkeys(ROUTE_TARGETS[t][1] for t in talent_ids))
            origins = ["tianxia.origin_insight." + _rule_slug(label) for label in row["origin_insight"]["suggested_options"]]
            for tid in talent_ids:
                route = routes[tid]
                sid = ROUTE_TARGETS[tid][1]
                aspect_name = route["canonical_aspect_name"]
                for choice_id, kind, display, deps in (
                    (sid, "background_aspect", aspect_name, []),
                    (tid, "background_talent", route["display_name"], [sid]),
                ):
                    if choice_id not in choices:
                        raw = {"name": display.removesuffix(f" ({aspect_name})"), "backgrounds": []}
                        if deps:
                            raw.update(aspect_name=aspect_name, aspect_id=sid, printed_rule=text)
                        choices[choice_id] = dict(record_id=choice_id, content_type=kind, display_name=display,
                                                  raw=raw, summary=text, dependencies=deps,
                                                  acquisition_channels=[kind.replace("_", "-") + "-selection"], **source)
                    backgrounds = choices[choice_id]["raw"]["backgrounds"]
                    if name not in backgrounds:
                        backgrounds.append(name)
            yield _normalize_record(
                record_id=rid, content_type="background", display_name=name,
                raw={"name": name, "section": text, "aspect_ids": aspect_ids, "talent_ids": talent_ids,
                     "origin_insight_ids": origins},
                summary=text, dependencies=aspect_ids + talent_ids + origins,
                acquisition_channels=["background-selection"], **source,
            )
        for choice_id in sorted(choices):
            yield _normalize_record(**choices[choice_id])

    def _foundations(self) -> Iterable[dict[str, Any]]:
        # OD6 rebuilt this registry from Bible Book 4: each record carries its
        # printed summary and compatibility traits (affinity aspect ids and
        # any unresolved expression labels).
        from non_aspect_authority.foundation_mechanics import foundation_summary

        rel = FOUNDATIONS_AUTHORITY.relative_to(APP_ROOT).as_posix()
        data = _json(FOUNDATIONS_AUTHORITY)
        h = sha256_file(FOUNDATIONS_AUTHORITY)
        for raw in data.get("orthodox", []) + data.get("theoretical_chakra", []):
            rid = raw["foundation_id"]
            traits = raw.get("compatibility_traits") or {}
            notes = _string_list(traits.get("unresolved_expression_labels"))
            yield _normalize_record(
                record_id=rid,
                content_type="foundation",
                display_name=raw.get("display_name", rid),
                source_path=rel,
                source_hash=h,
                raw=raw,
                summary=foundation_summary(raw) or _summary(raw),
                dependencies=_string_list(traits.get("affinity_aspect_ids")),
                acquisition_channels=["foundation-establishment", "foundation-evolution"],
                unresolved_notes=notes,
                authority="canonical" if not notes else "unresolved",
                publication_state="published" if not notes else "validated",
            )

    def _items(self) -> Iterable[dict[str, Any]]:
        """Items and Treasure Sets from Book 6's printed entries and header lines."""
        from non_aspect_authority.subpath_excerpts import bible_sections

        grades = _printed_grade_table()
        for rel in ITEM_BIBLE_BOOKS:
            for printed_name, section in bible_sections(rel, 3).items():
                lines = section.text.splitlines()
                fields = _printed_metadata_fields(lines[1]) if len(lines) > 1 else None
                if fields is None:
                    continue
                full_grade, rank = grades[fields["Grade"]]
                source = dict(
                    source_path=rel,
                    source_hash=section.file_sha256,
                    source_anchor=f"lines:{section.line_start}-{section.line_end}",
                )
                if "Set Type" in fields:
                    components = re.search(r"^- \*\*Components \(\d+\):\*\* (.+)$", section.text, re.M)
                    members = re.findall(r"\*([^*]+)\*", components.group(1)) if components else []
                    member_ids = [f"tianxia.item.{_rule_slug(member)}" for member in members]
                    yield _normalize_record(
                        record_id=f"tianxia.set.{_rule_slug(printed_name)}",
                        content_type="treasure_set",
                        display_name=printed_name,
                        raw={
                            "name": printed_name,
                            "grade": {"name": full_grade, "rank": rank},
                            "set_type": fields["Set Type"],
                            "attunement_rule": fields.get("Attunement Rule"),
                            "components": [{"item_id": i, "name": n} for i, n in zip(member_ids, members)],
                        },
                        summary=section.text,
                        dependencies=member_ids,
                        acquisition_channels=["item-acquisition"],
                        **source,
                    )
                    continue
                raw = {
                    "name": printed_name,
                    "grade": {"name": full_grade, "rank": rank},
                    "type": fields.get("Type"),
                    "family": fields.get("Family"),
                    "attunement": _attunement_field(fields.get("Attunement")),
                    "appraisal": fields.get("Appraisal"),
                    "price": fields.get("Price"),
                    "aspects": [a.strip() for a in (fields.get("Aspects") or "").split(",") if a.strip()],
                    "set": fields.get("Set"),
                }
                if appraisal := re.fullmatch(r"([\d,]+) GT", fields.get("Appraisal") or ""):
                    raw["appraisal_gt"] = int(appraisal.group(1).replace(",", ""))
                set_name = fields.get("Set")
                yield _normalize_record(
                    record_id=f"tianxia.item.{_rule_slug(printed_name)}",
                    content_type="item",
                    display_name=printed_name,
                    raw=raw,
                    summary=section.text,
                    dependencies=[f"tianxia.set.{_rule_slug(set_name)}"] if set_name else [],
                    acquisition_channels=["item-acquisition"],
                    **source,
                )

    @staticmethod
    def _methods() -> Iterable[dict[str, Any]]:
        books = section_store(BIBLE_SECTION_STORE)
        sections = (section for book in books.values() for section in book.values())
        for section in sections:
            raw = section.get("core_method")
            if raw is None:
                continue
            source = raw["source"]
            execution_known = bool(raw["resource_shape"] and raw["breakthrough_shape"])
            yield _normalize_record(
                record_id=raw["id"],
                content_type="cultivation_method",
                display_name=raw["name"],
                source_path=source["path"],
                source_hash=source["source_hash"],
                source_anchor=source["anchor"],
                raw=raw,
                summary=section["text"],
                acquisition_channels=["method-acquisition", "method-replacement"],
                unresolved_notes=[] if execution_known else ["Method execution template is incomplete in the current structured index."],
                authority="canonical" if execution_known else "unresolved",
                publication_state="published" if execution_known else "validated",
            )

class CatalogService:
    def __init__(self, db: Database):
        self.db = db

    def rebuild_core(self, factory_root: Path) -> dict[str, Any]:
        """Install every pack this code ships (core, Backgrounds, owner Subpaths) and record the build."""
        importer = CoreCatalogImporter(factory_root, owner_root=self.db.settings.root_dir)
        core, backgrounds = importer.records_for_rebuild()
        source_hash = importer.source_inventory_hash()
        inventory_hash = importer.catalog_inventory_hash()
        supplements = importer.owner_subpath_supplements()
        with self.db.transaction() as conn:
            background_result = self._install_shipped_pack(
                conn, backgrounds, factory_root, pack_id=BACKGROUND_PACK_ID, declared_version=BACKGROUND_PACK_VERSION,
                manifest={"schema_version": "TianxiaFoundry.BuiltinBackgroundPack.v1", "dependencies": []},
                record_directory="background-records")
            owner_result = [
                self._install_shipped_pack(
                    conn, item["projections"], factory_root, pack_id=item["pack_id"], declared_version=item["pack_version"],
                    manifest={"schema_version": "TianxiaFoundry.OwnerSubpathsPack.v1", "dependencies": []},
                    record_directory="owner-subpaths")
                for item in supplements
            ]
            self._drop_unshipped_owner_subpath_packs(conn, {item["pack_id"] for item in supplements})
            core_result = self._install_shipped_pack(
                conn, core, factory_root, pack_id=CORE_PACK_ID, declared_version=CORE_PACK_VERSION,
                manifest={
                    "schema_version": "TianxiaFoundry.CorePackProjection.v1",
                    "source_inventory_hash": source_hash,
                    "canonical_record_schema": CATALOG_SCHEMA_VERSION,
                },
                record_directory="core-records")
            rows = conn.execute(
                "SELECT record_id,record_hash,authority,content_type,unresolved_notes_json FROM catalog_records"
                " WHERE pack_id=? AND pack_version=? ORDER BY record_id,record_hash",
                (CORE_PACK_ID, core_result["pack_version"]),
            ).fetchall()
            build_id = sha256_json({"source_hash": source_hash, "records": [(row["record_id"], row["record_hash"]) for row in rows]})
            unresolved = sum(row["unresolved_notes_json"] != "[]" for row in rows)
            counts = {
                "by_authority": dict(sorted(Counter(row["authority"] for row in rows).items())),
                "by_content_type": dict(sorted(Counter(row["content_type"] for row in rows).items())),
            }
            self._write_build_row(conn, build_id=build_id, source_hash=source_hash, inventory_hash=inventory_hash,
                                  record_count=len(rows), unresolved=unresolved, counts=counts)
        return {
            "build_id": build_id,
            **core_result,
            "unresolved_count": unresolved,
            "counts": counts,
            "background_supplement": background_result,
            "owner_subpaths": owner_result,
        }

    def _write_build_row(self, conn, *, build_id: str, source_hash: str, inventory_hash: str,
                         record_count: int, unresolved: int, counts) -> None:
        # Databases built before inventory hashes existed lack the column; add it
        # in place (idempotent) so the build row always records what it covers.
        columns = {row[1] for row in conn.execute("PRAGMA table_info(catalog_builds)").fetchall()}
        if "inventory_hash" not in columns:
            conn.execute("ALTER TABLE catalog_builds ADD COLUMN inventory_hash TEXT")
        conn.execute(
            "INSERT OR REPLACE INTO catalog_builds(build_id,created_at,source_hash,record_count,unresolved_count,counts_json,inventory_hash) VALUES(?,?,?,?,?,?,?)",
            (build_id, utcnow(), source_hash, record_count, unresolved, canonical_json(counts), inventory_hash),
        )

    def sync_status(self, factory_root: Path | None) -> dict[str, Any]:
        """Whether the latest catalog build was made from the sources this code ships (read-only)."""
        latest = self.status()["latest_build"] or {}
        stored = latest.get("inventory_hash")
        current, reason = None, None
        if factory_root is None:
            reason = "FACTORY_NOT_CONFIGURED"
        else:
            try:
                current = CoreCatalogImporter(factory_root, owner_root=self.db.settings.root_dir).catalog_inventory_hash()
            except FoundryError as exc:
                reason = exc.code
        return {
            "latest_build_id": latest.get("build_id"),
            "stored_inventory_hash": stored,
            "current_inventory_hash": current,
            "in_sync": bool(stored) and stored == current,
            "reason": reason,
        }

    @staticmethod
    def _drop_unshipped_owner_subpath_packs(conn, shipped_pack_ids: set[str]) -> None:
        """Remove Subpath packs that no longer ship."""
        for row in conn.execute("SELECT DISTINCT pack_id,manifest_json FROM content_packs").fetchall():
            if (json.loads(row["manifest_json"] or "{}").get("schema_version") == "TianxiaFoundry.OwnerSubpathsPack.v1"
                    and row["pack_id"] not in shipped_pack_ids):
                _drop_pack_versions(conn, row["pack_id"])

    def _install_shipped_pack(self, conn, projections: list[dict[str, Any]], factory_root: Path, *,
                              pack_id: str, declared_version: str, manifest: dict[str, Any],
                              record_directory: str) -> dict[str, Any]:
        """Install one pack this code ships and make it the pack's published version.

        The pack installs under its content identity (_identify_pack): changed
        records install as a new row and replace the old one, which stays only for
        projects locked to it; unchanged records install nothing.
        """
        pack_version, pack_hash = _identify_pack(pack_id, declared_version, projections)
        installed = conn.execute(
            "SELECT 1 FROM content_packs WHERE pack_id=? AND version=?", (pack_id, pack_version)
        ).fetchone() is not None
        if not installed:
            now = utcnow()
            installed_path = stored_data_path(factory_root, self.db.settings.data_dir)
            conn.execute(
                "INSERT INTO content_packs(pack_id,version,pack_hash,lifecycle_state,authority,installed_path,manifest_json,installed_at) VALUES(?,?,?,?,?,?,?,?)",
                (pack_id, pack_version, pack_hash, "published", "canonical", installed_path, canonical_json({
                    **manifest, "pack_id": pack_id, "version": pack_version, "declared_version": declared_version,
                    "pack_hash": pack_hash, "factory_root": installed_path, "record_count": len(projections),
                }), now),
            )
            members = []
            for projection in projections:
                record = core_catalog_record(projection, pack_hash=pack_hash)
                promote_typed_retained_prerequisites(record)
                derive_background_packages(record)
                del record["record_hash"]
                encoded = _encoded(record)
                record_hash = sha256_text(_joined(encoded))
                semantic = _joined({**encoded, "content_binding": canonical_json({**record["content_binding"], "pack_hash": PACK_HASH_SENTINEL})}).encode("utf-8")
                record_json = _joined({**encoded, "record_hash": f'"{record_hash}"'})
                factory = record["compatibility"]["factory"]
                row_id = conn.execute(
                    """INSERT INTO catalog_records(
                       record_id,content_type,display_name,pack_id,pack_version,authority,publication_state,
                       source_path,source_anchor,source_hash,record_hash,minimum_cl,realm,selected_authority,
                       data_json,unresolved_notes_json,canonical_schema_version,contract_status)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        record["record_id"], record["content_type"], record["display_name"],
                        pack_id, pack_version, factory["authority_classification"], record["publication"]["status"],
                        record["source"]["path"], record["source"]["anchor"], record["source"]["source_hash"],
                        record_hash, record["legality"]["minimum_cl"],
                        record["legality"]["realm_rules"].get("realm"), int(factory["selected_authority"]),
                        record_json, canonical_json(factory["unresolved_normalization_notes"]),
                        record["schema_version"], "valid",
                    ),
                ).lastrowid
                conn.executemany(
                    "INSERT INTO catalog_dependencies(source_row_id,dependency_record_id,relation) VALUES(?,?,?)",
                    [(row_id, dependency, "depends_on") for dependency in record["dependencies"]],
                )
                self._index_record(conn, row_id, record)
                members.append({
                    "record_id": record["record_id"],
                    "record_hash": record_hash,
                    "record_path": f"{record_directory}/{record['record_id']}.json",
                    "semantic_hash": sha256_bytes(semantic),
                    "semantic_bytes": len(semantic),
                    "record_bytes": len(record_json.encode("utf-8")),
                })
            record_shipped_pack(conn, pack_id=pack_id, version=pack_version, pack_hash=pack_hash,
                                members=members, installed_at=now)
        _publish_pack_version(conn, pack_id, pack_version)
        return {
            "pack_id": pack_id,
            "pack_version": pack_version,
            "pack_hash": pack_hash,
            "record_count": len(projections),
            "idempotent": installed,
        }

    @staticmethod
    def _index_record(conn: sqlite3.Connection, row_id: int, record: dict[str, Any]) -> None:
        summary = record.get("summary", "")
        search_text = " ".join([
            record["record_id"], record["display_name"], record["content_type"], summary,
            " ".join(record.get("dependencies", [])),
        ])
        conn.execute(
            "INSERT INTO catalog_fts(row_id,record_id,display_name,content_type,summary,search_text) VALUES(?,?,?,?,?,?)",
            (row_id, record["record_id"], record["display_name"], record["content_type"], summary, search_text),
        )

    @staticmethod
    def _rebuild_fts(conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM catalog_fts")
        for row in conn.execute("SELECT row_id,data_json FROM catalog_records").fetchall():
            CatalogService._index_record(conn, row["row_id"], json.loads(row["data_json"]))

    def status(self) -> dict[str, Any]:
        with self.db.connection() as conn:
            build = conn.execute("SELECT * FROM catalog_builds ORDER BY created_at DESC LIMIT 1").fetchone()
            total = conn.execute("SELECT COUNT(*) FROM catalog_records").fetchone()[0]
            packs = conn.execute("SELECT COUNT(*) FROM content_packs").fetchone()[0]
            unresolved = conn.execute(
                "SELECT COUNT(*) FROM catalog_records WHERE unresolved_notes_json!='[]'"
            ).fetchone()[0]
            return {
                "record_count": total,
                "installed_pack_count": packs,
                "unresolved_count": unresolved,
                "latest_build": dict(build) if build else None,
            }

    @staticmethod
    def _fts_query(q: str) -> str:
        tokens = re.findall(r"[\w.:-]+", q, flags=re.UNICODE)
        return " AND ".join(f'"{token.replace(chr(34), "")}"' for token in tokens)

    def search(
        self,
        *,
        q: str | None = None,
        content_type: str | None = None,
        authority: str | None = None,
        publication_state: str | None = None,
        pack_id: str | None = None,
        pack_version: str | None = None,
        minimum_cl_lte: int | None = None,
        include_test: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        clauses: list[str] = []
        params: list[Any] = []
        join = ""
        order = "r.display_name COLLATE NOCASE"
        if q and q.strip():
            fts = self._fts_query(q)
            if fts:
                join = "JOIN catalog_fts f ON f.row_id=r.row_id"
                clauses.append("catalog_fts MATCH ?")
                params.append(fts)
                order = "bm25(catalog_fts), r.display_name COLLATE NOCASE"
        for column, value in (
            ("r.content_type", content_type),
            ("r.authority", authority),
            ("r.publication_state", publication_state),
            ("r.pack_id", pack_id),
            ("r.pack_version", pack_version),
        ):
            if value:
                clauses.append(f"{column}=?")
                params.append(value)
        if minimum_cl_lte is not None:
            clauses.append("(r.minimum_cl IS NULL OR r.minimum_cl<=?)")
            params.append(minimum_cl_lte)
        if not include_test:
            clauses.append("r.authority!='test-only'")
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        sql = f"""SELECT r.row_id,r.record_id,r.content_type,r.display_name,r.pack_id,r.pack_version,
                    r.authority,r.publication_state,r.source_path,r.source_anchor,r.source_hash,
                    r.record_hash,r.minimum_cl,r.realm,r.selected_authority,r.unresolved_notes_json
                  FROM catalog_records r {join} {where} ORDER BY {order} LIMIT ? OFFSET ?"""
        params.extend([min(max(limit, 1), 500), max(offset, 0)])
        with self.db.connection() as conn:
            rows = [dict(r) for r in conn.execute(sql, params)]
            for row in rows:
                row["unresolved_notes"] = json.loads(row.pop("unresolved_notes_json"))
            return {"records": rows, "count": len(rows), "offset": offset, "limit": limit}

    def get(self, record_id: str, *, include_all_versions: bool = False) -> dict[str, Any]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """SELECT * FROM catalog_records WHERE record_id=?
                   ORDER BY selected_authority DESC,
                            CASE publication_state WHEN 'published' THEN 0 WHEN 'validated' THEN 1 ELSE 2 END,
                            pack_version DESC,row_id""",
                (record_id,),
            ).fetchall()
            if not rows:
                raise FoundryError("CATALOG_RECORD_NOT_FOUND", "No catalog record has that stable ID.", details={"record_id": record_id}, status_code=404)
            variants = [json.loads(r["data_json"]) for r in rows]
            registry = SchemaRegistry(self.db.settings.root_dir)
            for variant in variants:
                report = registry.report(variant, "TianxiaFoundry.RulesCatalogRecord.v1")
                if not report["valid"]:
                    raise FoundryError(
                        "CATALOG_RECORD_CONTRACT_INVALID",
                        "A stored catalog record failed canonical reconstruction validation.",
                        details={"record_id": record_id, "diagnostics": report["diagnostics"]},
                        status_code=500,
                    )
            conflicts = [
                dict(r)
                for r in conn.execute("SELECT * FROM catalog_conflicts WHERE record_id=?", (record_id,))
            ]
            if include_all_versions:
                return {"selected": variants[0], "variants": variants, "conflicts": conflicts}
            # A canonical-object endpoint returns the canonical document without
            # transport metadata. Conflict detail is available through
            # include_all_versions=True and dedicated dependency/conflict views.
            return variants[0]

    def dependencies(self, record_id: str) -> dict[str, Any]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """SELECT d.dependency_record_id,d.relation
                   FROM catalog_dependencies d JOIN catalog_records r ON r.row_id=d.source_row_id
                   WHERE r.record_id=? ORDER BY d.dependency_record_id""",
                (record_id,),
            ).fetchall()
            return {"record_id": record_id, "dependencies": [dict(r) for r in rows]}

    def reverse_dependencies(self, record_id: str) -> dict[str, Any]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """SELECT DISTINCT r.record_id,r.display_name,r.content_type,d.relation
                   FROM catalog_dependencies d JOIN catalog_records r ON r.row_id=d.source_row_id
                   WHERE d.dependency_record_id=? ORDER BY r.display_name""",
                (record_id,),
            ).fetchall()
            return {"record_id": record_id, "reverse_dependencies": [dict(r) for r in rows]}

    def validate_all_canonical(self) -> dict[str, Any]:
        registry = SchemaRegistry(self.db.settings.root_dir)
        total = valid = invalid = 0
        diagnostics: list[dict[str, Any]] = []
        with self.db.connection() as conn:
            for row in conn.execute("SELECT row_id,record_id,data_json FROM catalog_records ORDER BY row_id"):
                total += 1
                record = json.loads(row["data_json"])
                report = registry.report(record, "TianxiaFoundry.RulesCatalogRecord.v1")
                if report["valid"]:
                    valid += 1
                else:
                    invalid += 1
                    diagnostics.append({"row_id": row["row_id"], "record_id": row["record_id"], "diagnostics": report["diagnostics"]})
        return {"schema_version": "TianxiaFoundry.RulesCatalogRecord.v1", "total": total, "valid": valid, "invalid": invalid, "diagnostics": diagnostics}

    def legal_choices(self, *, content_type: str | None = None, include_test: bool = False) -> list[dict[str, Any]]:
        # Record publication/selection are immutable within-pack metadata.  A
        # Content Pack's mutable lifecycle and immutable trust receipt decide
        # whether those records may be offered to a new/global choice context.
        clauses = [
            "r.publication_state='published'",
            "r.selected_authority=1",
            "p.lifecycle_state='published'",
        ]
        params: list[Any] = []
        if content_type:
            clauses.append("r.content_type=?")
            params.append(content_type)
        authority_clause = """(
            p.authority='canonical'
            OR (p.authority='published-extension' AND receipt.trust_state IN ('trusted_signed','human_trusted_exact_archive'))
        """
        if include_test:
            authority_clause += " OR p.authority='test-only'"
        authority_clause += ")"
        clauses.append(authority_clause)
        with self.db.connection() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    f"""SELECT r.record_id,r.display_name,r.content_type,r.pack_id,r.pack_version,r.record_hash
                         FROM catalog_records r
                         JOIN content_packs p
                           ON p.pack_id=r.pack_id AND p.version=r.pack_version
                         LEFT JOIN content_pack_install_receipts receipt
                           ON receipt.pack_id=p.pack_id AND receipt.version=p.version
                          AND receipt.canonical_content_hash=p.pack_hash
                         WHERE {' AND '.join(clauses)}
                         ORDER BY r.display_name""",
                    params,
                )
            ]

    @staticmethod
    def _effective_catalog_with_conn(
        conn: sqlite3.Connection,
        project_id: str,
        *,
        content_types: set[str] | None = None,
        include_test: bool = False,
        include_replaced: bool = False,
    ) -> dict[str, Any]:
        """The records a project can use: the published packs, minus replaced Foundations.

        A replacement suppresses only its source ``foundation`` row. The
        replacement pack's ``foundation_family`` records remain reference
        authority and its ``foundation_expression`` records are the choices.
        """
        project = conn.execute(
            "SELECT project_id,catalog_build_hash FROM projects WHERE project_id=?",
            (project_id,),
        ).fetchone()
        if not project:
            raise FoundryError("PROJECT_NOT_FOUND", "No character project has that ID.", status_code=404)

        locks = [
            dict(row)
            for row in conn.execute(
                "SELECT pack_id,version,pack_hash FROM project_content_locks WHERE project_id=? ORDER BY pack_id,version",
                (project_id,),
            )
        ]
        rows = conn.execute(
            """SELECT r.record_json,p.authority AS pack_authority,receipt.trust_state AS pack_trust_state
               FROM project_locked_records r
               JOIN content_packs p ON p.pack_id=r.pack_id AND p.version=r.pack_version
               LEFT JOIN content_pack_install_receipts receipt
                 ON receipt.pack_id=p.pack_id AND receipt.version=p.version
               WHERE r.project_id=?
               ORDER BY r.record_id""",
            (project_id,),
        ).fetchall()

        def trusted(authority: str, trust_state: str | None) -> bool:
            return (
                authority == "canonical"
                or (authority == "test-only" and include_test)
                or (
                    authority == "published-extension"
                    and trust_state in {"trusted_signed", "human_trusted_exact_archive"}
                )
            )

        source_to_replacement: dict[str, dict[str, Any]] = {}
        for row in conn.execute(
            """SELECT x.*,p.authority AS pack_authority,receipt.trust_state AS pack_trust_state
               FROM catalog_record_replacements x
               JOIN content_packs p
                 ON p.pack_id=x.replacement_pack_id AND p.version=x.replacement_pack_version
                AND p.lifecycle_state='published'
               LEFT JOIN content_pack_install_receipts receipt
                 ON receipt.pack_id=p.pack_id AND receipt.version=p.version
               ORDER BY x.source_record_id,x.replacement_id"""
        ):
            if trusted(row["pack_authority"], row["pack_trust_state"]):
                source_to_replacement[row["source_record_id"]] = {
                    key: row[key] for key in (
                        "replacement_id", "source_record_id", "target_record_id",
                        "replacement_pack_id", "replacement_pack_version", "mode",
                    )
                }
        applied = list(source_to_replacement.values())

        records: list[dict[str, Any]] = []
        suppressed: list[dict[str, Any]] = []
        for row in rows:
            if not trusted(row["pack_authority"], row["pack_trust_state"]):
                continue
            record = json.loads(row["record_json"])
            replacement = source_to_replacement.get(record["record_id"])
            if replacement and record.get("content_type") == "foundation":
                suppressed.append({
                    "record_id": record["record_id"],
                    "record_hash": record["record_hash"],
                    "replacement_id": replacement["replacement_id"],
                    "target_record_id": replacement["target_record_id"],
                })
                if not include_replaced:
                    continue
            if content_types and record.get("content_type") not in content_types:
                continue
            authority = str(record.get("compatibility", {}).get("factory", {}).get("authority_classification") or row["pack_authority"])
            if not include_test and authority == "test-only":
                continue
            records.append(record)

        suppressed.sort(key=lambda item: (item["record_id"], item["record_hash"]))
        records.sort(key=lambda item: (item["record_id"], item["record_hash"]))
        identity = {
            "project_id": project_id,
            "catalog_build_id": project["catalog_build_hash"],
            "content_locks": locks,
            "record_hashes": [record["record_hash"] for record in records],
            "replacements": applied,
        }
        return {
            "schema_version": "TianxiaFoundry.EffectiveProjectCatalog.v1",
            "project_id": project_id,
            "catalog_build_id": project["catalog_build_hash"],
            "content_locks": locks,
            "effective_catalog_hash": sha256_json(identity),
            "records": records,
            "replacements_applied": applied,
            "suppressed_records": suppressed,
        }

    def effective_catalog(
        self,
        project_id: str,
        *,
        content_types: set[str] | None = None,
        include_test: bool = False,
        include_replaced: bool = False,
    ) -> dict[str, Any]:
        with self.db.connection() as conn:
            return self._effective_catalog_with_conn(
                conn,
                project_id,
                content_types=content_types,
                include_test=include_test,
                include_replaced=include_replaced,
            )

