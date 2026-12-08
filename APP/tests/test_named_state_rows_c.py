"""Regression for NAMEDSTATE1C: one-off named-state rows retyped to general forms.

Each case reads the printed line from the pinned Bible and then checks the
generated typed authority uses the general effect form for that printed
moment, not a per-ability type.  Data-level only: the engine's own state /
condition / suppression handlers are covered by tests/test_star_walking_immortal.py
and tests/test_p15_save_condition_duration.py (see the lane's tests.list).
"""
import json
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
BIBLE = APP / "authority/bible"
AUTHORITY = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"


def bible_line(relative, line_number):
    text = (BIBLE / relative).read_text(encoding="utf-8").splitlines()[line_number - 1]
    return re.sub(r"[*_]", "", text)


def authority():
    return json.loads(AUTHORITY.read_text())["mechanics"]


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def rows(mechanic_id, kind):
    return [row for row in walk(authority()[mechanic_id]) if row.get("type") == kind]


def test_break_the_cruel_seal_suppresses_the_binding_seal():
    printed = bible_line("02_aspects_of_the_dao/69_spirit_companions.md", 78)
    assert "cruel seal" in printed.lower()
    assert "1 min" in printed
    suppressed = rows("tianxia.talent.spirit_companions.break_the_cruel_seal", "suppress_named_condition")
    assert suppressed, "Break the Cruel Seal must use the general named-condition suppression"
    assert suppressed[0]["conditions"] == ["spirit_sealed"]
    assert suppressed[0]["applies_to"] == "target"


def test_shut_the_heaven_gate_failed_and_successful_save_rows():
    printed = bible_line("02_aspects_of_the_dao/51_pressure_points.md", 120)
    assert "Shut the Heaven Gate" in printed
    assert "Stunned" in printed and "4d10" in printed
    mechanic = "tianxia.talent.pressure_points.shut_the_heaven_gate"
    assert not rows(mechanic, "pp_heaven_gate")
    stunned = [row for row in rows(mechanic, "condition") if row.get("condition") == "stunned"]
    assert stunned and stunned[0]["applies_to"] == "target"
    shocked = [row for row in rows(mechanic, "extra_damage") if row.get("damage_types") == ["force"]]
    assert shocked and shocked[0]["dice"] == {"count": 4, "sides": 10}
    dazed = [row for row in rows(mechanic, "condition") if row.get("condition") == "pp_dazed"]
    assert dazed and dazed[0]["applies_to"] == "target"


def test_named_states_are_general_state_rows():
    court = rows("TAL_FENCING_COURT_OF_MEASURED_OPENINGS", "state")
    assert [row["name"] for row in court] == ["court_of_measured_openings"]
    assert court[0]["ends_if_incapacitated"] is True
    sovereign = rows("TAL_FENCING_SOVEREIGN_NEEDLE_INCARNATION", "state")
    assert [row["name"] for row in sovereign] == ["sovereign_needle_incarnation"]
    assert sovereign[0]["ends_if_incapacitated"] is True


def test_no_slice_c_one_off_type_survives_in_the_generated_authority():
    # The two cases above were the only rows of their type in these mechanics;
    # a stale one-off row would mean the retype did not reach the authority.
    for mechanic_id, old_kind in (
        ("tianxia.talent.spirit_companions.break_the_cruel_seal", "seal_suppress"),
        ("tianxia.talent.pressure_points.shut_the_heaven_gate", "pp_heaven_gate"),
    ):
        assert not rows(mechanic_id, old_kind)
