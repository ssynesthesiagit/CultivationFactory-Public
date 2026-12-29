"""Owner-authored subpaths shared by the builder and typed-authority builder.

The sealed P2B index stays intact. Optional ``authority/owner_subpaths.d/*.json``
files supply additional complete progressions (typed identity, access and
progression); their rules text is read from the pinned Bible through
``subpath_excerpts.resolve_bible``, never stored in the document.
Additions never change the sealed authority's commitment.
Records and their source commitments travel in the ordinary locked snapshots.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path

from app.core import FoundryError

from path_keys import PATHS

TIERS = tuple(sorted({cl for path in PATHS.values() for cl in path["subpath_levels"]}))


def load_owner_subpaths(app: Path, existing_ids=()) -> tuple[list[dict], dict[str, str]]:
    """Validated additions plus relative-file SHA256s; reject collisions, never overwrite.

    Each document has schema ``Tianxia.OwnerSubpaths.v1``, an independent
    ``tianxia.owner.subpaths.*`` pack ID/version, and ``entries`` in P2B
    shape. Feature rules text comes from the pinned Bible passage for the
    feature ID (``resolve_bible``); a feature with no Bible passage is
    invalid. Source hashes are derived from the Bible file and text, never
    accepted from input placeholders.
    """
    rows, commitments, seen = [], {}, set(existing_ids)
    feature_ids = set()
    for path in sorted((app / "non_aspect_authority/authority/owner_subpaths.d").glob("*.json")):
        raw = path.read_bytes()
        document = json.loads(raw)
        if (document.get("schema") != "Tianxia.OwnerSubpaths.v1"
                or not isinstance(document.get("entries"), list)
                or not str(document.get("pack_id", "")).startswith("tianxia.owner.subpaths.")
                or not isinstance(document.get("pack_version"), str) or not document["pack_version"]):
            raise FoundryError("OWNER_SUBPATH_DOCUMENT_INVALID", "An owner-authored Subpath document is incomplete.", status_code=500)
        relative = path.relative_to(app).as_posix()
        digest = hashlib.sha256(raw).hexdigest()
        commitments[relative] = digest
        for original in document["entries"]:
            row = deepcopy(original)
            rid, parent = row.get("canonical_id"), row.get("owning_path_id")
            features = row.get("feature_progression") or []
            if (not isinstance(rid, str) or not rid.startswith("tianxia.subpath.") or rid in seen
                    or parent not in PATHS or not PATHS[parent]["subpath_levels"] or not row.get("display_name")
                    or type(row.get("catalog_order")) is not int
                    or tuple(f.get("granted_at_cl") for f in features) != PATHS[parent]["subpath_levels"]
                    or (row.get("prerequisites") or {}).get("minimum_cl") != PATHS[parent]["subpath_levels"][0]
                    or not isinstance(row.get("access"), dict)):
                raise FoundryError("OWNER_SUBPATH_RECORD_INVALID", "An owner-authored Subpath has invalid identity, ownership or progression.", details={"record_id": rid}, status_code=500)
            seen.add(rid)
            from non_aspect_authority.subpath_excerpts import resolve_bible

            for feature in features:
                fid = feature.get("canonical_id")
                if (not isinstance(fid, str) or not fid.startswith(rid + ".feature.") or fid in feature_ids
                        or not feature.get("display_name")):
                    raise FoundryError("OWNER_SUBPATH_FEATURE_INVALID", "An owner-authored Subpath feature has no unique identity or rules text.", status_code=500)
                resolved = resolve_bible(fid, "")
                if resolved is None or not resolved[0].strip():
                    raise FoundryError("OWNER_SUBPATH_FEATURE_INVALID", "An owner-authored Subpath feature has no pinned Bible rules text.", details={"record_id": fid}, status_code=500)
                text, provenance = resolved
                feature_ids.add(fid)
                # In-memory only: the document stores no prose copy.
                feature["source_markdown"] = text
                feature["source"] = {
                    "source_kind": "bible_section",
                    "feature_id": fid,
                    "path": provenance["path"],
                    "line_start": provenance["line"], "line_end": provenance["end_line"],
                    "source_file_sha256": provenance["file_sha256"],
                    "section_sha256": provenance["text_sha256"],
                }
            rows.append(row)
    return rows, commitments


def published_owner_section(app: Path, source) -> str:
    """Projector/constructed-arts reader for an authenticated owner feature.

    Only validated documents in the registered owner Subpath directory qualify,
    and their text is the pinned Bible passage the loader resolved. Verify
    feature, Bible path, line bounds and section hash against that passage.
    No source locator can redirect this reader to an arbitrary runtime file.
    """
    if source.get("source_kind") != "bible_section":
        return ""
    rows, _ = load_owner_subpaths(app)
    for row in rows:
        for feature in row["feature_progression"]:
            expected = feature["source"]
            if all(source.get(key) == value for key, value in expected.items()):
                return feature["source_markdown"]
    return ""


def owner_feature_sources(app: Path) -> list[dict]:
    """Typed builder sources for owner-authored progressions."""
    rows, _ = load_owner_subpaths(app)
    return [{"id": f["canonical_id"], "name": f["display_name"], "kind": "subpath_feature",
             "text": f["source_markdown"], "aspect_id": None, "subpath_id": row["canonical_id"],
             "source": {**f["source"], "line": f["source"]["line_start"],
                        "file_sha256": f["source"]["source_file_sha256"],
                        "text_sha256": f["source"]["section_sha256"]}}
            for row in rows for f in row["feature_progression"]]
