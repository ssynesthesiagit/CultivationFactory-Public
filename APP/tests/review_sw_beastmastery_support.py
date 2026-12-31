"""Re-homed sweep-beastmastery harness for APP tests (REFHELPB3).

Verbatim from the donor test module moved to reference/addons/tests/
(SHEET itself comes from tests/test_zones.py, which stays in APP);
used by test_mounts.py, test_mgr_t14_rider_package.py and
test_mmx89_defeated_summoner_summons.py. Imports nothing under reference/.
"""
import copy
from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from tests.generic_reactions_support import FOE, foe_bundle
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME, ALLY = "actor:factory.probe", "actor:factory.probe_ally"
BEASTMASTERY = "tianxia.aspect.beastmastery"
FAILS, PASSES = 40, -5  # the foe's saves total 0 to 24: a save against DC 40 is always failed, against DC -5 always passed


def bundle(aspect, talents, dc=FAILS, actor=ME):
    stats = {**SHEET["ability_scores_and_statistics"], "technique_save_dc": dc}
    sheet = {**SHEET, "equipment": [], "ability_scores_and_statistics": stats,
             "aspects_and_talents": {"aspect_record_ids": [aspect] if aspect else [], "learned_talent_record_ids": list(talents)}}
    return compile_character(sheet, actor_id=actor)


def engine(b, foe_at=(4, 6), ally_at=None, seed="SW-BM"):
    """The caster at (3, 6) on team a and the shared factory foe on team b, optionally with an ally; it is the caster's turn."""
    ids = [ME, FOE] + ([ALLY] if ally_at else [])
    teams = {ME: "team:a", FOE: "team:b", **({ALLY: "team:a"} if ally_at else {})}
    cells = {ME: {"x": 3, "y": 6}, FOE: {"x": foe_at[0], "y": foe_at[1]}, **({ALLY: {"x": ally_at[0], "y": ally_at[1]}} if ally_at else {})}
    bundles = (copy.deepcopy(b), foe_bundle(cl=b["cl"])) + ((bundle(None, [], actor=ALLY),) if ally_at else ())
    e = Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=bundles,
                              roster_setup={"primary_actor_ids": ids, "team_by_actor": teams, "starting_positions": cells})
    e.state.current_slot_index = e.state.initiative_order.index(ME)
    e.state.current_actor_id = ME
    e._system_start_turn()
    return e


def next_turn(e):
    """End the current turn and let the next creature start theirs; returns whose turn it now is."""
    end = next(c for c in e.legal_candidates() if c.display_name == "End turn")
    e.execute_intent(ActionIntent(intent_id="end", decision_id=end.decision_id, candidate_id=end.candidate_id, state_version=end.state_version,
                                  actor_id=e.state.current_actor_id, target_ids=end.target_ids, destination=end.destination))
    return e.state.current_actor_id
