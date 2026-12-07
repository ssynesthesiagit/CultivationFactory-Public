"""Pure-data sheet constants copied from the moved factory-compiler donor."""
import copy
import json

ACTOR = "actor:factory.test"
SHEET = {
    "identity": {"display_name": "Test Cultivator", "cultivation_level": 17, "proficiency_bonus": 6, "key_ability": "CON"},
    "ability_scores_and_statistics": {
        "abilities": json.dumps([{"ability": a, "modifier": m, "score": 10 + 2 * m} for a, m in
                                 (("STR", 4), ("DEX", 2), ("CON", 4), ("INT", 0), ("WIS", 0), ("CHA", 0))]),
        "armor_class": json.dumps({"base_value": 14}), "hit_points": json.dumps({"maximum": 120}),
        "initiative": json.dumps({"bonus": 2}), "speed": json.dumps({"walking_ft": 30}),
        "primary_resource": json.dumps({"name": "Stamina", "maximum": 40}),
        "technique_attack_bonus": 10, "technique_save_dc": 18,
    },
    "spheres_and_talents": {
        "sphere_record_ids": ["tianxia.sphere.brute", "tianxia.sphere.sabers"],
        "learned_talent_record_ids": ["TAL_BRUTE_MOUNTAIN_MOVING_PALM", "tianxia.talent.sabers.forward_cut"],
    },
    "equipment": [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao"}]}}],
}


def factory_sheet():
    return copy.deepcopy(SHEET)
