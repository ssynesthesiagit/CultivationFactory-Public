"""Action-level authoring controls for modifier prices and bonus-only attacks."""

from combat.factory_compiler import _attach
from combat.on_hit_data import seal_on_hit
from tests.solfmmx97r2_damage_stages_support import damage, dealt, save
from tests.test_typed_executor import _engine_with, _intent


def test_modifier_self_cost_is_paid_once_even_with_multiple_save_recipients():
    cost = damage(10, "self")
    bonus = {"type": "extra_damage", "formula": "pb", "applies_to": "target"}
    seal_on_hit({"bonus": bonus})
    tree = _attach([save()], [cost, bonus], "use")
    typed = {"effects": tree, "numbers": {"pb": 6, "save_dc": 15},
             "area": {"shape": "sphere", "size_ft": 500, "centered_on_self": True, "recipients": "enemies"}}
    engine, actor = _engine_with(typed, "SOLFMMX97R3-COST")
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    for subject in engine.state.actors.values():
        subject.maximum_hp = subject.current_hp = 1000
        subject.temporary_hp = 0
    engine._typed_roll_outcome = {who: "failure" for who in engine.state.actors if who != actor}
    before = len(engine.events)
    engine.execute_intent(_intent(candidate))
    events = engine.events[before:]
    saves = [e for e in events if e.event_type == "SAVE_ROLLED"]
    assert len(saves) > 1
    assert dealt(events, actor) == 10
    costs = [e for e in events if e.event_type == "DAMAGE_COMMITTED" and actor in e.target_ids]
    assert len(costs) == 1
    for event in saves:
        assert dealt(events, event.actor_id) == 26
