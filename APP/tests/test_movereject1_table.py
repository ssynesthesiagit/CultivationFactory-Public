"""Movement quotes survive real table commits and cold reloads."""
import random

import pytest

from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet

OWNER, ENEMY = 'actor:factory.move-owner', 'actor:factory.move-enemy'


def commit(table, mid, cid, move=None):
    state = table.state(mid)
    menu = state['menu']
    answers = []
    for _ in range(20):
        if move is None:
            result = table.act(mid, cid, menu['decision_id'], menu['state_version'], 0, answers)
        else:
            result = table.commit_move_path(mid, cid, menu['decision_id'], menu['state_version'],
                menu['actor_id'], move['path'], 0, move.get('movement_mode', 'walk'), answers)
        if result['status'] == 'COMMITTED':
            return result
        assert result['status'] == 'REACTION_REQUIRED', result
        answers.append({**result['reaction']['context'], 'selection': 'DECLINE', 'option_ids': []})
    pytest.fail('too many reaction prompts')


# 'fly' removed (MAINREDMUSE2): Wind-Borne Body's fly grant lived in the stripped
# altitude_abilities add-on (reference/addons/combat/ext/altitude_abilities.py),
# so Gather Current commits no fly-speed condition on main. Accepted STRIPALL debt.
@pytest.mark.parametrize('kind', ['walk', 'summon'])
@pytest.mark.parametrize('submission', ['candidate', 'waypoints'])
def test_menu_move_commit_reload(tmp_path, kind, submission):
    combat = CombatService(ROOT, tmp_path)
    # The shipped rule arenas are retired from new-fight listings (5d931ad4ab);
    # fixture writers opt into historical geometry, as the sibling table
    # harnesses do. The old 'ruined-spirit-shrine' key is not a shipped arena.
    battlefield = combat.factory_arenas(include_retired=True)['battlefield:factory_pillar_arena']
    talents = ['BEASTMASTERY_BASE_TAMER_PACKAGE'] if kind == 'summon' else []
    bundles = (compile_character(sheet(talents), actor_id=OWNER, summon_plan={'beasts': ['wolf']}), compile_character(sheet([]), actor_id=ENEMY))
    session = combat.persistence.create_match(match_seed='MOVEREJECT-TABLE-'+kind, typed_bundles=bundles,
        battlefield=battlefield, roster_setup={'primary_actor_ids': [OWNER, ENEMY],
            'team_by_actor': {OWNER: 'team:a', ENEMY: 'team:b'},
            'starting_positions': {OWNER: {'x': 2, 'y': 7}, ENEMY: {'x': 17, 'y': 7}}})
    mid = session.match_id
    for who in (OWNER, ENEMY):
        combat.set_controller_mode(mid, actor_id=who, controller_mode='MANUAL')
    table = TabletopService(combat, tmp_path)
    who = OWNER
    if kind == 'summon':
        who = next(a.entity_id for a in session.engine.state.actors.values()
                   if a.summon and '.beast0.wolf.' in a.entity_id)
    for _ in range(8):
        state = table.state(mid)
        if state['menu']['actor_id'] == who:
            break
        commit(table, mid, state['menu']['end_turn'])
    assert table.state(mid)['menu']['actor_id'] == who
    state = table.state(mid)
    moves = state['menu']['moves']
    assert moves
    rng = random.Random('MOVEREJECT-'+kind)
    chosen = rng.sample(moves, min(16, len(moves)))
    match_dir = combat._load_session(mid).store.match_dir
    snapshot = {p.relative_to(match_dir): p.read_bytes() for p in match_dir.rglob('*') if p.is_file() and 'lock' not in p.name.lower()}
    for move in chosen:
        for p in match_dir.rglob('*'):
            if p.is_file() and 'lock' not in p.name.lower() and p.relative_to(match_dir) not in snapshot:
                p.unlink()
        for relative, content in snapshot.items():
            (match_dir / relative).parent.mkdir(parents=True, exist_ok=True)
            (match_dir / relative).write_bytes(content)
        combat = CombatService(ROOT, tmp_path)
        table = TabletopService(combat, tmp_path)
        try:
            result = commit(table, mid, move['candidate_id'], move if submission == 'waypoints' else None)
        except Exception as exc:
            diagnostic = getattr(exc, 'diagnostic', None)
            pytest.fail(f'{kind}: {move!r}: {getattr(diagnostic, "code", None)}; '
                        f'details={getattr(diagnostic, "details", None)!r}; {exc}')
        assert result['status'] == 'COMMITTED'
        loaded = CombatService(ROOT, tmp_path)._load_session(mid)
        assert any(e.event_type == 'MOVEMENT_COMMITTED' and e.actor_id == who for e in loaded.engine.events)
        assert loaded.mechanical.replay()['status'] == 'PASS'


def test_route_commit_rebuilds_quoted_route_without_regenerating_clicked_row(tmp_path, monkeypatch):
    """MOVECOMMIT1: a movement-path commit rebuilds its route-bound candidate
    from the quoted waypoints; it must not first regenerate the clicked menu
    row, which enumerates the whole movement space a second time per click
    (the preview already enumerated it once)."""
    combat = CombatService(ROOT, tmp_path)
    battlefield = combat.factory_arenas(include_retired=True)['battlefield:factory_pillar_arena']
    bundles = (compile_character(sheet([]), actor_id=OWNER), compile_character(sheet([]), actor_id=ENEMY))
    session = combat.persistence.create_match(match_seed='MOVECOMMIT-ROUTE-SKIP', typed_bundles=bundles,
        battlefield=battlefield, roster_setup={'primary_actor_ids': [OWNER, ENEMY],
            'team_by_actor': {OWNER: 'team:a', ENEMY: 'team:b'},
            'starting_positions': {OWNER: {'x': 2, 'y': 7}, ENEMY: {'x': 17, 'y': 7}}})
    mid = session.match_id
    for who in (OWNER, ENEMY):
        combat.set_controller_mode(mid, actor_id=who, controller_mode='MANUAL')
    table = TabletopService(combat, tmp_path)
    for _ in range(8):
        state = table.state(mid)
        if state['menu']['actor_id'] == OWNER:
            break
        commit(table, mid, state['menu']['end_turn'])
    menu = table.state(mid)['menu']
    assert menu['actor_id'] == OWNER
    # The menu interleaves modes (walk, climb, jump, jump_down) in candidate
    # order, so the first route row need not be a walk row; previewing its
    # destination as 'walk' raises TABLETOP_ROUTE_INVALID when that square is
    # only offered in another mode. Quote a walk row in its own mode instead.
    walk_moves = [m for m in menu['moves'] if m.get('path') and len(m['path']) >= 2
                  and m.get('movement_mode', 'walk') == 'walk']
    assert walk_moves
    move = walk_moves[0]
    quote = table.preview_destination(mid, menu['decision_id'], menu['state_version'],
                                      menu['actor_id'], move['path'][-1], 'walk')
    calls = []
    original = combat._candidate_for_click

    def counting(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(combat, '_candidate_for_click', counting)
    # Count only the commit call itself: the shared commit() helper reads
    # table.state(mid) first, and a state read must not be charged to the
    # click. The decision/version captured above still bind the commit (and
    # any reaction continuation, which replays the same request).
    answers = []
    result = None
    for _ in range(20):
        result = table.commit_move_path(mid, quote['candidate']['candidate_id'],
            menu['decision_id'], menu['state_version'], menu['actor_id'],
            quote['candidate']['canonical_path'], 0, 'walk', answers)
        if result['status'] == 'COMMITTED':
            break
        assert result['status'] == 'REACTION_REQUIRED', result
        answers.append({**result['reaction']['context'], 'selection': 'DECLINE', 'option_ids': []})
    assert result['status'] == 'COMMITTED'
    assert calls == []
    loaded = combat._load_session(mid)
    arrived = loaded.engine.state.actors[OWNER].position
    destination = quote['candidate']['destination']
    # Position omits z=0 from its JSON (gate2_runtime_models), so a ground
    # destination carries no 'z' key; ground means 0.
    assert (arrived.x, arrived.y, arrived.z) == (destination['x'], destination['y'], destination.get('z', 0))


def test_cold_load_replays_only_commits_after_latest_snapshot(tmp_path, monkeypatch):
    """MOVECOMMIT1F2: a cold load replays only the commits after the latest
    validated checkpoint; replaying from genesis re-hashes the whole state
    after every commit, so every table read slows as the fight grows."""
    combat = CombatService(ROOT, tmp_path)
    battlefield = combat.factory_arenas(include_retired=True)['battlefield:factory_pillar_arena']
    bundles = (compile_character(sheet([]), actor_id=OWNER), compile_character(sheet([]), actor_id=ENEMY))
    session = combat.persistence.create_match(match_seed='MOVECOMMIT-SNAPSHOT-LOAD', typed_bundles=bundles,
        battlefield=battlefield, roster_setup={'primary_actor_ids': [OWNER, ENEMY],
            'team_by_actor': {OWNER: 'team:a', ENEMY: 'team:b'},
            'starting_positions': {OWNER: {'x': 2, 'y': 7}, ENEMY: {'x': 17, 'y': 7}}})
    mid = session.match_id
    for who in (OWNER, ENEMY):
        combat.set_controller_mode(mid, actor_id=who, controller_mode='MANUAL')
    table = TabletopService(combat, tmp_path)
    for _ in range(14):
        state = table.state(mid)
        commit(table, mid, state['menu']['end_turn'])
    match_dir = combat._match_dir(mid)
    assert list((match_dir / 'Snapshots').glob('Snapshot_*.json'))
    before = combat._load_session(mid)
    expected_version = before.engine.state.state_version
    total_commits = sum(1 for row in before.mechanical._records if row['record_type'] == 'COMMIT')
    assert total_commits >= 10
    cold = CombatService(ROOT, tmp_path)
    applied = []
    original = cold.persistence.reducer.apply_events_in_place

    def counting(state, events):
        applied.append(1)
        return original(state, events)

    monkeypatch.setattr(cold.persistence.reducer, 'apply_events_in_place', counting)
    loaded = cold._load_session(mid)
    assert loaded.engine.state.state_version == expected_version
    assert len(applied) < total_commits


def test_deferred_commit_builds_acknowledgement_before_warming_next_menu(tmp_path, monkeypatch):
    """MOVECOMMIT1F2: the background menu warm contributes nothing to the
    commit acknowledgement, so it starts only after that answer (and its fog
    projection) is built instead of contending with it."""
    combat = CombatService(ROOT, tmp_path)
    battlefield = combat.factory_arenas(include_retired=True)['battlefield:factory_pillar_arena']
    bundles = (compile_character(sheet([]), actor_id=OWNER), compile_character(sheet([]), actor_id=ENEMY))
    session = combat.persistence.create_match(match_seed='MOVECOMMIT-WARMORDER', typed_bundles=bundles,
        battlefield=battlefield, roster_setup={'primary_actor_ids': [OWNER, ENEMY],
            'team_by_actor': {OWNER: 'team:a', ENEMY: 'team:b'},
            'starting_positions': {OWNER: {'x': 2, 'y': 7}, ENEMY: {'x': 17, 'y': 7}}})
    mid = session.match_id
    for who in (OWNER, ENEMY):
        combat.set_controller_mode(mid, actor_id=who, controller_mode='MANUAL')
    table = TabletopService(combat, tmp_path)
    for _ in range(8):
        state = table.state(mid)
        if state['menu']['actor_id'] == OWNER:
            break
        commit(table, mid, state['menu']['end_turn'])
    menu = table.state(mid)['menu']
    assert menu['actor_id'] == OWNER
    calls = []
    original_fog = table._fog_perception

    def counting_fog(*args, **kwargs):
        calls.append('fog')
        return original_fog(*args, **kwargs)

    original_prepare = table._prepare_committed_menu

    def counting_prepare(*args, **kwargs):
        calls.append('prepare')
        return original_prepare(*args, **kwargs)

    monkeypatch.setattr(table, '_fog_perception', counting_fog)
    monkeypatch.setattr(table, '_prepare_committed_menu', counting_prepare)
    answers = []
    result = None
    for _ in range(20):
        result = table.act(mid, menu['end_turn'], menu['decision_id'], menu['state_version'], 0, answers,
                           defer_menu=True)
        if result['status'] == 'COMMITTED':
            break
        assert result['status'] == 'REACTION_REQUIRED', result
        answers.append({**result['reaction']['context'], 'selection': 'DECLINE', 'option_ids': []})
    assert result['status'] == 'COMMITTED'
    assert 'prepare' in calls
    assert calls.index('fog') < calls.index('prepare')
