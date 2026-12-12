"""Printed Insights through committed table intents, session execution and cold replay."""
import pytest
from tests.auto_worker1_support import fight as service_fight, LEFT, RIGHT, ALLY, act, resolve, turn, reload
from tests.worker2_support import sealed_native_attack
from tests.hunt15_support import action_sender
from combat.gate2_runtime_models import ActionIntent

BOIL='insight.legacy-blood-boil'
EMPOWER='insight.legacy-empowered-technique'
DISTANT='insight.legacy-distant-technique'
MERIDIANS='insight.legacy-enhanced-meridians'
QI='resource:core.qi'
STATE='condition:typed.insights_blood_boil'
THREAD='BLOOD_BASE_BLOOD_THREAD'


def fixture(tmp_path, insights, *, occurrences=(), pb=4, primary='Qi', **kwargs):
    def fields(doc,aid):
        if aid==LEFT:
            doc['spheres_and_talents']['cultivation_insight_record_ids']=list(insights)
            doc['spheres_and_talents']['cultivation_insight_occurrences']=list(occurrences)
    return service_fight(tmp_path,sheet_edit=fields,left_pb=pb,left_resource=primary,**kwargs)


def candidates(combat,mid,name):
    return [c for c in combat._load_session(mid).engine.legal_candidates() if name in c.display_name]


def attack_rolls(engine,aid):
    return [r for r in engine.rolls if r.actor_id==aid and r.reason.startswith('ATTACK:')]


def draw_bow(table,mid):
    """Draw the Dan Gong bow if it is still stowed; its attack is offered only once drawn."""
    menu=table.state(mid)['menu']
    draw=next((g['label'] for g in menu['actions'] if g['label'].startswith('Draw Dan Gong')),None)
    if draw is not None:
        resolve(lambda a:act(table,mid,draw,a))


# Gone with STRIPALL (reference/addons/combat/ext/insights_four.py owned the
# insights_blood_boil effect and its turn-end damage): the melee Advantage /
# incoming-Advantage / turn-damage check and the ranged no-Advantage-and-
# expiry check (the boil state it expired was the add-on's). The compiled
# ranged-delivery check below stays: it pins live weapon classification (a
# bow/thrown/improvised hit staying ranged and not consuming a melee-only
# penalty), which does not need the boil state to bite.


@pytest.mark.parametrize('item_id,variant', [
    ('tianxia.mortal.weapon.dan_gong', 'bow'),
    ('tianxia.mortal.weapon.bi_shou', 'thrown'),
    ('improvised_weapon', 'improvised_thrown'),
])
def test_blood_boil_compiled_ranged_delivery_preserves_melee_only_penalty(tmp_path,item_id,variant):
    """Production compiled ranged variants stay ranged across commit and cold reload."""
    from combat.motion import HEX

    kit={'items':[{'item_id':'tianxia.mortal.weapon.dan_gong'},
                  {'item_id':'tianxia.mortal.weapon.bi_shou'}]}
    combat,table,mid=fixture(tmp_path,[BOIL],left_kit=kit,left_attack_bonus=100,
        positions={LEFT:{'x':3,'y':6},RIGHT:{'x':7,'y':6}},extra_actions=[
            ('Prepare melee-only penalty',{'effects':[{'type':'condition','condition':'current_between_steps',
                'applies_to':'self','expires_on':'UNTIL_REMOVED',
                'condition_data':{'against':RIGHT,'label':'Disadvantage on its next melee attack'}}]})])
    resolve(lambda a:act(table,mid,'Blood Boil',a))
    turn(table,mid,LEFT)
    if variant=='improvised_thrown':
        resolve(lambda a:act(table,mid,'Grab an improvised weapon',a))
    engine=reload(combat,mid)
    actions=[a for a in engine.action_catalog.values() if a.owner_id==LEFT
             and (a.parameters or {}).get('typed',{}).get('range_ft') is not None]
    if variant=='bow':
        action=next(a for a in actions if (a.parameters['typed'].get('weapon') or {}).get('implement_id')==item_id
                    and a.parameters['typed'].get('long_range_ft'))
    elif variant=='thrown':
        action=next(a for a in actions if (a.parameters['typed'].get('weapon') or {}).get('implement_id')==item_id
                    and a.parameters['typed'].get('long_range_ft'))
    else:
        action=next(a for a in actions if a.parameters['typed'].get('source')=='improvised_weapon'
                    and a.parameters['typed'].get('long_range_ft'))
    if variant=='bow':
        draw_bow(table,mid)
    resolve(lambda a:act(table,mid,action.display_name,a,target_id=RIGHT))
    e=reload(combat,mid)
    assert attack_rolls(e,LEFT)[-1].mode=='NORMAL'

    # Now a melee-only penalty is pending against the same creature. A ranged
    # hit neither receives it nor consumes it; the prior attack proves Blood
    # Boil did not grant ranged Advantage when no penalty could cancel it.
    penalty_action_name=action.display_name
    if variant=='thrown':
        # A thrown weapon is expended when released, so use the still-equipped
        # bow to check that the next-melee-only penalty remains pending.
        later=reload(combat,mid)
        penalty_action_name=next(a.display_name for a in later.action_catalog.values()
            if a.owner_id==LEFT and (a.parameters or {}).get('typed',{}).get('range_ft') is not None
            and (a.parameters['typed'].get('weapon') or {}).get('implement_id')=='tianxia.mortal.weapon.dan_gong'
            and a.parameters['typed'].get('long_range_ft'))
    turn(table,mid,RIGHT)
    turn(table,mid,LEFT)
    if variant=='improvised_thrown':
        resolve(lambda a:act(table,mid,'Grab an improvised weapon',a))
    resolve(lambda a:act(table,mid,'Prepare melee-only penalty',a))
    if 'Dan Gong' in penalty_action_name:
        draw_bow(table,mid)
    resolve(lambda a:act(table,mid,penalty_action_name,a,target_id=RIGHT))
    e=reload(combat,mid)
    assert attack_rolls(e,LEFT)[-1].mode=='NORMAL'
    assert any(c.condition_id==HEX and (c.data or {}).get('against')==RIGHT
               for c in e.state.actors[LEFT].conditions.values())


# Gone with STRIPALL for the same reason: the real-reach melee talent and
# unarmed-talent Advantage checks both needed the add-on's Blood Boil state
# (its melee_attacks_have rule); no handler for that condition rule remains
# in APP/combat.


# Gone with STRIPALL (the add-on's compile_resource_definitions hook sized
# the recorded pools): the Qi/Stamina/Resonance bonus entries (108/120/112).
# The kept entry is the live negative: an occurrence naming a pool the
# character does not have invents nothing (maximum stays 100, no Qi pool).
@pytest.mark.parametrize('primary,pools,pb,expected',[
 ('Resonance',['Qi'],4,100)])
def test_enhanced_meridians_recorded_occurrences(tmp_path,primary,pools,pb,expected):
    occ=[{'insight_id':MERIDIANS,'occurrence_id':str(i),'parameters':{'resource_pool':pool}}
         for i,pool in enumerate(pools)]
    combat,table,mid=fixture(tmp_path,[MERIDIANS],primary=primary,occurrences=occ,pb=pb)
    # A real service session intent persists the correctly compiled pool.
    session=combat._load_session(mid)
    c=next(c for c in session.engine.legal_candidates() if c.kind.value=='END_TURN')
    session.submit_intent(ActionIntent(intent_id='enhanced',decision_id=c.decision_id,candidate_id=c.candidate_id,
        state_version=c.state_version,actor_id=c.actor_id,target_ids=c.target_ids,destination=c.destination,option_ids=c.option_ids),primary_decision_record=None,reaction_provider=None)
    e=reload(combat,mid)
    actor=e.state.actors[LEFT];rid='resource:core.'+primary.lower()
    assert actor.resource_maximums[rid]==expected
    assert actor.resources[rid]==expected
    assert 'resource:core.qi' not in actor.resources if primary!='Qi' else True


# Gone with STRIPALL (reference/addons/combat/ext/insights_four.py): Distant
# Technique's doubled-range variants (its compile_actions hook) and Empowered
# Technique's paid damage reroll (its damage_dice_reroll hook) and its two
# hold-stimulus companions at the end of this file. No needle handler for
# choice:needle.insights_empowered remains in APP/combat.

ADAMANTINE='insight.legacy-adamantine-breath'
CUSTODIAN='insight.hollow-script-custodian'
GUARD='tianxia.path.body_refining.feature.stamina_guard'
HOOK='tianxia.talent.chains.restraining_hook'
HOOK_MASTER='insight.hook-master'


# Gone with STRIPALL: Hook Master's range/free-reaction pricing (the
# add-on's compile_resources counter and generic_reaction_payment hook; the
# resource:uses.insight.hook-master counter itself no longer compiles).


# Gone with STRIPALL: Adamantine Breath's paid-guard maximise (the add-on's
# soak_total hook behind choice:needle.insights_adamantine).


# Gone with STRIPALL: Iron Blood Circulation's exact save provenance (the
# add-on's save_effects hook broadened the typed poison row to the disease
# and physical-injury categories this asserted; no such handler remains).


# Gone with STRIPALL: Hollow Script Custodian's extension (the add-on's
# save_final/condition_state hooks behind choice:needle.insights_custodian;
# the extended END_OF_SOURCE_TURN_AT expiry came from there).


# Gone with STRIPALL: Empowered Technique's hold-stimulus companions (the
# critical-damage replacement and the decline-preserves-later-roll checks
# both exercised the add-on's confirmed_damage_roll_adjustment reroll).
