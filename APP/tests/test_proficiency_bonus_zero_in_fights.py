"""A stored Proficiency Bonus of 0 is a real value, not a missing one.

A level 0 mortal prints +0 Proficiency Bonus, so every reader of the stored
number must keep 0 instead of falling back to +2. This compiles a real CL 0
sheet and checks the fight numbers the compiler hands the table: a weapon
attack's to-hit and the saving throws are +0, not +2.
"""
from __future__ import annotations

from combat.factory_compiler import compile_character

ABILITIES = ("STR", "DEX", "CON", "INT", "WIS", "CHA")

SHEET = {
    "identity": {"proficiency_bonus": 0, "cultivation_level": 0, "path": "Qi Cultivation", "key_ability": "STR"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": ability, "score": 10, "modifier": 0} for ability in ABILITIES],
        "primary_resource": {"name": "Qi", "maximum": 30},
        "armor_class": {"base_value": 10},
        "hit_points": {"maximum": 20},
        "speed": {"walking_ft": 30},
    },
    "equipment": [{"starting_kit": {"items": [
        {"item_id": "tianxia.mortal.weapon.fu", "name": "Fu", "quantity": 1},
    ]}}],
}


def test_cl0_sheet_keeps_pb_zero_in_weapon_to_hit_and_saves() -> None:
    bundle = compile_character(SHEET, actor_id="actor:test.pb0")
    template = bundle["actor_template"]
    assert template["proficiency_bonus"] == 0
    assert template["saving_throws"] == {ability: 0 for ability in ABILITIES}
    weapon = next(row for row in bundle["action_catalog"] if row["source_definition_id"].endswith("weapon.fu"))
    assert weapon["parameters"]["typed"]["numbers"]["attack_bonus"] == 0
