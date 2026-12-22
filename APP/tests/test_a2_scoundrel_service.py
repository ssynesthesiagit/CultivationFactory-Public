"""Printed Scoundrel area outcomes through accepted table intents and cold services."""
import pytest
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests import auto11_service_support as S

ABILITY = 'tianxia.talent.scoundrel.core_conceptual_robberies#everything_in_the_wrong_place'
LABEL = 'Everything in the Wrong Place'
TALENTS = ['TAL_SCOUNDREL_STEAL', 'TAL_SCOUNDREL_DIRTY_TRICK', ABILITY]


def cold(combat, mid):
    svc = CombatService(combat.source_root, combat.userdata_root)
    assert svc.replay(mid)['status'] == 'PASS'
    return S.engine(svc, mid)


def test_ai_wrong_place_affects_enemies_and_excludes_allies_in_range(tmp_path):
    from tests.r1i_service_support import force_ai_candidate
    combat, table, mid = S.fight(S.scratch(tmp_path), TALENTS, ally=True, rival=True, seed='A2SCOUNDRE-area-B')
    candidate = S.candidate(table, mid, LABEL)
    force_ai_candidate(combat, mid, S.THIEF, candidate)
    response = table.auto_step(mid, table.state(mid)['last_sequence'])
    assert response['status'] == 'COMMITTED', response
    engine = S.engine(combat, mid)
    saves = [e for e in engine.events if e.event_type == 'SAVE_ROLLED' and 'everything_in_the_wrong_place' in e.source_definition_id]
    assert {e.actor_id for e in saves} == {S.VICTIM,S.RIVAL}
    assert not engine.state.actors[S.ALLY].conditions
    assert not engine.state.actors[S.THIEF].conditions
    # Both fail, and the AI's choice for a failed save is the held item, which the GM settles.
    held = [e for e in engine.events if e.event_type == 'GM_RIDER' and 'everything_in_the_wrong_place' in e.source_definition_id]
    assert len(held) == 2
    assert engine.state.model_dump(mode='json') == cold(combat, mid).state.model_dump(mode='json')


def crowd(tmp_path):
    """Five visible enemies exceed the printed PB=4; all data is sealed before genesis."""
    import json, zipfile
    from combat.factory_compiler import compile_character
    ids = [S.THIEF, S.ALLY, *[S.VICTIM + str(i) for i in range(5)]]
    positions = [(3,6),(3,7),(4,6),(2,6),(3,5),(2,7),(4,7)]
    docs = {who: S._doc(TALENTS if who == S.THIEF else [], kit=S.PACK,
                       name='Thief' if who == S.THIEF else ('Ally' if who == S.ALLY else f'Enemy {i}'))
            for i,who in enumerate(ids)}
    for who,doc in docs.items():
        folder = tmp_path/'portable_characters'/who.removeprefix('actor:factory.')
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder/'current.zip','w') as archive:
            archive.writestr('Tianxia_Owner_Character_Sheet_v1.json',json.dumps(doc))
    bundles = [compile_character(docs[who],actor_id=who,reaction_plan={'ask':True} if who==S.THIEF else None) for who in ids]
    combat = CombatService(S.ROOT,tmp_path); table=TabletopService(combat,tmp_path)
    arena=combat.factory_arenas(include_retired=True)['battlefield:factory_pillar_arena']
    mid=combat._finish_factory_match(bundles,ids,
        {who:'team:a' if who in (S.THIEF,S.ALLY) else 'team:b' for who in ids},
        {who:{'x':x,'y':y} for who,(x,y) in zip(ids,positions)}, arena,
        [S.THIEF],[who for who in ids if who != S.THIEF],
        control_modes={who:'MANUAL' for who in ids},match_seed='A2SCOUNDRE-crowd',display_name='Scoundrel PB limit',maximum_rounds=10)['match_id']
    S.to_thief(table,mid)
    return combat,table,mid,ids[2:]


def test_player_and_ai_recipient_count_is_capped_by_proficiency(tmp_path):
    from tests.r1i_service_support import force_ai_candidate
    combat,table,mid,enemies=crowd(S.scratch(tmp_path))
    cid=S.candidate(table,mid,LABEL)
    response=S.act(table,mid,cid)
    assert response['status']=='REACTION_REQUIRED'
    prompt=response['reaction']
    assert prompt['context']['reaction_source_id']=='choice:needle.area_recipients'
    assert prompt['choice']['maximum']==4
    assert {o['id'] for o in prompt['choice']['options']}==set(enemies)
    # Finish the paused manual action, then test a separate automatic fight.
    answers = [{**prompt['context'], 'selection':'USE', 'option_ids':enemies[:4]}]
    for _ in range(20):
        committed = S.act(table,mid,cid,answers)
        if committed['status']=='COMMITTED':
            break
        assert committed['status']=='REACTION_REQUIRED'
        answers.append(S.answer_for(committed['reaction']))
    else:
        pytest.fail('Capped manual area did not commit')
    manual = cold(combat,mid)
    assert len([e for e in manual.events if e.event_type=='SAVE_ROLLED' and 'everything_in_the_wrong_place' in e.source_definition_id]) == 4
    combat,table,mid,enemies=crowd(S.scratch(tmp_path/'ai'))
    cid=S.candidate(table,mid,LABEL)
    force_ai_candidate(combat,mid,S.THIEF,cid)
    response=table.auto_step(mid,table.state(mid)['last_sequence'])
    assert response['status']=='COMMITTED',response
    engine=cold(combat,mid)
    saves=[e for e in engine.events if e.event_type=='SAVE_ROLLED' and 'everything_in_the_wrong_place' in e.source_definition_id]
    assert len(saves)==4 and len({e.actor_id for e in saves})==4
    assert {e.actor_id for e in saves} <= set(enemies)
    assert not engine.state.actors[S.ALLY].conditions
