"""Places kept after payment and areas aimed from several places."""
from combat import typed_executor, zones
from tests.foundation_fight import ALLY, FOE, ME, Fight


def apply(f, row, origins=None):
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {"numbers": {"pb": 4, "save_dc": 15}}, origins or [f.ally], None if origins else f.ally)
    typed_executor.run_effects(ctx, [row])


def test_a_paid_mark_leaves_its_cell_not_its_bearer():
    """Catches: the mark must be on a creature, survives payment, or the mover lands beside the user instead."""
    f = Fight([], cl=33)
    f.foe.position = f.foe.position.model_copy(update={"x": 10})
    f._give(FOE, {"type": "zone", "zone_spec": {"name": "Seal", "mark": "Seal", "center": "target", "shape": "square", "size_ft": 5}})
    spot, = zones.owned(f.e, f.me, "Seal")
    apply(f, {"type": "extra_targets", "spend_places": "Seal", "endpoints_ft": 60, "then": [
        {"type": "teleport", "applies_to": "target", "distance_ft": 60, "saved_cell": "destination"}]})
    assert not zones.owned(f.e, f.me, "Seal") and f.e.grid.distance_ft(f.ally.position, spot.center) == 5


def test_one_save_across_independently_aimed_cones():
    """Catches: one save per origin, or Disadvantage even under just one cone."""
    f = Fight([], cl=33)
    cones = {"type": "extra_targets", "who": "hostile", "count": "any", "range_ft": 0, "choose": False, "sight": False,
             "covering_origins": "targets", "overlap_disadvantage": True, "area": {"shape": "cone", "size_ft": 30},
             "effects": [{"type": "save", "ability": "str", "applies_to": "target", "on_fail": [], "on_success": []}]}
    apply(f, cones, [f.me, f.ally])
    apply(f, cones, [f.me])
    assert [e.payload["mode"] for e in f.e.events if e.event_type == "SAVE_ROLLED" and e.actor_id == FOE] == ["DISADVANTAGE", "NORMAL"]


def test_area_condition_uses_its_center_and_the_targets_clock():
    from combat import effect_endings, voluntary_movement

    f = Fight([], cl=33)
    f._give(ME, {"type": "zone", "zone_spec": {"name": "Field", "center": "target", "shape": "sphere", "size_ft": 20}})
    origin = f.ally.position
    apply(f, {"type": "zone", "zone_spec": {"name": "Mirage", "center": "target", "shape": "square", "size_ft": 5,
           "duration": {"kind": "until_start_of_its_next_turn"}, "inside": [{"id": "fear", "who": "hostile",
           "throughout": "field", "condition_from_center": "frightened"}]}})
    f.ally.position = origin.model_copy(update={"x": 8})
    f.me.turns_started += 1
    effect_endings.turn_started(f.e, f.me)
    bar = voluntary_movement.approach_bar(f.e, f.foe)
    assert "Mirage" in bar(f.foe.position, origin) and not bar(f.foe.position, f.me.position)
    assert any(rule.get('attacks_have') == 'DISADVANTAGE' for rule in typed_executor.condition_rules(f.foe, engine=f.e))
    f.ally.turns_started += 1
    effect_endings.turn_started(f.e, f.ally)
    assert not zones.owned(f.e, f.me, "Mirage") and not voluntary_movement.fear_sources(f.e, f.foe)


def test_declare_then_lend_one_kept_type_without_spending_it():
    from unittest.mock import patch
    from combat import action_geometry, kept_kinds

    f = Fight([], cl=33)
    with patch('combat.needle.ask', side_effect=[['COLD', 'FIRE'], ['FIRE.1']]):
        apply(f, {'type': 'keep_kind', 'from': 'choice', 'among': ['fire', 'cold'], 'resource_id': 'archive',
                  'into': 'archive', 'up_to': 'pb', 'prompt': 'Which types are stored?'})
        apply(f, {'type': 'use_kept', 'resource_id': 'archive', 'stays': True, 'count': 1, 'into': 'form', 'applies_to': 'target'})
    source = next(a.source_definition_id for a in f.e.action_catalog.values() if a.owner_id == ME)
    with action_geometry.activate(f.e, f.me, source, {'id': ALLY, 'position': f.ally.position.model_dump()}):
        apply(f, {'type': 'use_kept', 'resource_id': 'form', 'from': 'origin', 'count': 1, 'stays': True, 'into': 'chosen'})
    assert kept_kinds.kept(f.e, f.me, 'archive') == ['COLD', 'FIRE']
    assert kept_kinds.kept(f.e, f.me, 'chosen') == kept_kinds.kept(f.e, f.ally, 'form') == ['FIRE']


def test_covering_origins_supply_only_their_own_victims_first_component():
    from unittest.mock import patch
    from combat import action_geometry, kept_kinds

    f = Fight([], cl=33)
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    kept_kinds.store(f.e, f.ally, 'form', ['COLD'], 'test')
    typed = {'area': {'shape': 'sphere'}, 'covering': {FOE: [ME, ALLY], ME: [ME]}, 'numbers': {'pb': 4}}
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, FOE), typed, [f.foe, f.me], f.foe, {})
    f.e._typed_pending_technique = {'context': ctx}
    with action_geometry.activate(f.e, f.me, ctx.source, {'id': ME, 'second': {'id': ALLY}}), \
            patch('combat.summons.owned_by', return_value=[f.ally]), patch('combat.summons.nearest', return_value=f.ally):
        apply(f, {'type': 'on_summon', 'summon': 'helpers', 'all': True, 'together': 3, 'turn_from': 'form', 'effects': []})
    assert typed['overlap'] == [FOE] and typed['turned_by_target'] == {FOE: 'COLD'}
    f.e._typed_pending_technique = None
    typed_executor.run_effects(ctx, [{'type': 'damage', 'applies_to': 'target', 'damage_types': ['fire'], 'flat': 1}] * 2)
    assert [r.payload['damage_type'] for r in f.e.events if r.event_type == 'DAMAGE_COMMITTED'][-2:] == ['COLD', 'FIRE']
