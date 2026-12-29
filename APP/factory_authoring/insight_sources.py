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
from functools import lru_cache
from pathlib import Path
from typing import Any


INSIGHT_KIND = "cultivation_insight"
ORIGIN_KIND = "origin_insight"
TREASURE_KIND = "treasure"
MANUAL_KINDS = (INSIGHT_KIND, ORIGIN_KIND, TREASURE_KIND)  # typed only by a review, never guessed from their prose
ORIGIN_PREFIX = "tianxia.origin_insight."
CATALOG_PATH = "catalog_authority/cat3/generated/catalog_authority.v1.json"


def _text_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def insight_body(text: str) -> str:
    return text.partition("\n")[2].strip()


def _insight_source_rows(catalog: dict[str, Any], printed) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in catalog.get("insights") or []:
        if not isinstance(row, dict):
            raise ValueError("Cultivation Insight catalogue entry is not a record")
        raw = row.get("raw_source_record") or {}
        if not isinstance(raw, dict):
            raise ValueError("Cultivation Insight catalogue lacks a source record")
        key = row.get("canonical_insight_id") or row.get("record_id")
        text = printed(row)
        provenance = row.get("source_provenance") or {}
        if not isinstance(key, str) or not key.startswith("insight.") or key in seen:
            raise ValueError("Cultivation Insight source has an invalid or duplicate canonical ID")
        if not isinstance(text, str) or not isinstance(provenance, dict) \
                or not provenance.get("source_file"):
            raise ValueError(f"Cultivation Insight lacks selected printed source authority: {key}")
        seen.add(key)
        result.append({
            "id": key, "name": row.get("display_name") or raw.get("name") or key,
            "kind": INSIGHT_KIND, "text": text,
            "aspect_id": row.get("owning_canonical_aspect_id"),
            "insight_selectable": row.get("selectable") is True and raw.get("selectable") is True,
            "source": {
                "path": provenance["source_file"], "line": provenance.get("source_line"),
                "record_id": key,
                "anchor": provenance.get("source_anchor") or f"record:{key}",
                "text_sha256": _text_sha(text),
            },
        })
    return result


def catalog_insight_sources(catalog: dict[str, Any], source_line) -> list[dict[str, Any]]:
    """Expose every canonical printed entry, including nonselectable history."""
    from non_aspect_authority.subpath_excerpts import bible_section_at_line

    def printed(row):
        source = row["source_provenance"]
        source["source_line"] = source_line(source)
        return bible_section_at_line(source["source_path"].removeprefix("authority/bible/"), source["source_line"]).text

    return _insight_source_rows(catalog, printed)


@lru_cache(maxsize=None)
def current_insight_sources(app: Path) -> dict[str, dict[str, Any]]:
    """Current source rows for admission, from the generated catalogue; callers must not mutate them."""
    catalog = json.loads((app / CATALOG_PATH).read_bytes())
    if not isinstance(catalog, dict) or not isinstance(catalog.get("insights"), list):
        raise ValueError("Cultivation Insight catalogue has an invalid shape")
    from rule_files import rule_json
    rules = rule_json(app / "authority/typed_mechanics/rules_text.json")
    return {row["id"]: row for row in _insight_source_rows(catalog, lambda r: insight_body(rules[r["record_id"]]))}
