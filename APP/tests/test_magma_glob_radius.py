"""Regression checks for the terrain-patch engine used by Magma Glob."""

from combat import typed_executor, zones
from tests.test_auto_docket import ME, _ctx, _fight, _sheet
from tests.h1_support import FOE as H1_FOE


def test_obsidian_patch_is_difficult_only_for_hostiles():
    # Owner asks that the cooled Glob patch obey Obsidian Terrain's hostile-only difficulty.
    engine = _fight(_sheet([]), foe_at=(10, 6))
    typed_executor.run_effects(_ctx(engine), [{"type": "terrain_patch", "terrain": "obsidian terrain", "radius_ft": 5}])
    assert (10, 6) in zones.difficult_cells(engine, engine.state.actors[H1_FOE])
    assert (10, 6) not in zones.difficult_cells(engine, engine.state.actors[ME])


import pytest
from combat.gate5_service import CombatService
from tests.auto_worker1_support import LEFT, RIGHT, ALLY, fight, reload, settle, turn, cell_send
from tests.hunt15_support import act

GLOB = "TAL_MAGMA_MAGMA_GLOB"
SHAPE = "TAL_MAGMA_SHAPE_THE_CRUST"
SOVEREIGN = "TAL_MAGMA_VOLCANO_SOVEREIGN_INCARNATION"
MAGMA = "tianxia.sphere.magma"
CENTER = (8, 6)
RADIUS = {(8, 6), (7, 6), (9, 6), (8, 5), (8, 7)}


def clear_arena(arena):
    arena["terrain_regions"] = []
    arena["map_terrain"] = []
    arena["map_objects"] = []
    arena["tabletop"] = {"walls": [], "trees": [], "floors": [], "ambient": {"level": "bright"}}


def table(tmp_path, talents=(), **kwargs):
    return fight(tmp_path, [GLOB, *talents], spheres=[MAGMA], left_attack_bonus=100,
                 positions={LEFT: {"x": 3, "y": 6}, RIGHT: {"x": 8, "y": 6}},
                 arena_edit=clear_arena, maximum_rounds=18, **kwargs)


def ground(engine, kind):
    return [z for z in zones.typed_zones(engine)
            if z.owner_id == LEFT and kind + " terrain" in z.trigger_profile.get("terrain", [])]


def squares(zone):
    return {(p.x, p.y) for p in zone.affected_cells}


def glob(combat, tabletop, mid, kind="Molten"):
    label = kind + " Terrain Patch"
    def choose(prompt):
        if prompt["context"]["reaction_source_id"].endswith("magma_glob_expression"):
            return [label]
        return [prompt["choice"]["options"][0]["id"]]
    return settle(lambda answers: act(tabletop, mid, "Magma Glob: " + label, answers, target_id=RIGHT), choose)


def move(combat, tabletop, mid, at):
    def send(answers):
        state = tabletop.state(mid)
        candidate = next(c for c in combat._load_session(mid).engine.legal_candidates()
                         if c.kind.value == "MOVE" and c.destination
                         and (c.destination.x, c.destination.y) == at)
        return tabletop.act(mid, candidate.candidate_id, state["menu"]["decision_id"],
                            state["menu"]["state_version"], state["last_sequence"], answers)
    return settle(send)


def test_generic_non_magma_terrain_becomes_rebuilds_destination_rules(tmp_path):
    # Owner: becomes is reusable engine data, not another ability-specific cooling add-on.
    effect = {"type": "terrain_patch", "terrain": "fire terrain", "radius_ft": 5,
              "duration": {"kind": "until_start_of_next_turn"},
              "becomes": {"terrain": "loose rubble"}}
    c, t, m = fight(tmp_path, prepare=[effect], left_attack_bonus=100,
                    positions={LEFT: {"x": 3, "y": 6}, RIGHT: {"x": 8, "y": 6}},
                    arena_edit=clear_arena)
    settle(lambda answers: act(t, m, "Prepare", answers, target_id=RIGHT))
    engine = reload(c, m)
    original, = [z for z in zones.typed_zones(engine) if z.owner_id == LEFT]
    assert original.trigger_profile["triggers"]
    turn(t, m, RIGHT)
    turn(t, m, LEFT)
    engine = reload(c, m)
    patch, = [z for z in zones.typed_zones(engine) if z.owner_id == LEFT]
    assert patch.trigger_profile["terrain"] == ["loose rubble"]
    assert patch.trigger_profile["triggers"] == [] and patch.trigger_profile["move_through"] is None
    assert patch.trigger_profile["difficult"] == "all" and patch.duration_rounds is None
    assert squares(patch) == squares(original) == RADIUS
    assert (patch.owner_id, patch.source_definition_id, patch.center, patch.radius_cells,
            patch.trigger_profile["numbers"]) == (
        original.owner_id, original.source_definition_id, original.center, original.radius_cells,
        original.trigger_profile["numbers"])
    assert any(e.event_type == "ZONE_REMOVED" and e.payload["zone_id"] == original.zone_id
               for e in engine.events)
