"""Shared Gate4 duel harness copied from the moved test_auto_tabik donor.

Used by the kept engine-context, cover, d20, dying, retarget, final-rider,
movement-bonus, turn-intent, notification, save-bonus and AI-speed tests.
The donor compiled a Dark-sphere sheet by default; this parameterised copy
compiles a plain sheet (no spheres) unless talents name sphere records,
so the Dark records in the donor are never needed.
"""
import copy
from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate4_engine import Gate4ControllerEngine
from tests.test_carry import KIT

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.tabik"

_SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "CON"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 30, "technique_attack_bonus": 8,
    },
}


def _engine(talents=(), *, foe_at=(8, 6), seed="DARK", battlefield=None, spheres=()):
    sheet = {**copy.deepcopy(_SHEET), "equipment": [{"starting_kit": {"items": list(KIT["items"])}}],
             "spheres_and_talents": {"sphere_record_ids": list(spheres),
                                     "learned_talent_record_ids": list(talents)}}
    bundle = compile_character(sheet, actor_id=ME)
    engine = Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=(bundle,), battlefield=battlefield,
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": foe_at[0], "y": foe_at[1]}}})
    _turn(engine, ME)
    return engine, bundle


def _turn(engine, actor_id):
    engine.state.current_slot_index = engine.state.initiative_order.index(actor_id)
    engine.state.current_actor_id = actor_id
    engine._system_start_turn()
