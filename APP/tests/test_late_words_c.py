"""Shared choices and their limits in the later gifts."""
from combat import factory_compiler


def test_instead_keeps_the_trigger_and_the_declined_effect():
    usual = {"type": "speed", "flat": -10}
    swap = {"name": "Trade", "match": {"type": "speed"}, "option": {"label": "Double", "effects": []}, "set": {"flat": -20}}
    rows = {"base": {"effects": [{"type": "on_event", "limit": "once_per_round", "effects": [usual]}]},
            "gift": {"upgrades": [{"of": ["base"], "instead": swap}]}}
    trigger, = factory_compiler.upgraded(list(rows), rows, 33)["base"]["effects"]
    choice, = trigger["effects"]
    assert trigger["limit"] == "once_per_round" and choice["allow_decline"]
    assert choice["otherwise"] == [usual] and choice["options"][0]["effects"] == [{"type": "speed", "flat": -20}]


def test_same_pick_only_at_the_same_destination():
    from types import SimpleNamespace
    from unittest.mock import patch
    from combat.effect_choose_from import picked_options
    from tests.foundation_fight import Fight, picking

    f = Fight(["TAL_AXES_HEWING_STRIKE"])
    areas = [SimpleNamespace(zone_id=str(i), center=a.position) for i, a in enumerate((f.me, f.foe))]
    spec = {"name": "Arrival", "same_for_all": "Beacon", "options": [{"label": label} for label in ("Guard", "Heal")]}
    def arrival(target):
        ctx = SimpleNamespace(engine=f.e, actor=f.me, target=target, source="ride", typed={"source": "ride"},
                              action=SimpleNamespace(display_name="Ride"), intent=None, damage_cache={})
        return picked_options(ctx, spec)[0]["label"]
    with patch("combat.effect_choose_from.owned", return_value=areas), picking("Heal", "Guard"):
        assert [arrival(f.me), arrival(f.ally), arrival(f.foe)] == ["Heal", "Heal", "Guard"]


def test_override_changes_only_the_matching_targets_save():
    save = {"type": "save", "ability": "dex", "on_fail": [{"type": "damage"}]}
    rows = {"base": {"effects": [{**save, "override_if": {"state": "marked", "set": {"ability": "con"}}}]}}
    branch, = factory_compiler.with_repeats(["base"], rows)["base"]["effects"]
    assert branch["type"] == "if_target_state" and branch["states"] == ["marked"]
    assert branch["effects"] == [{**save, "ability": "con"}] and branch["otherwise"] == [save]


def test_stored_count_limits_both_targets_and_distinct_choices():
    from types import SimpleNamespace
    from combat.effect_choose_from import picked_options
    from combat.target_selection import target_count
    from combat.typed_executor import Context, state
    from tests.foundation_fight import Fight, picking

    f = Fight(["TAL_AXES_HEWING_STRIKE"])
    button = SimpleNamespace(source_definition_id="stored", display_name="Release")
    ctx = Context(f.e, f.me, button, None, {"source": "stored"}, [f.foe], f.foe)
    menu = {"count": "held_in_charges", "options": [{"label": x} for x in ("A", "B", "C")]}
    assert target_count(ctx, menu) == 0 and not picked_options(ctx, menu)
    state(ctx, {"name": "charges", "applies_to": "self", "holds": 2, "duration": "until_end_of_turn"})
    with picking("B", "C"):
        assert target_count(ctx, menu) == 2
        assert {row["label"] for row in picked_options(ctx, menu)} == {"B", "C"}


def test_upgrade_adds_marks_only_to_the_named_event():
    triggers = [{'type': 'on_event', 'event': name, 'effects': []} for name in ('technique_used', 'technique_paid')]
    mark = {'type': 'mark', 'mark': 'seen'}
    rows = {'base': {'effects': triggers}, 'gift': {'upgrades': [{'of': ['base'], 'for_event': 'technique_used', 'to_events': [mark]}]}}
    first, paid = factory_compiler.upgraded(list(rows), rows, 33)['base']['effects']
    assert first['effects'] == [mark] and not paid['effects']


def test_only_the_prepared_zero_cost_technique_counts():
    from types import SimpleNamespace as S
    from combat.event_filters import _changed_aspect

    def cast(source, amount):
        return S(parameters={'typed': {'aspect': source, 'source': source}}, costs=(('resource:core.qi', amount),))
    catalog = {'a': cast('fire', 2), 'b': cast('earth', 0)}
    events = [S(event_type='INTENT_ACCEPTED', actor_id='user', source_definition_id=key) for key in catalog]
    engine, actor = S(action_catalog=catalog, events=events), S(entity_id='user')
    assert not _changed_aspect(engine, actor, {'also_counts': 'water'})
    assert _changed_aspect(engine, actor, {'also_counts': 'earth'})


def test_distinct_marks_from_a_declared_list_and_use_the_other_members():
    from combat import kept_kinds as pools, typed_executor as te
    from tests.foundation_fight import Fight, picking, ME, FOE

    f = Fight(['FIRE_BASE_CONFLAGRATION', 'ASH_TAL_CREMATION_PRISON'], cl=33)
    act = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = te.Context(f.e, f.me, act, f._intent(ME, FOE), {'source': 'test', 'numbers': {}}, [f.foe], f.foe)
    with picking('Ash'):
        pools.keep(ctx, {'resource_id': 'list', 'into': 'list', 'from': 'choice', 'among': 'aspects', 'up_to': 2,
                         'including': ['FIRE_BASE_CONFLAGRATION'], 'prompt': 'Which other school?'})
    for kind in ('fire', 'earth', 'fire', 'ash', 'ash'):
        pools.keep(ctx, {'resource_id': 'marks', 'from': 'tianxia.aspect.' + kind, 'distinct_from': 'list', 'most': 2,
                         'effects': [{'type': 'damage', 'flat': 1, 'damage_types': ['cold'], 'applies_to': 'target'}]})
    assert len([event for event in f.e.events if event.event_type == 'DAMAGE_COMMITTED']) == 1
    pools.use(ctx, {'resource_id': 'marks', 'count': 'all', 'stays': True, 'except_aspect': 'tianxia.aspect.fire', 'into': 'rest'})
    assert pools.kept(f.e, f.me, 'marks') == ['FIRE', 'ASH'] and pools.kept(f.e, f.me, 'rest') == ['ASH']


def test_recorded_choices_offer_only_damage_of_the_requested_school_with_a_recipient():
    from types import SimpleNamespace
    from combat.effect_choose_from import live_options

    spec = {'recorded': 'tianxia.subpath.qi.nine_arts_transcendent_cultivator.feature.nine_arts_curriculum',
            'aspect': 'fire', 'max_cp': 4, 'damage': [{'damage_types': ['$type']}]}
    assert not live_options(SimpleNamespace(targets=[]), None, spec)
    options = live_options(SimpleNamespace(targets=['victim']), None, spec)
    assert all(label.startswith('Fire:') for _, label, _, _ in options)
    assert ('FIRE_BASE_CONFLAGRATION:fire', 'Fire: Conflagration — Fire', None, [{'damage_types': ['fire']}]) in options


def test_after_damage_has_only_the_repeated_techniques_victims():
    from combat import borrowed_abilities, typed_executor as te
    from tests.foundation_fight import Fight, ME, FOE

    f = Fight(['ASH_TAL_CREMATION_PRISON'], cl=33, qi=20)
    act = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.display_name == 'Cremation Prison')
    ctx = te.Context(f.e, f.me, act, f._intent(ME, FOE), act.parameters['typed'], [f.foe, f.ally], f.foe)
    f.foe.temporary_hp = 500
    f.e._append_event('INTENT_ACCEPTED', ctx.source, actor_id=ME)
    borrowed_abilities.cast_technique(ctx, {'name': 'Repeat', 'of': ['ASH_TAL_CREMATION_PRISON'], 'again': True, 'after_damage': [
        {'type': 'rider_targets', 'area_only': True, 'count': 1, 'minimum': 1, 'effects': [
            {'type': 'damage', 'flat': 1, 'damage_types': ['cold'], 'applies_to': 'target'}]}]})
    cold = [ev for ev in f.e.events if ev.event_type == 'DAMAGE_COMMITTED' and ev.payload['damage_type'] == 'COLD']
    assert len(cold) == 1 and cold[0].target_ids == (FOE,) and f.pool('qi') == 14


def test_distinct_origins_are_scoped_to_one_command_and_one_foe():
    from types import SimpleNamespace
    from combat.action_geometry import activate
    from combat.event_filters import fits
    from combat.typed_reactions import _with_facts
    from tests.foundation_fight import Fight

    f = Fight(["TAL_AXES_HEWING_STRIKE"])
    line = {"hits": {"origins": 2, "group": "team"}}
    event = {"actor": f.me, "subject": f.foe, "kind": "technique_free"}
    with activate(f.e, f.me, "command", {"id": f.ally.entity_id}):
        assert _with_facts(f.e, f.me, {"to": "origin"}, event, {})["origin"] is f.ally
    def hit(origin):
        f.e.events.append(SimpleNamespace(event_type="ATTACK_ROLLED", actor_id=f.me.entity_id, source_definition_id="command",
                                          target_ids=[f.foe.entity_id], payload={"made_with": origin.entity_id, "provisional_hit": True}))
    hit(f.me)
    f.e.events.append(SimpleNamespace(event_type="INTENT_ACCEPTED", actor_id=f.me.entity_id))
    hit(f.ally)
    hit(f.ally)
    assert not fits(f.e, f.me, line, event)
    hit(f.me)
    assert fits(f.e, f.me, line, event) and not fits(f.e, f.me, line, {**event, "subject": f.ally})


def test_arrival_grants_an_attack_only_beside_the_first_target():
    from combat.typed_executor import Context, run_effects
    from tests.foundation_fight import Fight

    f = Fight(["TAL_AXES_HEWING_STRIKE"])
    f.ally.position = f.ally.position.model_copy(update={"x": 0})
    ctx = Context(f.e, f.me, f.e.action_catalog[f.me.action_ids[0]], f._intent(f.me.entity_id, f.foe.entity_id),
                  {"numbers": {}}, [f.ally], f.ally, {"_first_target": f.foe.entity_id})
    attack = {"type": "granted_weapon_attack", "by": "target", "at": "first", "melee": True, "advantage": True}
    run_effects(ctx, [{"type": "teleport", "applies_to": "target", "distance_ft": 40, "saved_cell": "first", "on_arrival": [attack]}])
    assert f.e._distance_actor_to_actor(f.ally, f.foe) == 5
    roll, = [row for row in f.e.events if row.event_type == "ATTACK_ROLLED"]
    assert roll.actor_id == f.ally.entity_id and f.foe.entity_id in roll.target_ids and roll.payload["mode"] == "ADVANTAGE"


def test_a_walk_by_itself_is_offered_no_farther_than_rough_ground_lets_it_go():
    from unittest.mock import patch
    from combat.typed_executor import Context, run_effects
    from tests.foundation_fight import Fight

    f = Fight(["TAL_AXES_HEWING_STRIKE"])
    start, rough = f.ally.position, {(x, y) for x in range(f.e.grid.width) for y in range(f.e.grid.height)}
    ctx = Context(f.e, f.me, f.e.action_catalog[f.me.action_ids[0]], f._intent(f.me.entity_id, f.ally.entity_id), {"numbers": {}}, [f.ally], f.ally)
    with patch.object(f.e, "_hostile_difficult_cells", return_value=rough):
        run_effects(ctx, [{"type": "movement", "applies_to": "target", "distance_ft": 10, "chooser": "target", "no_opportunity_attacks": True}])
    assert f.e.grid.distance_ft(start, f.ally.position) == 5


def test_reduction_counts_only_completed_arrivals_before_the_hit():
    from unittest.mock import patch
    from combat.typed_reactions import _arrival_reduction
    from tests.foundation_fight import Fight

    f = Fight(["TAL_AXES_HEWING_STRIKE"])
    row = {"feature_id": "brace", "numbers": {"pb": 4}, "where": {"within_ft": 30}}
    step = {"type": "movement", "applies_to": "target", "distance_ft": 15, "saved_cell": "first",
            "chooser": "target", "no_opportunity_attacks": True}
    part = {"formula": "2*pb", "most": 3, "move": {"type": "extra_targets", "who": "ally", "choose": False,
            "count": "any", "within_ft_of_first": 15, "effects": [step]}}
    f.me.position = f.me.position.model_copy(update={"x": 8})
    assert _arrival_reduction(f.e, f.me, f.ally, row, part) == 0
    f.me.position = f.me.position.model_copy(update={"x": 0})
    # Two steps to reach the ally cost 20 feet on rough ground, beyond this 15-foot grant.
    rough = {(x, y) for x in (1, 2) for y in range(f.e.grid.height)}
    with patch.object(f.e, "_hostile_difficult_cells", return_value=rough):
        assert _arrival_reduction(f.e, f.me, f.ally, row, part) == 0
    assert _arrival_reduction(f.e, f.me, f.ally, row, part) == 8
    assert f.e._distance_actor_to_actor(f.me, f.ally) == 5


def test_completing_a_cycle_reuses_this_activations_choice_on_a_second_creature():
    from combat.typed_executor import context, state
    from combat.typed_reactions import on_event
    from tests.foundation_fight import Fight, picking

    f = Fight(["TAL_AXES_HEWING_STRIKE"])
    common = {"block": "on_event", "by": "self", "free": True, "numbers": {"pb": 4}}
    circle = {"states": ["dawn", "dusk"], "name": "steps", "label": "Steps", "repeat": "gift", "within_ft": 10}
    boon = {"type": "extra_targets", "who": "ally", "count": 1, "range_ft": 10, "prefer": "all",
            "effects": [{"type": "temp_hp", "applies_to": "target", "flat": 7}]}
    menu = {"type": "choose_effects", "name": "Boon", "count": 1, "options": [
        {"label": "Skip", "effects": []}, {"label": "Aid", "effects": [boon]}]}
    f.e.typed_passive_rows[f.me.entity_id].extend([
        {**common, "feature_id": "aid", "event": "technique_used", "once_group": "gift", "keep_group": "gift", "effects": [menu]},
        {**common, "feature_id": "advance", "event": "technique_free", "while": "dawn", "cycle": circle, "effects": []}])
    ctx = context(f.e, f.me, "cast", [f.me])
    state(ctx, {"name": "dawn", "applies_to": "self", "duration": "special"})
    event = {"actor": f.me, "subject": f.me, "source_id": "cast"}
    on_event(f.e, {**event, "kind": "technique_free", "resolved": {}})
    f.e.typed_passive_rows[f.me.entity_id][-1]["while"] = "dusk"
    state(ctx, {"name": "dusk", "applies_to": "self", "duration": "special"})
    f.e._typed_running = ctx
    with picking("Aid", "Skip"):
        on_event(f.e, {**event, "kind": "technique_used"})
        f.e._typed_running = None
        assert f.me.temporary_hp + f.ally.temporary_hp == 7
        on_event(f.e, {**event, "kind": "technique_free", "resolved": ctx.damage_cache})
    assert f.me.temporary_hp == f.ally.temporary_hp == 7
