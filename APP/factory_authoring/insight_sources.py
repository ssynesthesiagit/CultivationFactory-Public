"""Printed Cultivation Insight identities shared by typing and combat admission.

These helpers do not acquire Insights or interpret their mechanical benefits.
The CAT3 catalogue is compiled from the pinned Bible, so each row's
``source_provenance`` is its Bible citation and binds the printed text.
Combat checks those rows against the same catalogue before granting reviewed
effects.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


INSIGHT_KIND = "cultivation_insight"
CATALOG_PATH = "catalog_authority/cat3/generated/catalog_authority.v1.json"
SOURCE_PATH = CATALOG_PATH
_CURRENT_CACHE: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}


def _text_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _insight_source_rows(catalog: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in catalog.get("insights") or []:
        if not isinstance(row, dict):
            raise ValueError("Cultivation Insight catalogue entry is not a record")
        raw = row.get("raw_source_record") or {}
        if not isinstance(raw, dict):
            raise ValueError("Cultivation Insight catalogue lacks a source record")
        key = row.get("canonical_insight_id") or row.get("record_id")
        text = raw.get("full_rules_text")
        provenance = row.get("source_provenance") or {}
        if not isinstance(key, str) or not key.startswith("insight.") or key in seen:
            raise ValueError("Cultivation Insight source has an invalid or duplicate canonical ID")
        if not isinstance(text, str) or not isinstance(provenance, dict) \
                or not all(provenance.get(field) for field in ("source_file", "source_file_sha256", "source_record_sha256")):
            raise ValueError(f"Cultivation Insight lacks selected printed source authority: {key}")
        seen.add(key)
        result.append({
            "id": key, "name": row.get("display_name") or raw.get("name") or key,
            "kind": INSIGHT_KIND, "text": text,
            "aspect_id": row.get("owning_canonical_aspect_id"),
            "insight_selectable": row.get("selectable") is True and raw.get("selectable") is True,
            "source": {
                "path": provenance["source_file"], "line": provenance.get("source_line"),
                "file_sha256": provenance["source_file_sha256"],
                "record_id": key,
                "record_sha256": provenance["source_record_sha256"],
                "anchor": provenance.get("source_anchor") or f"record:{key}",
                "text_sha256": _text_sha(text),
            },
        })
    return result


def catalog_insight_sources(catalog: dict[str, Any]) -> list[dict[str, Any]]:
    """Expose every canonical printed entry, including nonselectable history."""
    return _insight_source_rows(catalog)


def current_insight_sources(app: Path) -> dict[str, dict[str, Any]]:
    """Return current source rows for admission; callers must not mutate them.

    Reads the generated CAT3 catalogue (compiled from the pinned Bible) and
    parses it only after a content change, detected by file hash rather than
    timestamp.
    """
    path = app / CATALOG_PATH
    source_bytes = path.read_bytes()
    source_sha = hashlib.sha256(source_bytes).hexdigest()
    stamp = (str(path.resolve()), source_sha)
    if stamp in _CURRENT_CACHE:
        return _CURRENT_CACHE[stamp]
    catalog = json.loads(source_bytes)
    if not isinstance(catalog, dict) or not isinstance(catalog.get("insights"), list):
        raise ValueError("Cultivation Insight catalogue has an invalid shape")
    result = {row["id"]: row for row in _insight_source_rows(catalog)}
    if len(_CURRENT_CACHE) >= 4:
        _CURRENT_CACHE.clear()
    _CURRENT_CACHE[stamp] = result
    return result
