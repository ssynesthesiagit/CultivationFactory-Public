"""Selected optional Axes targets survive a real table commit and reload."""
import importlib.util
from pathlib import Path

import pytest

from combat.ext.attack_modifiers import CONDITION
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService

_spec = importlib.util.spec_from_file_location(
    "sweep_athletics_helpers", Path(__file__).with_name("test_review_sw-athletics.py"))
H = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(H)

ME, FOE, STRIKE = H.ME, H.FOE, H.STRIKE


@pytest.mark.parametrize('decline', [False, True])
def test_cleaving_arc_selected_second_target_table_commit_reload(tmp_path, decline):
    ids = [ME, FOE, 'actor:factory.r3i-near', 'actor:factory.r3i-chosen']
    sheets = [H._sheet(H.AXES, [H.HEWING, 'TAL_AXES_CLEAVING_ARC'], H.AXE_KIT)] + [
        H._sheet(None, [], H.AXE_KIT) for _ in ids[1:]]
    sheets[0]['ability_scores_and_statistics']['abilities'][0].update(score=70, modifier=30)
    for doc, actor_id in zip(sheets, ids):
        doc['identity']['display_name'] = actor_id.rsplit('.', 1)[-1]
    bundles = [compile_character(doc, actor_id=a, reaction_plan={'ask': True}) for doc, a in zip(sheets, ids)]
    combat = CombatService(H.ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(bundles, ids, {a: 'team:a' if a == ME else 'team:b' for a in ids},
        {a: {'x': x, 'y': y} for a, (x, y) in zip(ids, [(3, 6), (4, 6), (4, 5), (3, 5)])},
        combat.factory_arenas(include_retired=True)['battlefield:factory_pillar_arena'], [ME], ids[1:],
        control_modes={a: 'MANUAL' for a in ids}, match_seed='R3I-CLEAVE',
        display_name='R3i Cleave targets', maximum_rounds=5)['match_id']

    def act(cid, answers=()):
        menu = table.state(mid)['menu']
        return table.act(mid, cid, menu['decision_id'], menu['state_version'], 0, list(answers))

    for _ in ids:
        menu = table.state(mid)['menu']
        if menu['actor_id'] == ME:
            break
        assert act(menu['end_turn'])['status'] == 'COMMITTED'
    engine = combat._load_session(mid).engine
    before = engine.state.model_dump(mode='json')
    # Cleaving Arc is a captured on-hit rider (attack_modifiers): for a manual
    # seat the Bite + Cleaving Arc variant is not a legal candidate until its
    # toggle is saved, so the live shape is the base Bite attack drafted with
    # the Cleaving Arc on/option/payment settings (the Void Needle pattern).
    state = table.state(mid)
    menu = state['menu']
    base = next(g['source_definition_id'] for g in menu['actions'] if g['label'] == STRIKE + 'Bite')

    def setting(slot, label):
        return next(spec['source'] for spec in menu['composition'].values()
                    if len(spec['key']) > 1 and spec['key'][1] == base and spec['key'][-1] == slot
                    and spec['label'].startswith(f'Cleaving Arc: {label}'))

    sources = [setting('on', 'Cleaving Arc'), setting('option', 'Cleaving Arc'), setting('payment', '1 Stamina')]
    payload = dict(actor_id=ME, decision_id=menu['decision_id'], state_version=menu['state_version'],
                   source_definition_id=base, sources=sources, request_id='r3i-cleave-draft')
    previewed = table.preview_composition(mid, payload)['menu']
    candidate_id = next(o['candidate_id'] for g in previewed['actions'] if g['source_definition_id'] == base
                        for o in g['options'] if o.get('target_ids') == [FOE])
    result = table.commit_composition(mid, payload, candidate_id, state['last_sequence'], [])
    assert result['status'] == 'REACTION_REQUIRED'
    prompt = result['reaction']
    assert prompt['context']['reaction_source_id'] == 'choice:needle.second_attack'
    assert {o['id'] for o in prompt['choice']['options']} == set(ids[2:])
    # The pause commits no combat: the draft's rider settings ride an
    # attack_modifiers toggle condition, so drop that one condition and
    # require the rest of the actor state to match the pre-draft state.
    # The condition application appends a journal event, so top-level
    # event bookkeeping (event_sequence) legitimately advances.
    paused = combat._load_session(mid).engine.state
    for actor in paused.actors.values():
        actor.conditions = {k: c for k, c in actor.conditions.items()
                            if c.condition_id != CONDITION}
    assert paused.model_dump(mode='json')['actors'] == before['actors']
    answer = {**prompt['context'], 'selection': 'DECLINE' if decline else 'USE',
              'option_ids': [] if decline else [ids[-1]]}
    assert table.commit_composition(mid, payload, candidate_id, state['last_sequence'], [answer])['status'] == 'COMMITTED'
    loaded = CombatService(H.ROOT, tmp_path)._load_session(mid)
    targets = [e.target_ids for e in loaded.engine.events if e.event_type == 'ATTACK_ROLLED']
    assert targets == [(FOE,)] + ([] if decline else [(ids[-1],)])
    assert loaded.engine.state.actors[ids[2]].current_hp == before['actors'][ids[2]]['current_hp']
    assert loaded.mechanical.replay()['status'] == 'PASS'
