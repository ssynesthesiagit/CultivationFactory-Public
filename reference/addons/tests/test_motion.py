"""Movement passives (owner 2026-09-28: "still a bunch of stuff thats getting skipped"). combat/motion.py, the "motion"
blocks in combat/rules/feature_blocks.json."""

from pathlib import Path

from combat import motion
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_engine import Gate4ControllerEngine
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.runner"


def _engine(talents: list[str], sphere: str = "tianxia.sphere.athletics", me_at=(3, 6), foe_at=(14, 6)):
    sheet = {**SHEET, "spheres_and_talents": {"sphere_record_ids": [sphere], "learned_talent_record_ids": talents}}
    engine = Gate4ControllerEngine(ROOT, match_seed="MOTION", typed_bundles=(compile_character(sheet, actor_id=ME),),
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": me_at[0], "y": me_at[1]}, AN: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def _do(engine, candidate):
    engine.execute_intent(ActionIntent(intent_id=candidate.candidate_id, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))








def test_afterimage_appears_after_moving_more_than_20_feet():
    engine = _engine(["TAL_ATHLETICS_AFTERIMAGE"])
    me = engine.state.actors[ME]
    far = next(c for c in engine.legal_candidates() if c.destination is not None and c.movement_cost_ft >= 25
               and c.source_definition_id.startswith("system:combat.move"))
    _do(engine, far)
    assert motion.has_afterimage(me)






