"""Roofless Air Stunt remains usable by shared movement-budget consumers."""
from combat import falling, flight, roof_movement
from combat.gate2_runtime_models import Position
from combat.movement_routes import explicit_candidate
from tests.auto_worker1_support import LEFT, RIGHT, fight, reload, turn

COUNTER = "tianxia.talent.chains.chain_counter"


def test_roofless_air_stunt_climb_uses_shared_movement_budget(tmp_path):
    combat, table, mid = fight(
        tmp_path, [COUNTER], left_save_dc=1,
        right_talents=['TAL_ATHLETICS_WALL_STUNT', 'TAL_ATHLETICS_AIR_STUNT'],
        positions={LEFT: {'x': 3, 'y': 6}, RIGHT: {'x': 4, 'y': 6}},
    )
    turn(table, mid, RIGHT)
    engine = reload(combat, mid)
    assert not engine.grid.roof_surfaces
    path = (Position(x=4, y=6), Position(x=4, y=6, z=1))
    candidate = explicit_candidate(engine, RIGHT, path, 'climb')
    state = table.state(mid)
    answers = []
    for _ in range(8):
        result = table.commit_move_path(
            mid, candidate.candidate_id, candidate.decision_id, candidate.state_version,
            RIGHT, [p.model_dump(mode='json') for p in path],
            after=state['last_sequence'], movement_mode='climb', reactions=answers,
        )
        if result['status'] == 'COMMITTED':
            break
        assert result['status'] == 'REACTION_REQUIRED', result
        answers.append({**result['reaction']['context'], 'selection': 'DECLINE'})
    assert result['status'] == 'COMMITTED'
    engine = reload(combat, mid)
    actor = engine.state.actors[RIGHT]
    assert actor.position == path[-1] and actor.climbing
    assert roof_movement.can_hold(engine, actor)
    assert not falling.supported(engine, actor)
    assert flight.profile(engine, actor).speed_ft == 0
    assert actor.movement_remaining_ft == 20
    assert flight.budget(engine, actor).available_ft == 20
