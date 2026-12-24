// Turns the table's map (rule names and squares) into what scene.js paints: grounds, props, walls, cliffs and roofs.
// Which picture a rule name stands for is in catalog.json (`aka`); this file only says where things go.
import {detectRoofRegions, roofSettings} from "../tabletop/roof-regions.js?v=rel6-2";
import {wallPieces} from "../tabletop/wall-openings.js?v=sol195";
import {wallHeightFt} from "../tabletop/map-heights.js";

export function names(rows) {
  const by = new Map();
  for (const row of rows) for (const name of row.aka || []) by.set(name, row);
  for (const row of rows) by.set(row.id, row);
  return by;
}
const random = (x, y, k = 0) => { const v = Math.sin(x * 127.1 + y * 311.7 + k * 74.7) * 43758.5453; return v - Math.floor(v); };
const at = cell => Array.isArray(cell) ? [cell[0], cell[1]] : [cell.x, cell.y];
const pick = (list, r) => list[Math.floor(r * list.length)];

// Kinds of tree that stand for one rule name, so a wood is never one tree over and over.
const WOODS = {broadleaf: ["broadleaf", "oak", "beech", "broadleaf", "camphor", "young_tree"], pine: ["pine", "fir", "tall_pine", "high_fir", "cedar"], maple: ["maple", "red_maple", "golden_maple"], snowy_pine: ["snowy_fir", "snowy_cedar", "snowy_fir"], cherry: ["cherry", "cherry", "peach_tree"], dead: ["dead_tree", "bare_young_tree"]};
// Marks that lie in the ground itself.
const PATCHES = {cracked_earth: "cracked_mud", fissure: "cracked_mud", scorch_crater: "burned", raked_gravel: "raked_sand", dune_ripples: "dunes", sand_drift: "dunes", footprints: "trampled_mud", snow_drift: "drifted_snow"};
// Painted map terrain that is ground, not an effect.
const TERRAIN = {water: "stream", mud: "mud", ice: "ice", frost: "thin_snow", sand: "sand", ash: "ash_field", stone: "great_blocks", rubble: "scree", grave: "grave_earth", cracked: "cracked_mud", bamboo: "bamboo_litter", thorns: "forest_mud", vines: "moss"};
export const BAKED = new Set(Object.keys(TERRAIN));
const GROWN = {bamboo: ["bamboo", .62, .52], thorns: ["briar", .6, .8], vines: ["creeper", .6, .8], rubble: ["stones", .3, .8], grave: ["bones", .06, .7]};
const PAVED = /^(stone|tile|wood)_floor$/;   // a floor someone laid, unlike a forest floor
const MASS = {jade_marble: "jade_floor", log_wall: "bark_floor", bone_wall: "flesh"}, GREW = /^(log|bone)_wall$/;   // what a thick wall of that look is made of; those that grew, not built
const HOUSE = {red_palace: "red_tiles", white_plaster: "grey_tiles", timber_lattice: "thatch", grey_brick: "grey_tiles", rammed_earth: "reed_thatch"};
export const lightOf = map => { const time = map.ambient?.time_of_day; return ["dawn", "day", "dusk", "night", "underground"].includes(time) ? time : "day"; };

export function sceneMap(map, catalog, terrainZones = []) {
  const {width, height} = map, ground = names(catalog.ground), props = names(catalog.props), walls = names(catalog.walls), roofs = names(catalog.roofs);
  const features = [], out = [], strips = [], masses = [], base = ground.get(map.background?.style) || ground.get("flagstones");
  const put = (id, x, y, more = {}) => { const p = props.get(id); if (p) out.push({id: p.id, x, y, variant: Math.floor(random(x, y, 1) * 9), rot: random(x, y, 2) * 360, ...more}); return p; };
  const spread = (id, cells, share, scale) => cells.forEach(([x, y]) => { if (random(x, y, 3) < share) put(id, x + .5 + (random(x, y, 4) - .5) * .6, y + .5 + (random(x, y, 5) - .5) * .6, {scale: scale * (.8 + random(x, y, 6) * .4)}); });

  for (const row of map.floors || []) if (!row.from_features && ground.has(row.style)) features.push({look: ground.get(row.style).id, cells: row.cells.map(at)});
  for (const zone of terrainZones) {
    if (TERRAIN[zone.material]) features.push({look: TERRAIN[zone.material], cells: zone.cells});
    if (GROWN[zone.material]) spread(GROWN[zone.material][0], zone.cells, ...GROWN[zone.material].slice(1));
  }

  const laid = f => PAVED.test(ground.get(f.look).family);
  features.sort((a, b) => laid(a) - laid(b));   // painted squares: planks and paving lie over water and soil
  // Drawn shapes lie on each other in their own order, as the rules read them.
  for (const row of map.features || []) if (ground.has(row.floor)) features.push({look: ground.get(row.floor).id, ...(row.path ? {path: row.path, width: row.width} : {area: row.area})});

  const rock = map.ambient?.time_of_day === "underground" ? "dark_rock" : /^red_/.test(base.id) ? "red_earth" : base.family === "sand" && base.id !== "ash_field" ? "red_sand" : /snow|ice/.test(base.id) ? "thin_snow" : /cave|dark_rock|ash|burned|volcan/.test(base.id) ? "dark_rock" : "rock";
  // Walls: a thin or one-square wall is a strip of masonry along its middle, a thick one a mass.
  const taken = new Map(), rocks = [], stone = PAVED.test(base.family);
  const rects = [];
  for (const wall of map.walls || []) if (!wall.from_props) for (const piece of wallPieces(wall, map.openings || [])) {
    const p = piece.points, look = wall.look || (stone ? "grey_brick" : "ruined_stone"), ft = wallHeightFt(wall);
    if (piece.shape === "circle") {
      const [cx, cy] = p[0], r = Math.hypot(p[1][0] - cx, p[1][1] - cy);
      if (r > 1.3) masses.push({kind: look === "rock_cliff" || !stone ? "rock" : "built", look: look === "rock_cliff" || !stone ? "rock" : "great_blocks", circle: [cx, cy, r], high: Math.min(ft / 5, 3)});
      else { const id = look === "rock_cliff" || !stone ? "mossy_boulder" : look === "red_palace" ? "red_pillar" : "pillar", q = props.get(id); if (q) put(id, cx, cy, {scale: r * 2.1 / Math.max(q.w, q.h), ...(id === "mossy_boulder" ? {} : {rot: 0})}); }
    } else if (piece.shape === "rect") {
      const [x0, x1] = [p[0][0], p[1][0]].sort((a, b) => a - b), [y0, y1] = [p[0][1], p[1][1]].sort((a, b) => a - b), w = x1 - x0, h = y1 - y0;
      if (!piece.filled) { const c = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]; for (let i = 0; i < 4; i++) strips.push({look, from: c[i], to: c[i + 1]}); }
      else if (look === "rock_cliff" || (Math.min(w, h) > 1.5 && !HOUSE[look])) rects.push({look, x0, y0, x1, y1, ft});
      else if (Math.min(w, h) > 1.5) { const cells = squares(x0, y0, x1, y1); masses.push({kind: "roof", look: HOUSE[look], cells, base: Math.min(ft / 5, 2.4), high: 1.6}); }
      else rects.push({look, x0, y0, x1, y1, ft, strip: true});
    } else if (piece.shape === "area") {   // an outline at the map's edge runs on beyond it
      const out = (v, limit) => v <= 0 ? -3 : v >= limit ? limit + 3 : v, natural = look === "rock_cliff" || !stone && !wall.look, grew = GREW.test(look);
      masses.push({kind: natural || grew ? "rock" : "built", look: natural ? rock : MASS[look] || "great_blocks", outline: p.map(([x, y]) => [out(x, width), out(y, height)]), high: Math.min(ft / 5, 3.2)});
    } else for (let i = 1; i < p.length; i++) strips.push({look, from: p[i - 1], to: p[i]});
  }
  for (const r of rects) for (const c of squares(r.x0, r.y0, r.x1, r.y1)) taken.set(c.join(), r);
  for (const r of rects) {
    if (!r.strip) { rocks.push(r); continue; }
    const wide = r.x1 - r.x0 >= r.y1 - r.y0, cx = (r.x0 + r.x1) / 2, cy = (r.y0 + r.y1) / 2, reach = side => {   // run on into the middle of a wall that meets the end
      const cell = wide ? [Math.floor(side < 0 ? r.x0 - .5 : r.x1 + .5), Math.floor(cy)] : [Math.floor(cx), Math.floor(side < 0 ? r.y0 - .5 : r.y1 + .5)], other = taken.get(cell.join());
      return other && other !== r ? .5 : 0;
    };
    strips.push({look: r.look, from: wide ? [r.x0 - reach(-1), cy] : [cx, r.y0 - reach(-1)], to: wide ? [r.x1 + reach(1), cy] : [cx, r.y1 + reach(1)]});
  }
  // Cliff pieces that touch are one cliff.
  for (const list of joined(rocks.map(r => ({...r, cells: squares(r.x0, r.y0, r.x1, r.y1)})))) {
    const {look, ft} = list[0], natural = look === "rock_cliff" || (!list[0].look || look === "ruined_stone") && !stone;
    masses.push({kind: natural ? "rock" : "built", look: natural ? rock : MASS[look] || "great_blocks", cells: list.flatMap(r => r.cells), high: Math.min(Math.max(...list.map(r => r.ft)) / 5, 3.2)});
  }

  for (const tree of map.trees || []) if (!tree.from_props) {
    const size = tree.size === 2 ? 2 : 1, x = tree.x + size / 2, y = tree.y + size / 2, id = pick(WOODS[tree.look || "broadleaf"] || [tree.look], random(tree.x, tree.y, 7));
    put(id, x, y, {scale: size === 2 ? 1.15 + random(x, y, 8) * .25 : (tree.look === "ancient" ? .72 : .74) + random(x, y, 8) * .26});
  }
  for (const {id, x, y, ...row} of map.props || []) put(id, x, y, row);
  for (const row of map.materials || []) if (/bamboo/.test(row.material)) { const cells = row.cells.map(at); features.push({look: "bamboo_litter", cells}); spread("bamboo", cells, .62, .52); }
  for (const row of map.ruleTerrain || []) {
    const cells = (row.cells || []).map(at), cover = row.type === "SIMPLE_COVER";
    if (row.type === "WATER" && !row.from_features) features.push({look: "stream", cells});
    if (row.from_props || (row.type !== "DIFFICULT" && !cover)) continue;
    if (PATCHES[row.look]) { features.push({look: PATCHES[row.look], cells}); continue; }
    const id = row.look || (cover ? "mossy_boulder" : base.family === "grass" || base.family === "forest_floor" ? "weeds" : "stones"), p = props.get(id);
    if (!p) continue;
    for (const [x, y] of cells) if (cover || random(x, y, 3) < (row.look ? .7 : .3))
      put(id, x + .5 + (cover ? 0 : random(x, y, 4) - .5) * .5, y + .5 + (cover ? 0 : random(x, y, 5) - .5) * .5, {scale: p.canopy ? .5 : 1.2 / Math.max(p.w, p.h, 1.2) * (.92 + random(x, y, 6) * .2), ...(row.rotation != null || p.kind === "furniture" || p.kind === "object" ? {rot: row.rotation || 0} : {})});
  }

  // Rock the arena knows only as squares: regions with a height, and blocked squares nothing else stands on.
  const filled = new Set([...taken.keys(), ...masses.flatMap(m => m.cells || []).map(c => c.join())]), cliff = (cells, ft) => {
    const free = cells.filter(c => !filled.has(c.join()));
    free.forEach(c => filled.add(c.join()));
    if (free.length) masses.push({kind: stone ? "built" : "rock", look: stone ? "great_blocks" : rock, cells: free, high: Math.min(ft / 5, 3.2)});
  };
  for (const row of map.terrainRegions || []) if (row.terrain_type === "BLOCKED" && row.height_ft > 0 && row.sight_class !== "object" && row.occluder !== "centerline" && !/^(tree\.height\.|roof\.wall\.|wall\.height\.)/.test(row.region_id || "")) cliff(row.cells.map(at), row.height_ft);
  if (!(map.walls || []).length) {
    for (const tree of map.trees || []) for (const [x, y] of squares(tree.x, tree.y, tree.x + (tree.size || 1), tree.y + (tree.size || 1))) filled.add(`${x},${y}`);
    for (const o of map.objects || []) filled.add(`${o.x},${o.y}`);
    cliff((map.cells?.blocked || []).map(at), 10);
  }

  // A laid floor runs on under the walls around it.
  const under = new Set([...taken.keys(), ...(map.objects || []).filter(o => /wall|door|gate|window/.test(o.kind)).map(o => `${o.x},${o.y}`)]);
  for (const f of features) if (f.cells && laid(f)) {
    const own = new Set(f.cells.map(c => c.join()));
    f.cells = [...f.cells, ...[...under].filter(k => !own.has(k)).map(k => k.split(",").map(Number)).filter(([x, y]) => [-1, 0, 1].some(dy => [-1, 0, 1].some(dx => own.has(`${x + dx},${y + dy}`))))];
  }

  const houses = detectRoofRegions(map).filter(region => roofSettings(region, map.roofs).enabled), open = new Set((map.roofs?.openings || []).map(o => `${o.x},${o.y}`));
  for (const region of houses) {
    const set = roofSettings(region, map.roofs), wall = region.wall_height_ft / 5;
    masses.push({kind: "roof", canopy: true, look: (roofs.get(set.style) || roofs.get("grey")).id, rooms: region.cells, cells: region.footprint.filter(c => !open.has(c.join())), base: wall, high: Math.max(set.height_ft / 5 - wall, .6)});
  }
  return {width, height, weather: map.ambient?.weather, ground: base.id, features, props: out, masses, houses, flow: [1, .25],
    walls: strips.map(s => ({id: (walls.get(s.look) || walls.get("grey_brick") || catalog.walls[0]).id, from: s.from, to: s.to}))};
}

// The prop that stands for a placed object, turned and sized for its own squares.
export function thing(object, props) {
  const whole = props.get(object.kind) || props.get("crate"), p = object.destroyed ? props.get(whole.broken || "rubble") : whole, long = Math.max(p.w, p.h), width = object.width || 1, height = object.height || 1;
  const row = {look: p.id, broken: Boolean(object.destroyed), x: object.x + width / 2 + (object.offsetX || 0), y: object.y + height / 2 + (object.offsetY || 0), rot: object.rotation || 0,
    variant: Math.floor(random(object.x, object.y, 9) * 9), scale: object.natural ? 1 : Math.min(1.35, Math.max(width, height) * (/door|gate|window/.test(p.id) ? 1 : 1.12) / long) * (object.objectScale || 1)};
  if (object.open && /door|gate/.test(p.id)) {   // the leaf swings a quarter turn about its hinge
    const turn = row.rot * Math.PI / 180, half = long * row.scale / 2, c = Math.cos(turn), s = Math.sin(turn);
    row.x -= (c + s) * half; row.y += (c - s) * half; row.rot += 90;
  }
  return row;
}

function squares(x0, y0, x1, y1) {
  const list = [];
  for (let y = Math.floor(y0); y < Math.ceil(y1); y++) for (let x = Math.floor(x0); x < Math.ceil(x1); x++) list.push([x, y]);
  return list;
}
function joined(rows) {
  const groups = [];
  for (const row of rows) {
    const near = groups.filter(g => g.some(o => o.look === row.look && o.x0 <= row.x1 && o.x1 >= row.x0 && o.y0 <= row.y1 && o.y1 >= row.y0));
    near.forEach(g => groups.splice(groups.indexOf(g), 1));
    groups.push([...near.flat(), row]);
  }
  return groups;
}
