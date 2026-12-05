"""Native acquisition -> journey -> table intent -> cold mechanical replay."""
import json
import zipfile
import pytest
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.worker2_support import candidate, settle, turn
from tests.path_key_support import take_path
P='tianxia.subpath.body.ryujin'; R=P+'.feature.'
A='actor:factory.dragon'; B='actor:factory.partner'; C='actor:factory.opponent'
STAMINA='resource:core.stamina'
MILESTONES=[(3,'dragon_scales'),(6,'dragon_s_breath'),(10,'storm_step'),(14,'dragon_s_roar'),(18,'ryujin_ascendant_form')]


def access(service,jid,actor=A):
    state=service.journey_state(jid)
    return service.journey_world_fact(jid,state['revision'],{'source':P,'subject':actor,'kind':'source_access','scope':'inheritance',
        'value':{'category':'Rare Inheritance','source_rule':'GM establishes inherited Ryujin bloodline'},'expires_at':3600,'readers':[actor]})


def game(tmp_path,*,cl=18,acquire=True,path='tianxia.path.body_refining',attainment=None,objects=(),walls=(),owner_kit=None,owner_hp=1000,foe_cl=None,owner_dc=50,subpath=None,extra_attack=False,owner_talents=()):
    ids=[aid.removeprefix('actor:factory.') for aid in (A,B,C)]
    for pid,name in zip(ids,('dragon','partner','opponent')):
        level=foe_cl if name=='opponent' and foe_cl is not None else cl
        doc=sheet(list(owner_talents) if name=='dragon' else [],cl=level,primary='Stamina',name=name.title(),dc=owner_dc,kit={'starting_kit':owner_kit} if name=='dragon' and owner_kit else None)
        doc['ability_scores_and_statistics']['hit_points']['maximum']=owner_hp if name=='dragon' else 1000
        doc['ability_scores_and_statistics']['primary_resource']['maximum']=100
        doc['path_and_subpath']={'path_record_id':path,'path_record_ids':[path],
            'paths':[{'path_id':path,'effective_cl':level if attainment is None else attainment}],
            'path_feature_record_ids':['tianxia.path.body_refining.feature.unarmored_defense']}
        take_path(doc, 'Body Refining')  # after the Path block: the key belongs to the first Path that block names
        if extra_attack and name=='dragon':doc['path_and_subpath']['path_feature_record_ids'].append('tianxia.path.body_refining.feature.extra_attack')
        if subpath and name=='dragon':doc['path_and_subpath']['subpath_record_ids']=[subpath]
        doc['ability_scores_and_statistics']['armor_class']={'base_value':14,
            'generation':{'calculation_feature_id':'tianxia.path.body_refining.feature.unarmored_defense'}}
        folder=tmp_path/'portable_characters'/pid;folder.mkdir(parents=True)
        with zipfile.ZipFile(folder/'current.zip','w') as archive:
            archive.writestr('Tianxia_Owner_Character_Sheet_v1.json',json.dumps(doc))
    service=CombatService(ROOT,tmp_path)
    service.tabletop_maps.save({'display_name':'Ryujin yard','width_squares':12,'height_squares':12,'walls':list(walls),
        'starts':{'team1':[[3,6],[5,7]],'team2':[[5,6]]},'objects':list(objects)})
    state=service.create_journey(project_ids=ids,arena_id='battlefield:map.ryujin-yard',
        positions={A:{'x':3,'y':6},B:{'x':5,'y':7},C:{'x':5,'y':6}},base_paces={a:100 for a in (A,B,C)},control_modes={a:'MANUAL' for a in (A,B,C)})
    jid=state['journey_id']
    if acquire:
        state=access(service,jid)
        state=service.journey_act(jid,state['revision'],A,'declare_fact',{'source':P,'subject':A,'kind':'anatomy','scope':'body',
            'value':{'breath_organ':'mouth','scales':'concealable'},'expires_at':3600,'readers':[A]})
        state=service.journey_acquire_source(jid,state['revision'],A,P,{'access_scope':'inheritance','anatomy_scope':'body'})
    return service,jid,state


def fight(service,jid,tmp_path):
    state=service.journey_state(jid)
    mid=service.journey_start_combat(jid,state['revision'],{A:'team:a',B:'team:a',C:'team:b'})['match_id']
    service=CombatService(ROOT,tmp_path);table=TabletopService(service,tmp_path);turn(table,mid,A)
    return service,table,mid


def acquired_seeded_fight(service,jid,tmp_path):
    """Seal the actual acquisition output with a fixed native combat seed.

    This uses the same production finalizer as journey_start_combat. It never
    edits a bundle, inserts a feature, injects an action, or scripts a roll.
    Other tests exercise journey entry and continuation themselves.
    """
    state=service.journey_state(jid)
    assert any(e['kind']=='RYUJIN_ACQUIRED' and e['actor_id']==A for e in state['events'])
    ids=[A,B,C]
    mid=service._finish_factory_match([state['actors'][aid]['bundle'] for aid in ids],ids,
        {A:'team:a',B:'team:a',C:'team:b'},
        {aid:state['actors'][aid]['position'] for aid in ids},
        service.factory_arenas()['battlefield:map.ryujin-yard'],[A,B],[C],
        control_modes={aid:'MANUAL' for aid in ids},match_seed='MGR-RYUJIN-STACKED-HIT',
        display_name='Native acquired Ryujin hit',maximum_rounds=15)['match_id']
    service=CombatService(ROOT,tmp_path);table=TabletopService(service,tmp_path);turn(table,mid,A)
    return service,table,mid


def cold(tmp_path,mid):
    loaded=CombatService(ROOT,tmp_path)._load_session(mid)
    assert loaded.mechanical.replay()['status']=='PASS'
    return loaded.engine


@pytest.mark.parametrize('cl',[2,3,6,10,14,18])
def test_native_acquisition_progression_and_wrong_owner(tmp_path,cl):
    if cl<3:
        service,jid,state=game(tmp_path,cl=cl,acquire=False);access(service,jid);state=service.journey_state(jid)
        with pytest.raises(ValueError):service.journey_acquire_source(jid,state['revision'],A,P,{'access_scope':'inheritance','anatomy_scope':'body'})
        assert service.journey_state(jid)==state
        return
    service,jid,state=game(tmp_path,cl=cl)
    assert state['actors'][A]['source_states'][P]['features']==[R+n for l,n in MILESTONES if l<=cl]
    assert 'source_states' not in state['actors'][B]
    service,table,mid=fight(service,jid,tmp_path);engine=cold(tmp_path,mid)
    sources={a.parameters.get('typed',{}).get('source') for a in engine.action_catalog.values() if a.owner_id==A}
    assert {R+n for l,n in MILESTONES if 3<l<=cl}<=sources
    assert not any(a.parameters.get('typed',{}).get('source','').startswith(R) for a in engine.action_catalog.values() if a.owner_id==B)


def test_breath_and_roar_native_commit_save_damage_reload(tmp_path):
    service,jid,_=game(tmp_path);service,table,mid=fight(service,jid,tmp_path)
    for name,cost in [("Dragon's Breath",2),("Dragon's Roar",5)]:
        before=cold(tmp_path,mid).state.actors[A].resources[STAMINA]
        settle(table,mid,candidate(service,mid,name,at=(5,6)).candidate_id,choices={'choice:needle.ryujin_damage':['THUNDER']})
        engine=cold(tmp_path,mid);assert engine.state.actors[A].resources[STAMINA]==before-cost
        for target in (B,C):assert any(e.event_type=='DAMAGE_COMMITTED' and target in e.target_ids for e in engine.events)
        settle(table,mid,table.state(mid)['menu']['end_turn'],choices={});turn(table,mid,A)


def test_ascendant_native_profiles_flight_size_and_step(tmp_path):
    from combat.flight import profile
    from combat import dynamic_size
    service,jid,_=game(tmp_path);service,table,mid=fight(service,jid,tmp_path)
    settle(table,mid,candidate(service,mid,'Ryūjin Ascendant Form').candidate_id,choices={'choice:needle.ryujin_size':['large']})
    engine=cold(tmp_path,mid);actor=engine.state.actors[A]
    assert actor.resources[STAMINA]==93
    assert profile(engine,actor).speed_ft==60 and profile(engine,actor).hover
    assert dynamic_size.current_category(engine,actor)=='Large'
    settle(table,mid,table.state(mid)['menu']['end_turn'],choices={});turn(table,mid,A)
    prompts=settle(table,mid,candidate(service,mid,'Storm Step (Ascendant)').candidate_id,
        choices={'choice:needle.teleport_destination':['cell:7,6'],'choice:needle.ryujin_damage':['LIGHTNING'],'choice:needle.storm_recipients':[C]})
    engine=cold(tmp_path,mid)
    assert engine.state.actors[A].resources[STAMINA]==92 and engine.state.actors[A].position.x==7, {
        'prompts':[p['context']['reaction_source_id'] for p in prompts],
        'positions':{a:obj.position.model_dump() for a,obj in engine.state.actors.items()},
        'events':[(e.event_type,e.payload) for e in engine.events[-30:] if e.event_type in ('GM_RIDER','MOVEMENT_COMMITTED')]}


@pytest.mark.parametrize('guard',['wrong_path','wrong_attainment','other_body_subpath','no_access','wrong_subject','bad_anatomy','expired_access','duplicate'])
def test_source_admission_guards_are_atomic(tmp_path,guard):
    service,jid,state=game(tmp_path,acquire=guard=='duplicate',
        path='tianxia.path.qi_cultivation' if guard=='wrong_path' else 'tianxia.path.body_refining',
        attainment=2 if guard=='wrong_attainment' else 18,
        subpath='tianxia.subpath.body.iron_shirt' if guard=='other_body_subpath' else None)
    if guard=='duplicate':
        before=service.journey_state(jid)
        with pytest.raises(ValueError):service.journey_acquire_source(jid,before['revision'],A,P,{'access_scope':'inheritance','anatomy_scope':'body'})
        assert service.journey_state(jid)==before
        return
    if guard!='no_access':state=access(service,jid)
    if guard=='wrong_subject':
        before=service.journey_state(jid)
        with pytest.raises(ValueError):service.journey_act(jid,before['revision'],B,'declare_fact',{
            'source':P,'subject':A,'kind':'anatomy','scope':'body','value':{'breath_organ':'mouth','scales':'visible'},'expires_at':3600,'readers':[A]})
        assert service.journey_state(jid)==before
        return
    state=service.journey_act(jid,state['revision'],A,'declare_fact',{'source':P,'subject':A,'kind':'anatomy','scope':'body',
        'value':{'breath_organ':'mouth','scales':'invented'} if guard=='bad_anatomy' else {'breath_organ':'mouth','scales':'visible'},'expires_at':3600,'readers':[A]})
    if guard=='expired_access':state=service.journey_act(jid,state['revision'],A,'wait',{'seconds':3600})
    before=service.journey_state(jid)
    with pytest.raises(ValueError):service.journey_acquire_source(jid,before['revision'],A,P,{'access_scope':'inheritance','anatomy_scope':'body'})
    assert service.journey_state(jid)==before


def test_scales_and_form_share_one_real_unarmed_hit(tmp_path):
    service,jid,_=game(tmp_path);service,table,mid=acquired_seeded_fight(service,jid,tmp_path)
    settle(table,mid,candidate(service,mid,'Ryūjin Ascendant Form').candidate_id,
        choices={'choice:needle.ryujin_size':None})
    engine=service._load_session(mid).engine
    # Use the actual move menu to approach; no placement or turn/economy edit.
    # The form grants Fly, so the menu also offers elevated destinations at 4,6.
    # This test is about a grounded unarmed exchange: pick the same-level square.
    move=next(c for c in engine.legal_candidates() if c.destination and c.destination.x==4 and c.destination.y==6
        and not c.destination.z and c.kind.value=='MOVE')
    settle(table,mid,move.candidate_id,choices={})
    for _ in range(5):
        engine=service._load_session(mid).engine
        attack=next(c for c in engine.legal_candidates() if c.target_ids==(C,) and c.source_definition_id in engine.action_catalog
            and any(r.get('attack_kind')=='unarmed' for r in engine.action_catalog[c.source_definition_id].parameters.get('typed',{}).get('effects',[])))
        settle(table,mid,attack.candidate_id,choices={'choice:needle.ryujin_damage':['THUNDER']})
        engine=cold(tmp_path,mid)
        packets=[e for e in engine.events if e.event_type=='DAMAGE_COMMITTED' and e.actor_id==A and C in e.target_ids]
        scales=[e for e in packets if e.payload.get('damage_type')=='LIGHTNING']
        if scales:
            assert len(scales)==1
            assert scales[0].payload.get('hp_damage')==4
            assert any(e.payload.get('damage_type')=='THUNDER' for e in packets)
            assert not any('Dragon Scales' in a.display_name for a in engine.action_catalog.values())
            return
        settle(table,mid,table.state(mid)['menu']['end_turn'],choices={});turn(table,mid,A)
    raise AssertionError('The seeded native unarmed strikes never hit.')


def test_acquisition_http_and_owner_settings_survive_later_journey(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.api import create_app
    from app.core import Settings
    from combat.tabletop import ButtonStore
    from factory_authoring.owner_items import OwnerItemStore, armour_choices

    for key,value in zip(('A','B','C'),('actor:factory.aaaaaaaa','actor:factory.bbbbbbbb','actor:factory.cccccccc')):
        monkeypatch.setitem(globals(),key,value)
    pid='aaaaaaaa'
    service,jid,state=game(tmp_path,acquire=False,owner_talents=['TAL_BEASTMASTERY_BEAST_TAMER'],
        owner_kit={'items':[{'item_id':'tianxia.mortal.weapon.ji'}]})
    buttons=ButtonStore(tmp_path/'tabletop_buttons')
    buttons.save_reactions(pid,{'mode':'ask'},set())
    buttons.save_granted_spheres(pid,['tianxia.sphere.weapons'],{'tianxia.sphere.weapons'})
    options=service.compile_factory_actor(pid)['summon_options']
    buttons.save_summons(pid,{'counts':{},'beasts':['tiger']},options)
    shield='tianxia.mortal.armor.shield'
    item=OwnerItemStore(tmp_path/'owner_items').give(pid,{'kind':'armour','chassis_id':shield,
        'grade':'Spiritual','material_id':armour_choices(shield,'Spiritual',None,[])['material_id']})
    app=create_app(Settings.from_env(ROOT,tmp_path))
    client=TestClient(app)
    url=f'/api/combat/journeys/{jid}/acquire-source'
    request={'revision':state['revision'],'actor_id':A,'source':P}
    denied=client.post(url,json=request,headers={'X-Foundry-Token':app.state.session_token})
    assert denied.status_code==400
    state=access(service,jid,A)
    state=service.journey_act(jid,state['revision'],A,'declare_fact',{'source':P,'subject':A,'kind':'anatomy','scope':'body',
        'value':{'breath_organ':'mouth','scales':'visible'},'expires_at':3600,'readers':[A]})
    response=client.post(url,json={**request,'revision':state['revision'],
        'payload':{'access_scope':'inheritance','anatomy_scope':'body'}},headers={'X-Foundry-Token':app.state.session_token})
    assert response.status_code==200, response.text
    acquired=service.journey_state(jid)
    bundle=acquired['actors'][A]['bundle']
    assert bundle['reaction_plan']['mode']=='ask'
    assert any(row['actor_template']['display_name']=='Tiger' for row in bundle['summons'])
    assert any(item['name']==row['name'] for row in bundle['carrying']['items'])
    # Granted Weapons enables method variants on the owned ji; it does not
    # create a separate sphere action in the compiled catalog.
    assert any(action['source_definition_id'].endswith('#method_hooking_pull')
               and (action.get('parameters') or {}).get('typed',{}).get('source')=='tianxia.mortal.weapon.ji'
               for action in bundle['action_catalog'])
    loaded=CombatService(ROOT,tmp_path).journey_state(jid)
    assert loaded['actors'][A]['bundle']==bundle
    service.journey_act(jid,loaded['revision'],A,'finish',{})
    later=service.create_journey(project_ids=[pid,'bbbbbbbb','cccccccc'],arena_id='battlefield:map.ryujin-yard',
        positions={A:{'x':3,'y':6},B:{'x':5,'y':7},C:{'x':5,'y':6}},base_paces={a:100 for a in (A,B,C)})
    again=later['actors'][A]['bundle']
    assert again['reaction_plan']==bundle['reaction_plan']
    assert again['carrying']==bundle['carrying']
    assert again['summons']==bundle['summons']
    assert {a['source_definition_id'] for a in bundle['action_catalog']} <= {a['source_definition_id'] for a in again['action_catalog']}
    match=service.journey_start_combat(later['journey_id'],later['revision'],{A:'team:a',B:'team:a',C:'team:b'})
    engine=CombatService(ROOT,tmp_path)._load_session(match['match_id']).engine
    assert any(row['actor_id']==A and row['reaction_plan']['mode']=='ask' for row in engine.typed_bundle_documents)
    assert any(item['name']==row['name'] for doc in engine.typed_bundle_documents if doc['actor_id']==A for row in doc['carrying']['items'])


def test_scales_only_once_for_multiple_unarmed_hits_in_a_turn(tmp_path):
    service,jid,_=game(tmp_path,extra_attack=True)
    service,table,mid=acquired_seeded_fight(service,jid,tmp_path)
    engine=cold(tmp_path,mid)
    # Same-level square only: an elevated copy of 4,6 is not an unarmed reach.
    move=next(c for c in engine.legal_candidates() if c.destination and c.destination.x==4 and c.destination.y==6
        and not c.destination.z and c.kind.value=='MOVE')
    settle(table,mid,move.candidate_id,choices={})
    for turn_index in range(5):
        engine=cold(tmp_path,mid)
        before=len(engine.events)
        attack=next(c for c in engine.legal_candidates() if c.target_ids==(C,) and c.source_definition_id in engine.action_catalog
            and any(r.get('attack_kind')=='unarmed' and r.get('count',1)>1 for r in engine.action_catalog[c.source_definition_id].parameters.get('typed',{}).get('effects',[])))
        settle(table,mid,attack.candidate_id,choices={})
        engine=cold(tmp_path,mid)
        events=engine.events[before:]
        hits=[e for e in events if e.event_type=='DAMAGE_COMMITTED' and e.actor_id==A and C in e.target_ids and e.payload.get('damage_type')=='BLUDGEONING']
        scales=[e for e in events if e.event_type=='DAMAGE_COMMITTED' and e.actor_id==A and C in e.target_ids and e.payload.get('damage_type')=='LIGHTNING']
        if len(hits)>=2:
            assert len(scales)==1 and scales[0].payload.get('hp_damage')==4
            settle(table,mid,table.state(mid)['menu']['end_turn'],choices={});turn(table,mid,A)
            engine=cold(tmp_path,mid);before=len(engine.events)
            attack=next(c for c in engine.legal_candidates() if c.target_ids==(C,) and c.source_definition_id==attack.source_definition_id)
            settle(table,mid,attack.candidate_id,choices={})
            assert sum(e.event_type=='DAMAGE_COMMITTED' and e.actor_id==A and C in e.target_ids and e.payload.get('damage_type')=='LIGHTNING' for e in cold(tmp_path,mid).events[before:])==1
            return
        settle(table,mid,table.state(mid)['menu']['end_turn'],choices={});turn(table,mid,A)
    raise AssertionError('No turn produced two native unarmed hits.')


def test_secondary_body_attainment_sets_breath_dice(tmp_path):
    service,jid,state=game(tmp_path,cl=18,attainment=6)
    assert state['actors'][A]['source_states'][P]['features']==[R+'dragon_scales',R+'dragon_s_breath']
    service,table,mid=fight(service,jid,tmp_path)
    settle(table,mid,candidate(service,mid,"Dragon's Breath",at=(5,6)).candidate_id,
        choices={'choice:needle.ryujin_damage':['LIGHTNING']})
    engine=cold(tmp_path,mid)
    assert any(r.expression.startswith('4d6') for r in engine.rolls if r.reason.startswith('DAMAGE:'))
    assert not any(r.expression.startswith('8d6') for r in engine.rolls if r.reason.startswith('DAMAGE:'))


@pytest.mark.parametrize('wait_seconds', [0, 1], ids=['immediate-entry', 'elapsed-entry'])
def test_form_clock_survives_real_encounter_resume_wait_and_scene_boundary(tmp_path, wait_seconds):
    from fractions import Fraction
    service,jid,state=game(tmp_path)
    mid=service.journey_start_combat(jid,state['revision'],{A:'team:a',B:'team:a',C:'team:b'},maximum_rounds=1,
        positions={A:{'x':3,'y':6},B:{'x':9,'y':8},C:{'x':10,'y':6}})['match_id']
    service=CombatService(ROOT,tmp_path);table=TabletopService(service,tmp_path);turn(table,mid,A)
    settle(table,mid,candidate(service,mid,'Ryūjin Ascendant Form').candidate_id,choices={'choice:needle.ryujin_size':['large']})
    engine=cold(tmp_path,mid)
    record=next(c for c in engine.state.actors[A].conditions.values() if c.condition_id=='condition:typed.state.ryujin_ascendant_form')
    assert record.data['transformation']['chosen_size']=='Large'
    for _ in range(12):
        if cold(tmp_path,mid).state.terminal_result:break
        settle(table,mid,table.state(mid)['menu']['end_turn'],choices={})
    assert cold(tmp_path,mid).state.terminal_result
    state=service.journey_state(jid)
    state=service.journey_resume(jid,state['revision'])
    carried=state['actors'][A]['source_states'][P]['form']
    remaining=Fraction(carried['remaining_num'],carried['remaining_den'])
    assert 0<remaining<=60
    assert CombatService(ROOT,tmp_path).journey_state(jid)==state
    # Install a real later build, then use the same acquisition transport. The
    # player supplies attainment through the installed character, never an
    # earned-feature list or a replacement form/trigger receipt.
    archive_path=tmp_path/'portable_characters/dragon/current.zip'
    with zipfile.ZipFile(archive_path) as archive:
        doc=json.loads(archive.read('Tianxia_Owner_Character_Sheet_v1.json'))
    doc['identity']['cultivation_level']=19
    doc['path_and_subpath']['paths'][0]['effective_cl']=19
    with zipfile.ZipFile(archive_path,'w') as archive:
        archive.writestr('Tianxia_Owner_Character_Sheet_v1.json',json.dumps(doc))
    state=service.journey_acquire_source(jid,state['revision'],A,P,{'access_scope':'inheritance','anatomy_scope':'body'})
    assert state['actors'][A]['source_states'][P]['source_cl']==19
    assert state['actors'][A]['source_states'][P]['form']==carried
    assert state['actors'][A]['resources'][STAMINA]==93
    uses={r:v for r,v in state['actors'][A]['resources'].items() if r.startswith('resource:uses.')}
    assert any(v==0 for v in uses.values())
    # Immediate entry must not depend on wait/menu/another state-change hook
    # republishing the continuation lost by acquisition's bundle replacement.
    assert state['actors'][A]['bundle']['ryujin_continuation']==carried
    persisted=CombatService(ROOT,tmp_path).journey_state(jid)
    assert persisted['actors'][A]['source_states'][P]==state['actors'][A]['source_states'][P]
    assert persisted['actors'][A]['bundle']['ryujin_continuation']==carried
    if wait_seconds:
        state=service.journey_act(jid,state['revision'],A,'wait',{'seconds':wait_seconds})
    carried=state['actors'][A]['source_states'][P]['form']
    assert Fraction(carried['remaining_num'],carried['remaining_den'])==remaining-wait_seconds
    # Re-enter through the actual journey caller: the remaining form is a
    # continuation, not a new activation, Stamina charge or scene-use refund.
    mid=service.journey_start_combat(jid,state['revision'],{A:'team:a',B:'team:a',C:'team:b'},maximum_rounds=1,
        positions={A:{'x':3,'y':6},B:{'x':9,'y':8},C:{'x':10,'y':6}})['match_id']
    service=CombatService(ROOT,tmp_path);table=TabletopService(service,tmp_path)
    engine=cold(tmp_path,mid)
    from combat.flight import profile
    from combat import dynamic_size
    actor=engine.state.actors[A]
    assert profile(engine,actor).speed_ft==60 and profile(engine,actor).hover
    assert dynamic_size.current_category(engine,actor)=='Large'
    assert actor.resources[STAMINA]==93
    assert {r:actor.resources[r] for r in uses}==uses
    assert any(m.target_field=='damage_immunity' and m.value=='LIGHTNING' for m in actor.modifiers.values())
    assert any(m.target_field=='damage_resistance' and m.value=='THUNDER' for m in actor.modifiers.values())
    condition=next(c for c in actor.conditions.values() if 'ryujin_deadline_num' in c.data)
    combat_clock=Fraction((engine.state.round_number-1)*6)+Fraction(
        engine.state.current_slot_index*6,max(1,len(engine.state.initiative_order)))
    assert Fraction(condition.data['ryujin_deadline_num'],condition.data['ryujin_deadline_den'])-combat_clock==remaining-wait_seconds
    saved_zones=[json.loads(z) for z in carried['zones']]
    assert saved_zones
    for saved in saved_zones:
        zone=engine.state.zones[saved['zone_id']]
        assert zone.active and zone.owner_id==A and zone.source_definition_id==saved['source_definition_id']
    for _ in range(12):
        if cold(tmp_path,mid).state.terminal_result:break
        settle(table,mid,table.state(mid)['menu']['end_turn'],choices={})
    state=service.journey_state(jid);state=service.journey_resume(jid,state['revision'])
    carried=state['actors'][A]['source_states'][P]['form']
    assert Fraction(carried['remaining_num'],carried['remaining_den'])<remaining-wait_seconds
    uses={r:v for r,v in state['actors'][A]['resources'].items() if r.startswith('resource:uses.')}
    assert any(v==0 for v in uses.values())
    state=service.journey_act(jid,state['revision'],A,'wait',{'seconds':61})
    assert 'form' not in state['actors'][A]['source_states'][P]
    assert {r:state['actors'][A]['resources'][r] for r in uses}==uses
    assert state['actors'][A]['resources'][STAMINA]==93
    state=service.journey_end_scene(jid,state['revision'],'The courtyard encounter and pursuit have ended.')
    assert all(state['actors'][A]['resources'][r]==1 for r in uses)
    assert state['actors'][A]['resources'][STAMINA]==93


def object_row(number,**values):
    return {'id':number,'kind':'custom','size':'tiny','x':5,'y':6,'material':'glass',
            'hp':999,'blocks':False,'unattended':True,**values}


def require_native_object_profiles():
    # The sanitized CI export has omitted this tracked production registry.
    # Read the real dependency: a missing export must fail qualification, not
    # masquerade as native object behavior or be replaced with test metadata.
    rows=json.loads((ROOT/'combat/rules/feature_blocks.d/riders_c7.json').read_text())['features']
    assert rows[R+'dragon_s_breath']['block']=='object_damage'
    assert rows[R+'dragon_s_roar']['block']=='object_damage'


def test_native_map_gm_fragility_classification_immunity_and_threshold(tmp_path):
    require_native_object_profiles()
    objects=[object_row(1,fragile=False),object_row(2,material='wood',fragile=True),
             object_row(3,fragile=True,immune=['THUNDER']),object_row(4,fragile=True,threshold=999)]
    service,jid,state=game(tmp_path,objects=objects)
    saved=service.tabletop_maps.get('ryujin-yard')['objects']
    assert saved[0]['fragile'] is False and saved[1]['fragile'] is True
    service,table,mid=fight(service,jid,tmp_path)
    settle(table,mid,candidate(service,mid,"Dragon's Breath",at=(5,6)).candidate_id,
        choices={'choice:needle.ryujin_damage':['THUNDER']})
    engine=cold(tmp_path,mid)
    assert engine.state.objects['object:map.1'].current_hp==999
    assert engine.state.objects['object:map.2'].current_hp<999, object_diagnostics(engine)
    assert engine.state.objects['object:map.3'].current_hp==999
    assert engine.state.objects['object:map.4'].current_hp==999
    assert engine.state.objects['object:map.1'].component['fragile'] is False
    assert engine.state.objects['object:map.2'].component['fragile'] is True


def test_native_roar_classifications_double_once_and_keep_controlled_objects(tmp_path):
    require_native_object_profiles()
    objects=[object_row(1,material='stone',unattended=False,temporary_barrier=True,formation_anchor=True),
             object_row(2,fragile=False),object_row(3,unattended=False),
             object_row(4,artifact=True,immune=['THUNDER'])]
    service,jid,_=game(tmp_path,objects=objects);service,table,mid=fight(service,jid,tmp_path)
    settle(table,mid,candidate(service,mid,"Dragon's Roar",at=(5,6)).candidate_id,choices={})
    engine=cold(tmp_path,mid)
    first=999-engine.state.objects['object:map.1'].current_hp
    assert first>0 and first==999-engine.state.objects['object:map.2'].current_hp, object_diagnostics(engine)
    assert engine.state.objects['object:map.3'].current_hp==999
    assert engine.state.objects['object:map.4'].current_hp==999
    rolled=next(r.total for r in engine.rolls if r.reason.startswith('DAMAGE:') and r.expression.startswith('5d8'))
    assert first==rolled*2
    assert engine.state.objects['object:map.1'].component['formation_anchor'] is True


def test_native_scales_lightning_resistance_with_worn_armor_and_unconsciousness(tmp_path):
    from combat.typed_reactions import damage_factor
    armor={'items':[{'item_id':'tianxia.mortal.armor.imperial_plate_battle_dress',
                     'name':'Imperial Plate Battle Dress','quantity':1}]}
    service,jid,state=game(tmp_path,owner_kit=armor,owner_hp=20,foe_cl=6)
    state=access(service,jid,C)
    state=service.journey_act(jid,state['revision'],C,'declare_fact',{'source':P,'subject':C,'kind':'anatomy','scope':'body',
        'value':{'breath_organ':'mouth','scales':'visible'},'expires_at':3600,'readers':[C]})
    state=service.journey_acquire_source(jid,state['revision'],C,P,{'access_scope':'inheritance','anatomy_scope':'body'})
    service,table,mid=fight(service,jid,tmp_path)
    engine=cold(tmp_path,mid)
    assert engine.state.actors[A].armor_class==18
    assert any(item.get('worn') for bundle in engine.typed_bundle_documents if bundle['actor_id']==A
               for item in bundle['carrying']['items'])
    turn(table,mid,C)
    source=None
    for index in range(12):
        action=candidate(service,mid,"Dragon's Breath",at=(3,6));source=action.source_definition_id
        settle(table,mid,action.candidate_id,choices={'choice:needle.ryujin_damage':['LIGHTNING']})
        engine=cold(tmp_path,mid)
        if index==0:
            rolled=next(r.total for r in reversed(engine.rolls) if r.reason.startswith('DAMAGE:') and r.expression.startswith('4d6'))
            assert engine.state.actors[A].current_hp==20-rolled//2
        if engine.state.actors[A].current_hp==0:
            assert any('unconscious' in c.condition_id for c in engine.state.actors[A].conditions.values())
            assert damage_factor(engine,engine.state.actors[A],'LIGHTNING',source,C)==0.5
            return
        settle(table,mid,table.state(mid)['menu']['end_turn'],choices={});turn(table,mid,C)
    raise AssertionError('Native breath damage did not reach the unconscious boundary.')


def test_native_new_scene_form_refresh_has_one_aura_and_can_decline_large(tmp_path):
    from combat import dynamic_size
    service,jid,state=game(tmp_path)
    def encounter(state):
        mid=service.journey_start_combat(jid,state['revision'],{A:'team:a',B:'team:a',C:'team:b'},maximum_rounds=1,
            positions={A:{'x':3,'y':6},B:{'x':9,'y':8},C:{'x':10,'y':6}})['match_id']
        table=TabletopService(service,tmp_path);turn(table,mid,A)
        return table,mid
    def finish(table,mid):
        for _ in range(12):
            if cold(tmp_path,mid).state.terminal_result:break
            settle(table,mid,table.state(mid)['menu']['end_turn'],choices={})
        assert cold(tmp_path,mid).state.terminal_result
        state=service.journey_state(jid)
        return service.journey_resume(jid,state['revision'])
    table,mid=encounter(state)
    settle(table,mid,candidate(service,mid,'Ryūjin Ascendant Form').candidate_id,
        choices={'choice:needle.ryujin_size':['large']})
    state=finish(table,mid)
    assert 'form' in state['actors'][A]['source_states'][P]
    state=service.journey_end_scene(jid,state['revision'],'The first confrontation has ended; a new confrontation begins.')
    table,mid=encounter(state)
    settle(table,mid,candidate(service,mid,'Ryūjin Ascendant Form').candidate_id,
        choices={'choice:needle.ryujin_size':None})
    engine=cold(tmp_path,mid)
    assert engine.state.actors[A].resources[STAMINA]==86
    assert dynamic_size.current_category(engine,engine.state.actors[A])=='Medium'
    sources={a.source_definition_id for a in engine.action_catalog.values()
             if a.owner_id==A and a.parameters.get('typed',{}).get('source')==R+'ryujin_ascendant_form'}
    assert len([z for z in engine.state.zones.values() if z.active and z.owner_id==A and z.source_definition_id in sources])==1


@pytest.mark.parametrize('cl,count',[(6,4),(10,4),(11,6),(16,6),(17,8),(18,8)])
def test_native_breath_damage_profile_boundaries(tmp_path,cl,count):
    service,jid,_=game(tmp_path,cl=cl);service,table,mid=fight(service,jid,tmp_path)
    settle(table,mid,candidate(service,mid,"Dragon's Breath",at=(5,6)).candidate_id,
        choices={'choice:needle.ryujin_damage':['THUNDER']})
    engine=cold(tmp_path,mid)
    damage=[r for r in engine.rolls if r.reason.startswith('DAMAGE:')]
    assert damage and all(r.expression.startswith(f'{count}d6') for r in damage)
    assert engine.state.actors[A].resources[STAMINA]==98


def object_diagnostics(engine):
    """Compact native evidence on a failed area-object assertion."""
    from combat import ext
    from combat.gate2_runtime_models import Position
    from combat.ext.objects import area_reaches
    return {'rows':[r for r in engine.typed_passive_rows.get(A,[]) if r.get('block')=='object_damage'],
            'objects':{key:{'hp':obj.current_hp,'kind':obj.object_kind,'component':obj.component,
                           'cone_reaches':area_reaches(engine,engine.state.actors[A].position,Position(x=5,y=6),obj,{'shape':'cone','size_ft':15})}
                       for key,obj in engine.state.objects.items()},
            'errors':getattr(engine,'_ext_errors',None),
            'events':[(e.event_type,e.payload) for e in engine.events if e.event_type in ('EXTENSION_ERROR','PLUGIN_ERROR') or (e.event_type=='GM_RIDER' and e.source_definition_id.startswith('ext:'))]}


@pytest.mark.parametrize('feature,name',[('dragon_s_breath',"Dragon's Breath"),('dragon_s_roar',"Dragon's Roar")])
def test_native_cone_success_is_half_damage_and_roar_expiry_is_source_turn(tmp_path,feature,name):
    service,jid,_=game(tmp_path,cl=14,owner_dc=1);service,table,mid=fight(service,jid,tmp_path)
    settle(table,mid,candidate(service,mid,name,at=(5,6)).candidate_id,
        choices={'choice:needle.ryujin_damage':['THUNDER']})
    engine=cold(tmp_path,mid)
    rolled=next(r.total for r in engine.rolls if r.reason.startswith('DAMAGE:'))
    for target in (B,C):
        assert engine.state.actors[target].current_hp==1000-rolled//2
        assert not any(c.condition_id.endswith('stunned') for c in engine.state.actors[target].conditions.values())
        denied=[c for c in engine.state.actors[target].conditions.values() if c.condition_id.endswith('reaction_denied')]
        assert bool(denied)==(feature=='dragon_s_roar')
        if denied:assert denied[0].expires_on=='START_OF_SOURCE_NEXT_TURN'
    if feature=='dragon_s_roar':
        settle(table,mid,table.state(mid)['menu']['end_turn'],choices={});turn(table,mid,A)
        engine=cold(tmp_path,mid)
        assert not any(c.condition_id.endswith('reaction_denied') for target in (B,C)
                       for c in engine.state.actors[target].conditions.values())


@pytest.mark.parametrize('kind,owner_hp',[('LIGHTNING',1000),('THUNDER',1000),('THUNDER',1)])
def test_native_form_defends_against_an_independently_acquired_breath(tmp_path,kind,owner_hp):
    service,jid,state=game(tmp_path,foe_cl=6,owner_hp=owner_hp)
    state=access(service,jid,C)
    state=service.journey_act(jid,state['revision'],C,'declare_fact',{'source':P,'subject':C,'kind':'anatomy','scope':'body',
        'value':{'breath_organ':'mouth','scales':'visible'},'expires_at':3600,'readers':[C]})
    service.journey_acquire_source(jid,state['revision'],C,P,{'access_scope':'inheritance','anatomy_scope':'body'})
    service,table,mid=fight(service,jid,tmp_path)
    settle(table,mid,candidate(service,mid,'Ryūjin Ascendant Form').candidate_id,
           choices={'choice:needle.ryujin_size':None})
    turn(table,mid,C)
    engine=cold(tmp_path,mid)
    assert engine.state.actors[C].position.x==6
    assert any(c.condition_id.endswith('reaction_denied') for c in engine.state.actors[C].conditions.values())
    action=candidate(service,mid,"Dragon's Breath",at=(3,6))
    settle(table,mid,action.candidate_id,choices={'choice:needle.ryujin_damage':[kind]})
    engine=cold(tmp_path,mid)
    rolled=next(r.total for r in reversed(engine.rolls) if r.reason.startswith('DAMAGE:') and r.expression.startswith('4d6'))
    assert engine.state.actors[A].current_hp==max(0,owner_hp-(0 if kind=='LIGHTNING' else rolled//2))
    if owner_hp==1:
        from combat.flight import profile
        from combat.typed_reactions import damage_factor
        actor=engine.state.actors[A]
        assert any(c.condition_id.endswith('unconscious') for c in actor.conditions.values())
        assert not any(c.condition_id.endswith('ryujin_ascendant_form') for c in actor.conditions.values())
        assert not profile(engine,actor).hover
        assert not any(z.active and z.owner_id==A and z.source_definition_id.endswith('ryujin_ascendant_form')
                       for z in engine.state.zones.values())
        assert any(c.condition_id.endswith('reaction_denied') for c in engine.state.actors[C].conditions.values())
        assert damage_factor(engine,actor,'LIGHTNING',action.source_definition_id,C)==0.5


def test_native_form_breath_replaces_its_profile_and_keeps_action_cost(tmp_path):
    service,jid,_=game(tmp_path);service,table,mid=fight(service,jid,tmp_path)
    settle(table,mid,candidate(service,mid,'Ryūjin Ascendant Form').candidate_id,
           choices={'choice:needle.ryujin_size':None})
    engine=cold(tmp_path,mid)
    assert not any(c.display_name=="Dragon's Breath" for c in engine.legal_candidates())
    action=candidate(service,mid,"Dragon's Breath (Ascendant)",at=(5,6))
    definition=engine.action_catalog[action.source_definition_id]
    assert definition.economy=='ACTION' and definition.parameters['typed']['area']['size_ft']==30
    settle(table,mid,action.candidate_id,choices={'choice:needle.ryujin_damage':['THUNDER']})
    engine=cold(tmp_path,mid)
    assert engine.state.actors[A].resources[STAMINA]==91
    assert any(r.expression.startswith('8d6') for r in engine.rolls if r.reason.startswith('DAMAGE:'))


@pytest.mark.parametrize('ascendant',[False,True])
def test_native_storm_step_decline_spends_cost_without_arrival_burst(tmp_path,ascendant):
    service,jid,_=game(tmp_path);service,table,mid=fight(service,jid,tmp_path)
    if ascendant:
        settle(table,mid,candidate(service,mid,'Ryūjin Ascendant Form').candidate_id,
               choices={'choice:needle.ryujin_size':None})
        settle(table,mid,table.state(mid)['menu']['end_turn'],choices={});turn(table,mid,A)
    name='Storm Step (Ascendant)' if ascendant else 'Storm Step'
    before=cold(tmp_path,mid)
    position=before.state.actors[A].position
    stamina=before.state.actors[A].resources[STAMINA]
    health={aid:before.state.actors[aid].current_hp for aid in (B,C)}
    step=candidate(service,mid,name)
    prompts=settle(table,mid,step.candidate_id,
        choices={'choice:needle.teleport_destination':None,'choice:needle.ryujin_damage':['THUNDER']})
    engine=cold(tmp_path,mid)
    assert any(p['context']['reaction_source_id']=='choice:needle.teleport_destination' for p in prompts)
    assert engine.state.actors[A].position==position
    assert engine.state.actors[A].resources[STAMINA]==stamina-(1 if ascendant else 3)
    assert {aid:engine.state.actors[aid].current_hp for aid in (B,C)}==health
    if ascendant:assert '_round_storm_step' in engine.state.actors[A].turn_flags


@pytest.mark.parametrize('name,cost',[("Dragon's Breath",2),("Dragon's Roar",5)])
def test_native_cone_total_cover_protects_creature_and_classified_object(tmp_path,name,cost):
    require_native_object_profiles()
    service,jid,_=game(tmp_path,objects=[object_row(1,fragile=True)],
        walls=[{'shape':'rect','points':[[4,6],[5,7]],'filled':True,'height_ft':20}])
    service,table,mid=fight(service,jid,tmp_path)
    # Directional cone aims do not require a visible remote origin. C is
    # geometrically inside; the authored wall intercepts its line of effect.
    from combat.typed_executor import in_area
    from combat.gate2_runtime_models import Position
    engine=cold(tmp_path,mid)
    assert in_area(engine,engine.state.actors[A].position,Position(x=5,y=6),engine.state.actors[C].position,
                   {'shape':'cone','size_ft':15,'spreads':True})
    settle(table,mid,candidate(service,mid,name,at=(5,6)).candidate_id,
           choices={'choice:needle.ryujin_damage':['THUNDER']})
    engine=cold(tmp_path,mid)
    assert engine.state.actors[A].resources[STAMINA]==100-cost
    assert engine.state.actors[C].current_hp==1000
    assert engine.state.objects['object:map.1'].current_hp==999
    assert not any(e.event_type=='DAMAGE_COMMITTED' and C in e.target_ids for e in engine.events)
