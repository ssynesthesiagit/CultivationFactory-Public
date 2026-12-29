"""Shared engine words for Path bonuses and treasures (list n)."""
from combat import attack_reach, effect_endings, event_filters, speech, typed_executor, typed_reactions
from combat.canonical import canonical_bytes
from tests.foundation_fight import Fight, ME, FOE


def test_by_damage_margin_adds_bonus_formula():
    f = Fight(['synergy.qi.berserker', 'tianxia.talent.berserker.cultivation_sunder_exertion_ruin', 'TAL_BERSERKER_BATTER'], cl=10)
    act = next(a for a in f.e.action_catalog.values() if 'BATTER' in a.source_definition_id or 'Batter' in a.display_name)
    ctx = typed_executor.Context(f.e, f.me, act, f._intent(ME, FOE), act.parameters['typed'], [f.foe], f.foe, {})
    assert effect_endings.by_damage_margin(ctx, {'flat': 10, 'per_realm': 2, 'end_over': 10}, 12, 1) == 0
    assert effect_endings.by_damage_margin(ctx, {'flat': 10, 'per_realm': 2, 'end_over': 10, 'bonus': 'pb'}, 12, 1) == f.me.proficiency_bonus


def test_chosen_weapon_all_binds_multiple_held_weapons():
    kit = {'starting_kit': {'items': [
        {'item_id': 'tianxia.mortal.weapon.jian', 'name': 'Jian', 'quantity': 1},
        {'item_id': 'tianxia.mortal.weapon.bi_shou', 'name': 'Dagger', 'quantity': 1},
    ]}}
    f = Fight(['METAL_BASE_SHARPEN', 'synergy.qi.metal'], cl=10, kit=kit)
    f.me_uses('Sharpen')
    sh = typed_executor.active(f.e, f.me, 'sharpen')
    assert sh is not None and len(sh.data.get('weapons') or ()) == 2
    for wid in sh.data['weapons']:
        assert event_filters.fits(f.e, f.me, {'weapon_of': 'sharpen'}, {'actor': f.me, 'subject': f.foe, 'source_id': wid})
    assert not event_filters.fits(f.e, f.me, {'weapon_of': 'sharpen'}, {'actor': f.me, 'subject': f.foe, 'source_id': 'action:typed.unarmed'})


def test_aspect_paid_reach_and_magical_where():
    kit = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.fu', 'name': 'Axe', 'quantity': 1}]}}
    f = Fight(['synergy.qi.axes', 'tianxia.talent.axes.shield_wall_splitter_gate_splitting_blow_split#gate_splitting_blow'], cl=10, kit=kit)
    acts = [a for a in f.e.action_catalog.values() if 'gate_splitting_blow' in str((a.parameters.get('typed') or {}).get('source'))]
    qi_act = next(a for a in acts if any(r == 'resource:core.qi' for r, _ in a.costs))
    foc_act = next(a for a in acts if any(r == 'resource:core.martial_focus' for r, _ in a.costs))
    assert attack_reach.maximum(f.e, f.me, qi_act) == 20
    assert attack_reach.maximum(f.e, f.me, foc_act) == 5


def test_or_pays_replaces_focus_once_per_turn():
    f = Fight(['synergy.qi.shield', 'tianxia.talent.shield.core_shield_mastery#orbiting_shield_disc',
               'tianxia.talent.shield.foundation_deflections_rescue_arts#shield_flight_rescue'], cl=10)
    disc_ways = [a for a in f.e.action_catalog.values() if 'orbiting_shield_disc' in str((a.parameters.get('typed') or {}).get('source'))]
    assert any(any(r == 'resource:core.qi' for r, _ in a.costs) and a.parameters.get('blocked_by_turn_flag') == 'typed_once_turn:synergy.qi.shield' for a in disc_ways)
    sfr = next(r for r in f.e.typed_reaction_rows.get(ME, []) if 'shield_flight_rescue' in r['feature_id'])
    assert sfr['or_cost_once'] == ['synergy.qi.shield']
    canonical_bytes(sfr)  # what the fight store refuses would keep every fight with this fighter from starting


def test_innate_spirit_bypass_split_type_and_through_silence():
    fl = Fight(['synergy.spirit.lightning', 'TAL_LIGHTNING_LIGHTNING_LASH'], cl=10)
    fl.foe.creature_types = ('Ghost',)
    fl.e.typed_passive_rows.setdefault(FOE, []).append({'block': 'defense', 'kind': 'immunity', 'feature_id': 'creature.ghost.hide', 'damage_types': ['LIGHTNING', 'PSYCHIC']})
    d_ghost = typed_reactions._defenses(fl.e, fl.foe, 'LIGHTNING', None, ME, typed_profile={'aspect': 'tianxia.aspect.lightning', 'source': 'TAL_LIGHTNING_LIGHTNING_LASH', 'effects': []})
    assert not d_ghost['immune'] and not d_ghost['resist']
    fl.e._add_modifier(fl.foe, 'ward', 'damage_resistance', 'SET', 'LIGHTNING', 'ALWAYS', expires_on='UNTIL_REMOVED')
    d_buff = typed_reactions._defenses(fl.e, fl.foe, 'LIGHTNING', None, ME, typed_profile={'aspect': 'tianxia.aspect.lightning', 'source': 'TAL_LIGHTNING_LIGHTNING_LASH', 'effects': []})
    assert d_buff['resist']
    fl_act = next(a for a in fl.e.action_catalog.values() if 'TAL_LIGHTNING_LIGHTNING_LASH' in str((a.parameters.get('typed') or {}).get('source')))
    ctx = typed_executor.Context(fl.e, fl.me, fl_act, fl._intent(ME, FOE), fl_act.parameters['typed'], [fl.foe], fl.foe, {})
    before = len(fl.e.events)
    typed_executor._deal(ctx, fl.foe, 14, 'LIGHTNING')
    assert [ev.payload["hp_damage"] for ev in fl.e.events[before:] if ev.event_type == "DAMAGE_COMMITTED"] == [10]  # 7 Psychic + 3 Lightning in one hit

    fm = Fight(['synergy.spirit.music', 'MUSIC_BASE_RESONANT_NOTE'], cl=10)
    note_act = next(a for a in fm.e.action_catalog.values() if (a.parameters.get('typed') or {}).get('source') == 'MUSIC_BASE_RESONANT_NOTE')
    fm.e._apply_condition(fm.me, 'condition:typed.silenced', 'test', FOE, expires_on='UNTIL_REMOVED', data={})
    fm.e._apply_condition(fm.foe, 'condition:typed.deafened', 'test', ME, expires_on='UNTIL_REMOVED', data={'rule': {'cant_hear': True}})
    assert speech.voiceless(fm.e, fm.me, None, note_act) is None
    assert speech.can_hear_from(fm.e, fm.me, fm.foe, note_act.source_definition_id)


def test_action_list_answers_either_maneuver_once_per_round():
    from combat.roll_modifiers import roll_modifiers
    from tests.foundation_fight import picking

    f = Fight(['synergy.spirit.brute'])
    with picking('Athletics'):
        for action in ('shove_prone', 'grapple'):
            typed_reactions.on_action_completed(f.e, f.foe, 'ACTION', 'action:core.' + action)
    assert [row['amount'] for row in roll_modifiers(f.e, f.me, 'check', check='Athletics')] == [2]


def test_enchantment_improvement_changes_only_the_chosen_push():
    from tests.foundation_fight import picking, ready, script, use

    weapon = {'chassis': {'item_id': 'test.blade', 'name': 'Blade', 'damage': '1d10 Slashing', 'properties': ''},
              'enchantments': [{'name': name, 'enchantment_id': 'tianxia.treasure.enchantment.' + name}
                               for name in ('dao_vessel_foundation', 'gale_edge_inscription')]}
    with picking(': Movement'):
        f = Fight([], kit={'starting_kit': {'items': [], 'resolved_treasure_weapon': weapon}})
    start = f.foe.position
    ready(f.e)
    script(f.e, [19, 4, 1, 3, 1, 1])
    use(f.e, 'Blade attack', FOE)
    assert f.e.grid.distance_ft(start, f.foe.position) == 15


def test_cups_divide_even_unreducible_damage_only_once():
    from tests.test_low_words import _ritual
    f = _ritual('432.sworn_siblings_cups')
    f.my_turn_ends()
    for target in (f.me, f.ally):
        before = len(f.e.events)
        f.e._commit_damage(target, 12, 'FIRE', 'test', FOE, None, reaction_depth=0, source_flags=('unreducible',))
        assert [e.payload['hp_damage'] for e in f.e.events[before:] if e.event_type == 'DAMAGE_COMMITTED'] == [6, 6]
        f.next_round()
