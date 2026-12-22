"""Candidate admission at a raised eave, through real services and cold saves."""
import pytest

from combat import falling
from combat import flight, roof_movement
from combat.gate2_runtime_models import Position
from tests.test_walkable_roofs import (
    OWNER, cold, end_turn, gather, roof_fight, route,
)


def offered(combat, mid, destination, mode):
    return next((c for c in combat._load_session(mid).engine.legal_candidates()
                 if c.kind == 'MOVE' and c.destination == destination
                 and c.metadata.get('movement_mode', 'walk') == mode), None)


def commit_offered(combat, table, mid, candidate):
    assert candidate is not None, 'the legal route must be offered, not only accepted explicitly'
    route(combat, table, mid,
          [(p.x, p.y, p.z) for p in candidate.canonical_path],
          mode=candidate.metadata.get('movement_mode', 'walk'))


def test_flyer_reaches_raised_roof_and_flies_back_down_after_cold_reload(tmp_path):
    combat, table, mid = roof_fight(tmp_path, roof_height_ft=15)
    gather(combat, mid)
    destination = Position(x=5, y=3, z=3)
    commit_offered(combat, table, mid, offered(combat, mid, destination, 'fly'))
    combat, table, session = cold(combat, tmp_path, mid)
    actor = session.engine.state.actors[OWNER]
    assert actor.position == destination and falling.supported(session.engine, actor)
    end_turn(combat, mid)
    end_turn(combat, mid)
    gather(combat, mid)
    # Leave the eave before descending; a solid roof cannot be crossed vertically.
    ground = Position(x=3, y=3)
    candidate = offered(combat, mid, ground, 'fly')
    commit_offered(combat, table, mid, candidate)
    _, _, session = cold(combat, tmp_path, mid)
    assert session.engine.state.actors[OWNER].position == ground
    assert not any(e.payload.get('fall_distance_ft') for e in session.engine.events)








def test_flyer_can_exit_a_door_and_rise_past_the_eave_from_under_roof(tmp_path):
    combat, table, mid = roof_fight(tmp_path, roof_height_ft=15, owner_start=(5, 3))
    gather(combat, mid)
    destination = Position(x=4, y=3, z=3)
    candidate = offered(combat, mid, destination, 'fly')
    assert candidate is not None and candidate.movement_cost_ft <= 30
    assert any(p.x == 3 and p.z == 3 for p in candidate.canonical_path)
    commit_offered(combat, table, mid, candidate)
    _, _, session = cold(combat, tmp_path, mid)
    actor = session.engine.state.actors[OWNER]
    assert actor.position == destination and falling.supported(session.engine, actor)








@pytest.mark.parametrize('control', ['MANUAL', 'LOCAL_AUTO', 'API_AUTO'])
@pytest.mark.parametrize('chosen_mode', ['fly', 'jump', 'climb'])
def test_overlapping_roof_modes_remain_selectable_and_cold_reload(tmp_path, control, chosen_mode):
    from tests.test_walkable_roofs import WIND, perform
    combat, table, mid = roof_fight(
        tmp_path, owner_start=(1, 2), owner_strength=24,
        owner_talents=(WIND, 'TAL_ATHLETICS_SPIDER_S_TOUCH'))
    gather(combat, mid)
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode=control)
    destination = Position(x=4, y=2, z=2)

    def quotes(service):
        candidates = [c for c in service._load_session(mid).engine.legal_candidates()
                      if c.kind == 'MOVE' and c.destination == destination]
        by_mode = {c.metadata.get('movement_mode', 'walk'): c for c in candidates}
        assert {'fly', 'jump', 'climb'} <= by_mode.keys()
        assert by_mode['fly'].movement_cost_ft == 15
        assert by_mode['jump'].movement_cost_ft == 25
        assert len({c.candidate_id for c in candidates}) == len(candidates)
        assert candidates[0].movement_cost_ft == min(c.movement_cost_ft for c in candidates)
        return by_mode

    before = quotes(combat)
    combat, table, _ = cold(combat, tmp_path, mid)
    after = quotes(combat)
    assert {m: c.candidate_id for m, c in before.items()} == {
        m: c.candidate_id for m, c in after.items()}
    if control != 'MANUAL':
        # No model transport: verify AI admission, then execute the same native
        # candidate by ID on the player's seat (the table API is manual-only).
        combat.set_controller_mode(mid, actor_id=OWNER, controller_mode='MANUAL')
    chosen = quotes(combat)[chosen_mode]
    session, executed = perform(combat, mid, lambda c: c.candidate_id == chosen.candidate_id)
    assert executed.canonical_path == chosen.canonical_path
    assert session.engine.state.actors[OWNER].position == destination
    _, _, loaded = cold(combat, tmp_path, mid)
    assert loaded.engine.state.actors[OWNER].position == destination


def test_table_commits_preserved_cheaper_flight_with_jump_available(tmp_path):
    combat, table, mid = roof_fight(tmp_path, owner_start=(1, 2), owner_strength=24)
    gather(combat, mid)
    destination = Position(x=4, y=2, z=2)
    candidate = offered(combat, mid, destination, 'fly')
    assert candidate is not None and candidate.movement_cost_ft == 15
    commit_offered(combat, table, mid, candidate)
    _, _, loaded = cold(combat, tmp_path, mid)
    assert loaded.engine.state.actors[OWNER].position == destination
