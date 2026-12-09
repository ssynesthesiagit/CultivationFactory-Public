"""The accepted turn-ending intent owns choices throughout the turn transition."""
import pytest

from combat.control_flow import ControllerPause
from tests.dark_duel_support import ME, _engine, intent


@pytest.mark.parametrize('pause', [False, True])
def test_native_turn_start_has_advancing_intent_and_always_clears_it(monkeypatch, pause):
    from combat.ext import afflictions
    seen = []
    native_periodic = afflictions.periodic

    def start(engine, actor):
        native_periodic(engine, actor)
        if engine._active_intent is None:
            return
        assert engine._active_turn_advancing
        seen.append(engine._active_intent)
        if pause:
            raise ControllerPause('choose at turn start')

    monkeypatch.setattr(afflictions, 'periodic', start)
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


def test_ready_does_not_gain_new_turn_boundary_triggers():
    from combat.prepared_actions import CONDITION, PreparedOption
    engine, _ = _engine([], foe_at=(4, 6))
    actor = engine.state.actors[ME]
    option = PreparedOption(option_id='counter', source_id='test:counterstrike',
                            label='Counterstrike after a move', trigger='HOLD_POSITION_COMMITTED',
                            data={'damage': 3})
    engine._apply_condition(actor, CONDITION, option.source_id, ME,
                            expires_on='START_OF_SELF_NEXT_TURN', data=option.model_dump(mode='json'))
    held = next(c for c in actor.conditions.values() if c.condition_id == CONDITION)
    held.data['trigger'] = 'TURN_STARTED'
    engine.set_reaction_provider(lambda *args: pytest.fail('Ready gained a turn-boundary trigger'))
    engine.execute_intent(intent(engine))
    assert actor.reaction_available
    assert held.instance_id in actor.conditions
