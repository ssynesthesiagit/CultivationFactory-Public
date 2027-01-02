"""Distances measured from the source of an effect."""
from tests.foundation_fight import Fight, FOE


def test_push_stops_at_radius():
    f = Fight([])
    shove = {'type': 'forced_movement', 'direction': 'away', 'to_radius_ft': 15, 'applies_to': 'target'}
    for _ in range(2):
        f._give(FOE, shove)
        assert f.e._distance_actor_to_actor(f.me, f.foe) == 15


def test_line_continues_from_its_endpoint_not_its_origin():
    from tests.foundation_fight import ALLY

    f = Fight([])
    f.ally.position = f.me.position.model_copy(update={'x': 6})
    for x, loss in [(8, 1), (9, 0)]:
        f.foe.position = f.me.position.model_copy(update={'x': x})
        before = f.foe.current_hp
        f._give(ALLY, {'type': 'extra_targets', 'from': ['self'], 'to': ['first'], 'beyond_ft': 10,
                       'area': {'shape': 'line', 'size_ft': 15, 'width_ft': 5}, 'range_ft': 0,
                       'who': 'hostile', 'count': 'any', 'choose': False, 'sight': False,
                       'effects': [{'type': 'damage', 'flat': 1, 'damage_types': ['force'], 'applies_to': 'target'}]})
        assert f.foe.current_hp == before - loss


def test_granted_hop_does_not_repeat_the_parent_landing():
    from combat import paid_relocation, typed_executor
    from tests.foundation_fight import ME

    f = Fight([])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    start = f.me.position
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, FOE), {'area': {'landing': True}}, [f.foe], f.foe)
    ctx.damage_cache['_checkpoint_aim'] = start
    assert paid_relocation.reaction_teleport(ctx, {'distance_ft': 10})
    assert 0 < f.e.grid.distance_ft(start, f.me.position) <= 10


def test_only_unused_forced_movement_reduction_is_kept():
    from combat import typed_reactions, typed_executor
    from tests.foundation_fight import ME

    path = 'tianxia.tradition.spirit.equal_measure_scripture.feature.'
    f = Fight([path + 'exact_counterweight', path + 'keep_the_difference'], cl=23, primary='Resonance')
    f._give(ME, {'type': 'state', 'name': 'measure_motion', 'applies_to': 'self', 'duration': 'special'})
    f.me.reaction_available = True
    assert typed_reactions.on_forced_movement(f.e, f.me, f.foe, 5) == 0
    assert typed_executor.held_in(f.e, f.me, 'held_in_motion_balance') == 15


def test_preview_never_spends_the_resource_that_changes_healing():
    from combat.typed_executor import stored_healing_reductions

    path = 'tianxia.subpath.body.black_thorn_demon_body.feature.'
    f = Fight([path + 'thorn_flesh_armory', path + 'prune_the_crown'], cl=23, primary='Stamina')
    pool = 'resource:named.demon_spine'
    f.me.resources[pool] = 3
    for commit, spent in [(False, 0), (True, 1)]:
        amount = stored_healing_reductions(f.e, f.me, 15, consume=commit, healer=f.ally)
        assert f.me.resources[pool] == 3 - spent
        assert (amount == 15) == commit


def test_protected_creature_strikes_only_with_the_added_distance():
    from combat.typed_executor import Context, run_effects
    from tests.foundation_fight import ALLY, ME
    from tests.h1_support import script

    f = Fight([])
    f.foe.position = f.me.position.model_copy(update={'x': 10})
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = Context(f.e, f.me, action, None, {'protects': ALLY}, [f.foe], f.foe, {})
    before = f.foe.current_hp
    for extend in (False, True):
        script(f.e, [18] * 4)
        run_effects(ctx, [dict(type='granted_weapon_attack', by='protected', at='target', melee=True,
                               unarmed='too', add_distance=extend)])
        assert (f.foe.current_hp < before) == extend
        assert f.ally.reaction_available


def test_no_free_target_when_the_whole_count_is_paid():

    f = Fight([], primary="Stamina")
    pool = 'resource:core.stamina'
    for budget in (0, 1):
        f.me.resources[pool] = budget
        f.ally.current_hp = 10
        f._give(FOE, dict(type='extra_targets', who='ally', exclude_self=True, range_ft=30,
                          count={'paid': dict(resource=pool, per_extra=1, maximum=1, base=0)},
                          effects=[dict(type='healing', applies_to='target', flat=2)]))
        assert f.ally.current_hp == 10 + 2 * budget and not f.me.resources[pool]


def test_redirected_temporary_hp_remains_temporary():
    f = Fight([])
    f.ally.current_hp = 10
    f.e._pending_healing = {'amount': 13, 'kind': 'temp_hp'}
    f._give(FOE, dict(type='healing_reduction', applies_to='target', amount='none', pending_gain=True,
                      give_to=dict(who='ally', count=1, exclude_self=True, range_ft=30)))
    assert f.e._pending_healing['amount'] == 0
    assert (f.ally.temporary_hp, f.ally.current_hp) == (13, 10)


def test_a_bent_line_uses_one_damage_roll_and_hits_the_corner_once():
    from combat import effect_kinds, typed_executor
    from tests.foundation_fight import ME
    from tests.h1_support import script

    f = Fight([])
    f.ally.team_id = f.foe.team_id
    f.foe.position = f.me.position.model_copy(update={'x': 8})
    f.ally.position = f.foe.position.model_copy(update={'y': 10})
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    area = {'shape': 'line', 'size_ft': 30, 'width_ft': 5}
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, FOE), {'area': area}, [f.foe], f.foe)
    ctx.damage_cache['_checkpoint_aim'] = f.foe.position
    damage = {'type': 'damage', 'dice': {'count': 1, 'sides': 8}, 'damage_types': ['force'], 'applies_to': 'target'}
    save = {'type': 'save', 'ability': 'dex', 'dc': 40, 'applies_to': 'creatures_in_area', 'on_fail': [damage], 'on_success': []}
    script(f.e, [1, 4, 1, 7])
    before = f.foe.current_hp, f.ally.current_hp
    effect_kinds.piercing_area(ctx, {'effects': [save], 'bends': 1})
    assert before[0] - f.foe.current_hp == before[1] - f.ally.current_hp > 0


def test_a_missed_deed_cannot_pay_for_a_new_subject():
    from tests.test_powers_zm import fight, script
    from tests.h1_support import ready

    f = fight('finish_what_you_started', 'deed_follows_word', cl=23, primary='Resonance')
    f.me.resources['resource:named.credence'] = 2
    f.ally.team_id = f.foe.team_id
    name = 'Deed Follows Word: Challenge, 2 Credence'
    ready(f.e)
    assert len({c.target_ids for c in f.e.legal_candidates() if c.display_name == name}) == 2
    script(f.e, [1] * 40)
    f.me_uses(name, FOE)
    ready(f.e)
    assert {c.target_ids for c in f.e.legal_candidates() if c.display_name == name} == {(FOE,)}


def test_lent_unarmed_reach_is_not_opportunity_reach():
    from combat.attack_reach import maximum
    from combat.weapon_delivery import triggered_melee_weapon
    f = Fight([])
    f._give(FOE, {'type': 'state', 'name': 'stretch', 'applies_to': 'target', 'rule': {'unarmed_turn_ft': 5}})
    strike = triggered_melee_weapon(f.e, f.foe, unarmed=True)
    f.e.state.current_actor_id = FOE
    assert maximum(f.e, f.foe, strike) == 10
    assert maximum(f.e, f.foe, strike, opportunity=True) == 5


def test_a_weapon_dice_rider_uses_the_weapon_that_carried_the_technique():
    from tests.test_powers_zd import fight, own, press
    ids = own('formation_breaking_halberd_cultivator', 'three_edges_doctrine')
    f = fight([*ids, 'insight.heavy-armament-conduction'], 'ji', cl=11)
    hit = press(f, 'through your halberd', target=FOE, dice=[15, 5, *[2] * 5, 8])
    packets = [event.payload for event in hit if event.event_type == 'DAMAGE_COMMITTED']
    assert packets[-1]['damage_type'] == 'PIERCING' and packets[-1]['hp_damage'] == 8


def test_bond_scores_precede_companion_attack_numbers():
    bond = 'insight.legacy-beast-tamers-bond'
    f = Fight([bond] * 3 + ['tianxia.talent.beastmastery.spirit_beast_covenant_bond'], picks={bond: 'str+wis'})
    beast = next(a for a in f.e.state.actors.values() if 'covenant_beast' in a.entity_id)
    assert (beast.saving_throws['STR'], beast.saving_throws['WIS']) == (5, 4)
    hit = next(a for a in f.e.action_catalog.values() if a.owner_id == beast.entity_id and a.display_name == 'Companion Strike')
    assert hit.parameters['typed']['numbers']['attack_bonus'] == 9


def test_only_the_first_armament_origin_halves_qi_rounded_up():
    from tests.test_powers_path_qi import ARMAMENT, F, LINK, QI, _buttons, _turn, _use
    bind = "tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_bind"
    f = Fight([*ARMAMENT, LINK, F + 'nascent_soul', F + 'the_decree_rides_the_blade', bind], cl=31, qi=12)
    f.foe.current_hp = f.foe.maximum_hp = 2000
    _use(f, 'Domain Armament: Slashing at 6,6')
    f.e.end_turn()
    _turn(f, 5)
    assert _use(f, 'Shadow Bind', FOE) == 3
    _use(f, 'Nascent Armament')
    remote, = _buttons(f, 'Shadow Bind', FOE)
    assert remote.metadata.get('effect_origin') and _use(f, remote.display_name, FOE) == 2
    f.me.resources[QI] = 3
    _use(f, 'Remote Technique Origin')
    assert not _buttons(f, 'Shadow Bind', FOE)
