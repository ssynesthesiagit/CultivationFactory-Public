"""Shared public fixtures for the Sabers method tests.

They build a real character through combat.factory_compiler.compile_character and
run it on the real table engine; no test injects metadata into the compiled
bundle. Kept here rather than in a test module so a public-CI test can use them
without importing a test file whose assertions quote printed rules.
"""

from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.mgr_t14_saber_method"
MECH = "SABERS_BASE_SABER_LINE_METHOD"
ASPECT = "tianxia.aspect.sabers"
DAO = "tianxia.mortal.weapon.dao"

BASE_SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Spirit Awakening", "key_ability": "WIS"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Resonance", "maximum": 30}, "armor_class": {"base_value": 14},
        "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
        "technique_save_dc": 16, "technique_attack_bonus": 8,
    },
}


def bundle(items, *, owned=True, talents=(), paths=(), wielded=False):
    kit = [{"starting_kit": {"items": [{"item_id": item, **({"wielded": True} if wielded else {})} for item in items]}}]
    sheet = {**BASE_SHEET, "equipment": kit,
             "path_and_subpath": {"path_record_ids": list(paths), "path_feature_record_ids": []},
             "aspects_and_talents": {"aspect_record_ids": [ASPECT],
                                     "automatic_aspect_component_record_ids": [MECH] if owned else [],
                                     "learned_talent_record_ids": list(talents)}}
    return compile_character(sheet, actor_id=ME)


def engine(bundle, foe_at=(4, 6)):
    engine = Gate4ControllerEngine(ROOT, match_seed="MGR_T14_SABER", typed_bundles=(bundle, foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE],
                                                 "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6},
                                                                        FOE: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.actors and engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    foe = engine.state.actors[FOE]
    foe.maximum_hp = foe.current_hp = 2000
    foe.armor_class = -50
    return engine


def cast(engine, name):
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    engine.execute_intent(ActionIntent(intent_id=f"i{name}", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                       actor_id=ME, target_ids=candidate.target_ids or (FOE,)))
    return candidate


def damage_rolls(engine):
    return [r.expression.removesuffix("+0") for r in engine.rolls if r.reason.startswith("DAMAGE:")]
