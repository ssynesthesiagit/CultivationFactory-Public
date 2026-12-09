"""C4 presentation regressions; no browser or GUI required."""
import pytest

from combat.factory_compiler import compile_character
from combat.tabletop import engine_button_description
from tests.h1_support import sheet
from types import SimpleNamespace

from combat.ext.benefit_suppression import benefits




@pytest.mark.parametrize("source,expected", [
    ("TAL_VOID_COURT_OF_THE_EMPTY_HORIZON", "Court of the Empty Horizon - Void Domain"),
    ("action:typed.owner.court:zone:inside", "Court of the Empty Horizon"),
    ("action:typed.owner.court#variant", "Court of the Empty Horizon"),
    ("TAL_UNKNOWN_INTERNAL_ID", "an unnamed temporary effect"),
    ("", "an unnamed temporary effect"),
])
def test_benefit_menu_resolves_sources_without_internal_names(source, expected):
    engine = SimpleNamespace(action_catalog={
        "action:typed.owner.court": SimpleNamespace(display_name="Court of the Empty Horizon"),
    })
    creature = SimpleNamespace(modifiers={"resist": SimpleNamespace(
        target_field="damage_resistance", value="FORCE", expires_on="END_OF_SOURCE_NEXT_TURN",
        source_definition_id=source)}, conditions={"invisible": SimpleNamespace(
        condition_id="condition:typed.invisible", expires_on="END_OF_SOURCE_NEXT_TURN",
        source_definition_id=source, data={})})  # a real condition always carries its data mapping
    rows = benefits(engine, creature)
    assert len(rows) == 2
    assert all(expected in row["label"] for row in rows)
    assert "halves that damage" in rows[0]["label"]
    assert all("TAL_" not in row["label"] and "action:typed" not in row["label"] for row in rows)
    # The transport identity and filtering stay unchanged.
    assert [row["id"] for row in rows] == ["modifier:resist", "condition:invisible"]
    assert benefits(engine, creature, ["damage_resistance"]) == rows[:1]
    creature.modifiers["resist"].expires_on = "UNTIL_REMOVED"
    creature.conditions["invisible"].expires_on = "UNTIL_REMOVED"
    assert not benefits(engine, creature)


