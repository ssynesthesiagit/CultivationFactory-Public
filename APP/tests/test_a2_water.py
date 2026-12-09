"""Water contracts through table commits, session execute_intent and cold replay."""
from copy import deepcopy
import pytest
from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import Position
from tests.h1_support import sheet
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, turn, reload, sealed_native_attack, act
from tests.test_auto38_water import soaked
from tests.fixture_actions import declare_free
STILL='TAL_WATER_STILL_SURFACE_METHOD'
TIDAL='insight.tidal-body'
WAVE='TAL_WATER_WAVE_BURST'
USES='resource:uses.water_still_surface'


def attacks(bundles, *, uses=None, blind=False, sight=True, large=False):
    for b in bundles:
        if b['actor_id']==OWNER:
            b['actor_template']['saving_throws']['DEX']=-100
        if b['actor_id']==FOE:
            if large:
                from tests.cw2_service_support import add_action, seal
                add_action(b,'Prepare Large attacker',[{'type':'size_change','size':'Large',
                    'applies_to':'self','expires_on':'UNTIL_REMOVED'}],target='SELF')
                seal(b)
            sealed_native_attack(b,'Ranged fixture',range_ft=60,attack_bonus=0)
            b['action_catalog'][-1]['parameters']['requires_sight']=sight
            for a in b['action_catalog']:
                typed=a.get('parameters',{}).get('typed',{})
                if typed.get('source')=='INK_BASE_INK_LASH':
                    typed['numbers']['attack_bonus']=100
            if blind: b.setdefault('senses',{'rows':[]})['rows'].append({'sense':'blindsight','range_ft':60})
        if uses is not None and b['actor_id']==OWNER:
            for r in b['actor_template']['resources']:
                if r['resource_id']==USES: r['initial']=uses
        b.pop('bundle_sha256',None);b['bundle_sha256']=canonical_sha256(b)


def prepare(bundles, *, save=100, attack=100):
    for b in bundles:
        for a in b['action_catalog']:
            t=a.get('parameters',{}).get('typed',{})
            if t.get('source')=='WATER_BASE_WATER_LASH':t['numbers']['attack_bonus']=attack
        b['actor_template']['saving_throws']['STR']=save
        if b['actor_id']==OWNER:
            a=deepcopy(next(a for a in b['action_catalog'] if a.get('parameters',{}).get('typed',{}).get('source')=='WATER_BASE_WATER_LASH'))
            a.update(source_definition_id='action:test.a2_soak',display_name='Fixture soak',economy='NONE',target_kind='ANY_CREATURE')
            a['parameters']['typed'].update(source='test_a2_soak',riders=[],effects=[{'type':'mark','mark':'Soaked','applies_to':'target','duration':{'kind':'until_end_of_your_next_turn'}}])
            a['parameters']['expected_damage']=0
            declare_free(a)
            b['action_catalog'].append(a);b['actor_template']['action_ids'].append(a['source_definition_id'])
        b.pop('bundle_sha256',None);b['bundle_sha256']=canonical_sha256(b)










def tidal_bundle():
    document=sheet([WAVE]);document['spheres_and_talents']['cultivation_insight_record_ids']=[TIDAL]
    document['ability_scores_and_statistics']['primary_resource']['maximum']=100
    return compile_character(document,actor_id=OWNER,reaction_plan={'ask':True})






def test_lash_preserves_remaining_printed_extra_attacks(tmp_path):
    from tests.test_carry import KIT
    combat,table,mid=fixture(tmp_path,['WATER_BASE_WATER_LASH'],cl=11,
        owner_features=('tianxia.path.body_refining.feature.extra_attack',),
        owner_kit={'starting_kit':{'items':[KIT['items'][-1]]}},bundle_transform=prepare)
    settle(table,mid,candidate(combat,mid,'Water Lash',target=FOE).candidate_id)
    e=reload(tmp_path,mid)
    assert e.state.actors[OWNER].turn_flags['special_attack_rest']==2
    assert not e.state.actors[OWNER].action_available
    # Which rest-of-the-Attack row is on offer depends on reach: the foe is 15 ft away, so only the thrown dagger can strike it.
    reachable={c.display_name for c in e.legal_candidates() if FOE in c.target_ids}
    rest=next(a.display_name for a in e.action_catalog.values() if a.parameters.get('attack_action_rest') and a.display_name in reachable)
    settle(table,mid,candidate(combat,mid,rest,target=FOE).candidate_id)
    assert reload(tmp_path,mid).state.actors[OWNER].turn_flags['special_attack_rest']==1


def footwork_fixture(tmp_path, *, owned=True, ally_start=(4,6), foe_start=(6,6), owner_start=None,
                     large_foe=False, flying_ally=False, liquid_body=False, foe_reacts=True, foe_ally=False):
    import json, zipfile
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService
    from tests.h1_support import ROOT
    from tests.cw2_service_support import add_action, seal
    court='TAL_WATER_COURT_OF_THE_ENDLESS_TIDE'
    ids=[OWNER,ALLY,FOE]
    wide=ally_start[0]==0 or ally_start[0]>=30 or foe_start[0]>=12
    owner_start=owner_start or ((15,15) if wide else (3,6))
    documents={}
    for aid in ids:
        talents=[court] if aid==OWNER else (['TAL_FATE_FATE_SOVEREIGN_INCARNATION'] if aid==ALLY and flying_ally else [])
        doc=sheet(talents,cl=15)
        doc['ability_scores_and_statistics']['primary_resource']['maximum']=100
        doc['ability_scores_and_statistics']['speed']['walking_ft']=120 if wide and aid==ALLY else 60
        if aid==OWNER and owned:
            doc['spheres_and_talents']['cultivation_insight_record_ids']=['insight.tide-court-footwork']
        folder=tmp_path/'portable_characters'/aid.removeprefix('actor:factory.')
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder/'current.zip','w') as z:
            z.writestr('Tianxia_Owner_Character_Sheet_v1.json',json.dumps(doc))
        documents[aid]=doc
    combat=CombatService(ROOT,tmp_path)
    width,height=(32,32) if wide else (12,14)
    corridor_y=15 if wide else 6
    lower,upper=((14,17) if large_foe else ((8,18) if foe_start[0]==17 else (14,16))) if wide else (6,7)
    walls=[{'shape':'rect','points':[[0,0],[width,lower]]},
           {'shape':'rect','points':[[0,upper],[width,height]]}]
    if large_foe:
        # Keep the 2x2 hostile's two-row corridor local so the test cannot
        # route around its outside-Court cell through the otherwise open map.
        walls.append({'shape':'rect','points':[[26,14],[29,15]]})
    combat.tabletop_maps.save({'display_name':'Water footwork hall','width_squares':width,'height_squares':height,
        'walls':walls,
        'starts':{'team1':[list(owner_start),list(ally_start)],'team2':[list(foe_start)]}})
    bundles=[compile_character(documents[aid],actor_id=aid,
        reaction_plan={'ask':aid==FOE and foe_reacts}) for aid in ids]
    if large_foe:
        from tests.cw2_service_support import add_action, seal
        foe=next(b for b in bundles if b['actor_id']==FOE)
        add_action(foe,'Prepare Large hostile',[{'type':'size_change','size':'Large',
            'applies_to':'self','expires_on':'UNTIL_REMOVED'}],target='SELF')
        seal(foe)
    if flying_ally:
        from tests.cw2_service_support import add_action, seal
        ally=next(b for b in bundles if b['actor_id']==ALLY)
        add_action(ally,'Fixture flight cannot ascend',[{'type':'condition','condition':'flight_limited',
            'applies_to':'self','condition_data':{'cannot_gain_altitude':1},'expires_on':'UNTIL_REMOVED'}],target='SELF')
        seal(ally)
    if liquid_body:
        # An independent whole-footprint passage grant from another sphere, to
        # check it survives a Water Court this ally was also selected into.
        ally=next(b for b in bundles if b['actor_id']==ALLY)
        add_action(ally,'Fixture Liquid Body',[{'type':'creature_passage','applies_to':'self',
            'expires_on':'UNTIL_REMOVED'}],target='SELF')
        seal(ally)
    arena=combat.factory_arenas(include_retired=True)['battlefield:map.water-footwork-hall']
    positions={OWNER:{'x':owner_start[0],'y':owner_start[1]},
               ALLY:{'x':ally_start[0],'y':ally_start[1]},
               FOE:{'x':foe_start[0],'y':foe_start[1]}}
    side='team:factory' if foe_ally else 'team:opponents'
    mid=combat._finish_factory_match(bundles,ids,{OWNER:'team:factory',ALLY:'team:factory',FOE:side},
        positions,arena,[OWNER,ALLY],[] if foe_ally else [FOE],control_modes={aid:'MANUAL' for aid in ids},
        match_seed='A2WATER-FOOTWORK',display_name='A2WATER Footwork scope regression',maximum_rounds=15)['match_id']
    table=TabletopService(combat,tmp_path)
    if large_foe:
        turn(table,mid,FOE)
        settle(table,mid,candidate(combat,mid,'Prepare Large hostile').candidate_id)
        grown=reload(tmp_path,mid)
        assert grown._footprint(grown.state.actors[FOE]).width_cells==2
    turn(table,mid,OWNER)
    return combat,table,mid








@pytest.mark.parametrize('flying',[False,True])
def test_tide_footwork_does_not_open_large_hostile_cells_outside_court(tmp_path,flying):
    combat,table,mid=footwork_fixture(tmp_path,ally_start=(31,15),foe_start=(27,15),large_foe=True,
                                      flying_ally=flying)
    settle(table,mid,candidate(combat,mid,'Court of the Endless Tide',target=OWNER).candidate_id,
        {'choice:needle.water_tide_footwork':[ALLY]})
    turn(table,mid,ALLY)
    if flying:
        settle(table,mid,candidate(combat,mid,'Fate-Sovereign Incarnation: Attack Penalty').candidate_id)
        settle(table,mid,candidate(combat,mid,'Fixture flight cannot ascend',target=ALLY).candidate_id)
    e=reload(tmp_path,mid)
    z=next(z for z in e.state.zones.values() if z.active and z.owner_id==OWNER)
    foe=e.state.actors[FOE]
    court={(cell.x,cell.y) for cell in z.affected_cells}
    footprint=set(e._actor_cells(foe))
    assert footprint & court and footprint - court
    # The route would cross only the Large hostile's outside-Court cell. The
    # old whole-footprint grant incorrectly exposed this endpoint as reachable.
    destination=Position(x=25,y=15,z=0)
    moves=[c for c in e.legal_candidates() if c.kind.value=='MOVE' and c.destination==destination]
    assert not moves, [(m.destination.model_dump(), [p.model_dump() for p in m.canonical_path],
                       sorted(footprint-court), sorted(footprint&court)) for m in moves]


