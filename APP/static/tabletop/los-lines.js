// Which squares hold something that blocks sight, and its name. tabletop supplies the SAME scenery used by
// fog_polygon and the bound height geometry. Never changes sight or targeting.
// Each cell keeps its own entries in fog memory, so an unseen change
// cannot move, add, or remove a remembered barrier. No token data is consumed.
import {blockerSegments} from './fog_polygon.js?v=loslines3';
import {wallSightCells, zoneLook} from './zones.js?v=r25x2';
import {cellRuns as connectedRuns, boundSegments, surfaceEdges} from './sight-lines.js?v=loslines3';
import {bambooGroups,bambooCulms,treeTrunks,plantBlocksSight,trunkCross,terrainBlocksSight} from './scenery-sight.js?v=loslines3';
import {sceneryHeightFt} from './map-heights.js';

const xy = c => Array.isArray(c) ? c : [c.x, c.y];

// Runs through the middle of a footprint, including bent and disconnected
// walls. Merge along its long axis without ever bridging a gap or doorway.
const cellRuns = connectedRuns;

export function sightBlockerLines(geometry = {}, zones = [], heights = {}) {
  heights ??= {};
  if (geometry.sources) {
    const lines=[];
    for(const row of geometry.sources) {
      if(row.top_ft!=null && row.top_ft<=row.bottom_ft) continue;
      const zone=zones.find(z=>wallSightCells([z]).some(c=>row.cells.some(p=>p[0]===c[0] && p[1]===c[1]))
        && (z.trigger_profile?.name || 'Wall')===row.name);
      // The server sends one structured kind with every sight source (combat/sight_lines.py); the client never
      // reads a name, a description, a shape or a look to classify it.
      const tagged={tree:'tree',object:'object',terrain:'terrain',door:'door'}[row.tag];
      const kind=tagged || (zone?'zone':'wall');
      for(const [a,b] of boundSegments(row)) lines.push({a,b,kind,name:row.name,zone_id:zone?.zone_id || ''});
    }
    for(const row of heights.volumes || []) if(row.mode==='centerline') {
      // The plus of a scenery square: its own server name and kind, so a boulder is not called a tree.
      const kind={tree:'tree',object:'object',terrain:'terrain',door:'door'}[row.tag] || 'centerline';
      for(const [a,b] of blockerSegments({centerlineCells:[[row.x,row.y]]}))
        lines.push({a,b,kind,name:row.name || 'Blocking terrain'});
    }
    for(const [a,b] of surfaceEdges(heights.roofs || [])) lines.push({a,b,kind:'roof',name:'Roof — blocks sight through its horizontal surface.'});
    return lines;
  }
  const lines = [], covered = new Set(), thin = new Set((geometry.centerlineCells || []).map(c => xy(c).join(',')));
  // Ability walls also occur in battlefield.blocked_cells. Their own name wins there.
  const dynamicKeys = new Set([...(geometry.dynamicCells || []), ...wallSightCells(zones)].map(c=>xy(c).join(',')));
  const add = (segments, kind, name='', zone_id='') => {
    for (const [a,b] of segments) if (Math.hypot(b[0]-a[0], b[1]-a[1]) > 1e-8)
      lines.push({a,b,kind,name,zone_id});
  };
  const mark = cells => cells.forEach(c => covered.add(xy(c).join(',')));
  const plus = ([x,y]) => [[[x,y+.5],[x+1,y+.5]],[[x+.5,y],[x+.5,y+1]]];
  for (const wall of geometry.walls || []) {
    const cells = wall.cells || [];
    mark(cells);
    // The server resolved what this wall is (combat/tabletop.py wall_sight_class) and its sight shape; this path
    // reads both fields, so a round boulder wall and a wall run answer the same as the bound geometry does.
    const kind = wall.sight_class === 'object' ? 'object' : 'wall';
    if (wall.occluder === 'centerline') {
      for (const cell of cells) if (!thin.has(xy(cell).join(','))) add(plus(xy(cell)), kind);
    } else if (wall.shape === 'rect' && wall.points?.length >= 2) {
      const [a,b] = wall.points, w = Math.abs(b[0]-a[0]), h = Math.abs(b[1]-a[1]);
      if (Math.min(w,h) <= 1) add(w<h
        ? [[[ (a[0]+b[0])/2, Math.min(a[1],b[1])],[(a[0]+b[0])/2,Math.max(a[1],b[1])]]]
        : [[[Math.min(a[0],b[0]),(a[1]+b[1])/2],[Math.max(a[0],b[0]),(a[1]+b[1])/2]]], kind);
      else add(blockerSegments({walls:[wall]}), kind);
    } else if (wall.shape === 'circle' && wall.points?.length >= 2) {
      const [center,edge]=wall.points, radius=Math.hypot(edge[0]-center[0],edge[1]-center[1]);
      add([[[center[0]-radius,center[1]],[center[0]+radius,center[1]]]],kind);
    } else add(blockerSegments({walls:[wall]}), kind);
  }
  for (const tree of geometry.trees || []) {
    const cells = Array.from({length:tree.size===2?4:1}, (_,i)=>[tree.x+i%(tree.size===2?2:1),tree.y+Math.floor(i/(tree.size===2?2:1))]);
    mark(cells);
    for(const p of treeTrunks(tree)) if(plantBlocksSight(p,sceneryHeightFt(tree,'tree')))
      add(trunkCross(p).map(s=>s.map(p=>p.map(n=>n/100))), cells.every(c=>thin.has(c.join(',')))?'centerline':'tree');
  }
  const plants = (ps,height) => ps.filter(p=>plantBlocksSight(p,height)).flatMap(trunkCross).map(s=>s.map(p=>p.map(n=>n/100)));
  for(const row of geometry.materials || []) if(row.material==='terrain:bamboo thicket') {
    mark(row.cells || []);
    add(plants(bambooGroups(row.cells).flatMap(g=>bambooCulms(g.x,g.y,g.size)),sceneryHeightFt(row,'material')), 'tree');
  }
  for(const row of geometry.terrain || []) if(terrainBlocksSight(row,sceneryHeightFt(row,'terrain'))) {
    mark(row.cells || []);
    if(row.look==='bamboo_clump') add(plants((row.cells || []).flatMap(([x,y])=>bambooCulms(x,y,1,true,row.rotation || 0)),sceneryHeightFt(row,'terrain')), 'tree');
    else for(const c of row.cells || []) add(cellRuns([c]),'terrain');
  }
  for (const object of geometry.objects || []) if (object.hp>0 && object.blocks) {
    mark([[object.x,object.y]]);
    // The server states the object's sight shape and kind (combat/object_rules.py sight): a default object is a
    // centre plus so its art stays readable; a door or gate reads as part of a wall line.
    const kind = object.sight_class === 'door' ? 'door' : 'object';
    add(object.occluder === 'centerline' ? plus([object.x,object.y]) : cellRuns([[object.x,object.y]]), kind);
  }
  const blocked=(geometry.blockedCells || []).filter(c=>!covered.has(xy(c).join(',')) && !thin.has(xy(c).join(',')) && !dynamicKeys.has(xy(c).join(',')));
  add(cellRuns(blocked), 'blocked');
  mark(blocked);
  add(blockerSegments({centerlineCells:(geometry.centerlineCells || []).filter(c=>!covered.has(xy(c).join(',')))}), 'centerline');
  const dynamic = new Set();
  for (const zone of zones) {
    const cells = wallSightCells([zone]);
    if (!cells.length) continue;
    cells.forEach(c=>dynamic.add(c.join(',')));
    const look = zoneLook(zone);
    mark(cells);
    add(cellRuns(cells), 'zone', look.name,zone.zone_id || '');
  }
  add(cellRuns((geometry.dynamicCells || []).filter(c=>!dynamic.has(xy(c).join(',')))), 'zone');
  // Height-bound terrain and roofs can cast shadows even when absent from
  // ground-level blockedCells. Show their physical source, not the projection.
  add(cellRuns((heights.volumes || []).filter(c=>c.mode!=='centerline' && !covered.has(xy(c).join(',')))), 'terrain');
  add(blockerSegments({centerlineCells:(heights.volumes || []).filter(c=>c.mode==='centerline' && !thin.has(xy(c).join(','))).map(xy)}), 'centerline');
  add(cellRuns(heights.roofs || []), 'roof');
  return lines;
}

// Exact segment/rectangle clipping, including endpoints on a cell boundary.
function clip(a,b,x,y) {
  let lo=0, hi=1;
  const dx=b[0]-a[0], dy=b[1]-a[1];
  for (const [p,q] of [[-dx,a[0]-x],[dx,x+1-a[0]],[-dy,a[1]-y],[dy,y+1-a[1]]]) {
    if (!p) {if(q<0) return null; continue;}
    const t=q/p;
    if (p<0) lo=Math.max(lo,t); else hi=Math.min(hi,t);
    if (lo>=hi) return null;
  }
  return [[a[0]+dx*lo,a[1]+dy*lo],[a[0]+dx*hi,a[1]+dy*hi]];
}

// What blocks sight on each square: {zone_id, kind, name}, read by the hover card and by fog memory. The scene's own
// picture of the wall, tree or thing shows where it stands; nothing is drawn from here.
export function blockerCells(lines, width, height) {
  const cells = new Map();
  for (const {a,b,kind,name,zone_id=''} of lines) {
    const label = name || ({zone:'Wall',wall:'Wall',door:'Door',tree:'Tree trunk',object:'Object',blocked:'Blocking terrain',centerline:'Blocking terrain',terrain:'Blocking terrain',roof:'Roof'}[kind])+' — blocks line of sight.';
    for (let y=Math.max(0,Math.floor(Math.min(a[1],b[1])-.001));y<Math.min(height,Math.ceil(Math.max(a[1],b[1])+.001));y++)
      for (let x=Math.max(0,Math.floor(Math.min(a[0],b[0])-.001));x<Math.min(width,Math.ceil(Math.max(a[0],b[0])+.001));x++) {
        if (!clip(a,b,x,y)) continue;
        const key=y*width+x, list=cells.get(key) || [];
        if (!list.length) cells.set(key,list);
        // The zone's id stays with the entry, so the board describes a wall once and not twice.
        if (!list.some(e=>e.name===label && e.zone_id===zone_id && e.kind===kind)) list.push({zone_id,kind,name:label});
      }
  }
  return cells;
}
