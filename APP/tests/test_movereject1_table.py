"""Movement quotes survive real table commits and cold reloads."""
from tests.table_act_support import menu_aim
import random

import pytest

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ConditionInstance
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.factory_character_support import factory_match
from tests.h1_support import ROOT, sheet
from tests.persistence_support import replays

OWNER, ENEMY = 'actor:factory.move-owner', 'actor:factory.move-enemy'


def commit(table, mid, cid, move=None):
    state = table.state(mid)
    menu = state['menu']
    answers = []
    for _ in range(20):
        if move is None:
            result = table.act(mid, cid, menu['decision_id'], menu['state_version'], 0, answers, **menu_aim(menu, cid))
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
    battlefield = combat.factory_arena('battlefield:factory_pillar_arena', include_retired=True)
    talents = ['BEASTMASTERY_BASE_TAMER_PACKAGE'] if kind == 'summon' else []
    bundles = (compile_character(sheet(talents), actor_id=OWNER, summon_plan={'beasts': ['wolf']}), compile_character(sheet([]), actor_id=ENEMY))
    session = combat.persistence.create_match(match_seed='MOVEREJECT-TABLE-'+kind, typed_bundles=bundles,
        battlefield=battlefield, roster_setup={'primary_actor_ids': [OWNER, ENEMY],
            'team_by_actor': {OWNER: 'team:factory', ENEMY: 'team:opponents'},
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
    chosen = rng.sample(moves, min(4, len(moves)))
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
        assert replays(loaded)


def test_a_fight_opens_as_its_last_step_left_it(tmp_path, monkeypatch):
    """Every step keeps the state it ended in, and opening the fight takes that one: worked out again from the events it
    took longer as the fight grew, and whatever no event tells (which way a shield is turned) was lost."""
    combat = CombatService(ROOT, tmp_path)
    battlefield = combat.factory_arena('battlefield:factory_pillar_arena', include_retired=True)
    bundles = (compile_character(sheet([]), actor_id=OWNER), compile_character(sheet([]), actor_id=ENEMY))
    session = combat.persistence.create_match(match_seed='MOVECOMMIT-SNAPSHOT-LOAD', typed_bundles=bundles,
        battlefield=battlefield, roster_setup={'primary_actor_ids': [OWNER, ENEMY],
            'team_by_actor': {OWNER: 'team:factory', ENEMY: 'team:opponents'},
            'starting_positions': {OWNER: {'x': 2, 'y': 7}, ENEMY: {'x': 17, 'y': 7}}})
    mid = session.match_id
    for who in (OWNER, ENEMY):
        combat.set_controller_mode(mid, actor_id=who, controller_mode='MANUAL')
    table = TabletopService(combat, tmp_path)
    for _ in range(3):
        state = table.state(mid)
        commit(table, mid, state['menu']['end_turn'])
    before = combat._load_session(mid)
    cold = CombatService(ROOT, tmp_path)
    applied = []
    original = cold.persistence.reducer.apply_events_in_place

    def counting(state, events):
        applied.append(1)
        return original(state, events)

    monkeypatch.setattr(cold.persistence.reducer, 'apply_events_in_place', counting)
    loaded = cold._load_session(mid)
    assert loaded.engine.state == before.engine.state and not applied


def test_effects_keep_their_order_through_a_save(tmp_path):
    """Who answers first follows the order in which effects came into being, so a reloaded fight must keep it."""
    combat = CombatService(ROOT, tmp_path)
    session = factory_match(combat.persistence, 'EFFECT-ORDER')
    engine = session.engine
    actor = engine.state.actors[engine.state.current_actor_id]
    for name in ('zeal', 'anger'):
        actor.conditions[name] = ConditionInstance(instance_id=name, condition_id='test', source_definition_id='test',
                                                   source_actor_id=actor.entity_id, target_id=actor.entity_id, applied_sequence=1)
    session.store.write_snapshot(engine.state, commanded_cui_this_turn=False, journal_record_sequence=1)
    saved = session.store.latest_snapshot(1).state.actors[actor.entity_id].conditions
    assert [name for name in saved if name in ('zeal', 'anger')] == ['zeal', 'anger']
