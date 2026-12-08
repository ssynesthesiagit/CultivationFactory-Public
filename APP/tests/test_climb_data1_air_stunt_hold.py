"""CLIMBDATA1: Air Stunt's virtual wall is data, and its grip falls at turn end.

Regression for the owner's cut-38 climb (13,13,0) -> (14,14,1), refused after
STRIPALL deleted the athletics climbing hook: a compiled Air Stunt + Wall
Stunt + Spider's Touch owner climbs diagonally into open air, holds the grip
through a cold reload, and falls natively at their turn's end. Air Stunt
without Wall Stunt is refused the same step. Assertions here use only the
compiled character, the real table route and native falling.
"""
from combat import falling, roof_movement
from combat.gate2_runtime_models import Position
from tests.test_walkable_roofs import OWNER, cold, end_turn, route, roof_fight

AIR = 'TAL_ATHLETICS_AIR_STUNT'
WALL = 'TAL_ATHLETICS_WALL_STUNT'
SPIDER = 'TAL_ATHLETICS_SPIDER_S_TOUCH'
SUPPORT = 'condition:typed.air_stunt_support'
START = Position(x=1, y=1)
DESTINATION = Position(x=2, y=2, z=1)


def test_air_stunt_virtual_wall_climbs_holds_and_falls_at_turn_end(tmp_path):
    combat, table, mid = roof_fight(
        tmp_path, owner_talents=(AIR, WALL, SPIDER), owner_start=(1, 1))
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[OWNER]
    capability = roof_movement.profile(engine, actor)
    # The assertion that must fail on main before this fix: nothing read the
    # Athletics rows, so virtual_wall was False and the cut-38 step refused.
    assert capability.virtual_wall
    assert roof_movement.step_allowed(engine, actor, START, DESTINATION)

    route(combat, table, mid, [(1, 1, 0), (2, 2, 1)], mode='climb')
    _, _, session = cold(combat, tmp_path, mid)
    actor = session.engine.state.actors[OWNER]
    assert actor.position == DESTINATION and actor.climbing
    support = [c for c in actor.conditions.values() if c.condition_id == SUPPORT]
    assert len(support) == 1 and support[0].expires_on.startswith('END_OF_SOURCE_TURN_AT:')
    assert roof_movement.can_hold(session.engine, actor)
    assert not falling.required(session.engine, actor)

    end_turn(combat, mid)
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[OWNER]
    assert engine.state.current_actor_id != OWNER
    assert actor.position.z == 0 and not actor.climbing
    assert not any(c.condition_id == SUPPORT for c in actor.conditions.values())


def test_air_stunt_without_wall_stunt_is_refused_the_air_step(tmp_path):
    combat, _table, mid = roof_fight(
        tmp_path, owner_talents=(AIR, SPIDER), owner_start=(1, 1))
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[OWNER]
    assert not roof_movement.profile(engine, actor).virtual_wall
    assert not roof_movement.step_allowed(engine, actor, START, DESTINATION)
