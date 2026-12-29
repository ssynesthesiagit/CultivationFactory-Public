"""A granted route can carry creatures it actually crossed."""
from tests.foundation_fight import Fight, ME


def test_route_drops_a_passenger_after_pickup_before_landing(monkeypatch):
    f = Fight(['TAL_SPACE_FOLD_STEP'])
    f.ally.position = f.me.position.model_copy(update={'x': 4})
    f.foe.position = f.me.position.model_copy(update={'x': 10})
    monkeypatch.setattr('combat.needle.ask', lambda *args, **kw: next(([x] for x in args[5] if x.startswith('cell:7,6')), kw['preferred']))
    f._give(ME, {'type': 'creature_passage', 'applies_to': 'self', 'duration': 'one_minute'})
    f._give(ME, {'type': 'rider_step', 'mode': 'fly', 'distance_ft': 35, 'applies_to': 'self',
                 'along_path': {'ally': [{'type': 'set_down', 'on_route': True}]}})
    assert (f.me.position.x, f.ally.position.x) == (7, 6), (f.me.position, f.ally.position)


def test_second_leg_spends_only_the_unspent_grant(monkeypatch):
    f = Fight(['TAL_SPACE_FOLD_STEP'])
    offered = []
    def choose(*args, **kw):
        offered.append(kw['prompt'])
        return [next(key for key in args[5] if key.startswith('cell:2,6'))] if len(offered) == 1 else []
    monkeypatch.setattr('combat.needle.ask', choose)
    f._give(ME, {'type': 'split_step', 'distance_ft': 15, 'applies_to': 'self',
                 'between': [{'type': 'temp_hp', 'flat': 4, 'applies_to': 'self'}]})
    assert f.me.temporary_hp == 4 and 'up to 10 feet' in offered[1]


def test_returned_choices_leave_unrelated_benefits():
    from combat.typed_executor import Context, run_effects
    f = Fight(['TAL_SPACE_FOLD_STEP'])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = Context(f.e, f.me, action, f._intent(ME, ME), {'giver': ME, 'source': action.source_definition_id, 'numbers': {'pb': 4}}, [f.me], f.me)
    bonus = {'type': 'speed', 'applies_to': 'self', 'duration': 'until_removed', 'flat': 5}
    run_effects(ctx, [{**bonus, 'type': 'ac_bonus', 'flat': 1}])
    before = set(f.me.modifiers)
    run_effects(ctx, [{'type': 'hold_choices', 'group': 'choices', 'name': 'Choices', 'count': 1,
                       'options': [{'label': 'Speed', 'effects': [{**bonus, 'flat': 10}]}]}])
    assert set(f.me.modifiers) - before
    run_effects(ctx, [{'type': 'return_choices', 'group': 'choices', 'effects': []}])
    assert set(f.me.modifiers) == before


def test_set_aside_marks_count_only_when_the_button_releases_them():
    from types import SimpleNamespace
    from combat.mark_limits import add, needs_enough
    f = Fight(['TAL_SPACE_FOLD_STEP'])
    add(f.e, f.me, f.foe, 'Reserved', 3, 'test:reserve')
    effects = [{'type': 'spend_mark', 'mark': 'Debt', 'count': 3, 'applies_to': 'target'}]
    action = SimpleNamespace(parameters={'typed': {'effects': effects}})
    aim = SimpleNamespace(target_ids=(f.foe.entity_id,))
    assert needs_enough(f.e, f.me, aim, action) is False
    effects.insert(0, {'type': 'move_marks', 'mark': 'Reserved', 'into': 'Debt'})
    assert needs_enough(f.e, f.me, aim, action) is None


def test_one_save_per_recipient_and_event():
    f = Fight(['TAL_SPACE_FOLD_STEP'])
    save = {'type': 'save', 'ability': 'con', 'shared_event': 'pair', 'applies_to': 'target', 'on_fail': []}
    for _ in range(2):
        f.e._event_told = {}
        before = len(f.e.events)
        for _ in range(2):
            f._give(f.foe.entity_id, save)
        assert sum(e.event_type == 'SAVE_ROLLED' for e in f.e.events[before:]) == 1


def test_companion_routes_follow_only_the_leaders_edges():
    from combat.motion import parallel_routes
    f = Fight(['TAL_SPACE_FOLD_STEP'])
    start = f.me.position
    path = [start, start.model_copy(update={'x': start.x + 1})]
    f.ally.position = start.model_copy(update={'y': start.y + 2})
    routes = parallel_routes(f.e, f.ally, 30, start, path)
    assert set(routes) == {f.ally.position.model_copy(update={'x': start.x + 1})}


def test_kept_units_with_equal_names_belong_to_separate_victims():
    from combat import kept_kinds
    from combat.event_filters import _in_state
    f = Fight(['TAL_SPACE_FOLD_STEP'])
    pool = 'resource:named.receipt'
    kept_kinds.store(f.e, f.me, pool, ['FEAR', 'FEAR'], 'test', owners=[f.ally.entity_id, f.foe.entity_id])
    f._give(f.foe.entity_id, dict(type='use_kept', resource_id=pool, original=True, count=1))
    assert _in_state(f.e, f.me, f.ally, 'original of receipt')
    assert not _in_state(f.e, f.me, f.foe, 'original of receipt')


def test_ring_excludes_the_edge_and_corners():
    from types import SimpleNamespace
    from combat.gate2_runtime_models import Position
    from combat.joined_areas import inside_ring
    ring = [SimpleNamespace(zone_id=str(i), center=Position(x=x, y=y))
            for i, (x, y) in enumerate([(2, 2), (6, 2), (6, 6), (2, 6)])]
    assert inside_ring(ring, Position(x=3, y=4))
    assert not inside_ring(ring, Position(x=2, y=4))
    assert not inside_ring(ring, ring[0].center)


def test_overdrive_lends_attunement_but_not_possession():
    from tests.foundation_fight import picking
    from tests.h1_support import ready
    from combat.effect_endings import turn_started
    from combat.item_uses import suppressed

    fan = 'Wind-Reading Travel Fan'
    items = [{'name': name, 'treasure_id': 'tianxia.treasure.wondrous.' + key, 'attunement_slots': slots}
             for name, key, slots in [('Clear-Mind Bronze Bell', '027.clear_mind_bronze_bell', 4), (fan, '014.wind_reading_travel_fan', 2)]]
    features = ['tianxia.subpath.qi.artifact_cultivator.feature.' + name for name in ('treasure_resonance', 'hidden_treasury', 'treasury_emperor')]
    f = Fight(features, cl=18, qi=30, kit={'starting_kit': {'items': [], 'resolved_treasure_purchases': {'wondrous': items}}})

    def available():
        ready(f.e)
        return any(c.display_name.startswith(fan) for c in f.e.legal_candidates())

    assert not available()
    with picking(fan):
        f.me_uses('Store Item')
    f.me_uses('Treasury Emperor')
    assert not suppressed(f.e, ME, 'wondrous.1', 'refinement') and not available()
    f.me_uses('Retrieve Item')
    assert available()
    def accelerated():
        return any(c.display_name.startswith(fan + ' (bonus action)') for c in f.e.legal_candidates())

    assert accelerated()
    f.me_uses(fan + ' at 4,6')
    assert not accelerated()
    assert f.me.resources['resource:item.wind_reading_travel_fan'] == 2
    f.e.state.round_number += 10
    turn_started(f.e, f.me)
    assert not available() and suppressed(f.e, ME, 'wondrous.1', 'refinement')


def test_paired_resonance_needs_two_mark_families_and_never_grants_a_spendable_second_mark():
    from combat import typed_executor as ex
    from tests.foundation_fight import FOE, script

    known = ['tianxia.talent.qiweaving.paired_resonance_harmonic', 'TAL_SHADOW_SECOND_SILHOUETTE']
    for paired in (False, True):
        f = Fight(known + (['TAL_FORCE_IMPACT'] if paired else []), cl=20, qi=20)
        script(f.e, [20] * 15)
        f.me_uses('Second Silhouette: Unwilling Creature', FOE)
        assert ex.bears_mark(f.foe, ME, 'Shadow Mark')
        assert not ex.bears_mark(f.foe, ME, 'Pressure Anchor')
        assert ex._bore_mark(None, f.foe, ME, 'Pressure Anchor') == paired
