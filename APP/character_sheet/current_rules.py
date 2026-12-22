"""View-time current-rules overlay shared by Factory and combat sheets."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from typing import Any


APP = Path(__file__).resolve().parents[1]
RULES_TEXT_SECTIONS = ("talents", "background_talent", "aspect_automatic_components", "aspects", "background_origin", "insights")


def overlay_constructed_art_display(
    snapshot: dict[str, Any], *, locked_displays: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Update display copies, never the projection or installed sheet bytes."""
    from character_creation.constructed_arts.forged_technique import FORGED_TECHNIQUE_SCHEMA
    from character_creation.constructed_arts.records import render_constructed_art_display

    displays = dict(locked_displays or {})
    result = snapshot
    for section, kind in (("forged_techniques", "forged_technique"), ("immortal_arts", "immortal_art")):
        rows = snapshot.get(section)
        if not isinstance(rows, list):
            continue
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            record_id = row.get("record_id") or row.get("technique_id") or row.get("art_id")
            if not isinstance(record_id, str) or not record_id.startswith("tianxia.constructed."):
                continue
            display = displays.get(record_id)
            if display is None:
                # A creation projection omits the design policy. Without its
                # locked record, don't redraw it as if it were a legacy design.
                if kind == "forged_technique" and row.get("schema") != FORGED_TECHNIQUE_SCHEMA:
                    continue
                display = render_constructed_art_display(row, projected_kind=kind)["display_projection"]
                displays[record_id] = display
            if result is snapshot:
                result = deepcopy(snapshot)
            result[section][index]["record_text"] = display["full_description"]
    if displays:
        for section, rows in (snapshot.get("selected_record_sections") or {}).items():
            if not isinstance(rows, list):
                continue
            for index, row in enumerate(rows):
                display = displays.get(row.get("record_id")) if isinstance(row, dict) else None
                if display is None:
                    continue
                if result is snapshot:
                    result = deepcopy(snapshot)
                result["selected_record_sections"][section][index].update(
                    one_line_description=display["short_description"],
                    full_description=display["full_description"],
                )
    return result


def _authority(path: str) -> Any:
    return json.loads((APP / path).read_text(encoding="utf-8"))


def _printed_section(record_id: str, name: str) -> str | None:
    """The printed section of a record that the card presenter holds no text for."""
    from canonical_catalog.service import CanonicalCatalogAuthorityService
    from combat.origin_acquisition import ORIGIN_RECORDS
    from non_aspect_authority.subpath_excerpts import bible_opening_at_line, bible_section_at_line, resolve_bible

    if record_id.startswith("tianxia.aspect."):
        aspect = CanonicalCatalogAuthorityService(APP)._load()["aspect_by_id"].get(record_id)
        return aspect and bible_opening_at_line(
            aspect["source_provenance"]["source_path"].removeprefix("authority/bible/"),
            aspect["source_provenance"]["source_line"])
    # Backgrounds and origin Insights: the authority files the installed catalog is built from. The table's sheet
    # has no catalog database.
    if record_id.startswith("tianxia.background."):
        for row in _authority("non_aspect_authority/authority/Background_Core_Authority_v1.json")["backgrounds"]:
            if row["background_id"] == record_id:
                source = row["source"]
                return bible_section_at_line(source["path"].removeprefix("authority/bible/"),
                                             int(source["anchor"].removeprefix("line:"))).text
        return None
    if record_id.startswith("tianxia.origin_insight."):
        return (_authority(ORIGIN_RECORDS).get(record_id) or {}).get("text")
    resolved = resolve_bible(record_id, name)
    return resolved[0] if resolved else None


def current_rules_text(record_id: str, name: str) -> str | None:
    """Today's printed text of a record, by its id; None when the game no longer has the record."""
    from factory_authoring.player_rules import plain_card_text
    from factory_authoring.record_display import record_display

    display = record_display(record_id)
    if not display:
        printed = _printed_section(record_id, name)
        display = record_display("", fallback=printed) if printed else None
    return plain_card_text(display["text"]) if display else None


def overlay_owner_current_rules(snapshot: Any) -> Any:
    """Give every rules row today's printed text. Display copies only: ids, hashes and sealed artifacts stay."""
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("selected_record_sections"), dict):
        return snapshot
    from character_sheet.build_provenance import present_build_provenance
    from factory_authoring.record_display import OLDER_VERSION_LINE

    result = deepcopy(snapshot)
    for kind in RULES_TEXT_SECTIONS:
        for row in result["selected_record_sections"].get(kind) or []:
            text = current_rules_text(str(row.get("record_id") or ""), str(row.get("display_name") or ""))
            text = text or OLDER_VERSION_LINE
            summary = next((line for line in text.split("\n") if line.strip() and line[0] not in "#|"), "")
            row.update(full_description=text, one_line_description=summary, full_description_source="printed_rules")
    return present_build_provenance(result)
