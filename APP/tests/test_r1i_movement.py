from tests.test_riders_lane1 import _claw_engine, _rider_use, _answers, _rider_strike, CLAW, ME
from tests.h1_support import FOE as H1_FOE


def test_black_claw_off_turn_move_uses_owners_start_and_budget():
    engine = _claw_engine()
    _rider_use(engine, CLAW)
    owner = engine.state.actors[ME]
    enemy = engine.state.actors[H1_FOE]
    start, budget, enemy_start = owner.position, owner.movement_remaining_ft, enemy.position
    engine.state.current_actor_id = H1_FOE
    engine.state.current_slot_index = engine.state.initiative_order.index(H1_FOE)
    seen = _answers(engine, {"black_claw": ["move"], "rider_step": ["cell:2,6"]})
    events = _rider_strike(engine, ME, H1_FOE)
    assert owner.position.x == 2 and owner.position.y == 6
    assert enemy.position == enemy_start
    assert owner.movement_remaining_ft == budget
    movement = next(e for e in events if e.event_type == "MOVEMENT_COMMITTED")
    assert movement.actor_id == ME
    assert movement.payload["path"][0] == start.model_dump(mode="json")
    prompt = next(r for r in seen if r["reaction_source_id"] == "choice:needle.rider_step")
    context = prompt["choice_trigger"]
    assert "Black-Claw Manifestation" in context["prompt"]
    assert enemy.display_name in context["prompt"] and owner.display_name in context["prompt"]
    assert context["labels"]["cell:2,6"] == "Walk to 2,6 at 0 feet altitude (5 feet of movement)"
