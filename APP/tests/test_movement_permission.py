"""Printed movement rules as typed fields (MOVEPERM1, NSJOIN1 form F14).

Every quoted line is the printed rule from APP/authority/bible, which governs the
sealed text. The fights are synthetic and built from public test helpers.
"""
import json
from pathlib import Path
from types import SimpleNamespace

from combat import flight, motion, source_compilation
from combat.factory_compiler import TYPED_AUTHORITY, compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, EconomyKind, Position
from combat.gate4_engine import Gate4ControllerEngine
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.moveperm"
DEEP_ROOT = ("TAL_EARTH_DEEP_ROOT_STANCE", "tianxia.sphere.earth")


def _bundle(pair, *, cl=10):
    talent, sphere = pair
    sheet = {**SHEET, "identity": {**SHEET["identity"], "cultivation_level": cl}, "equipment": [],
             "spheres_and_talents": {"sphere_record_ids": [sphere], "learned_talent_record_ids": [talent]}}
    return compile_character(sheet, actor_id=ME)


def _engine(bundle):
    engine = Gate4ControllerEngine(ROOT, match_seed="MOVEPERM", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 9, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def _row(mechanic):
    # The built authority the compiler itself reads. A test must not open the
    # reviewed source shards directly: they are not all in the public copy.
    return json.loads(TYPED_AUTHORITY.read_text())["mechanics"][mechanic]


def test_deep_root_stance_reduces_forced_movement_by_the_printed_five_feet_while_it_lasts():
    # 02_aspects_of_the_dao/22_earth.md:52: "reduce forced movement by **5 feet**" until your next turn.
    # The pinned Bible has no CL scaling, so CL 10 still reduces by 5, not 10.
    from combat import typed_reactions

    engine = _engine(_bundle(DEEP_ROOT, cl=10))
    me = engine.state.actors[ME]
    (candidate,) = [c for c in engine.legal_candidates() if c.display_name == "Deep Root Stance"]
    engine.execute_intent(ActionIntent(intent_id="i", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids))
    assert typed_reactions.on_forced_movement(engine, me, None, 15) == 10
    engine._expire_for_checkpoint("START_OF_TURN", ME)
    assert typed_reactions.on_forced_movement(engine, me, None, 15) == 15


def test_a_bundle_forced_movement_trait_behaves_exactly_as_before():
    engine = Gate2Engine(ROOT, match_seed="MOVEPERM-BUNDLE")
    actor = engine.state.actors[engine.state.current_actor_id]
    engine.typed_passive_rows[actor.entity_id] = [
        {"feature_id": "test:bundle", "block": "passive_trait", "kind": "forced_movement_reduction", "distance_ft": 10}]
    assert source_compilation.forced_distance(engine, actor, None, 15) == 10


def test_a_creature_with_none_of_the_new_fields_moves_as_today():
    engine = Gate2Engine(ROOT, match_seed="MOVEPERM-PLAIN")
    actor = engine.state.actors[engine.state.current_actor_id]
    assert source_compilation.forced_distance(engine, actor, None, 15) is None
    assert motion.ignores_difficult(engine, actor) is False
    assert flight.profile(engine, actor).speed_ft == actor.fly_speed_ft


def test_mobile_barrage_is_the_general_no_provoking_step(monkeypatch):
    # 02_aspects_of_the_dao/06_barrage.md:58: "Move up to 15 feet ... without provoking Opportunity
    # Attacks from struck targets."
    from combat import granted_movement

    rows = _row("TAL_BARRAGE_MOBILE_BARRAGE")["modifier"]["effects"]
    row = next(r for r in rows if r.get("type") == "move_without_provoking")
    assert (row["distance_ft"], row["exempt_from"], row["optional"]) == (15, "creatures_hit", True)
    assert granted_movement.has_step(SimpleNamespace(typed={"effects": [row]})) is True

    # The printed feet are a real move allowance: a 15-foot grant reaches a 15-foot
    # destination (a 10-foot one does not), and only the struck creature is spared
    # the opportunity attack when it leaves that creature's reach.
    engine = _engine(_bundle(DEEP_ROOT))
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    foe.position = Position(x=4, y=6)
    foe.reaction_available = True
    intent = ActionIntent(intent_id="i", decision_id="d", candidate_id="c", state_version=engine.state.state_version,
                          actor_id=ME, target_ids=(AN,))
    moves = granted_movement.candidates(engine, me, row["distance_ft"], intent, "test:mobile_barrage")
    short = granted_movement.candidates(engine, me, row["distance_ft"] - 5, intent, "test:mobile_barrage")
    assert any(m.movement_cost_ft == row["distance_ft"] for m in moves.values())
    assert not any(m.movement_cost_ft == row["distance_ft"] for m in short.values())
    leaving = (me.position, Position(x=2, y=6))
    assert AN in engine.opportunity_eligible(me, *leaving)
    assert AN not in engine.opportunity_eligible(me, *leaving, ignore_oa_from=(AN,))

    # The row's exempt_from scope reaches the hit picker through move_without_provoking:
    # with AN recorded as this activation's hit, the step prompt spares AN (declined
    # here, so nothing moves).
    from combat.ext import needle

    asked = {}

    def _decline(*args, **kwargs):
        asked.update(kwargs)
        return []

    monkeypatch.setattr(needle, "ask_movement", _decline)
    step_ctx = SimpleNamespace(
        engine=engine, actor=me, intent=intent, source="test:mobile_barrage",
        action=SimpleNamespace(display_name="Mobile Barrage"),
        target=foe, targets=[foe], damage_cache={granted_movement.HIT_KEY: [AN]},
        rider=lambda _text: None)
    granted_movement.move_without_provoking(step_ctx, row)
    assert asked["target_id"] == AN
    assert foe.display_name in asked["prompt"]


def test_mountain_felling_axe_body_reach_lasts_with_its_state():
    # 02_aspects_of_the_dao/05_axes.md:161: "Reach increases by +10 feet" for 1 minute.
    from combat.ext import reach_bonus

    rows = _row("TAL_AXES_MOUNTAIN_FELLING_AXE_BODY")["effects"]
    reach = next(r for r in rows if r.get("type") == "path_passive" and r.get("kind") == "reach_bonus")
    assert (reach["feet"], reach["state"], reach["attacks"]) == (10, "mountain_felling_axe_body", {"group": "axe"})
    actor = SimpleNamespace(entity_id=ME, conditions={"held": SimpleNamespace(condition_id="condition:typed.state.mountain_felling_axe_body")})
    assert reach_bonus.applies(None, actor, {"state": "mountain_felling_axe_body"}) is True

    # The +10 feet is what the shared reach reader returns for the axe's reach
    # variant while the state is held, and the plain reach once it ends.
    base = ActionDefinition(source_definition_id="test:axe", display_name="Test axe", owner_id=ME,
                            economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="ANY_CREATURE",
                            range_ft=5, parameters={"typed": {"effects": [{"type": "attack", "attack_kind": "melee"}]}})
    rule = {**reach, "base": base.source_definition_id, "menu_variant": False}
    variant = base.model_copy(update={"source_definition_id": "test:axe.reach", "range_ft": 15,
                                      "parameters": {**base.parameters, reach_bonus.MARK: rule}})
    engine = SimpleNamespace(action_catalog={base.source_definition_id: base, variant.source_definition_id: variant},
                             state=SimpleNamespace(current_actor_id=ME, state_version=0, event_sequence=0))
    assert reach_bonus.current_reach(engine, actor, variant) == 15
    actor.conditions.clear()
    assert reach_bonus.current_reach(engine, actor, variant) == 5


def test_fly_speed_only_reduction_is_read_from_held_condition_data():
    # 02_aspects_of_the_dao/73_thread.md:105: "Fly Speed reduced by 20 feet until the start of its next turn."
    # This guards the flight.profile reader for held-condition data. The heaven-net
    # row itself is not retyped here: its Bible print differs from its sealed
    # evidence, and the zone-save form it needs is its own job.
    engine = Gate2Engine(ROOT, match_seed="MOVEPERM-FLY")
    actor = engine.state.actors[engine.state.current_actor_id]
    actor.fly_speed_ft = 30
    assert flight.profile(engine, actor).speed_ft == 30
    engine._apply_condition(actor, "condition:typed.thread_net_flight", "test:net", actor.entity_id,
                            expires_on="START_OF_SOURCE_NEXT_TURN", data={"fly_speed_reduction_ft": 20})
    assert flight.profile(engine, actor).speed_ft == 10
