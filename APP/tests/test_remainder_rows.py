"""The one-off save and targeting rows retyped to the general forms the executor runs.

Each test reads the printed rule from the pinned Bible, then checks the reviewed row and the
generated authority carry the general form that expresses it. Before the retype the rows named
their own private types (destruction_shape_save, metal_needle_targets), which no live block reads,
so the table never rolled the printed save or offered the printed targets.
"""
import json
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
BIBLE = APP / "authority" / "bible"
REVIEWED = APP / "authority" / "typed_mechanics" / "reviewed_final.d"
AUTHORITY = APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"


def bible_line(relative_path, needle):
    """The printed Bible line that states the rule, so the test asserts against the source, not a copy."""
    text = (BIBLE / relative_path).read_text(encoding="utf-8")
    return next(line for line in text.splitlines() if needle in line)


def reviewed_row(file_name, mechanic_id):
    return json.loads((REVIEWED / file_name).read_text(encoding="utf-8"))["mechanics"][mechanic_id]


def generated_row(mechanic_id):
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"][mechanic_id]


def test_calamity_pearl_rolls_the_printed_save_and_applies_damage_only_on_failure():
    printed = bible_line("02_aspects_of_the_dao/17_destruction.md", "Calamity Pearl:")
    assert "Dexterity save" in printed
    row = reviewed_row("destruction.json", "tianxia.talent.destruction.calamity_pearl")["effects"][0]
    assert row["type"] == "save"
    assert row["ability"] == "dex"
    # The printed blast damage is the failure branch; a successful save has no consequence in this row.
    assert [effect["type"] for effect in row["on_fail"]] == ["destructive_blast_damage"]
    assert row["on_success"] == []
    generated = generated_row("tianxia.talent.destruction.calamity_pearl")["effects"][0]
    assert generated["type"] == "save"
    assert generated["on_fail"][0]["type"] == "destructive_blast_damage"


def test_heavenly_needle_sutra_offers_the_printed_enemy_targets():
    printed = bible_line("02_aspects_of_the_dao/46_metal.md", "Heavenly Needle Sutra:")
    assert "Dexterity save" in printed and "PB" in printed
    row = reviewed_row("review_sw-lightning.json", "tianxia.talent.metal.heavenly_needle_sutra")["effects"][0]
    assert row["type"] == "extra_targets"
    assert row["count"] == "pb"
    assert row["who"] == "hostile"
    assert row["sight"] is True
    assert row["effects"][0]["type"] == "save"
    assert row["effects"][0]["ability"] == "dex"
    generated = generated_row("tianxia.talent.metal.heavenly_needle_sutra")["effects"][0]
    assert generated["type"] == "extra_targets"
    assert generated["effects"][0]["type"] == "save"
