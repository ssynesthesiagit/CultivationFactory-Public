"""sw-chains: compile printed-rule corrections and exercise them in isolated fights.

The old-authority run is recorded in the external batch report. No live projects,
saved fights, services, or locked combat files are used by these tests.
"""

import copy
from functools import lru_cache

import pytest

from combat import typed_reactions, zones
from combat.factory_compiler import compile_character
from tests.generic_reactions_support import FOE
from tests.h1_support import script
from combat.gate2_runtime_models import ActionIntent, Position
from tests.auto_support import ME, _engine
from tests.test_reaction_effects_r6 import _typed_action, _use
from tests.test_zones import SHEET

FAILS, PASSES = 30, 1
CHAIN = 'tianxia.talent.chains.'
LASH = 'TAL_CHAINS_CHAIN_LASH_BASE'
TOUGH = 2000
CHAIN_SOVEREIGN = 'tianxia.talent.chains.chain_warden_incarnation_chain_sovereign_incarnation'
CHAIN_WEB = 'tianxia.talent.chains.chain_prison_chain_web_prison#chain_web'
RESTRAINING_HOOK = 'tianxia.talent.chains.pulling_chain_restraining_hook_tether_lash#restraining_hook'


@lru_cache(maxsize=None)
def _compiled(aspect, talents, dc=FAILS, cl=17):
    sheet = {**SHEET, 'equipment': [],
             'identity': {**SHEET['identity'], 'cultivation_level': cl},
             'ability_scores_and_statistics': {**SHEET['ability_scores_and_statistics'],
                 'technique_save_dc': dc, 'technique_attack_bonus': 40,
                 'primary_resource': {'name': 'Qi', 'maximum': 100}},
             'aspects_and_talents': {'aspect_record_ids': ['tianxia.aspect.' + aspect],
                                    'learned_talent_record_ids': list(talents)}}
    return compile_character(sheet, actor_id=ME,
        reaction_plan={'options': {'TAL_DARK_NIGHT_THAT_SWALLOWS_THE_LANTERN': 0}})


def _fight(aspect, *talents, dc=FAILS, cl=17, foe_at=(4, 6), foe_cl=None):
    if aspect == 'daemonic_cultivation':
        talents = (*talents, 'TAL_DAEMONIC_CULTIVATION_DEMON_SEED')
    bundle = copy.deepcopy(_compiled(aspect, talents, dc, cl))
    engine = _engine(bundle, foe_at=foe_at, foe_cl=foe_cl)
    engine.state.actors[FOE].maximum_hp = engine.state.actors[FOE].current_hp = TOUGH
    return bundle, engine


def _cast(engine, prefix, *contains, cost=None):
    foe = engine.state.actors[FOE].position
    candidates = [c for c in engine.legal_candidates()
                  if c.display_name.startswith(prefix) and all(s in c.display_name for s in contains)
                  and (cost is None or cost in engine.action_catalog[c.source_definition_id].costs)]
    assert candidates, f'No candidate: {prefix} {contains}'
    candidate = min(candidates, key=lambda c: (FOE not in c.target_ids, 0 if c.destination is None else
                    abs(c.destination.x - foe.x) + abs(c.destination.y - foe.y)))
    engine.execute_intent(ActionIntent(intent_id='review', decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id, state_version=candidate.state_version, actor_id=ME,
        target_ids=candidate.target_ids, destination=candidate.destination))


def _wake(engine):
    """The Demon Seed, awake, with the Bonus Action still to use: the Daemonic talents need it."""
    _cast(engine, 'Demon Seed')
    me = engine.state.actors[ME]
    me.bonus_action_available, me.temporary_hp = True, 0


def _events(engine, *kinds):
    return [e for e in engine.events if e.event_type in kinds]


def _conditions(actor):
    return {c.condition_id.removeprefix('condition:typed.') for c in actor.conditions.values()}


def _foe_turn(engine):
    engine.end_turn()
    assert engine.state.current_actor_id == FOE


def test_set_tether_does_not_apply_the_object_pull_to_a_creature():
    _, engine = _fight('chains', 'CHAINS_BASE_SET_THE_TETHER')
    foe = engine.state.actors[FOE]
    before = foe.position
    _cast(engine, 'Set the Tether')
    assert foe.position == before
    assert 'bound' in _conditions(foe)


def test_chain_armor_reduces_forced_movement_in_text_not_by_granting_movement():
    _, engine = _fight('chains', 'tianxia.talent.chains.chain_armor_rescue_line_chain_the_door_chain_script_seal#chain_armor')
    me = engine.state.actors[ME]
    before = me.movement_remaining_ft
    _cast(engine, 'Chain Armor')
    assert me.movement_remaining_ft == before and not _events(engine, 'MOVEMENT_GRANTED')
    assert any(m.target_field == 'armor_class' and m.value == 2 for m in me.modifiers.values())


@pytest.mark.parametrize('talent,name', [
    ('tianxia.talent.chains.chain_clone', 'Chain Clone'),
])
def test_object_and_oath_riders_do_not_apply_their_effects_to_fighters_at_cast(talent, name):
    _, engine = _fight('chains', talent)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    _cast(engine, name)
    assert not _events(engine, 'ATTACK_ROLLED', 'DAMAGE_COMMITTED', 'SAVE_ROLLED')
    assert not me.modifiers and not foe.modifiers and not foe.conditions
    assert me.temporary_hp == foe.temporary_hp == 0


@pytest.mark.parametrize('talent,name', [
    ('tianxia.talent.chains.chain_prison_chain_web_prison#chain_prison', 'Chain Prison'),
    ('tianxia.talent.chains.shackling_chain_tether_prison', 'Shackling Chain'),
])
def test_sustained_restraint_can_end_on_the_printed_turn_end_save(talent, name):
    _, engine = _fight('chains', talent)
    foe = engine.state.actors[FOE]
    _cast(engine, name)
    assert 'restrained' in _conditions(foe)
    foe.saving_throws['STR'] = 100  # subsequent saves succeed; the initial save already failed
    _foe_turn(engine)
    engine.end_turn()
    assert 'restrained' not in _conditions(foe)


@pytest.mark.parametrize('aspect,talent,name,speed,flight', [
    ('chains', CHAIN_SOVEREIGN, 'Chain-Warden Incarnation', None, None),
    # AUTO103: the printed text is "gain Fly Speed 60 feet and Hover" -- it grants flight and leaves the
    # walking Speed alone, so the flying numbers are checked through the flight profile, not _effective_speed.
    ('daemonic_cultivation', 'tianxia.talent.daemonic_cultivation.demon_emperor_incarnation_sovereign_form', 'Demon Emperor Incarnation', 30, (60, True)),
    ('dark', 'TAL_DARK_ONE_WITH_THE_NIGHT', 'One With The Night', 30, None),
])
def test_transformation_sets_its_printed_speed_without_damage_or_enemy_saves_at_cast(aspect, talent, name, speed, flight):
    _, engine = _fight(aspect, talent)
    if aspect == 'daemonic_cultivation':
        _wake(engine)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    hp, position = me.current_hp, foe.position
    _cast(engine, name)
    assert me.current_hp == hp and foe.current_hp == TOUGH
    if aspect == 'chains':
        from combat.flight import profile
        assert engine._effective_speed(me) == me.speed_ft
        assert not profile(engine, me).speed_ft  # printed: no flight
    else:
        assert engine._effective_speed(me) == speed
    if flight is not None:
        from combat.flight import profile

        flown = profile(engine, me)
        assert (flown.speed_ft, bool(flown.hover)) == flight, \
            'the printed Fly Speed and Hover must be real, not folded into the walking Speed'
    assert not _events(engine, 'DAMAGE_COMMITTED', 'SAVE_ROLLED', 'MOVEMENT_GRANTED')
    assert foe.position == position and not foe.conditions and not foe.modifiers


@pytest.mark.parametrize('aspect,talent,name,option', [
    ('chains', CHAIN_WEB, 'Chain Web', ''),
    ('chains', 'tianxia.talent.chains.world_bound_in_chains_heaven_dragging_chain#world_bound_in_chains', 'World Bound in Chains', ''),
    ('chains', 'tianxia.talent.chains.chains_domain_court_of_the_ten_thousand_links_chains_domain', 'Chains Domain', ''),
    ('daemonic_cultivation', 'tianxia.talent.daemonic_cultivation.demon_sovereign_aura_domain_tyrant', 'Demon Sovereign Aura', ''),
    ('daemonic_cultivation', 'tianxia.talent.daemonic_cultivation.world_devouring_maw_hell_opens_beneath_the_sect_gate#hell_opens_beneath_the_sect_gate', 'Hell Opens', ''),
])
def test_domains_resolve_saves_on_turn_start_not_on_creation(aspect, talent, name, option):
    _, engine = _fight(aspect, talent, dc=PASSES)
    if aspect == 'daemonic_cultivation':
        _wake(engine)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    resources = {k: v for k, v in me.resources.items() if 'core.qi' not in k and 'uses.' not in k}
    _cast(engine, name, option)
    assert not _events(engine, 'SAVE_ROLLED', 'DAMAGE_COMMITTED', 'MOVEMENT_GRANTED', 'FORCED_MOVEMENT')
    assert foe.current_hp == TOUGH and me.temporary_hp == 0
    assert {k: v for k, v in me.resources.items() if k in resources} == resources
    assert zones.typed_zones(engine)
    _foe_turn(engine)
    assert len(_events(engine, 'SAVE_ROLLED')) == (2 if name == 'Chains Domain' else 1)  # its Dash save is rolled then too


@pytest.mark.parametrize('dc,held', [(FAILS, {'restrained'}), (PASSES, set())])
def test_chain_web_keeps_save_branches_distinct_and_scales_at_nascent_soul(dc, held):
    _, engine = _fight('chains', CHAIN_WEB, dc=dc)
    foe = engine.state.actors[FOE]
    _cast(engine, 'Chain Web')
    _foe_turn(engine)
    roll = _events(engine, 'DAMAGE_ROLLED')[-1].payload
    assert roll['expression'].startswith('4d8')
    assert TOUGH - foe.current_hp == (roll['total'] if dc == FAILS else roll['total'] // 2)
    assert _conditions(foe) & {'restrained', 'bound'} == held
    assert (foe.position.x, foe.position.y) in zones.difficult_cells(engine, foe)


def test_chain_web_also_triggers_on_entry_once_per_turn():
    _, engine = _fight('chains', CHAIN_WEB, foe_at=(12, 6))
    _cast(engine, 'Chain Web')
    foe = engine.state.actors[FOE]
    start = Position(x=25, y=6)
    zones.on_moved(engine, foe, start, foe.position)
    assert len(_events(engine, 'SAVE_ROLLED')) == 1
    zones.on_moved(engine, foe, start, foe.position)
    assert len(_events(engine, 'SAVE_ROLLED')) == 1


def test_chain_sovereign_presence_saves_only_when_an_enemy_starts_inside():
    _, engine = _fight('chains', CHAIN_SOVEREIGN)
    foe = engine.state.actors[FOE]
    _cast(engine, 'Chain-Warden Incarnation')
    assert foe.current_hp == foe.maximum_hp and not _events(engine, 'SAVE_ROLLED')
    _foe_turn(engine)
    assert foe.current_hp < foe.maximum_hp and 'bound' in _conditions(foe)
    assert len(_events(engine, 'SAVE_ROLLED')) == 1


@pytest.mark.parametrize('cl,dice', [(9, '2d8'), (10, '3d8'), (15, '4d8')])
def test_grappling_chain_additional_dice_follow_realm(cl, dice):
    _, engine = _fight('chains', LASH, 'tianxia.talent.chains.grappling_chain_chain_counter_lash#grappling_chain', cl=cl)
    _cast(engine, 'Chain Lash', 'Grappling Chain')
    assert any(e.payload['expression'].startswith(dice) for e in _events(engine, 'DAMAGE_ROLLED'))


def test_heavenly_anchor_does_not_deny_reactions():
    _, engine = _fight('chains', 'tianxia.talent.chains.heavenly_anchor_meridian_chain_lock_oath_lock_chain_prisoner_s_bell#heavenly_anchor')
    _cast(engine, 'Heavenly Anchor')
    assert 'reaction_denied' not in _conditions(engine.state.actors[FOE])


@pytest.mark.parametrize('dc', [PASSES, FAILS])
def test_hooked_step_moves_its_user_fifteen_feet_whatever_the_foe_rolls(dc):
    _, engine = _fight('chains', 'tianxia.talent.chains.iron_link_guard_hooked_step#hooked_step', dc=dc, foe_at=(7, 6))
    _cast(engine, 'Hooked Step')
    assert engine.grid.distance_ft(Position(x=3, y=6), engine.state.actors[ME].position) == 15
    assert engine._distance_actor_to_actor(engine.state.actors[ME], engine.state.actors[FOE]) <= 5


def test_lock_weapon_hand_does_not_add_a_blanket_unsaved_debuff():
    bundle, engine = _fight('chains', LASH, CHAIN + 'lock_the_weapon_hand', dc=PASSES)
    variants = [r['display_name'] for r in bundle['action_catalog'] if 'Lock the Weapon Hand' in r['display_name']]
    _cast(engine, variants[0] if variants else 'Chain Lash')
    assert not variants  # object-specific attacks/checks require adjudication, not an unconditional variant
    assert not engine.state.actors[FOE].modifiers


@pytest.mark.parametrize('dc,remaining,after', [(FAILS, 25, 0), (PASSES, 25, 15), (PASSES, 3, 0)])
def test_restraining_hook_changes_only_the_movement_still_available(dc, remaining, after):
    bundle, engine = _fight('chains', RESTRAINING_HOOK, dc=dc)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    row = next(r for r in bundle['typed_reactions'] if r['feature_id'] == RESTRAINING_HOOK)
    _foe_turn(engine)
    foe.movement_remaining_ft = remaining
    typed_reactions._run_generic_effects(engine, me, foe, row, row['effects'])
    assert foe.movement_remaining_ft == after
    assert engine._effective_speed(foe) == 30 and not foe.modifiers
    moves = [c for c in engine.legal_candidates() if c.display_name.startswith('Move to')]
    assert bool(moves) is bool(after)
    event = _events(engine, 'MOVEMENT_GRANTED')[-1]
    assert event.actor_id == FOE and event.payload['distance_ft'] == after - remaining
    engine.end_turn()
    engine.end_turn()
    assert foe.movement_remaining_ft == 30
    assert engine._effective_speed(foe) == 30


def test_demon_shadow_step_defers_the_bonus_to_the_next_melee_hit():
    _, engine = _fight('daemonic_cultivation', 'tianxia.talent.daemonic_cultivation.demon_shadow_step_thousand_hunger_adaptation_mutant#demon_shadow_step')
    _wake(engine)
    foe = engine.state.actors[FOE]
    # The printed teleport must land adjacent to a marked, Frightened, or below-half-HP creature.
    foe.current_hp = foe.maximum_hp // 2 - 1
    before = foe.current_hp
    _cast(engine, 'Demon-Shadow Step')
    assert foe.current_hp == before and not _events(engine, 'DAMAGE_COMMITTED')
    me = engine.state.actors[ME]
    # A deterministic melee attack follows the compiled teleport; its next hit consumes the bonus.
    foe.position = Position(x=me.position.x + 1, y=me.position.y)
    attack = _typed_action(engine, ME, [{'type': 'attack', 'attack_kind': 'cultivation_melee',
        'on_hit': [{'type': 'damage', 'flat': 1, 'damage_types': ['bludgeoning']}]}])
    attack.parameters['typed']['numbers']['attack_bonus'] = 100
    _use(engine, ME, attack, FOE)
    for hits in (2, 2):  # the next melee hit, not the one after it (one is the Seed's own die, once a turn)
        assert sum(e.payload.get('damage_type') in ('NECROTIC', 'PSYCHIC') for e in _events(engine, 'DAMAGE_COMMITTED')) == hits
        me.action_available = True
        _use(engine, ME, attack, FOE)


def test_dread_appetite_lasts_through_the_caster_next_turn():
    _, engine = _fight('daemonic_cultivation', 'tianxia.talent.daemonic_cultivation.black_claw_manifestation_dread_appetite_demon_mark#dread_appetite')
    _wake(engine)
    foe = engine.state.actors[FOE]
    _cast(engine, 'Dread Appetite')
    assert 'frightened' in _conditions(foe)
    _foe_turn(engine)
    assert 'frightened' in _conditions(foe)
    engine.end_turn()
    assert 'frightened' in _conditions(foe)
    engine.end_turn()
    assert 'frightened' not in _conditions(foe)


def test_inner_incarnation_activates_demon_seed_without_its_extra_cost():
    _, engine = _fight('daemonic_cultivation', 'tianxia.talent.daemonic_cultivation.inner_demon_incarnation_seed_mutant')
    me = engine.state.actors[ME]
    before = me.resources['resource:core.qi']
    _cast(engine, 'Inner Demon Incarnation')
    assert 'stance.demon_seed' in _conditions(me)
    assert me.temporary_hp > 0
    assert me.resources['resource:core.qi'] == before - 8


def test_world_maw_mark_expires_and_nonlethal_use_does_not_award_kill_rewards():
    _, engine = _fight('daemonic_cultivation', 'tianxia.talent.daemonic_cultivation.world_devouring_maw_hell_opens_beneath_the_sect_gate#world_devouring_maw')
    _wake(engine)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    # The Maw asks the player which creatures inside are affected. Answer with the
    # tough foe only: nobody answering falls back to the whole area, which includes
    # the caster, and the caster's own fall would pay the printed per-defeat reward.
    from combat.gate4_models import ReactionDecision

    def only_the_foe(request):
        if request['reaction_source_id'] == 'choice:needle.area_recipients':
            return ReactionDecision(checkpoint=request['checkpoint'], reactor_id=request['reactor_id'],
                reaction_source_id=request['reaction_source_id'], selection='USE',
                option_ids=[foe.entity_id]), None
        return None, None

    engine.set_reaction_provider(only_the_foe)
    essence = me.resources['resource:named.devoured_essence']
    corruption = me.resources.get('resource:named.corruption', 0)
    qi = me.resources['resource:core.qi']
    # Select the printed 12 CP payment rather than the alternative Essence payment.
    _cast(engine, 'World-Devouring Maw', cost=('resource:core.qi', 12))
    assert me.resources['resource:core.qi'] == qi - 12
    marks = [c for c in foe.conditions.values() if c.condition_id.startswith('condition:typed.mark.demon_mark')]
    assert marks and all(c.expires_on != 'UNTIL_REMOVED' for c in marks)
    assert me.resources['resource:named.devoured_essence'] == essence
    assert me.resources.get('resource:named.corruption', 0) == corruption
    assert not any(m.target_field == 'healing_reduction' for m in me.modifiers.values())


def test_steal_heaven_does_not_apply_both_contested_outcomes_automatically():
    talent = 'tianxia.talent.daemonic_cultivation.steal_the_enemy_s_heaven_ten_thousand_demon_sutra#steal_the_enemy_s_heaven'
    bundle, engine = _fight('daemonic_cultivation', talent, foe_cl=1)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    before = dict(me.resources)
    row, = (r for r in bundle['typed_reactions'] if r['feature_id'] == talent)
    script(engine, [19, 18, 1])  # the lower-level caster wins even with Disadvantage
    typed_reactions._run_generic_effects(engine, me, foe, row, row['effects'])
    check, = _events(engine, 'CHECK_ROLLED')
    assert check.payload['target']['mode'] == 'DISADVANTAGE' and not check.payload['success']
    assert not _events(engine, 'RESOURCE_GAINED')
    assert me.resources == before
    assert not me.modifiers and not foe.modifiers

