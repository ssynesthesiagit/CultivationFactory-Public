"""Terminal summaries reuse the replay performed by strict verification."""
from pathlib import Path

import pytest

from combat.gate5_service import CombatService
from combat.diagnostics import CombatGate1Error
from tests.persistence_support import end_turn as _step

ROOT = Path(__file__).resolve().parents[1]


def completed(tmp_path):
    service = CombatService(ROOT, tmp_path)
    view = service.create_match(encounter_id=service.catalog()['encounters'][0]['stable_id'],
        display_name='Terminal summary control', match_seed='lock4-summary', control_modes={}, maximum_rounds=1)
    session = service._load_session(view['match_id'])
    while session.engine.state.terminal_result is None:
        _step(session)
    return service, session


def test_summary_runs_one_strict_replay_and_preserves_the_summary_bytes(tmp_path, monkeypatch):
    service, session = completed(tmp_path)
    replay = session.mechanical.replay()
    expected = service.final_summary(session.match_id)
    path = session.store.match_dir / 'FinalSummary.json'
    before = path.read_bytes()
    # Hunt10b merge bb8f59ad intentionally caches verified terminal summaries
    # by exact input bytes (96078469). Use a cold service to prove the first
    # summary still performs one strict replay, then check unchanged reuse.
    service = CombatService(ROOT, tmp_path)
    original = session.mechanical.persistence._replay_from
    calls = []

    def count(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(session.mechanical.persistence, '_replay_from', count)
    # The table already holds the current session. Reusing it must still verify
    # the on-disk journal, rather than load and replay the same fight again.
    monkeypatch.setattr(service, '_load_session', lambda _: session)
    result = service.final_summary(session.match_id)
    assert len(calls) == 1, 'the same terminal journal was replayed twice'
    assert result == expected and path.read_bytes() == before
    assert result['replay'] == {k: replay[k] for k in ('status', 'canonical_state_sha256', 'terminal_result')}
    assert service.final_summary(session.match_id) == result
    assert len(calls) == 1, 'unchanged verified inputs should reuse the summary'
    assert path.read_bytes() == before


def test_summary_still_rejects_a_loaded_state_that_disagrees_with_the_journal(tmp_path, monkeypatch):
    service, session = completed(tmp_path)
    actor = next(a for a in session.engine.state.actors.values() if a.current_hp > 1)
    actor.current_hp -= 1
    monkeypatch.setattr(service, '_load_session', lambda _: session)
    with pytest.raises(CombatGate1Error) as caught:
        service.final_summary(session.match_id)
    assert caught.value.diagnostic.code == 'MATCH_REPLAY_FINAL_STATE_MISMATCH'


def test_summary_still_checks_controller_journal_sequence(tmp_path):
    service, session = completed(tmp_path)
    import json
    path = session.controller_journal_path
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[0]['record_sequence'] = 99
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    with pytest.raises(ValueError, match='CONTROLLER_JOURNAL_SEQUENCE_GAP'):
        service.final_summary(session.match_id)


