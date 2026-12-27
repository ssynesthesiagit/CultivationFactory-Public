"""SOL116: occupied starts must not strand accepted AI movement or prompt probes."""

import pytest

from combat.diagnostics import error, RecoveryDisposition
from combat.gate5_service import CombatService, CombatServiceError
from combat.creature_passage import finish
from combat.gate2_runtime_models import Position
from tests import lock8_support as S
from tests.factory_character_support import factory_match


def _stuck_between_occupied_places():
    """The mover stands on the foe, and its ally stands where the mover came from."""
    e = S.fight(S.bundle('SAND_BASE_SCOURING_HAND'), foe_at=(4, 6),
                ally=S.bundle('SAND_BASE_SCOURING_HAND', actor_id=S.ALLY), ally_at=(3, 8))
    mover = e.state.actors[S.ME]
    start = mover.position
    e.state.actors[S.ALLY].position = start
    mover.position = e.state.actors[S.FOE].position
    traversed = [start, mover.position]
    occupied = e._occupied_volumes_except(mover.entity_id)
    assert all(not e.grid.volume_legal(p, footprint=e._footprint(mover), occupied_cells=occupied)
               for p in traversed)
    return e, mover, start, traversed


def test_inactive_mover_needs_no_exit_when_start_and_stop_are_occupied():
    e, mover, start, traversed = _stuck_between_occupied_places()
    mover.active = False
    before = len(e.events)
    finish(e, mover, traversed)
    assert not mover.active and mover.position == Position(x=4, y=6)
    assert traversed == [start, mover.position] and len(e.events) == before


def test_a_mover_with_no_free_place_left_goes_back_to_where_it_began():
    e, mover, start, traversed = _stuck_between_occupied_places()
    finish(e, mover, traversed)
    assert mover.position == start and traversed[-1] == start
    assert 'returns to the last free space' in e.events[-1].payload['log']


def test_real_ai_execution_refusal_is_readable_and_retryable(tmp_path):
    from combat.gate3_reducer import canonical_state_document
    from tests.h1_support import ROOT
    service = CombatService(ROOT, tmp_path)
    original = factory_match(service.persistence, 'SOL116-REFUSAL')
    actor_id = original.engine.state.current_actor_id
    service.set_controller_mode(original.match_id, actor_id=actor_id, controller_mode='LOCAL_AUTO')
    before = canonical_state_document(original.engine.state)
    class RefusingSession:
        def __getattr__(self, name):
            return getattr(original, name)
        def submit_intent(self, *args, **kwargs):
            raise error('GATE2_STALE_OR_ILLEGAL_CANDIDATE', 'No free space remains along this movement; choose a different move.',
                        phase='INTENT_VALIDATION', subsystem='GATE2_ENGINE',
                        recommended_action='Choose another move.', recovery=RecoveryDisposition.RETRY)
    with pytest.raises(CombatServiceError) as caught:
        service.local_step(original.match_id, session=RefusingSession())
    assert caught.value.status_code == 422
    assert caught.value.diagnostic.code == 'COMBAT_AI_INTENT_INVALID'
    assert caught.value.diagnostic.retry_safe
    assert original.engine.state.actors[actor_id].display_name in str(caught.value)
    assert 'No free space remains' in str(caught.value)
    assert canonical_state_document(service._load_session(original.match_id).engine.state) == before
