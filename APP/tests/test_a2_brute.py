"""Brute second pass through table intents, CombatService and cold replay."""
import pytest
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, reload, settle, turn
from tests.cw2_service_support import seal
from tests.r1i_service_support import force_ai_candidate
from combat.ext.creature_passage import NAMED




@pytest.mark.parametrize('auto',[False,True])
@pytest.mark.parametrize('success',[False,True])
def test_stomp_printed_every_other_creature_and_user_exclusion(tmp_path,auto,success):
    def prepare(bs):
        for b in bs:
            b['actor_template']['saving_throws']['DEX']=100 if success else -100
            seal(b)
    combat,table,mid=fixture(tmp_path,['TAL_BRUTE_EARTHQUAKE_STOMP'],cl=5,ask=not auto,
        foe_position={'x':4,'y':5},ally_position={'x':4,'y':6},bundle_transform=prepare)
    cid=candidate(combat,mid,'Earthquake Stomp').candidate_id
    if auto: force_ai_candidate(combat,mid,OWNER,cid)
    settle(table,mid,cid,auto=auto)
    e=reload(tmp_path,mid)
    for aid in [ALLY,FOE]:
        assert any(c.condition_id=='condition:typed.prone' for c in e.state.actors[aid].conditions.values())== (not success)
    assert not any(c.condition_id=='condition:typed.prone' for c in e.state.actors[OWNER].conditions.values())


@pytest.mark.parametrize('auto',[False,True])
@pytest.mark.parametrize('success',[False,True])
@pytest.mark.parametrize('cl,count',[(5,2),(11,3),(17,4)])
def test_clap_strength_scaling_half_damage_duration_and_ai_sides(tmp_path,auto,success,cl,count):
    def prepare(bs):
        bs[0]['actor_template']['saving_throws']['STR']=9
        for action in bs[0]['action_catalog']:
            typed=(action.get('parameters') or {}).get('typed') or {}
            if typed.get('source')=='TAL_BRUTE_THUNDEROUS_CLAP':typed['numbers']['key_mod']=7
        for b in bs:
            b['actor_template']['saving_throws']['CON']=100 if success else -100
            seal(b)
    combat,table,mid=fixture(tmp_path,['TAL_BRUTE_THUNDEROUS_CLAP'],cl=cl,ask=not auto,
        foe_position={'x':4,'y':5},ally_position={'x':4,'y':6},bundle_transform=prepare)
    before=reload(tmp_path,mid); hp={aid:a.current_hp for aid,a in before.state.actors.items()}
    cid=candidate(combat,mid,'Thunderous Clap').candidate_id
    if auto:force_ai_candidate(combat,mid,OWNER,cid)
    settle(table,mid,cid,auto=auto)
    e=reload(tmp_path,mid)
    damage=next(x for x in reversed(e.events) if x.event_type=='DAMAGE_COMMITTED' and FOE in x.target_ids)
    rolls=[r for r in e.rolls if 'DAMAGE' in r.reason and 'd8' in r.expression]
    assert rolls and len(rolls[-1].dice)==count and rolls[-1].modifier==2
    assert damage.payload['hp_damage']==(rolls[-1].total//2 if success else rolls[-1].total)
    for aid in [OWNER,ALLY]: assert e.state.actors[aid].current_hp==hp[aid]
    assert e.state.actors[OWNER].resources['resource:core.martial_focus']==0
    held=[c for c in e.state.actors[FOE].conditions.values() if c.condition_id=='condition:typed.deafened']
    duration=[r for r in e.rolls if r.reason=='CONDITION_DURATION']
    assert bool(held)==(not success) and len(duration)==int(not success)
    if held:
        assert 2<=duration[0].total<=5
        round_end=int(held[0].expires_on.split(':')[1])
        assert round_end==before.state.round_number+duration[0].total
        if cl != 5: return
        if auto: combat.set_controller_mode(mid,actor_id=OWNER,controller_mode='MANUAL')
        slot=int(held[0].expires_on.split(':')[2])
        for _ in range(80):
            current=reload(tmp_path,mid)
            if (current.state.round_number,current.state.current_slot_index)>=(round_end,slot):break
            settle(table,mid,table.state(mid)['menu']['end_turn'])
        assert not any(c.condition_id=='condition:typed.deafened' for c in reload(tmp_path,mid).state.actors[FOE].conditions.values())




