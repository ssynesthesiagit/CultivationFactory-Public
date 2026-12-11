"""FORMULAMULT1: a printed multiplied amount is typed in the one formula the engine reads.

The Foundation surge rows and Heaven-Spiting Recovery used to carry ad-hoc
``pb_multiplier`` / ``perfected`` / ``double_formula`` flags next to no formula, so the
printed "`2 × PB`" amount was never applied. Each row now states its printed amount in
``formula``, the vocabulary ``combat.typed_amounts.formula_value`` resolves; the Perfected
variants are separate mechanics that exist only at the Perfected stage, so they carry
their own printed "Cultivation Level + key" amount instead of a boolean flag.

The mechanic rows are read at runtime from the generated typed authority the engine
itself reads (combat.factory_compiler.TYPED_AUTHORITY); the per-file reviewed slices
under authority/typed_mechanics/reviewed_final.d do not ship to public CI. Each row
states its printed amount as a formula, and when the pinned Bible is present that
amount is also checked against the Bible text at runtime.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from combat.factory_compiler import TYPED_AUTHORITY
from combat.typed_amounts import formula_value, text_formula

APP = Path(__file__).resolve().parents[1]
BIBLE = APP / "authority" / "bible"

# The handbook's Perfected stage for Core Tempering and Golden Core forms
# (01_cultivators_handbook/04_body_refining.md, 05_qi_cultivation.md).
PERFECTED_CL = 17
KEY_MOD = 4

# One row per shape: a doubled surge, a plain-PB row, a Perfected row and the
# talent whose temporary HP is 2 x PB. The fourth element is the printed amount
# stated as a formula in the same vocabulary formula_value resolves.
ROWS = [
    ("foundation.heaven_tyrant_body_v0_2D.tyrant_blood_surge",
     "04_methods_and_foundations/02_foundations_rules_and_catalog.md", "**Tyrant Blood Surge:**", "2*pb+key"),
    ("foundation.golden_mandate_seal_v0_2B.golden_seal_bearing",
     "04_methods_and_foundations/02_foundations_rules_and_catalog.md", "**Golden Seal Bearing:**", "pb+key"),
    ("foundation.heaven_tyrant_body_v0_2D.perfected_heaven_tyrant_blood_declaration",
     "04_methods_and_foundations/02_foundations_rules_and_catalog.md", "**Perfected: Heaven Tyrant Blood Declaration:**", "cl+key"),
    ("TAL_DAEMONIC_CULTIVATION_HEAVEN_SPITING_RECOVERY",
     "02_aspects_of_the_dao/14_daemonic_cultivation.md", "### Heaven-Spiting Recovery", "2*pb"),
]

# The flags the amount resolver never read; a row must state its amount in formula instead.
AD_HOC_FLAGS = {"pb_multiplier", "perfected", "double_formula"}

_TEMP_HP = re.compile(r"temporary Hit Points equal to\s+(.+?)\.(?:\s|$)", re.I)
_GAIN_TEMP_HP = re.compile(r"gain\s+(.+?)\s+Temp HP\b", re.I)


def _pb(cl: int) -> int:
    """Proficiency Bonus by Cultivation Level, as combat/path_numbers.py reads it."""
    return 2 + max(0, cl - 1) // 4


_MECHANICS = None


def _mechanic(mechanic_id: str) -> dict:
    global _MECHANICS
    if _MECHANICS is None:
        _MECHANICS = json.loads(Path(TYPED_AUTHORITY).read_text(encoding="utf-8"))["mechanics"]
    record = _MECHANICS.get(mechanic_id)
    if record is None:
        raise AssertionError(f"{mechanic_id} is not in the generated typed authority")
    return record


def _effects(rows):
    for row in rows or []:
        if isinstance(row, dict):
            yield row
            for field in ("effects", "on_hit", "on_miss", "on_fail", "on_success"):
                yield from _effects(row.get(field))


def _amount_effect(mechanic_id: str) -> dict:
    for effect in _effects(_mechanic(mechanic_id).get("effects")):
        if effect.get("type") in {"temp_hp", "foundation_combat_state"} and effect.get("formula") not in (None, "none"):
            return effect
    raise AssertionError(f"{mechanic_id} states no amount formula")


def _bible_amount(relative_path: str, marker: str, numbers: dict[str, int]) -> int:
    lines = (BIBLE / relative_path).read_text(encoding="utf-8").splitlines()
    start = next(index for index, row in enumerate(lines) if marker in row)
    for row in lines[start:start + 8]:
        match = _TEMP_HP.search(row) or _GAIN_TEMP_HP.search(row)
        if match:
            phrase = match.group(1).replace("*", "").replace("`", "")
            value, _rest = text_formula(re.sub(r"\btimes\b", "×", phrase), numbers)
            assert value is not None, f"the Bible phrase {phrase!r} states no amount"
            return value
    raise AssertionError(f"no printed amount near {marker!r}")


@pytest.mark.parametrize("cl", [5, PERFECTED_CL])
@pytest.mark.parametrize("mechanic_id,bible_path,marker,printed", ROWS)
def test_printed_multiplied_amount_resolves(mechanic_id, bible_path, marker, printed, cl):
    numbers = {"cl": cl, "pb": _pb(cl), "key_mod": KEY_MOD}
    applied, _notice = formula_value(_amount_effect(mechanic_id)["formula"], numbers)
    expected, _notice = formula_value(printed, numbers)
    assert applied == expected
    if (BIBLE / "PIN.txt").is_file() and (BIBLE / bible_path).is_file():
        assert applied == _bible_amount(bible_path, marker, numbers)


@pytest.mark.parametrize("mechanic_id", [row[0] for row in ROWS])
def test_no_ad_hoc_amount_flags(mechanic_id):
    for effect in _effects(_mechanic(mechanic_id).get("effects")):
        assert not (AD_HOC_FLAGS & set(effect)), effect
