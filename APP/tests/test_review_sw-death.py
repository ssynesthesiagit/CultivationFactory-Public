"""Printed-text regressions for Death, Destruction, and Disease."""
import copy
import json
from functools import lru_cache
from pathlib import Path

import pytest

from combat import typed_executor as te, typed_reactions as tr, zones
from combat.factory_compiler import compile_character
from tests.h1_support import FOE as H1_FOE
from combat.gate2_runtime_models import ActionIntent
from tests.auto_support import ME, _engine
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
# The recipient policy every harmful area carries beside its geometry (owner ruling 2026-10-06,
# docs/rules/AREA_RECIPIENTS.md, applied by combat/area_recipients.py scoped_area). Geometry and policy are
# asserted apart, so a stray geometry key still fails and a new general policy field is a deliberate edit.
AREA_POLICY_KEYS = ('recipients', 'harmful_recipients', 'harmful_recipient_override', 'include_self', 'exclude_self')
AUTH = json.loads((ROOT / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
D, I = 'TAL_DEATH_', 'tianxia.talent.disease.'


@lru_cache(maxsize=None)
def _compiled(key, cl=20, dc=50):
    aspect = AUTH[key]['aspect_id']
    bases = [k for k, v in AUTH.items() if v.get('aspect_id') == aspect and v.get('kind') == 'base_ability']
    return compile_character({**SHEET,
        'equipment': [{'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.jian', 'quantity': 1}]}}],
        'identity': {**SHEET['identity'], 'cultivation_level': cl},
        'ability_scores_and_statistics': {**SHEET['ability_scores_and_statistics'], 'technique_save_dc': dc,
            'technique_attack_bonus': 40, 'primary_resource': {'name': 'Qi', 'maximum': 100}},
        'aspects_and_talents': {'aspect_record_ids': [aspect],
        'learned_talent_record_ids': list(dict.fromkeys([*bases, key]))}}, actor_id=ME,
        summon_plan=None)


def _fight(key, cl=20, dc=50, foe_at=(4, 6)):
    b = copy.deepcopy(_compiled(key, cl, dc)); e = _engine(b, foe_at=foe_at)
    me, foe = e.state.actors[ME], e.state.actors[H1_FOE]
    me.maximum_hp = me.current_hp = foe.maximum_hp = foe.current_hp = 2000
    foe.armor_class = -50
    me.resources['resource:core.martial_focus'] = 1
    return b, e, me, foe


def _cast(e, name, at=None, target=None, contains=''):
    cs = [c for c in e.legal_candidates() if name in c.display_name and contains in c.display_name
        and (at is None or c.destination and (c.destination.x, c.destination.y) == at)
        and (target is None or target in c.target_ids)]
    assert cs, (name, contains, at, target)
    pos = e.state.actors[H1_FOE].position
    c = min(cs, key=lambda c: (len(c.display_name), 0 if c.destination is None else abs(c.destination.x-pos.x)+abs(c.destination.y-pos.y)))
    e.execute_intent(ActionIntent(intent_id='review', decision_id=c.decision_id, candidate_id=c.candidate_id,
        state_version=c.state_version, actor_id=ME, target_ids=c.target_ids, destination=c.destination))


def _cond(actor, slug):
    return [c for c in actor.conditions.values() if c.condition_id == 'condition:typed.' + slug]


def _rolls(e, prefix='DAMAGE:'):
    return [r for r in e.rolls if r.reason.startswith(prefix)]


def _target_damage_rolls(e, target_id=H1_FOE):
    ids={event.payload['roll_id'] for event in e.events if event.event_type=='DAMAGE_ROLLED' and target_id in event.target_ids}
    return [r for r in e.rolls if r.roll_id in ids]


def _ally(e, me):
    ally = me.model_copy(deep=True); ally.entity_id = 'review:ally'
    ally.position = ally.position.model_copy(update={'y': 7}); e.state.actors[ally.entity_id] = ally
    return ally


def _mark(e, target):
    e._apply_condition(target,te.mark_condition_id('Contagion Token',ME),'test',ME,expires_on='UNTIL_REMOVED')


def test_bone_bastion_does_not_give_an_ally_the_objects_defenses():
    _,e,me,_=_fight('tianxia.talent.death.bone_bastion_ghost_lantern_deathly_passage_soul_hook#bone_bastion');ally=_ally(e,me)
    _cast(e,'Bone Bastion',target=ally.entity_id)
    assert ally.temporary_hp==0
    assert not any(m.target_field=='damage_immunity' for m in ally.modifiers.values())


def test_bone_ward_does_not_add_the_grave_object_bonus_without_an_object():
    _,e,me,foe=_fight('tianxia.talent.death.bone_ward_last_breath_witness#bone_ward');ally=_ally(e,me)
    remaining=tr.on_damage(e,ally,100,0,source_actor_id=H1_FOE)
    rolls=[r for r in e.rolls if r.expression.startswith('3d8')]
    assert len(rolls)==1 and 100-remaining==rolls[0].total
    assert me.resources['resource:core.qi']==99


@pytest.mark.parametrize('key,name,cl,count,sides',[
    ('tianxia.talent.death.mortality_seal_soul_funeral_command_the_unquiet#soul_funeral','Soul Funeral',17,8,8),
    ('DISEASE_BASE_SOW_THE_FEVER_SEED','Sow the Fever Seed',5,2,8),
    ('DISEASE_BASE_SOW_THE_FEVER_SEED','Sow the Fever Seed',10,3,8),
    ('DISEASE_BASE_SOW_THE_FEVER_SEED','Sow the Fever Seed',15,4,8)])
def test_printed_damage_progression(key,name,cl,count,sides):
    _,e,_,foe=_fight(key,cl)
    if key == 'tianxia.talent.death.mortality_seal_soul_funeral_command_the_unquiet#soul_funeral':
        foe.creature_types = ('ghost',)  # Printed target: ghost/undead/possessing/soul-bound only.
    _cast(e,name)
    # Sow's printed damage adds the Path key modifier: this fixture has CON 14.
    bonus = 2 if key == 'DISEASE_BASE_SOW_THE_FEVER_SEED' else 0
    assert any(r.expression==f'{count}d{sides}+{bonus}' and r.total == sum(r.dice) + bonus
               for r in _rolls(e))


def test_grave_court_waits_for_enemy_start():
    _,e,_,foe=_fight('tianxia.talent.death.court_of_the_ninth_grave_death_domain');_cast(e,'Court of the Ninth Grave: Necrotic Damage')
    assert not _rolls(e,'SAVE:') and foe.current_hp==2000
    e.end_turn();assert foe.current_hp<2000


@pytest.mark.parametrize('dc,expected',[(-50,16),(50,0)])
def test_grave_court_no_hp_regain_option_blocks_healing_until_enemy_next_turn(dc,expected):
    # The No HP Regain option types the failed-save clause as a healing_reduction
    # of "none" (no HP regained until the start of its next turn); a successful
    # save only reduces healing received by the Proficiency Bonus (4 here).
    _,e,me,foe=_fight('tianxia.talent.death.court_of_the_ninth_grave_death_domain',dc=dc);_cast(e,'Court of the Ninth Grave: No HP Regain')
    e.end_turn();assert foe.current_hp==2000 and te._reduced_healing(e,foe,20)==expected
    e._end_concentration(me,'TEST');e.end_turn();e.end_turn();assert te._reduced_healing(e,foe,20)==20


@pytest.mark.parametrize('dc',[-50,50])
def test_death_incarnation_does_not_damage_on_cast_or_increase_walking_speed(dc):
    _,e,me,foe=_fight('tianxia.talent.death.death_sovereign_incarnation_sovereign_form',dc=dc)
    _cast(e,'Death-Sovereign Incarnation');assert foe.current_hp==2000 and e._effective_speed(me)==me.speed_ft
    e.end_turn();assert len(_rolls(e))==1
    assert te._reduced_healing(e,foe,20)==(0 if dc>0 else 20)
    foe.position=foe.position.model_copy(update={'x':19,'y':1})
    e.end_turn();assert te._reduced_healing(e,foe,20)==(0 if dc>0 else 20)
    e.end_turn();assert te._reduced_healing(e,foe,20)==20


def test_grave_chill_success_still_reduces_healing():
    _,e,_,foe=_fight('tianxia.talent.death.grave_chill_mark_for_the_grave_withering#grave_chill',dc=-50);_cast(e,'Grave Chill')
    assert te._reduced_healing(e,foe,20)==16
    e.end_turn();e.end_turn();assert te._reduced_healing(e,foe,20)==20


def test_death_incarnation_aura_moves_with_its_user():
    _,e,me,foe=_fight('tianxia.talent.death.death_sovereign_incarnation_sovereign_form');_cast(e,'Death-Sovereign Incarnation')
    start=me.position.model_copy();me.position=me.position.model_copy(update={'x':15,'y':10})
    zones.on_moved(e,me,start,me.position)
    e.end_turn();assert foe.current_hp==2000


def test_grave_tax_cannot_grant_zero_reduction_rewards_unconditionally():
    _,e,me,foe=_fight('tianxia.talent.death.harvest_the_fallen_grave_tax_ghostly_retinue#grave_tax');tr.on_creature_event(e,foe,'healed')
    assert me.resources['resource:core.qi']==96
    assert not any('grave_mark' in c.condition_id for c in foe.conditions.values())


def test_grave_tax_pending_reduction_cuts_a_real_heal_without_a_partial_reward():
    # The bare-event test above strips the pending effect by design, so it cannot catch the
    # pending path breaking: a real heal of 100 must come back reduced by the one 3d8 roll,
    # and a partial reduction (amount still > 0) must grant no reward.
    _,e,me,foe=_fight('tianxia.talent.death.harvest_the_fallen_grave_tax_ghostly_retinue#grave_tax');foe.current_hp=1000
    remaining=tr.on_healing_pending(e,foe,100,me,'test','hp')
    rolls=[r for r in e.rolls if r.reason=='GENERIC_AMOUNT:tianxia.talent.death.harvest_the_fallen_grave_tax_ghostly_retinue']
    assert len(rolls)==1 and rolls[0].expression.startswith('3d8')
    assert remaining==100-rolls[0].total and remaining>0
    assert me.resources['resource:core.qi']==96
    assert not any('grave_mark' in c.condition_id for c in foe.conditions.values())


@pytest.mark.parametrize('end',['repeat','concentration'])
def test_mortality_seal_restrictions_end_together(end):
    _,e,me,foe=_fight('tianxia.talent.death.mortality_seal_soul_funeral_command_the_unquiet#mortality_seal');_cast(e,'Mortality Seal')
    assert te._reduced_healing(e,foe,20)==0
    e._grant_temp_hp(foe,20,'test',ME);assert foe.temporary_hp==0
    if end=='repeat':
        e.end_turn();foe.saving_throws['CON']=1000;e.end_turn()
    else:e._end_concentration(me,'TEST')
    assert te._reduced_healing(e,foe,20)==20
    e._grant_temp_hp(foe,20,'test',ME);assert foe.temporary_hp==20


def test_mortality_seal_success_halves_healing_only_until_caster_start():
    _,e,_,foe=_fight('tianxia.talent.death.mortality_seal_soul_funeral_command_the_unquiet#mortality_seal',dc=-50);_cast(e,'Mortality Seal')
    assert te._reduced_healing(e,foe,20)==10
    e._grant_temp_hp(foe,20,'test',ME);assert foe.temporary_hp==20
    e.end_turn();e.end_turn();assert te._reduced_healing(e,foe,20)==20


@pytest.mark.parametrize('dc',[-50,50])
def test_no_return_healing_and_temp_hp_follow_the_save_and_deadline(dc):
    _,e,_,foe=_fight(D+'NO_RETURN_EDICT',dc=dc);_cast(e,'No Return Edict')
    assert te._reduced_healing(e,foe,20)==(0 if dc>0 else 10)
    e._grant_temp_hp(foe,20,'test',ME);assert foe.temporary_hp==(0 if dc>0 else 20)
    e.end_turn();e.end_turn();assert te._reduced_healing(e,foe,20)==(0 if dc>0 else 20)
    e.end_turn();assert te._reduced_healing(e,foe,20)==20


@pytest.mark.parametrize('end',['repeat','concentration'])
def test_soul_hook_speed_zero_ends_on_save_or_concentration(end):
    _,e,me,foe=_fight('tianxia.talent.death.bone_bastion_ghost_lantern_deathly_passage_soul_hook#soul_hook')
    foe.creature_types = ('ghost',)  # Keep the expiry test on an eligible printed target.
    _cast(e,'Soul Hook');assert e._effective_speed(foe)==0
    if end=='repeat':
        e.end_turn();foe.saving_throws['CHA']=1000;e.end_turn()
    else:e._end_concentration(me,'TEST')
    assert e._effective_speed(foe)==foe.speed_ft


def test_throne_does_not_hurt_its_caster_when_activated():
    _,e,me,_=_fight('tianxia.talent.death.throne_of_borrowed_bones_black_procession_road_soul_treasury');_cast(e,'Throne of Borrowed Bones')
    assert me.current_hp==2000


@pytest.mark.parametrize('cl,count',[(5,3),(11,5),(17,7)])
@pytest.mark.parametrize('dc',[-50,50])
def test_withering_field_waits_for_start_scales_and_uses_target_start_expiry(cl,count,dc):
    _,e,_,foe=_fight('tianxia.talent.death.withering_field_corpse_explosion#withering_field',cl,dc);_cast(e,'Withering Field',at=(4,6))
    assert foe.current_hp==2000
    e.end_turn();assert [r.expression for r in _target_damage_rolls(e)]==[f'{count}d6+0']
    assert te._reduced_healing(e,foe,20)==(10 if dc>0 else 20)
    foe.position=foe.position.model_copy(update={'x':19,'y':1})
    e.end_turn();assert te._reduced_healing(e,foe,20)==(10 if dc>0 else 20)
    e.end_turn();assert te._reduced_healing(e,foe,20)==20


def test_withering_hand_reduces_healing_on_hit():
    _,e,_,foe=_fight(D+'WITHERING_HAND');_cast(e,'Withering Hand')
    assert te._reduced_healing(e,foe,20)==16


@pytest.mark.parametrize('key,name,moment',[('tianxia.talent.destruction.persistent_blast_shapes#calamity_curtain','Calamity Curtain','enter'),('tianxia.talent.destruction.persistent_blast_shapes#wandering_calamity','Wandering Calamity','enter')])
def test_destructive_hazards_do_not_hit_on_appearance(key,name,moment):
    _,e,_,foe=_fight(key,foe_at=(8,6));_cast(e,name,at=(8,6));assert foe.current_hp==2000
    made=zones.typed_zones(e);assert len(made)==1
    assert [(c.x,c.y) for c in made[0].affected_cells]==[(8,6)]
    assert made[0].trigger_profile['triggers'][0]['on']==[moment]
    foe.position=foe.position.model_copy(update={'x':9,'y':6})
    start=foe.position.model_copy();foe.position=foe.position.model_copy(update={'x':8,'y':6})
    zones.on_moved(e,foe,start,foe.position);assert foe.current_hp<2000
    hp=foe.current_hp;zones.on_moved(e,foe,start,foe.position);assert foe.current_hp==hp


def test_calamity_incarnation_has_a_long_rest_limit():
    _,e,_,_=_fight('tianxia.talent.destruction.calamity_sovereign_incarnation_sovereign_form');_cast(e,'Calamity-Sovereign Incarnation')
    e.end_turn();e.end_turn();assert not any('Calamity-Sovereign Incarnation' in c.display_name for c in e.legal_candidates())


def test_world_ending_line_pays_three_cp_and_has_printed_dimensions():
    _,e,me,_=_fight('tianxia.talent.destruction.heaven_cracking_release_world_ending_line#world_ending_line');_cast(e,'World-Ending Line')
    assert me.resources['resource:core.qi']==97
    a=next(a for a in e.action_catalog.values() if 'World-Ending Line' in a.display_name)
    area=a.parameters['typed']['area']
    assert a.range_ft==300
    assert {key:value for key,value in area.items() if key not in AREA_POLICY_KEYS}=={'shape':'line','size_ft':300,'width_ft':10}
    # Bible: Cultivator's Handbook Areas, Targeting & Friendly Fire
    assert {key:area[key] for key in AREA_POLICY_KEYS}=={
        'recipients':'all','harmful_recipients':'all','harmful_recipient_override':'other_creatures',
        'include_self':False,'exclude_self':True}


@pytest.mark.parametrize('cl,count',[(1,1),(5,2),(10,3),(15,4)])
@pytest.mark.parametrize('dc',[-50,50])
def test_outbreak_veil_waits_for_start_and_scales_by_realm(cl,count,dc):
    _,e,_,foe=_fight('DISEASE_BASE_RAISE_THE_QUARANTINE_VEIL',cl,dc)
    _cast(e,'Outbreak Mode',at=(4,6));assert foe.current_hp==2000
    e.end_turn();assert [r.expression for r in _rolls(e)]==[f'{count}d8+0']
    assert bool(_cond(foe,'sickened'))==(dc>0)


@pytest.mark.parametrize('cl',[5,10,15])
def test_fever_symptom_failed_save_sickens_and_only_core_adds_key_damage(cl):
    _,e,_,foe=_fight('tianxia.talent.disease.fever_symptom_1_cp_on_fever_seed_hit',cl);_cast(e,'Sow the Fever Seed + Fever Symptom')
    assert _cond(foe,'sickened')
    _,control,_,other=_fight('DISEASE_BASE_SOW_THE_FEVER_SEED',cl);_cast(control,'Sow the Fever Seed')
    assert other.current_hp-foe.current_hp==(2 if cl>=10 else 0)


def test_fever_symptom_success_reduces_only_next_healing_and_expires():
    _,e,_,foe=_fight('tianxia.talent.disease.fever_symptom_1_cp_on_fever_seed_hit',dc=-50);_cast(e,'Sow the Fever Seed + Fever Symptom')
    assert te._reduced_healing(e,foe,20)==16 and te._reduced_healing(e,foe,20)==20
    _,e,_,foe=_fight('tianxia.talent.disease.fever_symptom_1_cp_on_fever_seed_hit',dc=-50);_cast(e,'Sow the Fever Seed + Fever Symptom')
    e.end_turn();e.end_turn();assert te._reduced_healing(e,foe,20)==20


@pytest.mark.parametrize('dc',[-50,50])
def test_epidemic_surge_spends_token_and_uses_printed_save_branches(dc):
    # Bible 18_disease.md:98: spend 1 Contagion Token from the target, Con save;
    # fail 5d8 + Sickened, success half damage. The token is spent either way.
    _,e,_,foe=_fight('tianxia.talent.disease.epidemic_surge_symptom_cascade_plague_eruption#epidemic_surge',dc=dc);_mark(e,foe);_cast(e,'Epidemic Surge')
    assert not any(c.condition_id==te.mark_condition_id('Contagion Token',ME) for c in foe.conditions.values())
    rolls=[r for r in _rolls(e) if r.expression.startswith('5d8')]
    assert len(rolls)==1
    if dc<0:
        assert foe.current_hp==2000-rolls[0].total and _cond(foe,'sickened')
    else:
        assert foe.current_hp==2000-rolls[0].total//2 and not _cond(foe,'sickened')


@pytest.mark.parametrize('dc',[-50,50])
def test_malaise_symptom_obeys_both_save_branches(dc):
    _,e,_,foe=_fight('tianxia.talent.disease.malaise_symptom_1_cp_on_fever_seed_hit',dc=dc);_cast(e,'Sow the Fever Seed + Malaise Symptom')
    assert e._effective_speed(foe)==foe.speed_ft-(10 if dc>0 else 5)
    assert bool(_cond(foe,'reaction_denied'))==(dc>0)
    assert te.check_mode(foe,'STR','Athletics')==('DISADVANTAGE' if dc>0 else 'NORMAL')
    e.end_turn();e.end_turn();assert e._effective_speed(foe)==foe.speed_ft


def test_living_plague_creation_is_not_a_free_infected_strike():
    _,e,_,foe=_fight('tianxia.talent.disease.living_plague_soul_plague_method#living_plague');_cast(e,'Living Plague')
    assert foe.current_hp==2000 and not _rolls(e,'ATTACK:')


@pytest.mark.parametrize('cl,count',[(5,2),(10,3),(15,4)])
def test_parasite_failed_save_waits_for_start_and_ends_on_repeat_save(cl,count):
    _,e,_,foe=_fight('tianxia.talent.disease.weakening_sickness_parasite_seed_symptom#parasite_seed',cl);_cast(e,'Parasite Seed')
    assert foe.current_hp==2000
    e.end_turn();assert [r.expression for r in _rolls(e)]==[f'{count}d6+0']
    assert any(c.condition_id==te.mark_condition_id('Contagion Token',ME) for c in foe.conditions.values())
    foe.saving_throws['CON']=1000;e.end_turn();assert not _cond(foe,'disease_parasite')
    hp=foe.current_hp;e.end_turn();assert foe.current_hp==hp


def test_parasite_success_deals_scaled_damage_once_without_parasite():
    _,e,_,foe=_fight('tianxia.talent.disease.weakening_sickness_parasite_seed_symptom#parasite_seed',15,-50);_cast(e,'Parasite Seed')
    assert [r.expression for r in _rolls(e)]==['4d6+0'] and not _cond(foe,'disease_parasite')
    hp=foe.current_hp;e.end_turn();assert foe.current_hp==hp


@pytest.mark.parametrize('key,name',[('tianxia.talent.disease.plague_bearing_body_bonus_action_1_min_3_cp','Plague-Bearing Body'),('tianxia.talent.disease.plague_sovereign_incarnation_attrition_apex','Plague-Sovereign Incarnation')])
def test_plague_transformations_grant_temporary_sickened_immunity(key,name):
    _,e,me,foe=_fight(key);_cast(e,name)
    assert te.condition_immune(e,me,'sickened')
    action=next(a for a in e.action_catalog.values() if name==a.display_name)
    te.run_effects(te.Context(e,foe,action,None,{'numbers':{},'duration':{'kind':'instant'}},[me],me,{}),[{'type':'condition','condition':'sickened','applies_to':'target'}])
    assert not _cond(me,'sickened') and foe.current_hp==2000 and e._effective_speed(me)==me.speed_ft
    for _ in range(20):e.end_turn()
    assert not te.condition_immune(e,me,'sickened')


@pytest.mark.parametrize('cl,count',[(10,5),(15,7)])
@pytest.mark.parametrize('dc',[-50,50])
def test_plague_eruption_waits_for_start_and_has_no_free_token_damage(cl,count,dc):
    _,e,_,foe=_fight('tianxia.talent.disease.epidemic_surge_symptom_cascade_plague_eruption#plague_eruption',cl,dc);_cast(e,'Plague Eruption',at=(4,6))
    assert foe.current_hp==2000
    e.end_turn();assert [r.expression for r in _rolls(e)]==[f'{count}d6+0']
    assert bool(_cond(foe,'sickened'))==(dc>0)


def test_purging_breath_removes_the_casters_token():
    _,e,me,_=_fight('tianxia.talent.disease.purging_breath_action_touch_1_cp');ally=_ally(e,me);_mark(e,ally)
    _cast(e,'Purging Breath: Remove Contagion Token',target=ally.entity_id)
    assert not any(c.condition_id==te.mark_condition_id('Contagion Token',ME) for c in ally.conditions.values())


def test_quarantine_ward_is_paid_and_does_not_grant_unqualified_damage_resistance():
    _,e,me,foe=_fight('tianxia.talent.disease.quarantine_ward_2_cp_on_containment_mode');ally=_ally(e,me)
    name='Containment Mode + Quarantine Ward'
    if not any(name in c.display_name for c in e.legal_candidates()):name='Containment Mode'
    _cast(e,name,at=(4,6))
    assert me.resources['resource:core.qi']==96
    assert not any(m.target_field=='damage_resistance' for a in (me,foe,ally) for m in a.modifiers.values())
    assert not _rolls(e,'SAVE:')
    assert not any('Outbreak Mode + Quarantine Ward' in a.display_name for a in e.action_catalog.values())


@pytest.mark.parametrize('cl,radius',[(5,15),(10,20),(15,30)])
def test_enlarged_veil_uses_printed_radius(cl,radius):
    _,e,_,_=_fight(I+'enlarged_quarantine_veil',cl);_cast(e,'Outbreak Mode',at=(4,6))
    z=zones.typed_zones(e)[0];assert max(abs(c.x-4) for c in z.affected_cells)==radius//5


def test_narrow_veil_is_containment_only_and_ends_after_casters_next_turn():
    _,e,me,_=_fight(I+'narrow_quarantine');_cast(e,'Containment Mode + Narrow Quarantine',at=(4,6))
    assert me.concentration is None
    assert len(zones.typed_zones(e))==1
    assert not any('Outbreak Mode + Narrow Quarantine' in a.display_name for a in e.action_catalog.values())
    e.end_turn();e.end_turn();assert zones.typed_zones(e)
    e.end_turn();assert not zones.typed_zones(e)


@pytest.mark.parametrize('dc',[-50,50])
def test_world_pestilence_healing_half_while_inside_and_damage_on_start(dc):
    _,e,me,foe=_fight('tianxia.talent.disease.thousand_symptom_plague_world_of_pestilence#world_of_pestilence',dc=dc);_cast(e,'World of Pestilence',at=(4,6))
    assert foe.current_hp==2000 and te._reduced_healing(e,foe,20)==10
    assert not any(c.condition_id==te.mark_condition_id('Contagion Token',ME) for c in foe.conditions.values())
    e.end_turn();assert [r.expression for r in _rolls(e)]==['8d8+0']
    assert not any(c.condition_id==te.mark_condition_id('Contagion Token',ME) for c in foe.conditions.values())
    e._end_concentration(me,'TEST')
    assert not any((c.data.get('rule') or {}).get('healing_halved') for c in foe.conditions.values() if c.condition_id==zones.ZONE_EFFECT)


def test_harvest_the_fallen_servant_heal_is_twice_cultivation_level():
    # Bible 16_death.md Harvest the Fallen: "heal a Death servant you control 2 x CL HP" (the legacy
    # typed formula healed only CL). Run the shipped option effect through the executor at CL 10.
    _,e,me,_=_fight('tianxia.talent.death.harvest_the_fallen_grave_tax_ghostly_retinue#harvest_the_fallen',cl=10)
    ally=_ally(e,me);ally.current_hp=1000
    option=AUTH['tianxia.talent.death.harvest_the_fallen_grave_tax_ghostly_retinue#harvest_the_fallen']['options'][1]
    assert option['label']=='Heal a Servant 2 × CL HP'
    action=next(iter(e.action_catalog.values()))
    te.run_effects(te.Context(e,me,action,None,{'numbers':{'cl':10,'pb':4},'duration':{'kind':'instant'}},[ally],ally,{}),
                   [copy.deepcopy(option['effects'][0])])
    assert ally.current_hp==1020
