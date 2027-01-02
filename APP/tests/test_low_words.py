"""Shared rules for Path bonuses, Aspect versions, talents and treasures."""
from combat import cost_reductions, factory_compiler
from tests.foundation_fight import Fight, ME


def test_next_movement_ignores_other_techniques():
    f = Fight(['TAL_SPACE_FOLD_STEP', 'SAND_BASE_SCOURING_HAND'])
    f._give(ME, {'type': 'condition', 'condition': 'step', 'duration': 'until_end_of_turn', 'applies_to': 'self',
                 'condition_data': {'rule': {'cost_cut': {'moves': True, 'aspect': 'any', 'amount': 1, 'minimum': 0}}}})
    for name, moves in [('Scouring Hand', False), ('Fold Step', True)]:
        source = next(a.source_definition_id for a in f.e.action_catalog.values() if a.display_name.startswith(name))
        assert bool(cost_reductions.next_cut(f.e, f.me, source)) == moves


def test_change_reaches_only_matching_prices_in_a_menu():
    choices = [{'hp_each': 4, 'amount': n} for n in (1, 2)] + [{'amount': 4}]
    rows = {'base': {'effects': [], 'while_active': [{'options': choices}]},
            'gift': {'upgrades': [{'of': ['base'], 'change': {'match': {'hp_each': 4}, 'set': {'hp_each': 3}}}]}}
    changed = factory_compiler.upgraded(list(rows), rows, 10)['base']
    assert [r.get('hp_each') for r in changed['while_active'][0]['options']] == [3, 3, None]
    assert choices[0]['hp_each'] == 4


def test_more_range_for_replacing_or_extending_a_strike():
    for field in ('range_ft_by_cl', 'add_range_ft_by_cl'):
        bands = [[1, 9, 25], [10, 40, 55]]
        rows = {'base': {'activation': {}, 'effects': [], 'modifier': {field: bands}},
                'gift': {'upgrades': [{'of': ['base'], 'plus_range_ft': 15}]}}
        changed = factory_compiler.upgraded(list(rows), rows, 10)['base']
        assert changed['modifier'][field] == [[1, 9, 40], [10, 40, 70]]
        assert bands[0][-1] == 25


def test_weapon_range_tracks_the_held_weapon():
    from combat.event_filters import fits

    for kit, reaches in [('jian', False), ('gong_jian', True)]:
        f = Fight([], kit={'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.' + kit, 'name': kit, 'quantity': 1}]}})
        f.foe.position = f.foe.position.model_copy(update={'x': f.me.position.x + 3})
        assert fits(f.e, f.me, {'by_within_ft': 'weapon_range'}, {'actor': f.foe}) is reaches


def test_an_upgrade_can_end_at_a_level():
    rows = {'base': {'effects': [{'type': 'general_flight'}]},
            'gift': {'upgrades': [{'of': ['base'], 'before_cl': 15, 'drop': ['general_flight']}]}}
    assert not factory_compiler.upgraded(list(rows), rows, 14)['base']['effects']
    assert factory_compiler.upgraded(list(rows), rows, 15)['base']['effects']


def test_distance_belongs_to_the_mount_being_ridden():
    from combat import event_filters, mounts

    f = Fight([])
    mounts.bind(f.e, f.me, f.ally)
    mounts._spend_mount_movement(f.me, f.ally, 20)
    assert event_filters._in_state(f.e, f.me, f.me, 'mount moved 20')
    assert not event_filters._in_state(f.e, f.me, f.me, 'mount moved 25')


def test_ally_at_initiative():
    from tests.h1_support import duel

    for allies, mode in [(None, 'NORMAL'), ([], 'ADVANTAGE')]:
        engine = duel(['version.guardian.without_delay_the_immediate_sentinel'], ally_mids=allies)
        roll = next(x for x in engine.events if x.event_type == 'INITIATIVE_ROLLED' and x.actor_id == ME)
        assert roll.payload['mode'] == mode


def test_opposed_win_reports_the_margin():
    from combat import typed_executor
    from tests.foundation_fight import FOE, picking
    from tests.h1_support import script

    f = Fight(['version.brute.tether_tyrant', 'TAL_BRUTE_GET_OVER_HERE'])
    f.foe.position = f.foe.position.model_copy(update={'x': 7})
    f.e._apply_condition(f.foe, 'condition:typed.tethered', 'test', ME, expires_on='UNTIL_REMOVED', data={'tether_ft': 30})
    action = next(a for a in f.e.action_catalog.values() if a.display_name == 'Brutal Shove')
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, FOE), action.parameters['typed'], [f.foe], f.foe, {})
    check = {'kind': 'check', 'ability': 'STR', 'skill': 'Athletics'}
    with picking('Walk to 4,6'):
        for dice, x in [([11, 12], 3), ([2, 20], 4)]:
            script(f.e, dice)
            typed_executor.resolve_opposed_check(ctx, f.foe, check, check)
            assert f.me.position.x == x


def test_follow_up_obeys_the_weapon_and_movement_requirements():
    for version, kit, expected in [('archer_s_rhythm', 'fei_biao', []), ('mobile_fusillade', 'gong_jian', [['moved 10']])]:
        f = Fight(['version.barrage.' + version], kit={'starting_kit': {'items': [
            {'item_id': 'tianxia.mortal.weapon.' + kit, 'name': kit, 'quantity': 1}]}})
        assert [a.parameters.get('needs') for a in f.e.action_catalog.values() if a.display_name.endswith(': Barrage')] == expected


def test_a_farther_button_takes_the_turns_discount():
    seed = 'tianxia.talent.spear.spear_light_seed_spear_qi_action_60_ft_line_5_ft_wide_2_resource'
    f = Fight(['synergy.qi.spear', seed], cl=17)
    square, qi = f'at {f.foe.position.x},{f.foe.position.y}', lambda: f.me.resources['resource:core.qi']
    paid = []
    for name in ('Usual', 'Usual', None, '30 feet farther, full price', 'Usual'):  # printed: 2 Qi
        if not name:
            f.next_round()
            continue
        had = qi()
        f.me_uses(f'Spear-Light Seed: {name} {square}')
        paid.append(had - qi())
    assert paid == [1, 2, 2, 2]
    assert [f.e.action_catalog[key].parameters['typed']['area']['size_ft'] for key in f.me.action_ids if 'spear_light_seed' in key] == [60, 90]


def test_the_farther_button_is_the_bonus_already():
    from tests.foundation_fight import needle
    f = Fight(['synergy.qi.air', 'tianxia.talent.air.downburst_seal_storm'], cl=17)
    asked, usual = [], needle.ask
    needle.ask = lambda *args, **more: asked.append(more['prompt']) or usual(*args, **more)
    try:
        for name in ('30 feet farther', 'Usual'):
            f.me_uses(f'Downburst Seal: {name} at 0,2')
            asked.append(name)
    finally:
        needle.ask = usual
    assert [line.split(':')[0] for line in asked] == ['30 feet farther', 'Outer Wind Circulation', 'Usual']


def test_drop_one_named_choice_without_losing_its_menu():
    menu = {'type': 'choose_effects', 'options': [{'label': 'Step'}, {'label': 'Grab'}]}
    rows = {'move': {'effects': [menu]}, 'gift': {'upgrades': [{'of': ['move'], 'drop': ['option:Grab']}]}}
    assert factory_compiler.upgraded(list(rows), rows, 5)['move']['effects'][0]['options'] == [{'label': 'Step'}]


def test_replace_only_the_matching_condition_inside_a_save():
    conditions = [{'type': 'condition', 'condition': name} for name in ('blind', 'prone')]
    change = {'match': conditions[0], 'replace': [{'type': 'reaction_denied'}, {'type': 'disadvantage'}]}
    rows = {'base': {'effects': [{'type': 'save', 'on_fail': conditions}]},
            'gift': {'upgrades': [{'of': ['base'], 'change': change}]}}
    result = factory_compiler.upgraded(list(rows), rows, 10)['base']['effects'][0]['on_fail']
    assert result == [*change['replace'], conditions[1]]


def test_discount_on_every_use_keeps_its_floor():
    f = Fight(['version.music.soloist', 'MUSIC_BASE_RESONANT_NOTE'])
    source = next(a.source_definition_id for a in f.e.action_catalog.values() if a.display_name.startswith('Resonant Note'))
    for price in (3, 3, 1):
        paid, used = cost_reductions.quote(f.e, f.me, source, [('resource:core.qi', price)])
        assert not used and paid[0][1] == max(1, price - 1)


def test_a_modifier_can_ignore_only_half_cover():
    from combat.effect_cover import passes

    typed = {}
    factory_compiler._reach_fields({'ignores_half_cover': True}, typed, 30, 5)
    assert passes(typed) == 2


def test_silent_casting_works_under_silence_and_does_not_trigger_voice_reactions():
    from combat import speech, typed_reactions

    voice = 'tianxia.talent.sound.thundering_voice_action_15_ft_cone_1_cp'
    for ids, spoken in [([voice], True), ([voice, 'version.sound.voiceless_sound_scripture'], False)]:
        f = Fight(ids)
        action = next(a for a in f.e.action_catalog.values() if a.display_name.startswith('Thundering Voice'))
        f._give(ME, {'type': 'condition', 'condition': 'silenced', 'applies_to': 'self', 'duration': 'until_end_of_turn'})
        assert (speech.voiceless(f.e, f.me, None, action) is False) == spoken
        assert typed_reactions._spoken(action.parameters['typed']) == spoken


def test_backlash_only_when_damage_breaks_the_named_concentration():
    from tests.h1_support import script

    seal = 'tianxia.talent.space.dimensional_seal_action_60_ft_conc_1_min_2_cp'
    f = Fight(['version.space.exile_seal_scripture', seal])
    source = next(a.source_definition_id for a in f.e.action_catalog.values() if a.display_name.startswith('Dimensional Seal'))
    for name, die, lost in [('other', 1, False), (source, 20, False), (source, 1, True)]:
        before = f.me.current_hp
        f.e._start_concentration(f.me, name)
        script(f.e, [die, 3, 3])
        f.e._concentration_check(f.me, 10)
        assert (f.me.current_hp < before) == lost


def test_half_damage_tracks_the_actual_recipient_of_an_attack():
    from combat import typed_executor
    from tests.h1_support import script

    f = Fight(['version.yang.gentle_sun', 'YANG_BASE_RISING_THREAD#rising_thread'], cl=12)
    action = next(a for a in f.e.action_catalog.values() if a.display_name == 'Rising Thread')
    typed = action.parameters['typed']
    for target, team, amount in [(f.foe, f.foe.team_id, 14), (f.ally, f.ally.team_id, 7), (f.ally, 'team:neutral', 7)]:
        target.team_id = team
        target.armor_class = 1
        before = target.current_hp
        script(f.e, [19, 19, 4, 4, 4, 4])
        ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, target.entity_id), typed, [target], target, {})
        typed_executor.run_effects(ctx, typed['effects'])
        assert before - target.current_hp == amount


def test_half_hp_uses_the_improved_wall():
    from types import SimpleNamespace
    from combat.effect_cover import stats

    wall = {'object': {'ac': 16, 'hp': '10+3*cl+2*cl', 'half_hp': True}}
    assert stats(SimpleNamespace(trigger_profile={'wall': wall, 'numbers': {'cl': 10}}))['hp'] == 30


def test_upgrade_can_choose_the_source_of_an_event():
    events = [{'type': 'on_event', 'of': [kind], 'effects': [{'type': 'crack'}]} for kind in ('weapon', 'unarmed')]
    upgrade = {'of': ['base'], 'for_event_of': 'weapon', 'rows': {'crack': {'on_break': [{'type': 'negate_attack'}]}}}
    rows = {'base': {'effects': events}, 'gift': {'upgrades': [upgrade]}}
    result = factory_compiler.upgraded(list(rows), rows, 10)['base']['effects']
    assert ['on_break' in event['effects'][0] for event in result] == [True, False]


def test_crack_on_the_striking_weapon_only():
    from combat.event_filters import _in_state
    f = Fight([], kit={'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.jian', 'name': 'jian', 'quantity': 1}]}})
    f.me_hits('Jian (Straight Sword) attack')
    f._give(ME, {'type': 'crack', 'applies_to': 'self'})
    assert _in_state(f.e, f.me, f.me, 'struck_with_cracked')
    f.me_hits()
    assert not _in_state(f.e, f.me, f.me, 'struck_with_cracked')


def test_unheard_and_unseen_are_from_the_owners_side():
    from combat.event_filters import _in_state
    f = Fight([])
    for condition, state in [('deafened', 'unheard'), ('blinded', 'unseen')]:
        f._give(ME, {'type': 'condition', 'condition': condition, 'applies_to': 'self', 'duration': 'one_minute'})
        assert _in_state(f.e, f.me, f.foe, state)
        assert not _in_state(f.e, f.foe, f.me, state)


def test_half_cover_uses_all_the_materials_on_the_ray():
    from combat.shot_geometry import scope
    f = Fight(['tianxia.talent.source.stone_cover_pulse', 'SOURCE_BASE_SOURCE_PULSE'])
    pulse = next(a for a in f.e.action_catalog.values() if a.display_name == 'Source Pulse')
    f.foe.position = f.me.position.model_copy(update={'x': f.me.position.x + 4})
    cell = f.me.position.x + 2, f.me.position.y
    f.e.grid.cover.add(cell)
    with scope(f.e, f.me, pulse):
        for material, bonus in [('stone', 0), ('wood', 2)]:
            f.e.grid.material_regions[cell] = [dict(material=material, terrain_type='SIMPLE_COVER', bottom=0, top=None)]
            assert f.e._raw_cover_bonus_actor_to_actor(f.me, f.foe) == bonus


def test_shared_space_rechecks_a_third_partys_miss_without_granting_advantage():
    from combat import creature_attachment, typed_executor
    from tests.h1_support import script
    from tests.foundation_fight import ALLY, FOE
    f = Fight(['tianxia.talent.athletics.scale_foe_close_quarters_technique#close_quarters_training'])
    f.me.armor_class, f.foe.armor_class = 35, 2
    script(f.e, [1, 20])
    f.me_uses('Close Quarters Training', FOE)
    assert f.me.position == f.foe.position and not creature_attachment.attack_mode(f.e, f.me, f.foe)
    before = f.foe.current_hp
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ALLY and a.display_name == 'Unarmed Strike')
    typed = action.parameters['typed']
    script(f.e, [12, 12])
    ctx = typed_executor.Context(f.e, f.ally, action, f._intent(ALLY, ME), typed, [f.me], f.me, {})
    typed_executor.run_effects(ctx, typed['effects'])
    assert f.foe.current_hp < before


def test_a_larger_creature_shares_the_space_of_a_smaller_one():
    """It was put onto the foe and no longer counted as sharing its space, so the fight stopped on two creatures in one square."""
    from combat import creature_attachment, dynamic_size
    from tests.h1_support import script
    from tests.foundation_fight import FOE
    f = Fight(['tianxia.talent.athletics.scale_foe_close_quarters_technique#close_quarters_training'])
    dynamic_size.apply_growth(f.e, f.me, 'Large', 'action:test.growth', source_actor_id=ME, expires_on='START_OF_SOURCE_NEXT_TURN')
    script(f.e, [1, 20])
    f.me_uses('Close Quarters Training', FOE)
    assert creature_attachment.carrier(f.e, f.me) is f.foe and set(f.e._actor_cells(f.foe)) < set(f.e._actor_cells(f.me))
    f.e._assert_invariants()


def test_marked_nodes_and_their_domain_share_one_activation():
    from combat.action_geometry import mark_cells
    f = Fight(['tianxia.talent.verdant_growth.sovereign_grove_arts#forest_without_center',
               'tianxia.talent.verdant_growth.grove_domain_court_of_root_and_branch_domain'], cl=18, qi=14)
    f.me_uses('Grove Domain: Court of Root and Branch')
    assert len(mark_cells(f.e, f.me, 'Grove Node')) == 3 and len(f.e.state.zones) == 4


def _treasures(*names):
    items = [dict(treasure_id='tianxia.treasure.wondrous.' + name, name=name, attunement_slots=0,
                  item_type='Wondrous Item', text='') for name in names]
    return dict(starting_kit=dict(items=[], resolved_treasure_purchases=dict(wondrous=items)))


def _ritual(name):
    from combat import prefight
    f = Fight([], kit=_treasures(name))
    options = prefight.options(f.e.action_catalog.values(), ME)
    prefight.cast(f.e, f.me, {'prefight': {'picks': [options[0]['action_id']], 'options': options}})
    return f


def test_zone_cover_uses_actual_origin_and_expires_with_the_cone():
    from combat import armour, effect_cover, zones
    from tests.foundation_fight import FOE
    from tests.h1_support import ready

    part = dict(name='Guard', enhancement_id='tianxia.treasure.armor_enhancement.ninefold_dragon_guard')
    armor = dict(chassis=dict(armour.catalog()['tianxia.mortal.armor.shield']), name='Shield',
                 refinement_bonus=1, enchantments=[], enhancements=[part])
    f = Fight([], kit={'starting_kit': dict(items=[], resolved_treasure_armor=armor)})
    ready(f.e)
    f.me_uses('Ninefold Dragon Guard at 1,4')
    zone, = f.e.state.zones.values()
    assert f.me.position in zone.affected_cells and len(zone.affected_cells) == 8
    for point, bonus in [(f.me.position, 0), ((10, 6), 5)]:
        assert effect_cover.granted(f.e, FOE, f.me, origins=[point]) == bonus
    f.next_round()
    zones.on_turn_start(f.e, f.me)
    assert not effect_cover.granted(f.e, FOE, f.me, origins=[(10, 6)])


def test_resist_all_and_adapt_only_after_taking_that_type():
    from combat import effect_cover
    f = _ritual('160.ninefold_tribulation_shelter')
    z, = f.e.state.zones.values()
    for i, (kind, hp) in enumerate([('FIRE', 485), ('FIRE', 485), ('COLD', 470), ('FIRE', 470), ('FIRE', 455)]):
        if i >= 3:
            f.next_round()
        effect_cover.damage_section(f.e, z, z.center, 30, 'test', kind)
        assert effect_cover.hit_points_left(z, z.center) == hp


def test_layers_reset_hp_only_while_they_last():
    from combat import effect_cover
    f = _ritual('187.nine_sun_calamity_shelter')
    z, = f.e.state.zones.values()
    for _ in range(9):
        effect_cover.damage_section(f.e, z, z.center, 4500, 'test', 'FIRE')
        assert effect_cover.hit_points_left(z, z.center) == 500 and z.active
    effect_cover.damage_section(f.e, z, z.center, 4500, 'test', 'FIRE')
    assert not z.active


def test_damage_shares_once_in_both_directions():
    from tests.foundation_fight import FOE
    f = _ritual('432.sworn_siblings_cups')
    for target in (f.me, f.ally):
        before = [actor.current_hp for actor in (f.me, f.ally)]
        f.e._commit_damage(target, 12, 'FIRE', 'test', FOE, None, reaction_depth=0)
        assert [actor.current_hp for actor in (f.me, f.ally)] == [hp - 6 for hp in before]


def test_holder_state_tracks_friendly_areas_on_saves_and_item_dcs():
    from combat import typed_executor, roll_modifiers
    from tests.foundation_fight import ALLY, FOE
    from tests.test_attunement import ARMOR

    kit = _treasures('150.heaven_sound_warning_bell', '173.sect_guardian_heaven_bell', '438.gong_from_the_bottom_of_the_lake')
    part = dict(name='Circuit', enhancement_id='tianxia.treasure.armor_enhancement.formation_circuit_armor')
    kit['starting_kit']['resolved_treasure_armor'] = {**ARMOR, 'enhancements': [part, part]}
    f = Fight(['FORMATIONS_BASE_PREPARED_ARRAY'], kit=kit)
    assert not any('heaven_sound_warning_bell' in key or 'sect_guardian_heaven_bell' in key for key in f.me.action_ids)
    array, gong = [next(a for a in f.e.action_catalog.values() if name in a.display_name)
                   for name in ('Prepared Array', 'Gong From the Bottom')]
    typed = array.parameters['typed']
    ctx = typed_executor.Context(f.e, f.me, array, f._intent(ME, ME), typed, [f.me], f.me, {})
    typed_executor.run_effects(ctx, typed['effects'][:1])
    zone, = f.e.state.zones.values()
    for owner, bonus in [(FOE, 0), (ALLY, 1)]:
        zone.owner_id = owner
        assert f.e._roll_save(f.me, 'CON', 18, 'test').modifier == f.me.saving_throws['CON'] + bonus
        for action, amount in [(gong, bonus), (array, 0)]:
            records = roll_modifiers.roll_modifiers(f.e, f.me, 'save_dc', action.source_definition_id)
            assert sum(row['amount'] for row in records) == amount


def test_forced_movement_immunity_only_against_listed_aspects():
    from combat import typed_executor
    from tests.foundation_fight import FOE
    f = Fight([], kit=_treasures('178.ocean_subduing_sovereign_pearl'))
    a = next(a for a in f.e.action_catalog.values() if a.owner_id == FOE and a.display_name == 'Unarmed Strike')
    for aspect, x in [('water', 3), ('earth', 2)]:
        typed = {**a.parameters['typed'], 'aspect': 'tianxia.aspect.' + aspect}
        ctx = typed_executor.Context(f.e, f.foe, a, f._intent(FOE, ME), typed, [f.me], f.me, {})
        typed_executor.block_forced_movement(ctx, dict(direction='away', distance_ft=5, applies_to='target', type='forced_movement'))
        assert f.me.position.x == x


def test_pb_bonus_to_a_cultivation_check():
    from combat import on_hit_data, typed_executor
    from tests.foundation_fight import FOE
    from tests.h1_support import script
    f = Fight(['synergy.qi.wrestling', 'tianxia.talent.wrestling.core_clinch_supremacy#cultivation_suppressing_grip'], cl=10)
    a = next(a for a in f.e.action_catalog.values() if 'Cultivation-Suppressing Grip' in a.display_name)
    ctx = typed_executor.Context(f.e, f.me, a, f._intent(ME, FOE), a.parameters['typed'], [f.foe], f.foe, {})
    script(f.e, [9, 9])
    check = ctx.typed['effects'][1]['check']
    plain = on_hit_data.roll_aspect(ctx, check['name'], 18)
    assert on_hit_data.roll_aspect(ctx, check['name'], 18, check).total == plain.total + f.me.proficiency_bonus


def test_strict_approach_disallows_a_sideways_step():
    from types import SimpleNamespace
    from combat.granted_movement import ends_no_farther
    from tests.foundation_fight import FOE
    f = Fight([])
    f.foe.position = f.me.position.model_copy(update={'x': 7})
    side = SimpleNamespace(destination=f.me.position.model_copy(update={'y': 5}))
    assert ends_no_farther(f.e, f.me, side, FOE)
    assert not ends_no_farther(f.e, f.me, side, FOE, closer=True)


def test_mounted_speed_and_reach_are_limited_to_named_actions():
    from combat import attack_reach, motion, mounts, typed_reactions
    charge = 'tianxia.talent.spear.charges_nets_spear_light#dragon_spear_charge'
    kit = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.qiang', 'name': 'qiang', 'quantity': 1}]}}
    f = Fight(['version.spear.cavalry_spear_scripture', charge], kit=kit)
    step = next(a for a in f.e.action_catalog.values() if a.display_name == 'Dragon-Spear Charge').parameters['typed']['effects'][0]
    source = 'tianxia.talent.spear.intercepting_thrust_reaction_when_a_foe_enters_your_spear_line_or_moves_10_ft_toward_you_adjacent_ally_1_resource_or_focus'
    effect = {'type': 'attack', 'attack_kind': 'cultivation_melee', 'strike_with': 'spear'}
    f.ally.speed_ft = 55
    for riding, speed in [(False, 30), (True, 55)]:
        if riding:
            mounts.bind(f.e, f.me, f.ally)
        assert motion.allowance(f.e, f.me, step) == speed
        for name in (source, 'other'):
            row = {'feature_id': name, 'effects': [effect]}
            action = typed_reactions.generic_reaction_context(f.e, f.me, f.foe, row).action
            assert attack_reach.maximum(f.e, f.me, action, reaction=True) == (15 if riding and name == source else 10)


def test_damage_for_each_mark_on_the_creature_or_on_oneself():
    from tests.foundation_fight import FOE
    from tests.h1_support import script
    f = Fight([])
    for who, count in ((FOE, 3), (ME, 2)):
        for _ in range(count):
            f._give(who, {'type': 'mark', 'mark': 'Cut', 'stacking': 5, 'applies_to': 'target', 'duration': {'kind': 'one_minute'}})
    for bearer, dealt in ((None, 3 * (4 + 2)), ('self', 2 * (4 + 2))):
        before = f.foe.current_hp
        script(f.e, [2] * 5)
        f._give(FOE, {'type': 'damage', 'applies_to': 'target', 'dice': {'count': 1, 'sides': 6}, 'formula': 'pb', 'per_mark': 'Cut',
                      'damage_types': ['force'], **({'borne_by': bearer} if bearer else {})})
        assert before - f.foe.current_hp == dealt


def test_a_mark_reduces_damage_by_as_much_as_it_is_deep():
    f = Fight([])
    rule = {'damage_resistance_rules': [{'damage_types': ['fire'], 'kind': 'reduction', 'amount': 'pb', 'per_mark': True}]}
    for depth in (1, 2):
        f._give(ME, {'type': 'mark', 'mark': 'Learned', 'stacking': 3, 'applies_to': 'self', 'duration': {'kind': 'one_minute'}, 'rule': rule})
        before = f.me.current_hp
        f.foe_hits(24, 'FIRE')
        assert before - f.me.current_hp == 24 - 4 * depth


def test_an_upgrade_makes_what_an_art_does_last_a_minute_with_a_save():
    own = {'ability': 'STR', 'when': 'end'}
    effects = [{'type': 'speed', 'set_ft': 0, 'duration': {'kind': 'until_start_of_your_next_turn'}},
               {'type': 'condition', 'condition': 'stunned', 'duration': 'until_end_of_its_next_turn', 'repeat_save': own},
               {'type': 'ac_bonus', 'bonus': -2, 'duration': 'until_removed'}]
    rows = {'base': {'effects': effects}, 'gift': {'upgrades': [{'of': ['base'], 'lasts': {'ability': 'CON', 'when': 'end'}}]}}
    speed, stun, armor = factory_compiler.upgraded(list(rows), rows, 10)['base']['effects']
    assert (speed['duration'], speed['repeat_save']['ability']) == (stun['duration'], 'CON') == ('one_minute', 'CON')
    assert stun['repeat_save'] == own and armor == effects[2]


def test_one_save_ends_every_kind_of_effect_it_holds():
    from tests.foundation_fight import FOE, turns
    f = Fight([])
    save = {'duration': 'one_minute', 'repeat_save': {'ability': 'CON', 'when': 'end'}}
    f.i_force_save(FOE, 'WIS', on_fail=[{**row, 'applies_to': 'target', **save} for row in (
        {'type': 'speed', 'flat': -10}, {'type': 'ac_bonus', 'bonus': -2}, {'type': 'reaction_denied'}, {'type': 'condition', 'condition': 'blinded'})])
    assert f.e._effective_speed(f.foe) == 20 and len(f.foe.conditions) >= 2
    turns(f, *[1] * 9)
    assert f.e._effective_speed(f.foe) == 20 and len(f.foe.conditions) >= 2
    turns(f, *[20] * 9)
    assert f.e._effective_speed(f.foe) == 30 and not f.foe.modifiers and not f.foe.conditions


def test_until_the_end_of_its_next_turn_is_one_turn_for_every_kind_of_effect():
    from tests.foundation_fight import FOE, turns
    f = Fight([])
    clock = {'kind': 'until_end_of_its_next_turn'}
    for row in ({'type': 'speed', 'flat': -10}, {'type': 'state', 'state': 'watched'}, {'type': 'mark', 'mark': 'Cut'}, {'type': 'disadvantage', 'roll_target': {'kind': 'attack'}}):
        f._give(FOE, {**row, 'applies_to': 'target', 'duration': clock})
    assert f.e._effective_speed(f.foe) == 20 and len(f.foe.conditions) >= 2
    turns(f)
    assert f.e._effective_speed(f.foe) == 30 and not f.foe.modifiers and not f.foe.conditions


def test_temporary_hp_given_to_a_friend_tells_its_giver_when_it_is_used_up():
    from tests.foundation_fight import ALLY, picking
    f = Fight(['tianxia.talent.vitality.read_the_pulse'], primary='Chakra')
    f._give(ALLY, {'type': 'temp_hp', 'flat': 10, 'applies_to': 'target'})
    for damage, beats in ((4, 0), (20, 1)):
        with picking('Advantage'):
            f.foe_hits(damage, who=ALLY)
        assert len(f.ally.conditions) == beats
