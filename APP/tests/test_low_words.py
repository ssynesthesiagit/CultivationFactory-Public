"""Shared rules for Path bonuses and Aspect versions."""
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
