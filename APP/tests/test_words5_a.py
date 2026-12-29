"""The lender pays and responds; the borrower supplies the action."""
from tests.foundation_fight import ALLY, Fight, use


def test_lender_answers_its_payment_once():
    path = 'tianxia.subpath.qi.bloodline_cultivator.feature.'
    f = Fight([path + name for name in ('true_ancestor_manifestation', 'the_ancestor_has_many_heirs',
                                       'bloodline_art', 'ancestral_bloodline_awakening')], cl=33)
    pool = 'resource:named.ancestral_resonance'
    f.me.resource_maximums[pool] = f.me.resources[pool] = 4
    f.me.resources['resource:core.qi'] = 8
    f.me_uses('True Ancestor Manifestation')
    f.e.state.current_actor_id = ALLY
    use(f.e, 'Bloodline Art: Dragon-Breath Scripture: cone (2 Ancestral Resonance) at 4,6', actor_id=ALLY)
    assert not f.ally.action_available and f.me.resources[pool] == 2 and f.me.temporary_hp > 0
    f.ally.action_available = True
    assert not any(c.display_name.startswith('Bloodline Art') for c in f.e.legal_candidates() if c.actor_id == ALLY)


def test_partial_spend_updates_the_store_and_the_benefit():
    from tests.foundation_fight import ME, picking
    from combat.typed_executor import active
    f = Fight([])
    f._give(ME, {'type': 'state', 'name': 'supply', 'holds': 9, 'duration': 'one_minute', 'applies_to': 'self'})
    spend = {'type': 'spend_pool_scaled', 'resource_id': 'held_in_supply', 'maximum': 10,
             'effects': [{'type': 'temp_hp', 'applies_to': 'target', 'formula': 'pool_spent'}]}
    with picking('Spend 2 more'):
        f._give(ALLY, spend)
    assert f.ally.temporary_hp == 2 and active(f.e, f.me, 'supply').data['holds'] == 7
    f._give(ALLY, spend)
    assert f.ally.temporary_hp == 7 and not active(f.e, f.me, 'supply')


def test_one_scene_price_across_recipients_and_turns():
    f = Fight([], qi=4)
    offer = {'type': 'paid_option', 'limit': 'once_per_scene', 'talent': 'batch',
             'ways': [[{'resource_id': 'resource:core.qi', 'amount': 2}]]}
    f._give(ALLY, offer)
    f.next_round()
    f._give(f.me.entity_id, offer)
    assert f.pool('qi') == 2


def test_follow_up_choice_declares_its_grant_once():
    from combat.turn_uses import declarations
    state = {'type': 'state', 'name': 'swift', 'free_use': [{'techniques': True, 'economy': 'bonus_action'}]}
    menu = {'type': 'choose_effects', 'options': [{'effects': [state]}]}
    buttons = [{'effects': [menu]}, {'effects': [menu]}]
    grants = declarations({'owned_ids': ['gift'], 'actions': [], 'mechanics': {'gift': {'while_active': buttons}}})
    assert [g['state'] for g in grants] == ['swift']


def test_healing_only_counts_actual_restoration():
    f = Fight([])
    f.me.current_hp -= 10
    f._give(ALLY, {'type': 'state', 'name': 'wound', 'duration': 'until_removed', 'applies_to': 'target',
                   'maximum_hp': {'lose': True, 'formula': 4}})
    restore = {'type': 'restore_maximum', 'end_loss': 'wound', 'applies_to': 'target', 'effects': []}
    f._give(ALLY, restore)
    f._give(ALLY, restore)
    assert f.me.current_hp == f.me.maximum_hp - 6


def test_only_the_first_bearers_condition_moves_and_keeps_its_source():
    from tests.foundation_fight import ME, FOE
    f = Fight([])
    for target in (f.me, f.foe):
        f.e._apply_condition(target, 'condition:typed.burden', 'original', ME, expires_on='START_OF_SLOT_AT:5:0')
    f.ally.team_id = f.foe.team_id
    f._give(FOE, {'type': 'extra_targets', 'who': 'hostile', 'within_ft_of_first': 30, 'count': 1,
                  'effects': [{'type': 'move_condition', 'condition': 'burden', 'from': 'first'}]})
    assert [c.source_definition_id for t in (f.me, f.ally) for c in t.conditions.values()
            if c.condition_id.endswith('.burden') and c.expires_on == 'START_OF_SLOT_AT:5:0'] == ['original'] * 2
    assert not any(c.condition_id.endswith('.burden') for c in f.foe.conditions.values())


def test_weapon_requirement_also_reaches_passive_hits():
    from combat.factory_compiler import upgraded
    shot = {'activation': {}, 'effects': [{'type': 'on_event', 'weapon': True, 'by': 'self', 'effects': []}]}
    version = {'upgrades': [{'of': ['shot'], 'needs': 'wielding bow+not dan_gong'}]}
    built = upgraded(['v', 'shot'], {'v': version, 'shot': shot}, 5)
    assert built['shot']['effects'][0]['with'] == ['bow+not dan_gong']


def test_sword_shift_needs_an_uncommanded_sword():
    version = 'version.sword.ten_thousand_sword_controller'
    f = Fight([version, 'tianxia.talent.sword.flying_sword_technique_flying_sword_bonus_action_30_ft_conc_1_min_2_cp'], cl=16, qi=10)
    f.me_uses('Flying Sword Technique')
    assert any('Sword Controller' in c.display_name for c in f.e.legal_candidates())
    f.me_uses('Command Flying Sword')
    assert not any('Sword Controller' in c.display_name for c in f.e.legal_candidates())


def test_charge_stops_in_reach_and_crosses_only_on_a_win():
    from tests.h1_support import FOE, ready, script

    for rolls, end in (([18, 1], 6), ([1, 18], 8)):
        f = Fight(['version.brute.living_battering_ram', 'BRUTE_BASE_OVERRUN', 'BRUTE_BASE_BRUTAL_SHOVE'], cl=16)
        ready(f.e)
        f.foe.position = f.foe.position.model_copy(update={'x': 7})
        script(f.e, rolls + [4] * 10)
        use(f.e, 'Living Battering Ram', FOE)
        assert (f.me.position.x, f.me.position.y) == (end, 6)


def test_emerging_starts_a_new_possession_past_the_expiry_checkpoint():
    from tests.foundation_fight import ME, FOE
    from tests.test_powers_path_qi import _turn
    path = 'tianxia.subpath.qi.venomous_poison_cultivator.feature.'
    f = Fight([path + name for name in ('a_kingdom_under_the_skin', 'venomous_incarnation',
                                        'plague_of_one_hundred_meridians')], cl=33, qi=5)
    f.ally.team_id = f.foe.team_id
    f._give(ME, dict(type='state', name='venomous_incarnation', applies_to='target', duration='one_minute'))
    for host in (f.foe, f.ally):
        host.saving_throws = {'CON': -40}
        for mark in ['Venom Stage'] * 3 + ['Furnace Venom Stage']:
            f._give(host.entity_id, dict(type='mark', mark=mark, applies_to='target', stacking='PB', duration={'kind': 'one_minute'}))
    f.me_uses('Venom Possession', FOE)
    f.e.end_turn()
    _turn(f, f.pool('qi'))
    assert f.pool('qi') == 1 and [z.center for z in f.e.state.zones.values() if z.active] == [f.ally.position]
    assert [a for a in (f.foe, f.ally) if any(c.condition_id.endswith('venom_host') for c in a.conditions.values())] == [f.ally]


def test_forcing_the_spirit_closes_expressions_for_the_scene():
    f = Fight(['version.spirit_companions.parasite_host_scripture'])
    pool = 'resource:named.bond_strain'
    f.e._gain_resource(f.me, pool, 3, 'test')
    f.e._spend_resource(f.me, pool, 1, 'test')
    assert any(c.condition_id == 'condition:typed.state.spirit_refusal' for c in f.me.conditions.values())
