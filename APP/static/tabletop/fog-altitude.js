// What an airborne viewer sees of the ground and of each roof and wall top, from the service's bound 3D spans.
// Whatever stands from that plane up to the viewer's eyes blocks as it does for a viewer on the ground
// (fog_polygon.js); whatever is lower casts a shadow that ends behind it. No ability rules or height defaults:
// map-heights consumers already resolved the heights before this projection.

import {crossArms, fogPointVisible, segmentsAround, sightFrom, sourceSegments} from './fog_polygon.js?v=foglook3f';
import {surfaceEdges} from './sight-lines.js?v=loslines3f8';
const rectangle = (x, y) => [[x,y],[x+1,y],[x+1,y+1],[x,y+1]];

function sceneryFootprints(volumes) {
  // Cell spans are the server's per-cell sight rule. Drawing each cell or
  // centerline cross as its own shadow makes dense scenery read as a staircase
  // of grid cells. Join touching spans of the same kind and height for drawing;
  // server perception remains the authority for rules.
  const rows = (volumes || []).filter(r=>r.mode!=='line');
  const bySpan = new Map();
  for (const row of rows) {
    const key = `${row.mode ?? 'cell'}:${row.bottom_ft ?? 0}:${row.top_ft ?? ''}:${row.walk_through ? 'walk' : ''}`;
    if (!bySpan.has(key)) bySpan.set(key, []);
    bySpan.get(key).push(row);
  }
  const groups = [];
  for (const [key, spans] of bySpan) {
    const remaining = new Map(spans.map(row => [`${row.x},${row.y}`, row]));
    while (remaining.size) {
      const first = remaining.values().next().value;
      remaining.delete(`${first.x},${first.y}`);
      const cells = [first], queue = [first];
      while (queue.length) {
        const row = queue.pop();
        for (const [x,y] of [[row.x-1,row.y],[row.x+1,row.y],[row.x,row.y-1],[row.x,row.y+1]]) {
          const neighbor = remaining.get(`${x},${y}`);
          if (neighbor) { remaining.delete(`${x},${y}`); cells.push(neighbor); queue.push(neighbor); }
        }
      }
      groups.push({mode:first.mode ?? 'cell', bottom_ft:first.bottom_ft ?? 0,
        top_ft:first.top_ft ?? null, cells, walk_through:!!first.walk_through});
    }
  }
  return groups;
}

function hull(points) {
  const sorted = points.slice().sort((a,b)=>a[0]-b[0] || a[1]-b[1]);
  const cross = (a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
  const half = rows => {
    const out=[];
    for (const p of rows) {
      while (out.length>1 && cross(out.at(-2),out.at(-1),p)<=0) out.pop();
      out.push(p);
    }
    return out;
  };
  return [...half(sorted).slice(0,-1),...half(sorted.reverse()).slice(0,-1)];
}

function rectangularFootprint(cells) {
  const xs=cells.map(({x})=>x), ys=cells.map(({y})=>y);
  const width=Math.max(...xs)-Math.min(...xs)+1, height=Math.max(...ys)-Math.min(...ys)+1;
  return cells.length===width*height;
}

const inSpan = (ft, row) => row.bottom_ft<=ft && (row.top_ft==null || ft<row.top_ft);

// The sight from one point at a height on the plane at targetFt. `limits`: its squares the viewer's senses do not reach.
function planeSight(origin, eyeFt, targetFt, geometry, groups, limits, width, height) {
  const segments=[], cast=[], shadows=limits.map(([x,y])=>rectangle(x,y)), drop=eyeFt-targetFt;
  const stretch=(points,factors)=>factors.flatMap(f=>points.map(([x,y])=>[origin.x+(x-origin.x)*f,origin.y+(y-origin.y)*f]));
  // The part of the way down on which the ray passes between a span's top and its foot, or null.
  const partOf=({bottom_ft:bottom,top_ft:top})=>{
    if (!drop) return inSpan(eyeFt,{bottom_ft:bottom,top_ft:top}) ? [-1,1] : null;
    if (bottom>=eyeFt || (top!=null && top<=targetFt)) return null;
    return [top==null || top>eyeFt ? -1 : (eyeFt-top)/drop, bottom<=targetFt ? 1 : (eyeFt-bottom)/drop];
  };
  const shadowOf=(points,[after,until])=>stretch(points,[1/until,after>0 ? 1/after : 1e7*(width+height+1)]);
  const stands=([after,until])=>after<=0 && until===1;
  // Lines: the exact sight uses them as they are, an endpoint inside one's own square sees past that square's part.
  const addLines=(row,rows)=>{
    const part=partOf(row);
    if (!part) return;
    for (const segment of inSpan(eyeFt,row) ? segmentsAround(origin,rows) : rows) {
      segment.between=part;
      segments.push(segment);
      if (stands(part)) continue;
      const [a,b]=segment, [c,d,e,f]=shadowOf([a,b],part);
      const flat=Math.abs((a[0]-origin.x)*(b[1]-origin.y)-(a[1]-origin.y)*(b[0]-origin.x))<1e-9;
      const shadow=flat ? hull([c,d,e,f]) : [c,d,f,e];
      cast.push(Object.assign(shadow,{closed:true,dappled:Boolean(segment.occluderCell)}));
    }
  };
  for (const row of geometry.lines || []) addLines(row,sourceSegments(row));
  for (const group of groups) {
    const {cells,walk_through}=group, part=partOf(group);
    if (!part) continue;
    // Bound cross arms, just as the exact sampler and the server: decorative trunk/canopy circles are art.
    if (group.mode==='centerline') { addLines(group,cells.flatMap(({x,y})=>crossArms(x,y))); continue; }
    // A walk-through screen may be seen into square by square, so its squares stay apart. A rectangle has no courtyard
    // for its hull to fill; any other footprint is taken square by square too.
    const apart=walk_through || !rectangularFootprint(cells);
    if (stands(part)) {
      if (!walk_through) addLines(group,surfaceEdges(cells));
      else for (const cell of cells) addLines(group,surfaceEdges([cell]).map(edge=>Object.assign(edge,{screenCells:[[cell.x,cell.y]]})));
    } else for (const block of apart ? cells.map(cell=>[cell]) : [cells]) {
      const [{x,y}]=block;
      if (walk_through && inSpan(eyeFt,group) && Math.floor(origin.x)===x && Math.floor(origin.y)===y) continue;
      const shadow=hull(shadowOf(block.flatMap(cell=>rectangle(cell.x,cell.y)),part));
      if (walk_through && inSpan(targetFt,group)) shadow.screenCells=[[x,y]];
      shadows.push(shadow);
    }
  }
  for (const {x,y,top_ft:top} of geometry.roofs || []) {
    if (drop && top===eyeFt && origin.x>=x && origin.x<=x+1 && origin.y>=y && origin.y<=y+1) shadows.push([[0,0],[width,0],[width,height],[0,height]]);
    else if (drop && top>targetFt && top<eyeFt) shadows.push(Object.assign(stretch(rectangle(x,y),[drop/(eyeFt-top)]),{closed:true}));
  }
  const sight=sightFrom(origin,segments,width,height);
  const screens=[...sight.screenCells,...shadows.flatMap(shadow=>shadow.screenCells || [])];
  return {...sight,cast,shadows,screenCells:screens.filter(([x,y])=>
    fogPointVisible(x+.5,y+.5,width,height,[],[{...sight,raySegments:null,points:[[0,0],[width,0],[width,height],[0,height]],shadows}]))};
}

export function viewerEye(viewer) {
  const p=viewer.position || viewer;
  return viewer.altitude_ft ?? (p.z ?? 0)*5;
}

// Each entry is a visible continuous plane with shadow holes. Roof masks are
// clipped to their footprint and use roof-top rays, independently of floor
// rays: seeing a roof never reveals its interior or creatures below it.
export function altitudeVisibilityPolygons(viewers, geometry, width, height) {
  const polygons=[];
  const surfaces=new Map();
  const addSurface = (r,roof) => {
    if (!surfaces.has(r.top_ft)) surfaces.set(r.top_ft,[]);
    const clip=rectangle(r.x,r.y); clip.roof=roof;
    if (!surfaces.get(r.top_ft).some(c=>c[0][0]===r.x && c[0][1]===r.y && c.roof===roof))
      surfaces.get(r.top_ft).push(clip);
  };
  for (const r of geometry.roofs || []) addSurface(r,true);
  for (const r of geometry.volumes || []) if (r.mode!=='centerline' && r.solid && r.top_ft>0) addSurface(r,false);
  const groups=sceneryFootprints(geometry.volumes);
  for (const viewer of viewers) {
    const p=viewer.position || viewer, eye=viewerEye(viewer);
    if (eye<=0) continue;
    // Match the server's any-footprint-cell surface origins. Presentation
    // positions are cell centers; footprint width/height are integer cells.
    const w=viewer.footprint?.width_cells || 1, h=viewer.footprint?.height_cells || 1;
    for (let dy=0;dy<h;dy++) for (let dx=0;dx<w;dx++) {
      const origin={x:p.x-(w-1)/2+dx,y:p.y-(h-1)/2+dy};
      const plane=top=>{
        const limits=(geometry.limits?.[viewer.entity_id] || []).filter(row=>row[2]===top);
        // Floor seen beneath an eave must not light an unrelated roof tile, nor a lower roof a higher one.
        return {viewer:viewer.entity_id,...planeSight(origin,eye,top,geometry,groups,limits,width,height),surface_ft:top,
          covered:[...surfaces].filter(([above])=>above>top && eye>=above).flatMap(([,clips])=>clips)};
      };
      polygons.push(plane(0));
      for (const [top,clips] of surfaces) if (eye>=top) polygons.push({...plane(top),clips});
    }
  }
  return polygons;
}
