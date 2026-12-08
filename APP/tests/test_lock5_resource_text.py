"""Resource denial is readable in the actual history feed."""
import pytest

from combat.history_feed import format_history_feed
from combat.gate5_service import CombatService
from tests.dark_duel_support import _engine, ME
from tests.test_lock_choices import install
from tests.test_lock2_persistence import ROOT, table_match, act


@pytest.mark.parametrize('resource,label', [
    ('resource:core.stamina', 'Stamina'), ('resource:core.qi', 'Qi'),
    ('resource:core.cp', 'Cultivation Points (CP)'), ('resource:focus', 'Focus'),
    ('resource:named.thunder_charge', 'Thunder Charge')])
def test_denial_message_uses_player_names(monkeypatch, resource, label):
    from combat import typed_executor
    engine, _ = _engine([])
    monkeypatch.setattr(typed_executor, 'CP_POOLS', frozenset({resource}))
    actor0 = engine.state.actors[ME]
    engine._apply_condition(actor0, 'condition:typed.no_cp_regain', 'test:no-gain', ME, expires_on='UNTIL_REMOVED')
    actor = engine.state.actors[ME]
    actor.resources[resource] = 0
    actor.resource_maximums[resource] = 4
    engine._gain_resource(actor, resource, 2, 'test:gain')
    event = engine.events[-1]
    expected = f'{actor.display_name} cannot regain {label} right now: 2 not regained.'
    assert event.payload['rider'] == expected
    feed = format_history_feed([event.model_dump(mode='json')], [], pre_state=None, post_state={},
        actor_names={ME: actor.display_name}, definition_names={})
    assert any(expected in str(row) for row in feed)
    assert 'Not automated' not in str(feed)
    assert actor.resources[resource] == 0


def test_denial_at_table_survives_reload_and_uses_stamina(monkeypatch, tmp_path):
    from tests.test_tabletop_hunt6 import on_hold
    def gain(engine):
        actor = engine.state.actors[engine.state.current_actor_id]
        engine._apply_condition(actor, 'condition:typed.no_cp_regain', 'test:no-gain', actor.entity_id, expires_on='UNTIL_REMOVED')
        engine._gain_resource(actor, 'resource:core.stamina', 1, 'test:gain')
    on_hold(monkeypatch, gain)
    from combat import typed_executor
    _engine0, _ = _engine([])
    monkeypatch.setattr(typed_executor, 'CP_POOLS', frozenset({'resource:core.stamina'}))
    service, table, mid = table_match(tmp_path)
    assert act(table, mid, 'system:combat.hold_position')['status'] == 'COMMITTED'
    assert 'cannot regain Stamina' in str(table.events(mid, 0)['events'])
    assert 'cannot regain resource:' not in str(table.events(mid, 0)['events'])
    assert CombatService(ROOT, tmp_path)._load_session(mid).verify()['status'] == 'PASS'
