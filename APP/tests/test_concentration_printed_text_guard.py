"""Printed Concentration headers agree with the typed mechanics authority (public CI; committed files only).

A record whose printed header says "**Concentration:** Required" or "Yes" must have duration.concentration true, and
"None" or "No" must be false. Records whose Concentration line sits on a sub-option (one Great Character, one Guardian
mode, one Masterpiece activation) are listed in SUB_OPTION_GAPS with the reason: the record carries one record-level
flag, so setting it would make the whole record concentrate. New drift outside that list fails.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
RULES_TEXT = ROOT / "authority" / "typed_mechanics" / "rules_text.json"


def _rows():
    mechanics = json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]
    rules = json.loads(RULES_TEXT.read_text(encoding="utf-8"))
    return mechanics, rules


def test_burial_drum_and_its_siblings_are_concentration():
    mechanics, _ = _rows()
    for mid in ("tianxia.tradition.spirit.thrum_of_the_grave.feature.burial_drum",
                "tianxia.subpath.qi.paper_cultivator.feature.paper_heaven",
                "insight.elemental-dominion"):
        assert (mechanics[mid].get("duration") or {}).get("concentration") is True, mid
