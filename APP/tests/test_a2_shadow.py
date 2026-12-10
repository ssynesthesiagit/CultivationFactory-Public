"""Shadow second pass through accepted table intents and cold service replay."""
import pytest
from combat import zones
from combat.typed_executor import condition_rules
from tests.auto_worker1_support import (dim_arena, fight, triple_fight, OTHER, act, reload, turn,
    settle, action_sender, LEFT, RIGHT)
from combat.gate5_service import CombatService

AMBUSH = 'TAL_SHADOW_AMBUSH_FROM_BELOW'
MANTLE = 'TAL_SHADOW_SHADOW_MANTLE'
MARK = {'type':'mark','mark':'Shadow Mark','applies_to':'target','duration':{'kind':'hours','amount':8}}
ATTACK = [{'type':'attack','attack_kind':'cultivation_ranged','count':1,'on_hit':[],'on_miss':[]}]


def ambush_events(e):
    return [v for v in e.events if v.event_type=='REACTION_RESOLVED' and v.source_definition_id==AMBUSH]


def marked_fight(tmp_path, *, ai=False, **kw):
    c,t,m = fight(tmp_path,[AMBUSH],prepare=[MARK],cause=ATTACK, **kw)
    settle(lambda a:act(t,m,'Prepare',a,target_id=RIGHT))
    turn(t,m,RIGHT)
    if ai:c.set_controller_mode(m,actor_id=LEFT,controller_mode='LOCAL_AUTO')
    return c,t,m


def test_ambush_decline_commits_no_payment_or_outcome(tmp_path):
    c,t,m=marked_fight(tmp_path)
    _,p=settle(lambda a:act(t,m,'end',a),lambda p:[])
    assert p
    e=reload(c,m)
    assert not ambush_events(e) and e.state.actors[LEFT].resources['resource:core.qi']==100
    assert e.state.actors[RIGHT].current_hp==1000


@pytest.mark.parametrize('case',['unowned','unmarked','ally','out_of_range','unperceived','legacy'])
def test_ambush_admission_and_unstamped_inertia(tmp_path,case):
    def legacy(bundle):
        if case=='legacy':
            for row in bundle.get('typed_reactions',[]):
                if row.get('feature_id')==AMBUSH:
                    row['effects']=[e for e in row['effects'] if e.get('type')!='shadow_ambush_policy']
    c,t,m=fight(tmp_path,[] if case=='unowned' else [AMBUSH],
        prepare=[] if case=='unmarked' else [MARK], prepare_target='ALLY_OR_SELF' if case=='ally' else 'HOSTILE_ENTITY',
        right_team='team:factory' if case=='ally' else 'team:opponents', bundle_edit=legacy, arena_edit=dim_arena,
        cause=[{'type':'teleport','applies_to':'self','distance_ft':120}] if case=='out_of_range' else
              [{'type':'condition','applies_to':'self','condition':'hidden','duration':'one_minute'}] if case=='unperceived' else [])
    if case!='unmarked':settle(lambda a:act(t,m,'Prepare',a,target_id=RIGHT))
    turn(t,m,RIGHT)
    if case=='out_of_range':
        settle(lambda a:act(t,m,'Cause',a),lambda p:[max((o['id'] for o in p['choice']['options']), key=lambda i:sum(abs(int(v)-b) for v,b in zip(i.removeprefix('cell:').split(','),(3,6))))])
        e=reload(c,m)
        assert e._distance_actor_to_actor(e.state.actors[LEFT],e.state.actors[RIGHT])>60
    if case=='unperceived':settle(lambda a:act(t,m,'Cause',a))
    if case=='ally':c.set_controller_mode(m,actor_id=LEFT,controller_mode='LOCAL_AUTO')
    settle(lambda a:act(t,m,'end',a))
    e=reload(c,m)
    assert not ambush_events(e)


@pytest.mark.parametrize('darkness,magical',[(True,False),(True,True),(False,False)])
@pytest.mark.parametrize('ai',[False,True])
def test_mantle_ordinary_darkness_only_and_concentration_cleanup(tmp_path,darkness,magical,ai):
    c,t,m=fight(tmp_path,[MANTLE],prepare=[{'type':'zone'}],prepare_target='SELF',
        prepare_zone_spec={'shape':'sphere','size_ft':10,'centered_on_self':True,'name':'Test darkness',
            'duration':{'kind':'minutes','amount':10},'obscured':'heavy',
            'visual':{'darkness':darkness,'magical':magical,'material':'darkness' if darkness else 'fog'}},
        extra_actions=[('Break concentration',{'effects':[{'type':'damage','flat':100,'damage_types':['fire'],'applies_to':'self'}]})])
    settle(lambda a:act(t,m,'Prepare',a))
    e=reload(c,m)
    assert zones.hidden_from(e,e.state.actors[LEFT],e.state.actors[RIGHT])
    settle(action_sender(c,t,m,'Shadow Mantle',ai=ai))
    e=reload(c,m)
    assert e.state.actors[LEFT].resources['resource:core.qi']==97
    assert zones.hidden_from(e,e.state.actors[LEFT],e.state.actors[RIGHT])!=(darkness and not magical)
    assert zones.hidden_from(e,e.state.actors[RIGHT],e.state.actors[LEFT])
    if ai:c.set_controller_mode(m,actor_id=LEFT,controller_mode='MANUAL')
    settle(lambda a:act(t,m,'Break concentration',a))
    e=reload(c,m)
    assert zones.hidden_from(e,e.state.actors[LEFT],e.state.actors[RIGHT])
    assert not any(r.get('shadow_mantle_sight') for r in condition_rules(e.state.actors[LEFT]))


def test_ai_crossing_invites_only_ally_with_enemy_adjacent(tmp_path):
    c,t,m=triple_fight(tmp_path,['TAL_SHADOW_SHADOW_STEP','TAL_SHADOW_TWO_SHADOWS_CROSSING'],third_ally=True,arena_edit=dim_arena)
    records=[]
    real=c.controller
    class RecordingController:
        def choose_reaction(self, context):
            records.append(context.model_dump(mode='json'))
            return real.choose_reaction(context)
        def __getattr__(self, name):return getattr(real,name)
    c.controller=RecordingController()
    c.set_controller_mode(m,actor_id=OTHER,controller_mode='LOCAL_AUTO')
    label='Shadow Step + Two Shadows Crossing'
    # Use a real AI primary-action adapter; the owner and ally answer their
    # travel choices automatically, with an opponent in the same invitation range.
    settle(action_sender(c,t,m,label,ai=True))
    invitations=[r for r in records if 'shadow_crossing' in str(r) and 'Invite' in str(r)]
    assert invitations, records
    assert all(set(r['legal_option_ids'])=={OTHER} for r in invitations)
    e=reload(c,m)
    hops=[v for v in e.events if v.event_type=='MOVEMENT_COMMITTED' and v.payload.get('teleport')]
    assert any(v.actor_id==OTHER for v in hops)
    assert not any(v.actor_id==RIGHT for v in hops)
    assert e.state.actors[RIGHT].position.x==4 and e.state.actors[RIGHT].position.y==6


@pytest.mark.parametrize('damage_type,loss',[('psychic',20),('necrotic',20),('fire',40)])
def test_mantle_resistances_and_stealth_remain_native_without_reminders(tmp_path,damage_type,loss):
    c,t,m=fight(tmp_path,[MANTLE],prepare_target='ALLY_OR_SELF',
        prepare=[{'type':'skill_check','ability':'dex','skill':'Stealth','dc':15,'applies_to':'self'}],
        cause=[{'type':'damage','flat':40,'damage_types':[damage_type],'applies_to':'target'}])
    settle(lambda a:act(t,m,'Shadow Mantle',a))
    settle(lambda a:act(t,m,'Prepare',a,target_id=LEFT))
    e=reload(c,m)
    assert [v for v in e.events if v.event_type=='CHECK_ROLLED'][-1].payload['actor']['mode']=='ADVANTAGE'
    assert not any(v.event_type=='GM_RIDER' and MANTLE in str(v.source_definition_id) for v in e.events)
    turn(t,m,RIGHT)
    settle(lambda a:act(t,m,'Cause',a,target_id=LEFT))
    assert reload(c,m).state.actors[LEFT].current_hp==1000-loss


def test_mantle_real_opportunity_has_disadvantage_ordinary_attack_does_not(tmp_path):
    c,t,m=fight(tmp_path,[MANTLE],cause=ATTACK)
    turn(t,m,RIGHT);turn(t,m,LEFT)
    settle(lambda a:act(t,m,'Shadow Mantle',a))
    c.set_controller_mode(m,actor_id=RIGHT,controller_mode='LOCAL_AUTO')
    def walk(answers):
        state=t.state(m);menu=state['menu']
        cid=next(o['candidate_id'] for o in menu['moves'] if o['destination']=={'x':2,'y':6})
        return t.act(m,cid,menu['decision_id'],menu['state_version'],state['last_sequence'],answers)
    settle(walk)
    e=reload(c,m)
    rolls=[v for v in e.events if v.event_type=='ATTACK_ROLLED' and v.actor_id==RIGHT]
    assert rolls and rolls[-1].payload['mode']=='DISADVANTAGE'
    c.set_controller_mode(m,actor_id=RIGHT,controller_mode='MANUAL')
    turn(t,m,RIGHT)
    settle(lambda a:act(t,m,'Cause',a,target_id=LEFT))
    e=reload(c,m)
    assert [v for v in e.events if v.event_type=='ATTACK_ROLLED' and v.actor_id==RIGHT][-1].payload['mode']=='NORMAL'


def test_mantle_expires_at_one_minute_with_sight_and_opportunity_protection(tmp_path):
    c,t,m=fight(tmp_path,[MANTLE],maximum_rounds=12)
    settle(lambda a:act(t,m,'Shadow Mantle',a))
    assert any(r.get('shadow_mantle_sight') for r in condition_rules(reload(c,m).state.actors[LEFT]))
    for _ in range(10):turn(t,m,RIGHT);turn(t,m,LEFT)
    e=reload(c,m)
    assert not any(r.get('shadow_mantle_sight') or r.get('shadow_mantle_opportunity') for r in condition_rules(e.state.actors[LEFT]))


def test_manual_crossing_caster_chooses_companion_arrival(tmp_path):
    c,t,m=triple_fight(tmp_path,['TAL_SHADOW_SHADOW_STEP','TAL_SHADOW_TWO_SHADOWS_CROSSING'],third_ally=True,arena_edit=dim_arena)
    def choices(prompt):
        source=prompt['context']['reaction_source_id']
        if source.endswith('shadow_crossing_arrival'):return ['cell:6,5']
        if source.endswith('shadow_crossing'):return [OTHER]
        if source.endswith('shadow_crossing_consent'):return ['travel']
        options=prompt.get('choice',{}).get('options',[])
        if any(o['id']=='cell:6,6' for o in options):return ['cell:6,6']
        return [o['id'] for o in options[:1]]
    _,p=settle(action_sender(c,t,m,'Shadow Step + Two Shadows Crossing'),choices)
    assert any(r['context']['reaction_source_id'].endswith('shadow_crossing_arrival') for r in p)
    e=reload(c,m)
    assert (e.state.actors[LEFT].position.x,e.state.actors[LEFT].position.y)==(6,6)
    assert (e.state.actors[OTHER].position.x,e.state.actors[OTHER].position.y)==(6,5)
    assert (e.state.actors[RIGHT].position.x,e.state.actors[RIGHT].position.y)==(4,6)


@pytest.mark.parametrize('ai',[False,True])
def test_ambush_marked_ally_requires_explicit_manual_use(tmp_path,ai):
    c,t,m=fight(tmp_path,[AMBUSH],prepare=[MARK],prepare_target='ALLY_OR_SELF',right_team='team:factory')
    settle(lambda a:act(t,m,'Prepare',a,target_id=RIGHT))
    turn(t,m,RIGHT)
    if ai:c.set_controller_mode(m,actor_id=LEFT,controller_mode='LOCAL_AUTO')
    _,p=settle(lambda a:act(t,m,'end',a))
    e=reload(c,m)
    assert bool(p)==(not ai)
    assert len(ambush_events(e))==(0 if ai else 1)
    assert e.state.actors[LEFT].resources['resource:core.qi']==(100 if ai else 98)
    assert (e.state.actors[RIGHT].current_hp<1000)==(not ai)


@pytest.mark.parametrize('mechanic,scenario', [
    (AMBUSH, 'ambush'), (MANTLE, 'mantle'),
    ('TAL_SHADOW_TWO_SHADOWS_CROSSING', 'crossing')])
def test_shadow_single_reviewed_definition_after_accepted_intent_and_reload(tmp_path, mechanic, scenario):
    # Runtime receipts exercise the reviewed result through accepted table
    # intents and cold replay; the source invariant catches filename overrides.
    if scenario=='ambush':
        test_ambush_decline_commits_no_payment_or_outcome(tmp_path)
    elif scenario=='mantle':
        test_mantle_resistances_and_stealth_remain_native_without_reminders(tmp_path,'psychic',20)
    else:
        test_manual_crossing_caster_chooses_companion_arrival(tmp_path)
    import json
    from tests.h1_support import ROOT
    directory=ROOT/'authority/typed_mechanics'
    files=[directory/'reviewed_final.json', *sorted((directory/'reviewed_final.d').glob('*.json'))]
    definitions=[p.name for p in files if p.exists() and mechanic in json.loads(p.read_text()).get('mechanics',{})]
    assert definitions==['riders_lane10.json'], definitions
