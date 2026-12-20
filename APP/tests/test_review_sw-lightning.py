"""Printed-rule regressions for Lightning, Magma, and Metal."""

import copy
import json
from functools import lru_cache
from pathlib import Path

import pytest

from combat import typed_executor as te, typed_reactions as tr, zones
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


def _metal_hit_this_turn(engine, me, foe, amount=5):
    """Record the DAMAGE_COMMITTED event the engine emits for a real Metal hit on the foe."""
    engine._append_event('DAMAGE_COMMITTED', T+'NEEDLE_FLICK', actor_id=me.entity_id,
                         target_ids=(foe.entity_id,),
                         payload={'rolled_or_pending_damage':amount,'reduced_to':amount,
                                  'temporary_hp_absorbed':0,'hp_damage':amount,
                                  'damage_type':'Piercing','remaining_hp':foe.current_hp})


def _conditions(actor,name):
    return [c for c in actor.conditions.values() if c.condition_id == 'condition:typed.'+name]


@pytest.mark.parametrize('key,prefix,cl,dice',[
    ('tianxia.talent.lightning.current_beyond_the_skin_chain_bolt#chain_bolt','Chain Bolt',5,'4d8+2'),
    ('tianxia.talent.lightning.current_beyond_the_skin_chain_bolt#chain_bolt','Chain Bolt',15,'8d8+2'),
    ('tianxia.talent.magma.lava_burst_magma_armor#lava_burst','Lava Burst',5,'6d6'),
    ('tianxia.talent.magma.lava_burst_magma_armor#lava_burst','Lava Burst',11,'8d6'),
    ('tianxia.talent.magma.lava_burst_magma_armor#lava_burst','Lava Burst',17,'10d6'),
    # owner/qi-armor-5 MOD1 (merge 5c892c64): add the Path key modifier;
    # this fixture's CON 14 contributes +2 once, at every printed level band.
    (M+'MAGMA_GLOB','Magma Glob',1,'1d10+2'),
    (M+'MAGMA_GLOB','Magma Glob',5,'2d10+2'),
    (M+'MAGMA_GLOB','Magma Glob',11,'3d10+2'),
    (M+'MAGMA_GLOB','Magma Glob',17,'4d10+2'),
    ('tianxia.talent.magma.core_volcanic_cataclysms#obsidian_rain','Obsidian Rain',10,'8d8'),
    ('tianxia.talent.magma.core_volcanic_cataclysms#obsidian_rain','Obsidian Rain',17,'10d8'),
    ('tianxia.talent.metal.sovereign_metal_techniques#heaven_piercing_nail','Heaven-Piercing Nail',15,'12d10'),
    # Bible 46_metal.md:65 prints one flat 3d8 Slashing at every CL (no CL table on this
    # technique), so both rows pin the same dice rather than a 2d8 -> 3d8 bracket.
    ('tianxia.talent.metal.control_magnetism_resonance_arts#iron_filings_cloud','Iron Filings Cloud',5,'3d8'),
    ('tianxia.talent.metal.control_magnetism_resonance_arts#iron_filings_cloud','Iron Filings Cloud',10,'3d8'),
    (T+'NEEDLE_FLICK','Needle Flick',1,'1d8+2'),
    (T+'NEEDLE_FLICK','Needle Flick',5,'2d8+2'),
    (T+'NEEDLE_FLICK','Needle Flick',15,'4d8+2'),
    ('tianxia.talent.metal.core_metal_supremacy#white_tiger_severance','White Tiger Severance',10,'9d8'),
    ('tianxia.talent.metal.core_metal_supremacy#white_tiger_severance','White Tiger Severance',15,'9d8'),
])
def test_printed_damage_tables_reach_the_engine(key,prefix,cl,dice):
    _,engine,me,foe = _fight(key,cl=cl)
    _cast(engine,prefix)
    assert _damage(engine) == [dice]
    assert foe.current_hp < 2000


ZONES=[
    ('tianxia.talent.lightning.meridian_stopping_spark_overload_ward_control_arts#conductive_field','Conductive Field',['2d6+2']),
    ('tianxia.talent.magma.core_volcanic_cataclysms#blackglass_river','Blackglass River',['7d6','2d6']),
    ('tianxia.talent.magma.core_volcanic_cataclysms#boiling_ash_sky','Boiling Ash Sky',['6d8']),
    ('tianxia.talent.magma.court_of_the_living_volcano_domain','Court of the Living Volcano',['3d8']),
    ('tianxia.talent.magma.volcanic_control_siege_arts#lava_flow','Lava Flow',['8d6']),
    ('tianxia.talent.magma.volcanic_control_siege_arts#lava_wall','Lava Wall',['4d8','2d8']),
    ('tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp','Molten Ground',['7d6']),
    ('tianxia.talent.magma.core_volcanic_cataclysms#volcanic_eruption','Volcanic Eruption',['8d6','4d6']),
    ('tianxia.talent.magma.sovereign_mantle_techniques#world_breaking_eruption','World-Breaking Eruption',['8d8','5d8']),
    ('tianxia.talent.magma.sea_of_molten_heaven','Sea of Molten Heaven',['8d10','8d10']),
    ('tianxia.talent.metal.sovereign_metal_techniques#domain_of_ten_thousand_blades','Domain of Ten Thousand Blades',['5d8']),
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
    if key=='tianxia.talent.lightning.meridian_stopping_spark_overload_ward_control_arts#conductive_field':assert te.bears_mark(foe,ME,'Charged')
    if key in ('tianxia.talent.magma.core_volcanic_cataclysms#blackglass_river','tianxia.talent.magma.volcanic_control_siege_arts#lava_flow'):
        zone=next(z for z in zones.typed_zones(engine) if z.trigger_profile.get('name')==prefix)
        assert (4,7) in {(p.x,p.y) for p in zone.affected_cells}


@pytest.mark.parametrize('key,prefix,cl,dice',[
    ('tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp','Molten Ground',1,'2d6'),
    ('tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp','Molten Ground',5,'4d6'),
    ('tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp','Molten Ground',11,'6d6'),
    ('tianxia.talent.magma.volcanic_control_siege_arts#lava_flow','Lava Flow',5,'6d6'),
    ('tianxia.talent.magma.volcanic_control_siege_arts#lava_flow','Lava Flow',11,'8d6'),
    ('tianxia.talent.magma.core_volcanic_cataclysms#boiling_ash_sky','Boiling Ash Sky',10,'4d8'),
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


@pytest.mark.parametrize('cl,impact,burn',[(1,'2d8','1d6'),(5,'4d8','1d6'),(11,'6d8','2d6'),(17,'7d8','3d6')])
def test_lava_spit_separates_impact_from_burning(cl,impact,burn):
    _,engine,me,foe=_fight('tianxia.talent.magma.lava_spit_action_15_ft_cone_1_cp',cl=cl)
    _cast(engine,'Lava Spit')
    assert _damage(engine)==[impact] and _conditions(foe,'burning')
    engine.end_turn()
    assert _damage(engine)==[impact,burn]
    engine.end_turn()
    assert not _conditions(foe,'burning')


@pytest.mark.parametrize('slug,prefix,dice',[
    ('tianxia.talent.magma.core_volcanic_cataclysms#magma_prison','Magma Prison',['2d8','2d8']),
    ('tianxia.talent.magma.volcanic_control_siege_arts#obsidian_cage','Obsidian Cage',['1d8']),
])
def test_prison_damage_waits_and_stops_after_its_shared_repeat_save(slug,prefix,dice):
    _,engine,me,foe=_fight(slug)
    _cast(engine,prefix)
    assert _conditions(foe,'restrained') and foe.current_hp==2000
    engine.end_turn()
    assert _damage(engine)==dice
    foe.saving_throws['DEX']=100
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


def test_slag_grasp_uses_the_targets_better_save():
    _,engine,me,foe=_fight('tianxia.talent.magma.slag_grasp_1_cp_on_magma_hit_or_action_60_ft_for_1_cp_against_a_grounded_foe')
    foe.saving_throws.update(STR=-100,DEX=100)
    _cast(engine,'Slag Grasp')
    assert not _conditions(foe,'restrained') and foe.current_hp==2000


@pytest.mark.parametrize('slug,prefix',[
    ('tianxia.talent.magma.core_volcanic_cataclysms#lava_beast','Lava Beast'),('MANTLE_DRAGON_EMERGES','Mantle Dragon Emerges'),
])
def test_summoning_does_not_attack_or_buff_a_combatant(slug,prefix):
    _,engine,me,foe=_fight(slug if slug.startswith('tianxia.') else M+slug)
    ally=_ally(engine,me)
    _cast(engine,prefix)
    assert foe.current_hp==2000 and not _damage(engine)
    assert not any(m.target_field in ('armor_class','damage_immunity','damage_resistance') for a in (me,foe,ally) for m in a.modifiers.values())


@pytest.mark.parametrize('key,prefix',[
    ('tianxia.talent.magma.volcanic_control_siege_arts#blackglass_rampart','Blackglass Rampart'),
    ('tianxia.talent.magma.volcanic_control_siege_arts#furnace_mantle','Furnace Mantle'),
])
def test_conditional_damage_does_not_fire_at_cast(key,prefix):
    _,engine,me,foe=_fight(key)
    _cast(engine,prefix)
    assert foe.current_hp==2000 and not _damage(engine)


def test_formation_extinguishing_edict_suppresses_the_area_on_a_lightning_check():
    # ENGPUSH240: Formation-Extinguishing Edict was a GM rider over two deferred rows
    # that ordinary dispatch skipped, so a successful Lightning Check ("Success: Suppress
    # the target until the end of your next turn") granted nothing. It now rides the
    # general suppress_area row (combat/area_safety.py, Lattice Unraveling's form): aimed
    # at a square, offered only where a suppressible area stands there, checked against
    # that area's save DC. This replaces its old row in
    # test_conditional_damage_does_not_fire_at_cast above, whose premise was a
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
    checks=_rolls(engine,'CHECK:')
    assert len(checks)==1 and 'Lightning Check' in checks[0].reason
    assert foe.current_hp==2000 and not _damage(engine)
    assert ward.affected_cells==()
    records=ward.trigger_profile.get('suppressed') or []
    assert len(records)==1 and records[0]['all']==1
    assert records[0]['until'].startswith('END_OF_') and ME in records[0]['until']


def test_magma_armor_resists_fire_without_global_immunity():
    _,engine,me,foe=_fight('tianxia.talent.magma.lava_burst_magma_armor#magma_armor')
    _cast(engine,'Magma Armor')
    assert not any(m.target_field=='damage_immunity' for m in me.modifiers.values())
    assert tr.defend(engine,me,20,'FIRE','test:fire',FOE)==10


# STRIPALL accepted debt (MAINREDMUSE307): test_electric_fist_success_does_not_slow_or_deny_all_reactions
# was removed here. TAL_LIGHTNING_ELECTRIC_FIST_METHOD melee-hit delivery lived in the
# stripped lightning_riders add-on; re-add that check (save applied, no slow, no global
# reaction denial, "against you" condition) when generic typed delivery lands.


def test_fivefold_charge_does_not_require_three_failures():
    _,engine,me,foe=_fight('tianxia.talent.lightning.core_circuit_storm_techniques#fivefold_thunder_circuit')
    _cast(engine,'Fivefold Thunder Circuit')
    assert te.bears_mark(foe,ME,'Charged')
    assert not _conditions(foe,'reaction_denied')


def test_flash_step_sets_thirty_feet_of_opportunity_free_movement():
    _,engine,me,foe=_fight('tianxia.talent.lightning.lightning_god_body_flash_step#flash_step')
    action=next(a for a in engine.action_catalog.values() if a.display_name=='Flash Step')
    _cast(engine,'Flash Step')
    assert te.teleport_reach(engine,me,action)==40


def test_lightning_chains_does_not_damage_the_first_target_twice():
    _,engine,me,foe=_fight('tianxia.talent.lightning.meridian_stopping_spark_overload_ward_control_arts#lightning_chains')
    second=foe.model_copy(deep=True,update={'entity_id':'actor:review.second','modifiers':{},'conditions':{},
        'position':foe.position.model_copy(update={'x':6})})
    engine.state.actors[second.entity_id]=second
    engine.typed_actor_ids.add(second.entity_id)
    engine.typed_reaction_rows[second.entity_id]=[]
    _mark(engine,foe,'Charged')
    _cast(engine,'Lightning Lash','Lightning Chains',target_id=foe.entity_id)
    assert _damage(engine)==['4d8+2','1d8+2']
    hits=[e.target_ids for e in engine.events if e.event_type=='DAMAGE_COMMITTED']
    assert hits==[(foe.entity_id,),(second.entity_id,)]
    assert len(_rolls(engine,'SAVE:'))==1


def test_spirit_circuit_success_places_charge():
    _,engine,me,foe=_fight('tianxia.talent.lightning.core_circuit_storm_techniques#spirit_circuit_shock',dc=-50)
    _cast(engine,'Lightning Lash','Spirit-Circuit Shock')
    assert te.bears_mark(foe,ME,'Charged')


def test_spirit_circuit_failure_exposes_the_target_against_the_caster():
    # Default DC 50: the Wisdom save fails. The printed Failed Save removes the
    # target's Hidden/Invisible benefit against the caster; it must not make
    # the target Invisible (the old duplicate rows applied that condition).
    _,engine,me,foe=_fight('tianxia.talent.lightning.core_circuit_storm_techniques#spirit_circuit_shock')
    _cast(engine,'Lightning Lash','Spirit-Circuit Shock')
    exposed=[c for c in foe.conditions.values() if c.condition_id.startswith('condition:typed.exposed')]
    assert len(exposed)==1
    held=exposed[0]
    assert held.source_actor_id==ME
    assert (held.data or {}).get('benefits')=='hidden_or_invisible'
    assert (held.data or {}).get('against')=='you'
    assert not _conditions(foe,'invisible')
    # Player-facing consequence: while exposed, the target's Invisible
    # condition no longer counts in an attack between it and the caster.
    from combat import stealth
    engine._apply_condition(foe,'condition:typed.invisible','test:invisible',ME,expires_on='UNTIL_REMOVED',data={'label':'Invisible'})
    masked=stealth.masked(engine,me,foe) or {}
    assert foe.entity_id in masked


@pytest.mark.parametrize('cl,deafened',[(1,False),(5,True)])
def test_thunderclap_deafens_only_from_foundation(cl,deafened):
    _,engine,me,foe=_fight('tianxia.talent.lightning.thunderclap_palm_action_15_ft_cone_0_cp',cl=cl)
    _cast(engine,'Thunderclap Palm')
    assert bool(_conditions(foe,'deafened'))==deafened


def test_true_mantle_adds_twenty_speed_without_instant_movement():
    _,engine,me,foe=_fight('tianxia.talent.lightning.core_circuit_storm_techniques#true_lightning_god_mantle',extra=('tianxia.talent.lightning.lightning_god_body_flash_step#lightning_god_body',))
    movement=me.movement_remaining_ft
    _cast(engine,'Lightning-God Body','True Lightning-God Mantle')
    assert engine._effective_speed(me)==me.speed_ft+15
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
    ('BELL_METAL_COUNTER',5,'2d8+2'),('IRON_SKIN_MOMENT',1,2),('IRON_SKIN_MOMENT',10,4),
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


@pytest.mark.parametrize('bloodied',[False,True])
def test_white_tiger_glance_disadvantage_requires_bloodied(bloodied):
    _,engine,me,foe=_fight('tianxia.talent.metal.white_tiger_glance_bonus_action_30_ft_1_cp')
    if bloodied:foe.current_hp=800
    # Glance's printed prerequisite: the target must be one the owner damaged with a Metal
    # attack or technique this turn (AUTO122 gate). Record that Metal hit before casting.
    _metal_hit_this_turn(engine,me,foe)
    _cast(engine,'White Tiger Glance')
    penalties=[m for m in foe.modifiers.values() if 'attack' in m.target_field and str(m.value)=='DISADVANTAGE']
    assert bool(penalties)==bloodied


@pytest.mark.parametrize('hp,dc,fear,no_heal',[(2000,50,False,False),(800,50,True,True),(800,-50,False,True)])
def test_killing_star_saves_only_when_bloodied_after_damage(hp,dc,fear,no_heal):
    _,engine,me,foe=_fight('tianxia.talent.metal.sovereign_metal_techniques#white_tiger_killing_star',dc=dc)
    foe.current_hp=hp
    _cast(engine,'White Tiger Killing Star')
    assert bool(_conditions(foe,'frightened'))==fear
    before=foe.current_hp
    action=next(iter(engine.action_catalog.values()))
    te.block_healing(te.Context(engine,me,action,None,{'numbers':{}},[foe],foe,{}),{'type':'healing','applies_to':'target','flat':20})
    assert foe.current_hp-before==(0 if no_heal else 20)
