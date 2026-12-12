"""3D table fog consumes bound heights and opaque horizontal roofs."""
import json
from fractions import Fraction
from pathlib import Path
import subprocess

import pytest

from combat import senses, target_knowledge
from combat.gate2_grid import SquareGrid
from combat.gate2_runtime_models import Position
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from combat.terrain_occlusion import sight_geometry, bind_roofs
from tests.test_flightsight import table_yard
from tests.lighting_darkness_support import darkness_rules  # noqa: F401 (fixture)

APP = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('obstacle', [(15, 0), 'object'])
def test_80ft_table_sight_clears_building_and_object_after_commit_reload(tmp_path, obstacle):
    combat, table, mid, (viewer_id, target_id) = table_yard(tmp_path, obstacle, airborne=True, altitude=16)
    initial = table.state(mid, fog=True)
    assert target_id in initial['fog_perception'][viewer_id]['creatures']
    menu = initial['menu']
    assert table.act(mid, menu['end_turn'], menu['decision_id'], menu['state_version'],
                     initial['last_sequence'])['status'] == 'COMMITTED'
    cold = CombatService(APP, tmp_path)
    engine = cold._load_session(mid).engine
    viewer, target = (engine.state.actors[a] for a in (viewer_id, target_id))
    assert viewer.position.z == 16
    assert target_knowledge.can_see(engine, viewer, target)
    state = TabletopService(cold, tmp_path).state(mid, fog=True)
    assert state['fog_geometry'] == sight_geometry(engine.grid)
    assert [5, 3] in state['fog_perception'][viewer_id]['cells']
    if obstacle == 'object':
        obj = next(iter(engine.state.objects.values()))
        assert obj.object_id in state['fog_perception'][viewer_id]['objects']
        assert [3,3] not in state['fog_perception'][viewer_id]['cells']
        assert senses.perceives_object(engine,viewer,obj)
    # Explicit 80-ft rays descend toward ground targets; proximity to a wall
    # still matters, so elevation must not simply disable finite obstacles.
    assert engine.grid.line_of_sight(Position(x=2, y=3, z=16), Position(x=5, y=3))
    assert not engine.grid.line_of_sight(Position(x=2, y=3), Position(x=5, y=3))


def test_roof_hides_interior_but_not_ground_beyond_or_roof_surface():
    from tests.h1_support import duel, ME
    engine = duel([])
    document = {'width_squares': 12, 'height_squares': 8,
        'square_size_ft': 5, 'starting_positions': {}, 'terrain_regions': [],
        'roof_cells': [{'x': x, 'y': 3, 'roof_top_height_ft': 23} for x in (3,4)]}
    engine.grid = SquareGrid(document)
    bind_roofs(engine.grid, document)
    viewer = engine.state.actors[ME]
    viewer.position = Position(x=1,y=3,z=16)
    assert not senses.perceives_cell(engine,viewer,Position(x=4,y=3))
    assert senses.perceives_cell(engine,viewer,Position(x=8,y=3))
    assert engine.grid.line_of_sight(Position(x=4,y=3,z=16),Position(x=4,y=3,z=5))
    assert not engine.grid.line_of_sight(Position(x=4,y=3,z=16),Position(x=4,y=3))
    assert not engine.grid.line_of_sight(Position(x=4,y=3),Position(x=4,y=3,z=16))
    # At a roof surface, looking outward/upward is clear; looking down is not.
    from combat.space import SurfacePoint
    from fractions import Fraction
    from combat.terrain_occlusion import segment_clear
    at_roof=SurfacePoint(4,3,Fraction(23,5))
    assert not segment_clear(engine.grid,at_roof,Position(x=4,y=3))
    assert segment_clear(engine.grid,at_roof,Position(x=4,y=3,z=16))
    # A ground-to-ground ray passes beneath a horizontal roof.
    assert engine.grid.line_of_sight(Position(x=1,y=3),Position(x=8,y=3))


def test_table_roof_binds_on_commit_and_cold_reload_without_revealing_interior(tmp_path):
    roofs=[{'x':x,'y':3,'roof_top_height_ft':23} for x in (4,5)]
    combat, table, mid, (viewer_id,target_id)=table_yard(tmp_path,(15,0),
        airborne=True,altitude=16,roof_cells=roofs)
    for current in (table, TabletopService(CombatService(APP,tmp_path),tmp_path)):
        state=current.state(mid,fog=True)
        assert target_id not in state['fog_perception'][viewer_id]['creatures']
        assert [5,3] not in state['fog_perception'][viewer_id]['cells']
        assert [8,3] in state['fog_perception'][viewer_id]['cells']
        assert state['fog_geometry']['roofs']==[{'x':x,'y':3,'top_ft':23} for x in (4,5)]
        menu=state['menu']
        assert current.act(mid,menu['end_turn'],menu['decision_id'],menu['state_version'],
                           state['last_sequence'])['status']=='COMMITTED'


def test_80ft_viewer_sees_tall_object_top_but_not_near_ground_behind_it(tmp_path):
    _,table,mid,(viewer_id,target_id)=table_yard(tmp_path,'tall-object',airborne=True,altitude=16)
    state=table.state(mid,fog=True)
    view=state['fog_perception'][viewer_id]
    assert target_id not in view['creatures']
    assert [5,3] not in view['cells']
    assert state['objects'][0]['id'] in view['objects']


def test_continuous_client_floor_rays_match_server_over_finite_cell_and_cross_spans():
    from tests.h1_support import duel, ME
    engine = duel([])
    document = {'width_squares': 12, 'height_squares': 8,
        'square_size_ft': 5, 'starting_positions': {}, 'terrain_regions': [
            {'terrain_type':'BLOCKED','movement_cost':0,'height_ft':15,
             'cells':[{'x':4,'y':y} for y in range(2,6)]},
            {'terrain_type':'SIGHT_BLOCKED','movement_cost':1,'height_ft':9,
             'occluder':'centerline','cells':[{'x':7,'y':y} for y in (5,6)]}],
        'roof_cells':[{'x':5,'y':3,'roof_top_height_ft':23}]}
    engine.grid = SquareGrid(document)
    bind_roofs(engine.grid, document)
    viewer=engine.state.actors[ME]
    viewer.position=Position(x=1,y=3,z=16)
    geometry=sight_geometry(engine.grid)
    script="""
import {readFileSync} from 'node:fs';
import {altitudeVisibilityPolygons} from './static/tabletop/fog-altitude.js';
import {fogPointVisible} from './static/tabletop/fog_polygon.js';
const geometry=JSON.parse(readFileSync(0,'utf8'));
const polygons=altitudeVisibilityPolygons([{position:{x:1.5,y:3.5,z:16}}],geometry,12,8)
  .filter(p=>p.surface_ft===0).map(({covered,...plane})=>plane);
console.log(JSON.stringify(Array.from({length:8},(_,y)=>Array.from({length:12},(_,x)=>
  fogPointVisible(x+.5,y+.5,12,8,[],polygons)))));
"""
    result=subprocess.run(['node','--input-type=module','-e',script],cwd=APP,
        input=json.dumps(geometry),text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    client=json.loads(result.stdout)
    expected=[[senses.perceives_cell(engine,viewer,Position(x=x,y=y))
               for x in range(12)] for y in range(8)]
    assert client==expected


def test_airborne_viewer_occupied_screen_altitude_mask_matches_server():
    from tests.h1_support import duel
    engine=duel([])
    document={'width_squares':10,'height_squares':8,'square_size_ft':5,
        'starting_positions':{},'terrain_regions':[{'terrain_type':'SIGHT_BLOCKED',
            'movement_cost':1,'height_ft':10,'cells':[{'x':4,'y':4}]}]}
    engine.grid=SquareGrid(document)
    viewer=Position(x=2,y=4,z=2)
    geometry=sight_geometry(engine.grid)
    script="""
import {readFileSync} from 'node:fs';
import {altitudeVisibilityPolygons} from './static/tabletop/fog-altitude.js';
import {fogPointVisible} from './static/tabletop/fog_polygon.js';
const geometry=JSON.parse(readFileSync(0,'utf8'));
const planes=altitudeVisibilityPolygons([{position:{x:2.5,y:4.5,z:2}}],geometry,10,8)
  .filter(p=>p.surface_ft===0).map(({covered,...plane})=>plane);
console.log(JSON.stringify([[4,4],[6,4]].map(([x,y])=>fogPointVisible(x+.5,y+.5,10,8,[],planes))));
"""
    result=subprocess.run(['node','--input-type=module','-e',script],cwd=APP,
        input=json.dumps(geometry),text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    client=json.loads(result.stdout)
    expected=[engine.grid.line_of_sight(viewer,Position(x=x,y=y)) for x,y in ((4,4),(6,4))]
    assert client==expected==[True,False]


def test_collinear_finite_cross_uses_its_whole_height_interval():
    from combat.terrain_occlusion import cross_hit
    a,b=Position(x=1,y=3,z=16),Position(x=11,y=3)
    assert cross_hit(a,b,(10,3),0,8)  # 8 ft at center, but 4 ft before leaving the parallel arm
    assert cross_hit(b,a,(10,3),0,8)
    assert not cross_hit(Position(x=1,y=1,z=16),Position(x=11,y=11),(10,10),0,8)


def test_surface_segment_checks_only_nearby_cells_and_matches_full_scan(monkeypatch):
    from combat import terrain_occlusion
    from combat.space import SurfacePoint

    far = [{'x': x, 'y': 15} for x in range(30)]
    grid = SquareGrid({'width_squares': 40, 'height_squares': 20, 'square_size_ft': 5,
        'starting_positions': {}, 'terrain_regions': [
            {'terrain_type': 'BLOCKED', 'movement_cost': 0, 'height_ft': 20,
             'cells': [*far, {'x': 4, 'y': 1}, {'x': 8, 'y': 1}, {'x': 12, 'y': 4}]},
            {'terrain_type': 'SIGHT_BLOCKED', 'movement_cost': 1, 'height_ft': 9,
             'occluder': 'centerline', 'cells': [{'x': 6, 'y': 1}, {'x': 10, 'y': 4}]},
        ]})

    def full_scan(start, end, *, physical=False, obscured_cells=()):
        from combat.sight_lines import clear, remaining_spans
        if not clear(grid,start,end,physical=physical):
            return False
        if not physical and not terrain_occlusion.roofs_visible(grid, start, end):
            return False
        cells = grid.blocked if physical else grid.blocked | grid.opaque
        for cell in cells:
            spans = remaining_spans(grid,'BLOCKED',cell) if physical else terrain_occlusion.cell_spans(grid, cell)
            if any(terrain_occlusion.cell_span_hit(start, end, cell, bottom, top)
                   for bottom, top in spans):
                return False
            if not physical and any(mode == 'centerline'
                    and terrain_occlusion.cross_hit(start, end, cell, bottom, top)
                    for mode, bottom, top in grid.occluder_spans.get(cell, ())):
                return False
        for cell in (() if physical else obscured_cells):
            bottom, top = ((cell[2] * 5, (cell[2] + 1) * 5)
                           if len(cell) == 3 else (0, None))
            if terrain_occlusion.cell_span_hit(start, end, cell[:2], bottom, top):
                return False
        return True

    segments = [
        (Position(x=1, y=1, z=8), Position(x=9, y=1), ()),
        (Position(x=1, y=1, z=8), Position(x=15, y=5), ((7, 3, 0),)),
        (SurfacePoint(Fraction(3, 2), Fraction(3, 2), 8),
         Position(x=9, y=4), ()),
    ]
    for start, end, obscured in segments:
        for physical in (False, True):
            expected = full_scan(start, end, physical=physical, obscured_cells=obscured)
            assert terrain_occlusion.segment_clear(
                grid, start, end, physical=physical, obscured_cells=obscured) == expected

    calls = []
    original = terrain_occlusion.cell_spans

    def counted(current_grid, cell):
        calls.append(cell)
        return original(current_grid, cell)

    monkeypatch.setattr(terrain_occlusion, 'cell_spans', counted)
    terrain_occlusion.segment_clear(grid, Position(x=1, y=1, z=8), Position(x=5, y=1))
    assert len(calls) < len(grid.blocked | grid.opaque) // 2


def test_twenty_foot_scenery_shadow_length_tracks_viewer_altitude():
    script = """
import {altitudeVisibilityPolygons} from './static/tabletop/fog-altitude.js';
const geometry={volumes:[{x:5,y:3,mode:'centerline',bottom_ft:0,top_ft:20}]};
console.log(JSON.stringify([20,40,80].map(altitude_ft=>{
  const floor=altitudeVisibilityPolygons([{altitude_ft,position:{x:1.5,y:3.5}}],geometry,20,8)
    .find(p=>p.surface_ft===0);
  return Math.max(...floor.shadows.flatMap(p=>p.map(([x])=>x)));
})));
"""
    result = subprocess.run(['node','--input-type=module','-e',script],cwd=APP,
        text=True,capture_output=True,timeout=30)
    assert result.returncode == 0, result.stderr
    top = json.loads(result.stdout)
    # At eye height equal to the blocker top, its shadow is unbounded. Above
    # it, the far edge follows d * H / (H - h) from the viewer.
    assert top[0] > 10000
    assert top[1] == pytest.approx(10.5)  # d=4.5 cells, 20 ft blocker, H=40
    assert top[2] == pytest.approx(7.5)   # d=4.5 cells, 20 ft blocker, H=80


def test_fog_geometry_uses_default_tree_height_when_map_omits_height():
    from combat.tabletop import normalize_map, to_battlefield
    document = normalize_map({'map_id':'default-tree-height','width_squares':8,'height_squares':8,
        'trees':[{'x':3,'y':3,'size':1,'look':'broadleaf'}]})
    grid = SquareGrid(to_battlefield(document))
    rows = [row for row in sight_geometry(grid)['volumes'] if (row['x'],row['y']) == (3,3)]
    assert rows and {row['top_ft'] for row in rows} == {30}


# Folded from test_bamboo_stands.py (SDMERGE39): every whole 3x3 block, then
# every whole 2x2 block, of painted bamboo is a stand that blocks sight.
@pytest.mark.parametrize('cells,expected_stands', [
    ([[x, y] for x in range(2, 5) for y in range(2, 5)]
     + [[x, y] for x in range(8, 10) for y in range(2, 4)] + [[0, 0], [12, 12]],
     [(2, 2, 3), (8, 2, 2)]),
    ([[x, y] for x in range(4) for y in range(4)], [(0, 0, 3)]),
], ids=['3x3+2x2+singles', '4x4patch'])
def test_bamboo_whole_blocks_are_stands_and_block_sight(cells, expected_stands):
    from combat.tabletop import BAMBOO, bamboo_stands, rasterize
    document = {"width_squares": 20, "height_squares": 20, "walls": [], "trees": [],
                "materials": [{"material": BAMBOO, "cells": cells}]}
    assert bamboo_stands(document) == expected_stands
    blocked, sight = rasterize(document)
    assert not blocked
    assert sight == {tuple(cell) for cell in cells}


# Folded from test_loslines3.py (SDMERGE39): builtin-map client fog parity.
BUILTIN_MAPS = sorted((APP / 'combat/maps').glob('*.json'))


def _builtin_disagreements(client, grid, origin, w, h):
    """Cells where the client mask and the engine's creature sight disagree.

    The one documented difference is left out: the engine lets a creature see
    a solid wall or object cell at its near face, while the client draws that
    wall as its lit edge and leaves the cell itself dark. Any other
    disagreement is a fog bug."""
    return [(x, y) for y in range(h) for x in range(w)
            if client[y][x] != grid.line_of_sight(origin, Position(x=x, y=y))
            and not (not client[y][x] and (x, y) in grid.blocked)]


@pytest.mark.parametrize('path', BUILTIN_MAPS, ids=lambda p: p.stem)
def test_builtin_client_fog_matches_engine_every_cell(path):
    from combat.tabletop import normalize_map, to_battlefield
    from tests.test_loslines2 import node
    doc = normalize_map(json.loads(path.read_text()))
    grid = SquareGrid(to_battlefield(doc))
    origin = next(Position(x=x, y=y) for y in range(grid.height) for x in range(grid.width)
                  if (x, y) not in grid.blocked | grid.opaque)
    geometry = sight_geometry(grid)
    visible = node("""
import {readFileSync} from 'node:fs';
import {blockerSegments,visibilityPolygons,fogPointVisible} from './static/tabletop/fog_polygon.js';
const {geometry,origin,w,h}=JSON.parse(readFileSync(0,'utf8'));
const ground=(geometry.volumes||[]).filter(r=>r.mode==='centerline' && r.bottom_ft<=0 && (r.top_ft==null || r.top_ft>0));
const centerlineCells=ground.map(r=>[r.x,r.y]);
const polys=visibilityPolygons([{x:origin.x+.5,y:origin.y+.5}],blockerSegments({sources:geometry.lines,centerlineCells}),w,h);
console.log(JSON.stringify(Array.from({length:h},(_,y)=>Array.from({length:w},(_,x)=>fogPointVisible(x+.5,y+.5,w,h,[],polys)))));
""", {'geometry': geometry, 'origin': origin.model_dump(), 'w': grid.width, 'h': grid.height})
    errors = _builtin_disagreements(visible, grid, origin, grid.width, grid.height)
    assert not errors, errors[:20]


# Folded from test_loslines3f2.py (SDMERGE39): occupied-screen client fog.
def _run_fog_regressions(check):
    return subprocess.run(['node', '--test',
        '--test-name-pattern=LOSLINES3F[23]:', str(check)], cwd=APP,
        text=True, capture_output=True, timeout=90)


def test_occupied_screen_production_board_fog():
    result = _run_fog_regressions(APP / 'tests/fog_mask.test.mjs')
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize('cells', [
    [(4, 4)], [(4, 4), (4, 5), (4, 6)], [(4, 4), (6, 4)],
])
def test_bound_screen_client_outward_fog_matches_server(cells):
    from tests.test_loslines2 import node
    grid = SquareGrid({'width_squares': 10, 'height_squares': 10, 'square_size_ft': 5,
        'starting_positions': {}, 'terrain_regions': [{'terrain_type': 'SIGHT_BLOCKED',
        'movement_cost': 1, 'height_ft': 10, 'cells': [{'x': x, 'y': y} for x, y in cells]}]})
    visible = node("""
import {readFileSync} from 'node:fs';
import {blockerSegments,visibilityPolygons,fogPointVisible} from './static/tabletop/fog_polygon.js';
const geometry=JSON.parse(readFileSync(0,'utf8'));
const polygons=visibilityPolygons([{x:4.5,y:4.5}],blockerSegments({sources:geometry.lines}),10,10);
console.log(JSON.stringify(Array.from({length:10},(_,y)=>Array.from({length:10},(_,x)=>
  fogPointVisible(x+.5,y+.5,10,10,[],polygons)))));
""", sight_geometry(grid))
    differences = [(x, y) for y in range(10) for x in range(10) if (x, y) not in cells
        and visible[y][x] != grid.line_of_sight(Position(x=4, y=4), Position(x=x, y=y))]
    assert not differences, differences


# Folded from test_r24_perception_integration.py (SDMERGE39): an exposed
# invisible target is seen by its owner after commit and reload.
def test_exposed_invisible_target_is_seen_by_its_owner_after_commit_and_reload(tmp_path):
    from combat.canonical import canonical_sha256
    from tests.r1i_service_support import OWNER, FOE, candidate, fixture

    def expose(bundles):
        action = next(a for a in bundles[0]["action_catalog"] if a["display_name"] == "Seed-Thorn Strike")
        action["parameters"]["typed"]["effects"] = [
            {"type": "condition", "condition": "invisible", "applies_to": "target", "expires_on": "UNTIL_REMOVED"},
            {"type": "exposed", "applies_to": "target", "benefits": "invisible", "against": "you", "expires_on": "UNTIL_REMOVED"},
        ]
        bundles[0].pop("bundle_sha256", None)
        bundles[0]["bundle_sha256"] = canonical_sha256(bundles[0])

    combat, table, mid, _, commit = fixture(tmp_path, ["TAL_VERDANT_GROWTH_SEED_THORN_STRIKE"],
        positions={OWNER: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}, bundle_transform=expose)
    commit(candidate(table, mid, "Seed-Thorn Strike", FOE))
    for current in (table, TabletopService(CombatService(combat.source_root, tmp_path), tmp_path)):
        engine = current.combat._load_session(mid).engine
        owner, target = engine.state.actors[OWNER], engine.state.actors[FOE]
        assert any(c.condition_id == "condition:typed.invisible" for c in target.conditions.values())
        before = canonical_sha256(engine.state.model_dump(mode="json"))
        assert target_knowledge.can_see(engine, owner, target)
        assert senses.sees_hidden(engine, owner, target)
        assert FOE in current.state(mid, fog=True)["fog_perception"][OWNER]["creatures"]
        assert canonical_sha256(engine.state.model_dump(mode="json")) == before
    assert combat._load_session(mid).mechanical.replay()["status"] == "PASS"


# Folded from test_tabletop_fog_blinded.py (SDMERGE39): a blinded viewer has
# no ordinary fog vision (tremorsense pinpoints a creature, not squares).
def test_blinded_viewer_has_no_ordinary_fog_vision(tmp_path):
    from tests.h49_fog_support import assert_roundtrip
    from tests.r1i_service_support import FOE, OWNER, SECOND, candidate, fixture
    combat, table, mid, send, _commit = fixture(
        tmp_path, ["RADIANCE_TAL_BLINDING_FLASH"],
        foe_talents=["tianxia.subpath.body.heaven_thunder_drum_body.feature.heaven_drum_circulation"],
        wide=True,
        positions={OWNER: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}, SECOND: {"x": 5, "y": 6}},
    )
    cid = candidate(table, mid, "10-Foot Emanation")
    pending = send(cid)
    assert pending["status"] == "REACTION_REQUIRED"
    context = pending["reaction"]["context"]
    assert context["reaction_source_id"] == "choice:needle.area_recipients"
    assert FOE in [row["id"] for row in pending["reaction"]["choice"]["options"]]
    assert send(cid, [{**context, "selection": "USE", "option_ids": [FOE]}])["status"] == "COMMITTED"
    state = table.state(mid, fog=True)
    foe = next(actor for actor in state["presentation"]["actors"] if actor["entity_id"] == FOE)
    assert any(row["condition_id"] == "condition:typed.blinded" for row in foe["conditions"])
    assert OWNER in state["fog_perception"][FOE]["creatures"]
    assert [x for x, y in state["fog_perception"][FOE]["cells"] if (x, y) != (4, 6)] == []
    assert_roundtrip(combat, tmp_path, mid)


# Folded from test_tabletop_fog_darkness.py (SDMERGE39): darkness fog matches
# the engine endpoint policy.
def test_darkness_fog_matches_engine_endpoint_policy(tmp_path, darkness_rules, capsys):
    from combat.ext.needle import cell_id
    from combat.placement_menu import CHOICE
    from tests.h49_fog_support import assert_roundtrip
    from tests.menu_identity import action_group
    from tests.r1i_service_support import FOE, OWNER, SECOND, fixture
    combat, table, mid, send, _commit = fixture(
        tmp_path, ["DARK_BASE_DARKNESS"], allies=(SECOND,), wide=True,
        positions={OWNER: {"x": 3, "y": 6}, FOE: {"x": 8, "y": 6}, SECOND: {"x": 12, "y": 6}},
    )
    state = table.state(mid)
    menu = state["menu"]
    with capsys.disabled():
        print("Darkness fog setup menu:", json.dumps({
            "actions": [{
                "label": group["label"],
                "source_definition_id": group["source_definition_id"],
                "placement_picker": group.get("placement_picker", False),
                "options": [{"keys": sorted(option), "destination": option.get("destination")}
                            for option in group["options"]],
            } for group in menu["actions"]],
            "refused": state["unavailable_reasons"],
        }, sort_keys=True), flush=True)
    darkness = action_group(menu, "DARK_BASE_DARKNESS")
    assert darkness["placement_picker"]
    assert len(darkness["options"]) == 1
    root = darkness["options"][0]
    assert root["destination"] is None
    result = send(root["candidate_id"])
    assert result["status"] == "REACTION_REQUIRED", result
    prompt = result["reaction"]
    assert prompt["context"]["reaction_source_id"] == CHOICE, prompt
    square = cell_id(Position(x=6, y=6, z=0), include_altitude=True)
    assert square in {option["id"] for option in prompt["choice"]["options"]}
    result = send(root["candidate_id"], [{
        **prompt["context"], "selection": "USE", "option_ids": [square],
    }])
    assert result["status"] == "COMMITTED", result
    perception = table.state(mid, fog=True)["fog_perception"][SECOND]
    assert FOE not in perception["creatures"]
    assert [3, 6] not in perception["cells"]
    assert [2, 6] in perception["cells"]
    assert_roundtrip(combat, tmp_path, mid)


# Folded from test_tabletop_fog_first_dawn.py (SDMERGE39): First Dawn
# suppression is used by fog, including after a cold reload.
def test_first_dawn_suppression_is_used_by_fog(tmp_path):
    from tests.h49_fog_support import assert_roundtrip, option, turn_to
    from tests.r1i_service_support import FOE, OWNER, SECOND, fixture
    first_dawn = "tianxia.talent.radiance.first_dawn_before_falsehood"
    combat, table, mid, _send, commit = fixture(
        tmp_path, [first_dawn], foe_talents=["DARK_BASE_DARKNESS"], owner_dc=1, wide=True,
        positions={OWNER: {"x": 3, "y": 6}, FOE: {"x": 8, "y": 6}, SECOND: {"x": 9, "y": 6}},
    )
    commit(option(table, mid, "First Dawn Before Falsehood")["candidate_id"])
    turn_to(table, mid, commit, FOE)
    from tests.placement_support import square_candidate
    commit(square_candidate(table, mid, "Darkness", (6, 6)))
    assert FOE in table.state(mid, fog=True)["fog_perception"][OWNER]["creatures"]
    assert [6, 6] in table.state(mid, fog=True)["fog_perception"][OWNER]["cells"]
    fresh = TabletopService(CombatService(combat.source_root, tmp_path), tmp_path)
    assert fresh.state(mid, fog=True)["fog_perception"] == table.state(mid, fog=True)["fog_perception"]
    assert_roundtrip(combat, tmp_path, mid)
