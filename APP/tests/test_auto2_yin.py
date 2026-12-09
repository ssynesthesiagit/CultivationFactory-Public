"""Yin second pass: table choices, session commits, cold reload and replay."""
import pytest
from combat.gate5_service import CombatService
from combat.typed_executor import bears_mark
from combat.typed_numbers import authority_mechanics
from tests.worker2_support import OWNER, ALLY, FOE, ROOT, fixture, candidate, act, settle

#: Since 10a286e2e (MGR-T15 Yin marks) a willing bearer is asked at every turn boundary whether to end the Waning Mark on
#: itself (printed: "A willing creature may end your Waning Mark on itself at any time, no Action required"). These tests'
#: bearers keep their marks, so passing turns answers that question with Pass.
KEEP_MARK = 'choice:needle.yin_mark_remove'


def turn(table, mid, actor):
    """Advance initiative like worker2_support.prompt_turn, keeping every Waning Mark (Pass on KEEP_MARK)."""
    for _ in range(200):
        menu = table.state(mid)['menu']
        if menu['actor_id'] == actor:
            return
        if 'end_turn' in menu:
            settle(table, mid, menu['end_turn'], {KEEP_MARK: None})
            continue
        answers = []
        for _ in range(20):
            result = table.auto_step(mid, 0, answers)
            if result['status'] != 'REACTION_REQUIRED':
                break
            prompt = result['reaction']
            keep = prompt['context']['reaction_source_id'] == KEEP_MARK
            first = not keep and prompt['context']['reaction_source_id'].startswith('choice:') and prompt.get('choice')
            answers.append({**prompt['context'], 'selection': 'USE' if first else 'DECLINE',
                            **({'option_ids': [prompt['choice']['options'][0]['id']]} if first else {})})
    raise AssertionError(f'no turn for {actor}')
from tests.test_carry import KIT

TWO = 'TAL_YIN_TWOFOLD_WANING'
PATIENT = 'TAL_YIN_PATIENT_MOON_METHOD'
MARK_THE_WANING = 'TAL_YIN_MARKING_A_CREATURE#mark_the_waning'
CHOICE = 'choice:needle.yin_twofold_targets'


def cold(combat, tmp_path, mid):
    before = combat._load_session(mid).engine.state.model_dump(mode='json')
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.engine.state.model_dump(mode='json') == before
    assert session.verify()['status'] == 'PASS'
    assert session.mechanical.replay()['status'] == 'PASS'
    return session.engine


def setup(tmp_path, talents, **kwargs):
    return fixture(tmp_path, [*talents, 'TAL_YIN_MARKED_ALLIES'], foe_kit={'starting_kit': KIT},
                   owner_ac=1, foe_position={'x': 3, 'y': 5}, **kwargs)


def test_twofold_requires_two_selected_creatures_and_commits_once(tmp_path):
    combat, table, mid = setup(tmp_path, [TWO], seed='YIN-A2-TWO')
    cid = candidate(combat, mid, 'Twofold Waning').candidate_id
    before = combat._load_session(mid).engine.state.model_dump(mode='json')
    first = act(table, mid, cid)
    assert first['status'] == 'REACTION_REQUIRED', first
    assert first['reaction']['context']['reaction_source_id'] == CHOICE
    assert first['reaction']['context']['reactor_id'] == OWNER
    assert 'two different' in str(first['reaction']).lower()
    assert first['reaction']['cost'] == '2 Qi'
    assert act(table, mid, cid)['reaction'] == first['reaction']
    assert combat._load_session(mid).engine.state.model_dump(mode='json') == before
    settle(table, mid, cid, {CHOICE: [FOE, ALLY], 'choice:willing.consent': 'accept'})
    engine = cold(combat, tmp_path, mid)
    assert all(bears_mark(engine.state.actors[a], OWNER, 'Waning Mark') for a in (FOE, ALLY))
    assert engine.state.actors[OWNER].resources['resource:core.qi'] == 98
    applied = [e for e in engine.events if e.event_type == 'CONDITION_APPLIED' and e.source_definition_id.endswith(TWO)
               and str(e.payload.get('condition_id', '')).startswith('condition:typed.mark.waning_mark.')]
    assert len(applied) == 2
    assert authority_mechanics()[TWO]['coverage'] == 'FULL'


@pytest.mark.parametrize('pick', ['extend', None])
def test_patient_expiry_off_turn_choice_reload_and_deadline(tmp_path, pick):
    combat, table, mid = setup(tmp_path, [PATIENT], seed='YIN-A2-PATIENT')
    settle(table, mid, candidate(combat, mid, 'Mark the Waning', target=FOE).candidate_id, choices={})
    turn(table, mid, FOE)
    turn(table, mid, OWNER)
    prompts = settle(table, mid, table.state(mid)['menu']['end_turn'],
                     choices={'choice:needle.yin_patient': pick})
    asked = [p for p in prompts if p['context']['reaction_source_id'] == 'choice:needle.yin_patient']
    assert len(asked) == 1
    assert asked[0]['context']['reactor_id'] == OWNER
    assert 'following turn' in str(asked[0]) and 'no action' in str(asked[0]).lower()
    engine = cold(combat, tmp_path, mid)
    assert bears_mark(engine.state.actors[FOE], OWNER, 'Waning Mark') == bool(pick)
    assert engine.state.actors[OWNER].resources['resource:core.qi'] == 100
    assert authority_mechanics()[MARK_THE_WANING]['coverage'] == 'FULL'
    assert authority_mechanics()[PATIENT]['coverage'] == 'FULL'
    if pick:
        turn(table, mid, OWNER)
        again = settle(table, mid, table.state(mid)['menu']['end_turn'], choices={})
        assert not any(p['context']['reaction_source_id'] == 'choice:needle.yin_patient' for p in again)
        assert not bears_mark(cold(combat, tmp_path, mid).state.actors[FOE], OWNER, 'Waning Mark')
