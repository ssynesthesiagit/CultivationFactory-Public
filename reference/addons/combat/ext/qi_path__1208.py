"""Shared reviewed affliction categories: affliction_category reads combat/rules/affliction_sources.json for any source.

Engine part only (STRIPALL 2026-12-07): the printed category ("poison", "disease", "physical_impairment") of the ability
behind an effect, from the reviewed table, for any repeating-save consumer. The old Qi Cultivation Path add-on is kept
read-only in reference/addons/combat/ext/qi_path.py.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any


@lru_cache(maxsize=1)
def _affliction_sources() -> dict[str, dict[str, Any]]:
    """Meridian Regulation's printed category per source ability (combat/rules/affliction_sources.json).

    The printed rule chooses "one poison, disease, or directly caused physical impairment affecting the target", and the
    category belongs to the ABILITY, not to the penalty it happens to leave: a dream, an illusion or a sound is not one
    of the printed three however it is worded. So the category is reviewed data, one row per printed ability with the
    printed sentence that establishes it, and an ability the file does not place is one the table cannot place in the
    printed three -- which is the GM's, exactly as the printed limit says. Nothing here reads a penalty to decide.

    Only "sources" is returned, so this is the placement alone; the file's "left_to_the_gm" list is the review's record
    of the abilities it read and left out (with the reason), which no runtime path needs -- tests/test_auto2_paths_b.py
    holds both halves to the ability to leave a repeating effect.
    """
    import json
    from pathlib import Path

    data = json.loads((Path(__file__).resolve().parents[1] / "rules" / "affliction_sources.json").read_text(encoding="utf-8"))
    sources = data.get("sources") or {}
    return {key: row for key, row in sources.items() if isinstance(row, dict) and str(row.get("category") or "")}


def _typed_of(engine: Any, source_definition_id: Any) -> dict[str, Any]:
    """The typed row of the action that produced an effect, or {} when the source is not a compiled action."""
    source = str(source_definition_id or "")
    action = engine.action_catalog.get(source)
    if action is None:
        # Native zone/variant receipts retain a suffix on their actual source
        # action. Resolve only an explicit catalog prefix, longest first.
        key = max((key for key in engine.action_catalog if source.startswith(key + ":")
                   or source.startswith(key + "#")), key=len, default="")
        action = engine.action_catalog.get(key)
    return ((getattr(action, "parameters", None) or {}).get("typed") or {})


def _printed_key(engine: Any, source_definition_id: Any) -> str:
    """The printed id an effect is looked up by: the ability's own mechanic id when it is a compiled action, else the
    source definition itself. One key for the printed record and for the printed category, so the two can never disagree
    about which ability did this."""
    typed = _typed_of(engine, source_definition_id)
    return str(typed.get("option_of") or typed.get("source") or source_definition_id or "")


def _affliction_category(engine: Any, source_definition_id: Any) -> str:
    """Which of the printed three ("poison", "disease", "physical_impairment") this effect's ability is, or "" when the
    reviewed table does not place it. Read from combat/rules/affliction_sources.json, never from the penalty."""
    return str((_affliction_sources().get(_printed_key(engine, source_definition_id)) or {}).get("category") or "")


def affliction_category(engine: Any, source_definition_id: Any) -> str:
    """Shared printed source category for repeating-save consumers, or empty when unreviewed."""
    return _affliction_category(engine, source_definition_id)
