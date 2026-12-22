"""Brute second pass through table intents, CombatService and cold replay."""
import pytest
from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, reload, settle, turn
from tests.cw2_service_support import seal
from tests.r1i_service_support import force_ai_candidate
from combat.creature_passage import NAMED


@pytest.fixture
def pin_dice(monkeypatch):
    """Pin draws by seed and counter, identically for preview, commit and reload.

    Same pattern as tests/test_p15_save_condition_duration.py: the recorded
    counter identifies the same draw on every cloned engine, so a pinned
    repeat-save roll lands on the committed repeat, not on a preview.
    """
    from combat.gate2_rolls import DeterministicRollAuthority
    original = DeterministicRollAuthority._die
    pinned = {}

    def die(roller, sides):
        key = (roller.seed, roller.counter)
        if key not in pinned:
            return original(roller, sides)
        value = pinned[key]
        assert 1 <= value <= sides
        counter = roller.counter
        roller.counter += 1
        return value, counter

    monkeypatch.setattr(DeterministicRollAuthority, "_die", die)

    def pin(engine, values):
        for offset, value in enumerate(values):
            key = (engine.roller.seed, engine.roller.counter + offset)
            assert key not in pinned or pinned[key] == value
            pinned[key] = value

    return pin




@pytest.mark.parametrize('auto,success',[(False,False),(True,True)])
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


@pytest.mark.parametrize('auto,success,cl,count',[
    (False,False,5,5),(False,False,10,7),(False,False,15,9),(False,True,5,5),(True,False,10,7)])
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
    assert bool(held)==(not success)
    if held:
        # Bible (12_brute.md:77): Deafened for 1 minute (repeat save end of turn); the foe's
        # -100 CON makes every repeat fail, so the printed minute is the expiry: one_minute
        # is exactly 10 rounds on the round clock, at the same slot (typed_conditions.json).
        round_end=int(held[0].expires_on.split(':')[1])
        assert round_end==before.state.round_number+10
        if cl != 5: return
        if auto: combat.set_controller_mode(mid,actor_id=OWNER,controller_mode='MANUAL')
        slot=int(held[0].expires_on.split(':')[2])
        for _ in range(80):
            current=reload(tmp_path,mid)
            if (current.state.round_number,current.state.current_slot_index)>=(round_end,slot):break
            settle(table,mid,table.state(mid)['menu']['end_turn'])
        assert not any(c.condition_id=='condition:typed.deafened' for c in reload(tmp_path,mid).state.actors[FOE].conditions.values())


def test_clap_deafened_repeat_save_success_removes_at_foe_end_turn(tmp_path,pin_dice):
    # Bible (12_brute.md:77): Deafened for 1 minute (repeat save end of turn). The foe's
    # CON bonus is 0, so the pinned initial roll (1) fails the DC 16 save and the pinned
    # repeat roll (20) succeeds it: the repeat success alone must remove Deafened at the
    # foe's end of turn, long before the 10-round cap above.
    def prepare(bs):
        bs[0]['actor_template']['saving_throws']['STR']=9
        for action in bs[0]['action_catalog']:
            typed=(action.get('parameters') or {}).get('typed') or {}
            if typed.get('source')=='TAL_BRUTE_THUNDEROUS_CLAP':typed['numbers']['key_mod']=7
        for b in bs:
            b['actor_template']['saving_throws']['CON']=0
            seal(b)
    combat,table,mid=fixture(tmp_path,['TAL_BRUTE_THUNDEROUS_CLAP'],cl=5,
        foe_position={'x':4,'y':5},ally_position={'x':4,'y':6},bundle_transform=prepare)
    before=reload(tmp_path,mid)
    pin_dice(before,[1,1,1,1,1,1])
    cid=candidate(combat,mid,'Thunderous Clap').candidate_id
    settle(table,mid,cid)
    e=reload(tmp_path,mid)
    assert any(c.condition_id=='condition:typed.deafened' for c in e.state.actors[FOE].conditions.values())
    pin_dice(e,[20])
    for _ in range(8):
        menu=table.state(mid)['menu']
        settle(table,mid,menu['end_turn'])
        if menu['actor_id']==FOE:break
    e=reload(tmp_path,mid)
    assert not any(c.condition_id=='condition:typed.deafened' for c in e.state.actors[FOE].conditions.values())
    assert any(ev.event_type=='CONDITION_REMOVED' and ev.payload.get('repeat_save') is True
               and FOE in ev.target_ids for ev in e.events)


@pytest.mark.parametrize('success',[False,True])
def test_palm_hits_enemies_only_in_cone(tmp_path,pin_dice,success):
    # Bible (12_brute.md:128-132): 60-ft cone affects enemies (and objects/Barriers);
    # the ally standing in the cone between owner and foe must make no save and take
    # no damage. Foe STR +/-100 forces the save outcome; damage dice are pinned low.
    def prepare(bs):
        for b in bs:
            b['actor_template']['saving_throws']['STR']=100 if success else -100
            seal(b)
    combat,table,mid=fixture(tmp_path,['TAL_BRUTE_MOUNTAIN_MOVING_PALM'],cl=15,
        foe_position={'x':6,'y':6},ally_position={'x':4,'y':6},bundle_transform=prepare)
    before=reload(tmp_path,mid); hp={aid:a.current_hp for aid,a in before.state.actors.items()}
    pin_dice(before,[1]+[1]*14)
    cid=candidate(combat,mid,'Mountain-Moving Palm',at=(6,6)).candidate_id
    settle(table,mid,cid)
    e=reload(tmp_path,mid)
    assert e.state.actors[ALLY].current_hp==hp[ALLY]
    assert not any(ev.event_type=='SAVE_ROLLED' and ev.actor_id==ALLY for ev in e.events)
    assert e.state.actors[FOE].current_hp<hp[FOE]
    assert any(c.condition_id=='condition:typed.prone' for c in e.state.actors[FOE].conditions.values())==(not success)


def test_clap_compiled_costs_offer_martial_focus_and_4cp():
    # Bible (12_brute.md:74-78): Thunderous Clap costs Martial Focus or 4 CP. The
    # compiled catalog must carry both payment rows, not the Focus row alone.
    bundle=compile_character(sheet(['TAL_BRUTE_THUNDEROUS_CLAP'],cl=5,primary='Qi'),actor_id=OWNER)
    costs={tuple(map(tuple,a['costs'])) for a in bundle['action_catalog']
           if a['display_name'].startswith('Thunderous Clap')}
    assert (('resource:core.martial_focus',1),) in costs
    assert (('resource:core.qi',4),) in costs


def test_ward_compiled_radius_scales_by_realm(tmp_path):
    # Bible (52_protection.md:37-40): Ward radius 20 ft Mortal, 25 ft Foundation,
    # 30 ft Core, 40 ft Nascent. At CL 10 (Core) the compiled Ward action must
    # carry the 30-ft radius, not the Mortal 20 ft.
    combat,table,mid=fixture(tmp_path,['PROTECTION_BASE_WARD'],cl=10)
    e=reload(tmp_path,mid)
    radii={a.radius_ft for a in e.action_catalog.values()
           if ((a.parameters or {}).get('typed') or {}).get('source')=='PROTECTION_BASE_WARD'}
    assert 30 in radii and 20 not in radii




