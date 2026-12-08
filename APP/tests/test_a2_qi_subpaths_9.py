"""Shipped Qi Subpath effects via table commits, session execute_intent and cold replay."""
import pytest
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests import r1i_service_support as s

DUST = 'tianxia.subpath.qi.dust_cultivator.feature.'


def cold(tmp_path, mid):
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.verify()['status'] == 'PASS'
    assert session.mechanical.replay()['status'] == 'PASS'
    return session.engine











MASON='tianxia.subpath.qi.mason_cultivator.feature.emergency_repairs'


def mason_fixture(monkeypatch,tmp_path,wall_damage=40):
    from combat.tabletop import normalize_map,to_battlefield
    from combat.canonical import canonical_sha256
    original=CombatService.factory_arenas
    def arenas(self,*args,**kwargs):
        result=original(self,*args,**kwargs)
        result['battlefield:factory_pillar_arena']=to_battlefield(normalize_map({
            'display_name':'Repair yard','width_squares':20,'height_squares':14,'walls':[],
            'objects':[{'id':1,'kind':'wall_section','x':4,'y':6,'hp':100,'ac':17,'threshold':0,'blocks':False}]}))
        return result
    monkeypatch.setattr(CombatService,'factory_arenas',arenas)
    def add(bundles):
        for b in bundles:
            action={'source_definition_id':'test:mason.damage.'+b['actor_id'],'display_name':'Chip the wall',
                'owner_id':b['actor_id'],'economy':'NONE','resolution_kind':'TYPED','target_kind':'OBJECT','range_ft':60,
                'parameters':{'free_primary':True,'typed':{'source':'test:mason.damage','numbers':{},'duration':{'kind':'instant'},
                    'effects':[{'type':'object_damage','flat':wall_damage,'damage_types':['force']}]}}}
            b['action_catalog'].append(action);b['actor_template']['action_ids'].append(action['source_definition_id'])
            probe={**action,'source_definition_id':'test:mason.brace.'+b['actor_id'], 'display_name':'Brace test','target_kind':'ANY_CREATURE',
                'parameters':{'free_primary':True,'typed':{'source':'test:mason.brace','numbers':{'save_dc':50},'duration':{'kind':'instant'},
                    'effects':[{'type':'save','applies_to':'target','ability':'str','on_fail':[{'type':'condition','condition':'prone','applies_to':'target'}]}]}}}
            b['action_catalog'].append(probe);b['actor_template']['action_ids'].append(probe['source_definition_id'])
            chip={**action,'source_definition_id':'test:mason.chip_creature.'+b['actor_id'],
                'display_name':'Chip a creature','target_kind':'ANY_CREATURE',
                'parameters':{'free_primary':True,'typed':{'source':'test:mason.chip_creature','numbers':{},'duration':{'kind':'instant'},
                    'effects':[{'type':'damage','applies_to':'target','flat':40,'damage_types':['force']}]}}}
            b['action_catalog'].append(chip);b['actor_template']['action_ids'].append(chip['source_definition_id'])
            b.pop('bundle_sha256',None);b['bundle_sha256']=canonical_sha256(b)
    return s.fixture(tmp_path,[MASON],allies=(s.SECOND,),positions={s.OWNER:{'x':3,'y':6},s.FOE:{'x':3,'y':7},s.SECOND:{'x':4,'y':7}},bundle_transform=add,second_talents=(MASON,))






















def test_other_casters_dust_cloud_does_not_penalize_choking_save(tmp_path):
    combat,table,mid,send,commit=s.fixture(tmp_path,[DUST+'choking_dust'],foe_talents=[DUST+'dust_cloud'],wide=True)
    commit(table.state(mid)['menu']['end_turn'])
    while table.state(mid)['menu']['actor_id']!=s.FOE:commit(table.state(mid)['menu']['end_turn'])
    s.place(table,mid,'Dust Cloud',{'x':4,'y':6})
    while table.state(mid)['menu']['actor_id']!=s.OWNER:commit(table.state(mid)['menu']['end_turn'])
    commit(s.candidate(table,mid,'Choking Dust: Choking Mode',s.FOE));engine=cold(tmp_path,mid)
    assert not any(e.event_type=='DAMAGE_ROLLED' and 'DUST_CLOUD_PENALTY' in str(e.payload.get('reason')) for e in engine.events)
