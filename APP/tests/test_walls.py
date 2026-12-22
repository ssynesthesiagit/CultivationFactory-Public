"""Walls, placed and blocking los when applicable as well as movement. combat/zones.py wall_cells / sync_walls,
combat/rules/terrain.json "walls"."""

from pathlib import Path

from combat import zones
from combat.factory_compiler import compile_character
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate2_runtime_models import ActionIntent, Position
from tests.generic_reactions_support import FOE, foe_bundle
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
OWNER = "actor:factory.waller"


def _engine(aspect: str, talents: list[str]) -> Gate4ControllerEngine:
    sheet = {**SHEET, "aspects_and_talents": {"aspect_record_ids": [aspect], "learned_talent_record_ids": talents}}
    bundle = compile_character(sheet, actor_id=OWNER)
    return Gate4ControllerEngine(ROOT, match_seed="WALLS", typed_bundles=(bundle, foe_bundle()),
                       roster_setup={"primary_actor_ids": [OWNER, FOE], "team_by_actor": {OWNER: "team:a", FOE: "team:b"},
                                     "starting_positions": {OWNER: {"x": 3, "y": 6}, FOE: {"x": 14, "y": 6}}})


def _raise(engine: Gate4ControllerEngine, name: str, at: tuple[int, int]) -> None:
    engine.state.current_slot_index = engine.state.initiative_order.index(OWNER)
    engine.state.current_actor_id = OWNER
    engine._system_start_turn()
    candidate = next(c for c in engine.legal_candidates()
                     if c.display_name.startswith(name) and c.destination is not None and (c.destination.x, c.destination.y) == at)
    engine.execute_intent(ActionIntent(intent_id="wall", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=OWNER, target_ids=candidate.target_ids,
                                       destination=candidate.destination))


def test_a_lava_wall_stands_across_the_line_hides_and_can_be_entered():
    engine = _engine("tianxia.aspect.magma", ["tianxia.talent.magma.volcanic_control_siege_arts#lava_wall"])
    _raise(engine, "Lava Wall", (8, 6))
    [wall] = zones.typed_zones(engine)
    cells = {(cell.x, cell.y) for cell in wall.affected_cells}
    assert cells == {(8, y) for y in range(2, 10)}  # 40 feet long, across the line from the caster at (3,6)
    assert wall.trigger_profile["visual"]["material"] == "lava" and wall.trigger_profile["wall"]["height_ft"] == 10
    assert not cells & engine.grid.blocked  # "a creature that enters the wall ... starts its turn inside"
    assert zones.attack_mode(engine, engine.state.actors[OWNER], engine.state.actors[FOE]) == "DISADVANTAGE"  # not seen through


def test_a_wall_of_smoke_hides_can_be_walked_through_gives_disadvantage_through_it_and_ends_with_its_concentration():
    engine = _engine("tianxia.aspect.magma", ["tianxia.talent.magma.volcanic_control_siege_arts#lava_wall"])
    _raise(engine, "Lava Wall", (8, 6))
    [wall] = zones.typed_zones(engine)
    wall.trigger_profile["wall"] = {"obscures": "all"}
    wall.trigger_profile["wall"].pop("leaves", None)
    zones.sync_walls(engine)
    cells = {(cell.x, cell.y) for cell in wall.affected_cells}
    assert not cells & engine.grid.blocked and not cells & engine.grid.opaque  # walk through it; attacks are still possible
    me, foe = engine.state.actors[OWNER], engine.state.actors[FOE]
    assert zones.attack_mode(engine, me, foe) == "DISADVANTAGE" and zones.attack_mode(engine, foe, me) == "DISADVANTAGE"
    wall.trigger_profile["wall"] = {"obscures": "hostile"}  # Monsoon Wall: only its creator's foes can't see through
    assert zones.attack_mode(engine, me, foe) is None and zones.attack_mode(engine, foe, me) == "DISADVANTAGE"
    engine._end_concentration(engine.state.actors[OWNER], "TEST")
    assert zones.attack_mode(engine, foe, me) is None


def test_a_saved_fight_gets_its_walls_back_when_the_grid_is_rebuilt():
    engine = _engine("tianxia.aspect.ink", ["tianxia.talent.ink.painted_beast_ink_doppelganger_scripture_wall#scripture_wall"])
    _raise(engine, "Scripture Wall", (8, 6))
    base = engine._wall_base
    engine.grid.blocked, engine.grid.opaque = set(base[0]), set(base[1])  # a fresh grid from the map, as on load
    del engine._wall_base
    zones.sync_walls(engine)
    assert (8, 6) in engine.grid.blocked


def test_a_dune_wall_is_cover_and_difficult_ground_for_enemies():
    engine = _engine("tianxia.aspect.sand", ["tianxia.talent.sand.glass_burial_mirage_arts#dune_wall"])
    _raise(engine, "Dune Wall", (8, 6))
    [wall] = zones.typed_zones(engine)
    assert wall.trigger_profile["difficult"] == "hostile" and wall.trigger_profile["wall"]["cover"] == "three_quarters"
    assert (8, 6) in engine.grid.cover and (8, 6) not in engine.grid.blocked


def test_a_talent_that_shapes_an_area_as_a_wall_offers_that_wall():
    sheet = {**SHEET, "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.smoke"],
                                              "learned_talent_record_ids": ["SMOKE_BASE_SMOKE_VEIL", "tianxia.talent.smoke.choking_clouds_walls_chimney_teleports#wall_of_smoke"]}}
    catalog = compile_character(sheet, actor_id=OWNER)["action_catalog"]
    rows = [row if isinstance(row, dict) else row.model_dump() for row in (catalog.values() if isinstance(catalog, dict) else catalog)]
    [wall] = [row for row in rows if row["display_name"] == "Smoke Veil + Wall of Smoke"]
    spec = wall["parameters"]["typed"]["zone_spec"]
    assert wall["target_kind"] == "CELL" and spec["wall"] == {"obscures": "all", "thick_ft": 10, "length_ft": 30}
    assert spec["visual"]["material"] == "smoke" and not spec["centered_on_self"]


def test_a_wall_whose_rule_leaves_ground_leaves_it_when_it_ends():
    engine = _engine("tianxia.aspect.magma", ["tianxia.talent.magma.volcanic_control_siege_arts#lava_wall"])
    _raise(engine, "Lava Wall", (8, 6))
    [wall] = zones.typed_zones(engine)
    wall.trigger_profile["wall"]["leaves"] = {"terrain": "obsidian terrain", "duration": {"kind": "minutes", "amount": 1}}
    engine._end_concentration(engine.state.actors[OWNER], "TEST")
    [left] = zones.typed_zones(engine)
    assert left.trigger_profile["name"] == "Obsidian Terrain" and left.affected_cells == wall.affected_cells
    assert left.duration_rounds == 10 and left.trigger_profile["difficult"] == "hostile" and not left.trigger_profile.get("wall")
    assert (8, 6) not in engine.grid.blocked


def test_a_large_creature_forces_through_a_wall_that_collapses_and_a_puzzle_wall_opens_for_a_turn():
    engine = _engine("tianxia.aspect.sand", ["tianxia.talent.sand.glass_burial_mirage_arts#dune_wall"])
    _raise(engine, "Dune Wall", (8, 6))
    [wall] = zones.typed_zones(engine)
    wall.trigger_profile["numbers"] = {**wall.trigger_profile["numbers"], "save_dc": -50}  # the check succeeds
    wall.trigger_profile["wall"]["breach"] = {"ability": "STR", "skill": "Athletics", "min_size": "LARGE", "result": "collapse"}
    me = engine.state.actors[OWNER]
    me.position = Position(x=7, y=6)
    engine._system_start_turn()  # a fresh turn: raising the wall used the Action
    offered = lambda: [c for c in engine.legal_candidates() if c.display_name == "Force through the wall"]  # noqa: E731
    assert not offered()  # a Medium creature wades through instead
    medium = engine._footprint
    engine._footprint = lambda actor_id: medium(actor_id).model_copy(update={"width_cells": 2}) if actor_id == OWNER else medium(actor_id)
    [force] = offered()
    engine.execute_intent(ActionIntent(intent_id="force", decision_id=force.decision_id, candidate_id=force.candidate_id,
                                       state_version=force.state_version, actor_id=OWNER, target_ids=force.target_ids))
    assert Position(x=8, y=6) not in wall.affected_cells and len(wall.affected_cells) == 5  # that section collapsed
    # Puzzle Wall: the same wall as a puzzle opens the section until the start of the creature's next turn.
    wall.trigger_profile["wall"] = {"blocks_movement": True, "breach": {"ability": "INT", "skill": "Investigation", "result": "opening"}}
    zones.sync_walls(engine)
    assert (8, 5) in engine.grid.blocked
    zones.breach(engine, me, wall, Position(x=8, y=5))
    assert (8, 5) not in engine.grid.blocked and (8, 4) in engine.grid.blocked
    zones.on_turn_start(engine, me)
    assert (8, 5) in engine.grid.blocked


def test_wall_sizes_and_entering_a_wind_wall():
    from combat.factory_compiler import compile_character

    def spec(aspect, talent, cl):
        sheet = {**SHEET, "identity": {**SHEET["identity"], "cultivation_level": cl},
                 "aspects_and_talents": {"aspect_record_ids": [aspect], "learned_talent_record_ids": [talent]}}
        catalog = compile_character(sheet, actor_id=OWNER)["action_catalog"]
        rows = [row if isinstance(row, dict) else row.model_dump() for row in (catalog.values() if isinstance(catalog, dict) else catalog)]
        return next(row["parameters"]["typed"]["zone_spec"] for row in rows if (row["parameters"].get("typed") or {}).get("zone_spec", {}).get("wall"))

    assert spec("tianxia.aspect.earth", "tianxia.talent.earth.humble_wall_action_30_ft_1_min_1_cp", 4)["size_ft"] == 10
    assert spec("tianxia.aspect.earth", "tianxia.talent.earth.humble_wall_action_30_ft_1_min_1_cp", 12)["size_ft"] == 10  # two 5-foot berms at every level
    assert spec("tianxia.aspect.earth", "tianxia.talent.earth.raise_the_load_bearing_wall_the_grave_refuses_the_step", 10)["size_ft"] == 30  # six sections
    wind = spec("tianxia.aspect.air", "tianxia.talent.air.wind_wall_guard_current", 10)
    # "Enemies entering or crossing the wall make a Strength save" (01_air.md:109).
    assert wind["triggers"] and wind["triggers"][0]["on"] == ["enter", "cross"] and wind["triggers"][0]["effects"][0]["type"] == "save"
    force = spec("tianxia.aspect.force", "tianxia.talent.force.compression_field_pressure_pin_force_wall", 10)
    assert force["wall"]["blocks_movement"] and force["wall"]["see_through"]


def test_a_scripture_wall_blocks_movement_and_sight_ten_feet_high():
    from combat.effect_cover import stats

    engine = _engine("tianxia.aspect.ink", ["tianxia.talent.ink.painted_beast_ink_doppelganger_scripture_wall#scripture_wall"])
    _raise(engine, "Scripture Wall", (8, 6))
    [wall] = zones.typed_zones(engine)
    cells = {(cell.x, cell.y) for cell in wall.affected_cells}
    assert len(cells) == 4 and all(x == 8 for x, _y in cells)  # 20 feet long across the line from the caster at (3,6)
    rule = wall.trigger_profile["wall"]
    assert rule["blocks_movement"] and rule["height_ft"] == 10
    assert rule["object"]["ac"] == "14+pb" and rule["object"]["hp"] == "10*pb" and rule["object"]["scope"] == "wall"
    assert rule["object"]["immune"] == ["POISON", "PSYCHIC"]
    owner = engine.state.actors[OWNER]
    assert stats(wall)["ac"] == 14 + owner.proficiency_bonus and stats(wall)["hp"] == 10 * owner.proficiency_bonus
    assert cells <= engine.grid.blocked
    assert not engine.grid.line_of_sight(Position(x=3, y=6), Position(x=14, y=6))
    foe = engine.state.actors[FOE]
    engine.state.current_actor_id = FOE
    foe.movement_remaining_ft = 30
    assert not any((c.destination.x, c.destination.y) in cells for c in engine._movement_candidates(foe) if c.destination is not None)
