"""A map's scenery: a prop does exactly what a planted tree, a round wall or a cover square does there, the editor shows the
same squares as the fight, and ground pictures are only a look."""
import json
import subprocess

from combat.gate5_service import CombatService
from combat.ground_text import floor_reading
from combat.tabletop import BACKGROUND_STYLES, MAP_PREFIX, PROPS, SCENE, normalize_map, rasterize, to_battlefield
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT
from tests.persistence_support import replays

SCENERY = [{"id": "pine", "x": 3.5, "y": 2.5}, {"id": "great_tree", "x": 7, "y": 3, "scale": 1.2}, {"id": "bamboo", "x": 5.5, "y": 9.5},
           {"id": "sandbags", "x": 6.5, "y": 5.5, "rot": 90}, {"id": "tall_grass", "x": 1.2, "y": 7.9, "variant": 1}]


def _map(name, **extra):
    return {"map_id": name, "display_name": name, "width_squares": 13, "height_squares": 12, "walls": [], "terrain": [], "trees": [],
            "starts": {"team1": [[1, 5]], "team2": [[11, 5]]}, **extra}


def _grid_rules(grid):
    """Everything a rule reads from the grid."""
    return (sorted(grid.base_movement_cost.items()), sorted(map(tuple, grid.centerline_cells)),
            sorted((x, y) for x in range(grid.width) for y in range(grid.height) if grid.terrain_at((x, y), "SIMPLE_COVER")),
            sorted((x, y) for x in range(grid.width) for y in range(grid.height) if not grid.in_bounds((x, y)) or grid.terrain_at((x, y), "BLOCKED")))


def _start(root, document):
    """Save the map through the editor's store and start a fight from it the way the table does, in its own data root
    (same seed, so the same initiative in both fights)."""
    from tests.test_save_reload_equivalence import _install_factory
    ids, _ = _install_factory(root, "sol196", [], None)
    combat = CombatService(ROOT, root)
    saved = combat.tabletop_maps.save(document)
    mid = combat.create_factory_match(project_ids=[ids[0].removeprefix("actor:factory.")], opponent_actor_ids=[ids[1]],
                                      control_modes={a: "MANUAL" for a in ids}, arena_id=MAP_PREFIX + saved["map_id"],
                                      match_seed="SOL196-ART")["match_id"]
    return combat, saved, mid


def _moves(menu):
    """The legal moves, without their per-fight ids."""
    return sorted((m["destination"]["x"], m["destination"]["y"], m.get("cost_ft"), tuple((p["x"], p["y"]) for p in m.get("path") or []))
                  for m in (menu or {}).get("moves") or [])


def test_props_do_their_rule_in_the_fight_and_survive_a_cold_reload(tmp_path):
    combat, saved, mid = _start(tmp_path / "props", _map("props", props=SCENERY))
    made = {key: [{name: value for name, value in row.items() if name != "from_props"} for row in saved[key]] for key in ("trees", "walls", "terrain")}
    assert len(made["trees"]) == 3 and made["terrain"], "trunks stand as trees and the sandbags give cover"
    planted, _, planted_mid = _start(tmp_path / "planted", _map("planted", **made))
    engine, same = combat._load_session(mid).engine, planted._load_session(planted_mid).engine
    assert _grid_rules(engine.grid) == _grid_rules(same.grid)
    table = TabletopService(combat, tmp_path / "props")
    state, other = table.state(mid, fog=True), TabletopService(planted, tmp_path / "planted").state(planted_mid, fog=True)
    assert _moves(state["menu"]) == _moves(other["menu"]) and _moves(state["menu"])
    assert state["fog_perception"] == other["fog_perception"]
    menu = state["menu"]
    assert table.act(mid, menu["end_turn"], menu["decision_id"], menu["state_version"], state["last_sequence"], [], source='system:combat.turn')["status"] == "COMMITTED"
    cold = CombatService(ROOT, tmp_path / "props")
    assert replays(cold._load_session(mid))
    assert TabletopService(cold, tmp_path / "props").state(mid, fog=True)["map"]["props"] == state["map"]["props"]


def test_the_editor_shows_the_rules_the_fight_uses():
    props = [{"id": name, "x": 1.3 + n % 7 * 3, "y": 1.6 + n // 7 * 2, "rot": n * 25 % 360, "scale": 1 + n % 3 * .4} for n, name in enumerate(row["id"] for row in SCENE["props"])]
    document = normalize_map({"map_id": "all", "display_name": "all", "width_squares": 24, "height_squares": 60, "props": props})
    script = """
import {propRules} from './static/tabletop/props.js';
import {CATALOG} from './static/tabletop/scene-view.js';
import {readFileSync} from 'node:fs';
console.log(JSON.stringify(propRules(JSON.parse(readFileSync(0, 'utf8')), CATALOG.byName, 24, 60)));
"""
    shown = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, input=json.dumps(document["props"]), text=True, capture_output=True, timeout=60)
    assert shown.returncode == 0, shown.stderr
    shown = json.loads(shown.stdout)
    for key in ("trees", "walls", "terrain"):
        said = [[[row.get(field) for field in ("x", "y", "size", "height_ft", "blocks", "type")] + [sorted(row.get("cells") or [])] for row in rows[key]] for rows in (shown, document)]
        assert said[0] == said[1], key
    assert rasterize(document)[0]


def test_ground_pictures_are_only_a_look():
    floors = [{"material": f"floor:{style}", "cells": [[i % 13, i // 13]]} for i, style in enumerate(row["id"] for row in SCENE["ground"])]
    plain, painted = normalize_map(_map("plain")), normalize_map(_map("painted", materials=floors))
    assert len(painted["materials"]) == len(floors)
    assert all(floor_reading(style)["name"] for style in BACKGROUND_STYLES)
    assert rasterize(painted) == rasterize(plain)
    assert _rule_regions(to_battlefield(painted)["terrain_regions"]) == _rule_regions(to_battlefield(plain)["terrain_regions"])


def _rule_regions(regions):
    """Only discard material metadata after proving it has no terrain effect."""
    rules = []
    for row in regions:
        if row.get("material_only"):
            assert row["terrain_type"] == "OPEN", row
            assert row["movement_cost"] == 1, row
            assert not row.get("occluder") and not row.get("sight_segments"), row
        else:
            rules.append(row)
    return rules
