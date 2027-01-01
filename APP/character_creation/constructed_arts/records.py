"""Project-locked records for Factory-constructed arts.

A constructed art becomes a ``TianxiaFoundry.RulesCatalogRecord.v1`` row in
``project_locked_records`` under its own pack, the way an owner-confirmed
custom training source does.  The row is authenticated by re-derivation: the
record embeds the typed art, the builder rebuilds its non-display content, and
the art's figures must recompile from the sealed authority. The original
record hash still authenticates the stored bytes, including historical prose.
"""
from __future__ import annotations

import hashlib
from rule_files import rule_sha256
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.core import (
    CATALOG_GM_COMPATIBILITY_VERSION,
    FACTORY_VERSION,
    FoundryError,
    canonical_json,
    sha256_bytes,
    sha256_json,
)
from contracts.canonical import canonical_record_hash

from .forged_technique import (
    FORGED_TECHNIQUE_SCHEMA,
    compile_forged_technique,
    construct_forged_technique,
    forged_technique_id,
    normalize_forged_technique_request,
)
from .forging_authority import load_forging_authority
from .manual import (
    MANUAL_CHANNEL,
    MANUAL_PACK_ID,
    MANUAL_PACK_VERSION,
    MANUAL_SCHEMA,
    MANUAL_TRAINING_CHANNEL,
    RECORDED_ART_CHANNEL,
    RECORDED_ART_PACK_ID,
    RECORDED_ART_SCHEMA,
    construct_lineage_manual,
    normalize_lineage_manual_request,
)

CONSTRUCTED_ART_SCHEMA = "TianxiaFoundry.ConstructedArt.v1"
FORGED_TECHNIQUE_PACK_ID = "tianxia.project.factory_constructed.forged_technique"
FORGED_TECHNIQUE_PACK_VERSION = "1"
FORGED_TECHNIQUE_CHANNEL = "factory-constructed-forging"
FORGED_TECHNIQUE_CONTENT_TYPE = "forged_technique_component"
FACTORY_CONSTRUCTED_SOURCE_PATH = "FACTORY_CONSTRUCTED_ART"
STARTING_KIT_PACK_ID = "tianxia.project.factory_constructed.starting_kit"
STARTING_KIT_PACK_VERSION = "1"
STARTING_KIT_CHANNEL = "factory-constructed-starting-kit"
STARTING_KIT_CONTENT_TYPE = "item"
STARTING_KIT_KIND = "starting_kit"
STARTING_KIT_SCHEMA = "TianxiaFoundry.ConstructedStartingKit.v1"
CONSTRUCTED_ART_PACK_IDS = frozenset({
    FORGED_TECHNIQUE_PACK_ID,
    MANUAL_PACK_ID,
    RECORDED_ART_PACK_ID,
    STARTING_KIT_PACK_ID,
})


# Only builder-rendered prose may differ between a saved record and today's
# derivation. In particular, tags, display metadata, and revision links stay
# in the comparison.
_RENDERED_RECORD_FIELDS = {
    "summary": None,
    "display_projection": {"short_description": None, "full_description": None},
    "revision_history": {"summary": None},  # in each revision
}


def _without_rendered_fields(value, fields):
    if isinstance(value, list):
        return [_without_rendered_fields(item, fields) for item in value]
    if not isinstance(value, Mapping):
        return value
    return {
        key: _without_rendered_fields(item, fields[key]) if key in fields else item
        for key, item in value.items()
        if key not in fields or fields[key] is not None
    }


def _validate_record_derivation(record, expected, invalid):
    if canonical_record_hash(record) != record.get("record_hash"):
        raise invalid("The locked record does not match its canonical hash.")
    fields = {**_RENDERED_RECORD_FIELDS, "record_hash": None}
    if canonical_json(_without_rendered_fields(expected, fields)) != canonical_json(_without_rendered_fields(record, fields)):
        raise invalid("The locked record content does not match its deterministic re-derivation.")


def _pack_hash(technique_id: str) -> str:
    return sha256_json({
        "schema": CONSTRUCTED_ART_SCHEMA,
        "pack_id": FORGED_TECHNIQUE_PACK_ID,
        "pack_version": FORGED_TECHNIQUE_PACK_VERSION,
        "technique_id": technique_id,
    })


def forged_technique_record_text(technique: Mapping[str, Any]) -> str:
    """Render the GM Guide §2.8.1 record as readable lines."""
    cp = technique["cp_cost"]
    complexity = technique["complexity"]
    lines = [
        f"{technique['name']} (Forged Technique, {technique['realm']}, CL {technique['cl_created']})",
        f"Base Form: {technique['base_form']['display_name']} ({technique['base_form']['use']})",
        f"Primary Aspect Effect: {technique['primary_aspect_effect']['talent_name']} ({technique['primary_aspect_effect']['aspect_name']})",
    ]
    if technique.get("secondary_aspect_effects"):
        lines.append("Secondary Aspect Effects: " + "; ".join(f"{row['talent_name']} ({row['aspect_name']})" for row in technique["secondary_aspect_effects"]))
    lines.append("Augments: " + (", ".join(row["display_name"] for row in technique.get("augments") or []) or "none"))
    lines.append("Drawbacks: " + (", ".join(row["display_name"] for row in technique.get("drawbacks") or []) or "none"))
    lines.append(f"Activation: {technique['action_type']}; CP cost {cp['final']} (base {cp['base_form']} + arts {cp['secondary_arts']} + augments {cp['augments']} - drawbacks {cp['drawback_reduction']})")
    lines.append(f"Complexity {complexity['final']} of {complexity['realm_maximum']}; Aspects used {technique['aspects_used']}; Technique-Forging DC {technique['technique_forging_dc']}")
    lines.append(f"Research {technique['research_days']} days; materials {technique['material_cost_gp']} gp")
    lines.append(f"Target/range/area: {technique['target_range_area']}")
    lines.append(f"Attack/save/check: {technique['attack_save_check']}")
    lines.append(f"Effect: {technique['effect']['summary']}")
    if technique["effect"].get("primary_effect_text"):
        lines.append("Primary effect as printed:")
        lines.append(technique["effect"]["primary_effect_text"])
    lines.append(f"Duration: {technique['duration']}")
    if technique.get("limits"):
        lines.append("Limits: " + "; ".join(technique["limits"]))
    if technique.get("backlash"):
        lines.append(f"Backlash: {technique['backlash']['trigger']} -> {technique['backlash']['consequence']}")
    lines.append(f"Evolution state: {technique['evolution_state']}")
    return "\n".join(lines)


def build_forged_technique_record(technique: Mapping[str, Any]) -> dict[str, Any]:
    """Build the locked catalog record for one constructed Forged Technique."""
    if technique.get("schema") != FORGED_TECHNIQUE_SCHEMA or not isinstance(technique.get("technique_id"), str):
        raise FoundryError("FORGED_TECHNIQUE_SCHEMA_INVALID", "Only a typed Forged Technique can become a locked record.")
    technique = deepcopy(dict(technique))
    technique_id = technique["technique_id"]
    pack_hash = _pack_hash(technique_id)
    rule_id = f"{technique_id}.forged-technique-creation.v1"
    effects = [technique["primary_aspect_effect"], *technique.get("secondary_aspect_effects", [])]
    text = forged_technique_record_text(technique)
    stage2_authority = {
        "authority_complete": True,
        "allowed_kinds": ["forged_technique_creation"],
        "allowed_channels": [FORGED_TECHNIQUE_CHANNEL],
        "rule_id": rule_id,
        "minimum_cl": technique["cl_created"],
        "forged_technique": {
            "technique_id": technique_id,
            "name": technique["name"],
            "realm": technique["realm"],
            "cl_created": technique["cl_created"],
            "complexity": technique["complexity"]["final"],
            "cp_cost": technique["cp_cost"]["final"],
            "aspects_used": technique["aspects_used"],
            "technique_forging_dc": technique["technique_forging_dc"],
            "required_talent_record_ids": sorted(row["talent_id"] for row in effects),
            "required_aspect_record_ids": list(technique.get("aspect_ids_used") or []),
            "counts_against_known_limit": True,
        },
    }
    record: dict[str, Any] = {
        "schema_version": "TianxiaFoundry.RulesCatalogRecord.v1",
        "record_id": technique_id,
        "content_type": FORGED_TECHNIQUE_CONTENT_TYPE,
        "display_name": technique["name"],
        "aliases": [],
        "tags": ["factory-constructed", "forged-technique", "custom-design"],
        "publication": {
            "status": "published",
            "published_version": FORGED_TECHNIQUE_PACK_VERSION,
            "replaced_by": None,
        },
        "content_binding": {
            "pack_id": FORGED_TECHNIQUE_PACK_ID,
            "pack_version": FORGED_TECHNIQUE_PACK_VERSION,
            "pack_hash": pack_hash,
        },
        "source": {
            "source_id": f"source.factory_constructed.{technique_id.rsplit('.', 1)[-1]}",
            "path": FACTORY_CONSTRUCTED_SOURCE_PATH,
            "anchor": f"seed:{technique['construction']['seed']}",
            "source_hash": technique["construction"]["request_sha256"],
        },
        "summary": technique["effect"]["summary"],
        "legality": {
            "acquisition_channels": [FORGED_TECHNIQUE_CHANNEL],
            "prerequisites": [],
            "incompatibilities": [],
            "minimum_cl": technique["cl_created"],
            "realm_rules": {"realm": technique["realm"], "maximum_complexity": technique["complexity"]["realm_maximum"]},
            "source_cl": {},
            "suppression": {},
        },
        "dependencies": [],
        "grants": [],
        "execution_templates": [],
        "display_projection": {
            "short_description": technique["effect"]["summary"][:500],
            "full_description": text,
            "surfaces": ["rules_catalog", "character_sheet"],
            "sort_key": technique["name"].casefold(),
        },
        "compatibility": {
            "factory": {
                "producer": FACTORY_VERSION,
                "authority_classification": "factory_constructed",
                "selected_authority": True,
                "display_only_not_execution_authority": False,
                "mechanical_authority": True,
                "unresolved_normalization_notes": [],
                "retained_prerequisites": [],
                "retained_grants": [],
                "custom_design": True,
                "constructed_art": {
                    "schema": CONSTRUCTED_ART_SCHEMA,
                    "kind": "forged_technique",
                    "pack_id": FORGED_TECHNIQUE_PACK_ID,
                    "pack_version": FORGED_TECHNIQUE_PACK_VERSION,
                    "pack_hash": pack_hash,
                    "rule_id": rule_id,
                    "technique": technique,
                },
                "stage2_authority": stage2_authority,
            },
            "gm_screen": {
                "consumer": CATALOG_GM_COMPATIBILITY_VERSION,
                "projection_status": "forged-technique-record",
            },
        },
        "revision_history": [
            {
                "version": FORGED_TECHNIQUE_PACK_VERSION,
                "summary": "Factory-constructed Forged Technique from the sealed Core §11 tables.",
                "previous_record_hash": None,
            }
        ],
        "regression_tests": [
            {
                "test_id": f"{technique_id}.figures",
                "kind": "forged-technique-figures",
                "input": {"seed": technique["construction"]["seed"]},
                "expected": {
                    "complexity": technique["complexity"]["final"],
                    "cp_cost": technique["cp_cost"]["final"],
                    "technique_forging_dc": technique["technique_forging_dc"],
                },
            }
        ],
    }
    record["record_hash"] = canonical_record_hash(record)
    return record


def _constructed_pack_hash(pack_id: str, record_id: str, pack_version: str = MANUAL_PACK_VERSION) -> str:
    return sha256_json({
        "schema": CONSTRUCTED_ART_SCHEMA,
        "pack_id": pack_id,
        "pack_version": pack_version,
        "record_id": record_id,
    })


def _bundle_copy(manual: Mapping[str, Any], recorded_arts: list[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "manual": deepcopy(dict(manual)),
        "recorded_arts": [deepcopy(dict(art)) for art in recorded_arts],
    }


def _manual_record_source(manual: Mapping[str, Any]) -> dict[str, Any]:
    construction = manual.get("construction") or {}
    request_hash = construction.get("request_sha256")
    if not isinstance(request_hash, str):
        raise FoundryError("LINEAGE_MANUAL_RECORD_INVALID", "The Manual construction has no request hash.")
    return {
        "source_id": f"source.factory_constructed.manual.{manual['manual_id'].rsplit('.', 1)[-1]}",
        "path": FACTORY_CONSTRUCTED_SOURCE_PATH,
        "anchor": f"seed:{construction.get('seed')}",
        "source_hash": request_hash,
    }


def _manual_authority(manual: Mapping[str, Any], art_ids: list[str]) -> dict[str, Any]:
    lineage = deepcopy(manual.get("lineage_source") or {})
    rule_id = f"{manual['manual_id']}.lineage-manual.v1"
    authority = {
        "authority_complete": True,
        "allowed_kinds": ["training_source_access"],
        "allowed_channels": [MANUAL_CHANNEL],
        "rule_id": rule_id,
        "minimum_cl": 1,
        "manual": {
            "technique_record_ids": list(art_ids),
            "access_modes": ["inherited_lineage_manual"],
            "lineage_source": lineage,
        },
        "training_source_access": {
            "mode": "requires_access_event",
            "access_modes": ["inherited_lineage_manual"],
            "training_types": ["recorded_art"],
            "target_record_ids": list(art_ids),
        },
    }
    collection = manual.get("collection")
    if isinstance(collection, Mapping):
        # Possession metadata is carried by the source record, while learned
        # Recorded Arts remain an explicit causal Stage 2 event.
        authority["manual"]["collection"] = deepcopy(dict(collection))
    return authority


def _recorded_art_authority(art: Mapping[str, Any], manual_id: str) -> dict[str, Any]:
    rule_id = f"{art['record_id']}.recorded-art-acquisition.v1"
    return {
        "authority_complete": True,
        "allowed_kinds": ["creation_recorded_art_acquisition", "manual_training_attempt"],
        "allowed_channels": [RECORDED_ART_CHANNEL, MANUAL_TRAINING_CHANNEL],
        "rule_id": rule_id,
        "minimum_cl": 1,
        "manual_id": manual_id,
        "recorded_art": deepcopy(dict(art)),
    }


def _record_shell(
    *,
    record_id: str,
    content_type: str,
    display_name: str,
    pack_id: str,
    source: dict[str, Any],
    summary: str,
    legality_channels: list[str],
    authority: dict[str, Any],
    contract: dict[str, Any],
    tags: list[str],
    minimum_cl: int = 1,
) -> dict[str, Any]:
    pack_hash = _constructed_pack_hash(pack_id, record_id)
    record: dict[str, Any] = {
        "schema_version": "TianxiaFoundry.RulesCatalogRecord.v1",
        "record_id": record_id,
        "content_type": content_type,
        "display_name": display_name,
        "aliases": [],
        "tags": tags,
        "publication": {
            "status": "published",
            "published_version": MANUAL_PACK_VERSION,
            "replaced_by": None,
        },
        "content_binding": {
            "pack_id": pack_id,
            "pack_version": MANUAL_PACK_VERSION,
            "pack_hash": pack_hash,
        },
        "source": deepcopy(source),
        "summary": summary,
        "legality": {
            "acquisition_channels": list(legality_channels),
            "prerequisites": [],
            "incompatibilities": [],
            "minimum_cl": minimum_cl,
            "realm_rules": {},
            "source_cl": {},
            "suppression": {},
        },
        "dependencies": [],
        "grants": [],
        "execution_templates": [],
        "display_projection": {
            "short_description": summary[:500] or display_name,
            "full_description": summary,
            "surfaces": ["rules_catalog", "character_sheet"],
            "sort_key": display_name.casefold(),
        },
        "compatibility": {
            "factory": {
                "producer": FACTORY_VERSION,
                "authority_classification": "factory_constructed",
                "selected_authority": True,
                "display_only_not_execution_authority": False,
                "mechanical_authority": True,
                "unresolved_normalization_notes": [],
                "retained_prerequisites": [],
                "retained_grants": [],
                "custom_design": False,
                "constructed_art": contract,
                "stage2_authority": authority,
            },
            "gm_screen": {
                "consumer": CATALOG_GM_COMPATIBILITY_VERSION,
                "projection_status": "lineage-manual-record" if content_type == "manual" else "recorded-art-record",
            },
        },
        "revision_history": [{
            "version": MANUAL_PACK_VERSION,
            "summary": "Factory-constructed lineage Manual / Recorded Art from exact source-backed Talent authority.",
            "previous_record_hash": None,
        }],
        "regression_tests": [{
            "test_id": f"{record_id}.rederive",
            "kind": "lineage-manual-rederivation",
            "expected": {"record_id": record_id, "content_type": content_type},
        }],
    }
    record["record_hash"] = canonical_record_hash(record)
    return record


def build_lineage_manual_records(bundle: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Wrap one semantic Manual bundle as one parent and three child records."""
    manual = bundle.get("manual") if isinstance(bundle, Mapping) else None
    arts = bundle.get("recorded_arts") if isinstance(bundle, Mapping) else None
    if not isinstance(manual, Mapping) or not isinstance(arts, list) or len(arts) != 3:
        raise FoundryError("LINEAGE_MANUAL_RECORD_INVALID", "A constructed lineage Manual must contain exactly three Recorded Arts.")
    manual_id = manual.get("manual_id")
    if not isinstance(manual_id, str) or manual.get("record_id") != manual_id:
        raise FoundryError("LINEAGE_MANUAL_RECORD_INVALID", "The Manual identity is incomplete.")
    art_rows = [row for row in arts if isinstance(row, Mapping)]
    if len(art_rows) != 3 or manual.get("recorded_art_ids") != [row.get("record_id") for row in art_rows]:
        raise FoundryError("LINEAGE_MANUAL_RECORD_INVALID", "Manual and Recorded Art identities are not an exact ordered bundle.")
    bundle_copy = _bundle_copy(manual, art_rows)
    manual_authority = _manual_authority(manual, list(manual["recorded_art_ids"]))
    manual_summary = (
        f"{manual['display_name']} teaches three exact published Recorded Arts "
        "through inherited lineage access; each child remains a fixed expression."
    )
    manual_contract = {
        "schema": CONSTRUCTED_ART_SCHEMA,
        "kind": "manual",
        "pack_id": MANUAL_PACK_ID,
        "pack_version": MANUAL_PACK_VERSION,
        "pack_hash": _constructed_pack_hash(MANUAL_PACK_ID, manual_id),
        "rule_id": manual_authority["rule_id"],
        "bundle": bundle_copy,
    }
    parent_record = _record_shell(
        record_id=manual_id,
        content_type="manual",
        display_name=str(manual["display_name"]),
        pack_id=MANUAL_PACK_ID,
        source=_manual_record_source(manual),
        summary=manual_summary,
        legality_channels=[MANUAL_CHANNEL],
        authority=manual_authority,
        contract=manual_contract,
        tags=["factory-constructed", "manual", "lineage-manual"],
        minimum_cl=1,
    )
    records = [parent_record]
    for art in art_rows:
        art_id = art.get("record_id")
        if not isinstance(art_id, str):
            raise FoundryError("LINEAGE_MANUAL_RECORD_INVALID", "A Recorded Art lacks a stable identity.")
        art_authority = _recorded_art_authority(art, manual_id)
        art_contract = {
            "schema": CONSTRUCTED_ART_SCHEMA,
            "kind": "recorded_art",
            "pack_id": RECORDED_ART_PACK_ID,
            "pack_version": MANUAL_PACK_VERSION,
            "pack_hash": _constructed_pack_hash(RECORDED_ART_PACK_ID, art_id),
            "rule_id": art_authority["rule_id"],
            "bundle": bundle_copy,
        }
        source = art.get("source")
        if not isinstance(source, Mapping):
            raise FoundryError("LINEAGE_MANUAL_RECORD_INVALID", "A Recorded Art lacks the source binding of its reproduced Talent.")
        art_summary = (
            f"{art['technique_name']} as an exact fixed expression from the published Talent block; "
            "learning grants no Aspect, Talent, or modification permission."
        )
        records.append(_record_shell(
            record_id=art_id,
            content_type="recorded_art",
            display_name=str(art["display_name"]),
            pack_id=RECORDED_ART_PACK_ID,
            source=dict(source),
            summary=art_summary,
            legality_channels=[RECORDED_ART_CHANNEL, MANUAL_TRAINING_CHANNEL],
            authority=art_authority,
            contract=art_contract,
            tags=["factory-constructed", "recorded-art", "manual-expression"],
            minimum_cl=int(art.get("minimum_cl", 1)),
        ))
    return records


def constructed_art_contract(record: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return the embedded constructed-art contract when the record carries one."""
    binding = record.get("content_binding") if isinstance(record, Mapping) else None
    if not isinstance(binding, Mapping) or binding.get("pack_id") not in CONSTRUCTED_ART_PACK_IDS:
        return None
    factory = ((record.get("compatibility") or {}).get("factory") or {}) if isinstance(record, Mapping) else {}
    contract = factory.get("constructed_art")
    return contract if isinstance(contract, Mapping) else None


def constructed_art_payload(record: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return the art, kit or Manual a character's own stored record holds; None for a rules record."""
    contract = constructed_art_contract(record)
    if contract is None:
        return None
    if contract["kind"] == "recorded_art":
        return deepcopy(next(row for row in contract["bundle"]["recorded_arts"] if row["record_id"] == record["record_id"]))
    if contract["kind"] == "manual":
        return deepcopy(contract["bundle"]["manual"])
    return deepcopy(contract[{"forged_technique": "technique", STARTING_KIT_KIND: "kit"}[contract["kind"]]])


def render_constructed_art_display(
    record: Mapping[str, Any], *, projected_kind: str | None = None,
) -> dict[str, Any] | None:
    """An art saved under field names the builders no longer read keeps its name and says it is older."""
    try:
        return _rebuilt_art_display(record, projected_kind)
    except KeyError:
        from factory_authoring.record_display import OLDER_VERSION_LINE

        return {"summary": OLDER_VERSION_LINE, "display_projection": {
            "short_description": OLDER_VERSION_LINE, "full_description": OLDER_VERSION_LINE}}


def _rebuilt_art_display(record: Mapping[str, Any], projected_kind: str | None) -> dict[str, Any] | None:
    """Render an authenticated constructed record for display, not for storage.

    Returns None for ordinary catalog records. For constructed records the
    builders read only the typed contract; the saved display text is history.
    Installed sheets can pass an already authenticated typed ledger row and its
    kind instead of the original locked record.
    """
    if projected_kind is not None:
        if projected_kind == "forged_technique":
            from .forged_technique import render_forged_technique_fields

            text = forged_technique_record_text({**record, **render_forged_technique_fields(record)})
            short = record["effect"]["summary"][:500]
        else:
            raise ValueError(f"Unsupported constructed-art projection: {projected_kind}")
        return {"display_projection": {"short_description": short, "full_description": text}}

    contract = constructed_art_contract(record)
    if contract is None:
        return None
    kind = contract["kind"]
    if kind == "forged_technique":
        from .forged_technique import render_forged_technique_fields

        technique = contract["technique"]
        rebuilt = build_forged_technique_record({**technique, **render_forged_technique_fields(technique)})
    elif kind == STARTING_KIT_KIND:
        rebuilt = build_starting_kit_record(contract["kit"])
    else:  # Authenticated Manual or Recorded Art.
        rebuilt = next(
            row for row in build_lineage_manual_records(contract["bundle"])
            if row["record_id"] == record["record_id"]
        )
    return {
        "summary": rebuilt["summary"],
        "display_projection": {
            key: rebuilt["display_projection"][key]
            for key in _RENDERED_RECORD_FIELDS["display_projection"]
        },
    }


def forged_technique_of(record: Mapping[str, Any]) -> dict[str, Any]:
    """The technique a saved record holds, as it was forged: the rules of forging are for a new one."""
    return deepcopy(constructed_art_contract(record)["technique"])


_ANCHOR_LINE_RE = re.compile(r"^line:(\d+)(?::column:\d+)?$")


def published_source_text(factory_root: Path | None, source: Mapping[str, Any]) -> str:
    """Quote one locked source block from the Bible section store or the pinned Bible.

    The compiled store covers registered sections; a Bible record whose section
    is not registered yet resolves directly from the PIN-verified Bible book at
    its anchor line, hash-checked against the record. Nothing unverifiable is
    quoted: an empty return means no Bible text backs this record.
    """
    from .sources import published_block

    text = published_block(factory_root, source)
    if text:
        return text
    if not isinstance(source, Mapping):
        return ""
    path = str(source.get("factory_source_path") or source.get("path") or "")
    if not path.startswith("authority/bible/"):
        return ""
    line = source.get("line_start")
    if type(line) is not int:
        match = _ANCHOR_LINE_RE.match(str(source.get("anchor", "")))
        if not match:
            return ""
        line = int(match.group(1))
    expected_hash = source.get("source_file_sha256") or source.get("source_hash")
    book_file = Path(__file__).resolve().parents[2] / path
    try:
        data = book_file.read_bytes()
    except OSError:
        return ""
    if expected_hash and hashlib.sha256(data).hexdigest() != expected_hash:
        return ""
    lines = data.decode("utf-8", errors="replace").splitlines()
    start = line - 1
    if start < 0 or start >= len(lines):
        return ""
    heading = re.match(r"^(#{1,6})\s", lines[start])
    level = len(heading.group(1)) if heading else 6
    end = min(start + 80, len(lines))
    for index in range(start + 1, end):
        next_heading = re.match(r"^(#{1,6})\s", lines[index])
        if next_heading and len(next_heading.group(1)) <= level:
            end = index
            break
    try:
        from non_aspect_authority.subpath_excerpts import bible_line_span

        bible_line_span(path.removeprefix("authority/bible/"), line, end)
    except (KeyError, ValueError):
        return ""
    return "\n".join(lines[start:end]).strip()[:4000]


def validate_lineage_manual_record(
    record: Mapping[str, Any],
    *,
    root_dir: Path,
    factory_root: Path | None = None,
) -> dict[str, Any]:
    """Re-derive a Manual or Recorded Art and compare the complete bundle."""
    del root_dir  # Forging authority is separate; lineage sources quote the Bible.
    def invalid(message: str, **details: Any) -> FoundryError:
        return FoundryError(
            "CONSTRUCTED_ART_RECORD_INVALID",
            message,
            details={"record_id": record.get("record_id") if isinstance(record, Mapping) else None, **details},
        )
    if factory_root is None:
        raise invalid(
            "Lineage Manual validation requires an explicit Bible source root."
        )
    try:
        factory_root = Path(factory_root).resolve()
    except (TypeError, ValueError) as exc:
        raise invalid("The Bible source root is invalid.") from exc
    contract = constructed_art_contract(record)
    if contract is None or contract.get("schema") != CONSTRUCTED_ART_SCHEMA or contract.get("kind") not in {"manual", "recorded_art"}:
        raise invalid("The record does not carry a constructed Manual or Recorded Art contract.")
    bundle = contract.get("bundle")
    if not isinstance(bundle, Mapping) or not isinstance(bundle.get("manual"), Mapping) or not isinstance(bundle.get("recorded_arts"), list):
        raise invalid("The constructed Manual contract has no complete parent/child bundle.")
    manual = bundle["manual"]
    construction = manual.get("construction")
    request = construction.get("request") if isinstance(construction, Mapping) else None
    if not isinstance(request, Mapping):
        raise invalid("The Manual has no normalized construction request.")
    try:
        normalized = normalize_lineage_manual_request(request)
        request_hash = sha256_json(normalized)
        rebuilt_bundle = construct_lineage_manual(normalized)
        if not isinstance(construction, Mapping) or construction.get("request_sha256") != request_hash:
            raise invalid("The Manual construction request hash does not match its normalized request.", expected_request_sha256=request_hash)
        if construction.get("manual_id") != manual.get("manual_id"):
            raise invalid("The Manual identity is not bound to its normalized construction request.")
        if construction.get("seed") != normalized.get("seed"):
            raise invalid("The Manual construction seed does not match its normalized request.")
        for rebuilt_art in rebuilt_bundle.get("recorded_arts") or []:
            derivation = rebuilt_art.get("execution_derivation") if isinstance(rebuilt_art, Mapping) else None
            source = rebuilt_art.get("source") if isinstance(rebuilt_art, Mapping) else None
            quoted = derivation.get("source_block") if isinstance(derivation, Mapping) else None
            verified = published_source_text(factory_root, source)
            if (
                not isinstance(quoted, str)
                or not verified
                or quoted != verified
                or derivation.get("source_block_sha256") != sha256_bytes(verified.encode("utf-8"))
            ):
                raise invalid(
                    "Every Recorded Art quote must equal the hash-verified published Bible source block.",
                    child_record_id=rebuilt_art.get("record_id") if isinstance(rebuilt_art, Mapping) else None,
                    source_record_id=derivation.get("source_record_id") if isinstance(derivation, Mapping) else None,
                )
        expected_records = build_lineage_manual_records(rebuilt_bundle)
    except FoundryError as exc:
        if exc.code == "CONSTRUCTED_ART_RECORD_INVALID":
            raise
        raise invalid("The embedded Manual construction request is not valid.", cause=exc.code) from exc
    expected = next((row for row in expected_records if row.get("record_id") == record.get("record_id")), None)
    if expected is None:
        raise invalid("The record ID is not one of the rederived Manual bundle records.")
    _validate_record_derivation(record, expected, invalid)
    if contract.get("kind") == "recorded_art":
        art = next((row for row in rebuilt_bundle["recorded_arts"] if row.get("record_id") == record.get("record_id")), None)
        if not isinstance(art, Mapping):
            raise invalid("The Recorded Art child is absent from its rederived bundle.")
        derivation = art.get("execution_derivation") or {}
        block = derivation.get("source_block")
        if derivation.get("mode") != "quote_published_source_block" or not isinstance(block, str) or sha256_bytes(block.encode("utf-8")) != derivation.get("source_block_sha256"):
            raise invalid("The Recorded Art quote is not hash-bound to its published source block.")
        return deepcopy(dict(art))
    return deepcopy(dict(rebuilt_bundle["manual"]))


def construct_starting_kit(
    *,
    background_id: str,
    path_id: str,
    path_option: str,
    picks: Mapping[str, int],
    seed: str,
    purchases: Sequence[str] | None = None,
    treasure_weapon: Mapping[str, Any] | None = None,
    treasure_armor: Mapping[str, Any] | None = None,
    treasure_purchases: Mapping[str, Any] | None = None,
    weapon_requirements: Sequence[Mapping[str, Any]] = (),
    wielded: str | None = None,
    resolution_version: int = 2,
) -> dict[str, Any]:
    """Resolve the controller's kit decision into one typed, deterministic kit.

    ``treasure_weapon`` ({chassis_id, material_id, enchantment_ids, target_cl})
    adds the character's signature treasure weapon (Treasury and Armory);
    ``treasure_armor`` ({chassis_id, material_id, enhancement_ids, target_cl})
    its treasure armour (Chapter 3); ``treasure_purchases`` ({wondrous_ids,
    consumable_ids, target_cl}) Wondrous Treasures and consumables (Chapters 4-5);
    what the budget of that level has left after all of these is coin.
    Weapon and armour are of the best grade the level buys unless they name a ``grade``.
    ``wielded`` is the weapon in hand when a fight begins: an item of the kit,
    "treasure_weapon", or "unarmed".
    """
    from factory_authoring.starting_kits import resolve_starting_kit

    inputs = {
        "background_id": background_id,
        "path_id": path_id,
        "path_option": path_option,
        "picks": dict(sorted(dict(picks).items())),
        "seed": seed,
    }
    # Missing on legacy kits: preserve their input hashes and sealed bytes.
    if resolution_version != 1:
        inputs["resolution_version"] = resolution_version
    # Owner-preferred gear bought with Option B coin; absent (not empty) when
    # there is none, so earlier kits keep their identity.
    if purchases:
        inputs["purchases"] = list(purchases)
    if weapon_requirements:
        inputs["weapon_requirements"] = deepcopy(list(weapon_requirements))
    if wielded:
        inputs["wielded"] = wielded
    if treasure_weapon:
        from factory_authoring.treasure_weapons import APP_ROOT, AUTHORITY_PATH

        inputs["treasure_weapon"] = {
            "chassis_id": treasure_weapon["chassis_id"],
            "material_id": treasure_weapon["material_id"],
            "enchantment_ids": list(treasure_weapon["enchantment_ids"]),
            "target_cl": int(treasure_weapon["target_cl"]),
            **({"grade": treasure_weapon["grade"]} if treasure_weapon.get("grade") else {}),
            "authority_sha256": rule_sha256(APP_ROOT / AUTHORITY_PATH),
        }
    if treasure_armor:
        from factory_authoring.treasure_armor import APP_ROOT, AUTHORITY_PATH

        inputs["treasure_armor"] = {
            "chassis_id": treasure_armor["chassis_id"],
            "material_id": treasure_armor["material_id"],
            "enhancement_ids": list(treasure_armor["enhancement_ids"]),
            "target_cl": int(treasure_armor["target_cl"]),
            **({"grade": treasure_armor["grade"]} if treasure_armor.get("grade") else {}),
            "authority_sha256": rule_sha256(APP_ROOT / AUTHORITY_PATH),
        }
    if treasure_purchases:
        from factory_authoring.treasure_catalog import APP_ROOT, AUTHORITY_PATH

        inputs["treasure_purchases"] = {
            "wondrous_ids": list(treasure_purchases.get("wondrous_ids") or []),
            "consumable_ids": list(treasure_purchases.get("consumable_ids") or []),
            "target_cl": int(treasure_purchases["target_cl"]),
            "authority_sha256": rule_sha256(APP_ROOT / AUTHORITY_PATH),
        }
    try:
        resolved = resolve_starting_kit(background_id, path_id, path_option=path_option, picks=inputs["picks"], seed=seed, purchases=inputs.get("purchases"), weapon_requirements=weapon_requirements, resolution_version=resolution_version)
        inputs["authority_sha256"] = resolved["authority_sha256"]
        if "treasure_weapon" in inputs:
            from factory_authoring.treasure_weapons import resolve_treasure_weapon

            weapon = inputs["treasure_weapon"]
            resolved["treasure_weapon"] = resolve_treasure_weapon(
                target_cl=weapon["target_cl"],
                background_id=background_id,
                chassis_id=weapon["chassis_id"],
                material_id=weapon["material_id"],
                enchantment_ids=weapon["enchantment_ids"],
                grade=weapon.get("grade"),
            )
        if "treasure_armor" in inputs:
            from factory_authoring.treasure_armor import resolve_treasure_armor

            armor = inputs["treasure_armor"]
            resolved["treasure_armor"] = resolve_treasure_armor(
                target_cl=armor["target_cl"],
                background_id=background_id,
                path_id=path_id,
                chassis_id=armor["chassis_id"],
                material_id=armor["material_id"],
                enhancement_ids=armor["enhancement_ids"],
                grade=armor.get("grade"),
            )
        if "treasure_purchases" in inputs:
            from factory_authoring.treasure_catalog import resolve_treasure_catalog

            bought = inputs["treasure_purchases"]
            resolved["treasure_purchases"] = resolve_treasure_catalog(
                target_cl=bought["target_cl"],
                background_id=background_id,
                path_id=path_id,
                wondrous_ids=bought["wondrous_ids"],
                consumable_ids=bought["consumable_ids"],
                weapon_taken="treasure_weapon" in inputs,
                armor_taken="treasure_armor" in inputs,
                weapon_grade=inputs.get("treasure_weapon", {}).get("grade"),
                armor_grade=inputs.get("treasure_armor", {}).get("grade"),
            )
            resolved["coin_cc"] += round(resolved["treasure_purchases"]["left_gt"] * 100)
    except (FoundryError, KeyError, TypeError, ValueError) as exc:
        raise FoundryError("STARTING_KIT_RECORD_INVALID", "The starting kit cannot be resolved.", details={"cause": getattr(exc, "code", type(exc).__name__)}) from exc
    return {
        "schema": STARTING_KIT_SCHEMA,
        "kit_id": f"tianxia.constructed.starting_kit.{sha256_json(inputs)[:32]}",
        **inputs,
        "resolved": resolved,
    }


def starting_kit_record_text(kit: Mapping[str, Any]) -> str:
    resolved = kit["resolved"]
    lines = [f"Starting kit ({kit['path_option'].replace('_', ' ')})."]
    for item in resolved["items"]:
        printed = f" — printed: {item['printed']}" if item.get("printed") else ""
        lines.append(f"- {item['quantity']} × {item['name']} ({item['source']}){printed}")
    for trinket in resolved["trinkets"]:
        lines.append(f"- {trinket['text']} ({trinket['source']}; keepsake, no market value)")
    lines.append(f"Coin: {resolved['coin_cc']} Copper Cash.")
    lines.extend(f"Starting equipment notice: {message}" for message in resolved.get("warnings") or ())
    weapon = resolved.get("treasure_weapon")
    if weapon:
        enchantments = ", ".join(f"{row['name']} (+{row['equivalent_bonus']})" for row in weapon["enchantments"]) or "none"
        lines.append(
            f"Treasure weapon: {weapon['name']} ({weapon['grade_label']}; {weapon['material']['name']}: "
            f"{weapon['material']['property_name']}; enchantments: {enchantments}; value {weapon['value_gt']} GT)."
        )
    armor = resolved.get("treasure_armor")
    if armor:
        enhancements = ", ".join(f"{row['name']} (+{row['equivalent_bonus']})" for row in armor["enhancements"]) or "none"
        lines.append(
            f"Treasure armour: {armor['name']} ({armor['grade_label']}; AC {armor['chassis']['armor_class']} +{armor['refinement_bonus']}; "
            f"{armor['material']['name']}: {armor['material']['property_name']}; enhancements: {enhancements}; value {armor['value_gt']} GT)."
        )
    bought = resolved.get("treasure_purchases")
    if bought:
        for row in bought["wondrous"]:
            lines.append(f"Wondrous Treasure: {row['name']} ({row['grade']} {row['item_type']}; value {row['value_gt']} GT).")
        for row in bought["consumables"]:
            lines.append(f"Consumables: {row['batch_quantity']} {row['batch_unit']} of {row['name']} ({row['grade']}; {row['batch_price_gt']} GT).")
    return "\n".join(lines)


def build_starting_kit_record(kit: Mapping[str, Any]) -> dict[str, Any]:
    """Build the project-locked item record carrying one resolved starting kit."""
    if not isinstance(kit, Mapping) or kit.get("schema") != STARTING_KIT_SCHEMA:
        raise FoundryError("STARTING_KIT_RECORD_INVALID", "Only a typed starting kit can become a locked record.")
    kit = deepcopy(dict(kit))
    record_id = kit["kit_id"]
    pack_hash = _constructed_pack_hash(STARTING_KIT_PACK_ID, record_id, STARTING_KIT_PACK_VERSION)
    rule_id = f"{record_id}.starting-kit.v1"
    contract = {
        "schema": CONSTRUCTED_ART_SCHEMA,
        "kind": STARTING_KIT_KIND,
        "pack_id": STARTING_KIT_PACK_ID,
        "pack_version": STARTING_KIT_PACK_VERSION,
        "pack_hash": pack_hash,
        "rule_id": rule_id,
        "kit": kit,
    }
    text = starting_kit_record_text(kit)
    record: dict[str, Any] = {
        "schema_version": "TianxiaFoundry.RulesCatalogRecord.v1",
        "record_id": record_id,
        "content_type": STARTING_KIT_CONTENT_TYPE,
        "display_name": "Starting kit",
        "aliases": [],
        "tags": ["factory-constructed", "starting-kit", "mortal-equipment"],
        "publication": {"status": "published", "published_version": STARTING_KIT_PACK_VERSION, "replaced_by": None},
        "content_binding": {"pack_id": STARTING_KIT_PACK_ID, "pack_version": STARTING_KIT_PACK_VERSION, "pack_hash": pack_hash},
        "source": {
            "source_id": f"source.factory_constructed.starting_kit.{record_id.rsplit('.', 1)[-1]}",
            "path": FACTORY_CONSTRUCTED_SOURCE_PATH,
            "anchor": f"background:{kit['background_id']}",
            "source_hash": kit["authority_sha256"],
        },
        "summary": f"Printed Background kit and Path kit {kit['path_option'].replace('_', ' ')}: "
                   f"{len(kit['resolved']['items'])} items, {kit['resolved']['coin_cc']} CC.",
        "legality": {
            "acquisition_channels": [STARTING_KIT_CHANNEL],
            "prerequisites": [],
            "incompatibilities": [],
            "minimum_cl": 1,
            "realm_rules": {},
            "source_cl": {},
            "suppression": {},
        },
        "dependencies": sorted({kit["background_id"], kit["path_id"]}),
        "grants": [],
        "execution_templates": [],
        "display_projection": {"short_description": text[:500], "full_description": text, "surfaces": ["rules_catalog", "character_sheet"], "sort_key": "starting kit"},
        "compatibility": {
            "factory": {
                "producer": FACTORY_VERSION,
                "authority_classification": "factory_constructed",
                "selected_authority": True,
                "display_only_not_execution_authority": False,
                "mechanical_authority": True,
                "unresolved_normalization_notes": [],
                "retained_prerequisites": [],
                "retained_grants": [],
                "custom_design": False,
                "constructed_art": contract,
                "stage2_authority": {
                    "authority_complete": True,
                    "allowed_kinds": ["equipment_acquisition"],
                    "allowed_channels": [STARTING_KIT_CHANNEL],
                    "minimum_cl": 1,
                    "rule_id": rule_id,
                },
            },
            "gm_screen": {"consumer": CATALOG_GM_COMPATIBILITY_VERSION, "projection_status": "starting-kit-record"},
        },
        "revision_history": [{"version": STARTING_KIT_PACK_VERSION, "summary": "Factory-constructed starting kit from the printed Background and Path kits.", "previous_record_hash": None}],
        "regression_tests": [{"test_id": f"{record_id}.rederive", "kind": "starting-kit-rederivation", "expected": {"record_id": record_id, "content_type": STARTING_KIT_CONTENT_TYPE}}],
    }
    record["record_hash"] = canonical_record_hash(record)
    return record


def validate_starting_kit_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Re-resolve a locked starting kit from the pinned kit authority and rebuild its record."""
    def invalid(message: str, **details: Any) -> FoundryError:
        return FoundryError(
            "CONSTRUCTED_ART_RECORD_INVALID",
            message,
            details={"record_id": record.get("record_id") if isinstance(record, Mapping) else None, **details},
        )

    contract = constructed_art_contract(record)
    if contract is None or contract.get("schema") != CONSTRUCTED_ART_SCHEMA or contract.get("kind") != STARTING_KIT_KIND:
        raise invalid("The record does not carry a constructed starting-kit contract.")
    kit = contract.get("kit")
    if not isinstance(kit, Mapping):
        raise invalid("The constructed starting-kit contract has no typed kit payload.")
    try:
        expected_kit = construct_starting_kit(
            background_id=kit["background_id"],
            path_id=kit["path_id"],
            path_option=kit["path_option"],
            picks=kit["picks"],
            seed=kit["seed"],
            purchases=kit.get("purchases"),
            treasure_weapon=kit.get("treasure_weapon"),
            treasure_armor=kit.get("treasure_armor"),
            treasure_purchases=kit.get("treasure_purchases"),
            weapon_requirements=kit.get("weapon_requirements") or (),
            wielded=kit.get("wielded"),
            resolution_version=kit.get("resolution_version", 1),
        )
    except (FoundryError, KeyError, TypeError) as exc:
        raise invalid("The starting kit does not re-resolve under the pinned kit authority.", cause=getattr(exc, "code", type(exc).__name__)) from exc
    if canonical_json(expected_kit) != canonical_json(kit):
        raise invalid("The locked starting kit differs from its deterministic re-resolution.")
    _validate_record_derivation(record, build_starting_kit_record(expected_kit), invalid)
    return deepcopy(dict(kit))


def validate_constructed_art_record(
    record: Mapping[str, Any],
    *,
    root_dir: Path,
    factory_root: Path | None = None,
) -> dict[str, Any]:
    """Dispatch constructed-record authentication by its typed artifact kind."""
    contract = constructed_art_contract(record)
    if contract is None:
        raise FoundryError(
            "CONSTRUCTED_ART_RECORD_INVALID",
            "The record does not carry a recognized constructed-art contract.",
            details={"record_id": record.get("record_id") if isinstance(record, Mapping) else None},
        )
    if contract.get("kind") == "forged_technique":
        return forged_technique_of(record)
    if contract.get("kind") in {"manual", "recorded_art"}:
        return validate_lineage_manual_record(record, root_dir=root_dir, factory_root=factory_root)
    if contract.get("kind") == STARTING_KIT_KIND:
        return validate_starting_kit_record(record)
    raise FoundryError(
        "CONSTRUCTED_ART_RECORD_INVALID",
        "The constructed-art kind is unsupported.",
        details={"record_id": record.get("record_id"), "kind": contract.get("kind")},
    )


__all__ = [
    "CONSTRUCTED_ART_PACK_IDS",
    "CONSTRUCTED_ART_SCHEMA",
    "FORGED_TECHNIQUE_CHANNEL",
    "FORGED_TECHNIQUE_CONTENT_TYPE",
    "FORGED_TECHNIQUE_PACK_ID",
    "FORGED_TECHNIQUE_PACK_VERSION",
    "MANUAL_PACK_ID",
    "MANUAL_CHANNEL",
    "RECORDED_ART_PACK_ID",
    "RECORDED_ART_CHANNEL",
    "build_forged_technique_record",
    "build_lineage_manual_records",
    "constructed_art_contract",
    "constructed_art_payload",
    "render_constructed_art_display",
    "forged_technique_record_text",
    "forged_technique_of",
    "validate_lineage_manual_record",
    "validate_constructed_art_record",
    "STARTING_KIT_CHANNEL",
    "STARTING_KIT_KIND",
    "STARTING_KIT_PACK_ID",
    "build_starting_kit_record",
    "construct_starting_kit",
    "validate_starting_kit_record",
]
