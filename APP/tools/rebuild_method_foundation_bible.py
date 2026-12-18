"""Rebuild Method/Foundation registry prose fields from the pinned Bible (Book 4).

From APP: python -m tools.rebuild_method_foundation_bible
Typed structure (ids, AP routing, compatibility traits, shapes) stays. Prose that
cited the pre-Bible readable copies (source_text.description, owner_readable
descriptions, trait-provenance excerpts and artifact hashes, foundation source
pointers and summaries, override evidence quotes) is replaced with the pinned
Bible section through non_aspect_authority.subpath_excerpts.bible_section.
Entries with no Bible heading are left out and printed as NO-BIBLE.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
import sys

APP = Path(__file__).resolve().parents[1]
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

from non_aspect_authority.subpath_excerpts import BibleHeadingError, bible_section

AUTHORITY = APP / "non_aspect_authority/authority"
METHODS_BOOK = "04_methods_and_foundations/01_cultivation_methods_catalog.md"
FOUNDATIONS_BOOK = "04_methods_and_foundations/02_foundations_rules_and_catalog.md"
METHODS_FILE = "Tianxia_Methods_Typed_Registry_v0_6.json"
TRAIT_FILE = "Foundation_Trait_Reference_v0_6.json"
RUNTIME_FILE = "Foundation_Runtime_Authority_v0_4C.json"
OVERRIDES_FILE = "Exact_Named_Method_Foundation_Overrides_v0_6.json"
GM_FILE = "Tianxia_Foundations_Unified_Transparent_GM_Screen_Catalog_v0_4C.md"


def _dump(path: Path, doc) -> None:
    if path.name == RUNTIME_FILE:
        # The runtime file ships compact; keep its on-disk style.
        payload = (json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    else:
        payload = (json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if not path.exists() or path.read_bytes() != payload:
        path.write_bytes(payload)
        print(path.relative_to(APP))


def _method_desc(section) -> str:
    lines = section.text.splitlines()
    body = [line for line in lines[1:] if not line.startswith("**Granted Path")]
    return "\n".join(body).strip()


def _foundation_lead(section) -> str:
    """First prose paragraph after the grade line and quote block."""
    lines = section.text.splitlines()[1:]
    body = []
    for line in lines:
        if not body and (line.startswith("**Grade:**") or line.lstrip().startswith(">") or not line.strip()):
            continue
        if line.startswith("### "):
            break
        if line.strip():
            body.append(line.strip())
        elif body:
            break
    return " ".join(body)


# Bible ### subsections behind each foundation provenance surface name.
FOUNDATION_SURFACE_HEADINGS = {
    "Resource": ("Resource",),
    "Features": ("Features",),
    "Compatibility": ("Compatibility",),
    "Risks and Consequences": ("Risks",),
    "Repair and Recovery": ("Repair Practices",),
    "Advancement and Foundation Challenges": ("Foundation Challenges",),
    "Lineage Hooks": ("Lineage Hooks",),
    "compatibility_or_feature_surface": ("Compatibility", "Features"),
    "ordinary_surface": ("Features",),
}
PROFILE_SURFACES = ("Foundation Profile", "heading_or_profile")
# A surface the Bible states is absent is quoted from its own Source Gaps bullet.
GAP_KEYWORDS = {"Repair and Recovery": "repair", "Advancement and Foundation Challenges": "foundation challenge"}
# Method provenance rows whose source field is an AP grant or Path field.
METHOD_PATH_SURFACES = ("explicit_ap_grants", "primary_cultivation_form", "secondary_form_tags")


def _subsection(text: str, name: str) -> str:
    """Body of one ### subsection of a Bible section, heading excluded."""
    out, inside = [], False
    for line in text.splitlines():
        if line.startswith("### "):
            if inside:
                break
            inside = line[4:].strip() == name
            continue
        if inside:
            out.append(line)
    return "\n".join(out).strip()


def _gap_bullet(section, name: str) -> str:
    """The Source Gaps bullet that states this surface is absent from the Bible."""
    keyword = GAP_KEYWORDS.get(name)
    gaps = _subsection(section.text, "Source Gaps")
    for line in gaps.splitlines():
        if keyword and keyword in line.lower() and line.startswith("- "):
            return line[2:].strip()
    return ""


def _foundation_surface(section, path: str) -> str:
    """Bible text named by a foundation provenance row's own source_field_path."""
    match = re.fullmatch(r"markdown\.section\[\d+\](?:\.(.+))?", path)
    if not match:
        raise ValueError(f"{section.rel_path}: unmapped provenance path {path!r}")
    name = match.group(1)
    if name is None:
        parts = [section.text.strip()]
    elif name in PROFILE_SURFACES:
        parts = [section.text.split("\n### ", 1)[0].strip()]
    elif name in FOUNDATION_SURFACE_HEADINGS:
        parts = [_subsection(section.text, heading) or _gap_bullet(section, name)
                 for heading in FOUNDATION_SURFACE_HEADINGS[name]]
    else:
        raise ValueError(f"{section.rel_path}: unmapped foundation surface {name!r}")
    if not all(parts) or not all(part in section.text for part in parts):
        raise ValueError(f"{section.rel_path}: empty or missing foundation surface {name!r}")
    return "\n\n".join(parts)


def _method_surface(section, desc: str, path: str) -> str:
    """Bible text for a method provenance row: its Granted Path line for AP/Path fields, else its description."""
    if path.startswith(METHOD_PATH_SURFACES):
        grant = next((line.strip() for line in section.text.splitlines() if line.startswith("**Granted Path")), "")
        if grant:
            return grant
    return desc


def _walk_provenance(node, surface, file_sha256: str) -> None:
    """Point every provenance row at the Bible text its own source_field_path names."""
    if isinstance(node, dict):
        if "exact_excerpt" in node:
            path = node.get("source_field_path")
            if not isinstance(path, str):
                raise ValueError("provenance row has exact_excerpt without source_field_path")
            node["exact_excerpt"] = surface(path)
        if isinstance(node.get("source_artifact_sha256"), str):
            node["source_artifact_sha256"] = file_sha256
        for value in node.values():
            _walk_provenance(value, surface, file_sha256)
    elif isinstance(node, list):
        for item in node:
            _walk_provenance(item, surface, file_sha256)


def _bible_source(section) -> dict:
    return {
        "bible_path": section.rel_path,
        "file_sha256": section.file_sha256,
        "line_end": section.line_end,
        "line_start": section.line_start,
        "section_sha256": section.section_sha256,
    }


def rebuild(app: Path) -> list[str]:
    missing: list[str] = []
    authority = app / "non_aspect_authority/authority"

    # --- Methods ---
    doc = json.loads((authority / METHODS_FILE).read_bytes())
    kept = []
    method_sections = {}
    for method in doc["methods"]:
        heading = f"{method['method_id']} — {method['name']}"
        try:
            section = bible_section(METHODS_BOOK, heading)
        except BibleHeadingError:
            missing.append(f"NO-BIBLE method {method['method_id']} {method['name']}")
            continue
        method_sections[method["method_id"]] = section
        desc = _method_desc(section)
        method["source_text"]["description"] = desc
        readable = method.get("owner_readable") or {}
        readable["full_description"] = desc
        readable["short_description"] = desc.split(". ")[0] + "." if ". " in desc else desc
        method["owner_readable"] = readable
        method["provenance"] = _bible_source(section)
        _walk_provenance(method, lambda path: _method_surface(section, desc, path), section.file_sha256)
        kept.append(method)
    doc["methods"] = kept
    doc["status"] = "BIBLE_METHOD_AUTHORITY_READY"
    doc["authority_notes"] = [
        "All 102 Methods are typed records keyed to pinned Bible Book 4 sections; prose fields hold Bible text.",
        "Primary Method remains the sole future AP-routing authority; compatibility never grants AP.",
    ]
    _dump(authority / METHODS_FILE, doc)

    # --- Foundations (trait reference + runtime share the typed record) ---
    def fix_foundation(record, section, lead):
        source = record.get("source") or {}
        source["authority"] = f"Bible {section.rel_path}"
        source["authority_sha256"] = section.file_sha256
        source["section_sha256"] = section.section_sha256
        record["source"] = source
        if "summary" in record:
            record["summary"] = lead
        _walk_provenance(record, lambda path: _foundation_surface(section, path), section.file_sha256)
        return record

    trait_doc = json.loads((authority / TRAIT_FILE).read_bytes())
    kept_t = []
    foundation_sections = {}
    for record in trait_doc["foundations"]:
        heading = f"{record['catalog_number']}. {record['display_name']}"
        try:
            section = bible_section(FOUNDATIONS_BOOK, heading)
        except BibleHeadingError:
            missing.append(f"NO-BIBLE foundation {record['foundation_id']} {record['display_name']}")
            continue
        foundation_sections[record["foundation_id"]] = section
        kept_t.append(fix_foundation(record, section, _foundation_lead(section)))
    trait_doc["foundations"] = kept_t
    trait_doc["status"] = "BIBLE_FOUNDATION_AUTHORITY_READY"
    trait_doc["source_authority_sha256"] = next(iter(foundation_sections.values())).file_sha256
    _dump(authority / TRAIT_FILE, trait_doc)

    runtime = json.loads((authority / RUNTIME_FILE).read_bytes())
    kept_r = []
    for record in runtime["orthodox"]:
        section = foundation_sections.get(record["foundation_id"])
        if section is None:
            continue
        lead = _foundation_lead(section)
        traits = record.get("compatibility_traits")
        if isinstance(traits, dict):
            fix_foundation(traits, section, lead)
        # semantics_surfaces are the typed runtime surfaces parsed by
        # foundation_mechanics/foundation_features; they stay until those
        # parsers read the Bible format (Bible thread). Pointer/summary and
        # embedded trait copy move to Bible here.
        kept_r.append(fix_foundation(record, section, lead))
    theoretical = []
    for record in runtime.get("theoretical_chakra", []):
        try:
            bible_section(FOUNDATIONS_BOOK, f"{record['catalog_number']}. {record['display_name']}")
            theoretical.append(record)
        except BibleHeadingError:
            missing.append(f"NO-BIBLE theoretical foundation {record['foundation_id']} {record['display_name']}")
    runtime["orthodox"] = kept_r
    runtime["theoretical_chakra"] = theoretical
    runtime["theoretical_chakra_count"] = len(theoretical)
    runtime["status"] = "BIBLE_FOUNDATION_RUNTIME_READY"
    _dump(authority / RUNTIME_FILE, runtime)

    # --- Exact-named overrides: evidence pointers move to the Bible method ---
    overrides = json.loads((authority / OVERRIDES_FILE).read_bytes())
    for row in overrides["overrides"]:
        section = method_sections.get(row["method_id"])
        if section is None:
            missing.append(f"NO-BIBLE override {row['override_id']} ({row['method_id']})")
            continue
        evidence = row.get("evidence") or {}
        evidence["direct_quote"] = _method_desc(section)
        evidence["source_field"] = f"{section.rel_path}#{section.line_start}"
        evidence["source_parent_sha256"] = section.file_sha256
        row["evidence"] = evidence
    overrides["status"] = "BIBLE_OVERRIDE_AUTHORITY_READY"
    _dump(authority / OVERRIDES_FILE, overrides)

    # --- GM screen catalog: the 30 Bible foundation sections, verbatim ---
    parts = [
        "# Tianxia Foundations — Unified Transparent GM Screen Catalog v0.4C",
        "",
        f"Bible source: `authority/bible/{FOUNDATIONS_BOOK}` (pinned). "
        "The sections below are the Bible foundation entries verbatim; "
        "entries with no Bible heading are omitted (NO-BIBLE, Bible thread).",
        "",
    ]
    for record in kept_r:
        parts.append(foundation_sections[record["foundation_id"]].text.rstrip())
        parts.append("")
    path = authority / GM_FILE
    payload = ("\n".join(parts)).encode("utf-8")
    if not path.exists() or path.read_bytes() != payload:
        path.write_bytes(payload)
        print(path.relative_to(APP))

    # --- Authority identity hashes/counts ---
    identity_path = authority / "NS1R_AUTHORITY_IDENTITIES.json"
    identity = json.loads(identity_path.read_bytes())
    from hashlib import sha256

    for name in (METHODS_FILE, TRAIT_FILE, RUNTIME_FILE, OVERRIDES_FILE, GM_FILE):
        raw = (authority / name).read_bytes()
        identity["files"][name] = {"sha256": sha256(raw).hexdigest(), "size": len(raw)}
    identity["counts"]["theoretical_chakra_foundations"] = len(theoretical)
    _dump(identity_path, identity)
    return missing


def main() -> None:
    for line in rebuild(APP):
        print(line)


if __name__ == "__main__":
    main()
