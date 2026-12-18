"""Catalog release check for the reviewed Background -> CAT2 route foreign keys.

Run from APP: python -m tools.validate_background_route_links
The source files are evidence, not an alternative name/prose-based route resolver.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from non_aspect_authority.background_route_links import (
    BACKGROUND_ROUTE_IDS, ROUTE_TARGETS, SOURCE_SHA256, validated_route_records,
)


def validate_source_evidence(root: Path) -> dict[str, int]:
    """Check the reviewed source release before accepting its authored links."""
    for name, expected in SOURCE_SHA256.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Background route source changed; review its ID links: {name}")
    backgrounds = {
        row["background_id"]: row
        for row in json.loads((root / "non_aspect_authority/authority/Background_Core_Authority_v1.json").read_text())["backgrounds"]
    }
    routes = json.loads((root / "catalog_authority/cat1/data/background_origin_talent_routes.v1.json").read_text())["records"]
    validated_route_records(backgrounds, routes)
    aspects = {
        row["canonical_aspect_id"]
        for row in json.loads((root / "catalog_authority/cat1/data/canonical_aspects.v1.json").read_text())["records"]
    }
    if any(aspect_id not in aspects for aspect_id, _ in ROUTE_TARGETS.values()):
        raise ValueError("A Background route target is not a canonical Aspect ID.")
    # Route evidence is the typed BACKGROUND_ROUTE_IDS coverage above; the stored prose
    # bullets that used to mirror it are gone (OLDDATAALL5).
    return {"backgrounds": len(backgrounds), "routes": len(routes),
            "choices": sum(map(len, BACKGROUND_ROUTE_IDS.values())),
            "explicit_missing_aspect_targets": sum(row.get("canonical_aspect_id") is None for row in routes)}


if __name__ == "__main__":
    print(json.dumps({"result": "PASS", **validate_source_evidence(Path(__file__).resolve().parents[1])}, sort_keys=True))
