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
from combat.factory_compiler import compile_character
from combat.forced_movement_rules import force_limit_cells
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_engine import Gate4ControllerEngine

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


@pytest.mark.parametrize("cl, limit", [(1, 2), (4, 2), (5, 3), (9, 3), (10, 4), (14, 4), (15, None), (20, None)])
def test_force_limit_follows_the_printed_realm_bands(cl, limit):
    """Bible 28_force.md:21 at each realm edge: Mortal 1-4 Large, Foundation 5-9 Huge, Core Formation 10-14
    Gargantuan, Nascent Soul 15+ any size. The bands come from one table (combat/realm_bands.py)."""
    assert force_limit_cells(cl) == limit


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


# The two Air Vectors through the real table path: the compiled character, the offered Wind Lash
# option and its printed save, so the DATA rows (not only the engine's generic field) are checked.
AIR_SPHERE = "tianxia.sphere.air"
AIR_BASE = ["AIR_BASE_GATHER_CURRENT", "AIR_BASE_WIND_LASH"]
CASTER = "actor:factory.forced-collision-caster"
FAILS = 40  # the foe's saves total 0 to 24: a save against DC 40 is always failed
GALE = "Wind Lash: Cut + Gale Push"
PRESSURE = "Wind Lash: Cut + Pressure Break"


def _caster_bundle(talents):
    sheet = {**pushes.SHEET, "equipment": [],
             "ability_scores_and_statistics": {**pushes.SHEET["ability_scores_and_statistics"],
                                              "technique_save_dc": FAILS},
             "spheres_and_talents": {"sphere_record_ids": [AIR_SPHERE],
                                     "learned_talent_record_ids": AIR_BASE + list(talents)}}
    return compile_character(sheet, actor_id=CASTER)


def _cast(talents, action, *, wall=None, ally_at=(8, 6)):
    """Use one Wind Lash vector by the real table path; returns the engine and where its events start.

    A natural 1 misses whatever the attack bonus, so a fresh fight is tried (the same seed loop as
    tests/test_review_sw-air.py's Cast) until the attack lands.
    """
    for attempt in range(12):
        engine = Gate4ControllerEngine(ROOT, match_seed=f"FORCED-COLLISION-{attempt}",
                                       typed_bundles=(_caster_bundle(talents),),
                                       roster_setup={"primary_actor_ids": [CASTER, AN, LEE],
                                                     "team_by_actor": {CASTER: "team:a", AN: "team:b", LEE: "team:a"},
                                                     "starting_positions": {CASTER: {"x": 3, "y": 6}, AN: {"x": 4, "y": 6},
                                                                            LEE: {"x": ally_at[0], "y": ally_at[1]}}})
        if wall is not None:
            engine.grid.blocked.add(wall)
        engine.state.current_slot_index = engine.state.initiative_order.index(CASTER)
        engine.state.current_actor_id = CASTER
        engine._system_start_turn()
        choice = next(c for c in engine.legal_candidates()
                      if c.display_name == action and AN in c.target_ids)
        typed = engine.action_catalog[choice.source_definition_id].parameters.get("typed")
        if isinstance(typed, dict) and isinstance(typed.get("numbers"), dict):
            typed["numbers"] = {**typed["numbers"], "attack_bonus": 30}
        start = len(engine.events)
        engine.execute_intent(ActionIntent(intent_id=action, decision_id=choice.decision_id,
                                           candidate_id=choice.candidate_id, state_version=choice.state_version,
                                           actor_id=CASTER, target_ids=choice.target_ids,
                                           destination=choice.destination))
        if not [event for event in engine.events[start:]
                if event.event_type == "ATTACK_ROLLED" and event.payload.get("natural_result") == 1]:
            return engine, start
    raise AssertionError(f"{action}: twelve seeds in a row rolled a natural 1")


def _has(actor, condition):
    return any(c.condition_id.endswith("." + condition) for c in actor.conditions.values())


def _damage_dice(engine, start):
    return [event.payload["expression"] for event in engine.events[start:] if event.event_type == "DAMAGE_ROLLED"]


def test_gale_push_knocks_prone_only_when_a_solid_obstacle_stops_it():
    """Bible 01_air.md:62: "colliding with a solid obstacle knocks the target Prone" -- not a creature."""
    assert "solid obstacle" in _bible_line(AIR, 62)
    engine, _ = _cast(["TAL_AIR_GALE_PUSH"], GALE, wall=(5, 6))
    assert _has(engine.state.actors[AN], "prone")
    engine, _ = _cast(["TAL_AIR_GALE_PUSH"], GALE, ally_at=(5, 6))  # the push hits LEE instead of a wall
    assert not _has(engine.state.actors[AN], "prone")


def test_pressure_break_deals_3d6_and_knocks_prone_both_on_a_collision():
    """Bible 01_air.md:132: "if it hits a wall or creature, both take 3d6 Bludgeoning damage and fall Prone"."""
    assert "wall or creature" in _bible_line(AIR, 132)
    engine, start = _cast(["TAL_AIR_PRESSURE_BREAK"], PRESSURE, wall=(5, 6))
    foe = engine.state.actors[AN]
    assert _has(foe, "prone") and _damage_dice(engine, start).count("3d6+0") == 1  # a wall is not a creature
    engine, start = _cast(["TAL_AIR_PRESSURE_BREAK"], PRESSURE, ally_at=(5, 6))
    foe, hit = engine.state.actors[AN], engine.state.actors[LEE]
    assert _has(foe, "prone") and _has(hit, "prone")
    rolls = [event for event in engine.events[start:]
             if event.event_type == "DAMAGE_ROLLED" and event.payload.get("expression") == "3d6+0"]
    assert len(rolls) == 1  # one damage effect is rolled once and shared by every creature it is dealt to
    roll = rolls[0]
    total = roll.payload.get("adjusted_total", roll.payload["total"])
    after = [event for event in engine.events[start:] if event.sequence > roll.sequence]
    for creature in (foe, hit):  # the packets that follow the one roll carry its total to each creature
        dealt = sum(int(event.payload.get("hp_damage") or 0) for event in after
                    if event.event_type == "DAMAGE_COMMITTED" and creature.entity_id in event.target_ids)
        assert dealt == total
    assert hit.current_hp < hit.maximum_hp


def test_a_pull_that_reaches_its_own_caster_ends_in_front_of_it_without_a_collision():
    """A pull's own caster is not an obstruction (forced_movement_collision hook): the route stops in front of AN, so AN takes
    no collision damage and is not knocked Prone. REACTOR starts 3 squares off, and the 6-square pull runs into AN's square."""
    engine = _engine()
    engine.state.actors[REACTOR].position = Position(x=8, y=6)
    before = engine.state.actors[AN].current_hp
    effect = {"type": "forced_movement", "direction": "toward", "applies_to": "target", "distance_ft": 30, "flat": 0,
              "on_collision": [{**COLLISION_DAMAGE, "applies_to": "collided_creature"},
                               {"type": "condition", "collision": "any", "applies_to": "collided_creature", "condition": "prone",
                                "evidence": "and fall Prone"},
                               {"type": "save", "ability": "dex", "dc": "technique_save_dc", "applies_to": "collided_creature",
                                "on_fail": [], "on_success": []}]}
    _push(engine, effect, target=REACTOR)
    assert (engine.state.actors[REACTOR].position.x, engine.state.actors[REACTOR].position.y) == (5, 6)
    assert engine.state.actors[AN].current_hp == before and not _has(engine.state.actors[AN], "prone")
    # A save with no damage would still mean the caster counted as the collision: it rolled none.
    assert not [event for event in engine.events if event.event_type == "SAVE_ROLLED" and event.actor_id == AN]
