"""Movement cards through real table commit/reload; Node runs the board renderer."""
import json
from pathlib import Path
import subprocess

import pytest

from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.test_lock2_persistence import act
from tests.test_tabletop_hunt6 import LEFT, RIGHT, HOLD, ROOT, table_fight, on_hold


def test_no_diagnostics_for_ai_or_missing_menu():
    from combat.movement_presentation import for_menu
    assert for_menu(object(), None, {}) is None
    assert for_menu(object(), {'manual': False}, {}) is None


def test_table_diagnostics_preserve_saved_bytes_and_ai_transaction(tmp_path, monkeypatch):
    """Query a saved synthetic fight, then compare its AI commit with an unqueried engine.

    Covers the real table boundary and a recorded local-AI transaction without
    opening historical/private saves. Every event, roll and state field counts.
    """
    from combat.canonical import canonical_bytes
    from combat.gate2_runtime_models import ActionIntent
    from combat.gate3_reducer import enrich_committed_events
    from combat import movement_presentation

    combat, table, mid = table_fight(tmp_path, [])
    match_dir = combat._match_dir(mid)

    def saved_bytes():
        return {str(path.relative_to(match_dir)): path.read_bytes()
                for path in match_dir.rglob('*') if path.is_file()}

    before = saved_bytes()
    manual = table.state(mid)['menu']
    assert manual['manual'] and manual['movement_explanation']['summary']['actor_id'] == LEFT
    fresh_combat = CombatService(ROOT, tmp_path)
    assert TabletopService(fresh_combat, tmp_path).state(mid)['menu'] == manual
    assert saved_bytes() == before

    combat.set_controller_mode(mid, actor_id=LEFT, controller_mode='LOCAL_AUTO')
    # This separate engine is loaded before the AI table queries, and never
    # receives a tooltip query. Re-execute the recorded intent on it below.
    baseline = CombatService(ROOT, tmp_path)._load_session(mid).engine
    event_start, roll_start = len(baseline.events), len(baseline.rolls)
    before = saved_bytes()

    def unexpected_diagnostics(*args, **kwargs):
        pytest.fail('An AI menu must not build manual movement diagnostics')

    with monkeypatch.context() as guard:
        guard.setattr(movement_presentation, 'for_menu', unexpected_diagnostics)
        ai_state = table.state(mid)
        ai_menu = ai_state['menu']
        assert not ai_menu['manual'] and 'movement_explanation' not in ai_menu
        fresh_combat = CombatService(ROOT, tmp_path)
        assert TabletopService(fresh_combat, tmp_path).state(mid)['menu'] == ai_menu
        assert saved_bytes() == before
    assert table.auto_step(mid, ai_state['last_sequence'])['status'] == 'COMMITTED'

    rows = [json.loads(line) for line in (match_dir / 'Journal.ndjson').read_text().splitlines()]
    prepare, committed = rows[-2:]
    assert prepare['record_type'] == 'PREPARE' and committed['record_type'] == 'COMMIT'
    assert prepare['transaction_id'] == committed['transaction_id']
    controller_rows = [json.loads(line) for line in
                       (match_dir / 'ControllerJournal.ndjson').read_text().splitlines()]
    decision = next(row['primary_decision_record'] for row in controller_rows
                    if row.get('intent_id') == prepare['intent']['intent_id'])
    assert decision['controller_id'] == 'controller:local_deterministic.gate4'
    assert decision['actor_id'] == LEFT
    assert decision['selected_candidate_id'] == prepare['intent']['candidate_id']
    baseline.execute_intent(ActionIntent.model_validate(prepare['intent']))
    actual_events = list(enrich_committed_events(baseline.events[event_start:], post_engine=baseline))
    actual_rolls = [roll.model_dump(mode='json') for roll in baseline.rolls[roll_start:]]
    assert canonical_bytes(actual_events) == canonical_bytes(committed['events'])
    assert canonical_bytes(actual_rolls) == canonical_bytes(committed['rolls'])
    reloaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert canonical_bytes(baseline.state.model_dump(mode='json')) == canonical_bytes(
        reloaded.engine.state.model_dump(mode='json'))
    assert reloaded.verify()['status'] == reloaded.mechanical.replay()['status'] == 'PASS'


