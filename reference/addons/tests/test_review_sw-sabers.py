"""Printed-rule regressions for Sabers, Sand, and Scoundrel."""

import copy
import json
from functools import lru_cache
from pathlib import Path

import pytest

from combat import typed_executor as te, typed_reactions as tr, zones
from combat.factory_compiler import compile_character
from tests.h1_support import FOE as H1_FOE
from combat.gate2_runtime_models import ActionIntent
from tests.test_auto_support import ME, _engine
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
AUTH = json.loads((ROOT/'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
S, D, C = 'tianxia.talent.sabers.', 'TAL_SAND_', 'TAL_SCOUNDREL_'


@lru_cache(maxsize=None)
def _compiled(key, cl=20, dc=50, armed=True, extra=(), actor_id=ME):
    sphere = AUTH[key]['sphere_id']
    bases = [k for k,v in AUTH.items() if v.get('sphere_id') == sphere and v.get('kind') == 'base_ability']
    kit = [{'starting_kit': {'items': [{'item_id':'tianxia.mortal.weapon.dao','name':'Dao','quantity':1}]}}] if armed else []
    sheet = {**SHEET, 'equipment':kit,
        'identity': {**SHEET['identity'], 'cultivation_level':cl},
        'ability_scores_and_statistics': {**SHEET['ability_scores_and_statistics'],
            'technique_save_dc':dc, 'technique_attack_bonus':40,
            'primary_resource':{'name':'Qi','maximum':100}},
        'spheres_and_talents': {'sphere_record_ids':[sphere],
            'learned_talent_record_ids':list(dict.fromkeys([*bases,key,*extra]))}}
    return compile_character(sheet, actor_id=actor_id)


def _fight(key, cl=20, dc=50, armed=True, foe_at=(4,6), extra=(), armed_foe=False):
    bundle = copy.deepcopy(_compiled(key,cl,dc,armed,extra))
    engine = _engine(bundle,foe_at=foe_at)
    if armed_foe:
        opponent = copy.deepcopy(_compiled('SABERS_BASE_SABER_LINE_METHOD',armed=True,actor_id=H1_FOE))
        engine = type(engine)(ROOT,match_seed='REVIEW_ARMED',typed_bundles=(bundle,opponent),
            roster_setup={'primary_actor_ids':[ME,H1_FOE],
                'team_by_actor':{ME:'team:a',H1_FOE:'team:b'},
                'starting_positions':{ME:{'x':3,'y':6},H1_FOE:{'x':foe_at[0],'y':foe_at[1]}}})
        engine.state.current_slot_index=engine.state.initiative_order.index(ME)
        engine.state.current_actor_id=ME
        engine._system_start_turn()
    me, foe = engine.state.actors[ME], engine.state.actors[H1_FOE]
    foe.maximum_hp = foe.current_hp = 2000
    foe.armor_class = -50
    me.resources['resource:core.martial_focus'] = 1
    return bundle,engine,me,foe


def _cast(engine,prefix,contains='',target_id=None):
    candidates = [c for c in engine.legal_candidates() if c.display_name.startswith(prefix) and contains in c.display_name
                  and (target_id is None or target_id in c.target_ids)]
    assert candidates,(prefix,contains)
    pos = engine.state.actors[H1_FOE].position
    candidate = min(candidates,key=lambda c:(0 if c.destination is None else abs(c.destination.x-pos.x)+abs(c.destination.y-pos.y),len(c.display_name)))
    engine.execute_intent(ActionIntent(intent_id='review',decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id,state_version=candidate.state_version,actor_id=ME,
        target_ids=candidate.target_ids,destination=candidate.destination))


def _on_my_sand(engine, foe, *, buried=False, terrain='shallow sand terrain'):
    """The printed Target lines (rider lane C4, 2026-09-30): Sand Drag "One creature standing on Sand Terrain you control", Sand
    Coffin "One Buried creature in Sand Terrain you control", Glass Prison "One Buried creature or one creature standing in Deep
    Sand Terrain you control" -- the foe stands in the caster's Sand Terrain (and is Buried) before the cast."""
    from combat import zones
    from combat.gate2_runtime_models import Position, ZoneState

    engine.state.zones['zone:test:sand'] = ZoneState(zone_id='zone:test:sand', source_definition_id='test:sand', owner_id=ME,
        center=foe.position.model_copy(), radius_cells=0, affected_cells=(foe.position.model_copy(),), concentration_link=False,
        duration_rounds=10, created_round=engine.state.round_number,
        trigger_profile={'kind': zones.KIND, 'name': 'Sand', 'terrain': [terrain], 'difficult': 'hostile', 'visual': {'material': 'sand'},
                         'triggers': [], 'numbers': {'pb': 4, 'save_dc': 50}})
    if buried:
        engine._apply_condition(foe, 'condition:typed.buried', 'test:buried', ME, expires_on='UNTIL_REMOVED', data={'escape_dc': 50})


def _mark(engine,foe,name='Opened'):
    engine._apply_condition(foe,te.mark_condition_id(name,ME),'test:mark',ME,expires_on='UNTIL_REMOVED',data={'mark':name,'label':name})


def _ally(engine,me):
    ally = me.model_copy(deep=True)
    ally.entity_id = 'actor:review.ally'
    ally.position = me.position.model_copy(update={'y':me.position.y+1})
    engine.state.actors[ally.entity_id] = ally
    return ally


def _rolls(engine,kind):
    return [r for r in engine.rolls if r.reason.startswith(kind)]


def _damage(engine):
    return [r.expression.removesuffix('+0') for r in _rolls(engine,'DAMAGE:')]


def _conditions(actor,name):
    return [c for c in actor.conditions.values() if c.condition_id == 'condition:typed.'+name]


FORWARD=(S+'forward_cut',)


















def test_hewing_entry_deals_weapon_damage_and_marks_successful_save():
    _,engine,me,foe=_fight(S+'hewing_entry',dc=-50)
    _cast(engine,'Hewing Entry')
    assert _damage(engine)==['1d10+2']
    assert te.bears_mark(foe,ME,'Guard Pressured') and not _conditions(foe,'prone')










@pytest.mark.parametrize('dc,restrained',[(50,True),(-50,False)])
def test_burial_cast_does_not_deal_future_turn_damage(dc,restrained):
    _,engine,me,foe=_fight(D+'BURIAL_OF_THE_NAMELESS_ARMY',dc=dc)
    _cast(engine,'Burial of the Nameless Army')
    assert foe.current_hp==2000 and not _conditions(foe,'reaction_denied')
    assert bool(_conditions(foe,'restrained'))==restrained
    assert _conditions(foe,'buried')










@pytest.mark.parametrize('key,prefix',[(D+'DEVOURING_DUNE_MOUTH','Devouring Dune Mouth'),(D+'QUICKSAND_GATE','Quicksand Gate')])
def test_burial_zones_wait_for_entry_or_start_and_do_not_restrain_fresh_targets(key,prefix):
    _,engine,me,foe=_fight(key)
    _cast(engine,prefix)
    assert not _rolls(engine,'SAVE:') and not _conditions(foe,'restrained')
    zones.on_turn_start(engine,foe)
    assert _conditions(foe,'buried') and not _conditions(foe,'restrained')
    assert foe.current_hp==2000




















@pytest.mark.parametrize('cl,dice',[(5,'2d8'),(11,'3d8'),(17,'4d8')])
def test_sand_needles_scale(cl,dice):
    """The printed Target line is "each within 10 feet of Sand Terrain or a Sand Source", which the row
    now reads, so the foe stands in the caster's Sand Terrain; the case is about the CL damage scale."""
    _,engine,me,foe=_fight(D+'SAND_NEEDLE_VOLLEY',cl=cl)
    _on_my_sand(engine,foe)
    _cast(engine,'Sand Needle Volley')
    assert _damage(engine)==[dice]










def _force_scoundrel_success(engine):
    for bundle in engine.typed_bundle_documents:
        if bundle['actor_id']==ME:bundle.setdefault('skills',{})['Sleight of Hand']=100


def test_steal_voice_does_not_fire_when_the_scoundrel_check_fails():
    _,engine,me,foe=_fight(C+'STEAL_VOICE',dc=50)
    foe.skills.update({'Athletics':100,'Acrobatics':100})
    _cast(engine,'DIRTY TRICK','STEAL VOICE')
    checks=[v for v in engine.events if v.event_type=='CHECK_ROLLED']
    assert checks and not checks[-1].payload['success']
    assert not _conditions(foe,'silenced') and not _rolls(engine,'SAVE:')


def test_counter_theft_uses_a_scoundrel_check_not_a_damaging_attack():
    _,engine,me,foe=_fight(C+'COUNTER_THEFT',armed_foe=True)
    _force_scoundrel_success(engine)
    tr.on_attacked(engine,foe,me,{'attack_kind':'weapon','attack_bonus':40,'range_ft':5})
    assert foe.current_hp==2000 and not _rolls(engine,'ATTACK:')
    assert _rolls(engine,'CHECK:') and _conditions(foe,'disarmed')






@pytest.mark.parametrize('cl',[5,10])
@pytest.mark.parametrize('dc,failed',[(50,True),(-50,False)])
def test_steal_voice_silences_only_on_a_failed_save(cl,dc,failed):
    _,engine,me,foe=_fight(C+'STEAL_VOICE',cl=cl,dc=dc)
    _force_scoundrel_success(engine)
    _cast(engine,'DIRTY TRICK','STEAL VOICE')
    assert bool(_conditions(foe,'silenced'))==failed
    assert bool([c for c in _conditions(foe,'silenced') if c.data.get('repeat_save')])==(failed and cl>=10)
    if failed:
        foe.saving_throws['CON']=-100
        engine.end_turn();engine.end_turn()
        assert bool(_conditions(foe,'silenced'))==(cl>=10)
