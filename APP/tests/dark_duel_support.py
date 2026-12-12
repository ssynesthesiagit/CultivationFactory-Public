"""Tabik Damu dark-duel engine harness shared by kept tests.

Builds a real Gate4 engine for the Tabik actor (``actor:factory.tabik``) with
the dark sphere sheet from tests/test_zones.py and the starting kit from
tests/test_carry.py, then drives it candidate by candidate. The foe is the
built-in ``AN`` sparring actor unless a helper names its own foe. This is the
kept home for the helpers STRIPALL stranded when it moved the old add-on test
module to reference/addons/tests/; nothing here imports from reference/.
"""

from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from tests.test_carry import KIT
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.tabik"
AN = AN  # re-exported sparring foe, as the old module exposed it


def _engine(talents, *, foe_at=(8, 6), seed="DARK", battlefield=None):
    sheet = {**SHEET, "equipment": [{"starting_kit": KIT}],
             "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.dark"],
                                     "automatic_sphere_component_record_ids": ["DARK_BASE_DARKNESS"],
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


def _do(engine, name, *, at=None, target=None, actor=ME):
    def aimed(candidate):
        if candidate.destination and (candidate.destination.x, candidate.destination.y) == at:
            return True
        positions = []
        for target_id in candidate.target_ids:
            row = engine.state.actors.get(target_id) or engine.state.objects.get(target_id)
            if row is not None:
                positions.append((row.position.x, row.position.y))
        return at in positions

    candidate = next(c for c in engine.legal_candidates()
                     if getattr(engine.action_catalog.get(c.source_definition_id), "display_name", None) == name and c.actor_id == actor
                     and (target is None or target in c.target_ids)
                     and (at is None or aimed(c)))
    engine.execute_intent(ActionIntent(intent_id=f"{name}{engine.state.event_sequence}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=actor, target_ids=candidate.target_ids,
                                       destination=candidate.destination))


def intent(e, answers=()):
    c = next(c for c in e.legal_candidates() if c.kind == "END_TURN")
    return ActionIntent(intent_id="test:choices", decision_id=c.decision_id, candidate_id=c.candidate_id,
                        state_version=c.state_version, actor_id=ME, reaction_decisions=answers)
