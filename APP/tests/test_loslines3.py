"""Builtin map fog parity: the browser fog mask against the engine's creature sight.

All browser-independent; no live models. The existing LOSLINES browser script
remains opt-in for the lead's visual acceptance outside the sandbox.
"""
import json
from pathlib import Path

import pytest

from combat.gate2_grid import SquareGrid
from combat.gate2_runtime_models import Position
from combat.tabletop import normalize_map, to_battlefield
from combat.terrain_occlusion import sight_geometry
from tests.test_loslines2 import node

APP = Path(__file__).resolve().parents[1]
MAPS = sorted((APP/'combat/maps').glob('*.json'))


def disagreements(client,grid,origin,w,h):
    """Cells where the client mask and the engine's creature sight disagree.

    The one documented difference is left out (MAINREDMISC7F2, a9c5bebe1; static/tabletop/fog_polygon.js header,
    pinned by tests/test_loslines3f8.py): the engine lets a creature see a solid wall or object cell at its near face
    (combat/sight_lines.py near_endpoint), while the client draws that wall as its lit edge and leaves the cell itself
    dark. Any other disagreement -- a lit cell the engine hides, or a dark cell that is not solid -- is a fog bug."""
    return [(x,y) for y in range(h) for x in range(w)
            if client[y][x]!=grid.line_of_sight(origin,Position(x=x,y=y))
            and not (not client[y][x] and (x,y) in grid.blocked)]


@pytest.mark.parametrize('path',MAPS,ids=lambda p:p.stem)
def test_builtin_client_fog_matches_engine_every_cell(path):
    doc=normalize_map(json.loads(path.read_text()))
    grid=SquareGrid(to_battlefield(doc))
    origin=next(Position(x=x,y=y) for y in range(grid.height) for x in range(grid.width)
                if (x,y) not in grid.blocked|grid.opaque)
    geometry=sight_geometry(grid)
    visible=node("""
import {readFileSync} from 'node:fs';
import {blockerSegments,visibilityPolygons,fogPointVisible} from './static/tabletop/fog_polygon.js';
const {geometry,origin,w,h}=JSON.parse(readFileSync(0,'utf8'));
// The board's own bound-fog inputs (static/tabletop/tabletop.js fogGeometry): the centre plus of every scenery
// square travels as a centerline volume, not as a line source, so the client needs both to match the engine.
const ground=(geometry.volumes||[]).filter(r=>r.mode==='centerline' && r.bottom_ft<=0 && (r.top_ft==null || r.top_ft>0));
const centerlineCells=ground.map(r=>[r.x,r.y]);
const polys=visibilityPolygons([{x:origin.x+.5,y:origin.y+.5}],blockerSegments({sources:geometry.lines,centerlineCells}),w,h);
console.log(JSON.stringify(Array.from({length:h},(_,y)=>Array.from({length:w},(_,x)=>fogPointVisible(x+.5,y+.5,w,h,[],polys)))));
""",{'geometry':geometry,'origin':origin.model_dump(),'w':grid.width,'h':grid.height})
    errors=disagreements(visible,grid,origin,grid.width,grid.height)
    assert not errors,errors[:20]


