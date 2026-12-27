"""Interactions between later gifts and the abilities they change."""
from tests.foundation_fight import ALLY, FOE, ME, Fight


def test_only_the_assigned_ally_can_exchange_with_its_body():
    from combat.summons import of_group
    f = Fight(['CHAINS_BASE_SET_THE_TETHER'])
    f.foe.summon = {'owner': ME, 'for_ally': ALLY, 'group': 'copies'}
    assert of_group(f.e, f.ally, f.foe, 'assigned:copies')
    assert not of_group(f.e, f.me, f.foe, 'assigned:copies')


PAPER = 'tianxia.subpath.qi.paper_cultivator.feature.'


def test_a_redirected_miss_destroys_the_substitute_after_the_roll():
    f = Fight([PAPER + 'paper_clone'], cl=33, qi=20)
    f.me_uses('Paper Clone')
    f.foe_misses()
    kinds = [event.event_type for event in f.e.events]
    assert kinds.index('ATTACK_RETARGETED') < kinds.index('ATTACK_ROLLED') < kinds.index('ENTITY_DEFEATED')


def test_free_special_uses_the_summons_action():
    from combat import summons, typed_executor
    f = Fight([PAPER + 'paper_dragon'], cl=33)
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, FOE), {}, [f.foe], f.foe)
    summons.summon(f.e, f.me, 'paper_dragon', ctx.source, beside=(f.foe.position, 5))
    typed_executor.run_effects(ctx, [{'type': 'on_summon', 'summon': 'paper_dragon', 'act': 'wingbeat'}])
    assert any(x.event_type == 'SAVE_ROLLED' and x.source_definition_id.endswith('.wingbeat') for x in f.e.events)


def test_a_repeat_reaches_its_recipient_not_a_nearer_substitute():
    from combat import typed_executor
    f = Fight(['TAL_FLOWERS_PETAL_DART'])
    f.ally.position = f.ally.position.model_copy(update={'x': 14})
    for who in (f.me, f.ally):
        f.e._apply_condition(who, 'condition:typed.charmed', 'test', FOE, expires_on='UNTIL_REMOVED',
                             data={'origin_save': {'ability': 'WIS', 'dc': 1}})
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {}, [f.ally], f.ally, {'ended_condition': 'charmed'})
    typed_executor.run_effects(ctx, [{'type': 'repeat_save', 'conditions': 'ended', 'count': 1, 'advantage': True}])
    assert [who for who in (f.me, f.ally) if any(c.source_actor_id == FOE for c in who.conditions.values())] == [f.me]


def test_a_carried_zone_keeps_its_chosen_save_while_the_owner_is_inside():
    from combat import typed_executor, zones
    f = Fight(['TAL_FLOWERS_PETAL_DART'])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, FOE), {'source': action.source_definition_id}, [f.foe], f.foe)
    save = {'type': 'save', 'ability': 'con', 'dc': 100, 'applies_to': 'target',
            'on_fail': [{'type': 'damage', 'flat': 9, 'damage_types': ['cold'], 'applies_to': 'target'}]}
    typed_executor.run_effects(ctx, [{'type': 'spatial_absence', 'applies_to': 'self', 'inside': True, 'duration': 'until_start_of_next_turn'},
        {'type': 'zone', 'zone_spec': {'name': 'Mist', 'anchor_id': 'target', 'shape': 'sphere', 'size_ft': 20,
         'triggers': [{'on': ['start'], 'who': 'any'}]}, 'choose_trigger': {'name': 'Wind', 'count': 1,
         'options': [{'label': 'Cold', 'while_target': 'enemy', 'effects': [save]}]}}])
    before = f.foe.current_hp
    zones.fire_trigger(f.e, zones.owned(f.e, f.me, 'mist')[0], f.foe, 'start')
    assert f.foe.current_hp == before - 9


def test_no_party_does_not_mean_every_creature():
    from combat import typed_executor
    f = Fight(['TAL_FLOWERS_PETAL_DART'])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {}, [f.ally], f.ally)
    typed_executor.run_effects(ctx, [{'type': 'extra_targets', 'who': 'any', 'party': 'signed', 'choice_name': 'Group',
        'count': 1, 'effects': [{'type': 'temp_hp', 'applies_to': 'target', 'flat': 7}]}])
    assert not any(who.temporary_hp for who in f.e.state.actors.values())


def test_contributors_must_share_the_same_grant():
    from combat import mark_limits, typed_executor
    f = Fight(['TAL_FLOWERS_PETAL_DART'])
    for who, source in [(f.me, 'a'), (f.ally, 'a'), (f.foe, 'b')]:
        f.e._apply_condition(who, typed_executor.PREFIX + 'signed', source, ME, expires_on='UNTIL_REMOVED')
        f._give(who.entity_id, {'type': 'mark', 'mark': 'seal', 'applies_to': 'target'})
    assert mark_limits.contributors(f.e, f.me, f.ally, 'signed', 'seal') == [f.me]


def test_held_credit_changes_the_reaction_price_not_its_template():
    from combat.typed_reactions import _paid_as_able
    f = Fight(['TAL_FLOWERS_PETAL_DART'])
    f.e._apply_condition(f.me, 'condition:typed.state.reserve', 'test', ME, expires_on='UNTIL_REMOVED', data={'holds': 1})
    row = {'costs': [{'resource_id': 'stones', 'amount': 3}], 'cost_credit': {'stones': 'held_in_reserve'}}
    assert _paid_as_able(f.e, f.me, row)['costs'][0]['amount'] == 2
    assert row['costs'][0]['amount'] == 3


def test_surrender_turns_only_the_confirmed_hit():
    from combat import typed_executor
    from combat.gate2_runtime_models import DiceSpec
    f = Fight(['TAL_FLOWERS_PETAL_DART'])
    f.e._apply_condition(f.me, typed_executor.PREFIX + 'adapted_fire', 'test', ME, expires_on='UNTIL_REMOVED')
    f.foe_hits(4, 'FIRE')
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    strike = {'damage': DiceSpec(count=1, sides=4), 'damage_type': 'SLASHING'}
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, FOE), {'triggering_attack_spec': strike}, [f.foe], f.foe)
    typed_executor.run_effects(ctx, [{'type': 'end_effect', 'applies_to': 'self', 'conditions': ['state.adapted_*'],
        'select': 'any', 'dealt': 'adapted', 'turn_hit': True, 'ignore_resistance': True}])
    assert strike['damage_type'] == 'FIRE' and strike['ignore_resistance'] and not typed_executor.active(f.e, f.me, 'adapted_fire')


def test_partial_return_chooses_only_an_open_space_inside_the_field():
    from combat import typed_executor
    from combat.event_filters import _in_state
    f = Fight(['TAL_FLOWERS_PETAL_DART'])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, FOE), {}, [f.foe], f.foe)
    for who in (f.ally, f.foe):
        typed_executor.run_effects(ctx.on_hit_context(who), [{'type': 'spatial_absence', 'held': True, 'applies_to': 'target', 'duration': 'one_minute'}])
    typed_executor.run_effects(ctx, [{'type': 'zone', 'zone_spec': {'name': 'Field', 'center': 'self', 'shape': 'sphere', 'size_ft': 10}}])
    zone = next(z for z in f.e.state.zones.values() if z.trigger_profile['name'] == 'Field')
    for who in (f.foe, f.ally):
        typed_executor.run_effects(ctx.on_hit_context(who), [{'type': 'remove_condition', 'condition': 'spatial_absence',
                                  'applies_to': 'target', 'return_inside': 'Field'}])
        assert who.position in zone.affected_cells and _in_state(f.e, f.me, f.me, 'has prisoner') == (who is f.foe)
    assert f.foe.position != f.ally.position


def test_only_the_chosen_rider_repeats_after_selecting_the_second_target():
    from combat.factory_compiler import offer_riders
    menu = {'type': 'choose_effects', 'riders': 'Seal', 'free': True,
            'repeat_rider': {'Seal': {'choice_name': 'Repeat', 'ways': [[]], 'requires_mark': 'Point'}}}
    rows = {key: {'aspect_id': 'a', 'name': key, 'tags': ['Seal'], 'effects': [{'type': 'state', 'name': key}]}
            for key in ('one', 'two')}
    rows['apply'] = {'aspect_id': 'a', 'effects': [menu]}
    filled, _ = offer_riders(list(rows), rows, 'qi', {}, None)
    for option in filled['apply']['effects'][0]['options']:
        original, other = option['effects']
        assert other['requires_mark'] == 'Point' and other['effects'][0]['effects'] == [original]


def test_cut_gives_both_ends_the_mark_but_just_one_the_follow_up():
    from combat import typed_executor as tx
    f = Fight(['CHAINS_BASE_SET_THE_TETHER'])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = tx.Context(f.e, f.me, action, f._intent(ME, FOE), {'source': 'cut'}, [f.foe], f.foe)
    f.foe.summon = {'owner': ALLY}
    tx.run_effects(ctx, [{'type': 'choose_effects', 'name': 'Cut', 'options': [
        {'label': 'Disconnect', 'connection': 'summoner', 'effects': []}],
        'both_ends': [{'type': 'mark', 'mark': 'Test', 'applies_to': 'target'}],
        'either_end': {'name': 'Reward', 'effects': [{'type': 'temp_hp', 'flat': 4, 'applies_to': 'target'}]}}])
    assert all(tx.bears_mark(a, ME, 'Test') for a in (f.foe, f.ally))
    assert f.foe.temporary_hp + f.ally.temporary_hp == 4


def test_temp_hp_check_stops_at_latest_accepted_grant():
    from types import SimpleNamespace
    from combat.temp_hp_terms import held_grant
    receipts = [SimpleNamespace(event_type='TEMP_HP_GRANTED', target_ids=[ALLY], source_definition_id='gift',
                 sequence=i, payload={'before': before, 'after': 10}) for i, before in enumerate((0, 10), 1)]
    assert held_grant([None, *receipts], ALLY) == ('gift', 10, 1, None)


def test_arrival_reduction_commits_once_without_a_second_effect_search():
    from unittest.mock import patch
    from combat import typed_reactions as tr
    f = Fight(['CHAINS_BASE_SET_THE_TETHER'])
    row = {'feature_id': 'brace', 'per_arrival': {'most': 3}}
    with patch.object(tr, '_arrival_reduction', return_value=8) as arrive:
        reduced, _ = tr._commit_damage_reduction_values(f.e, f.me, f.ally, row, 30, 24, [], [])
    assert reduced == 16 and arrive.call_count == 1


def test_pull_moves_only_the_severed_area_instead_of_the_paid_follow_up():
    from combat import links, typed_executor as tx
    from tests.foundation_fight import picking
    f = Fight(['TAL_FLOWERS_PETAL_DART'])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = tx.Context(f.e, f.me, action, f._intent(ME, FOE), {'source': 'cut'}, [f.foe], f.foe)
    f._give(ME, {'type': 'zone', 'zone_spec': {'name': 'Blade', 'shape': 'sphere', 'size_ft': 5}})
    zone = next(z for z in f.e.state.zones.values() if z.trigger_profile.get('name') == 'Blade')
    zone.owner_id, zone.trigger_profile['serves_as'], zone.center = FOE, 'weapon', f.foe.position
    with picking('Pull blade'):
        links.cut(ctx, {'name': 'Cut', 'both_ends': [], 'pull_area': {'source': 'weapon', 'name': 'Pull blade', 'distance_ft': 60},
                  'either_end': {'name': 'Other', 'effects': [{'type': 'temp_hp', 'flat': 4, 'applies_to': 'target'}]}},
                  {'connection': 'area', 'effects': []})
    assert zone.center == f.me.position != f.foe.position and not f.foe.temporary_hp
