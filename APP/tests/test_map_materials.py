"""Painting a tabletop map with materials (owner 2026-09-28: "id like a map editor mode so i can make maps with the
materials and save them"; ruling: look and rules). combat/tabletop.py normalize_map / to_battlefield, combat/zones.py
map_zones.

Map ground drawn as shapes ("features", MAPPARTIAL1, owner 2026-11-13): a square counts as a kind of terrain when MORE
than half of it is that terrain. Rule cases, Sunken Marsh (the re-authored proof), and the generic checks over every
shipped map."""

import json
import os
from pathlib import Path

import pytest

from combat import tabletop, zones
from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.gate2_grid import SquareGrid
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import Position
from combat.gate4_engine import Gate4ControllerEngine
from combat.sight_lines import clear
from combat.tabletop import normalize_map, rasterize, to_battlefield
from tests.test_zones import OWNER, SHEET

ROOT = Path(__file__).resolve().parents[1]
MAPS = sorted((ROOT / "combat/maps").glob("*.json"))
MARSH = ROOT / "combat/maps/builtin-realm-sunken-marsh.json"


def _map() -> dict:
    return normalize_map({
        "display_name": "Glass Court", "width_squares": 20, "height_squares": 14,
        "materials": [
            {"material": "floor:grass", "cells": [[1, 1], [2, 1], [3, 1]]},
            {"material": "floor:marble", "cells": [[3, 1], [4, 1]]},              # (3, 1) is marble now
            {"material": "terrain:shattered glass terrain", "cells": [[8, 6], [9, 6], [10, 6], [99, 99]]},
            {"material": "terrain:no such terrain", "cells": [[5, 5]]},
            {"material": "floor:not-a-style", "cells": [[6, 6]]},
        ],
        "terrain_numbers": {"save_dc": 15, "pb": 3},
        "starts": {"team1": [[3, 6]], "team2": [[14, 6]]},
    })


def test_a_map_keeps_known_materials_one_floor_and_one_terrain_per_square():
    document = _map()
    assert document["materials"] == [
        {"material": "floor:grass", "cells": [[1, 1], [2, 1]]},
        {"material": "floor:marble", "cells": [[3, 1], [4, 1]]},
        {"material": "terrain:shattered glass terrain", "cells": [[8, 6], [9, 6], [10, 6]]},
    ]
    assert document["terrain_numbers"] == {"save_dc": 15, "pb": 3}
    arena = to_battlefield(document)
    assert arena["map_terrain"] == [{"terrain": "shattered glass terrain", "cells": [[8, 6], [9, 6], [10, 6]],
                                    "natural_haze": False, "save_dc": 15, "pb": 3}]
    assert arena["tabletop"]["floors"] == [{"style": "grass", "cells": [[1, 1], [2, 1]]}, {"style": "marble", "cells": [[3, 1], [4, 1]]}]


def test_painted_terrain_is_part_of_the_fight_from_its_start_and_works_for_everyone():
    arena = to_battlefield(_map())
    bundle = compile_character(SHEET, actor_id=OWNER)
    engine = Gate4ControllerEngine(ROOT, match_seed="MAPTERRAIN", typed_bundles=(bundle,), battlefield=arena,
                                   roster_setup={"primary_actor_ids": [OWNER, AN], "team_by_actor": {OWNER: "team:a", AN: "team:b"},
                                                 "starting_positions": {OWNER: {"x": 3, "y": 6}, AN: {"x": 14, "y": 6}}})
    [zone] = zones.typed_zones(engine)
    assert zone.owner_id == zones.MAP_OWNER and zone.trigger_profile["name"] == "Shattered Glass Terrain"
    me, foe = engine.state.actors[OWNER], engine.state.actors[AN]
    assert (9, 6) in zones.difficult_cells(engine, me) and (9, 6) in zones.difficult_cells(engine, foe)  # no side
    hp = foe.current_hp
    start, foe.position = foe.position, Position(x=9, y=6)
    zones.on_moved(engine, foe, start, foe.position)  # moving through Shattered Glass: the map's PB 3 slashing
    assert foe.current_hp == hp - 3


def _grove() -> dict:
    return normalize_map({
        "display_name": "Bamboo Grove", "width_squares": 20, "height_squares": 14, "display": {"blend": 0.6},
        "trees": [{"x": 5, "y": 5, "size": 1, "seed": 7}, {"x": 10, "y": 3, "size": 2}, {"x": 19, "y": 13, "size": 2}, {"x": "no"}],
        "materials": [{"material": "terrain:bamboo thicket", "cells": [[12, 8], [13, 8]]}],
        "starts": {"team1": [[3, 6]], "team2": [[14, 6]]},
    })


def test_trees_block_with_their_trunks_and_the_table_draws_them_with_blended_floors():
    """Owner 2026-09-28: "trees as an option both bamboo patches and larger trees", "a way to blend the different
    terrains together"."""
    document = _grove()
    assert [(tree["x"], tree["y"], tree["size"]) for tree in document["trees"]] == [(5, 5, 1), (10, 3, 2)]  # the 2x2 at the corner would leave the map
    assert document["display"]["blend"] == 0.6 and normalize_map({"display_name": "Old"})["display"]["blend"] == 0.0
    arena = to_battlefield(document)
    solid = [region for region in arena["terrain_regions"] if region["terrain_type"] == "BLOCKED"]
    assert {(cell["x"], cell["y"]) for region in solid for cell in region["cells"]} == {(5, 5), (10, 3), (11, 3), (10, 4), (11, 4)}
    # Sight uses the bound trunk segments, not just a per-region mode stamp.
    grid = SquareGrid(arena)
    trunks = {tuple(row['cells']): row for row in grid.sight_line_sources if row['tag'] == 'tree'}
    small = trunks[((5, 5),)]
    great = trunks[((10, 3), (10, 4), (11, 3), (11, 4))]
    assert (small['scale'], small['segments']) == (100, [((500, 550), (600, 550)), ((550, 500), (550, 600))])
    assert (great['scale'], great['segments']) == (100, [((1000, 400), (1200, 400)), ((1100, 300), (1100, 500))])

    # Short trees have movement footprints but no sight-blocking stems, so their
    # region deliberately has no occluder stamp (0477c3f91c).
    short = normalize_map({'width_squares': 20, 'height_squares': 14,
                           'trees': [{'x': 5, 'y': 5, 'height_ft': 4}]})
    short_arena = to_battlefield(short)
    [short_region] = [r for r in short_arena['terrain_regions'] if r['terrain_type'] == 'BLOCKED']
    assert 'occluder' not in short_region
    short_grid = SquareGrid(short_arena)
    assert (5, 5) in short_grid.blocked
    assert not any(row['segments'] for row in short_grid.sight_line_sources if (5, 5) in row['cells'])
    assert clear(short_grid, Position(x=4, y=5), Position(x=6, y=5))
    assert arena["tabletop"]["display"]["blend_pct"] == 60
    assert [(tree["x"], tree["y"], tree["size"]) for tree in arena["tabletop"]["trees"]] == [(5, 5, 1), (10, 3, 2)]


def test_bamboo_is_difficult_for_everyone_and_lightly_obscured():
    arena = to_battlefield(_grove())
    engine = Gate4ControllerEngine(ROOT, match_seed="BAMBOO", typed_bundles=(compile_character(SHEET, actor_id=OWNER),), battlefield=arena,
                                   roster_setup={"primary_actor_ids": [OWNER, AN], "team_by_actor": {OWNER: "team:a", AN: "team:b"},
                                                 "starting_positions": {OWNER: {"x": 3, "y": 6}, AN: {"x": 14, "y": 6}}})
    [zone] = zones.typed_zones(engine)
    assert zone.trigger_profile["name"] == "Bamboo Thicket" and zone.trigger_profile["obscured"] == "light"
    for actor in (engine.state.actors[OWNER], engine.state.actors[AN]):
        assert (12, 8) in zones.difficult_cells(engine, actor)


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _shape_map(features):
    return normalize_map({"map_id": "partial", "display_name": "Partial", "width_squares": 6, "height_squares": 6,
                          "features": features})


def _cells(document, kind):
    return {tuple(cell) for row in document["terrain"] if row["type"] == kind for cell in row["cells"]}


def _floor(document, style):
    return {tuple(cell) for row in document["materials"] if row["material"] == "floor:" + style for cell in row["cells"]}


def test_more_than_half_counts_and_exactly_half_does_not():
    water = {"floor": "shallows", "terrain": "DIFFICULT"}
    assert _cells(_shape_map([{**water, "area": _box(0, 0, 0.51, 1)}]), "DIFFICULT") == {(0, 0)}
    half = _shape_map([{**water, "area": _box(0, 0, 0.5, 1)}])
    assert _cells(half, "DIFFICULT") == set() and _floor(half, "shallows") == set()
    # A band: 1 wide along y = 2.5 from x 0.5 to 5.5 with round ends covers row 2 (each end square is 0.5 + a
    # quarter circle = 89%); the same band centred on a grid line (y = 3) covers rows 2 and 3 exactly half each.
    assert _cells(_shape_map([{**water, "path": [[0.5, 2.5], [5.5, 2.5]], "width": 1}]), "DIFFICULT") == {(x, 2) for x in range(6)}
    assert _cells(_shape_map([{**water, "path": [[0, 3], [6, 3]], "width": 1}]), "DIFFICULT") == set()
    assert _cells(_shape_map([{**water, "path": [[0, 3], [6, 3]], "width": 1.2}]), "DIFFICULT") == {(x, y) for x in range(6) for y in (2, 3)}


def test_two_shapes_of_one_kind_add_up_per_kind_not_per_shape():
    water = {"floor": "shallows", "terrain": "DIFFICULT"}
    one = [{**water, "area": _box(0, 0, 0.3, 1)}]
    two = one + [{**water, "area": _box(0.6, 0, 0.9, 1)}]
    assert _cells(_shape_map(one), "DIFFICULT") == set()
    assert _cells(_shape_map(two), "DIFFICULT") == {(0, 0)}
    assert tabletop.map_warnings(_shape_map(two)) == []  # together they rule the square, so neither is a drawn lie
    assert tabletop.map_warnings(_shape_map(one))  # alone it is drawn but rules nothing


def test_a_later_boardwalk_cuts_the_water_under_it():
    water = {"floor": "shallows", "terrain": "DIFFICULT", "area": _box(0, 0, 6, 6)}
    document = _shape_map([water, {"floor": "wood", "area": _box(0, 2, 6, 3)}, {"floor": "wood", "area": _box(0, 4, 6, 4.6)}])
    rows = {y for _, y in _cells(document, "DIFFICULT")}
    assert rows == {0, 1, 3, 5}  # row 4 is 60% boardwalk, so only 40% water
    assert _floor(document, "wood") == {(x, y) for x in range(6) for y in (2, 4)}
    assert all(row.get("from_features") for row in document["terrain"])
    # The order matters: water drawn after the boardwalk covers it again.
    assert _cells(_shape_map([{"floor": "wood", "area": _box(0, 2, 6, 3)}, water]), "DIFFICULT") == {(x, y) for x in range(6) for y in range(6)}


def test_features_round_trip_and_a_map_without_them_is_unchanged(tmp_path):
    marsh = normalize_map(json.loads(MARSH.read_text(encoding="utf-8")))
    assert normalize_map(marsh) == marsh  # the editor saves the expanded rows back; they are made again, identically
    assert [row.get("path") or row.get("area") for row in marsh["features"]][0][0] == [21.49, 0.0]
    plain = normalize_map({"map_id": "plain", "display_name": "Plain", "width_squares": 6, "height_squares": 6,
                           "terrain": [{"type": "DIFFICULT", "cells": [[1, 1]]}],
                           "materials": [{"material": "floor:wood", "cells": [[2, 2]]}]})
    assert "features" not in plain
    assert plain["terrain"][0]["cells"] == [[1, 1]] and "from_features" not in plain["terrain"][0]
    assert plain["materials"] == [{"material": "floor:wood", "cells": [[2, 2]]}]
    section = to_battlefield(marsh)["tabletop"]
    assert all(isinstance(v, int) for f in section["features"] for p in f.get("path") or f["area"] for v in p)
    canonical_sha256(to_battlefield(marsh))  # a sealed arena holds no floats

    # Saved authored wood remains underneath the partial shape, including after removing it.
    store = tabletop.TabletopMapStore(tmp_path / "maps")
    source = {"map_id": "overlap", "width_squares": 6, "height_squares": 6,
              "materials": [{"material": "floor:wood", "cells": [[0, 0]]}],
              "features": [{"floor": "shallows", "terrain": "DIFFICULT", "area": _box(0, 0, 0.6, 1)}]}
    store.save(source)
    loaded = store.get("overlap")
    assert _floor(loaded, "wood") == {(0, 0)}
    assert _floor(loaded, "shallows") == {(0, 0)}
    assert normalize_map(loaded)["materials"] == loaded["materials"]
    floors = to_battlefield(loaded)["tabletop"]["floors"]
    assert [row["style"] for row in floors] == ["wood", "shallows"]
    store.save({**loaded, "features": []})
    assert _floor(store.get("overlap"), "wood") == {(0, 0)}

    # A thousandth beyond half must remain beyond half in the sealed picture.
    edge = _shape_map([{"floor": "shallows", "terrain": "DIFFICULT", "area": _box(0, 0, 0.504, 1)}])
    sealed = to_battlefield(edge)["tabletop"]
    assert (0, 0) in _cells(edge, "DIFFICULT")
    assert sealed["features"][0]["area"][1][0] / sealed["feature_scale"] == 0.504
    canonical_sha256(to_battlefield(edge))
    assert tabletop.battlefield_as_map(to_battlefield(edge))["features"][0]["area"] == edge["features"][0]["area"]
    # Reopening the sealed arena in the editor keeps the feature's floor row flagged, so normalize_map
    # remakes it instead of leaving a duplicate unflagged row beside the regenerated one.
    reopened = tabletop.battlefield_as_map(to_battlefield(edge))
    shallows = [row for row in reopened["materials"] if row["material"] == "floor:shallows"]
    assert len(shallows) == 1 and shallows[0].get("from_features") is True


def test_sunken_marsh_has_no_dry_crossing_except_on_the_boardwalks():
    marsh = normalize_map(json.loads(MARSH.read_text(encoding="utf-8")))
    width, height = marsh["width_squares"], marsh["height_squares"]
    blocked, _ = rasterize(marsh)
    water = _cells(marsh, "DIFFICULT")
    boardwalk = {tuple(c) for row in marsh["materials"] if row["material"] == "floor:wood" and row.get("from_features")
                 for c in row["cells"]}
    channel = next(f for f in marsh["features"] if "path" in f)
    assert channel["terrain"] == "DIFFICULT" and len(channel["path"]) > 20  # one winding path, not straight strips
    assert len([f for f in marsh["features"] if "area" in f and f.get("terrain") == "DIFFICULT"]) == 4  # ponds

    def reaches_east(closed):
        seen = {(0, y) for y in range(height) if (0, y) not in closed}
        pending = list(seen)
        while pending:
            x, y = pending.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):  # diagonal steps too: no corner-to-corner gap at a bend
                    cell = (x + dx, y + dy)
                    if 0 <= cell[0] < width and 0 <= cell[1] < height and cell not in closed and cell not in seen:
                        seen.add(cell)
                        pending.append(cell)
        return any(x == width - 1 for x, _ in seen)

    assert not reaches_east(blocked | water | boardwalk), "a dry way across the channel that is not a boardwalk"
    assert reaches_east(blocked | water), "the boardwalks cross the channel"
    for y0 in (3, 14, 27):  # each of the three boardwalks alone is a dry crossing
        others = {cell for cell in boardwalk if not y0 <= cell[1] <= y0 + 1}
        assert reaches_east(blocked | water | others), f"the boardwalk at row {y0} crosses"
    assert not water & blocked


@pytest.mark.parametrize("path", MAPS, ids=lambda path: path.stem)
def test_every_shipped_map_passes_the_generic_checks(path):
    """Every feature counts for at least one square; no wall covers no square; no terrain or zone square is on a
    blocked square (MAPSURVEY1 #5, #6). The editor shows the same warnings; a map with them still loads."""
    document = normalize_map(json.loads(path.read_text(encoding="utf-8")))
    assert tabletop.map_warnings(document) == []


def test_the_generic_checks_catch_each_problem():
    document = normalize_map({
        "map_id": "bad", "display_name": "Bad", "width_squares": 6, "height_squares": 6,
        "walls": [{"id": "pebble", "shape": "circle", "points": [[2, 2], [2.6, 2]]},
                  {"id": "block", "shape": "rect", "points": [[4, 4], [5, 5]]}],
        "terrain": [{"type": "DIFFICULT", "cells": [[4, 4]]}],
        "features": [{"floor": "shallows", "terrain": "DIFFICULT", "area": _box(0, 0, 0.4, 1)}]})
    warnings = " ".join(tabletop.map_warnings(document))
    assert "Feature 1 (Difficult)" in warnings and "Wall starting at (3, 3) covers no square" in warnings
    assert "Difficult lies on 1 blocked" in warnings
    assert "DIFFICULT" not in warnings and "pebble" not in warnings
@pytest.mark.skipif(os.environ.get("CF_REMEMBERED_GROUND_BROWSER") != "1",
                    reason="lead must set CF_REMEMBERED_GROUND_BROWSER=1 outside the sandbox")
def test_uploaded_map_features_remembered_ground_pixels():
    """Moved from test_remembered_ground_browser.py (TESTCUT14 deleted that file on
    main; MAPPARTIAL1RB5 keeps this branch's added check in this existing file).
    Lead-only native canvas/PNG verification; never launch a GUI in the lane sandbox."""
    import functools
    import threading
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    from playwright.sync_api import sync_playwright

    static = Path(__file__).resolve().parents[2] / "APP/static"

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(static)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
            try:
                page = browser.new_page()
                base = f"http://127.0.0.1:{server.server_port}"
                page.goto(base + "/tabletop/tabletop.css")
                page.set_content(f'<link rel="stylesheet" href="{base}/themes.css">'
                                 f'<link rel="stylesheet" href="{base}/tabletop/tabletop.css">'
                                 '<body class="tt-app"><div id="host"></div></body>')
                uploaded = page.evaluate("""async base => {
                  const {createBoard} = await import(base + '/tabletop/board.js');
                  const host = document.createElement('div'); document.body.appendChild(host);
                  const board = createBoard(host);
                  const source = document.createElement('canvas'); source.width=4; source.height=2;
                  const src = source.getContext('2d'); src.fillStyle='#ef39c0'; src.fillRect(0,0,4,2);
                  const background = {url: source.toDataURL(), fit:'stretch', seed:1};
                  const map = {width:4,height:2,walls:[],trees:[],display:{},background,
                    cells:{blocked:[],cover:[],hazard:[],difficult:[],sightGhost:[]},ruleTerrain:[]};
                  const water = {floor:'shallows',terrain:'DIFFICULT',look:'roots',
                    area:[[0,0],[3,0],[3,2],[0,2]]};
                  const walk = {floor:'wood',area:[[1,0],[2,0],[2,2],[1,2]]};
                  const pixels = async record => {
                    const image = new Image(); image.src=record.swatch; await image.decode();
                    const c=document.createElement('canvas'); c.width=c.height=16;
                    const ctx=c.getContext('2d'); ctx.drawImage(image,0,0);
                    return Array.from(ctx.getImageData(0,0,16,16).data);
                  };
                  board.setMap({...map,features:[water,walk]});
                  await board.element.querySelector('.tt-bg-image').decode();
                  const canvas=board.element.querySelector('.tt-bg-floor');
                  const visible=!canvas.hidden && canvas.previousElementSibling.classList.contains('tt-bg-image');
                  const waterRecord=board.floorRecordAt(0,0), walkRecord=board.floorRecordAt(1,0), bareRecord=board.floorRecordAt(3,0);
                  const waterPixels=await pixels(waterRecord), walkPixels=await pixels(walkRecord), barePixels=await pixels(bareRecord);
                  const scatter=!!board.element.querySelector('mask polygon');
                  board.setMap({...map,features:[water]});
                  const withoutWalk=await pixels(board.floorRecordAt(1,0));
                  board.setMap({...map,features:[]});
                  const hidden=canvas.hidden;
                  board.setRemembered({cells:{1:{floor:walkRecord,terrain:[],zones:[],tokens:[],objects:[]}},ghosts:[1],changed:[1],width:4});
                  const frozen=await pixels({swatch:board.element.querySelector('.tt-remembered-floor').getAttribute('href')});
                  return {visible,scatter,hidden,water:JSON.stringify(waterPixels)!==JSON.stringify(barePixels),
                    walk:JSON.stringify(walkPixels)!==JSON.stringify(withoutWalk),
                    frozen:JSON.stringify(frozen)===JSON.stringify(walkPixels)};
                }""", base)
                print("UPLOADED FEATURE RESULT", uploaded)
                assert all(uploaded.values())
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
