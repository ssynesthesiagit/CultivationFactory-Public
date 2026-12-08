"""CONDAPPLY1F3: the Poison Pill formulas as the Bible prints them.

Bible (02_aspects_of_the_dao/02_alchemy.md, Poison Pill): every formula deals ``6d8`` at CL 5-9 and
scales to ``8d8`` at CL 10 and ``10d8`` at CL 15. Nerve "cannot take Reactions or Bonus Actions (Speed
halved) for 1 minute" and prints no repeat save.

The regressions read the generated authority, so they fail when the CL 5-9 band is missing (the reader
then falls back to the CL 10 band and rolls 8d8) or when Nerve's Speed halving is again a ``slowed``
condition that nothing reads.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from factory_authoring.typed_mechanics import dice_for_cl

ROOT = Path(__file__).resolve().parents[1]
AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
POISON_PILL = "TAL_ALCHEMY_POISON_PILL"


def _options():
    record = json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"][POISON_PILL]
    return {option["label"]: option for option in record["options"]}


def _on_fail(option):
    return option["effects"][0]["on_fail"]


@pytest.mark.parametrize("label", ["Venom Pill", "Nerve Pill", "Rotting Pill"])
def test_poison_pill_damage_is_6d8_at_cl_5_and_scales_at_10_and_15(label):
    damage = next(row for row in _on_fail(_options()[label]) if row.get("type") == "damage")
    table = damage["dice_by_cl"]
    assert dice_for_cl(table, 5) == {"count": 6, "sides": 8}, "CL 5 is the start of the Poison Pill's legal range"
    assert dice_for_cl(table, 9) == {"count": 6, "sides": 8}
    assert dice_for_cl(table, 10) == {"count": 8, "sides": 8}
    assert dice_for_cl(table, 15) == {"count": 10, "sides": 8}


def test_nerve_pill_halves_speed_through_the_speed_rule_not_an_inert_slowed_condition():
    on_fail = _on_fail(_options()["Nerve Pill"])
    speed = [row for row in on_fail if row.get("type") == "speed"]
    assert len(speed) == 1, "Nerve prints '(Speed halved)' and the Speed budget only honours a speed row with halved"
    assert speed[0].get("halved") is True
    assert speed[0].get("applies_to") == "target"
    assert speed[0].get("duration") == "one_minute"
    assert not [row for row in on_fail if row.get("condition") == "slowed"], "'slowed' has no automatic effect"
    assert "repeat_save" not in speed[0], "Nerve prints no repeat save"
