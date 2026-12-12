"""Printed Scoundrel area outcomes through accepted table intents and cold services."""
import pytest
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from combat import carry as scoundrel_riders
from tests import auto11_service_support as S

ABILITY = 'TAL_SCOUNDREL_EVERYTHING_IN_THE_WRONG_PLACE'
TALENTS = ['TAL_SCOUNDREL_STEAL', 'TAL_SCOUNDREL_DIRTY_TRICK', ABILITY]


def cold(combat, mid):
    svc = CombatService(combat.source_root, combat.userdata_root)
    assert svc.replay(mid)['status'] == 'PASS'
    return S.engine(svc, mid)


def reply(result):
    def answer(prompt):
        source = prompt['context']['reaction_source_id']
        if source == 'choice:needle.area_recipients':
            return S.VICTIM
        if source in ('choice:needle.wrong_place_fail','choice:needle.wrong_place_success'):
            return result
        if source == 'choice:needle.wrong_place_object':
            return next(row['id'] for row in prompt['choice']['options'])
        if source.endswith('steal_spot'):
            # A destination farther than the old five-foot object radius.
            return 'cell:6,6'
        if source == 'choice:needle.subject_destination':
            return 'cell:6,6'
        return None
    return answer









def test_ai_wrong_place_affects_enemies_and_excludes_allies_in_range(tmp_path):
    from tests.r1i_service_support import force_ai_candidate
    combat, table, mid = S.fight(S.scratch(tmp_path), TALENTS, ally=True, rival=True, seed='A2SCOUNDRE-area-B')
    candidate = S.candidate(table, mid, 'EVERYTHING IN THE WRONG PLACE')
    force_ai_candidate(combat, mid, S.THIEF, candidate)
    response = table.auto_step(mid, table.state(mid)['last_sequence'])
    assert response['status'] == 'COMMITTED', response
    engine = S.engine(combat, mid)
    saves = [e for e in engine.events if e.event_type == 'SAVE_ROLLED' and 'EVERYTHING_IN_THE_WRONG_PLACE' in e.source_definition_id]
    assert {e.actor_id for e in saves} == {S.VICTIM,S.RIVAL}
    assert not engine.state.actors[S.ALLY].conditions
    assert not engine.state.actors[S.THIEF].conditions
    for who in (S.VICTIM,S.RIVAL):
        assert any(c.condition_id == 'condition:typed.prone' for c in engine.state.actors[who].conditions.values())
        assert not any(c.condition_id == 'condition:typed.reaction_denied' for c in engine.state.actors[who].conditions.values())
    assert engine.state.model_dump(mode='json') == cold(combat, mid).state.model_dump(mode='json')


def test_wrong_place_reaction_denial_ends_at_owners_next_turn_end(tmp_path):
    combat, table, mid = S.fight(S.scratch(tmp_path), TALENTS, ally=True, rival=True, seed='A2SCOUNDRE-area-B')
    S.play(table, mid, S.candidate(table, mid, 'EVERYTHING IN THE WRONG PLACE'), answer=reply('reactions'))
    def denied():
        return any(c.condition_id == 'condition:typed.reaction_denied' for c in cold(combat, mid).state.actors[S.VICTIM].conditions.values())
    assert denied()
    S.to_thief(table, mid, end_thief=True)
    assert denied(), 'It lasts through the start of the owners next turn'
    S.play(table, mid, table.state(mid)['menu']['end_turn'])
    assert not denied(), 'It ends at that turn end, not the targets boundary'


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
    cid=S.candidate(table,mid,'EVERYTHING IN THE WRONG PLACE')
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
    assert len([e for e in manual.events if e.event_type=='SAVE_ROLLED' and 'EVERYTHING_IN_THE_WRONG_PLACE' in e.source_definition_id]) == 4
    combat,table,mid,enemies=crowd(S.scratch(tmp_path/'ai'))
    cid=S.candidate(table,mid,'EVERYTHING IN THE WRONG PLACE')
    force_ai_candidate(combat,mid,S.THIEF,cid)
    response=table.auto_step(mid,table.state(mid)['last_sequence'])
    assert response['status']=='COMMITTED',response
    engine=cold(combat,mid)
    saves=[e for e in engine.events if e.event_type=='SAVE_ROLLED' and 'EVERYTHING_IN_THE_WRONG_PLACE' in e.source_definition_id]
    assert len(saves)==4 and len({e.actor_id for e in saves})==4
    assert {e.actor_id for e in saves} <= set(enemies)
    assert not engine.state.actors[S.ALLY].conditions




