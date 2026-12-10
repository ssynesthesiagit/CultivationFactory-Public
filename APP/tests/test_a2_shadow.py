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


def test_mantle_expires_at_one_minute_with_sight_and_opportunity_protection(tmp_path):
    c,t,m=fight(tmp_path,[MANTLE],maximum_rounds=12)
    settle(lambda a:act(t,m,'Shadow Mantle',a))
    assert any(r.get('shadow_mantle_sight') for r in condition_rules(reload(c,m).state.actors[LEFT]))
    for _ in range(10):turn(t,m,RIGHT);turn(t,m,LEFT)
    e=reload(c,m)
    assert not any(r.get('shadow_mantle_sight') or r.get('shadow_mantle_opportunity') for r in condition_rules(e.state.actors[LEFT]))


@pytest.mark.parametrize('mechanic,scenario', [
    (MANTLE, 'mantle')])
def test_shadow_single_reviewed_definition_after_accepted_intent_and_reload(tmp_path, mechanic, scenario):
    # Runtime receipts exercise the reviewed result through accepted table
    # intents and cold replay; the source invariant catches filename overrides.
    # The ambush and crossing scenarios lived in the stripped shadow add-on
    # (reference/addons/combat/ext/shadow.py); their tests are cut with it.
    test_mantle_resistances_and_stealth_remain_native_without_reminders(tmp_path,'psychic',20)
    import json
    from tests.h1_support import ROOT
    directory=ROOT/'authority/typed_mechanics'
    files=[directory/'reviewed_final.json', *sorted((directory/'reviewed_final.d').glob('*.json'))]
    definitions=[p.name for p in files if p.exists() and mechanic in json.loads(p.read_text()).get('mechanics',{})]
    assert definitions==['riders_lane10.json'], definitions



