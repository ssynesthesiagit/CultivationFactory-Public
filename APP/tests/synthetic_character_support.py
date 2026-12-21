"""Synthetic character fixtures shared by the engine docket, carry and Unmaking tests.

Every id and number here is a placeholder built for these tests: a aspect, talents, abilities, and a starting kit.
Nothing is read from an owner save, an owner document, or the git history, so these tests run on the public CI copy.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.docket"
QI = "resource:core.qi"
DARK = ["DARK_BASE_DARKNESS", "TAL_DARK_MELD", "tianxia.talent.dark.rapid_meld_cl_5", "TAL_DARK_PERSISTENT_MELD"]

SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "CON"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 30, "technique_attack_bonus": 8,
    },
    "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.ash"],
                            "learned_talent_record_ids": ["ASH_BASE_ASHFALL", "tianxia.talent.ash.soot_in_the_lungs_ashfall_talent"]},
}
KIT = {"items": [{"item_id": "tianxia.mortal.armor.lacquered_lamellar", "name": "Lacquered Lamellar", "quantity": 1},
                 {"item_id": "tianxia.mortal.gear.explorer_s_pack", "name": "Explorer's Pack", "quantity": 1},
                 {"item_id": "tianxia.mortal.weapon.bi_shou", "name": "Bi Shou (Dagger)", "quantity": 1}]}


def _sheet(talents: list[str], aspects: list[str] | None = None, **extra) -> dict:
    return {**SHEET, "aspects_and_talents": {"aspect_record_ids": aspects or ["tianxia.aspect.dark"], "learned_talent_record_ids": talents}, **extra}


def _my_turn(engine) -> None:
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
