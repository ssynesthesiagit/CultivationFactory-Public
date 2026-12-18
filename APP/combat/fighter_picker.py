"""What the table's fighter picker shows on a character card.

Used by CombatService.factory_characters (combat/gate5_service.py), which adds these read-only fields to each row of
GET /api/combat/factory-characters; static/tabletop/fighter-picker.js reads them.  Nothing here changes a fight.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from character_sheet.path_display import path_display

TYPED_AUTHORITY = Path(__file__).resolve().parents[1] / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"


@lru_cache(maxsize=1)
def _aspect_names() -> dict[str, str]:
    try:
        return dict(json.loads(TYPED_AUTHORITY.read_bytes()).get("aspect_names") or {})
    except (OSError, ValueError):
        return {}


def aspect_name(aspect_id: str) -> str:
    """'tianxia.aspect.fire' -> 'Fire' (the rules' own name when it has one)."""
    return _aspect_names().get(aspect_id) or str(aspect_id).rsplit(".", 1)[-1].replace("_", " ").title()


def card_fields(sheet: dict[str, Any]) -> dict[str, Any]:
    """Path, Subpath and Aspect names from an owner sheet, in its selection order."""
    block = sheet.get("path_and_subpath") or {}
    paths = [row.get("display_name") or row.get("name") for row in block.get("paths") or []
             if isinstance(row, dict) and (row.get("display_name") or row.get("name"))]
    # Older single-Path sheets predate the selection list.
    if not paths:
        primary = block.get("path") or {}
        name = ((primary.get("display_name") or primary.get("name")) if isinstance(primary, dict) else None) or (sheet.get("identity") or {}).get("path")
        paths = [name] if name else []
    subpath = block.get("subpath") or {}
    aspects = (sheet.get("aspects_and_talents") or {}).get("aspect_record_ids") or []
    return {**path_display(sheet), "paths": paths, "path": paths[0] if paths else None,
            "subpath": (subpath.get("name") if isinstance(subpath, dict) else None) or None,
            "aspects": [aspect_name(aspect) for aspect in aspects]}


def edited_at(*paths: Path) -> str | None:
    """The latest change to any of these files (the installed package, the table's overlay) as a UTC ISO string."""
    times = [path.stat().st_mtime for path in paths if path.is_file()]
    if not times:
        return None
    return datetime.fromtimestamp(max(times), timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
