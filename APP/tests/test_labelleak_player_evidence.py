"""A rider's explanation is its printed rule, never the file it came from."""
from combat.critical_attacks import description
from combat.loadout import rule_text

PLAGUE = "tianxia.talent.disease.plague_bearing_body_bonus_action_1_min_3_cp"


def test_rider_is_explained_by_its_printed_rule():
    group = {"id": PLAGUE, "options": [{"effects": [
        {"type": "condition", "condition": "smothered", "evidence": "APP/authority/bible/02_aspects_of_the_dao/19_disease.md"}]}]}
    text = description(group)
    assert text.startswith(rule_text(PLAGUE)) and "ordinary disease" in text
    assert "Smothered:" in text and ".md" not in text
