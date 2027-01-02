"""Gifts and talents of Cultivation Levels 21 to 40: an amount or a die that is kept and used later."""
from combat import typed_reactions
from combat.attack_reach import _is_melee
from tests import foundation_fight
from tests.foundation_fight import ALLY, FOE, Fight
from tests.h1_support import mechanics


def _aspect(name, *more):
    return [key for key, row in mechanics().items() if row.get("aspect_id") == "tianxia.aspect." + name and row["kind"] == "base_ability"] + list(more)


def _held(fighter, state):
    return next((held.data for held in fighter.conditions.values() if held.condition_id == "condition:typed.state." + state), None)


def test_the_kept_fate_die_goes_to_the_other_side_once():
    fight = Fight(_aspect("fate", "tianxia.talent.fate.the_other_face_of_the_coin"), cl=21, qi=20, resonance=20)
    foundation_fight.script(fight.e, [10, 4])
    total = fight.e._roll_save(fight.ally, "WIS", 14, "test:save").total  # Twist of Fate for the ally, the die is kept
    raised = _held(fight.me, "fate_die_added")["holds"]
    assert total >= 14 and raised == 4
    assert typed_reactions.on_d20_pending(fight.e, fight.foe, "attack", opponent=fight.me)["bonus"] == -raised
    assert _held(fight.me, "fate_die_added") is None


def test_healing_beyond_the_maximum_waits_in_the_seal_and_takes_the_next_blow():
    fight = Fight(_aspect("life", "tianxia.talent.life.the_pulse_under_the_scar"), cl=21, qi=20, resonance=20)
    fight.me_uses("Read the Pulse", target=ALLY)
    fight.me_uses("Mend the Pulse", target=ALLY)
    kept = _held(fight.ally, "pulse_under_the_scar")["absorbs"]
    full = fight.ally.current_hp
    fight.foe_hits(kept + 5, "SLASHING", who=ALLY)
    assert kept > 0 and fight.ally.current_hp == full - 5


def test_a_blow_stopped_to_the_last_point_leaves_the_bell_silent():
    fight = Fight(["tianxia.path.body_refining.feature.stamina_guard", "tianxia.subpath.body.iron_shirt.feature.bell_strike",
                   "tianxia.subpath.body.iron_shirt.feature.the_bell_still_rings"], cl=23, primary="Stamina", stamina=20)
    fist = next(key for key, action in fight.e.action_catalog.items() if action.owner_id == FOE and action.attack_count and _is_melee(action))
    fight.foe_hits(17, "SLASHING", source=fist)  # three dice of the Guard take exactly 17
    assert fight.me.current_hp == fight.me.maximum_hp and not fight.me.conditions
    fight.foe_hits(17, "SLASHING", source=fist)
    assert _held(fight.me, "bell_ringing")["holds"] == 7


def test_lifted_glass_panels_break_independently_and_a_mark_rebuilds_one():
    from combat import effect_cover, zones
    fight = Fight(_aspect('glass', 'tianxia.talent.glass.a_thousand_pieces_still_fit'), cl=31, qi=20, resonance=20)
    fight._give(FOE, {'type': 'mark', 'mark': 'Faultline Mark', 'applies_to': 'target', 'duration': {'kind': 'until_removed'}})
    fight._give(ALLY, {'type': 'zone', 'zone_spec': dict(name='Shattered Glass Terrain', shape='cube', size_ft=15,
                                                       center='target', duration={'kind': 'one_minute'})})
    fight.me_uses('A Thousand Pieces Still Fit at 3,8')
    panels = [z for z in zones.typed_zones(fight.e) if z.trigger_profile['name'] == 'Glass Surface']
    assert len(panels) == 8
    fight.e.state.current_actor_id = FOE
    first = panels[0]
    for amount in (20, 500):
        effect_cover.damage_section(fight.e, first, first.center, amount, 'test', 'FORCE')
    assert first.active and effect_cover.hit_points_left(first, first.center) == 155
    effect_cover.damage_section(fight.e, first, first.center, 500, 'test', 'FORCE')
    assert not first.active and all(panel.active for panel in panels[1:])


def test_breaking_a_stone_panel_raises_a_guard_at_the_breach():
    from combat import effect_cover, zones, summons, action_geometry
    prefix = 'tianxia.subpath.qi.mountain_core_cultivator.feature.'
    fight = Fight([prefix + 'mountain_s_aegis', prefix + 'the_wall_stands_up'], cl=23, qi=20)
    fight.me_uses('Mountain’s Aegis at 3,8')
    wall, = zones.owned(fight.e, fight.me, 'Stone Wall')
    fight.e.state.current_actor_id = FOE
    effect_cover.damage_section(fight.e, wall, wall.center, 500, 'test', 'FORCE')
    guardian, = summons.owned_by(fight.e, fight.me.entity_id, 'stone_guardian')
    assert guardian.position == wall.center and len(wall.affected_cells) == 4
    assert any(_held(who, 'stone_guard') for who in (guardian, fight.ally))
    strike = next(a for a in fight.e.action_catalog.values() if a.owner_id == guardian.entity_id and a.display_name == 'Stone Strike')
    assert action_geometry.origins(fight.e, guardian, strike)


def test_paired_posts_strike_from_the_line_and_push_toward_its_partner():
    from combat import movement_steps, zones
    from tests.foundation_fight import ME, picking
    prefix = 'tianxia.subpath.body.vermilion_gate_guardian_body.feature.'
    kit = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.dao', 'name': 'Dao', 'quantity': 1}]}}
    f = Fight([prefix + key for key in ('guardian_at_the_gate', 'twin_guardian_posts', 'the_posts_are_paired')],
              kit=kit, cl=23, primary='Stamina', stamina=20)
    e = f.e
    posts = zones.owned(e, f.me, 'Guarded Threshold')
    for post in posts[:-2]:
        zones.remove(e, post, 'expired')
    other, crossed = posts[-2:]
    f.me.position = f.me.position.model_copy(update={'x': 1})
    f.foe.position = crossed.center
    f.foe.armor_class = 1
    e.state.current_actor_id = FOE
    e._active_intent = f._intent(FOE, ME)
    before = f.foe.current_hp
    with picking('Push 10 feet'):
        movement_steps.answer_at_step(e, f.foe, crossed.center.model_copy(update={'y': crossed.center.y + 1}),
                                      crossed.center, e._active_intent)
    assert f.foe.current_hp < before
    assert e.grid.distance_ft(f.foe.position, other.center) < e.grid.distance_ft(crossed.center, other.center)


def test_return_retraces_the_route_without_earning_momentum():
    from tests.foundation_fight import picking, script
    prefix = 'tianxia.subpath.qi.saber_wind_cultivator.feature.'
    kit = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.dao', 'name': 'Dao', 'quantity': 1}]}}
    f = Fight([prefix + key for key in ('saber_conduction', 'hundred_step_saber_procession', 'turn_at_the_hundredth_step')],
              kit=kit, cl=33, qi=20, gale_momentum=1)
    start = f.me.position
    f.foe.position = start.model_copy(update={'x': 8})
    script(f.e, [1, 16, 3])
    with picking('Move to 7,5', 'Move to 10,6'):
        f.me_uses('Hundred-Step Saber Procession', FOE)
    events = [v for v in f.e.events if v.actor_id == f.me.entity_id]
    rolls = [i for i, v in enumerate(events) if v.event_type == 'ATTACK_ROLLED']
    assert len(rolls) == 2 and f.me.position == start and f.pool('gale_momentum') == 0
    assert any(v.event_type == 'MOVEMENT_COMMITTED' for v in events[rolls[0]:rolls[1]])
    assert not any(v.event_type == 'RESOURCE_GAINED' and v.payload['resource_id'].endswith('gale_momentum') for v in events)


def test_quiver_waits_for_the_follow_up_and_spends_one_shot_per_hit():
    from combat.mark_limits import count
    from tests.foundation_fight import ME, ready, script, use
    kit = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.duan_gong', 'name': 'Duan Gong', 'quantity': 1},
                                      {'item_id': 'tianxia.mortal.gear.arrows_20', 'name': 'Arrows (20)', 'quantity': 1}]}}
    f = Fight(['BARRAGE_BASE_BARRAGE', 'tianxia.talent.barrage.a_quiver_of_near_misses'], kit=kit, cl=21, qi=20)
    f.foe.position = f.me.position.model_copy(update={'x': 9})
    f.e.state.current_actor_id = ME
    ready(f.e)
    for button, shots, qi in [(' attack', 0, 20), (': Barrage', 2, 16)]:
        script(f.e, [1] * 10)
        use(f.e, 'Duan Gong (Shortbow)' + button, FOE)
        assert (count(f.e, f.me, f.ally, 'Circling Shot'), f.pool('qi')) == (shots, qi)
    f.foe_hits(20, who=ALLY)
    assert f.ally.current_hp > f.ally.maximum_hp - 20 and count(f.e, f.me, f.ally, 'Circling Shot') == 1


def test_a_missed_paid_delivery_stays_in_its_saber_until_the_other_hits():
    from combat import carry, effect_kinds, typed_executor, weapon_delivery
    from tests.foundation_fight import ME, picking, script
    prefix = 'tianxia.subpath.qi.twin_tide_paired_saber_cultivator.feature.'
    item = {'item_id': 'tianxia.mortal.weapon.dao', 'name': 'Dao', 'quantity': 1}
    ids = [prefix + k for k in ('two_seas_become_one', 'rising_tide_falling_tide', 'endless_shoreline', 'the_wave_comes_back')]
    f = Fight([*ids, 'tianxia.talent.water.living_current_water_pressure#water_whip'],
              kit={'starting_kit': {'items': [item, item.copy()]}}, cl=33, qi=20, tide_flow=4)
    e = f.e
    for key in weapon_delivery.available_weapons(e, f.me, ['dao']):
        carry.set_weapon_readiness(e, f.me, key, True, source='system:starting_equipment', source_actor_id=ME)
    action = next(a for a in e.action_catalog.values() if a.owner_id == ME and a.display_name == 'Tidal Procession')
    typed = action.parameters['typed']
    strikes = [r['effects'][0] for r in typed['effects'] if r['type'] == 'extra_targets']
    e.state.current_actor_id = ME
    e._active_intent = f._intent(ME, FOE)
    ctx = typed_executor.Context(e, f.me, action, e._active_intent, typed, [f.foe], f.foe, {})
    f._give(ME, dict(type='state', name='four_wave_2', applies_to='self', duration='until_end_of_turn'))
    f.foe.armor_class = 1
    with picking('Water Whip'):
        script(e, [15, 3, 3, 3, 3, 3, 3, 3])
        typed_executor.run_effects(ctx, strikes[:1])
    before = f.pool('tide_flow')
    f.foe.position = f.me.position.model_copy(update={'x': f.me.position.x + 1})
    f.foe.armor_class = 60
    script(e, [1, 1])
    typed_executor.run_effects(ctx, strikes[1:2])
    held, = effect_kinds.held_deliveries(f.me)
    assert f.pool('tide_flow') == before - 2 and held.data['weapon'].endswith('copy2')
    f.me.turn_flags.pop('delivered')
    counter = next(r['effects'][0]['options'][0]['effects'] for r in e.typed_passive_rows[ME] if 'held_by_other' in str(r))
    f.foe.armor_class = 1
    script(e, [15, 15, 3, 3, 3, 3])
    typed_executor.run_effects(ctx.on_hit_context(f.foe, damage_cache={}), counter)
    assert not effect_kinds.held_deliveries(f.me) and f.pool('qi') == 19
    assert sum(v.event_type == 'DAMAGE_COMMITTED' and v.source_definition_id == held.data['delivery'] for v in e.events) == 2


def test_the_first_anchor_is_enough_to_lay_the_road_and_travel_it():
    from combat import zones
    prefix = "tianxia.subpath.qi.dragon_vein_geomancer.feature."
    abilities = ("read_the_dragon_vein", "ley_line_circuit", "dragon_vein_network", "dragon_road_passage", "lay_the_road_as_you_go")
    f = Fight([prefix + k for k in abilities], cl=23, qi=15)
    f.me_uses("Dragon-Vein Network")
    f.next_round()
    assert not any("Lay the Road" in c.display_name for c in f.e.legal_candidates())
    f.me_uses("Read the Dragon Vein: Earth Circuit at 3,5")
    foundation_fight.use(f.e, "Read the Dragon Vein: Earth Circuit: Lay the Road at 9,5")
    assert f.me.bonus_action_available and not f.me.action_available
    assert not any("Lay the Road" in c.display_name for c in f.e.legal_candidates())
    foundation_fight.use(f.e, "Dragon-Road Passage: Alone to 9,6")
    assert (f.me.position.x, f.me.position.y, f.pool("qi")) == (9, 6, 6)
    f.next_round()
    assert {(z.center.x, z.center.y) for z in zones.owned(f.e, f.me, "read the dragon vein")} == {(3, 5), (9, 5)}


def test_a_burst_ends_the_fray_it_feeds_on():
    f = Fight(_aspect("imbuement", "tianxia.talent.imbuement.a_vessel_can_hold_only_so_much"), cl=33, qi=20)
    foundation_fight.script(f.e, [1] * 60)
    def frayed():
        return any("frayed" in c.condition_id for c in f.foe.conditions.values())

    f.me_uses("Fray Mandate", FOE)
    assert frayed() and not f.me.concentration  # in a fight it holds by itself
    from combat.event_filters import needs_met
    burst = next(a for a in f.e.action_catalog.values() if a.display_name == "A Vessel Can Hold Only So Much")
    f.e.state.current_actor_id = FOE
    assert needs_met(f.e, f.me, None, burst) is False
    before = f.foe.current_hp
    f.me_uses(burst.display_name, FOE)
    assert before - f.foe.current_hp == 30 and not frayed()


def test_a_lost_concentration_entry_gives_the_ally_a_free_cast(monkeypatch):
    from combat import needle, save_context
    from tests.foundation_fight import ME
    name = "tianxia.tradition.spirit.echo_scribe.feature.chronicle_of_the_living_soul"
    rain = "tianxia.subpath.qi.raincaller_cultivator.feature.monsoon_sovereign"
    f = Fight([name], allies=["IMBUEMENT_BASE_PLACE_MANDATE", rain], cl=33, primary="Resonance", resonance=25)
    with foundation_fight.picking("Keep it within you"):
        f.me_uses("Chronicle of the Living Soul")
    f.e.state.current_actor_id = ALLY
    f.ally.action_available = True
    foundation_fight.use(f.e, "Place Mandate", ME, actor_id=ALLY)
    first = f.ally.concentration.source_definition_id
    f.e._end_concentration(f.ally, "DAMAGE")
    f.ally.action_available = True
    f.ally.resources["resource:core.qi"] = f.ally.resource_maximums["resource:core.qi"] = 8
    foundation_fight.use(f.e, "Monsoon Sovereign at 5,5", actor_id=ALLY)
    original = f.ally.concentration
    f.e._end_concentration(f.ally, "DAMAGE")
    costs = f.e.action_catalog[original.source_definition_id].costs
    assert len(costs) == 2 and all(f.ally.resources[key] == 0 for key, _ in costs)
    with foundation_fight.picking("Monsoon Sovereign"):
        monkeypatch.setattr(save_context, "ask", needle.ask)
        f.me_uses("Rewrite the Margin: cast again: Keep it within you", ALLY)
    assert f.ally.concentration.source_definition_id == original.source_definition_id
    assert all(f.ally.resources[key] == 0 for key, _ in costs)
    assert f.pool("resonance") == 10 and not f.ally.action_available
    assert [c.data["entry"] for c in f.ally.conditions.values() if "lost_concentration" in c.condition_id] == [first]


def test_a_rejected_mandate_imbues_an_ally_instead_of_the_caster():
    from combat.typed_executor import bears_mark
    f = Fight(_aspect("imbuement", "tianxia.talent.imbuement.the_reverse_inscription"), cl=23, qi=20)
    foundation_fight.script(f.e, [20] * 20)
    f.me_uses("Fray Mandate", FOE)
    assert bears_mark(f.ally, foundation_fight.ME, "Imbued") and not bears_mark(f.me, foundation_fight.ME, "Imbued")
