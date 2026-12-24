// A map document as the board shows it: the editor and the New-map window both draw through here.
import {treeCells} from "./board.js";
import {CATALOG} from "./scene-view.js";
import {propRules} from "./props.js";
import {rasterizeWalls, bambooStands, mapCenterlines} from "./vision.js";
import {objectFacing, objectSpan} from "./object-presentation.js";
import {openingRotation, openingOffset} from "./wall-openings.js";
import {sceneryHeightFt} from "./map-heights.js";

// Bamboo patches are this named terrain (combat/rules/terrain.json: difficult, lightly obscured), painted by the Material tool.
export const BAMBOO = "terrain:bamboo thicket";

/** What the board draws of a document, and the squares its walls, trunks and closed doors block. */
export function boardMap(doc, presets = {}) {
  const {width_squares: width, height_squares: height} = doc;
  const standing = propRules(doc.props, CATALOG.byName, width, height), trees = [...(doc.trees || []), ...standing.trees];
  const cells = rasterizeWalls([...doc.walls, ...standing.walls], width, height, doc.objects);
  // A tree's trunk blocks movement and sight like a wall square (the server does the same: combat/tabletop.py rasterize).
  const walled = new Set(cells.blocked.map(([x, y]) => `${x},${y}`));
  for (const cell of trees.filter(t => sceneryHeightFt(t, 'tree') > 0 && !t.base_altitude_ft).flatMap(treeCells)) if (!walled.has(cell.join(","))) { walled.add(cell.join(",")); cells.blocked.push(cell); }
  // A large bamboo stand blocks sight (combat/tabletop.py rasterize does the same).
  const hidden = new Set(cells.sight.map(([x, y]) => `${x},${y}`));
  const bambooGround = new Set((doc.materials || []).filter(row => row.material === BAMBOO
    && sceneryHeightFt(row, 'material') > 0 && !row.base_altitude_ft).flatMap(row => row.cells.map(c => c.join(','))));
  for (const [x, y, size] of bambooStands(doc.materials)) {
    for (let dy = 0; dy < size; dy += 1) for (let dx = 0; dx < size; dx += 1) {
      const key = `${x + dx},${y + dy}`;
      if (bambooGround.has(key) && !walled.has(key) && !hidden.has(key)) { hidden.add(key); cells.sight.push([x + dx, y + dy]); }
    }
  }
  const centerlineCells = mapCenterlines({...doc, trees, walls: [...doc.walls, ...standing.walls]}, presets);
  // Mounted closed objects fill the opening with the same full-cell barrier
  // used by objects.blocking_zones at the table; an open leaf contributes none.
  for (const object of doc.objects || []) if (object.mount_axis && object.blocks !== false && object.door_open !== 1 && !object.z && sceneryHeightFt(object, 'object') > 0) {
    if (!cells.blocked.some(([x,y])=>x===object.x&&y===object.y)) cells.blocked.push([object.x,object.y]);
  }
  const painted = type => (doc.terrain || []).filter(row => row.type === type).flatMap(row => row.cells);
  return {cells, map: {
    width, height, centerlineCells, ambient: doc.ambient,
    background: doc.background?.asset ? {url: `/api/tabletop/map-assets/${doc.background.asset}`, opacity: doc.background.opacity ?? 1, fit: doc.background.fit}
      : {url: null, opacity: 1, style: doc.background?.style || "flagstone", seed: doc.background?.seed || 1},
    display: {gridOpacity: doc.display?.grid_opacity ?? 0.35},
    walls: doc.walls.map(wall => ({...wall})), openings: doc.objects || [],
    objects: doc.objects || [],
    roofs: doc.roofs,
    trees: doc.trees || [],
    props: doc.props || [],
    cells: {blocked: [], sight: [],
            cover: [...painted("SIMPLE_COVER"), ...standing.terrain.flatMap(row => row.cells)], hazard: painted("QI_HAZARD"), difficult: painted("DIFFICULT")},
    ruleTerrain: doc.terrain || [],
    materials: doc.materials || [],
    floors: (doc.materials || []).filter(row => row.material.startsWith("floor:")).map(row => ({style: row.material.slice(6), cells: row.cells, from_features: row.from_features})),
    features: doc.features || [],
  }};
}

export function startTokens(doc) {
  return Object.entries(doc.starts || {}).flatMap(([team, spots]) => spots.map(([x, y], index) => ({
    id: `${team}:${index}`, x, y, label: team === "team1" ? "1" : "2", name: `${team === "team1" ? "Team 1" : "Team 2"} start ${index + 1}`,
    color: team === "team1" ? "#5fb8e8" : "#e8795f", hp: 1, maxHp: 1})));
}

export function objectToken(object, name, blocked) {
  return {id: `object:${object.id}`, x: object.x, y: object.y, ...objectSpan(object), name, kind: object.kind, open: object.door_open === 1 || object.blocks === false,
    state: object.state, interaction: object.interaction, door_locked: object.door_locked, door_jammed: object.door_jammed,
    rotation: object.mount_axis ? openingRotation(object) : object.rotation, ...openingOffset(object), facing: objectFacing(object, blocked), label: "▣", object: true,
    color: "#a08a5c", height_ft: sceneryHeightFt(object, 'object'), altitude_ft: (object.z || 0) * 5};
}
