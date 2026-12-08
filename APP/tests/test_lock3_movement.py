"""A reaction invalidates a move before its next step: real table commit/reload."""
import pytest

from combat.gate2_runtime_models import ActionIntent
from combat.gate5_service import CombatService
from tests.dark_duel_support import _engine, ME
from tests.h1_support import FOE as H1_FOE
from tests.test_lock2_persistence import table_match, ROOT


@pytest.mark.parametrize('change', ['budget', 'occupancy', 'terrain'])
def test_reaction_rechecks_actual_budget_occupancy_and_step_cost(monkeypatch, change):
    engine, _ = _engine([], foe_at=(8, 6))
    actor = engine.state.actors[ME]
    candidate = next(c for c in engine._movement_candidates(actor)
                     if engine.grid.distance_ft(actor.position, c.destination) == 5)
    start = actor.position
    actor.movement_remaining_ft = candidate.movement_cost_ft
    # Refresh the candidate binding after setting up this unit-level geometry case.
    candidate = next(c for c in engine.legal_candidates() if c.kind == 'MOVE' and c.destination == candidate.destination)
    def reaction(mover, previous, nxt, request, *, ignore_oa_from=()):
        assert ignore_oa_from == ()  # Ordinary moves retain every enemy's opportunity attack.
        if change == 'budget':
            mover.movement_remaining_ft = 0
        elif change == 'occupancy':
            engine.state.actors[H1_FOE].position = nxt
        else:
            engine.grid.base_movement_cost[(nxt.x, nxt.y)] = 2
    monkeypatch.setattr(engine, '_resolve_leave_reach', reaction)
    engine.execute_intent(ActionIntent(intent_id='test:step-change', decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id, state_version=candidate.state_version, actor_id=ME,
        target_ids=candidate.target_ids, destination=candidate.destination))
    assert actor.position == start and actor.movement_remaining_ft >= 0
    event = next(e for e in reversed(engine.events) if e.event_type == 'MOVEMENT_COMMITTED')
    assert event.payload['cost_ft'] == 0 and event.payload['interrupted']
