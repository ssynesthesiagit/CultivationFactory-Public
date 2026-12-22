"""Water's paid hit, chosen burst and post-damage defense in committed fights."""
from copy import deepcopy
import pytest
from combat.canonical import canonical_sha256
from tests.worker2_support import (OWNER,ALLY,FOE,fixture,candidate,act,
                                   settle,turn,reload)
from tests.test_carry import KIT
WHIP='tianxia.talent.water.living_current_water_pressure#water_whip'
WAVE='tianxia.talent.water.wave_burst_action_15_ft_cone_or_10_ft_radius_around_a_basin_0_cp'
SHIELD='tianxia.talent.water.living_current_water_pressure#water_shield'
REACTION='reaction:typed.'+SHIELD


def prepare(bundles,save=-100,attack=100,escape=100,rooted=False,area=False,fragile=False):
    for b in bundles:
        if b['actor_id']==FOE:
            b['actor_template']['saving_throws']['STR']=save
        for a in b['action_catalog']:
            t=a.get('parameters',{}).get('typed',{})
            if t.get('source') in ('WATER_BASE_WATER_LASH',WHIP): t['numbers']['attack_bonus']=attack
            if b['actor_id']==FOE and t.get('weapon'):
                t['numbers']['attack_bonus']=100
                for eff in t.get('effects',[]):
                    for hit in eff.get('on_hit',[]):
                        if hit['type']=='damage':
                            hit.pop('weapon_damage',None)
                            hit.update(dice=None,flat=30,formula='none',damage_types=['piercing'])
            if b['actor_id']==FOE and a['display_name']=='Escape grapple': t['numbers']['escape_bonus']=escape
        if b['actor_id']==OWNER:
            if fragile: b['actor_template']['maximum_hp']=1
            base=next((a for a in b['action_catalog'] if a.get('parameters',{}).get('typed',{}).get('source')=='WATER_BASE_WATER_LASH'),None)
            if base:
                soak=deepcopy(base)
                soak.update(source_definition_id='action:test.water_soak',display_name='Fixture soak',economy='NONE',target_kind='ANY_CREATURE')
                # NONE is not an activation permission: the fixture declares its
                # intentional free setup action, as primary_intents requires.
                soak['parameters']={'free_primary':True,'typed':{'source':'test_water_soak','effects':[{'type':'mark','mark':'Soaked','applies_to':'target','duration':{'kind':'until_end_of_your_next_turn'}}],
                                            'numbers':deepcopy(base['parameters']['typed']['numbers']),'duration':{'kind':'instant'},'riders':[]},'expected_damage':0}
                if rooted:
                    soak['parameters']['typed']['effects'] += [{'type':'condition','condition':name,'applies_to':'target','duration':'until_end_of_your_next_turn'} for name in ['restrained','prone']]
                b['action_catalog'].append(soak)
                b['actor_template']['action_ids'].append(soak['source_definition_id'])
        if b['actor_id']==FOE and area:
            spell=deepcopy(next(a for owner in bundles if owner['actor_id']==OWNER for a in owner['action_catalog'] if a.get('parameters',{}).get('typed',{}).get('source')=='WATER_BASE_WATER_LASH'))
            spell.update(owner_id=FOE,source_definition_id='action:test.water_area',display_name='Fixture area damage',target_kind='CELL',range_ft=60,radius_ft=10)
            spell['parameters']={'typed':{'source':'test_water_area','area':{'shape':'sphere','size_ft':10},'duration':{'kind':'instant'},
                'numbers':deepcopy(spell['parameters']['typed']['numbers']),'riders':[],
                'effects':[{'type':'rider_choose_area_recipients','cast_only':True},{'type':'damage','applies_to':'creatures_in_area','flat':30,'formula':'none','damage_types':['bludgeoning']}]},'expected_damage':30}
            b['action_catalog'].append(spell);b['actor_template']['action_ids'].append(spell['source_definition_id'])
        b.pop('bundle_sha256',None);b['bundle_sha256']=canonical_sha256(b)


def soaked(actor):
    return any(c.condition_id.startswith('condition:typed.mark.soaked.') for c in actor.conditions.values())


@pytest.mark.parametrize('case',['pull','save','miss'])
def test_water_whip_is_its_own_paid_bonus_action_and_moves_only_on_a_failed_save(tmp_path,case):
    # "Water Whip (Bonus Action, 30 ft, 1 CP)" (79_water.md:65): the CP is the button's own cost, paid on a miss too.
    combat,table,mid=fixture(tmp_path,[WHIP],bundle_transform=lambda b:prepare(b,save=100 if case=='save' else -100,attack=-100 if case=='miss' else 100))
    settle(table,mid,candidate(combat,mid,'Water Whip',target=FOE).candidate_id,{'choice:needle.water_whip':'pull'})
    e=reload(tmp_path,mid); foe,owner=e.state.actors[FOE],e.state.actors[OWNER]
    # The 15-foot pull stops beside the ally at (4,6).
    assert (foe.position.x,foe.position.y)==(5 if case=='pull' else 6,6)
    assert not any(c.condition_id in ('condition:typed.grappled','condition:typed.prone') for c in foe.conditions.values())
    assert (foe.current_hp==foe.maximum_hp)==(case=='miss')
    assert owner.resources['resource:core.qi']==99
    assert owner.action_available and not owner.bonus_action_available


def test_water_whip_knocks_prone_and_never_grapples(tmp_path):
    combat,table,mid=fixture(tmp_path,[WHIP],bundle_transform=prepare)
    settle(table,mid,candidate(combat,mid,'Water Whip',target=FOE).candidate_id,{'choice:needle.water_whip':'prone'})
    held={c.condition_id for c in reload(tmp_path,mid).state.actors[FOE].conditions.values()}
    assert 'condition:typed.prone' in held and 'condition:typed.grappled' not in held


@pytest.mark.parametrize('success',[False,True])
def test_wave_burst_is_its_own_action_and_pushes_once_from_the_center(tmp_path,success):
    # "Wave Burst (Action, 15-ft cone or 10-ft radius around a Basin, 0 CP): Str save (... half on save) + pushed 10 feet
    # + Soaked" (79_water.md:47): its own Action, and no recipient choice is printed, so an ally in the area saves too.
    combat,table,mid=fixture(tmp_path,[WAVE],bundle_transform=lambda b:prepare(b,save=100 if success else -100))
    before=reload(tmp_path,mid)
    assert not any('Flowing Current + Wave Burst' in a.display_name for a in before.action_catalog.values())
    qi=before.state.actors[OWNER].resources['resource:core.qi']
    prompts=settle(table,mid,candidate(combat,mid,'Wave Burst: Around a Basin',at=(5,5)).candidate_id)
    assert not any(p['context']['reaction_source_id']=='choice:needle.area_recipients' for p in prompts)
    e=reload(tmp_path,mid); foe,owner=e.state.actors[FOE],e.state.actors[OWNER]
    assert soaked(foe)==(not success) and foe.current_hp<foe.maximum_hp
    assert (foe.position.x,foe.position.y)==((6,6) if success else (8,8))
    assert not owner.action_available and owner.resources['resource:core.qi']==qi
    assert [len([v for v in e.events if v.event_type=='SAVE_ROLLED' and v.actor_id==who]) for who in (FOE,ALLY)]==[1,1]
    turn(table,mid,FOE)
    assert len([v for v in reload(tmp_path,mid).events if v.event_type=='SAVE_ROLLED' and v.actor_id==FOE])==1


# The post-damage Water Shield step (choice:needle.water_shield_step, the
# Soaked/Basin 10-foot move after DAMAGE_COMMITTED) lived only in the stripped
# water_defenses add-on (reference/addons/combat/ext/water_defenses.py:197-239);
# the generic ally_damaged reducer carries no movement clause. Its six
# parametrised cases are STRIPALL accepted debt, listed in the lane report.
# The dry reduction itself is covered generically by
# tests/test_review_sw-water.py::test_water_shield_scales_with_cultivation_level_and_moves_nobody.


def test_water_shield_is_inert_without_its_compiled_owned_row(tmp_path):
    combat,table,mid=fixture(tmp_path,[],foe_position={'x':3,'y':5},foe_kit={'starting_kit':{'items':[KIT['items'][-1]]}},bundle_transform=prepare)
    turn(table,mid,FOE)
    prompts=settle(table,mid,candidate(combat,mid,'Bi Shou (Dagger) attack',target=OWNER).candidate_id)
    assert not any(p['context']['reaction_source_id'].startswith(REACTION) for p in prompts)
    e=reload(tmp_path,mid)
    assert not any(v.source_definition_id==SHIELD for v in e.events)
    assert e.state.actors[OWNER].resources['resource:core.qi']==100
