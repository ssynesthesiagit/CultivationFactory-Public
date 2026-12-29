"""Small combat rules shared by the abilities that first exposed them."""
from combat import event_filters
from combat.gate2_runtime_models import RuntimeObjectState
from tests.foundation_fight import Fight


def test_repair_needs_something_damaged_in_reach():
    f = Fight(['tianxia.subpath.qi.mason_cultivator.feature.emergency_repairs'])
    wall = f.e.state.objects['wall'] = RuntimeObjectState(object_id='wall', object_kind='wall', position=f.me.position,
        unattended=True, flammable=False, component={}, ac=10, current_hp=100, maximum_hp=100)
    assert not event_filters._in_state(f.e, f.me, f.me, 'repairable 5')
    wall.current_hp -= 1
    assert event_filters._in_state(f.e, f.me, f.me, 'repairable 5')


def test_separation_requires_the_same_cast_and_both_ends():
    f = Fight([])
    for actor in (f.ally, f.foe):
        f.e._apply_condition(actor, 'condition:typed.restrained', 'chain', f.me.entity_id, expires_on='UNTIL_REMOVED', data={'link': ['arc', 1]})
    f.foe.position = f.foe.position.model_copy(update={'x': 12})
    assert event_filters._in_state(f.e, f.me, f.foe, 'separated 20 arc')
    next(iter(f.ally.conditions.values())).data['link'][1] = 2
    assert not event_filters._in_state(f.e, f.me, f.foe, 'separated 20 arc')


def test_kept_reaction_returns_its_payment_once():
    from combat import typed_reactions as tr
    from combat.paid_relocation import transaction
    from tests.foundation_fight import FOE, ME, script
    f = Fight(['tianxia.tradition.spirit.well_of_hours.feature.hourglass_mark'], primary='Resonance', resonance=10)
    script(f.e, [2, 2])
    f.me_uses('Hourglass Mark', FOE)
    f.e._active_intent = f._intent(ME, FOE)
    pool = 'resource:core.stamina'
    row = {'feature_id': 'test:guard', 'costs': [{'resource_id': pool, 'amount': 2}]}
    for expected in [(20, True), (18, False)]:
        f.foe.reaction_available = False
        with transaction(f.e, f.me, 'test'), tr.reaction_dispatch(), tr.reaction_resolution(f.e, f.foe, row['feature_id']):
            tr._spend_generic(f.e, f.foe, row)
        assert (f.foe.resources[pool], f.foe.reaction_available) == expected


def test_named_answer_upgrades_wrap_its_save_rewrite_too():
    from tests.test_powers_wa_paths import STONES
    for owned, expected in [([], ['end_areas']), (['sacrifice_at_the_cutting_point'],
            ['move_typed_area', 'move_typed_area', 'end_areas', 'extra_targets'])]:
        f = Fight([STONES + name for name in [*owned, 'shape_the_board', 'place_stone']], cl=23)
        rewrite = next(r for r in f.e.typed_passive_rows[f.me.entity_id] if r['block'] == 'd20_rewrite')
        assert [effect['type'] for effect in rewrite['then']['always']] == expected


def test_one_free_use_can_pay_for_a_reaction_but_not_its_economy():
    f = Fight(['insight.observatory-heir', 'tianxia.talent.stars.starlight_ward_reaction_when_you_ally_within_30_ft_takes_damage_1_cp'], cl=12, qi=3)
    for left in (3, 2):
        f.foe_hits(20, 'FIRE')
        assert f.pool('qi') == left and not f.me.reaction_available


def test_absence_belongs_to_the_summon_group_not_its_owner():
    from combat import summons
    from tests.test_powers_companions import COVENANT, FORM
    f = Fight([COVENANT, FORM])
    spirit, = summons.owned_by(f.e, f.me.entity_id, 'bonded_spirit')
    assert not event_filters._in_state(f.e, f.me, f.me, 'absent bonded_spirit')
    f.e._apply_condition(spirit, 'condition:typed.spatial_absence', 'test', f.foe.entity_id, expires_on='UNTIL_REMOVED')
    assert event_filters._in_state(f.e, f.me, f.me, 'absent bonded_spirit')


def test_resistance_can_require_an_effect_of_the_damage_source():
    from combat.typed_reactions import _defense_applies
    row = {'damage_types': ['FORCE'], 'from_effects': ['teleport']}
    assert not _defense_applies(None, None, row, 'FORCE', {'effects': [{'type': 'damage'}]})
    assert _defense_applies(None, None, row, 'FORCE', {'effects': [{'type': 'save', 'on_fail': [{'type': 'teleport'}]}]})


def test_an_aura_worked_out_from_the_fight_is_never_moved_or_stored():
    """It is computed where its owner, or the Standard put down for it, stands; walking on must not carry it along or save a copy."""
    from combat import zones
    from combat.gate2_runtime_models import ZoneState
    BROTHERS = 'tianxia.talent.warleader.standards#shieldbrothers'
    f = Fight(['tianxia.talent.spear.heart_of_the_spear_stance_evolution#hold_the_line', BROTHERS], kit='qiang')
    for state in ('hold_the_line', 'standard_shieldbrothers'):
        f.e._apply_condition(f.me, 'condition:typed.state.' + state, 'test', f.me.entity_id, expires_on='UNTIL_REMOVED')
    put_down = f.me.position.model_copy(update={'x': 0, 'y': 0})
    f.e.state.zones['standard'] = ZoneState(zone_id='standard', source_definition_id='test', owner_id=f.me.entity_id, center=put_down, radius_cells=0,
        affected_cells=(put_down,), concentration_link=False, duration_rounds=None, created_round=0, trigger_profile={'kind': zones.KIND, 'name': 'Standard Centre'})
    start = len(f.e.events)
    for height in (1, 0):
        f.me.position = f.me.position.model_copy(update={'z': height})
        zones.follow(f.e, f.me)
        centers = {zone.trigger_profile['name']: zone.center for zone in zones.typed_zones(f.e)}
        assert (centers['Hold the Line'], centers['Shieldbrothers']) == (f.me.position, put_down)
    assert not [event for event in f.e.events[start:] if 'zone_after' in event.payload]


def test_different_mark_names_can_share_one_limit():
    from tests.foundation_fight import ALLY, FOE
    f = Fight([])
    for who, name in [(ALLY, 'First'), (FOE, 'Second')]:
        f._give(who, {'type': 'mark', 'mark': name, 'limit': 1, 'limit_with': ['First'], 'applies_to': 'target'})
    assert not f.ally.conditions and f.foe.conditions


def test_only_the_secondary_trait_is_kept():
    from combat.kept_kinds import traits
    pull = {'type': 'forced_movement', 'direction': 'toward', 'distance_ft': 10}
    assert traits({'effects': [{'type': 'save', 'on_fail': [{**pull, 'on_collision': [{'type': 'damage'}]}]}]}) == {'pull': pull}


def test_kept_shape_does_not_double_a_line_into_a_radius():
    from combat import kept_kinds
    from combat import typed_executor as tx
    from tests.foundation_fight import ME, FOE
    f = Fight([])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = tx.Context(f.e, f.me, action, f._intent(ME, FOE), {'area': {'shape': 'sphere'}}, [], None, {})
    f.e._typed_pending_technique = {'context': ctx}
    row = {'resource_id': 'held', 'applies_to': 'self'}
    kept_kinds.keep(ctx, {**row, 'from': 'technique', 'traits': True, 'into': 'held'})
    assert tx.active(f.e, f.me, 'kept_held').data['label'] == 'Copied shape: Sphere'
    ctx.typed['area'] = {'shape': 'line', 'size_ft': 20, 'recipients': 'hostile'}
    kept_kinds.use(ctx, {**row, 'count': 1, 'stays': True})
    assert ctx.typed['area']['size_ft'] == 10 and ctx.targets == [f.foe]


def test_one_secondary_skips_a_success_even_if_it_dealt_damage():
    from combat import typed_executor as tx
    from tests.foundation_fight import ME, FOE
    f = Fight([])
    a = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    f.e._active_intent = f._intent(ME, FOE)
    ctx = tx.Context(f.e, f.me, a, f.e._active_intent, {}, [f.ally, f.foe], None,
                     {'_secondary': [({'type': 'condition', 'condition': 'prone', 'applies_to': 'target'}, {})]})
    f.foe.saving_throws['WIS'], f.ally.saving_throws['WIS'] = -40, 40
    tx.block_save(ctx, {'ability': 'wis', 'applies_to': 'creatures_in_area', 'on_success': [{'type': 'half_damage'}],
                        'on_fail': [{'type': 'damage', 'flat': 8, 'damage_types': ['fire'], 'applies_to': 'target'}]})
    tx._technique_used(ctx)
    assert not f.ally.conditions and any(c.condition_id.endswith('.prone') for c in f.foe.conditions.values())


def test_owner_funds_one_shared_use_not_one_per_option():
    from combat import typed_reactions as tr, zones
    from tests.foundation_fight import ALLY, ME
    f = Fight([], qi=4)
    terms = {'requires': 'ally', 'price': {'resource_id': 'resource:core.qi', 'amount': 2}}
    row = {'feature_id': 'test:loan', 'block': 'generic', 'kind': 'damaged', 'lent_to': terms, 'costs': [terms['price']]}
    f.e.typed_reaction_rows[ME].append(row)
    loan = next(r for r in tr._generic_rows(f.e, ALLY, 'damaged') if r.get('funded_by') == ME)
    assert tr._generic_affordable(f.e, f.ally, loan)
    assert zones.owner_funded(f.e, f.ally, ME, row['feature_id'], terms, spend=True)
    assert f.pool('qi') == 2 and not tr._generic_affordable(f.e, f.ally, loan)
    f.next_round()
    assert tr._generic_affordable(f.e, f.ally, loan)


def test_selected_gift_can_have_no_immediate_effects():
    from combat.factory_compiler import with_repeats
    records = {'gift': {'effects': [{'name': 'mode', 'effects': []}]},
               'share': {'effects': [{'type': 'same_effects', 'of': 'gift', 'option': 'mode'}]}}
    assert not with_repeats(['share'], records)['share']['effects']


def test_an_ability_used_by_another_takes_the_form_its_user_has_now():
    from tests.foundation_fight import ME, needle
    adept = 'tianxia.subpath.qi.ninpo_adept.feature.'
    f = Fight([adept + name for name in ('shadow_step', 'shadow_clone_array', 'smoke_veil')], cl=33)
    f.me.resources['resource:core.qi'] = f.me.resource_maximums['resource:core.qi'] = 50
    f.me_uses('Shadow Clone Array')
    f.me_uses(f'Smoke Veil at {f.me.position.x},{f.me.position.y}')
    asked, usual = [], needle.ask
    needle.ask = lambda *args, **more: asked.append(more['prompt']) or usual(*args, **more)
    try:
        f._give(ME, {'type': 'use_now', 'of': adept + 'shadow_step', 'free': True})
    finally:
        needle.ask = usual
    assert ['60 feet' in prompt for prompt in asked] == [True]  # with the clones out; the plain step goes 15


def test_a_choice_that_only_casts_what_cannot_be_paid_is_not_offered():
    from combat.effect_choose_from import idle
    cut = 'tianxia.subpath.qi.hidden_thunder_draw_saber_cultivator.feature.one_cut_before_heaven_hears'
    f = Fight([cut], cl=33)
    cast = {'type': 'cast_technique', 'of': [cut], 'at': 'target'}
    for qi, offered in ((8, True), (7, False)):  # its printed price is 8
        f.me.resources['resource:core.qi'] = f.me.resource_maximums['resource:core.qi'] = qi
        assert idle(f.e, f.me, f.foe, cast) is not offered


def _not_replayed(engine, before, mark):
    """The areas and states a replay of the events since ``mark`` gives otherwise than the fight itself has them."""
    from combat.gate3_reducer import Gate3EventReducer, canonical_state_document, enrich_committed_events
    played = Gate3EventReducer().apply_events(before, enrich_committed_events(engine.events[mark:], post_engine=engine),
                                              expected_start_sequence=before.event_sequence + 1)
    then, now = canonical_state_document(played), canonical_state_document(engine.state)
    return [key for key in now["zones"] if then["zones"][key] != now["zones"][key]] + \
        [who for who, row in now["actors"].items() if then["actors"][who]["conditions"] != row["conditions"]]


def test_a_wall_broken_in_one_blow_replays():
    from combat import effect_cover, zones
    f = Fight(['tianxia.subpath.qi.calligraphy_cultivator.feature.great_character'], qi=5)
    f.me_uses(next(c.display_name for c in f.e.legal_candidates() if 'Mountain' in c.display_name))
    wall = zones.typed_zones(f.e)[0]
    before, mark = f.e.state.model_copy(deep=True), len(f.e.events)
    effect_cover.damage_section(f.e, wall, wall.affected_cells[0], effect_cover.stats(wall)['hp'] + 20, 'test', 'FORCE')
    assert not wall.active and not _not_replayed(f.e, before, mark)


def test_a_state_that_comes_goes_and_comes_again_in_one_step_replays():
    from combat.roll_modifiers import remove_instance
    from tests.foundation_fight import ME
    f = Fight(['PROTECTION_BASE_AEGIS'])
    before, mark = f.e.state.model_copy(deep=True), len(f.e.events)
    for last in (False, True):
        f.e._apply_condition(f.foe, 'condition:typed.zone_effect', 'test', ME, expires_on='UNTIL_REMOVED')
        held = list(f.foe.conditions.values())[-1]
        f.e._update_condition_data(f.foe, held, {'name': 'an area'}, 'test')
        if not last:
            remove_instance(f.e, f.foe, held.instance_id, 'test')
    assert not _not_replayed(f.e, before, mark)


def test_quench_needs_a_forge_mark_and_uses_it_up():
    from tests.foundation_fight import ALLY
    quench = 'tianxia.talent.blacksmith.break_the_bad_nail_quench_against_the_grain#quench_against_the_grain'
    for mark, hurt in (('Forge Mark', 0), ('Star Mark', 5)):
        f = Fight([quench])
        f._give(ALLY, {'type': 'mark', 'mark': mark, 'applies_to': 'target'})
        f.ally.armor_class, whole = 14, f.ally.current_hp
        f.foe_hits(5, who=ALLY, die=15, attack_bonus=0)
        assert (whole - f.ally.current_hp, f.me.reaction_available, bool(f.ally.conditions)) == (hurt, bool(hurt), bool(hurt)), mark


def test_an_option_chosen_before_the_damage_is_paid_at_once():
    """What happens between the choice and its effects may cost the same points."""
    from combat import path_numbers
    from combat.gate2_runtime_models import DiceSpec
    from tests.foundation_fight import FOE, ME, picking
    from combat.typed_executor import Context
    f = Fight(['tianxia.subpath.body.jujutsu.feature.gentle_fist'], primary='Body')
    f.me.resource_maximums['resource:core.stamina'] = f.me.resources['resource:core.stamina'] = 1
    strike = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.display_name == 'Unarmed Strike')
    ctx = Context(f.e, f.me, strike, f._intent(ME, FOE), strike.parameters['typed'], [f.foe], f.foe, {})
    with picking('no damage'):
        assert path_numbers.before_damage(ctx, f.foe, DiceSpec(count=1, sides=6)) is None
    assert f.me.resources['resource:core.stamina'] == 0
    path_numbers.paid_hit(ctx, f.foe, 'other')  # what it does then costs nothing more
    assert path_numbers._paid_already(ctx, path_numbers._rows(f.e, f.me, 'paid_hit')[0])


def test_shadow_step_leads_to_shadows_only():
    """On a bright field: beside another creature, whose shadow falls there, or to an Anchor of one's own."""
    from tests.foundation_fight import ME
    f = Fight(['TAL_SHADOW_SHADOW_STEP', 'TAL_SHADOW_SECOND_SILHOUETTE'], cl=14, qi=9)
    f.e.typed_control_modes = {ME: 'MANUAL'}
    offers = lambda: {(c.destination.x, c.destination.y) for c in f.e.legal_candidates() if 'Shadow Step' in c.display_name and c.destination}
    others = [who.position for who in f.e.state.actors.values() if who is not f.me]
    beside = offers()
    assert beside and all(any(max(abs(x - at.x), abs(y - at.y)) <= 1 for at in others) for x, y in beside)
    f.me_uses('Second Silhouette: Shadow Anchor at 1,8')
    assert offers() == beside | {(1, 8)}
