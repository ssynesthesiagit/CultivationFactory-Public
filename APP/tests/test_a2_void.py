"""Void Shell delivery gating and the sovereign free Empty Step, through CombatService and cold reload.

The No-Purchase Body pressure prompt, the Void-Sovereign miss step, the
sovereign-granted Empty Step and two-creature Void Needle were implemented only
by the stripped combat/ext/void_riders.py add-on (STRIPALL 2026-12-07); their
table tests were cut with that add-on and stay accepted debt until a typed-data
lane reimplements them in the engine.
"""
import pytest
from tests.auto_worker1_support import LEFT, RIGHT, fight, reload, action_sender
from tests.void_support import settle, turn, cell_send

SHELL='tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#void_shell'
PURCHASE='tianxia.talent.void.core_void_nullification#no_purchase_body'
SOVEREIGN='tianxia.talent.void.void_sovereign_incarnation_sovereign_form'
STEP='TAL_VOID_EMPTY_STEP'


def attack(kind='cultivation_melee', damage=False):
    return [{'type':'attack','attack_kind':kind,'count':1,
             'on_hit':([{'type':'damage','flat':1,'damage_types':['force']}] if damage else [])}]


def accurate(bundle):
    for action in bundle['action_catalog']:
        if action['display_name']=='Cause':
            action['parameters']['typed']['numbers']['attack_bonus']=100
            action['parameters']['typed']['range_ft']=None


def landing(p,x,y):
    options=(p.get('choice') or {}).get('options') or []
    ids=[o['id'] for o in options]
    wanted=f'{x},{y}'
    return [next(i for i in ids if i.endswith(wanted))] if any(i.endswith(wanted) for i in ids) else ids[:max(1,(p.get('choice') or {}).get('minimum',1))]


@pytest.mark.parametrize('kind',['cultivation_ranged','weapon'])
def test_shell_does_not_retaliate_for_other_attack_deliveries(tmp_path,kind):
    c,t,m=fight(tmp_path,[SHELL],cause=attack(kind),right_score=214,bundle_edit=accurate)
    settle(action_sender(c,t,m,'Void Shell'))
    turn(t,m,RIGHT)
    settle(action_sender(c,t,m,'Cause',target_id=LEFT))
    assert reload(c,m).state.actors[RIGHT].current_hp==1000


def test_shell_legacy_saved_packet_keeps_damage_timing(tmp_path):
    def legacy(bundle):
        for a in bundle['action_catalog']:
            typed=a.get('parameters',{}).get('typed',{})
            typed['effects']=[r for r in typed.get('effects',[]) if r.get('condition')!='void_shell_hits']
    c,t,m=fight(tmp_path,[SHELL],cause=attack(),right_score=214,bundle_edit=lambda b:(legacy(b),accurate(b)))
    settle(action_sender(c,t,m,'Void Shell'))
    turn(t,m,RIGHT);settle(action_sender(c,t,m,'Cause',target_id=LEFT))
    assert reload(c,m).state.actors[RIGHT].current_hp==1000


def test_no_purchase_without_shell_has_no_prompt(tmp_path):
    c,t,m=fight(tmp_path,[PURCHASE],cause=attack('weapon'),right_score=214,bundle_edit=accurate)
    turn(t,m,RIGHT)
    _,prompts=settle(action_sender(c,t,m,'Cause',target_id=LEFT))
    assert not prompts
    assert not reload(c,m).state.actors[RIGHT].conditions


def test_sovereign_costless_step_at_zero_cp_is_once_per_turn(tmp_path):
    c,t,m=fight(tmp_path,[SOVEREIGN,STEP],prepare_target='SELF',prepare=[{'type':'spend_resource','resource_id':'resource:core.qi','flat':100}])
    settle(action_sender(c,t,m,'Void-Sovereign Incarnation'))
    turn(t,m,RIGHT);turn(t,m,LEFT)
    settle(action_sender(c,t,m,'Prepare'))
    assert reload(c,m).state.actors[LEFT].resources['resource:core.qi']==0
    settle(cell_send(t,m,'Empty Step (no cost)',(2,6)),lambda p: landing(p,2,6))
    assert reload(c,m).state.actors[LEFT].position.x==2
    assert not any(g['label']=='Empty Step (no cost)' for g in t.state(m)['menu']['actions'])
    turn(t,m,RIGHT);turn(t,m,LEFT)
    assert any(g['label']=='Empty Step (no cost)' for g in t.state(m)['menu']['actions'])
