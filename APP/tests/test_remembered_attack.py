"""An attack aimed from memory stays on the attacker's last observed square."""
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_context import build_decision_context
from combat.gate4_policy import PolicyLibrary
from combat.target_knowledge import learn
from tests.h1_support import ALLY, FOE, ME, ROOT, duel


def test_a_teammates_newer_sighting_does_not_redirect_a_remembered_attack():
    engine = duel([], ally_mids=[])
    actor, ally, foe = (engine.state.actors[key] for key in (ME, ALLY, FOE))
    old = foe.position
    learn(engine, [actor], foe)
    engine._apply_condition(foe, "condition:typed.hidden", "test:hide", FOE, expires_on=None)
    foe.position = old.model_copy(update={"x": old.x + 2})
    learn(engine, [ally], foe)
    assert engine.state.observations[actor.team_id][FOE] == foe.position

    context = build_decision_context(engine, PolicyLibrary(ROOT).fallback(), for_ai=True)
    strike = next(c for c in context.legal_candidates if c.display_name == "Unarmed Strike" and c.target_ids == (FOE,))
    assert strike.destination == old
    engine.execute_intent(ActionIntent(intent_id="swing", decision_id=strike.decision_id,
        candidate_id=strike.candidate_id, state_version=strike.state_version, actor_id=ME,
        target_ids=strike.target_ids, destination=strike.destination))
    miss = next(event for event in engine.events if event.event_type == "ATTACK_LOCATION_MISSED")
    assert miss.payload["destination"] == old.model_dump(mode="json")
