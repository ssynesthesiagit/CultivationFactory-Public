"""Effects use the whole shape, not just its targets."""
from combat import typed_executor, zones
from tests.foundation_fight import Fight, ME, FOE, ALLY


def test_ground_covers_the_union_of_lines_once():
    f = Fight([])
    f.foe.position = f.foe.position.model_copy(update={'x': 9})
    f.ally.position = f.ally.position.model_copy(update={'y': 11})
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, FOE), {'numbers': {}}, [f.ally, f.foe], None)
    typed_executor.run_effects(ctx, [{'type': 'extra_targets', 'from': ['self'], 'to': ['targets'], 'choose': False,
                                     'area': {'shape': 'line', 'width_ft': 10}, 'along': {'name': 'Trail', 'terrain': 'fire'}}])
    trail, = zones.owned(f.e, f.me, 'Trail')
    cells = {(p.x, p.y) for p in trail.affected_cells}
    assert {(6, 6), (3, 9)} <= cells and (6, 9) not in cells and len(cells) == len(trail.affected_cells)


def test_displacement_lands_inside_the_controllers_ground_only():
    f = Fight([])
    for who, x in [(f.me, 8), (f.foe, 14)]:
        a = next(a for a in f.e.action_catalog.values() if a.owner_id == who.entity_id)
        ctx = typed_executor.Context(f.e, who, a, f._intent(who.entity_id, FOE), {'numbers': {}}, [f.foe], f.foe)
        typed_executor.run_effects(ctx, [{'type': 'terrain_patch', 'name': 'Pool', 'terrain': 'water',
                                         'center': {'x': x, 'y': 6}, 'applies_to': 'target'}])
    f._give(FOE, {'type': 'teleport', 'applies_to': 'target', 'in_my_zone': 'Pool', 'distance_ft': 60})
    assert (f.foe.position.x, f.foe.position.y) == (8, 6)


def test_shared_heal_does_not_roll_again_or_count_first_twice():
    f = Fight([])
    f.me.current_hp = f.ally.current_hp = 10
    f._give(ALLY, {'type': 'healing', 'applies_to': 'target', 'dice': {'count': 2, 'sides': 6},
                   'share_half': {'who': 'ally', 'count': 'any', 'choose': False, 'range_ft': 15}})
    roll, = [v.payload['total'] for v in f.e.events if v.event_type == 'DAMAGE_ROLLED' and v.payload['reason'].startswith('HEALING:')]
    assert (f.ally.current_hp, f.me.current_hp) == (10 + roll, 10 + roll // 2)


def test_spent_bonus_defers_denial_to_the_following_turn():
    f = Fight([])
    f.e.state.current_actor_id = FOE
    f.foe.bonus_action_available = False
    f._give(FOE, {'type': 'condition', 'applies_to': 'target', 'condition': 'no_bonus_actions', 'expires_on': 'NEXT_BONUS_ACTION'})
    f.e._close_turn(FOE)
    blocked = lambda: any(c.condition_id.endswith('.no_bonus_actions') for c in f.foe.conditions.values())
    assert blocked()
    f.next_round()
    f.e._system_start_turn()
    f.e._close_turn(FOE)
    assert not blocked()


def test_guard_counts_only_the_givers_marks():
    from combat.typed_reactions import _qualified_ac
    f = Fight([])
    f._give(ALLY, {'type': 'state', 'name': 'guard', 'applies_to': 'target', 'duration': 'one_minute',
                   'rule': {'ac_against': {'marked': 'Intent', 'bonus': 1}}})
    assert _qualified_ac(f.e, f.foe, f.ally, {}, False)[0] == 0
    f._give(FOE, {'type': 'mark', 'mark': 'Intent', 'applies_to': 'target'})
    assert _qualified_ac(f.e, f.foe, f.ally, {}, False)[0] == 1


def test_touch_qualifies_but_does_not_supply_a_mark():
    f = Fight([])
    f._give(FOE, {'type': 'state', 'name': 'touched', 'applies_to': 'target', 'rule': {'touched': ['Growth']}})
    f._give(FOE, {'type': 'if_marked', 'mark': 'Growth', 'effects': [{'type': 'temp_hp', 'flat': 7, 'applies_to': 'target'}]})
    assert f.foe.temporary_hp == 7 and not typed_executor.bears_mark(f.foe, ME, 'Growth')


def test_course_joins_the_user_to_the_aim_through_wall_points():
    f = Fight([])
    start = f.me.position
    bend = start.model_copy(update={'x': start.x + 3})
    aim = bend.model_copy(update={'y': start.y + 3})
    f.e._apply_condition(f.me, zones.WALL_PLAN, 'test', ME, expires_on='UNTIL_REMOVED', data={'points': [[bend.x, bend.y]]})
    cells = zones.wall_cells_for(f.e, f.me, aim, 120, 10, course=True)
    assert cells[0] == start and bend in cells and aim in cells and len(cells) == 14


def test_swarm_walks_through_a_gap_but_cannot_finish_in_it():
    from tests import test_powers_puppets as p
    e, _, _, vessel = p._fight(p.P + 'control_grapple_swarms#paper_soldier_battalion', foe=(11, 6))
    e.grid.blocked.update((6, y) for y in range(20) if y != 6)
    e.typed_control_modes = {vessel.entity_id: 'LOCAL_AUTO'}
    p._turn_of(e, vessel.entity_id)
    vessel.summon['swarm'] = False
    assert not p._buttons(e, 'Move to 7,6')
    vessel.summon['swarm'] = True
    assert not p._buttons(e, 'Move to 6,6')
    p._use(e, 'Move to 7,6')
    assert vessel.position == p.Position(x=7, y=6)


def test_swarm_stands_in_part_of_a_large_foe_and_marks_it():
    from tests import test_powers_puppets as p
    e, _, foe, vessel = p._fight(p.P + 'control_grapple_swarms#paper_soldier_battalion', foe=(8, 6))
    e.actor_footprints[foe.entity_id] = e._footprint(vessel).model_copy(deep=True)
    p._turn_of(e, vessel.entity_id)
    p._use(e, f'Move to {foe.position.x - 1},{foe.position.y}')
    assert set(e._actor_cells(vessel)) & set(e._actor_cells(foe))
    p._turn_of(e, foe.entity_id)
    assert any((c.data or {}).get('mark') == 'Tension Mark' or 'tension' in c.condition_id.lower() for c in foe.conditions.values())
