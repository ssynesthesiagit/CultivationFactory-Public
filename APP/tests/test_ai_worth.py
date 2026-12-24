"""The computer's fighters: what one move is worth to them (combat/ai_worth.py), and what they know when they choose.

Each case plays a real fight between two made-up characters and looks at the move that is chosen, not at its numbers.
"""
import json
import shutil
from contextlib import contextmanager

import pytest

from combat import placement_menu
from combat.ai_worth import Worth
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_context import build_decision_context
from combat.gate4_models import LocalControllerPolicy
from combat.gate5_service import CombatService
from combat.work_budget import WorkBudget
from factory_authoring.aspect_dao import character_dao, controller_policy
from tests.ai_tiers_native_support import ROOT, OWNER, FOE, fight, context_for, selected
from tests.persistence_support import played_again, replays, stopped_halfway

BESIDE = {"x": 4, "y": 6}
FAR = {"x": 10, "y": 5}
AIR_BERSERKER = {"tianxia.aspect.air": 42, "tianxia.aspect.berserker": 12}
ALCHEMIST = ["tianxia.talent.alchemy.court_of_the_three_legged_cauldron_alchemy_domain"]
DARK_SCOUNDREL = {"tianxia.aspect.dark": 8, "tianxia.aspect.scoundrel": 5}


def spent(session):
    actor = session.engine.state.actors[OWNER]
    actor.action_available = actor.bonus_action_available = False
    return actor


# ---- what it does
def test_the_strongest_affordable_strike_is_used_paid_and_saved(tmp_path):
    combat, mid, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"], foe_at=FAR)
    before = session.engine.state.actors[OWNER].resources["resource:core.qi"]
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode="LOCAL_AUTO")
    result = combat.local_step(mid)
    assert result["status"] == "COMMITTED"
    assert "Dao: Fire" in result["record"]["explanation"] and "Fireball" in result["record"]["explanation"]
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.engine.state.actors[OWNER].resources["resource:core.qi"] < before
    assert replays(loaded)


@pytest.mark.parametrize("flight, foe_at", [(False, {"x": 9, "y": 5}), (True, {"x": 4, "y": 6, "z": 4})])
def test_it_goes_to_an_enemy_it_can_strike_and_then_does_not_pace(tmp_path, flight, foe_at):
    combat, _, session = fight(tmp_path, melee=True, flight=flight, foe_at=foe_at)
    actor, foe = (session.engine.state.actors[key] for key in (OWNER, FOE))
    before = session.engine._distance_actor_to_actor(actor, foe)
    for _step in range(4):
        choice, candidate = selected(context_for(combat, session))
        if candidate.kind != "MOVE":
            break
        assert (candidate.metadata.get("movement_mode") == "fly") is flight
        session.engine.execute_intent(choice.intent)
        after = session.engine._distance_actor_to_actor(actor, foe)
        assert after < before
        before = after
    assert FOE in candidate.target_ids and before <= 5
    spent(session)
    assert selected(context_for(combat, session))[1].kind == "END_TURN"


@pytest.mark.parametrize("hit_points", [60, 1])
def test_alone_it_strikes_rather_than_dodges(tmp_path, hit_points):
    combat, _, session = fight(tmp_path, melee=True, foe_at=BESIDE)
    session.engine.state.actors[OWNER].current_hp = hit_points
    context = context_for(combat, session)
    _, candidate = selected(context)
    assert context.tactics["actions"][candidate.source_definition_id]["attack"]


def test_what_already_strengthens_it_is_not_used_again(tmp_path):
    art = "tianxia.talent.metal.iron_bone_internal_method_hundred_needles_fan#iron_bone_internal_method"
    combat, _, session = fight(tmp_path, [art], melee=True, foe_at=FAR)
    actor = session.engine.state.actors[OWNER]
    used = []
    for _step in range(3):
        actor.action_available = False
        actor.bonus_action_available = True  # it could pay for it again
        choice, candidate = selected(context_for(combat, session))
        if candidate.kind == "END_TURN":
            break
        used.append(candidate.source_definition_id)
        session.engine.execute_intent(choice.intent)
    assert sum(source.endswith("iron_bone_internal_method") for source in used) == 1, used


def test_finishing_a_foe_beats_hurting_a_fresh_one(tmp_path):
    combat, _, session = fight(tmp_path, melee=True, foe_at=BESIDE)
    context = context_for(combat, session)
    worth = Worth(context)
    foe = worth.foes[0]
    fresh = worth.harm(10, foe)
    worth.life[foe.entity_id][0] = 10
    assert worth.harm(10, foe) > 2 * fresh


def test_the_last_point_of_a_pool_is_dearer_than_the_one_before(tmp_path):
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"], foe_at=FAR)
    worth = Worth(context_for(combat, session))
    held = worth.actor.resources["resource:core.qi"]
    assert worth.cost([("resource:core.qi", held)]) - worth.cost([("resource:core.qi", held - 1)]) >= 60


def test_a_healing_art_is_never_used_on_a_foe(tmp_path):
    combat, _, session = fight(tmp_path, melee=True, foe_at=BESIDE)
    context = context_for(combat, session)
    strike = next(c for c in context.legal_candidates if FOE in c.target_ids)
    context.tactics["actions"][strike.source_definition_id].update(damage=0, attack=False, heals=True)
    worth = Worth(context)
    assert sum(worth.ability(strike).values()) < 0


def test_what_harms_is_never_worth_using_on_a_friend(tmp_path):
    combat, _, session = fight(tmp_path, ALCHEMIST, foe_at=BESIDE)
    actors = session.engine.state.actors
    actors[FOE].team_id = actors[OWNER].team_id
    actors[FOE].current_hp = 5
    context = context_for(combat, session)
    worth = {c.display_name: sum(Worth(context).ability(c).values()) for c in context.legal_candidates if FOE in c.target_ids}
    assert worth["Field Formula: Corrosive Dregs"] < 0 < worth["Field Formula: Medicinal Smoke"]


def test_two_daos_go_to_different_places(tmp_path):
    combat, _, session = fight(tmp_path, ["FIRE_BASE_IGNITE"])
    spent(session)
    context = context_for(combat, session)
    places = []
    for aspects in (AIR_BERSERKER, DARK_SCOUNDREL):
        dao = character_dao(aspects)
        policy = LocalControllerPolicy.model_validate(controller_policy(dao, OWNER))
        choice, candidate = selected(context.model_copy(update={"policy": policy}))
        assert "Dao: " + dao["primary_aspect"] in choice.record.explanation
        places.append((candidate.kind, candidate.destination))
    assert places[0] != places[1]


# ---- what it knows
def test_what_it_cannot_see_does_not_change_its_choice(tmp_path):
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART", "FIRE_TAL_FLAME_LASH"])
    engine = session.engine
    foe = engine.state.actors[FOE]
    engine._apply_condition(foe, "condition:typed.invisible", "test:concealment", FOE, expires_on=None)
    first = context_for(combat, session)
    foe.position = Position(x=15, y=5)
    foe.current_hp, foe.armor_class = 1, 99
    foe.resources["resource:core.qi"] = 999
    second = context_for(combat, session)
    assert first.actors == second.actors and first.tactics == second.tactics
    assert selected(first)[0].intent.candidate_id == selected(second)[0].intent.candidate_id


def test_what_only_its_side_has_seen_is_not_its_own_knowledge(tmp_path):
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"])
    engine = session.engine
    viewer, foe = engine.state.actors[OWNER], engine.state.actors[FOE]
    engine._apply_condition(foe, "condition:typed.invisible", "test:concealment", FOE, expires_on=None)
    engine.events = [e.model_copy(update={"payload": {k: v for k, v in e.payload.items()
                     if k != "personal_observations"}}) for e in engine.events]
    contexts = []
    for seen_at in (Position(x=14, y=4), Position(x=17, y=8)):
        engine.state.observations[viewer.team_id] = {FOE: seen_at}
        contexts.append(context_for(combat, session))
    assert not contexts[0].own_knowledge.creatures
    assert contexts[0].actors == contexts[1].actors
    assert selected(contexts[0])[0].intent.candidate_id == selected(contexts[1])[0].intent.candidate_id


def test_what_it_saw_is_saved_with_the_last_event_of_a_fight(tmp_path):
    combat, mid, session = fight(tmp_path, maximum_rounds=1, start_turn=False)
    for index in range(2):
        end = next(c for c in session.engine.legal_candidates() if c.kind == "END_TURN")
        session.submit_intent(ActionIntent(intent_id=f"terminal:end:{index}", decision_id=end.decision_id,
            candidate_id=end.candidate_id, state_version=end.state_version, actor_id=end.actor_id),
            primary_decision_record=None, reaction_provider=None)
    ended = session.engine.events[-1]
    assert ended.event_type == "MATCH_ENDED" and ended.payload["personal_observations"][OWNER]
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert replays(loaded)


# ---- how it works
def test_a_prone_flier_stands_up_before_it_plans_its_flight(tmp_path):
    combat, _, session = fight(tmp_path, ["AIR_BASE_WIND_LASH"], flight=True, foe_at={"x": 3, "y": 7})
    engine = session.engine
    engine._apply_condition(engine.state.actors[OWNER], "condition:typed.prone", "test:posture", OWNER, expires_on=None)
    choice, chosen = selected(context_for(combat, session))
    assert "standing_cost_ft" in chosen.metadata
    engine.execute_intent(choice.intent)
    after = context_for(combat, session)
    assert any(c.metadata.get("flight_tactics") for c in after.legal_candidates if c.kind == "MOVE")


def test_a_spent_work_budget_keeps_every_area_ability_and_every_square(tmp_path, monkeypatch):
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"], foe_at=FAR)
    engine = session.engine
    policy, _ = combat.policies.for_actor(OWNER)
    context = build_decision_context(engine, policy, for_ai=True, placement_previews=False)
    roots = [c for c in context.legal_candidates if c.metadata.get("placement_picker")]
    exact, calls = placement_menu.exact, []

    def counted(engine, root, point, **kwargs):
        calls.append(point)
        return exact(engine, root, point, **kwargs)
    monkeypatch.setattr(placement_menu, "exact", counted)
    bounded = placement_menu.annotate(engine, context, budget=WorkBudget(0))
    assert roots and [c.candidate_id for c in bounded.legal_candidates] == [c.candidate_id for c in context.legal_candidates]
    assert all(c.metadata.get("placement_evaluation") for c in bounded.legal_candidates if c.metadata.get("placement_picker"))
    assert len(calls) <= len(roots) * (len(context.actors) + 1), "it looks no further after the budget is spent"
    assert exact(engine, roots[0], Position(x=FAR["x"] - 1, y=FAR["y"], z=0)) is not None


def test_a_step_stopped_halfway_is_finished_with_the_choice_written_down(tmp_path, monkeypatch):
    data = tmp_path / "interrupted"
    combat, mid, session = fight(data, ["FIRE_TAL_FLAME_LASH"], foe_at={"x": 3, "y": 7})
    thoughts = []

    @contextmanager
    def mood(value):
        def cost(worth, costs):
            thoughts.append(value)
            return value
        with monkeypatch.context() as patch:
            patch.setattr(Worth, "cost", cost)
            yield

    with mood(-10000):
        choice = combat._local_choice(session, combat._legal_candidates(session, knowledge_only=True))[0]
        # The same save and the same written choice, without the interruption.
        shutil.copytree(data, tmp_path / "normal")
        normal_service = CombatService(ROOT, tmp_path / "normal")
        normal = normal_service._load_session(mid)
        normal.execute_controller_choice(choice, controller=normal_service.controller,
                                         policy_library=normal_service.policies)
        with stopped_halfway():
            session.execute_controller_choice(choice, controller=combat.controller, policy_library=combat.policies)
    journal = session.controller_journal_path
    prepared = json.loads(journal.read_text().splitlines()[-1])
    assert prepared["record_type"] == "CONTROLLER_PREPARE"
    with mood(10000):
        # The fighter would weigh the same moment differently now, and does not think again.
        combat._derived.clear()
        assert combat._local_choice(session, combat._legal_candidates(session, knowledge_only=True))[0].record != choice.record
        thought = len(thoughts)
        recovered = CombatService(ROOT, data)._load_session(mid)
        assert replays(recovered) and played_again(recovered) == played_again(normal)
        rows = [json.loads(line) for line in journal.read_text().splitlines()]
        assert rows[-2] == prepared and rows[-1]["record_type"] == "CONTROLLER_COMMIT"
        assert len(thoughts) == thought
