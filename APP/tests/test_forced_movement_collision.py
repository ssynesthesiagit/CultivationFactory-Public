"""Forced movement's collision outcome, "perpendicular to the line" and the Force Limit (FORCEDMOVE2).

The Bible prints what happens when a pushed creature hits something and says some pushes go
perpendicular to a line:
- 02_aspects_of_the_dao/12_brute.md:21  Impact Collision: a creature slams into a wall, object, Barrier or creature.
- 03_paths_and_subpaths/01_body_refining_subpaths.md:214 (Overwhelming Blow), :2591 (Drag the Heavens)
- 03_paths_and_subpaths/01_body_refining_subpaths.md:1854 and 02_aspects_of_the_dao/01_air.md:196 (perpendicular)
- 02_aspects_of_the_dao/28_force.md:21  Force Limit: the largest creature size a Force talent can move.

typed_executor.block_forced_movement reads a forced-movement row's on_collision after its move stops
early; combat/forced_movement_rules holds the pure rules math.
"""

from pathlib import Path

import pytest

from combat import typed_executor
from combat.gate2_runtime_models import Position

from tests import test_forced_movement_reactions as pushes

ROOT = Path(__file__).resolve().parents[1]
AN, REACTOR, LEE = pushes.AN, pushes.REACTOR, pushes.LEE
BODY = "03_paths_and_subpaths/01_body_refining_subpaths.md"
AIR = "02_aspects_of_the_dao/01_air.md"
FORCE = "02_aspects_of_the_dao/28_force.md"


def _bible_line(path: str, line: int) -> str:
    """The printed rule, read from the Bible file itself rather than copied into this test."""
    return (ROOT / "authority" / "bible" / path).read_text(encoding="utf-8").splitlines()[line - 1]


def _context(engine, effect, *, target, numbers=None):
    pusher = engine.state.actors[AN]
    action = next(engine.action_catalog[a] for a in pusher.action_ids)
    typed = {"numbers": {"pb": 4, "cl": 10, "save_dc": 15, **(numbers or {})}, "effects": [effect]}
    return typed_executor.Context(engine, pusher, action, None, typed, [target], target, {})


def _engine():
    engine = pushes._engine([])
    engine.grid.qi_hazard.clear()  # Isolate collision from damaging terrain.
    return engine


def _push(engine, effect, target=REACTOR, numbers=None):
    typed_executor.block_forced_movement(_context(engine, effect, target=engine.state.actors[target], numbers=numbers), effect)


COLLISION_DAMAGE = {
    "type": "damage", "applies_to": "target", "flat": 2, "damage_types": ["bludgeoning"], "duration": "instant",
    "evidence": "If the target collides with a solid surface, it takes Bludgeoning damage.",
}


def test_a_push_into_a_wall_deals_the_collision_damage_once():
    """Bible 12_brute.md:21: a creature slammed into a wall stops there and its collision resolves once."""
    engine = _engine()
    engine.grid.blocked.add((7, 6))  # the pushed creature (5,6) can reach 6,6 and no further
    target = engine.state.actors[REACTOR]
    before = target.current_hp
    effect = {"type": "forced_movement", "applies_to": "target", "distance_ft": 10, "direction": "away",
              "on_collision": [COLLISION_DAMAGE]}
    _push(engine, effect)
    assert (target.position.x, target.position.y) == (6, 6)
    assert target.current_hp == before - 2  # exactly one collision, not one per asked square


def test_a_push_into_a_creature_gives_that_creature_its_save():
    """Bible 01_body_refining_subpaths.md:214: the second creature makes a Dexterity saving throw; on a failure both
    take the damage, on a success only the original target does."""
    assert "the second creature makes a Dexterity saving throw" in _bible_line(BODY, 214)
    effect = {"type": "forced_movement", "applies_to": "target", "distance_ft": 10, "direction": "away",
              "on_collision": [
                  COLLISION_DAMAGE,
                  {"type": "save", "ability": "dex", "dc": "technique_save_dc", "applies_to": "collided_creature",
                   "on_fail": [{"type": "damage", "applies_to": "collided_creature", "flat": 3,
                                "damage_types": ["bludgeoning"], "duration": "instant"}],
                   "on_success": []}]}
    engine = _engine()
    engine.state.actors[LEE].position = Position(x=7, y=6)  # in the pushed creature's way
    hit = engine.state.actors[LEE]
    before = hit.current_hp
    _push(engine, effect, numbers={"save_dc": 60})  # no d20 beats it: the save fails
    assert hit.current_hp == before - 3
    engine = _engine()
    engine.state.actors[LEE].position = Position(x=7, y=6)
    hit = engine.state.actors[LEE]
    before, pushed_before = hit.current_hp, engine.state.actors[REACTOR].current_hp
    _push(engine, effect, numbers={"save_dc": 0})  # every d20 beats it: the save succeeds
    assert hit.current_hp == before  # a second creature avoids the damage on a successful save
    assert engine.state.actors[REACTOR].current_hp == pushed_before - 2  # the original target still took its share


def test_a_push_with_no_obstacle_deals_no_collision():
    engine = _engine()
    target = engine.state.actors[REACTOR]
    before = target.current_hp
    _push(engine, {"type": "forced_movement", "applies_to": "target", "distance_ft": 10, "direction": "away",
                   "on_collision": [COLLISION_DAMAGE]})
    assert (target.position.x, target.position.y) == (7, 6)
    assert target.current_hp == before


def test_a_both_row_hits_the_pushed_creature_and_the_creature_it_hit():
    """applies_to "both": the printed collision damage that both creatures take."""
    engine = _engine()
    engine.state.actors[LEE].position = Position(x=7, y=6)
    pushed, hit = engine.state.actors[REACTOR], engine.state.actors[LEE]
    before = pushed.current_hp, hit.current_hp
    _push(engine, {"type": "forced_movement", "applies_to": "target", "distance_ft": 10, "direction": "away",
                   "on_collision": [{"type": "damage", "applies_to": "both", "flat": 1,
                                     "damage_types": ["bludgeoning"], "duration": "instant"}]})
    assert (pushed.current_hp, hit.current_hp) == (before[0] - 1, before[1] - 1)


@pytest.mark.parametrize("start, expected", [((6, 7), (6, 9)), ((6, 5), (6, 3))])
def test_a_perpendicular_push_moves_away_from_the_lines_axis_on_the_targets_side(start, expected):
    """Bible 01_body_refining_subpaths.md:1854 and 01_air.md:196: pushed perpendicular to the line."""
    assert "perpendicular to the line" in _bible_line(AIR, 196)
    engine = _engine()
    target = engine.state.actors[REACTOR]
    engine.state.actors[AN].position = Position(x=2, y=6)
    target.position = Position(x=start[0], y=start[1])
    ctx = _context(engine, {}, target=target)
    ctx.typed["_area_aim"] = (10, 6)  # the line runs east from its user at 2,6
    typed_executor._push(ctx, target, 10, pull=False, perpendicular=True)
    assert (target.position.x, target.position.y) == expected


@pytest.mark.parametrize("cl, moved", [(4, False), (10, True)])
def test_a_capped_push_stops_at_the_force_limit(cl, moved):
    """Bible 28_force.md:21: Mortal Large, Foundation Huge, Core Formation Gargantuan, Nascent Soul any size."""
    assert "Force Limit" in _bible_line(FORCE, 21) and "Large" in _bible_line(FORCE, 21)
    engine = _engine()
    target = engine.state.actors[REACTOR]
    target.transformed_size_category = "Huge"  # three squares wide
    _push(engine, {"type": "forced_movement", "applies_to": "target", "distance_ft": 5, "direction": "away",
                   "force_limit": True}, numbers={"cl": cl})
    assert ((target.position.x, target.position.y) == (6, 6)) is moved
