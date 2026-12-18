"""Foundation table harness shared by kept tests.

Builds a foundation owner bundle (foundation stage + its resource pool),
synthetic test actions on a bundle, and a real table match through
tests/worker2_support.py's fixture, so foundation spends/generation run
through table commits. This is the kept home for the helpers STRIPALL
stranded when it moved the old add-on test module to
reference/addons/tests/; nothing here imports from reference/.
"""

from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.worker2_support import FOE, OWNER, candidate, fixture, settle

GROUPS = {
 'mirror': ('moon_mirror_still_water_v0_2B', 'Mirror Stillness', 'still_lake_breath', 'Still Lake Breath'),
 'lotus': ('mud_lotus_dantian_v0_2A', 'Lotus Dew', 'lotus_root_recovery', 'Lotus-Root Recovery'),
 'bitter': ('nine_bitter_heartfire_v0_2B', 'Bitter Heartfire', 'heartfire_surge', 'Heartfire Surge'),
 'ash': ('red_lotus_ash_returning_v0_2B', 'Funeral Ash', 'ash_veil_mercy', 'Ash-Veil Mercy'),
 'spirit': ('origin_spirit_body_v0_2B', 'Spirit-Source Dew', 'generate_spirit_source_dew', 'Generate Spirit-Source Dew'),
}

def owner_bundle(kind, initial=1, stage='Awakened', actor_id=OWNER):
    g, resource, slug, _ = GROUPS[kind]
    doc = sheet(['foundation.' + g + '.' + slug], foundation={
        'foundation_id': g, 'stage': stage, 'resource': {
            'name': resource, 'resource_id': 'tianxia.resource.test', 'maximum': 1, 'current': initial}})
    return compile_character(doc, actor_id=actor_id, reaction_plan={'ask': True})

def add_action(bundle, name, effects, *, target_kind='HOSTILE_ENTITY', economy='ACTION', bonus=8, dc=30):
    source = 'action:test.foundations3.' + bundle['actor_id'].split('.')[-1] + '.' + name.lower().replace(' ', '_')
    row = {'source_definition_id':source, 'display_name':name, 'owner_id':bundle['actor_id'],
        'economy':economy, 'resolution_kind':'TYPED', 'target_kind':target_kind, 'range_ft':60,
        'parameters':{'typed':{'source':source, 'range_ft':60, 'numbers':{'pb':4, 'key_mod':2, 'save_dc':dc, 'attack_bonus':bonus},
            'effects':effects, 'duration':{'kind':'instant'}, 'riders':[]},'expected_damage':1}}
    if economy == 'NONE':
        # These synthetic pressure/setup actions intentionally repeat without
        # spending turn economy; NONE alone no longer declares a primary action.
        row['parameters']['free_primary'] = True
    bundle['action_catalog'].append(row);bundle['actor_template']['action_ids'].append(source)
    bundle.pop('bundle_sha256',None);bundle['bundle_sha256']=canonical_sha256(bundle)

def setup(tmp_path,kind,initial=1,stage='Awakened',opposing_foundation=False, extra=None):
    def delivery(bundles):
        if kind == 'spirit':
            # The enemy's attack provokes this ordinary manual reaction. Its
            # event actor must receive the Foundation trigger even though the
            # enemy's action is the activation that later completes.
            bundles[0]['typed_reactions'].append({'block':'generic','kind':'ally_damaged',
                'feature_id':'test:foundations3.support_reaction','name':'Support on a reaction',
                'range_ft':60,'costs':[], 'effects':[{'type':'temp_hp','flat':3,'applies_to':'ally'}]})
            add_action(bundles[2], 'Enemy strike ally', [{'type':'attack','attack_kind':'weapon',
                'on_hit':[{'type':'damage','flat':1,'damage_types':['force'],'applies_to':'target'}]}],
                bonus=100)
        for damage_type in ('fire', 'necrotic', 'poison'):
            add_action(bundles[1], 'Friendly ' + damage_type.title() + ' pressure', [
                {'type':'save','ability':'WIS','dc':30,'save_categories':['damage:'+damage_type],
                 'on_fail':[{'type':'damage','flat':1,'damage_types':[damage_type],'applies_to':'target'}],
                 'on_success':[]}], target_kind='ANY_CREATURE', economy='NONE', dc=30)
        if opposing_foundation:
            bundles[2] = owner_bundle(kind, initial=0, actor_id=FOE)
        for name,tag in [('Fear test','frightened'),('Poison test','poisoned'),('Curse test','curse'),
                         ('Disease test','disease'),('Force test','force'),('Fire test','fire')]:
            add_action(bundles[2],name,[{'type':'save','ability':'WIS','dc':15,'save_categories':[tag],
                'on_fail':[{'type':'damage','flat':1,'damage_types':['force'],'applies_to':'target'}], 'on_success':[]}],economy='NONE')
        from tests.worker2_support import sealed_native_attack
        sealed_native_attack(bundles[0], 'Native attack', damage_type='FORCE', modifier=1)
        add_action(bundles[2], 'Successful poison save', [{'type':'save','ability':'CON','save_categories':['poisoned'],'on_fail':[{'type':'condition','condition':'poisoned','applies_to':'target'}], 'on_success':[]}], economy='NONE', dc=6)
        add_action(bundles[2], 'Successful poison damage save', [{'type':'save','ability':'CON','save_categories':['damage:poison'],
            'on_fail':[{'type':'damage','flat':1,'damage_types':['poison'],'applies_to':'target'}], 'on_success':[]}], economy='NONE', dc=6)
        add_action(bundles[2], 'Fire damage', [{'type':'damage','flat':5,'damage_types':['fire'],'applies_to':'target'}], economy='NONE')
        add_action(bundles[0],'Support ally',[{'type':'temp_hp','flat':7,'applies_to':'target'}],target_kind='ALLY_OR_SELF')
        add_action(bundles[0],'Test attack',[{'type':'attack','attack_kind':'weapon', 'on_hit':[{'type':'damage','flat':1,'damage_types':['force']}]}])
        add_action(bundles[2],'Test miss',[{'type':'attack','attack_kind':'weapon','on_hit':[{'type':'damage','flat':1,'damage_types':['force'],'applies_to':'target'}]}],bonus=-50)
        add_action(bundles[2], 'Harmless miss', [{'type':'attack','attack_kind':'weapon','on_hit':[]}], bonus=-50, economy='NONE')
        add_action(bundles[2], 'Harmless poison save', [{'type':'save','ability':'CON','save_categories':['poisoned'],'on_fail':[], 'on_success':[]}], economy='NONE', dc=1)
        if extra:
            extra(bundles)
    return fixture(tmp_path,[],seed='A2GFOU3-'+kind,owner_bundle=owner_bundle(kind,initial,stage),bundle_transform=delivery)

def use(combat,table,mid,name,target=None, *, picks=None):
    return settle(table,mid,candidate(combat,mid,name,target=target).candidate_id, picks=picks)

def pool(kind):
    return 'resource:foundation.'+GROUPS[kind][1].lower().replace('-','_').replace(' ','_')
