"""Printed Sand mechanics through table execute_intent and cold service replay."""
import pytest
from tests.cw2_service_support import add_action, seal
from tests.worker2_support import OWNER, ALLY, FOE, candidate, fixture, reload, settle, turn, sealed_native_attack
from tests.test_auto50_sand import prepare_sand
WARD='TAL_SAND_ABRADING_WARD'
EDGE='tianxia.talent.sand.glass_burial_mirage_arts#glass_edge_scripture'
STORM='tianxia.talent.sand.sovereign_desert_cataclysms#thousand_mile_sandstorm_body'

def prepare(bundles):
    prepare_sand(bundles)
    add_action(bundles[0], 'Prepare Burial', [{'type':'sand_bury','applies_to':'target','duration':'one_minute'}])
    for b in bundles:
        source = sealed_native_attack(b, 'Native Sand Bow', range_ft=120, attack_bonus=20, count=1, sides=2, modifier=0)
        next(a for a in b['action_catalog'] if a['source_definition_id'] == source)['parameters']['attack_kind'] = 'weapon_ranged'
        seal(b)
        add_action(b, 'Sand Test Bow', [{'type':'attack','attack_kind':'weapon_ranged','on_hit':[{'type':'damage','applies_to':'target','flat':1,'damage_types':['piercing']}]}], typed={'weapon':{'kind':'ranged','ability_modifier':2},'range_ft':120,'numbers':{'pb':5,'key_mod':2,'attack_bonus':20}})

def foe_turn(table, mid, picks):
    prompts=[]
    for _ in range(12):
        if table.state(mid)['menu']['actor_id']==FOE: return prompts
        prompts+=settle(table,mid,table.state(mid)['menu']['end_turn'],picks)
    raise AssertionError('No foe turn')






@pytest.mark.parametrize('native', [False, True])
def test_storm_does_not_penalize_a_ranged_cultivation_attack(tmp_path, native):
    def spells(bundles):
        prepare(bundles)
        for bundle in bundles:
            for action in bundle['action_catalog']:
                if action['display_name'] == 'Native Sand Bow':
                    action['parameters']['attack_kind'] = 'cultivation'
                if action['display_name'] == 'Sand Test Bow':
                    action['parameters']['typed']['effects'][0]['attack_kind'] = 'cultivation'
            seal(bundle)
    combat,table,mid=fixture(tmp_path,[STORM],owner_dc=-100,bundle_transform=spells)
    settle(table,mid,candidate(combat,mid,'Thousand-Mile Sandstorm Body').candidate_id,
           {'choice:needle.sandstorm_designated':None})
    turn(table,mid,ALLY)
    settle(table,mid,candidate(combat,mid,'Native Sand Bow' if native else 'Sand Test Bow',target=FOE).candidate_id)
    e=reload(tmp_path,mid)
    roll=next(x for x in reversed(e.events) if x.event_type=='ATTACK_ROLLED' and x.actor_id==ALLY)
    assert roll.payload['mode']=='NORMAL'












def test_frozen_storm_preserves_legacy_team_exemption(tmp_path):
    range_ft=120
    def legacy(bundles):
        prepare(bundles)
        for bundle in bundles:
            for action in bundle['action_catalog']:
                typed=action['parameters'].get('typed') or {}
                if typed.get('zone_spec'):
                    typed['zone_spec'].get('profile',{}).pop('sand_designation',None)
                if action['display_name']=='Sand Test Bow':typed['range_ft']=range_ft
            seal(bundle)
    combat,table,mid=fixture(tmp_path,[STORM],owner_dc=-100,bundle_transform=legacy,
        positions={OWNER:{'x':3,'y':6},ALLY:{'x':4,'y':6},FOE:{'x':6,'y':6}})
    prompts=settle(table,mid,candidate(combat,mid,'Thousand-Mile Sandstorm Body').candidate_id)
    assert not any(p['context']['reaction_source_id']=='choice:needle.sandstorm_designated' for p in prompts)
    turn(table,mid,ALLY)
    settle(table,mid,candidate(combat,mid,'Sand Test Bow',target=FOE).candidate_id)
    e=reload(tmp_path,mid)
    roll=next(x for x in reversed(e.events) if x.event_type=='ATTACK_ROLLED' and x.actor_id==ALLY)
    assert roll.payload['mode']=='NORMAL'


def test_glass_grains_respect_printed_construction_level(tmp_path):
    combat,table,mid=fixture(tmp_path,[EDGE],cl=4,owner_dc=100,bundle_transform=prepare)
    settle(table,mid,candidate(combat,mid,'Prepare Sand Terrain').candidate_id)
    settle(table,mid,candidate(combat,mid,'Prepare Burial',target=FOE).candidate_id)
    prompts=settle(table,mid,candidate(combat,mid,"Scouring Hand: Reduce the target's Speed by 5 feet",target=FOE).candidate_id,
                   {'choice:needle.glass_edge_cling':'cling'})
    e=reload(tmp_path,mid)
    assert any(x.event_type=='DAMAGE_COMMITTED' and FOE in x.target_ids and x.payload['hp_damage']>0 for x in e.events)
    assert not any(p['context']['reaction_source_id']=='choice:needle.glass_edge_cling' for p in prompts)
    assert not any(c.condition_id=='condition:typed.sand_glass_grains' for c in e.state.actors[FOE].conditions.values())
