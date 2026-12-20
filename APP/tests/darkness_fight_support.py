"""Engine fixtures shared by kept tests: a Nightshade darkness character in a live Gate4 fight.

Copied verbatim from reference/addons/tests/test_darkness_and_stealth.py (the donor moved to the reference
addon by 6d28dc7b02) so the kept importers stay in APP. The reference copy is not edited.
"""

from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from tests.generic_reactions_support import FOE, foe_bundle
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.nightshade"
QI = "resource:core.qi"


def _sheet() -> dict:
    return {**SHEET, "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.dark"], "learned_talent_record_ids": [
        "DARK_BASE_DARKNESS", "TAL_DARK_NUMBING_DARKNESS", "tianxia.talent.dark.pure_darkness_pitch_black", "tianxia.talent.dark.pure_darkness_pitch_black", "TAL_DARK_HUNGRY_DARKNESS"]}}


def _fight(me_at=(3, 6), foe_at=(10, 6)) -> Gate4ControllerEngine:
    engine = Gate4ControllerEngine(ROOT, match_seed="DARK", typed_bundles=(compile_character(_sheet(), actor_id=ME), foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": me_at[0], "y": me_at[1]}, FOE: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def _do(engine, name, at=None):
    candidate = next(c for c in engine.legal_candidates() if c.display_name.split(" at ")[0] == name
                     and (at is None or (c.destination is not None and (c.destination.x, c.destination.y) == at)))
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))
