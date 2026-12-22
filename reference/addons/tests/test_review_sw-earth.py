"""Printed-text regressions for Earth, Equipment, and Fate."""
import pytest
import copy
import json
from functools import lru_cache
from pathlib import Path

from combat import typed_executor as te, typed_reactions as tr, zones
from combat.factory_compiler import compile_character
from tests.h1_support import FOE as H1_FOE
from combat.gate2_runtime_models import ActionIntent
from tests.test_auto_support import ME, _engine
from tests.test_zones import SHEET

ROOT=Path(__file__).resolve().parents[1]
AUTH=json.loads((ROOT/'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
E,Q,F='TAL_EARTH_','tianxia.talent.equipment.','TAL_FATE_'

@lru_cache(maxsize=None)
def compiled(key,cl=20,dc=50,extras=()):
    sphere=AUTH[key]['sphere_id']
    bases=[k for k,v in AUTH.items() if v.get('sphere_id')==sphere and v.get('kind')=='base_ability']
    return compile_character({**SHEET,
        'equipment':[{'starting_kit':{'items':[{'item_id':'tianxia.mortal.weapon.jian','quantity':1}]}}],
        'identity':{**SHEET['identity'],'cultivation_level':cl},
        'ability_scores_and_statistics':{**SHEET['ability_scores_and_statistics'],'technique_save_dc':dc,
            'technique_attack_bonus':40,'primary_resource':{'name':'Qi','maximum':100}},
        'spheres_and_talents':{'sphere_record_ids':[sphere],
            'learned_talent_record_ids':list(dict.fromkeys([*bases,key,*extras]))}},actor_id=ME)

def fight(key,cl=20,dc=50,extras=()):
    b=copy.deepcopy(compiled(key,cl,dc,extras));e=_engine(b)
    me,foe=e.state.actors[ME],e.state.actors[H1_FOE]
    me.maximum_hp=me.current_hp=foe.maximum_hp=foe.current_hp=2000
    foe.armor_class=-50
    me.resources['resource:core.martial_focus']=1
    return b,e,me,foe

def cast(e,name,at=None,target=None,contains=''):
    cs=[c for c in e.legal_candidates() if name in c.display_name and contains in c.display_name
        and (at is None or c.destination and (c.destination.x,c.destination.y)==at)
        and (target is None or target in c.target_ids)]
    assert cs,(name,contains,at,target)
    pos=e.state.actors[H1_FOE].position
    c=min(cs,key=lambda c:(len(c.display_name),0 if c.destination is None else abs(c.destination.x-pos.x)+abs(c.destination.y-pos.y)))
    e.execute_intent(ActionIntent(intent_id='review',decision_id=c.decision_id,candidate_id=c.candidate_id,
        state_version=c.state_version,actor_id=ME,target_ids=c.target_ids,destination=c.destination))

def ally(e,me):
    a=me.model_copy(deep=True);a.entity_id='review:ally';a.position=a.position.model_copy(update={'y':7})
    e.state.actors[a.entity_id]=a
    return a

def rolls(e,kind):return [r for r in e.rolls if r.reason.startswith(kind+':')]
def marked(a):return te.bears_mark(a,ME,'Burden Mark')
def has(a,slug):return any(c.condition_id=='condition:typed.'+slug for c in a.conditions.values())


def test_foundation_waits_for_exactly_ten_feet_of_willing_movement():
    _,e,_,foe=fight('EARTH_BASE_SET_FOUNDATION');cast(e,'Set Foundation')
    assert not marked(foe)
    start=foe.position.model_copy();end=start.model_copy(update={'x':start.x+2})
    foe.position=end;zones.on_moved(e,foe,start,end,forced=True);assert not marked(foe)
    foe.position=start;foe.position=end;zones.on_moved(e,foe,start,end)
    assert marked(foe)
    e.end_turn();e.end_turn();assert marked(foe)






















































