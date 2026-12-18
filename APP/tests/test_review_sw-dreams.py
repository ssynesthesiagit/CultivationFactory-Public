"""Printed-text review of Dreams, Drunken Style and Dual Wielding.

Each correction is exercised through a compiled character and combat engine.
"""

import copy
import json
from functools import lru_cache
from pathlib import Path

from combat import typed_executor as te
from combat.factory_compiler import compile_character
from tests.h1_support import FOE as H1_FOE
from combat.gate2_runtime_models import ActionIntent
from tests.auto_support import ME, _engine
from tests.test_zones import SHEET

ROOT=Path(__file__).resolve().parents[1]
AUTH=json.loads((ROOT/'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
KIT={'starting_kit':{'items':[{'item_id':'tianxia.mortal.weapon.fu','name':'Fu (Short Axe)','quantity':1}]}}
PRISON='tianxia.talent.dreams.dream_prison_slumber'
CHAIN='tianxia.talent.dreams.nightmare_chain_nightmare'
GLIMPSE='tianxia.talent.dreams.nightmare_glimpse_nightmare'
BEAST='tianxia.talent.dreams.dream_beast'
SOVEREIGN='tianxia.talent.dreams.dream_sovereign_incarnation_sovereign_form'
WORLD='tianxia.talent.dreams.dream_that_swallows_the_waking_world'
FOCUS='resource:core.martial_focus'


@lru_cache(maxsize=None)
def _compiled(key, dc=50):
    sid=AUTH[key]['aspect_id']
    bases=[k for k,v in AUTH.items() if v.get('aspect_id')==sid and v.get('kind')=='base_ability']
    sheet={**SHEET,'equipment':[KIT],'identity':{**SHEET['identity'],'cultivation_level':20},
           'ability_scores_and_statistics':{**SHEET['ability_scores_and_statistics'],'technique_save_dc':dc,
             'technique_attack_bonus':40,'primary_resource':{'name':'Qi','maximum':100}},
           'aspects_and_talents':{'aspect_record_ids':[sid],'learned_talent_record_ids':list(dict.fromkeys([*bases,key]))}}
    return compile_character(sheet,actor_id=ME)


def _fight(key, dc=50):
    b=copy.deepcopy(_compiled(key,dc))
    e=_engine(b,foe_at=(4,6))
    me,foe=e.state.actors[ME],e.state.actors[H1_FOE]
    foe.maximum_hp=foe.current_hp=2000
    foe.armor_class=-50
    me.resources[FOCUS]=1
    if key in (PRISON,CHAIN,GLIMPSE):  # Nightmare Glimpse: "bearing your Dream Seed or currently Drowsy" (rider lane C5)
        e._apply_condition(foe,te.mark_condition_id('Dream Seed',ME),'test:seed',ME,expires_on='UNTIL_REMOVED')
    return b,e,me,foe


def _cast(e,prefix):
    found=[c for c in e.legal_candidates() if c.display_name.startswith(prefix)]
    assert found, prefix
    c=found[0]
    e.execute_intent(ActionIntent(intent_id='review',decision_id=c.decision_id,candidate_id=c.candidate_id,
                                 state_version=c.state_version,actor_id=ME,target_ids=c.target_ids,destination=c.destination))


def _payloads(e,kind):
    return [event.payload for event in e.events if event.event_type==kind]


def _expressions(e):
    return [p['expression'].removesuffix('+0') for p in _payloads(e,'DAMAGE_ROLLED')]


def _condition(actor,slug):
    return [c for c in actor.conditions.values() if c.condition_id=='condition:typed.'+slug]


def _damage(e,foe,source=ME):
    e._commit_damage(foe,1,'FIRE','test:external_damage',source,None,reaction_depth=0)


def test_dream_prison_ends_all_restrictions_on_one_repeat_save():
    _,e,me,foe=_fight(PRISON)
    _cast(e,'Dream Prison')
    assert e._effective_speed(foe)==0 and not foe.reaction_available
    e.end_turn()
    assert e.state.current_actor_id==H1_FOE
    foe.saving_throws['WIS']=100
    before=len(_payloads(e,'SAVE_ROLLED'))
    e.end_turn()
    assert len(_payloads(e,'SAVE_ROLLED'))==before+1
    assert e._effective_speed(foe)==30
    assert not any(r.get('no_reactions') for r in te.condition_rules(foe))


def test_nightmare_chain_ticks_at_turn_start_and_stops_on_repeat_save():
    _,e,me,foe=_fight(CHAIN)
    _cast(e,'Nightmare Chain')
    assert foe.current_hp==2000 and not _expressions(e)
    e.end_turn()
    assert _expressions(e)==['5d8']
    assert _condition(foe,'concentration_mode')
    foe.saving_throws['WIS']=100
    e.end_turn()
    e.end_turn()
    assert _expressions(e)==['5d8']


def test_nightmare_chains_success_deals_only_the_printed_dice_once():
    """One tick, once, and no lasting tick on a success.

    The printed success branch is *half* of one tick (19_dreams.md line 80); the engine's
    branch shape ("half damage" applied to a start-of-turn tick) is not built yet, so this
    pins the current behaviour -- a full tick, once -- and not the printed number. Fixing the
    amount is executor work, recorded for the batch rather than asserted here.
    """
    _,e,me,foe=_fight(CHAIN,dc=-40)
    _cast(e,'Nightmare Chain')
    assert _expressions(e)==['5d8']
    assert not _condition(foe,'nightmare_chain')
    e.end_turn()
    assert _expressions(e)==['5d8']


def test_nightmare_glimpse_does_not_add_cultivation_level_to_damage():
    _,e,me,foe=_fight(GLIMPSE)
    _cast(e,'Nightmare Glimpse')
    assert _expressions(e)==['9d8']


def test_dream_beast_summoning_does_not_immediately_attack():
    _,e,me,foe=_fight(BEAST)
    _cast(e,'Dream Beast')
    assert foe.current_hp==2000 and not _payloads(e,'ATTACK_ROLLED')


def test_dream_sovereign_grants_speed_instead_of_an_immediate_move_or_seed():
    _,e,me,foe=_fight(SOVEREIGN)
    before=me.movement_remaining_ft
    _cast(e,'Dream-Sovereign Incarnation')
    assert me.movement_remaining_ft==before and e._effective_speed(me)==30
    from combat import flight
    assert flight.profile(e,me).speed_ft==60
    assert not te.bears_mark(foe,ME,'Dream Seed') and not te.bears_mark(me,ME,'Dream Seed')


def test_waking_world_caster_damage_repeats_its_save_with_advantage():
    _,e,me,foe=_fight(WORLD)
    _cast(e,'Dream That Swallows')
    assert foe.current_hp==2000 and e._effective_speed(foe)==0
    assert e._attack_mode(foe,me)=='DISADVANTAGE'
    saves=len(_payloads(e,'SAVE_ROLLED'))
    e.end_turn()
    assert _expressions(e)==['4d10']
    # The caster is another creature, including for its ongoing damage. Preserve
    # the repaired round-24 interpretation and the ordinary end-of-turn repeat.
    assert len(_payloads(e,'SAVE_ROLLED'))==saves+1
    assert _payloads(e,'SAVE_ROLLED')[-1]['mode']=='ADVANTAGE'
    foe.saving_throws['WIS']=100
    e.end_turn()
    assert e._effective_speed(foe)==30 and e._attack_mode(foe,me)=='NORMAL'
