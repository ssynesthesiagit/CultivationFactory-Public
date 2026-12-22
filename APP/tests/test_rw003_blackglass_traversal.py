"""Blackglass Rampart: a 20-foot obsidian wall that grants Three-Quarters Cover and has 12 x CL Hit Points.

The print slashes melee attackers for the Proficiency Bonus; a creature that climbs or crosses the wall
takes nothing.

The rest of the record (height 10 ft, panel object AC/HP, Cover) is packet P2's test,
tests/test_rw003_wall_height_and_object.py.
"""

from pathlib import Path

from combat import zones
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_engine import Gate4ControllerEngine
from tests.generic_reactions_support import FOE, foe_bundle
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.rw003_blackglass"
FOE2 = "actor:factory.foe2"


def _sheet(talents: list[str], aspect: str) -> dict:
    return {**SHEET, "aspects_and_talents": {"aspect_record_ids": [aspect], "learned_talent_record_ids": talents}}


def _fight(sheet: dict, *, foe_at=(7, 6), ally: bool = False) -> Gate4ControllerEngine:
    teams = {ME: "team:a", FOE: "team:b"}
    actors = [ME, FOE]
    positions = {ME: {"x": 3, "y": 6}, FOE: {"x": foe_at[0], "y": foe_at[1]}}
    bundles = [compile_character(sheet, actor_id=ME), foe_bundle()]
    if ally:
        teams[FOE2] = "team:a"
        actors = [ME, FOE, FOE2]
        positions[FOE2] = {"x": 3, "y": 5}
        bundles.append(foe_bundle(FOE2))
    engine = Gate4ControllerEngine(
        ROOT, match_seed="RW003-BLACKGLASS",
        typed_bundles=tuple(bundles),
        roster_setup={"primary_actor_ids": actors, "team_by_actor": teams, "starting_positions": positions})
    _turn(engine, ME)
    return engine


def _turn(engine: Gate4ControllerEngine, actor_id: str) -> None:
    engine.state.current_slot_index = engine.state.initiative_order.index(actor_id)
    engine.state.current_actor_id = actor_id
    engine._system_start_turn()


def _cast_wall(engine: Gate4ControllerEngine, name: str, at: tuple[int, int]) -> object:
    candidate = next(c for c in engine.legal_candidates()
                     if c.display_name.split(" at ")[0] == name
                     and c.destination is not None and (c.destination.x, c.destination.y) == at)
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=candidate.actor_id,
                                       target_ids=candidate.target_ids, destination=candidate.destination))
    return next(zone for zone in zones.typed_zones(engine) if zone.trigger_profile.get("wall"))


def _move(engine: Gate4ControllerEngine, actor: object, to: tuple[int, int]) -> None:
    """One committed move into a square (the combat/zones.py entry seam test_auto_docket.py uses)."""
    start, actor.position = actor.position, Position(x=to[0], y=to[1])
    zones.on_moved(engine, actor, start, actor.position)


def _blackglass(**kw) -> Gate4ControllerEngine:
    return _fight(_sheet(["tianxia.talent.magma.volcanic_control_siege_arts#blackglass_rampart"], "tianxia.aspect.magma"), **kw)


def test_a_hostile_crossing_the_rampart_takes_no_damage():
    engine = _blackglass()
    zone = _cast_wall(engine, "Blackglass Rampart", (6, 6))
    foe = engine.state.actors[FOE]
    panel = {(cell.x, cell.y) for cell in zone.affected_cells}
    assert panel == {(6, 4), (6, 5), (6, 6), (6, 7)} and (foe.position.x, foe.position.y) not in panel
    # Cover only: the printed panels are climbable, so their squares stay walkable (no blocks_movement).
    assert panel <= set(engine.grid.cover) and not panel & set(engine.grid.blocked)

    _turn(engine, FOE)
    before, events = foe.current_hp, len(engine.events)
    _move(engine, foe, (6, 6))

    assert foe.current_hp == before
    assert not [event for event in engine.events[events:] if event.event_type == "DAMAGE_COMMITTED"]
    assert zone.trigger_profile["wall"]["cover"] == "three_quarters" and zone.trigger_profile["wall"]["object"]["hp"] == "12*cl"
