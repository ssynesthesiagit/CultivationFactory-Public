"""The accepted turn-ending intent owns choices throughout the turn transition."""
import pytest

from combat.control_flow import ControllerPause
from combat import typed_reactions
from tests.tabik_harness_support import _engine
from tests.lock_choices_support import intent


@pytest.mark.parametrize('pause', [False, True])
def test_native_turn_start_has_advancing_intent_and_always_clears_it(monkeypatch, pause):
    seen = []
    def start(engine, actor):
        if engine._active_intent is None:
            return
        assert engine._active_turn_advancing
        seen.append(engine._active_intent)
        if pause:
            raise ControllerPause('choose at turn start')
    from combat.gate4_engine import Gate4ControllerEngine
    real_append = Gate4ControllerEngine._append_event
    def started(engine, event_type, *args, **kwargs):
        result = real_append(engine, event_type, *args, **kwargs)
        if event_type == 'TURN_STARTED':
            start(engine, engine.state.actors[kwargs.get('actor_id') or engine.state.current_actor_id])
        return result
    monkeypatch.setattr(Gate4ControllerEngine, '_append_event', started)
    engine, _ = _engine([])
    request = intent(engine)
    if pause:
        with pytest.raises(ControllerPause):
            engine.execute_intent(request)
    else:
        engine.execute_intent(request)
    assert seen == [request]
    assert engine._active_intent is None
    assert not getattr(engine, '_active_turn_advancing', False)
    if not pause:
        engine.end_turn('test:system-transition')
        assert seen == [request]  # a later system transition never borrows this request


def test_ready_does_not_gain_new_turn_boundary_triggers(monkeypatch):
    from combat.prepared_actions import CONDITION
    from combat.gate2_runtime_models import ActionIntent
    from tests.tabik_harness_support import ME, _engine
    def request(e, c):
        return ActionIntent(intent_id=f"test:{e.state.event_sequence}", decision_id=c.decision_id,
            candidate_id=c.candidate_id, state_version=c.state_version, actor_id=c.actor_id,
            target_ids=c.target_ids, option_ids=c.option_ids, destination=c.destination)
    engine, _ = _engine([])
    engine._apply_condition(engine.state.actors[ME], CONDITION, 'test:counterstrike', ME,
                            expires_on='START_OF_SELF_NEXT_TURN',
                            data={'option_id': 'counter', 'source_id': 'test:counterstrike', 'label': 'Counterstrike after a move',
                                  'trigger': 'TURN_STARTED', 'data': {}})
    held = next(c for c in engine.state.actors[ME].conditions.values() if c.condition_id == CONDITION)
    held.data['trigger'] = 'TURN_STARTED'
    engine.set_reaction_provider(lambda *args: pytest.fail('Ready gained a turn-boundary trigger'))
    candidate = next(c for c in engine.legal_candidates() if c.kind == 'END_TURN')
    engine.execute_intent(request(engine, candidate))
    assert engine.state.actors[ME].reaction_available
    assert held.instance_id in engine.state.actors[ME].conditions
