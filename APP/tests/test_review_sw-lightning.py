"""Printed-rule regressions for Lightning, Magma, and Metal."""

import copy
import json
from functools import lru_cache
from pathlib import Path

import pytest

from combat import flight, typed_executor as te, typed_reactions as tr, zones
from combat.factory_compiler import compile_character
from tests.generic_reactions_support import FOE
from combat.gate2_runtime_models import ActionIntent, ZoneState
from tests.auto_support import ME, _engine
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
AUTH = json.loads((ROOT/'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
L, M, T = 'TAL_LIGHTNING_', 'TAL_MAGMA_', 'TAL_METAL_'


@lru_cache(maxsize=None)
def _compiled(key, cl=20, dc=50, armed=False, extra=()):
    aspect = AUTH[key]['aspect_id']
    bases = [k for k,v in AUTH.items() if v.get('aspect_id') == aspect and v.get('kind') == 'base_ability']
    kit = [{'starting_kit': {'items': [{'item_id':'tianxia.mortal.weapon.fu','name':'Fu (Short Axe)','quantity':1}]}}] if armed else []
    sheet = {**SHEET, 'equipment':kit,
        'identity': {**SHEET['identity'], 'cultivation_level':cl},
        'ability_scores_and_statistics': {**SHEET['ability_scores_and_statistics'],
            'technique_save_dc':dc, 'technique_attack_bonus':40,
            'primary_resource':{'name':'Qi','maximum':100}},
        'aspects_and_talents': {'aspect_record_ids':[aspect],
            'learned_talent_record_ids':list(dict.fromkeys([*bases,key,*extra]))}}
    return compile_character(sheet, actor_id=ME)


def _fight(key, cl=20, dc=50, armed=False, foe_at=(4,6), extra=()):
    bundle = copy.deepcopy(_compiled(key,cl,dc,armed,extra))
    engine = _engine(bundle,foe_at=foe_at)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    foe.maximum_hp = foe.current_hp = 2000
    foe.armor_class = -50
    me.resources['resource:core.martial_focus'] = 1
    me.saving_throws['CON'] = 50  # its own fire never breaks its concentration
    return bundle,engine,me,foe


def _cast(engine,prefix,contains='',target_id=None):
    candidates = [c for c in engine.legal_candidates() if c.display_name.startswith(prefix) and contains in c.display_name
                  and (target_id is None or target_id in c.target_ids)]
    assert candidates,(prefix,contains)
    pos = engine.state.actors[FOE].position
    candidate = min(candidates,key=lambda c:(0 if c.destination is None else abs(c.destination.x-pos.x)+abs(c.destination.y-pos.y),len(c.display_name)))
    engine.execute_intent(ActionIntent(intent_id='review',decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id,state_version=candidate.state_version,actor_id=ME,
        target_ids=candidate.target_ids,destination=candidate.destination))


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


def test_line_prices_the_construct_bonus_only_against_a_construct():
    from combat.area_safety import preview

    key = 'tianxia.talent.lightning.core_circuit_storm_techniques#formation_splitting_bolt'
    _, engine, me, foe = _fight(key, cl=15)
    action = next(a for a in engine.action_catalog.values() if a.display_name == 'Formation-Splitting Bolt')
    for kind, damage in [('Humanoid', 45), ('Construct', 135)]:
        foe.creature_types = (kind,)
        _, facts, _ = preview(engine, me, action, foe.position)
        assert facts['hostile_damage_by_id'][FOE] == damage


def test_the_first_target_does_not_take_the_arc_too():
    key = 'tianxia.talent.lightning.current_beyond_the_skin_chain_bolt#chain_bolt'
    _, engine, me, foe = _fight(key, cl=15)
    bolt = next(c for c in engine.legal_candidates() if c.display_name.startswith('Chain Bolt') and FOE in c.target_ids)
    assert bolt.metadata['expected_damage'] == 38  # 8d8 and this fighter's +2

    from combat.ai_worth import Worth
    from combat.gate4_context import build_decision_context
    from combat.gate4_policy import PolicyLibrary

    for x in (9, 14):  # the third foe is beyond the first jump
        other = foe.model_copy(deep=True, update={'entity_id': FOE + str(x), 'position': foe.position.model_copy(update={'x': x})})
        engine.state.actors[other.entity_id] = other
    context = build_decision_context(engine, PolicyLibrary(ROOT).fallback(), for_ai=True, prepared_candidates=(bolt,))
    worth = Worth(context)
    info = worth.actions[bolt.source_definition_id]
    assert worth.ability(bolt)['harm'] == pytest.approx(3 * worth.harm(38, foe) * worth.chance(info, foe))


@pytest.mark.parametrize('key,prefix,cl,dice',[
    ('tianxia.talent.lightning.current_beyond_the_skin_chain_bolt#chain_bolt','Chain Bolt',5,'5d8+2'),
    ('tianxia.talent.lightning.current_beyond_the_skin_chain_bolt#chain_bolt','Chain Bolt',15,'8d8+2'),
    ('tianxia.talent.magma.lava_burst_magma_armor#lava_burst','Lava Burst',5,'9d6'),
    ('tianxia.talent.magma.lava_burst_magma_armor#lava_burst','Lava Burst',17,'13d6'),
    # owner/qi-armor-5 MOD1 (merge 5c892c64): add the Path key modifier;
    # this fixture's CON 14 contributes +2 once, at every printed level band.
    (M+'MAGMA_GLOB','Magma Glob',1,'1d10+2'),
    (M+'MAGMA_GLOB','Magma Glob',17,'4d10+2'),
    ('tianxia.talent.magma.core_volcanic_cataclysms#obsidian_rain','Obsidian Rain',10,'10d8'),
    ('tianxia.talent.metal.sovereign_metal_techniques#heaven_piercing_nail','Heaven-Piercing Nail',15,'16d10'),
    (T+'NEEDLE_FLICK','Needle Flick',1,'1d8+2'),
    (T+'NEEDLE_FLICK','Needle Flick',15,'4d8+2'),
    ('tianxia.talent.metal.core_metal_supremacy#white_tiger_severance','White Tiger Severance',10,'9d8'),
])
def test_printed_damage_tables_reach_the_engine(key,prefix,cl,dice):
    _,engine,me,foe = _fight(key,cl=cl)
    _cast(engine,prefix)
    assert _damage(engine) == [dice]
    assert foe.current_hp < 2000


ZONES=[
    ('tianxia.talent.lightning.meridian_stopping_spark_overload_ward_control_arts#conductive_field','Conductive Field',['5d6+2']),
    ('tianxia.talent.magma.core_volcanic_cataclysms#blackglass_river','Blackglass River',['9d6','3d6']),
    ('tianxia.talent.magma.core_volcanic_cataclysms#boiling_ash_sky','Boiling Ash Sky',['8d8']),
    ('tianxia.talent.magma.court_of_the_living_volcano_domain','Court of the Living Volcano',['5d8']),
    ('tianxia.talent.magma.volcanic_control_siege_arts#lava_wall','Lava Wall',['6d8','2d8']),
    ('tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp','Molten Ground',['7d6']),
    ('tianxia.talent.magma.core_volcanic_cataclysms#volcanic_eruption','Volcanic Eruption',['8d6','4d6']),
    ('tianxia.talent.metal.sovereign_metal_techniques#domain_of_ten_thousand_blades','Domain of Ten Thousand Blades',['7d8']),
    ('tianxia.talent.metal.control_magnetism_resonance_arts#iron_filings_cloud','Iron Filings Cloud',['7d8']),
]


@pytest.mark.parametrize('key,prefix,dice',ZONES)
def test_zone_damage_waits_for_turn_start(key,prefix,dice):
    _,engine,me,foe = _fight(key)
    movement=me.movement_remaining_ft
    _cast(engine,prefix)
    assert foe.current_hp == 2000 and not _rolls(engine,'SAVE:')
    assert me.movement_remaining_ft == movement
    assert not any(m.target_field=='armor_class' for m in foe.modifiers.values())
    engine.end_turn()
    assert _damage(engine)[:len(dice)] == dice
    assert foe.current_hp < 2000
    if key=='tianxia.talent.lightning.meridian_stopping_spark_overload_ward_control_arts#conductive_field':assert te.bears_mark(foe,ME,'Conductive')
    if key=='tianxia.talent.magma.core_volcanic_cataclysms#blackglass_river':
        zone=next(z for z in zones.typed_zones(engine) if z.trigger_profile.get('name')==prefix)
        assert (4,7) in {(p.x,p.y) for p in zone.affected_cells}


@pytest.mark.parametrize('key,name,later',[
    ('tianxia.talent.magma.sovereign_mantle_techniques#world_breaking_eruption','World-Breaking Eruption',['8d8','5d8']),
    ('tianxia.talent.magma.sea_of_molten_heaven','Sea of Molten Heaven',['8d10','8d10']),
])
def test_an_eruption_bursts_at_once_and_keeps_erupting(key,name,later):
    _,engine,_,foe=_fight(key)
    _cast(engine,name)
    burst=_damage(engine)
    assert burst and foe.current_hp<2000
    engine.end_turn()
    assert _damage(engine)[len(burst):][:2]==later


@pytest.mark.parametrize('key,prefix,cl,dice',[
    ('tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp','Molten Ground',1,'2d6'),
    ('tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp','Molten Ground',5,'4d6'),
    ('tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp','Molten Ground',11,'6d6'),
    ('tianxia.talent.magma.volcanic_control_siege_arts#lava_flow','Lava Flow',5,'9d6'),
    ('tianxia.talent.magma.volcanic_control_siege_arts#lava_flow','Lava Flow',11,'10d6'),
    ('tianxia.talent.magma.core_volcanic_cataclysms#boiling_ash_sky','Boiling Ash Sky',10,'6d8'),
    ('tianxia.talent.magma.core_volcanic_cataclysms#volcanic_eruption','Volcanic Eruption',10,'6d6'),
])
def test_zone_damage_scales_at_lower_levels(key,prefix,cl,dice):
    _,engine,me,foe=_fight(key,cl=cl)
    _cast(engine,prefix);engine.end_turn()
    assert _damage(engine)[0]==dice


@pytest.mark.parametrize('key,prefix',[
    ('tianxia.talent.lightning.meridian_stopping_spark_overload_ward_control_arts#conductive_field','Conductive Field'),
    ('tianxia.talent.magma.core_volcanic_cataclysms#boiling_ash_sky','Boiling Ash Sky'),
])
def test_hostile_fields_do_not_damage_allies(key,prefix):
    _,engine,me,foe=_fight(key)
    ally=_ally(engine,me)
    hp=ally.current_hp
    _cast(engine,prefix)
    zones.on_turn_start(engine,ally)
    assert ally.current_hp==hp
    assert not te.bears_mark(ally,ME,'Charged')


@pytest.mark.parametrize('cl,impact,burn',[(1,'2d8','1d6'),(5,'5d8','1d6'),(11,'6d8','2d6'),(17,'8d8','3d6')])
def test_lava_spit_separates_impact_from_burning(cl,impact,burn):
    _,engine,me,foe=_fight('tianxia.talent.magma.lava_spit_action_15_ft_cone_1_cp',cl=cl)
    _cast(engine,'Lava Spit')
    assert _damage(engine)==[impact] and _conditions(foe,'burning')
    engine.end_turn()
    ground=[] if cl<5 else [{5:'2d6',11:'3d6',17:'4d6'}[cl]]  # Molten Terrain's own tick; Proficiency Bonus below CL 5
    assert _damage(engine)==[impact,burn,*ground]
    engine.end_turn()
    assert _conditions(foe,'burning')  # until it is put out


def test_molten_splash_deals_the_terrain_tick_and_stays_for_a_minute():
    _,engine,_,foe=_fight('TAL_MAGMA_MAGMA_GLOB',cl=10)
    _cast(engine,'Magma Glob')
    engine.end_turn()
    assert _damage(engine)==['3d10+2','3d6'] and not _rolls(engine,'SAVE:')
    engine.end_turn();engine.end_turn()
    assert _damage(engine)==['3d10+2','3d6','3d6'] and zones.typed_zones(engine)


@pytest.mark.parametrize('slug,prefix,dice',[
    ('tianxia.talent.magma.core_volcanic_cataclysms#magma_prison','Magma Prison',['6d8','6d8']),
])
def test_prison_damage_waits_and_stops_after_its_shared_repeat_save(slug,prefix,dice):
    _,engine,me,foe=_fight(slug)
    _cast(engine,prefix)
    assert _conditions(foe,'restrained') and foe.current_hp==2000
    engine.end_turn()
    assert _damage(engine)==dice
    foe.saving_throws.update(STR=100,DEX=100)
    engine.end_turn();engine.end_turn()
    assert not _conditions(foe,'restrained') and _damage(engine)==dice


def test_prison_preserves_restraint_immunity():
    _,engine,me,foe=_fight('tianxia.talent.magma.core_volcanic_cataclysms#magma_prison')
    engine.typed_reaction_rows[FOE]=[{'block':'condition_immunity','conditions':['restrained']}]
    _cast(engine,'Magma Prison');engine.end_turn()
    assert not _conditions(foe,'restrained') and not _damage(engine)


def test_ending_concentration_stops_prison_damage():
    _,engine,me,foe=_fight('tianxia.talent.magma.core_volcanic_cataclysms#magma_prison')
    _cast(engine,'Magma Prison')
    engine._end_concentration(me,'test:stop')
    engine.end_turn()
    assert not _conditions(foe,'restrained') and not _damage(engine)


def test_slag_grasp_uses_the_printed_strength_save():
    _,engine,me,foe=_fight('tianxia.talent.magma.slag_grasp_1_cp_on_magma_hit_or_action_60_ft_for_1_cp_against_a_grounded_foe')
    foe.saving_throws.update(STR=100,DEX=-100)
    _cast(engine,'Slag Grasp')
    assert not _conditions(foe,'restrained') and foe.current_hp==2000


@pytest.mark.parametrize('slug,prefix',[
    ('tianxia.talent.magma.core_volcanic_cataclysms#lava_beast','Lava Beast'),('tianxia.talent.magma.sovereign_mantle_techniques#mantle_dragon_emerges','Mantle Dragon Emerges'),
])
def test_summoning_does_not_attack_or_buff_a_combatant(slug,prefix):
    _,engine,me,foe=_fight(slug)
    ally=_ally(engine,me)
    _cast(engine,prefix)
    assert foe.current_hp==2000 and not _damage(engine)
    assert not any(m.target_field in ('armor_class','damage_immunity','damage_resistance') for a in (me,foe,ally) for m in a.modifiers.values())


def test_blackglass_rampart_does_not_damage_at_cast():
    _,engine,me,foe=_fight('tianxia.talent.magma.volcanic_control_siege_arts#blackglass_rampart')
    _cast(engine,'Blackglass Rampart')
    assert foe.current_hp==2000 and not _damage(engine)


def test_formation_extinguishing_edict_suppresses_a_non_secret_area_without_a_check():
    # "Shatter any non-Secret Formation, Ward, or Barrier within range automatically": the
    # general suppress_area row (combat/area_safety.py), aimed at a square and offered only
    # where a suppressible area stands. This replaces its old row in
    # test_blackglass_rampart_does_not_damage_at_cast above, whose premise was a
    # creature-aimed cast; the success-by-5 connected damage stays a GM rider and must
    # still not fire at cast.
    # ENGPUSH240F1: the planted area is named a Domain on purpose -- the printed Target
    # names a domain anchor and the only prohibition sentence lists ancient city arrays,
    # immortal formations, sect grand protections and world-scale wards, so a domain area
    # must be offered and suppressed like any other area (the ENGPUSH240 row excluded them).
    _,engine,me,foe=_fight('tianxia.talent.lightning.sovereign_thunder_techniques#formation_extinguishing_edict')
    assert not [c for c in engine.legal_candidates()
                if c.display_name.startswith('Formation-Extinguishing Edict')]
    ward=ZoneState(zone_id='test:ward',source_definition_id='test:ward',owner_id=FOE,
        center=foe.position,radius_cells=0,affected_cells=(foe.position,),
        concentration_link=False,created_round=1,
        trigger_profile={'kind':'TYPED','name':'Test Domain Ward','numbers':{'save_dc':5}})
    engine.state.zones[ward.zone_id]=ward
    _cast(engine,'Formation-Extinguishing Edict')
    assert not _rolls(engine,'CHECK:')
    # Printed: the ward is shattered outright, and its collapse deals 10d10 Thunder around the core.
    assert not any(zone.active for zone in engine.state.zones.values() if zone.zone_id==ward.zone_id)
    assert 5<=2000-foe.current_hp<=100


def test_magma_armor_resists_fire_without_global_immunity():
    _,engine,me,foe=_fight('tianxia.talent.magma.lava_burst_magma_armor#magma_armor')
    _cast(engine,'Magma Armor')
    assert not any(m.target_field=='damage_immunity' for m in me.modifiers.values())
    assert tr.defend(engine,me,20,'FIRE','test:fire',FOE)==10


# STRIPALL accepted debt (MAINREDMUSE307): test_electric_fist_success_does_not_slow_or_deny_all_reactions
# was removed here. TAL_LIGHTNING_ELECTRIC_FIST_METHOD melee-hit delivery lived in the
# stripped lightning_riders add-on; re-add that check (save applied, no slow, no global
# reaction denial, "against you" condition) when generic typed delivery lands.


def test_fivefold_places_no_charged_mark():
    _,engine,me,foe=_fight('tianxia.talent.lightning.core_circuit_storm_techniques#fivefold_thunder_circuit')
    _cast(engine,'Fivefold Thunder Circuit')
    assert not te.bears_mark(foe,ME,'Charged')
    assert not _conditions(foe,'reaction_denied')


def test_flash_step_sets_thirty_feet_of_opportunity_free_movement():
    _,engine,me,foe=_fight('tianxia.talent.lightning.lightning_god_body_flash_step#flash_step')
    action=next(a for a in engine.action_catalog.values() if a.display_name=='Flash Step')
    _cast(engine,'Flash Step')
    assert te.teleport_reach(engine,me,action)==40


def test_lightning_chains_damages_and_restrains_its_target():
    _,engine,me,foe=_fight('tianxia.talent.lightning.meridian_stopping_spark_overload_ward_control_arts#lightning_chains')
    _cast(engine,'Lightning Chains',target_id=foe.entity_id)
    assert _damage(engine)==['8d8+2'] and _conditions(foe,'restrained')


@pytest.mark.parametrize('dc,stunned',[(-50,False),(50,True)])
def test_spirit_circuit_shock_hurts_and_stuns_only_on_a_failed_save(dc,stunned):
    # 44_lightning.md:103: an action, 60 ft, 1 CP: 8d8 Psychic-Lightning, and a Wisdom save or Stunned 1 round.
    key='tianxia.talent.lightning.core_circuit_storm_techniques#spirit_circuit_shock'
    assert AUTH[key]['activation']['economy']=='action' and AUTH[key]['range']['feet']==60
    _,engine,me,foe=_fight(key,dc=dc)
    foe.creature_types=('Spirit',)
    _cast(engine,'Spirit-Circuit Shock')
    assert _damage(engine)==['8d8']
    assert bool(_conditions(foe,'stunned'))==stunned


@pytest.mark.parametrize('cl,deafened',[(1,False),(5,True)])
def test_thunderclap_deafens_only_from_foundation(cl,deafened):
    _,engine,me,foe=_fight('tianxia.talent.lightning.thunderclap_palm_action_15_ft_cone_0_cp',cl=cl)
    _cast(engine,'Thunderclap Palm')
    assert bool(_conditions(foe,'deafened'))==deafened


def test_true_mantle_grants_flight_without_land_speed_or_instant_movement():
    _,engine,me,foe=_fight('tianxia.talent.lightning.core_circuit_storm_techniques#true_lightning_god_mantle')
    movement=me.movement_remaining_ft
    _cast(engine,'True Lightning-God Mantle')
    assert flight.profile(engine,me).speed_ft==45
    assert engine._effective_speed(me)==me.speed_ft
    assert me.movement_remaining_ft==movement


def test_lightning_sovereign_flight_is_not_extra_land_speed_or_instant_movement():
    _,engine,me,foe=_fight('tianxia.talent.lightning.lightning_sovereign_incarnation_sovereign_form')
    movement=me.movement_remaining_ft
    _cast(engine,'Lightning Sovereign Incarnation')
    assert engine._effective_speed(me)==me.speed_ft
    assert me.movement_remaining_ft==movement


def test_body_becomes_thunder_does_not_damage_its_user():
    _,engine,me,foe=_fight('tianxia.talent.lightning.when_potential_becomes_judgment')
    hp=me.current_hp
    _cast(engine,'When Potential Becomes Judgment')
    assert me.current_hp==hp
    assert not [ev for ev in engine.events if ev.event_type=='DAMAGE_COMMITTED' and me.entity_id in ev.target_ids]


@pytest.mark.parametrize('slug,cl,expected',[
    ('BELL_METAL_COUNTER',5,'2d8+2'),('IRON_SKIN_MOMENT',1,4),('IRON_SKIN_MOMENT',10,4),
])
def test_metal_reactions_reduce_incoming_damage(slug,cl,expected):
    key={'BELL_METAL_COUNTER':'tianxia.talent.metal.control_magnetism_resonance_arts#bell_metal_counter',
        'IRON_SKIN_MOMENT':'tianxia.talent.metal.iron_skin_moment_reaction_when_hit_1_cp'}[slug]
    bundle,engine,me,foe=_fight(key,cl=cl)
    row=next(r for r in bundle['typed_reactions'] if r.get('feature_id')==key)
    remaining,rest=tr._generic_damage_reduction(engine,me,row,100,me)
    rolls=_rolls(engine,'GENERIC_AMOUNT:')
    if slug=='IRON_SKIN_MOMENT':
        assert not rolls
        assert remaining==100-expected
    else:
        assert len(rolls)==1 and rolls[0].expression==expected
        assert remaining==100-rolls[0].total
        assert not any(e.get('type')=='reaction_denied' for e in rest)


def test_white_tiger_glance_waits_for_the_named_opponent():
    from combat.roll_modifiers import critical_ranges, roll_modifiers

    _, engine, me, foe = _fight('tianxia.talent.metal.white_tiger_glance_bonus_action_30_ft_1_cp')
    assert not any(c.display_name == "White Tiger Glance" for c in engine.legal_candidates())
    foe.current_hp = foe.maximum_hp // 2
    _cast(engine, 'White Tiger Glance', target_id=foe.entity_id)
    assert not roll_modifiers(engine, me, 'attack', target=me.entity_id)
    assert not critical_ranges(engine, me, None, me.entity_id)
    assert roll_modifiers(engine, me, 'attack', target=foe.entity_id)[0]['mode'] == 'ADVANTAGE'
    assert critical_ranges(engine, me, None, foe.entity_id) == [19]


@pytest.mark.parametrize('hp,extra',[(2000,[]),(800,['6d10'])])
def test_killing_star_extra_damage_requires_bloodied(hp,extra):
    _,engine,me,foe=_fight('tianxia.talent.metal.sovereign_metal_techniques#white_tiger_killing_star')
    foe.current_hp=hp
    _cast(engine,'White Tiger Killing Star')
    assert _damage(engine)==['16d10']+extra
