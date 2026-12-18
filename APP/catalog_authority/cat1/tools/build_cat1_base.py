"""Build the CAT1 registries from the pinned Bible and the repo catalog.

Inputs (all in this repo; nothing is read from the old Factory zip):
  * authority/bible/PIN.txt -- the pinned Bible commitment.
  * authority/bible/02_aspects_of_the_dao/*.md -- one file per Aspect
    (heading label, printed heading, file hash).
  * catalog/aspect_talent_authority_v1.json -- talent candidates classified
    from exact Bible Book 2 headings (records + synthesized talents), and
    the aspect coverage label set (85 canonical names + 13 extra labels).
  * authority/bible/01_cultivators_handbook/13_backgrounds.md -- the printed
    Background Aspect & Talent pairs (talent names for background routes).
  * non_aspect_authority/background_route_links.py ROUTE_TARGETS -- the
    reviewed background-route foreign keys (route id -> canonical Aspect id)
    that non_aspect_authority and the catalog already enforce.

Only fields with a non-test reader are written (see
catalog_authority/aspect_identity.py, catalog_authority/cat3/compiler.py,
catalog/service.py, non_aspect_authority/service.py); the unread legacy
outputs are removed below. Run from APP:

    python catalog_authority/cat1/tools/build_cat1_base.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parents[3]
CAT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = CAT_ROOT / "data"
SCHEMA_DIR = CAT_ROOT / "schemas"
BIBLE2_REL = (Path("authority/bible") / "02_aspects_of_the_dao").as_posix()
BACKGROUND_REL = "authority/bible/01_cultivators_handbook/13_backgrounds.md"
CATALOG_REL = "catalog/aspect_talent_authority_v1.json"
SOURCE_PACK = "Tianxia Bible (pinned)"
SCHEMA_URI = "https://json-schema.org/draft/2020-12/schema"

sys.path.insert(0, str(APP_ROOT))
from non_aspect_authority.background_route_links import ROUTE_TARGETS  # noqa: E402

# Labels that appear in the catalog coverage set but are not canonical
# Aspects. Classification and target are the reviewed mapping the catalog
# and cat3 already use; Fencing is an alias of The Piercing Needle.
EXTRA_LABELS = {
    "Fencing": ("alias", "The Piercing Needle"),
    "Harvesting-Gathering": ("alias", "Harvesting Gathering"),
    "Chains / Meridian": ("content_family_label", "Chains"),
    "Pressure Points / Meridian": ("content_family_label", "Pressure Points"),
    "Chakra Imbuement": ("content_family_label", "Imbuement"),
    "Chakra Universal": ("route_label", None),
    "Drain": ("content_family_label", None),
    "Phasing": ("content_family_label", None),
    "Predator": ("content_family_label", None),
    "Vitality": ("content_family_label", None),
    "Universal": ("generated_coverage_grouping", None),
    "Universal C09": ("generated_coverage_grouping", None),
    "Universal Martial": ("route_label", None),
}

CLASSIFICATION_MAP = {
    "actual_talent": "CONFIRMED_SELECTABLE_TALENT",
    "aspect_base_ability": "BASE_ASPECT_ABILITY",
    "cultivation_insight": "CULTIVATION_INSIGHT",
    "variant_expression": "VARIANT_EXPRESSION",
    "path_expression": "PATH_EXPRESSION",
    "structural_label": "STRUCTURAL_HEADING",
    "descriptive_or_unclassified": "OTHER_CONFIRMED_NON_TALENT",
    "unresolved_candidate": "AMBIGUOUS_REQUIRES_AUTHORITY_DECISION",
}

# Outputs with no non-test reader, removed on each run so a stale tree
# cannot keep shipping them.
LEGACY_FILES = [
    "data/aspect_talent_memberships.v1.json",
    "data/aspect_talent_memberships.v1.csv",
    "data/owner_readable_projection.v1.json",
    "data/owner_readable_projection.v1.csv",
    "data/prerequisite_projection.v1.json",
    "data/prerequisite_projection.v1.csv",
    "data/selection_dispositions.v1.json",
    "data/unresolved_authority_decisions.v1.json",
    "data/unresolved_220_resolution_report.v1.csv",
    "schemas/prerequisite_projection.schema.json",
    "schemas/owner_readable_projection.schema.json",
    "schemas/selection_disposition.schema.json",
    "schemas/unresolved_authority_decisions.schema.json",
    "tools/build_cat1_overlay.py",
]

CSV_PROVENANCE_KEYS = {
    "source_pack",
    "source_version",
    "source_provenance",
    "source_attribution",
    "exact_source_path",
    "exact_source_anchor",
    "exact_source_section",
    "source_section_line_start",
    "source_section_line_end",
    "source_section_sha256",
    "source_refs",
    "source_context",
}


def canonical_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_bytes(obj))


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    # CSV audit projections carry no source provenance (OD4); the JSON
    # registries keep their provenance fields.
    clean = [{k: v for k, v in row.items() if k not in CSV_PROVENANCE_KEYS} for row in rows]
    fieldnames: list[str] = []
    for row in clean:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for row in clean:
            cooked = {}
            for k in fieldnames:
                v = row.get(k, "")
                cooked[k] = json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",", ":")) if isinstance(v, (dict, list, bool)) or v is None else v
            w.writerow(cooked)


def commit_record(record: dict[str, Any]) -> dict[str, Any]:
    base = {k: v for k, v in record.items() if k != "record_commitment_sha256"}
    out = dict(base)
    out["record_commitment_sha256"] = sha256_bytes(canonical_bytes(base))
    return out


def envelope(schema: str, records: list[dict[str, Any]], counts: dict[str, Any], auth_sha: str) -> dict[str, Any]:
    obj = {
        "schema": schema,
        "checkpoint": "CAT1",
        "deterministic_serialization": "UTF-8 canonical JSON; sorted keys; compact separators; LF terminator",
        "source_authority_sha256": auth_sha,
        "counts": counts,
        "records": records,
    }
    obj["registry_commitment_sha256"] = sha256_bytes(canonical_bytes({k: v for k, v in obj.items() if k != "registry_commitment_sha256"}))
    return obj


def norm_key(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value).replace("’", "'").replace("‘", "'")
    return re.sub(r"[^a-z0-9]+", "_", folded.casefold()).strip("_")


def aspect_id_for(name: str) -> str:
    return f"tianxia.aspect.{norm_key(name)}"


def heading_parts(lines: list[str]) -> tuple[str, str, str | None]:
    """Printed heading, its Aspect label, and its parenthetical alias."""
    heading = lines[0].lstrip("#").strip()
    paren = re.search(r"\*\(([^)]*)\)\*", heading)
    label = re.sub(r"\s*\*\([^)]*\)\*", "", heading).strip()
    label = re.sub(r"^Way of\s+", "", label, flags=re.I).strip()
    label = re.sub(r"^the\s+", "", label, flags=re.I).strip()
    return heading, label, (paren.group(1).strip() if paren else None)


def background_talent_names(lines: list[str]) -> dict[str, tuple[str, int]]:
    """Printed Background talent names by slug, from Aspect & Talent lines."""
    found: dict[str, tuple[str, int]] = {}
    for lineno, line in enumerate(lines, 1):
        if "aspect" not in line.casefold() or "Choose one Aspect/Talent pair" in line:
            continue
        talents: list[str] = []
        marker = "choose 1 talent:"
        if marker in line.casefold():
            tail = line[line.casefold().index(marker) + len(marker):]
            talents = [t.strip().strip("*").rstrip(".") for t in re.split(r",\s*(?:or\s+)?|\s+or\s+", tail)]
        else:
            for match in re.finditer(r"\(([^()]*)\)", line):
                content = match.group(1)
                if "—" in content:
                    content = content.split("—", 1)[1]
                talents.extend(t.strip().strip("*").rstrip(".") for t in content.split(" or "))
        for talent in talents:
            if talent and talent.casefold() not in {"dormant", "preparatory"}:
                found.setdefault(norm_key(talent), (talent, lineno))
    return found


def registry_schema(schema_id: str, required: list[str]) -> dict[str, Any]:
    return {
        "$schema": SCHEMA_URI,
        "$id": schema_id,
        "type": "object",
        "required": ["schema", "records", "registry_commitment_sha256"],
        "properties": {
            "schema": {"type": "string"},
            "records": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": required + ["record_commitment_sha256"],
                    "properties": {"record_commitment_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"}},
                    "additionalProperties": True,
                },
            },
            "registry_commitment_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        },
        "additionalProperties": True,
    }


VALIDATOR = '''"""Verify the CAT1 registries in this tree; counts are derived, not pinned."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def canonical_bytes(o):
    return (json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\\n").encode("utf-8")


def record_ok(r):
    b = {k: v for k, v in r.items() if k != "record_commitment_sha256"}
    return hashlib.sha256(canonical_bytes(b)).hexdigest() == r.get("record_commitment_sha256")


def registry_ok(o):
    b = {k: v for k, v in o.items() if k != "registry_commitment_sha256"}
    return hashlib.sha256(canonical_bytes(b)).hexdigest() == o.get("registry_commitment_sha256")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    a = ap.parse_args()
    root = Path(a.root).resolve()
    data = root / "catalog_authority" / "cat1" / "data"
    names = {
        "aspects": "canonical_aspects.v1.json",
        "talents": "canonical_talents.v1.json",
        "labels": "aspect_aliases_and_labels.v1.json",
        "mixed": "mixed_candidate_classification.v1.json",
        "background": "background_origin_talent_routes.v1.json",
    }
    regs = {k: json.loads((data / v).read_text(encoding="utf-8")) for k, v in names.items()}
    r = {k: v["records"] for k, v in regs.items()}
    assert all(registry_ok(v) for v in regs.values())
    assert all(record_ok(x) for rows in r.values() for x in rows)
    aspect_ids = [x["canonical_aspect_id"] for x in r["aspects"]]
    assert len(aspect_ids) == len(set(aspect_ids)) == 85
    assert not any(x["display_name"] == "Fencing" for x in r["aspects"])
    piercing = next(x for x in r["aspects"] if x["display_name"] == "The Piercing Needle")
    fencing = next(x for x in r["labels"] if x["label"] == "Fencing")
    assert fencing["canonical_aspect_id"] == piercing["canonical_aspect_id"]
    harvest = next(x for x in r["aspects"] if x["display_name"] == "Harvesting Gathering")
    assert next(x for x in r["labels"] if x["label"] == "Harvesting-Gathering")["canonical_aspect_id"] == harvest["canonical_aspect_id"]
    talent_ids = [x["canonical_talent_id"] for x in r["talents"]]
    assert len(talent_ids) == len(set(talent_ids))
    assert all(x["owning_canonical_aspect_id"] in set(aspect_ids) for x in r["talents"])
    fencing_talents = [x for x in r["talents"] if x["legacy_source_aspect_label"] == "Fencing"]
    assert all(x["owning_canonical_aspect_id"] == piercing["canonical_aspect_id"] for x in fencing_talents)
    confirmed = {x["candidate_record_id"] for x in r["mixed"] if x["cat1_classification"] == "CONFIRMED_SELECTABLE_TALENT"}
    assert confirmed == set(talent_ids)
    assert not any(x["cat1_classification"] == "AMBIGUOUS_REQUIRES_AUTHORITY_DECISION" and x["owner_selectable_output"] for x in r["mixed"])
    route_ids = [x["background_route_record_id"] for x in r["background"]]
    assert len(route_ids) == len(set(route_ids))
    print(json.dumps({"result": "PASS", "aspects": len(r["aspects"]), "talents": len(r["talents"]), "mixed": len(r["mixed"]), "background_only": len(r["background"]), "fencing_mapped": len(fencing_talents)}, sort_keys=True))


if __name__ == "__main__":
    main()
'''


def build() -> None:
    pin_bytes = (APP_ROOT / "authority/bible/PIN.txt").read_bytes()
    auth_sha = sha256_bytes(pin_bytes)
    source_version = pin_bytes.decode("utf-8").splitlines()[0].strip()

    aspect_files: dict[str, tuple[str, list[str]]] = {}
    for path in sorted((APP_ROOT / BIBLE2_REL).glob("*.md")):
        if path.name.startswith("00_"):
            continue
        slug = path.name.split("_", 1)[1][:-3]
        aspect_files[slug] = (f"{BIBLE2_REL}/{path.name}", path.read_text(encoding="utf-8-sig").splitlines())
    assert len(aspect_files) == 85, len(aspect_files)

    catalog_path = APP_ROOT / CATALOG_REL
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    coverage_labels = set(catalog["aspect_coverage"])
    canonical_names = sorted(coverage_labels - set(EXTRA_LABELS))
    assert len(canonical_names) == 85, canonical_names
    assert {norm_key(n) for n in canonical_names} == set(aspect_files)
    canonical_set = set(canonical_names)
    label_target = {label: target for label, (_, target) in EXTRA_LABELS.items() if target}

    def canonical_for(source_label: str) -> str | None:
        name = label_target.get(source_label, source_label)
        return name if name in canonical_set else None

    def provenance(path: str, anchor: str, file_sha: str | None) -> dict[str, Any]:
        return {
            "source_pack": SOURCE_PACK,
            "source_version": source_version,
            "source_path": path,
            "source_anchor": anchor,
            "source_authority_sha256": auth_sha,
            "source_file_sha256": file_sha,
        }

    aspect_records = []
    for name in canonical_names:
        rel, lines = aspect_files[norm_key(name)]
        heading, heading_label, paren_alias = heading_parts(lines)
        aliases = set()
        if norm_key(heading_label) != norm_key(name):
            aliases.add(heading_label)
        # Single-word parentheticals are name aliases (Fencing, Scout);
        # multi-word ones are category tags (Forbidden Apex Aspect).
        if paren_alias and " " not in paren_alias:
            aliases.add(paren_alias)
        for label, (kind, target) in EXTRA_LABELS.items():
            if kind == "alias" and target == name:
                aliases.add(label)
        section_sha = sha256_bytes(("\n".join(lines) + "\n").encode("utf-8"))
        aspect_records.append(commit_record({
            "canonical_aspect_id": aspect_id_for(name),
            "display_name": name,
            "aliases": sorted(aliases),
            "exact_published_source_section": heading,
            "source_section_line_start": 1,
            "source_section_line_end": len(lines),
            "source_section_sha256": section_sha,
            "source_pack": SOURCE_PACK,
            "source_version": source_version,
            "source_provenance": provenance(rel, "line:1", section_sha),
        }))
    aspect_records.sort(key=lambda r: r["canonical_aspect_id"])
    aspect_by_id = {r["canonical_aspect_id"]: r for r in aspect_records}

    label_records = []
    for label in sorted(EXTRA_LABELS):
        kind, target = EXTRA_LABELS[label]
        label_records.append(commit_record({
            "label": label,
            "normalized_key": norm_key(label),
            "label_classification": kind,
            "canonical_aspect_id": aspect_id_for(target) if target else None,
            "canonical_display_name": target,
            "source_provenance": provenance(CATALOG_REL, f"source-label:{label}", sha256_file(catalog_path)),
        }))

    candidates = []
    for rid in sorted(catalog["records"]):
        rec = catalog["records"][rid]
        citation = rec["source_citation"]
        candidates.append({
            "record_id": rid, "display_name": rec["display_name"], "aspect_name": rec["aspect_name"],
            "classification": rec["classification"], "selectable": bool(rec["selectable_talent"]),
            "reason": rec.get("reason") or "", "packet_type": rec.get("packet_type"),
            "catalog_role": rec.get("catalog_role"), "source_refs": rec.get("declared_source_refs") or [],
            "path": citation["path"], "line": citation["line"], "heading": citation["heading"],
            "file_sha256": citation["file_sha256"],
        })
    for rec in sorted(catalog["synthesized_talents"], key=lambda r: r["record_id"]):
        citation = rec["source_citation"]
        candidates.append({
            "record_id": rec["record_id"], "display_name": rec["display_name"], "aspect_name": rec["aspect_name"],
            "classification": rec["classification"], "selectable": bool(rec["selectable_talent"]),
            "reason": rec.get("reason") or "", "packet_type": None, "catalog_role": None,
            "source_refs": [f"{citation['path']}:{citation['line']}"],
            "path": citation["path"], "line": citation["line"], "heading": citation["heading"],
            "file_sha256": citation["file_sha256"],
        })

    talents, mixed = [], []
    for cand in candidates:
        canonical_name = canonical_for(cand["aspect_name"])
        classification = CLASSIFICATION_MAP[cand["classification"]]
        context: dict[str, Any] = {"declared_source_refs": cand["source_refs"]}
        if cand["classification"] == "unresolved_candidate":
            context["exact_name_heading_hits"] = [{"line": cand["line"], "heading": cand["heading"], "path": cand["path"]}]
        mixed.append(commit_record({
            "candidate_record_id": cand["record_id"],
            "display_name": cand["display_name"],
            "source_label": cand["aspect_name"],
            "mapped_canonical_aspect_id": aspect_id_for(canonical_name) if canonical_name else None,
            "cat1_classification": classification,
            "qa2_prior_classification": cand["classification"],
            "confirmed_selectable_talent": cand["selectable"],
            "owner_selectable_output": cand["selectable"],
            "reason": cand["reason"],
            "packet_type": cand["packet_type"],
            "catalog_role": cand["catalog_role"],
            "source_refs": cand["source_refs"],
            "source_context": context,
            "source_provenance": provenance(CATALOG_REL, f"record:{cand['record_id']}", sha256_file(catalog_path)),
        }))
        if cand["selectable"]:
            assert canonical_name is not None, cand
            talents.append(commit_record({
                "canonical_talent_id": cand["record_id"],
                "display_name": cand["display_name"],
                "owning_canonical_aspect_id": aspect_id_for(canonical_name),
                "owning_canonical_aspect_name": canonical_name,
                "legacy_source_aspect_label": cand["aspect_name"],
                "exact_source_path": cand["path"],
                "exact_source_anchor": f"line:{cand['line']}",
                "source_provenance": provenance(cand["path"], f"line:{cand['line']}", cand["file_sha256"]),
            }))
    talents.sort(key=lambda r: r["canonical_talent_id"])
    mixed.sort(key=lambda r: r["candidate_record_id"])

    background_lines = (APP_ROOT / BACKGROUND_REL).read_text(encoding="utf-8-sig").splitlines()
    printed_names = background_talent_names(background_lines)
    background_sha = sha256_file(APP_ROOT / BACKGROUND_REL)
    background_routes = []
    for route_id in sorted(ROUTE_TARGETS):
        canonical_aspect_id, _choice_id = ROUTE_TARGETS[route_id]
        talent_name, lineno = printed_names[route_id.rsplit(".", 1)[1]]
        aspect_name = aspect_by_id[canonical_aspect_id]["display_name"]
        background_routes.append(commit_record({
            "background_route_record_id": route_id,
            "display_name": f"{talent_name} ({aspect_name})",
            "canonical_aspect_id": canonical_aspect_id,
            "canonical_aspect_name": aspect_name,
            "background_only": True,
            "ordinary_training_presentation": False,
            "selection_disposition": "BACKGROUND_ORIGIN_ONLY",
            "acquisition_route": "background-talent-selection",
            # The old per-route sentence is not printed in the Bible; the
            # reader shows nothing for it (logged in no_bible.tsv).
            "source_text": "",
            "source_provenance": provenance(BACKGROUND_REL, f"line:{lineno}", background_sha),
        }))
    background_routes.sort(key=lambda r: r["background_route_record_id"])

    registries = {
        "canonical_aspects.v1.json": envelope(
            "TianxiaCAT1.CanonicalAspectRegistry.v1", aspect_records,
            {"canonical_aspects": len(aspect_records)}, auth_sha),
        "aspect_aliases_and_labels.v1.json": envelope(
            "TianxiaCAT1.AspectAliasRegistry.v1", label_records,
            {"extra_labels": len(label_records)}, auth_sha),
        "canonical_talents.v1.json": envelope(
            "TianxiaCAT1.CanonicalTalentRegistry.v1", talents,
            {"confirmed_unique_selectable_talents": len(talents),
             "fencing_labelled_mapped": sum(1 for t in talents if t["legacy_source_aspect_label"] == "Fencing")}, auth_sha),
        "mixed_candidate_classification.v1.json": envelope(
            "TianxiaCAT1.MixedCandidateClassification.v1", mixed,
            {"mixed_candidate_rows": len(mixed),
             "classification_counts": dict(sorted(Counter(r["cat1_classification"] for r in mixed).items()))}, auth_sha),
        "background_origin_talent_routes.v1.json": envelope(
            "TianxiaCAT1.BackgroundOriginTalentRoutes.v1", background_routes,
            {"background_only_routes": len(background_routes)}, auth_sha),
    }
    for legacy in LEGACY_FILES:
        stale = CAT_ROOT / legacy
        if stale.is_file():
            stale.unlink()
    for filename, obj in registries.items():
        write_json(DATA_DIR / filename, obj)
    write_csv(DATA_DIR / "canonical_aspects.v1.csv", aspect_records)
    write_csv(DATA_DIR / "canonical_talents.v1.csv", talents)
    write_csv(DATA_DIR / "mixed_candidate_classification.v1.csv", mixed)
    write_csv(DATA_DIR / "background_origin_talent_routes.v1.csv", background_routes)

    schemas = {
        "canonical_aspect_registry.schema.json": registry_schema(
            "urn:tianxia:cat1:canonical-aspect-registry:v1",
            ["canonical_aspect_id", "display_name", "aliases", "source_provenance"]),
        "aspect_alias_registry.schema.json": registry_schema(
            "urn:tianxia:cat1:aspect-alias-registry:v1",
            ["label", "label_classification", "canonical_aspect_id", "canonical_display_name", "source_provenance"]),
        "canonical_talent_registry.schema.json": registry_schema(
            "urn:tianxia:cat1:canonical-talent-registry:v1",
            ["canonical_talent_id", "display_name", "owning_canonical_aspect_id", "owning_canonical_aspect_name",
             "legacy_source_aspect_label", "exact_source_path", "exact_source_anchor", "source_provenance"]),
        "mixed_candidate_classification.schema.json": registry_schema(
            "urn:tianxia:cat1:mixed-candidate-classification:v1",
            ["candidate_record_id", "display_name", "source_label", "mapped_canonical_aspect_id",
             "cat1_classification", "qa2_prior_classification", "confirmed_selectable_talent",
             "owner_selectable_output", "reason", "packet_type", "catalog_role", "source_refs",
             "source_context", "source_provenance"]),
        "overlay_manifest.schema.json": {
            "$schema": SCHEMA_URI,
            "$id": "urn:tianxia:cat1:overlay-manifest:v1",
            "type": "object",
            "required": ["schema", "checkpoint", "result", "output_mode", "counts", "files",
                         "runtime_integration", "ui_integration", "source_modification"],
            "properties": {
                "schema": {"const": "TianxiaCAT1.OverlayManifest.v1"},
                "checkpoint": {"const": "CAT1"},
                "result": {"enum": ["CAT1_CANONICAL_AUTHORITY_OVERLAY_READY"]},
                "output_mode": {"const": "NEW_FILES_ONLY_OVERLAY"},
                "counts": {"type": "object"},
                "files": {"type": "array", "items": {"type": "object", "required": ["path", "sha256", "bytes"]}},
                "runtime_integration": {"const": False},
                "ui_integration": {"const": False},
                "source_modification": {"const": False},
            },
            "additionalProperties": True,
        },
    }
    for filename, obj in schemas.items():
        write_json(SCHEMA_DIR / filename, obj)

    write_text(CAT_ROOT / "validators" / "validate_cat1_overlay.py", VALIDATOR)
    write_text(CAT_ROOT / "README.md", """# CAT1 registries

Canonical Aspect/talent registries derived from the pinned Bible and
`catalog/aspect_talent_authority_v1.json`. Readers: aspect identity
resolution, the CAT3 compiler's prior registries, the catalog background
choices, and the non-aspect background-route authority.

Rebuild from APP (repo inputs only, no external packs):

    python catalog_authority/cat1/tools/build_cat1_base.py

Validate from APP:

    python catalog_authority/cat1/validators/validate_cat1_overlay.py .
""")

    def inventory(exclude_manifest: bool) -> list[dict[str, Any]]:
        excluded = {"OVERLAY_FILE_HASHES.json"} | ({"OVERLAY_MANIFEST.json"} if exclude_manifest else set())
        return [
            {"path": p.relative_to(APP_ROOT).as_posix(), "sha256": sha256_file(p), "bytes": p.stat().st_size}
            for p in sorted(CAT_ROOT.rglob("*"))
            if p.is_file() and p.name not in excluded
        ]

    manifest = {
        "schema": "TianxiaCAT1.OverlayManifest.v1",
        "checkpoint": "CAT1",
        "result": "CAT1_CANONICAL_AUTHORITY_OVERLAY_READY",
        "output_mode": "NEW_FILES_ONLY_OVERLAY",
        "source_authority_sha256": auth_sha,
        "counts": {
            "canonical_aspects": len(aspect_records),
            "canonical_talents": len(talents),
            "mixed_candidates": len(mixed),
            "background_only_routes": len(background_routes),
            "fencing_mapped": sum(1 for t in talents if t["legacy_source_aspect_label"] == "Fencing"),
            "remaining_ambiguous_candidates": sum(1 for r in mixed if r["cat1_classification"] == "AMBIGUOUS_REQUIRES_AUTHORITY_DECISION"),
        },
        "runtime_integration": False,
        "ui_integration": False,
        "source_modification": False,
        "files": inventory(exclude_manifest=True),
    }
    write_json(CAT_ROOT / "OVERLAY_MANIFEST.json", manifest)
    write_json(CAT_ROOT / "OVERLAY_FILE_HASHES.json", {
        "schema": "TianxiaCAT1.OverlayFileHashes.v1",
        "coverage_policy": "Every regular file in catalog_authority/cat1 except this inventory itself.",
        "files": inventory(exclude_manifest=False),
    })


if __name__ == "__main__":
    build()




