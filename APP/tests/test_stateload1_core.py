"""Synthetic table checkpoint/cache and phone DOM regressions; no live data/model."""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate5_service import CombatService
from combat.tabletop import normalize_map, to_battlefield
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.stateload1_node_support import require_runtime_assets

ME = 'actor:factory.a0000000-0000-4000-8000-000000000001'
FOE = 'actor:factory.a0000000-0000-4000-8000-000000000002'


def execute(session, candidate):
    return session.mechanical.execute_intent(ActionIntent(intent_id=f'stateload-{session.engine.state.state_version}',
        decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
        state_version=candidate.state_version, actor_id=candidate.actor_id,
        target_ids=candidate.target_ids, destination=candidate.destination, option_ids=candidate.option_ids))


def setup(tmp_path):
    document = sheet([], cl=1)
    combat = CombatService(ROOT, tmp_path)
    arena = to_battlefield(normalize_map({'display_name': 'Snapshot courtyard', 'width_squares': 12,
        'height_squares': 12, 'objects': [{'id': 1, 'kind': 'door', 'name': 'Wooden door',
            'x': 4, 'y': 6, 'interaction': 'simple_door', 'door_open': 0,
            'door_locked': 0, 'door_jammed': 0}]}))
    bundles = [compile_character(document, actor_id=actor) for actor in (ME, FOE)]
    mid = combat._finish_factory_match(bundles, [ME, FOE], {ME:'team:a', FOE:'team:b'},
        {ME:{'x':3,'y':6}, FOE:{'x':6,'y':6}}, arena, [ME], [FOE],
        control_modes={ME:'MANUAL',FOE:'MANUAL'}, match_seed='STATELOAD1',
        display_name='Snapshot courtyard', maximum_rounds=5)['match_id']
    session = combat._load_session(mid)
    if session.engine.state.current_actor_id != ME:
        execute(session, next(c for c in session.engine.legal_candidates() if c.kind == 'END_TURN'))
    return combat, session


def test_checkpoint_suffix_matches_full_load(tmp_path, monkeypatch):
    combat, session = setup(tmp_path)
    checkpoint = session.mechanical.explicit_snapshot()
    before = session.engine.state.state_version
    execute(session, next(c for c in session.engine.legal_candidates() if c.kind == 'END_TURN'))
    table = TabletopService(combat, tmp_path)
    expected = table.state(session.match_id, fog=True, include_menu=False)
    actual = combat.read_presentation_session(session.match_id)
    assert actual.__class__.__name__ == 'PresentationSession'
    assert actual.engine.state.state_version > before
    assert actual.engine.state.model_dump(mode='json') == session.engine.state.model_dump(mode='json')
    monkeypatch.setattr(combat, 'read_presentation_session', combat._load_session)
    table._state_reuse._entries.clear()
    table._state_reuse._bytes = 0
    assert json.dumps(table.state(session.match_id, fog=True, include_menu=False), sort_keys=True) == json.dumps(expected, sort_keys=True)


def test_compact_cache_is_copied_bounded_and_invalidated_by_inputs_and_viewers(tmp_path):
    from combat.table_state_cache import StateReuse
    source, data = tmp_path / 'source', tmp_path / 'data'
    (source / 'combat').mkdir(parents=True)
    directory = data / 'match'
    directory.mkdir(parents=True)
    journal = directory / 'Journal.ndjson'
    journal.write_text('first')
    combat = SimpleNamespace(_match_dir=lambda mid: directory, _fingerprint=lambda mid: journal.read_text())
    reuse = StateReuse(per_match=8)
    inputs = lambda: (combat._fingerprint('fight'),)
    built = {'count': 0}

    def build_for(key):
        def build():
            built['count'] += 1
            return {'presentation': {'round': 1}, 'key': list(key)}
        return build

    key = ('fight', True, 'own', ('player',))
    first = reuse.read(key, build_for(key), inputs)
    first['presentation']['round'] = 99
    again = reuse.read(key, build_for(key), inputs)
    assert again['presentation']['round'] == 1
    assert built['count'] == 1
    reuse.read(('fight', False, 'own', ('player',)), build_for(key), inputs)
    reuse.read(('fight', True, 'own', ('other',)), build_for(key), inputs)
    assert built['count'] == 3
    journal.write_text('second')
    reuse.read(key, build_for(key), inputs)
    assert built['count'] == 4
    for index in range(12):
        reuse.read(('fight', index), build_for(('fight', index)), inputs)
    assert len([k for k in reuse._entries if k[0] == 'fight']) <= 8


def test_phone_paints_before_its_deferred_menu_and_ignores_late_reads(capsys):
    require_runtime_assets()
    result = subprocess.run(['node', '--test', '--test-isolation=none', '--test-reporter=tap',
        str(Path(__file__).with_name('stateload1.test.mjs'))], capture_output=True, text=True, timeout=120)
    with capsys.disabled():
        print(result.stdout)
    assert result.returncode == 0, result.stdout + result.stderr
