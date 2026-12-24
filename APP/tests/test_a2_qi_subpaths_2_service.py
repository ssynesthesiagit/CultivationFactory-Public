"""Printed Explosive Pill formulas through table commits and cold replay."""
import json
import zipfile
import pytest
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests import auto11_service_support as S
from tests.h1_support import ROOT, sheet
from tests.persistence_support import replays
PILL = 'tianxia.subpath.qi.alchemical_cultivator.feature.explosive_pill'
ME, ALLY, FOE = S.THIEF, S.ALLY, S.VICTIM
QI = 'resource:core.qi'


def fight(tmp_path, *, dc=30, cl=16, nonbreather=False, automatic=False, foe_position=(4,6)):
    ids = [ME, ALLY, FOE]
    docs = {who:sheet([PILL] if who == ME else [], cl=cl, dc=dc,
                      kit={'starting_kit':S.SWORD}) for who in ids}
    for who, doc in docs.items():
        doc['identity']['display_name'] = {ME:'Alchemist',ALLY:'Ally',FOE:'Enemy'}[who]
        doc['ability_scores_and_statistics']['hit_points']['maximum'] = 400
        if who == FOE and nonbreather:
            doc['identity']['physiology'] = {'breath_dependent':False}
        folder = tmp_path/'portable_characters'/who.removeprefix('actor:factory.')
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder/'current.zip','w') as archive:
            archive.writestr('Tianxia_Owner_Character_Sheet_v1.json',json.dumps(doc))
    bundles = [compile_character(docs[who],actor_id=who,reaction_plan={'ask':True}) for who in ids]
    svc = CombatService(ROOT,tmp_path)
    table = TabletopService(svc,tmp_path)
    arena = svc.factory_arena('battlefield:factory_pillar_arena', include_retired=True)
    modes = {who:'MANUAL' for who in ids}
    if automatic:
        modes[ME] = 'LOCAL_AUTO'
    mid = svc._finish_factory_match(bundles,ids,{ME:'team:a',ALLY:'team:a',FOE:'team:b'},
        {ME:{'x':3,'y':6},ALLY:{'x':4,'y':7},FOE:{'x':foe_position[0],'y':foe_position[1]}},arena,[ME],[ALLY,FOE],
        control_modes=modes,match_seed='A2GQISUB2',display_name='Field alchemy',maximum_rounds=10)['match_id']
    if not automatic:
        S.to_thief(table,mid)
    return svc,table,mid


def cold(svc,mid):
    other = CombatService(svc.source_root,svc.userdata_root)
    assert replays(other._load_session(mid))
    engine = S.engine(other,mid)
    assert engine.state.model_dump(mode='json') == S.engine(svc,mid).state.model_dump(mode='json')
    assert not any(e.source_definition_id == 'ext:combat.ext.qi_subpaths_2' for e in engine.events)
    return engine


def use(svc,table,mid,form,answer=None,aim=(4,6)):
    label = 'Explosive Pill: '+form+' Pill'
    engine = S.engine(svc,mid)
    candidate = next(c for c in engine.legal_candidates() if c.display_name.startswith(label+' at ')
                     and c.destination is not None and (c.destination.x,c.destination.y)==aim)
    response,prompts = S.play(table,mid,candidate.candidate_id,answer=answer)
    assert response['status'] == 'COMMITTED'
    return prompts


@pytest.mark.parametrize('form,kind,count,dc,cl', [('Flame','FIRE',6,30,16),('Frost','COLD',4,30,16),('Venom','POISON',4,30,16),
                                                  ('Impact','FORCE',4,30,16),('Frost','COLD',4,1,16),('Flame','FIRE',6,30,17)])
def test_damaging_formulas_resolve_each_creature_and_reload(tmp_path,form,kind,count,dc,cl):
    svc,table,mid = fight(tmp_path,dc=dc,cl=cl)
    before = cold(svc,mid)
    use(svc,table,mid,form)
    eng = cold(svc,mid)
    actor,ally,foe = [eng.state.actors[i] for i in (ME,ALLY,FOE)]
    assert actor.resources[QI] == 27
    assert actor.current_hp < before.state.actors[ME].current_hp
    assert ally.current_hp < before.state.actors[ALLY].current_hp
    assert foe.current_hp < before.state.actors[FOE].current_hp
    saves = [e for e in eng.events if e.event_type=='SAVE_ROLLED' and PILL in e.source_definition_id]
    assert len(saves)==3 and {e.actor_id for e in saves}=={ME,ALLY,FOE}
    success = next(e for e in saves if e.actor_id==FOE).payload['success']
    assert success == (dc==1)
    rolls = [r for r in eng.rolls if PILL in r.reason and r.reason.startswith('DAMAGE:')]
    assert len(rolls)==1 and rolls[0].expression == f'{count+(2 if cl>=17 else 0)}d6+0'
    hp_damage = before.state.actors[FOE].current_hp-foe.current_hp
    assert hp_damage == (rolls[0].total//2 if success else rolls[0].total)
    if form=='Frost':
        speed = [m for m in foe.modifiers.values() if m.target_field=='speed_ft']
        assert speed and speed[-1].value == (-5 if success else -15)
        assert speed[-1].expires_on == 'START_OF_SOURCE_NEXT_TURN'
    if form=='Venom':
        poison = [c for c in foe.conditions.values() if c.condition_id=='condition:typed.poisoned']
        assert bool(poison) == (not success)
        if poison:
            assert poison[0].expires_on == 'START_OF_SOURCE_NEXT_TURN'
    if form=='Impact':
        assert any(c.condition_id=='condition:typed.prone' for c in foe.conditions.values()) == (not success)
