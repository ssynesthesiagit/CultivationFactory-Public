// The tabletop board: the painted battlefield (scene-view.js), tokens, highlights, fog of war and floating words,
// with pan and zoom.  Shared by the combat table and the map editor.  Board units are squares; one square is CELL
// pixels at zoom 1.
import {sign} from "./reactions.js";
import {createSceneView} from "./scene-view.js";
import {pictureOf} from "./gallery.js";
import {areaRow, aimRow} from "../scene/areas.js";
import {sound} from "./strike-sound.js";
import {strikes as strikePictures, traces} from "./strikes.js";
import {BAKED, thing} from "../scene/map.js";
import {doorMarkerAboveRoof} from "./object-presentation.js?v=rel6-2";
import {groundCard} from "./ground-text.js?v=live-b3";
import {createHoverCard, HOVER_OPEN_DELAY_MS} from "./hovercard.js?v=barheight-4";
import {cellBounds, cellXY, hatchPath, labelAnchor, normalizeLight, outlinePath, cellOutline, zoneList, zoneLook, zoneTooltip, zonePresentation} from "./zones.js?v=r25x2";
import {fogTokenCells, paintFogMask, roofPresentationPolygons} from "./fog_polygon.js?v=foglook3f";
import {softFogCut, fogPresentationCut} from './fog_presentation.js?v=foglook3f';
import {detectRoofRegions, roofMapKey, insideRoof, belowRoof, roofOpacity, roofSettings, roofWalkFt, creatureHeightFt, onRoof} from './roof-regions.js?v=rel6-2';
import {indexHeightCards} from './map-height-cards.js?v=rel6-2';
import {sceneryHeightText} from './map-heights.js';
import {areaHeightFt} from './area-elevation.js?v=auralayer1';
import {sightBlockerLines, blockerCells} from './los-lines.js?v=loslines3';
import {flightText, altitudeBadge} from './flight-ui.js?v=rel6-2';
import {decodeLightCells} from './light_layer.js';

export const CELL = 64;
export const REMEMBERED_TIP = "You remember this area as it looked when you last saw it.";
const FOG = 32;            // pixels a square in the pictures of what is seen and remembered
const HIGH_FT = 15;        // from here on a creature is above the trees

// Index every rule row that applies to a square so hover cards preserve overlapping rules.
export function ruleTerrainEntriesAt(rows, x, y) {
  const found = [];
  for (const row of rows || []) {
    if (!row || !Array.isArray(row.cells) || !["SIMPLE_COVER", "QI_HAZARD", "DIFFICULT", "DROP"].includes(row.type)) continue;
    if (row.cells.some(cell => (Array.isArray(cell) ? cell[0] : cell.x) === x && (Array.isArray(cell) ? cell[1] : cell.y) === y)) {
      if (!found.some(entry => entry.type === row.type)) found.push({type: row.type});
    }
  }
  return found;
}


// Presentation only: a missing legal candidate is a refusal, not a guessed rule.
export function movementTooltip(explanation, {summary = false} = {}) {
  if (!explanation) return null;
  const lines = (explanation.reasons || []).map(reason => reason.message);
  if (summary) lines.unshift(`Speed ${explanation.effective_speed_ft} feet; ${explanation.movement_remaining_ft} feet of movement left this turn.`);
  else if (!explanation.available && !explanation.explained_refusal) lines.unshift("This square isn't an available destination this turn.");
  return {title: summary ? "Your movement this turn" : explanation.available ? "Movement cost" : "You can't move here", lines};
}


// The squares a map tree's trunk fills: one for a tree, two by two for a great tree.
export function treeCells(tree) {
  const size = tree.size === 2 ? 2 : 1, out = [];
  for (let dy = 0; dy < size; dy += 1) for (let dx = 0; dx < size; dx += 1) out.push([tree.x + dx, tree.y + dy]);
  return out;
}

// How long a blink's fade lasts, in milliseconds. tabletop.css fades a blinking token, and the light it carries, with
// `opacity .18s ease`, and the board waits exactly this long before it puts the creature on the committed square: it is
// fully gone before it reappears, so it is never seen crossing the squares in between. The stylesheet and this number
// are one rule -- the tests read the stylesheet and check the two still agree.
export const BLINK_FADE_MS = 180;

// How a committed move is played, as data: a walk steps the recorded path square by square at one steady pace, and a
// teleport blinks once instead of sliding. The board's animateMove() walks these frames, and the
// tests check them without needing a browser.
export function moveFrames(path, {stepMs = 110, teleport = false} = {}) {
  if (!Array.isArray(path) || path.length < 2) return [];
  // A teleport has no route to walk: the creature is simply somewhere else afterwards. Its wait is the length of the
  // fade, not the pace of a walk, so that a quick AI teleport is not drawn before the creature has finished fading out.
  if (teleport) return [{kind: "blink", delayMs: BLINK_FADE_MS, to: path[path.length - 1]}];
  return path.slice(1).map(point => ({kind: "step", delayMs: stepMs, to: point}));
}
const SVG = "http://www.w3.org/2000/svg";

function svg(tag, attrs = {}, parent = null) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs)) if (value !== undefined && value !== null) node.setAttribute(key, String(value));
  if (parent) parent.appendChild(node);
  return node;
}

function el(tag, className, parent = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (parent) parent.appendChild(node);
  return node;
}

export function initials(name) {
  const parts = String(name || "?").replace(/[^\p{L}\p{N} ]/gu, " ").split(/\s+/).filter(Boolean);
  return ((parts[0] || "?")[0] + (parts.length > 1 ? parts[parts.length - 1][0] : (parts[0] || "")[1] || "")).toUpperCase();
}


// Optional handlers: onView(), whenever the view moves; atRest(), true once the fight is over: weather and areas stand still; onReady(), when the painted battlefield is first shown.
// options.rightDragMeasures (default false): when true, a right-button press is left to the map ruler
// (ruler.js) and never pans the board. The table sets it; the map editor has no ruler, so right-drag still pans there.
export function createBoard(viewport, handlers = {}, options = {}) {
  viewport.classList.add("tt-viewport");
  const board = el("div", "tt-board", viewport);
  // Under the creatures: the painted ground with its props and areas. Over them: crowns, roofs, smoke, raised areas.
  const under = el("canvas", "tt-scene", board);
  const layer = (name, tag = "svg") => tag === "svg" ? svg("svg", {class: `tt-layer ${name}`, preserveAspectRatio: "none"}, board) : el(tag, name, board);
  const ruleSvg = layer("tt-terrain"), hatchSvg = layer("tt-zone-lines"), markSvg = layer("tt-marks"), rememberedSvg = layer("tt-remembered-layer");
  const objectLayer = layer("tt-tokens tt-objects", "div"), tokenLayer = layer("tt-tokens", "div");
  const over = el("canvas", "tt-scene", board), air = el("canvas", "tt-scene", board);   // air: rain, snow and mist
  const imageLayer = layer("tt-dao-layer", "div");
  const roofMarkSvg = layer("tt-marks tt-roof-marks"), highLayer = layer("tt-tokens tt-tokens-high", "div");
  const zoneLabels = layer("tt-zone-labels", "div"), fx = layer("tt-fx", "div"), draftSvg = layer("tt-draft");

  const view = {x: 0, y: 0, zoom: 1};
  let map = {width: 20, height: 14};
  const tokens = new Map();  // id -> {node, data}
  let roofKey = '', roofRegions = [], roofFades = [], roofsDrawn = '';
  let heightCards = new Map(), heightKey = '';
  let roofView = {gm: true, viewers: [], enabled: true, seen: null};
  let openRoofCells = new Set();
  let closedRoofTops = new Map();
  let solid = new Set();      // "x,y" squares filled by rock, masonry or a trunk: an area ends at them without a hole
  let baked = "[]", litLamps = [], aim = null;
  const scene = createSceneView(under, over, air, {cell: CELL, live: liveScene, ready: () => { drawThings(); handlers.onReady?.(); }});

  // Where a token stands on the screen this very moment, in squares; the browser glides its node along the same path.
  function standing(entry) {
    const {drawn = entry.data, glide} = entry;
    if (!glide) return [drawn.x, drawn.y];
    const step = Math.max(0, Math.min((performance.now() - glide.at) / glide.step, glide.places.length - 1)), n = Math.min(Math.floor(step), glide.places.length - 2);
    const [a, b] = [glide.places[n], glide.places[n + 1]];
    return [a.x + (b.x - a.x) * (step - n), a.y + (b.y - a.y) * (step - n)];
  }
  // What moves with the creatures: the crowns that open over them, the light they carry and the areas round them.
  function liveScene() {
    const creatures = [], lamps = [...litLamps, ...zoneLamps()], shifts = [];
    let moving = false;
    for (const entry of tokens.values()) {
      const {data, light} = entry;
      if (entry.animating) moving = true;
      if (data.hidden || data.object || data.item) continue;
      const [x, y] = standing(entry), half = Math.max(1, Number(data.size) || 1) / 2;
      if (!entry.above) creatures.push([x + half, y + half, half + .35]);
      if (light) lamps.push({x: x + half, y: y + half, reach: light.radiusCells, full: light.level === "dim" ? 0 : light.radiusCells * .55, color: light.color});
    }
    for (const [id, entry] of zones) {
      const profile = entry.zone.trigger_profile || {}, source = tokens.get(profile.anchor_id || (profile.follows_owner ? entry.zone.owner_id : null));
      if (!source || source.data.hidden) continue;
      const [x, y] = standing(source);
      shifts.push([id, [x - source.data.x, y - source.data.y]]);
    }
    return {moving, rest: handlers.atRest?.(), creatures, lamps, shifts};
  }

  function displayedCreature(entry) {
    const {data, drawn} = entry;
    const position = drawn ? {x: drawn.x, y: drawn.y, z: drawn.z}
      : {...(data.position || {x: data.x, y: data.y}), z: creatureHeightFt(data) / 5};
    return {...data, ...position, position, altitude_ft: position.z * 5, altitudeFt: position.z * 5};
  }

  function setRoofView(next = {}) {
    roofView = {...roofView, ...next};
    // The table supplies the audience; animation supplies only its displayed
    // coordinates. Never add another token as a viewer here. The last received
    // actor row can still name the origin (or the final destination) while a
    // normal/forced move is crossing intermediate squares.
    const viewers = (roofView.viewers || []).map(viewer => {
      const entry = tokens.get(viewer.entity_id ?? viewer.id);
      return entry?.drawn ? {...viewer, position: {...viewer.position, x: entry.drawn.x, y: entry.drawn.y, z: entry.drawn.z}} : viewer;
    });
    const opacities = roofRegions.map(region => roofOpacity(region, {...roofView, viewers}, map.roofs));
    openRoofCells = new Set(roofRegions.filter((region,i)=>opacities[i]===0).flatMap(region=>[...region.inside]));
    closedRoofTops = new Map(roofRegions.filter((region,i)=>opacities[i]>0)
      .flatMap(region=>[...region.inside].map(key=>[key,roofSettings(region,map.roofs).height_ft])));
    // The painted roofs are the enabled ones, in this order (scene/map.js).
    // Through a door or window the room shows, unless someone looks down on the roof itself; a house whose walls were
    // seen shows its roof.
    const {seen, explored} = roofView, at = ([x, y]) => y * map.width + x;
    const roofs = roofRegions.map((region, i) => ({fade: opacities[i], set: roofSettings(region, map.roofs), region})).filter(row => row.set.enabled)
      .map(({fade, set, region}) => ({fade, open: Boolean(seen) && viewers.every(v => creatureHeightFt(v) < set.height_ft),
        known: Boolean(seen) && region.footprint.some(c => seen[at(c)] || explored?.[at(c)])}));
    const drawn = JSON.stringify(roofs);
    if (drawn !== roofsDrawn) { roofsDrawn = drawn; roofFades = roofs.map(r => r.fade); scene.setRoofs(roofs); }
    const aboveScene = imageLayer.childElementCount || [...tokens.values()].some(entry => entry.data.eye);
    const raised = [...zones.values()].filter(({zone}) => areaHeightFt(zone, creatureAt) > 0).flatMap(({cells}) => cells);
    for (const entry of tokens.values()) {
      const {node, data} = entry;
      const displayed = displayedCreature(entry);
      const under = roofRegions.some((r,i) => opacities[i] > 0 && belowRoof(r, displayed, map.roofs));
      // Under a closed roof a token lies below the roof's picture, so it is simply not seen. A door is the building's
      // own outline, so a perceived one stays on top as a marker (object-presentation.js); a hidden door never
      // qualifies, so fog is never lifted. A perceived creature also stays crisp when the viewer looks in through a
      // door. Neither overrides data.hidden from server perception.
      const marker = doorMarkerAboveRoof(data) && roofRegions.some((r,i) => opacities[i] === 1 && belowRoof(r, displayed, map.roofs));   // under a see-through roof the door itself is seen
      const stands = marker && (data.open ? "open" : "shut");
      if ((entry.marker || false) !== stands) { entry.marker = stands; node.classList.toggle("is-roof-marker", marker); showMarker(entry, marker); }
      const perceived = !data.object && !data.item && !roofView.gm && roofView.seen && !data.hidden;
      const high = !data.object && !data.item && (creatureHeightFt(displayed) >= HIGH_FT || onRoof(map, displayed));
      entry.above = high && !under;
      // An area in the air is painted over the ground: whoever is seen through it stands on top of that picture.
      const wide = Math.max(1, Number(data.size) || 1), tall = Math.max(1, Number(data.height) || wide);
      const covered = !data.object && !data.item && raised.some(([x, y]) => x >= displayed.x && x < displayed.x + wide && y >= displayed.y && y < displayed.y + tall);
      const home = (under ? perceived || marker : high || covered || (!data.object && !data.item && aboveScene)) ? highLayer : data.object ? objectLayer : tokenLayer;
      if (node.parentNode !== home) { node.remove(); home.appendChild(node); }
    }
    scene.request();
  }
  // A door seen on a closed roof shows its own picture, out at the eaves on the side one enters from.
  function showMarker(entry, on) {
    const face = entry.node.querySelector(".tt-token-face"), prop = on && scene.catalog?.byName.get(entry.data.kind);
    // The upper half of the file is the picture; the marker takes its shape.
    face.style.inset = prop ? `${50 - 50 * prop.h / prop.w}% 0` : "";
    face.style.background = prop ? `url("${pictureOf(`props/${prop.files[0].file}.webp`)}") top / 100% 200%` : "";
    const {x, y} = entry.data, house = prop && roofRegions.find(r => r.inside.has(`${x},${y}`));
    const out = house && [[0, 1], [0, -1], [1, 0], [-1, 0]].find(([dx, dy]) => !house.inside.has(`${x + dx},${y + dy}`));
    const turn = Number(entry.data.rotation) || 0, c = Math.cos(turn * Math.PI / 180) / 2, s = Math.sin(turn * Math.PI / 180) / 2, swung = entry.data.open ? [-c - s, c - s] : [0, 0];   // as the leaf below it swings (scene/map.js)
    face.style.transform = prop ? `translate(${swung.map((v, i) => `${(v + (out || [0, 0])[i] * .45) * CELL}px`)}) rotate(${turn + (entry.data.open ? 90 : 0)}deg)` : "";
  }

  // The rules laid over the picture as tinted squares: movement, hazards, cover, walls.
  function drawRuleTerrain() {
    ruleTerrainAt.clear();
    ruleSvg.replaceChildren();
    const cells = map.cells || {}, at = cell => Array.isArray(cell) ? cell : [cell.x, cell.y];
    const rows = [...(map.ruleTerrain || map.terrain || []), ...[["SIMPLE_COVER", cells.cover], ["QI_HAZARD", cells.hazard], ["DIFFICULT", cells.difficult]].map(([type, list]) => ({type, cells: list || []}))]
      .filter(row => row && Array.isArray(row.cells));
    const tint = (list, name) => { for (const cell of list || []) { const [x, y] = at(cell); svg("rect", {x, y, width: 1, height: 1, class: name}, ruleSvg); } };
    for (const row of rows) for (const cell of row.cells) {
      const [x, y] = at(cell), key = `${x},${y}`;
      if (!ruleTerrainAt.has(key)) ruleTerrainAt.set(key, ruleTerrainEntriesAt(rows, x, y));
    }
    if (!rulesOverlay) return;
    for (const [key, entries] of ruleTerrainAt) for (const {type} of entries) tint([key.split(",").map(Number)], `tt-cell-${{SIMPLE_COVER: "cover", QI_HAZARD: "hazard", DIFFICULT: "difficult", DROP: "drop"}[type]}`);
    tint(cells.blocked, "tt-cell-blocked");
    tint(cells.sight, "tt-cell-sight");
  }

  let gliding = 0;
  function applyView() {
    gliding = 0;
    showView(view);
  }
  function showView({x, y, zoom}) {
    board.style.transform = `translate(${x}px, ${y}px) scale(${zoom})`;
    board.style.setProperty("--tt-zoom", zoom);
    scene.setView({x, y, zoom}, pane.width, pane.height);
    handlers.onView?.();
  }
  // Moves the view there in one short glide; whatever moves it next takes over.
  function glide(change) {
    const from = {...view}, show = showView;
    showView = () => {}; change(); showView = show;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return applyView();
    const run = gliding = performance.now(), to = {...view};
    const step = now => {
      if (gliding !== run) return;
      const t = Math.min(Math.max(now - run, 0) / 180, 1), k = 1 - (1 - t) ** 3;
      showView({x: from.x + (to.x - from.x) * k, y: from.y + (to.y - from.y) * k, zoom: from.zoom + (to.zoom - from.zoom) * k});
      if (t < 1) requestAnimationFrame(step); else gliding = 0;
    };
    requestAnimationFrame(step);
  }

  // The picture is painted anew only when what it shows is new.
  let paintKey = "";
  function paintMap() {
    const key = JSON.stringify([map.width, map.height, map.background, map.ambient, map.floors, map.features, map.walls, map.openings, map.trees, map.props, map.materials, map.ruleTerrain, map.terrainRegions, map.objects, map.roofs, map.cells, baked]);
    if (key === paintKey) return;
    paintKey = key;
    scene.setMap(map, JSON.parse(baked));
  }

  function setMap(next) {
    map = {...next};
    const {width, height} = map;
    const nextRoofKey = roofMapKey(map) + JSON.stringify(map.roofs || {});
    if (roofKey !== nextRoofKey) {
      roofKey = nextRoofKey;
      roofRegions = detectRoofRegions(map);
      roofsDrawn = '';
      setRoofView();
    }
    const nextHeightKey = nextRoofKey + JSON.stringify([map.trees, map.ruleTerrain || map.terrain, map.materials]);
    if (heightKey !== nextHeightKey) {
      heightKey = nextHeightKey;
      heightCards = indexHeightCards(map, roofRegions);
    }
    board.style.width = `${width * CELL}px`;
    board.style.height = `${height * CELL}px`;
    for (const layer of [ruleSvg, hatchSvg, markSvg, roofMarkSvg, draftSvg, rememberedSvg]) layer.setAttribute("viewBox", `0 0 ${width} ${height}`);
    solid = new Set([...(map.cells?.blocked || []).map(groundCellKey), ...(map.trees || []).flatMap(treeCells).map(cell => cell.join())]);
    scene.setGrid(map.display?.gridOpacity ?? .35);
    paintMap();
    drawRuleTerrain();
    rebuildGroundIndex();
  }

  // ------------------------------------------------------------ ground
  // "Hovering over the types of ground ... should bring up the type of material and its effects on
  // movement or anything else." What a square is made of is already here (map.floors patches, the
  // arena's terrain cells, walls and trees); the readable name-and-effect for each material kind
  // comes from the server catalog on map.ground (combat/ground_text.py), so no rule is guessed here.
  const groundStyles = new Map();   // "x,y" -> the floor style painted on that square
  // sight: squares that stop line of sight but can still be walked through (a screen / a sight-only
  // wall). Kept apart from blocked, which cannot be entered at all, so the card can say the difference.
  const groundCells = {cover: new Set(), hazard: new Set(), difficult: new Set(), blocked: new Set(), sight: new Set(), drop: new Set()};
  const groundTrunks = new Set();   // tree trunks: blocked, but read as a tree rather than a wall
  let groundCenterlines = new Set();  // bound geometry, empty for predecessor whole-cell fights
  const groundCellKey = cell => {
    const [x, y] = Array.isArray(cell) ? cell : [cell?.x, cell?.y];
    return Number.isInteger(x) && Number.isInteger(y) ? `${x},${y}` : "";
  };
  function rebuildGroundIndex() {
    groundCenterlines = new Set((map.centerlineCells || []).map(groundCellKey).filter(Boolean));
    groundStyles.clear();
    for (const row of map.floors || []) for (const cell of row.cells || []) groundStyles.set(groundCellKey(cell), row.style);
    for (const kind of ["cover", "hazard", "difficult", "blocked", "sight"]) {
      groundCells[kind] = new Set((map.cells?.[kind] || []).map(groundCellKey).filter(Boolean));
    }
    groundCells.drop = new Set((map.ruleTerrain || []).filter(row => row.type === "DROP").flatMap(row => row.cells).map(groundCellKey));
    groundTrunks.clear();
    for (const tree of map.trees || []) for (const [x, y] of treeCells(tree)) groundTrunks.add(`${x},${y}`);
  }
  // The ground under a square: the material, plus any arena terrain cells or wall/tree on it.
  // A painted floor patch wins over the map's own base ground; ground-text.js turns this into the
  // card's {title, lines} so it stays testable without a DOM.
  // A named terrain the map painted is ground too (combat/zones.py map_zones; the map editor previews
  // the same areas), and it is a rule of its own rather than a texture -- so its name goes to the card
  // and the card says what that ground does instead of only what it is drawn as.
  function groundTerrains(key) {
    const names = [];
    for (const entry of zoneAt.get(key) || []) {
      if (!zonePresentation(entry.zone).mapTerrain) continue;   // only ground the map itself painted
      for (const name of entry.look.terrain || []) {
        if (name && !names.includes(name)) names.push(name);
      }
    }
    return names;
  }
  // What is laid over the ground there: a bridge, a raft, a hanging walkway.
  function bridgeAt({x, y}) {
    for (const row of map.props || []) {
      const look = scene.catalog?.byName.get(row.id), a = row.rot * Math.PI / 180, dx = x + .5 - row.x, dy = y + .5 - row.y;
      if (look?.kind === "bridge" && Math.abs(dx * Math.cos(a) + dy * Math.sin(a)) <= look.w * row.scale / 2
        && Math.abs(dy * Math.cos(a) - dx * Math.sin(a)) <= look.h * row.scale / 2) return look.label;
    }
    return null;
  }
  function groundTooltip(cell) {
    if (!cell) return null;
    const key = `${cell.x},${cell.y}`;
    return groundCard(cell, {
      bridge: groundCells.drop.has(key) ? null : bridgeAt(cell),
      style: groundStyles.get(key) || (map.background && !map.background.url ? map.background.style : null),
      terrain: groundTerrains(key)[0] || null,
      tree: groundTrunks.has(key),
      difficult: groundCells.difficult.has(key),
      hazard: groundCells.hazard.has(key),
      cover: groundCells.cover.has(key),
      blocked: groundCells.blocked.has(key),
      sight: groundCells.sight.has(key),
      drop: groundCells.drop.has(key),
      centerline: groundCenterlines.has(key),
      catalog: map.ground,
    });
  }

  // ------------------------------------------------------------ tokens
  // The hover card: name, hit points and conditions in red.
  // One card for the whole board (hovercard.js): the zone card and the token card are two looks on the SAME element,
  // so the "hover it, move onto it, scroll it" card is one fix rather than one per card.
  // onClose: the card tells us when it goes away however it goes away -- Escape, a press elsewhere, or the pointer
  // staying off it too long. Whoever was describing a token puts that token's name here, and must be told, or the
  // next token update would put the same card back up after the player had dismissed it.
  const hover = createHoverCard({doc: document, win: window,
                                 onClose: () => { card.owner = null; card.movement = false; },
                                 onDismiss: () => cancelTipTimer()});
  const card = {node: hover.node, owner: null, movement: false};
  // One square's name, "(x, y)", as the combat log writes it (history_feed._pos_text) and as the hover cards show it.
  function squareCoordText(square) { return `(${square.x}, ${square.y})`; }
  function showCard(entry, move = null) {
    const describe = row => {
      const displayed = displayedCreature(row);
      const detail = displayed.fly_speed_ft != null || !displayed.flightDetail || onRoof(map, displayed)
        ? flightText(displayed, map) : displayed.flightDetail;
      return {...displayed, flightDetail: detail};
    };
    const data = describe(entry);
    if (data.item || data.hidden) { hideCard(); return; }
    // Each condition in red, with what it does.
    const pill = row => `<div class="tt-card-cond-row is-${row.tone || "debuff"}"><span class="tt-card-cond">${escapeText(row.name)}${row.stacks > 1 ? ` ×${row.stacks}` : ""}</span>`
      + (row.player_card ? row.player_card.html : row.text ? `<span class="tt-card-cond-text">${escapeText(row.text)}</span>` : "") + "</div>";
    const section = creature => `<b>${escapeText(creature.name)}</b>${creature.lifeStatus ? `<span class="tt-card-hp">${escapeText(creature.lifeStatus)}</span>` : creature.hp != null && creature.maxHp != null ? `<span class="tt-card-hp">${creature.hp} / ${creature.maxHp} HP${creature.temp ? ` <span class="tt-card-temp">+${creature.temp} temporary</span>` : ""}${creature.down ? " · down" : ""}</span>` : ""}`
      + (creature.senseText ? `<span class="tt-card-none">${escapeText(creature.senseText)}</span>` : "")
      + (creature.flightDetail ? `<span class="tt-card-none">${escapeText(creature.flightDetail)}</span>` : "")
      + (creature.equipmentText ? `<span class="tt-card-none">${escapeText(creature.equipmentText)}</span>` : "")
      + (creature.object && creature.height_ft != null ? `<span class="tt-card-none">${escapeText(sceneryHeightText(creature, 'object', 'Height'))}</span>` : "")
      + (creature.object ? `<span class="tt-card-none">${escapeText(creature.detail || "")}</span>`
        : creature.lifeStatus === "Dead" ? "" : (creature.conditions || []).length ? `<div class="tt-card-conds">${creature.conditions.map(pill).join("")}</div>` : `<span class="tt-card-none">No conditions</span>`);
    const companion = data.ridingOn ? tokens.get(data.ridingOn)
      : [...tokens.values()].find(other => other.data.ridingOn === data.id && !other.data.hidden);
    let html = section(data);
    if (companion && !companion.data.hidden) {
      html += `<div class="tt-card-companion"><span class="tt-card-none">${data.ridingOn ? "Riding" : "Ridden by"} ${escapeText(companion.data.name)}</span>${section(describe(companion))}</div>`;
    }
    // Long condition rules are cut to a few lines here; the mini sheet (click the token) shows each in full.
    if (html.includes("tt-card-cond-row")) {
      html += `<span class="tt-card-none">Click the token for each effect's full rules.</span>`;
    }
    if (move) {
      html += `<div class="tt-card-companion tt-movement-tip"><b>${escapeText(move.title)}</b>${move.lines.map(line => `<span class="tt-card-none">${escapeText(line)}</span>`).join("")}</div>`;
    }
    // The square the token occupies, on its own line, last, so it never takes a divider from the items above.
    html += `<div class="tt-square-coord">${escapeText(squareCoordText(entry.data))}</div>`;
    const rect = entry.node.getBoundingClientRect();
    const box = {left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom};
    card.node.className = "tt-hovercard tt-token-card";
    // Key the actual visible words: unrelated updates preserve the DOM (and selection), while changed words
    // use the shared card's in-place refresh, retaining scroll and deferring replacement during selection.
    hover.open({trigger: entry.node, anchor: {x: rect.left + rect.width / 2, y: rect.top},
                avoid: box, key: html,
                build: node => { node.innerHTML = html; }});
    // Ownership is recorded AFTER the card is up: opening the card closes whatever was in it, and the close tells us
    // to forget the old token. Recording it before would hand the board a token it had just been told to forget.
    card.owner = entry;
    card.movement = Boolean(move);
  }
  function hideCard() { hover.close(); }   // the close above forgets the token for us
  // Identity changes also dismiss ground/zone cards, which have no token owner,
  // and cancel a delayed tip before it can reopen content from the previous view.
  function closeHoverCard() { cancelTipTimer(); hover.close(); }
  const escapeText = text => String(text ?? "").replace(/[&<>"]/g, ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"})[ch]);

  function reveal(data) {
    const scene = el("button", "tt-unfold", document.body);
    scene.type = "button";
    scene.setAttribute("aria-label", "Close Dao Image");
    const art = el("img", "", scene);
    art.alt = data.dao.material;
    art.src = data.painting;
    el("span", "", scene).textContent = data.name + " · " + data.dao.material;
    scene.onclick = () => scene.remove();
    setTimeout(() => scene.remove(), 3000);
  }

  function drawImage(entry, data) {
    const image = data.dao, old = entry.image;
    if (!image?.standing || data.hidden || data.sensed || data.unseen) {
      if (old && !data.hidden && !data.sensed && !data.unseen && !image?.hp) {
        old.classList.add("is-breaking");
        setTimeout(() => old.remove(), 950);
      } else old?.remove();
      entry.image = null;
      return;
    }
    const width = image.width || Math.max(...image.squares.map(p => Math.abs(p.x - data.x))) * 2 + 1;
    const root = entry.image ||= el("div", "tt-dao", imageLayer);
    if (!old) {
      if (entry.data !== data && !entry.data.dao?.standing && data.painting) reveal(data);
      root.innerHTML = `<div class="tt-shadow"></div><div class="tt-colossus"><i></i><i></i></div>
        <div class="tt-image-hp"><i></i><span></span></div>`;
    }
    root.style.transform = tokenTransform(data.x, data.y);
    root.style.setProperty("--span", width * CELL + "px");
    root.style.setProperty("--aura", data.color);
    root.classList.toggle("is-painted", Boolean(data.spirit));
    root.style.setProperty("--picture", data.spirit ? `url("${data.spirit}")` : "none");
    const shadow = root.querySelector(".tt-shadow");
    const cells = image.squares.map(({x, y}) => [x - data.x, y - data.y]);
    const key = JSON.stringify(cells);
    if (key !== entry.shadowKey || !old) {
      entry.shadowKey = key;
      shadow.replaceChildren();
      const inside = new Set(cells.map(String));
      for (const [x, y] of cells) {
        const tile = el("i", "", shadow);
        tile.style.transform = tokenTransform(x, y);
        tile.style.borderWidth = [[x,y-1],[x+1,y],[x,y+1],[x-1,y]].map(p => inside.has(String(p)) ? "0" : "5px").join(" ");
      }
    }
    root.querySelector(".tt-image-hp i").style.width = 100 * image.hp / image.max_hp + "%";
    root.querySelector(".tt-image-hp span").textContent = image.hp + " / " + image.max_hp;
  }

  function setTokens(list) {
    const seen = new Set();
    for (const data of list) {
      seen.add(data.id);
      let entry = tokens.get(data.id);
      if (!entry) {
        const node = el("button", "tt-token", tokenLayer);
        node.type = "button";
        node.innerHTML = `<span class="tt-token-ring"></span><span class="tt-token-face"></span><span class="tt-token-hp"><i></i></span><span class="tt-token-name"></span><span class="tt-token-badge"></span><span class="tt-token-height" hidden></span><span class="tt-token-conds" hidden></span>`;
        node.addEventListener("pointerenter", event => {
          cancelTipTimer();
          // Crossing another creature on the way to the open rules card must
          // not replace those rules with that creature's delayed popup.
          if (hover.trigger !== node && hover.ownsPointer({x: event.clientX, y: event.clientY})) return;
          tokenTipTimer = setTimeout(() => {
            tokenTipTimer = null;
            if (tokens.get(entry.data.id) === entry && entry.node.isConnected !== false) showCard(entry);
          }, HOVER_OPEN_DELAY_MS);
        });
        // Leaving the token does NOT close the card: the shared card's grace period and hover bridge decide, so the
        // pointer can travel onto the card and scroll it.
        node.addEventListener("pointerleave", () => { cancelTipTimer(); });
        node.addEventListener("focus", () => { cancelTipTimer(); showCard(entry); });
        node.addEventListener("blur", event => { if (card.owner === entry) hover.releaseFocus(event); });
        node.addEventListener("pointerdown", event => { cancelTip(); event.stopPropagation(); handlers.onTokenPointerDown?.(data.id, event); });
        node.addEventListener("click", event => { event.stopPropagation(); handlers.onTokenClick?.(entry.data.id, event); });
        node.addEventListener("dblclick", event => { event.stopPropagation(); handlers.onTokenDoubleClick?.(entry.data.id, event); });
        entry = {node, data};
        tokens.set(data.id, entry);
        placeToken(entry, data.x, data.y, creatureHeightFt(data) / 5, false);
      }
      const offsetX = Number(data.offsetX) || 0, offsetY = Number(data.offsetY) || 0;
      // Against what is on the board, not against the last state received: a token that has already walked its
      // committed path is where this state wants it, so nothing is moved or replayed a second time.
      const moved = !entry.drawn || entry.drawn.x !== data.x || entry.drawn.y !== data.y
        || entry.drawn.z !== creatureHeightFt(data) / 5
        || entry.drawn.offsetX !== offsetX || entry.drawn.offsetY !== offsetY;
      if (data.dao || entry.image) drawImage(entry, data);
      entry.data = data;
      const node = entry.node;
      node.dataset.tokenId = data.id;
      if (data.ridden) node.dataset.ridden = data.ridden.dots;
      node.classList.toggle("is-eye", Boolean(data.eye));
      node.classList.toggle("is-soul", Boolean(data.soul));
      node.classList.toggle("is-kneeling", Boolean(data.kneeling));
      // A creature bigger than one square (a Large mount, 2x2) is drawn across its squares; its rider sits on top of it,
      // centred over the mount.
      const size = Math.max(1, Number(data.size) || 1);
      const height = Math.max(1, Number(data.height) || size), scale = Number(data.scale) || 1;
      node.style.width = `${size * scale * CELL}px`;
      node.style.height = `${height * scale * CELL}px`;
      node.classList.toggle("is-large", size > 1);
      node.classList.toggle("is-riding", Boolean(data.ridingOn));
      node.classList.toggle("is-sensed", Boolean(data.sensed));
      node.style.setProperty("--tt-team", data.color || "#c9a45c");
      const face = node.querySelector(".tt-token-face");
      const faceInputs = [data.object, data.image, data.label, data.name];
      if (!entry.faceInputs || faceInputs.some((value, index) => value !== entry.faceInputs[index])) {
        face.textContent = data.image || data.object ? "" : (data.label || initials(data.name));   // an object's picture is painted on the ground
        face.toggleAttribute("data-long", face.textContent.length > 2);
        face.style.backgroundImage = data.image ? `url("${data.image}")` : "";
        entry.faceInputs = faceInputs;
      }
      node.querySelector(".tt-token-name").textContent = data.name;
      node.querySelector(".tt-token-badge").textContent = data.badge || (data.door_locked ? "Locked" : data.door_jammed ? "Jammed" : "");
      const ratio = data.maxHp ? Math.max(0, Math.min(1, data.hp / data.maxHp)) : 1;
      const bar = node.querySelector(".tt-token-hp i");
      bar.style.width = `${ratio * 100}%`;
      bar.className = ratio > 0.5 ? "hp-high" : ratio > 0.25 ? "hp-mid" : "hp-low";
      if (entry.ready !== data.ready) { // whether its Reaction is left, on the fighters of this screen
        entry.ready = data.ready;
        node.querySelector(".rx-sign")?.remove();
        if (data.ready != null) node.append(sign(data.ready));
      }
      node.classList.toggle("is-current", Boolean(data.current));
      node.classList.toggle("is-selected", Boolean(data.selected));
      node.classList.toggle("is-targetable", Boolean(data.targetable));
      node.classList.toggle("is-down", Boolean(data.down));
      node.classList.toggle("is-hidden", Boolean(data.hidden));
      node.classList.toggle("is-unseen", Boolean(data.unseen));
      node.classList.toggle("is-yours", Boolean(data.yours));
      node.classList.toggle("is-item", Boolean(data.item));
      node.classList.toggle("is-object", Boolean(data.object));
      if (data.floor) {
        node.dataset.floor = data.hp ? data.floor : "rubble";
        const cuts = [];
        for (let y = 0; y < height; y++) for (let x = 0; x < size; x++) {
          if (zoneAt.get(`${data.x+x},${data.y+y}`)?.some(({zone}) => zone.trigger_profile.profile?.opens_walls))
            cuts.push(`M${x*CELL} ${y*CELL}h${CELL}v${CELL}h-${CELL}Z`);
        }
        node.style.clipPath = cuts.length ? `path(evenodd, "M0 0H${size*CELL}V${height*CELL}H0Z${cuts.join("")}")` : "";
      }
      const ariaLabel = data.item ? data.name : data.object && data.hp == null
        ? `${data.name}. ${data.detail || "Uses the default hit points and Armor Class for this object."}`
        : `${data.name}, ${data.hp} of ${data.maxHp} hit points${data.current ? ", current turn" : ""}`;
      node.setAttribute("aria-label", ariaLabel);
      entry.baseAriaLabel = ariaLabel;
      drawAltitude(entry);
      if (data.item) node.title = data.name;
      else {
        node.removeAttribute("title");
        node.dataset.hoverCard = ""; // declare the custom card before glossary pointer events
      }
      const conds = node.querySelector(".tt-token-conds");
      conds.hidden = !(data.conditions || []).length;
      conds.textContent = (data.conditions || []).length > 1 ? String(data.conditions.length) : "";
      entry.light = data.hidden ? null : normalizeLight(data.light);
      if (moved && !entry.animating) placeToken(entry, data.x, data.y, creatureHeightFt(data) / 5, false);
    }
    for (const [id, entry] of tokens) if (!seen.has(id)) { entry.image?.remove(); entry.node.remove(); tokens.delete(id); }
    // This synchronous batch has no visible intermediate token arrangement.
    // Project roofs once after every token is current; movement animation still
    // projects each waypoint through placeToken's default below.
    setRoofView();
    syncRememberedTokens();
    drawThings();
    // Refresh only after both members of a mounted stack have their latest HP/conditions. Only a card that is
    // actually up gets refreshed: a token the player dismissed with Escape or a press elsewhere is no longer ours to
    // bring back on the next update.
    if (hover.isOpen && card.owner) tokens.has(card.owner.data.id)
      ? showCard(card.owner, card.movement ? movementTooltip(movement?.summary, {summary: true}) : null)
      : hideCard();
  }


  // The pictures of the objects in view, and of those last seen where nobody looks now.
  const turns = {east: 0, south: 90, west: 180, north: 270};
  function thingRow(data) {
    const scale = Number(data.scale) || 1, width = Math.max(1, Number(data.size) || 1) * scale, height = Math.max(1, Number(data.height) || Number(data.size) || 1) * scale;
    const near = (x, y) => [...tokens.values()].some(({data: other}) => other.hp && other.kind === data.kind && other.x === data.x + x && other.y === data.y + y);
    const course = /wall/.test(data.kind) && (near(0, 1) || near(0, -1)) && !near(1, 0) && !near(-1, 0) ? 90 : null;   // masonry runs on with its neighbours
    return thing({...data, width, height, open: data.open || data.state === "open", destroyed: data.hp === 0,
      rotation: course ?? data.rotation ?? turns[String(data.facing || "").toLowerCase()] ?? 0}, scene.catalog?.byName);
  }
  function thingAt(id) {
    const data = tokens.get(id)?.data;
    return data?.object && !data.hidden && scene.catalog && drawsProp(data) ? thingRow(data) : null;
  }
  const drawsProp = data => !data.floor;
  function drawThings() {
    if (!scene.catalog) return;
    const rows = [], shown = new Set();
    for (const [id, {data}] of tokens) if (data.object && !data.hidden) { shown.add(id); if (drawsProp(data)) rows.push({id, ...thingRow(data)}); }
    for (const index of lastRemembered?.ghosts || []) for (const object of lastRemembered.cells[index]?.objects || [])
      if (!shown.has(object.id) && drawsProp(object)) rows.push({id: object.id, ...object.thing || thingRow(object)});
    scene.setThings(rows);
  }

  // A current token wins over a memory, including every square of a large token.
  // Read only visibility and occupied space here, never its name or appearance.
  function visibleTokenAt(x, y) {
    return [...tokens.values()].some(({data}) => !data.hidden && !data.unseen &&
      x >= data.x && y >= data.y && x < data.x + Math.max(1, Number(data.size) || 1) &&
      y < data.y + Math.max(1, Number(data.height) || Number(data.size) || 1));
  }
  function syncRememberedTokens() {
    for (const node of rememberedSvg.querySelectorAll('.tt-remembered-token')) {
      node.style.display = visibleTokenAt(Number(node.getAttribute('data-x')), Number(node.getAttribute('data-y'))) ||
        visibleCreature(node.getAttribute('data-token-id')) ? 'none' : '';
    }
  }
  function visibleCreature(id) {
    const token = id && tokens.get(id)?.data;
    return token && !token.hidden && !token.unseen;
  }
  function rememberedCreatureTip(record, x, y) {
    if (visibleTokenAt(x, y)) return null;
    const creature = record?.tokens?.[0];
    return creature && !visibleCreature(creature.id) ? `${creature.name || 'A creature'} was here when you last saw this square. They may have moved.` : null;
  }

  function drawAltitude(entry) {
    const data = displayedCreature(entry), altitude = entry.node.querySelector('.tt-token-height');
    const height = creatureHeightFt(data), roof = !data.item && !data.object && onRoof(map, data);
    altitude.textContent = altitudeBadge({...data, altitudeFt: height});
    altitude.hidden = !altitude.textContent;
    altitude.title = roof ? `Standing on the roof (${height} ft)` : `Height: ${height} ft above the battlefield floor`;
    entry.node.classList.toggle('is-airborne', !altitude.hidden);
    entry.node.classList.toggle('is-on-roof', roof);
    const base = entry.baseAriaLabel || data.name || '';
    entry.node.setAttribute('aria-label', altitude.hidden ? base : `${base}, ${roof ? `on the roof (${height} ft)` : `height ${height} feet above the battlefield floor`}`);
  }

  const tokenTransform = (x, y) => `translate(${x * CELL}px, ${y * CELL}px)`;
  function placeToken(entry, x, y, z = creatureHeightFt(entry.data) / 5, refreshRoof = true) {
    const dx = Number(entry.data?.offsetX) || 0, dy = Number(entry.data?.offsetY) || 0;  // a rider is drawn over its mount's centre
    entry.node.style.transform = tokenTransform(x + dx, y + dy);
    if (entry.image) entry.image.style.transform = tokenTransform(x, y);
    // Where the token is actually drawn, kept apart from entry.data (the last state the fight sent). A move
    // animation walks the token to the square the fight committed to before that state arrives, and this is what
    // lets the arriving state see it has nothing left to move.
    entry.drawn = {x, y, z, offsetX: dx, offsetY: dy};
    drawAltitude(entry);
    // Roof entry and exit follow the same drawn waypoint, including a teleport's
    // single landing. A later state refresh is not needed to update the roof.
    if (refreshRoof) setRoofView();
  }

  // A teleport blinks: the token fades out where it stood and fades back in on the square the fight committed to. The run that started a blink owns it, so a move that takes over mid-blink cannot
  // be drawn half-hidden, and a run that is overtaken hands its blink back unless the run that replaced it blinks too.
  function setBlink(entry, on, run) {
    if (on) {
      entry.blinkRun = run;
      entry.node.classList.add("is-blinking");
    } else if (run == null || entry.blinkRun === run) {
      entry.blinkRun = 0;
      entry.node.classList.remove("is-blinking");
    }
  }

  // Make the browser apply the styles set so far, so a blink is really drawn invisible before the creature changes
  // square, and give the renderer a frame. requestAnimationFrame runs before the paint, so one callback is not yet a
  // drawn frame: the second one is. That is what lets a teleport keep the is-blinking transform 0s rule through the
  // relocation and the frame that draws it, so the destination cannot be animated into.
  const settle = node => { void node.offsetWidth; };
  // Hidden tabs can suspend frames indefinitely. Presentation must still release the caller's busy/AI loop;
  // visibility changes and a bounded fallback finish the wait without claiming a paint happened.
  const nextFrame = () => new Promise(resolve => {
    if (document.hidden) { resolve(); return; }
    let frame, timer, finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      cancelAnimationFrame(frame);
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
      resolve();
    };
    const onVisibility = () => { if (document.hidden) finish(); };
    document.addEventListener("visibilitychange", onVisibility);
    frame = requestAnimationFrame(finish);
    timer = setTimeout(finish, 100);
  });

  // A walk is one glide along its whole path, which the browser moves by itself: a slide per square would start and
  // stop on every square, and wait for the page whenever it is busy. The waypoints below still say which square the
  // creature is on (its height, the roofs), and the glide is let go of once it stands on the last one.
  function startGlide(entry, frames) {
    if (!entry.node.animate || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const {offsetX, offsetY} = entry.drawn, places = [entry.drawn, ...frames.map(frame => frame.to)], step = frames[0].delayMs;
    entry.glide = {at: performance.now(), step, places, node: entry.node.animate(places.map(({x, y}) => ({transform: tokenTransform(x + offsetX, y + offsetY)})),
      {duration: frames.length * step, easing: "linear", fill: "forwards"})};
    scene.request();
  }
  function endGlide(entry) {
    entry.glide?.node.cancel();
    entry.glide = null;
  }
  // A committed move is played once, at a steady pace, along the path the fight recorded, and it stops on the square
  // the fight committed to. The state that arrives afterwards asks for that same square, so there is nothing
  // left to move and nothing is replayed. Human moves, AI moves and forced moves all arrive here the same way.
  async function animateMove(id, path, {stepMs = 110, teleport = false} = {}) {
    const entry = tokens.get(id);
    if (!entry) return;
    const frames = moveFrames(path, {stepMs, teleport});
    if (!frames.length) return;
    // A second move for the same token takes over from the first, so two walks never fight over one position.
    const run = (entry.animationRun || 0) + 1;
    entry.animationRun = run;
    const landing = frames[frames.length - 1].to;
    entry.animating = true;
    entry.node.classList.add("is-moving");
    // The replacement owns visibility immediately; do not wait for the old fade timer to wake up.
    setBlink(entry, false);
    endGlide(entry);
    if (teleport) {
      // A blink must not slide: clearing the inline duration lets the is-blinking rule's transform 0s win.
      entry.node.style.transitionDuration = "";
    } else {
      entry.node.style.transitionDuration = "0s";
      startGlide(entry, frames);
    }
    // Being overtaken is checked after every await, not only before it: a move that starts during a blink's fade out
    // must not put the creature back on the square it was leaving, or clear a newer blink (the superseded run returns
    // and lets go of its own blink, so the move that replaced it is drawn from the beginning).
    const overtaken = () => setBlink(entry, false, run);
    let due = performance.now();
    for (const frame of frames) {
      if (entry.animationRun !== run) { overtaken(); return; }  // a newer move owns the token now
      if (frame.kind === "blink") {
        settle(entry.node);
        setBlink(entry, true, run);
        // Start the opacity transition before starting its clock, including for a newly drawn token.
        settle(entry.node);
        await new Promise(resolve => setTimeout(resolve, frame.delayMs));  // fade out where it stood
        if (entry.animationRun !== run) { overtaken(); return; }
        settle(entry.node);                                              // ...drawn invisible, and the slide is off
        placeToken(entry, frame.to.x, frame.to.y, frame.to.z);             // and it reappears on the committed square
        await nextFrame();                                               // one frame to draw it there...
        if (entry.animationRun !== run) { overtaken(); return; }
        await nextFrame();                                               // ...and one more, so the square is on the board
        if (entry.animationRun !== run) { overtaken(); return; }
        // A suspended frame is not a paint. Commit the destination's zero-duration transform before restoring
        // transitions, so a hidden/slow tab cannot later slide from the origin when it becomes visible.
        settle(entry.node);
        setBlink(entry, false, run);                                      // before lifting the blink, which would
        continue;                                                        // otherwise restart the 0.18s slide
      }
      placeToken(entry, frame.to.x, frame.to.y, frame.to.z);
      due += frame.delayMs;  // from the start of the walk, so the waypoints keep up with the glide
      await new Promise(resolve => setTimeout(resolve, due - performance.now()));
    }
    if (entry.animationRun !== run) { overtaken(); return; }
    entry.animating = false;
    placeToken(entry, landing.x, landing.y, landing.z);
    endGlide(entry);
    entry.node.classList.remove("is-moving");
    setBlink(entry, false, run);
    entry.node.style.transitionDuration = "";
  }

  // ------------------------------------------------------------ highlights
  function setHighlights({moves = [], path = [], areas = [], areaCells = [], line = null, approaches = [], targets = [], pending = null, aim: at = null} = {}) {
    markSvg.replaceChildren();
    roofMarkSvg.replaceChildren();
    const aboveRoof = point => point && roofRegions.some(region => {
      const roof = roofSettings(region, map.roofs);
      return roof.enabled && creatureHeightFt(point) >= roofWalkFt(region, map.roofs) && insideRoof(region, point);
    });
    const markLayer = point => aboveRoof(point) ? roofMarkSvg : markSvg;
    const drawRoute = (points, cls) => {
      let parent = null, span = [];
      const flush = () => { if (span.length > 1) svg('polyline', {points: span.map(p => `${p.x + .5},${p.y + .5}`).join(' '), class: cls}, parent); };
      for (let i = 1; i < points.length; i++) {
        const previous = points[i - 1], point = points[i];
        const layer = aboveRoof(previous) || aboveRoof(point) ? roofMarkSvg : markSvg;
        if (parent !== layer) { flush(); parent = layer; span = [previous, point]; }
        else span.push(point);
      }
      flush();
    };
    // A move on its way: the path and a pulsing outline where the token is going, until the fight answers.
    if (pending) {
      drawRoute(pending.path || [], 'tt-mark-path is-pending');
      svg("circle", {cx: pending.destination.x + 0.5, cy: pending.destination.y + 0.5, r: 0.42, class: "tt-mark-pending"}, markLayer(pending.destination));
    }
    // The token that is on its way breathes faintly and stays exactly where it stands. It is not moved ahead of the
    // fight, so there is nothing to snap back from and nothing to replay.
    for (const [id, entry] of tokens) entry.node.classList.toggle("is-pending", Boolean(pending) && id === pending.actorId);
    for (const cell of moves) svg("rect", {x: cell.x + 0.06, y: cell.y + 0.06, width: 0.88, height: 0.88, rx: 0.12, class: "tt-mark-move"}, markLayer(cell));
    // What the area would reach, in its true shape: at = {centre, from}.
    aim = areaCells.length ? aimRow(areaCells.map(cellXY), {centre: at?.centre && cellXY(at.centre), from: at?.from && cellXY(at.from)}, map, solid) : null;
    showAreas();
    for (const center of areas) svg("path", {d: `M${center.x + 0.5} ${center.y + 0.18} L${center.x + 0.82} ${center.y + 0.5} L${center.x + 0.5} ${center.y + 0.82} L${center.x + 0.18} ${center.y + 0.5} Z`, class: "tt-mark-center"}, roofMarkSvg);
    for (const cell of targets) {
      const width = cell.width || 1, height = cell.height || 1, scale = cell.scale || 1;
      svg("ellipse", {cx: cell.x + (cell.offsetX || 0) + width * scale / 2, cy: cell.y + (cell.offsetY || 0) + height * scale / 2,
        rx: width / 2 + 0.12, ry: height / 2 + 0.12, class: "tt-mark-target"}, markLayer(cell));
    }
    drawRoute(path, 'tt-mark-path');
    for (const {from, to} of approaches) {
      const ends = {x1: from.x + .5, y1: from.y + .5, x2: to.x + .5, y2: to.y + .5};
      svg("line", {...ends, class: "tt-bolt-glow"}, roofMarkSvg);
      svg("line", {...ends, class: "tt-bolt"}, roofMarkSvg);
    }
    if (line) svg("line", {x1: line.from.x + 0.5, y1: line.from.y + 0.5, x2: line.to.x + 0.5, y2: line.to.y + 0.5, class: `tt-mark-line ${line.blocked ? "is-blocked" : ""}`}, aboveRoof(line.from) || aboveRoof(line.to) ? roofMarkSvg : markSvg);
  }


  // ------------------------------------------------------------ light and fog
  // levels: what the server resolved for the viewers (0 dark, 1 dim, 2 bright). Without it the map is lit by its time of day.
  // A dark square somebody sees all the same (Truesight, their own square) is drawn dim, one that nobody sees is the fog's to cover.
  function setLight(payload, perceived = null, {sources = []} = {}) {
    const levels = payload?.cells ? decodeLightCells(payload.cells, map.width * map.height).map((level, i) => !perceived ? level : perceived[i] ? Math.max(level, 1) : 2) : null;
    // The editor's preview carries its placed sources inside the payload; the table's payload carries none.
    litLamps = [...(sources.length ? sources : payload?.sources || []).map(({x, y, dim_ft, bright_ft, color}) => ({x: x + .5, y: y + .5, reach: dim_ft / 5, full: Math.min(bright_ft, dim_ft) / 5, color}))];
    scene.setLight(levels, litLamps);
  }

  let zoneSeen = null;
  // What blocks sight on each square, built from the same scenery fog uses. Read by hover and by
  // remembered-fog snapshots (blockersAt); an empty map means no known blocker on that square.
  let sightCells = new Map(), sightGeometry = {};
  function updateSightBlockers(geometry = sightGeometry) {
    sightGeometry = geometry;
    const scenery = geometry.blockerGeometry || {walls: map.walls || [], trees: map.trees || [],
      objects: map.objects || [], blockedCells: [...(map.cells?.blocked || []), ...(map.cells?.sight || [])],
      centerlineCells: map.centerlineCells || []};
    sightCells = blockerCells(sightBlockerLines(scenery, lastZones, geometry.blockerHeights), map.width, map.height);
  }
  function blockersAt(x, y) { return sightCells.get(y * map.width + x) || []; }

  // seen: Uint8Array (1 = visible) or null for no fog; explored: Uint8Array of cells seen at any time, current sight
  // included (it is the accumulator's key, so it must not seed the accumulator); saved: Uint8Array of cells remembered
  // from an earlier session, read from the saved fog record, used once to seed the accumulator.
  const fogKeep = {};         // the last cut, kept while the sight stays the same (fog_presentation.js)
  function setFog(seen, explored = null, geometry = {}, saved = null) {
    setRoofView({seen, explored});
    zoneSeen = seen;
    updateSightBlockers(geometry);
    if (!seen) { fogKeep.cut = null; scene.setSight(null, null); return; }
    const {width, height} = map;
    const shown = {...geometry, polygons: roofPresentationPolygons(geometry.polygons || [], openRoofCells),
      tokenCells: fogTokenCells([...tokens.values()].map(entry => entry.data), closedRoofTops)};
    const cut = fogPresentationCut(shown, width, height, seen, FOG, fogKeep);
    if (fogKeep.cut === cut && fogKeep.explored === explored) return;
    Object.assign(fogKeep, {cut, explored});
    if (!explored) { scene.setSight(cut, cut); return; }
    // One picture per explored array: a viewer switch or a new map installs a new array, so it starts empty. Each
    // sight is added to it as it is drawn, so its edge is the sight line and not a row of squares.
    if (!explored.picture) {
      const all = explored.picture = document.createElement("canvas"), pen = all.getContext("2d");
      all.width = width * FOG; all.height = height * FOG;
      pen.fillStyle = "#fff";
      saved?.forEach((was, i) => { if (was) pen.fillRect(i % width * FOG, Math.floor(i / width) * FOG, FOG, FOG); });
    }
    paintFogMask(explored.picture.getContext("2d"), width, height, seen, shown, FOG);
    scene.setSight(cut, softFogCut(explored.picture, FOG, fogKeep, true));
  }

  // Remembered fog (fog_memory.js): {cells, ghosts}. The ground, walls and trees of a fight never change, so the painted
  // battlefield itself, dimmed, is the memory of them; areas, objects and creatures are drawn from the record of the
  // moment each square was last seen. It never shows a square the viewer has not seen.
  let lastRemembered = null;
  function setRemembered(next) {
    lastRemembered = next || null;
    drawThings();
    showAreas();
    rememberedSvg.replaceChildren();
    for (const index of lastRemembered?.ghosts || []) {
      const creature = lastRemembered.cells[index]?.tokens?.[0];
      if (!creature) continue;
      const x = index % map.width, y = Math.floor(index / map.width);
      const ghost = svg('g', {class: 'tt-remembered-token', 'data-x': x, 'data-y': y, 'data-token-id': creature.id || '',
        'pointer-events': 'none', opacity: 0.32, style: 'filter: grayscale(1)'}, rememberedSvg);
      svg('title', {}, ghost).textContent = `${creature.name || 'A creature'} was here when you last saw this square. They may have moved.`;
      svg('circle', {cx: x + 0.5, cy: y + 0.5, r: 0.34, fill: '#69717b', stroke: '#d3d7dd',
        'stroke-width': 0.025, 'stroke-dasharray': '0.05 0.05'}, ghost);
      if (creature.image) {
        svg('image', {x: x + 0.18, y: y + 0.18, width: 0.64, height: 0.64,
          href: creature.image, preserveAspectRatio: 'xMidYMid slice', style: 'clip-path: circle(50%)'}, ghost);
      } else svg('text', {x: x + 0.5, y: y + 0.5, class: 'tt-remembered-token-label',
        fill: '#eef0f3', 'font-size': 0.24, 'text-anchor': 'middle', 'dominant-baseline': 'central'}, ghost)
        .textContent = creature.label || initials(creature.name || '?');
    }
    syncRememberedTokens();
  }

  // What the board knows about a square right now, for the remembered-fog snapshot.
  function zonesAt(x, y) {
    return (zoneAt.get(`${x},${y}`) || []).map(entry => ({id: entry.zone.zone_id, owner: entry.zone.owner_id || null,
      name: entry.look.name, color: entry.edgeColor, material: entry.look.darkness ? "darkness" : entry.look.material}));
  }

  // ------------------------------------------------------------ zones and lights
  // presentation.zones -> rows for the painter (scene/areas.js), names and a tooltip.
  const zones = new Map();    // zone_id:radius -> {signature, nodes, zone, look, owner, cells}
  let rulesOverlay = false;
  try { rulesOverlay = localStorage.getItem("tt-rules-overlay") === "true"; } catch (_error) { /* storage off */ }
  let lastZones = [], lastZoneOptions = {};
  const zoneAt = new Map();   // "x,y" -> [entry] for the tooltip
  const ruleTerrainAt = new Map(); // "x,y" -> every static movement, hazard, or cover rule
  let zoneRound = 0;
  const zoneLamps = () => [...zones.values()].filter(({look, zone}) => look.light && zone.center)
    .map(({look: {light}, zone}) => ({x: zone.center.x + .5, y: zone.center.y + .5, reach: light.radiusCells, full: light.level === "dim" ? 0 : light.radiusCells * .55, color: light.color}));

  const creatureAt = id => { const token = tokens.get(id); return token && displayedCreature(token); };
  // Hands every area to the painter: the ones in play, then what is remembered of areas that have moved on since.
  function showAreas() {
    const rows = [], ghosts = (lastRemembered?.ghosts || []).map(index => [index % map.width, Math.floor(index / map.width), lastRemembered.cells[index]]);
    for (const [id, {zone, look, cells, edgeColor}] of zones) {
      const {mapTerrain} = zonePresentation(zone);
      if (mapTerrain && BAKED.has(look.material)) continue;   // painted with the ground
      const own = new Set(cells.map(cell => cell.join()));
      rows.push(areaRow(zone, look, cells, {id, map, solid, colour: edgeColor, high: areaHeightFt(zone, creatureAt) / 5,
        known: ghosts.filter(([x, y, was]) => own.has(`${x},${y}`) && (mapTerrain || was?.zones?.some(row => row.id === zone.zone_id))).map(([x, y]) => [x, y])}));
    }
    const lost = new Map();
    for (const [x, y, was] of ghosts) for (const zone of was?.zones || []) {
      if ((zoneAt.get(`${x},${y}`) || []).some(entry => entry.zone.zone_id === zone.id)) continue;
      if (!lost.has(zone.id)) lost.set(zone.id, {zone, cells: []});
      lost.get(zone.id).cells.push([x, y]);
    }
    for (const [id, {zone, cells}] of lost) rows.push(areaRow({zone_id: id, trigger_profile: {shape: "painted"}}, {material: zone.material || "generic", color: zone.color, darkness: zone.material === "darkness"}, cells,
      {id: `memory:${id}`, map, solid, colour: zone.color, known: cells}));
    const hazard = map.cells?.hazard || [];
    if (hazard.length) rows.push(areaRow({zone_id: "hazard", owner_id: null, trigger_profile: {map: true, shape: "painted"}}, {material: "generic", color: "#9b5de0"}, hazard.map(cellXY), {id: "hazard", map, solid, colour: "#9b5de0", known: ghosts.map(([x, y]) => [x, y])}));
    scene.setAreas(aim ? [...rows, aim] : rows);
  }

  // The hatching of the rules overlay, the borders inside an area of parts, and the name.
  function zoneMarks(zone, look, cells, edgeColor) {
    const presentation = zonePresentation(zone, rulesOverlay), group = svg("g", {class: "tt-zone-edge"}, hatchSvg);
    group.style.setProperty("--tt-zone-team", edgeColor);
    if (presentation.hatch && look.difficult) {
      // A dark underline keeps the hatch readable on pale materials (ash, ice) as well as dark ones.
      const hatch = hatchPath(cells);
      svg("path", {d: hatch, class: `tt-zone-hatch-shadow is-${look.difficult}`}, group);
      svg("path", {d: hatch, class: `tt-zone-hatch is-${look.difficult}`, style: look.difficult === "hostile" ? `stroke: ${edgeColor}` : null}, group);
    }
    const warning = zone.trigger_profile?.visual?.warning;
    if (rulesOverlay || warning) {
      const d = outlinePath(cellOutline(cells));
      if (warning) svg("path", {d, class: "tt-zone-halo"}, group);
      svg("path", {d, class: "tt-zone-outline", stroke: edgeColor}, group);
    }
    // An area divided into parts shows its inner borders: the same thirds the fight counts (combat/joined_areas.py _band).
    const parts = zone.trigger_profile?.parts;
    if (parts) {
      const box = cellBounds(cells), {width: wide, height: high} = box;
      for (let n = 1; n < parts; n += 1) {
        const x = box.minX + Math.ceil(n * wide / parts), y = box.minY + Math.ceil(n * high / parts);
        svg("path", {d: `M${x} ${box.minY}V${box.minY + high}M${box.minX} ${y}H${box.minX + wide}`, class: "tt-zone-outline", stroke: edgeColor}, group);
      }
    }
    if (presentation.mapTerrain && !rulesOverlay) return [group];   // scenery is described when pointed at, never named on the map
    const label = el("div", "tt-zone-label", zoneLabels);
    label.textContent = look.name;
    if (!presentation.label) label.classList.add("tt-zone-label-hover");
    label.style.setProperty("--tt-zone-team", edgeColor);
    const anchor = labelAnchor(cells);
    label.style.left = `${anchor.x * CELL}px`;
    label.style.top = `${anchor.y * CELL}px`;
    label.classList.toggle("is-inside", anchor.y <= 0);
    return [group, label];
  }


  // zones: presentation.zones.  round: the current round (for rounds left).  teamOf(owner_id)
  // returns the owner's team colour, or {color, owner} to also name the owner in the tooltip.
  function setZones(list, {round = 0, teamOf = null} = {}) {
    lastZones = list; lastZoneOptions = {round, teamOf};
    zoneRound = Number(round) || 0;
    const seen = new Set();
    for (const zone of zoneList(list)) {
      // One ability can send out several rings under one id (a near aura and a far one): each is an area of its own.
      const id = `${zone.zone_id}:${zone.radius_cells}`;
      seen.add(id);
      const look = zoneLook(zone);
      const team = teamOf ? teamOf(zone.owner_id) : null;
      const teamColor = typeof team === "string" ? team : team?.color || null;
      const cells = zone.affected_cells.map(cellXY)
        .filter(([x, y]) => Number.isInteger(x) && Number.isInteger(y) && x >= 0 && y >= 0 && x < map.width && y < map.height);
      if (!cells.length) continue;
      const signature = JSON.stringify([cells, look, teamColor, zone.center, zone.radius_cells]);
      let entry = zones.get(id);
      if (entry && entry.signature !== signature) { removeNodes(entry.nodes); entry = null; }
      if (!entry) {
        entry = {signature, edgeColor: teamColor || look.color, nodes: zoneMarks(zone, look, cells, teamColor || look.color)};
        zones.set(id, entry);
      }
      Object.assign(entry, {zone, look, cells, owner: typeof team === "object" && team ? team.owner || null : null,
                            foe: typeof team === "object" && team ? Boolean(team.foe) : null});
    }
    for (const [id, entry] of zones) if (!seen.has(id)) { removeNodes(entry.nodes); zones.delete(id); }
    zoneAt.clear();
    for (const entry of zones.values()) for (const [x, y] of entry.cells) {
      const key = `${x},${y}`;
      if (!zoneAt.has(key)) zoneAt.set(key, []);
      zoneAt.get(key).push(entry);
    }
    tipKey = "";
    baked = JSON.stringify([...zones.values()].filter(({zone, look}) => zonePresentation(zone).mapTerrain && BAKED.has(look.material)).map(({look, cells}) => ({material: look.material, cells})));
    paintMap();
    updateSightBlockers();
    showAreas();
    setRoofView();
  }
  function setRulesOverlay(enabled) {
    rulesOverlay = Boolean(enabled);
    try { localStorage.setItem("tt-rules-overlay", String(rulesOverlay)); } catch (_error) { /* storage off */ }
    drawRuleTerrain();
    for (const [id, entry] of zones) { removeNodes(entry.nodes); zones.delete(id); }
    setZones(lastZones, lastZoneOptions);
  }

  function removeNodes(nodes) { for (const node of nodes) node?.remove(); }

  // Hovering a zone names it and says what it does. It is the shared hover card, so it stays up while the pointer
  // travels onto it, scrolls there and can be selected, and a long one (Darkness and its four
  // riders, then a Court) scrolls instead of running off the bottom of the screen.
  const ZONE_TIP_DELAY_MS = 900;
  // Ground alone waits longer before its card appears (hovering the types of ground
  // "2 seconds actually"), so a plain square's material card never flashes under a moving pointer.
  const GROUND_TIP_DELAY_MS = 2000;
  const tip = hover.node;
  let movement = null;
  function setMovementExplanation(next) {
    if (next === movement) return;
    if (JSON.stringify(next) !== JSON.stringify(movement)) {
      // Destination cards may mix readable rules with costs/refusals that are
      // valid only for this movement snapshot. Invalidate them even while
      // approached, hovered or selected; keep the other cards' reading policy.
      if (card.movement && !card.owner) {
        cancelTipTimer();
        hideCard();
      } else cancelTip();
    }
    movement = next || null;
  }
  let tipKey = "";
  function hideTip() {
    for (const entry of zones.values()) for (const node of entry.nodes) node.classList?.remove("is-hovered");
    tipKey = "";
    if (hover.interacting) return;   // keep the text being read/selected; token movement still resets the summary
    if (!card.movement && hover.ownsPointer()) return;
    if (card.movement && card.owner) showCard(card.owner);
    else hideCard();
  }
  // The screen box of the square under the pointer: the card is placed beside it and never on top of it.
  function cellScreenBox(cell) {
    if (!cell) return null;
    const rect = viewport.getBoundingClientRect();
    const size = CELL * view.zoom;
    const left = rect.left + view.x + cell.x * size;
    const top = rect.top + view.y + cell.y * size;
    return {left, top, right: left + size, bottom: top + size};
  }
  function showTip(event) {
    // Token hover keeps the creature's HP, conditions and companion together.
    // Occupied tokens never inherit their square's destination/zone card.
    if (event.tokenId) {
      hideTip();
      const entry = tokens.get(event.tokenId);
      if (entry && event.tokenId === movement?.summary?.actor_id) {
        showCard(entry, movementTooltip(movement.summary, {summary: true}));
      }
      return;
    }
    const cell = event.buttons ? null : cellAt(event.clientX, event.clientY);
    const shown = cell && (!zoneSeen || zoneSeen[cell.y * map.width + cell.x]);
    const ghost = cell && zoneSeen && !shown && lastRemembered?.ghosts.includes(cell.y * map.width + cell.x);
    const creatureMemory = ghost ? rememberedCreatureTip(lastRemembered.cells[cell.y * map.width + cell.x], cell.x, cell.y) : null;
    const unseenOccluders = cell && !shown ? (heightCards.get(`${cell.x},${cell.y}`) || []).filter(card => /^(wall|tree|building)\b/i.test(card.title || "")) : [];
    const unseenObscuringZones = cell && !shown
      ? (zoneAt.get(`${cell.x},${cell.y}`) || []).filter(entry => entry.look?.obscured === "heavy" || entry.look?.darkness === true)
      : [];
    const ground = shown ? groundTooltip(cell) : null;
    const structures = shown ? heightCards.get(`${cell.x},${cell.y}`) : null;
    const unseenZones = unseenObscuringZones.length ? unseenObscuringZones : null;
    const found = shown ? (zoneAt.get(`${cell.x},${cell.y}`) || null) : unseenZones;
    // A zone's sight entry and its area are the same source, not
    // two objects. Prefer its full rules card; keep independent and remembered
    // blockers (and entries outside the hovered zone's footprint) readable.
    const describedZones = new Set((shown ? found || [] : []).map(entry => entry.zone.zone_id));
    const blockerNames = cell ? [...new Set((shown ? blockersAt(cell.x, cell.y) :
      ghost ? lastRemembered.cells[cell.y * map.width + cell.x]?.blockers || [] : [])
      .filter(stroke => !stroke.zone_id || !describedZones.has(stroke.zone_id))
      .map(stroke => stroke.name).filter(Boolean))] : [];
    const zoneOwnerName = entry => entry.owner || entry.zone?.owner_id || entry.zone?.applied_by || null;
    const leads = [];
    if (cell && !shown) {
      const obscuring = (found || []).find(entry => entry.look?.obscured === "heavy" || entry.look?.darkness === true);
      if (obscuring) {
        const title = obscuring.look?.name || "this zone";
        const owner = zoneOwnerName(obscuring);
        leads.push(`You can't see in here: ${title}${owner ? ` (${owner})` : ""} \u2014 heavily obscured.`);
      }
    }
    for (const entry of zones.values()) for (const node of entry.nodes) node.classList?.toggle("is-hovered", !rulesOverlay && (found || []).includes(entry) && node.classList.contains("tt-zone-label-hover"));
    const move = movementTooltip(cell && movement?.destinations?.[`${cell.x},${cell.y}`]);
    // Every on-board square gets a card, so it can name its coordinate; off-board there is no square to name.
    if (!cell) { hideTip(); return; }
    const key = `${cell?.x},${cell?.y}|${event.tokenId || ""}|${(found || []).map(entry => `${entry.zone.zone_id}:${entry.zone.duration_rounds ?? ""}:${entry.zone.created_round ?? ""}`).join("|")}|${ground ? ground.title : ""}|${JSON.stringify(move)}|${JSON.stringify(structures || [])}|${leads.join("|")}|${ghost ? "ghost" : ""}|${creatureMemory || ''}|${blockerNames.join("|")}`;
    const build = node => {
      node.replaceChildren();
      for (const line of leads) el("span", "tt-zone-tip-item", node).textContent = line;
      if (ghost) el("span", "tt-zone-tip-item", node).textContent = creatureMemory || REMEMBERED_TIP;
      for (const name of blockerNames) {
        const item = el("div", "tt-zone-tip-item", node);
        el("b", "", item).textContent = name;
        el("span", "", item).textContent = ghost ? "Last seen here; its current state is unknown." : "It blocks sight behind it.";
      }
      // An unseen known obstruction explains the dark square, but does not
      // expose its current duration, concentration or other live zone details.
      for (const entry of shown ? found || [] : []) {
        const {title, lines} = zoneTooltip(entry.zone, entry.look, {round: zoneRound, owner: entry.owner, foe: entry.foe});
        const item = el("div", "tt-zone-tip-item", node);
        const heading = el("b", "", item);
        heading.textContent = title;
        heading.style.setProperty("--tt-zone-team", entry.edgeColor);
        for (const line of lines) el("span", "", item).textContent = line;
        if (entry.zone.rules) {
          const rules = el("details", "", item);
          el("summary", "", rules).textContent = "Full rules";
          rules.insertAdjacentHTML("beforeend", entry.zone.rules);
        }
      }
      for (const card of structures || []) {
        const item = el('div', 'tt-zone-tip-item', node);
        el('b', '', item).textContent = card.title;
        for (const line of card.lines) el('span', '', item).textContent = line;
      }
      if (move) {
        const item = el("div", "tt-zone-tip-item tt-movement-tip", node);
        el("b", "", item).textContent = move.title;
        for (const line of move.lines) el("span", "", item).textContent = line;
      }
      if (ground) {
        const item = el("div", "tt-zone-tip-item tt-ground-tip", node);
        el("b", "", item).textContent = ground.title;
        for (const line of ground.lines) el("span", "", item).textContent = line;
      }
      el("div", "tt-square-coord", node).textContent = squareCoordText(cell);
    };
    // bridge: "card" - this card belongs to the square the pointer is resting on, not to an element, so moving to
    // the next square dismisses it while moving onto the card keeps it.
    tip.className = "tt-hovercard tt-zone-tip";
    hover.open({anchor: {x: event.clientX, y: event.clientY}, avoid: cellScreenBox(cell), bridge: "card",
                key: tipKey === key ? null : key, build: tipKey === key ? null : build});
    card.movement = Boolean(move);
  }

  // ------------------------------------------------------------ effects
  function floatText(x, y, text, kind = "damage") {
    const node = el("div", `tt-float tt-float-${kind}`, fx);
    node.textContent = text;
    node.style.left = `${(x + 0.5) * CELL}px`;
    node.style.top = `${y * CELL}px`;
    setTimeout(() => node.remove(), 1600);
  }

  // The short pictures of a batch of events (strikes.js), each played when the table reaches its event: strikes(events)(row).
  // Only what the viewers can see is shown.
  const middle = at => [at.x + .5, at.y + .5];
  function struckAt(id) {
    const entry = tokens.get(id), size = entry?.data.size || 1, at = entry && (entry.drawn || entry.data);
    return entry && !entry.data.hidden ? {x: at.x + (size - 1) / 2, y: at.y + (size - 1) / 2, size, flesh: !entry.data.object && !entry.data.summoned} : undefined;
  }
  function strikes(events) {
    const pictures = strikePictures(events, struckAt);
    const shown = at => !zoneSeen || zoneSeen[Math.floor(at.y) * map.width + Math.floor(at.x)];
    return row => {
      for (const {from, to, ...look} of pictures(row))
        if (to && shown(to) && (!from || shown(from))) {
          scene.burst({...look, to: middle(to), from: middle(from || to)});
          sound(look);
        }
    };
  }

  // The marks a fight has left before this page opened it.
  function recall(events) { scene.mark(traces(events, struckAt).map(({from, to, mark}) => ({mark, to: middle(to), from: middle(from || to)}))); }

  function setDraft(builder) {
    draftSvg.replaceChildren();
    if (builder) builder(draftSvg, {svg, drawWall});
  }
  // The outline of a wall being drawn or pointed at in the editor.
  function drawWall(parent, {shape, points = []}, extraClass = "") {
    const [[x, y] = [0, 0], [u, v] = [0, 0]] = points, cls = `tt-wall ${extraClass}`;
    if (shape === "rect") return svg("rect", {x: Math.min(x, u), y: Math.min(y, v), width: Math.abs(u - x), height: Math.abs(v - y), rx: 0.06, class: cls}, parent);
    if (shape === "circle") return svg("circle", {cx: x, cy: y, r: Math.hypot(u - x, v - y), class: cls}, parent);
    return svg("polyline", {points: points.map(p => p.join(",")).join(" "), class: cls}, parent);
  }

  // ------------------------------------------------------------ pan and zoom
  function clampZoom(value) { return Math.min(4, Math.max(0.08, value)); }

  // Fit holds while the viewport changes size (the action bar growing, panels, fullscreen, the window)
  // until the player zooms, pans or centres the view themselves.
  let fitted = false, pane = {width: 0, height: 0};
  const measure = () => { const {width, height} = viewport.getBoundingClientRect(); pane = {width, height}; };
  if (globalThis.ResizeObserver) new ResizeObserver(() => { measure(); if (fitted) fit(fitted); else showView(view); }).observe(viewport);

  function zoomBy(factor, clientX, clientY) {
    fitted = false;
    const rect = viewport.getBoundingClientRect();
    const px = (clientX ?? rect.left + rect.width / 2) - rect.left;
    const py = (clientY ?? rect.top + rect.height / 2) - rect.top;
    const next = clampZoom(view.zoom * factor);
    view.x = px - (px - view.x) * (next / view.zoom);
    view.y = py - (py - view.y) * (next / view.zoom);
    view.zoom = next;
    applyView();
  }

  function fit({x = 0, y = 0, width = map.width, height = map.height} = {}) {
    fitted = {x, y, width, height};
    const rect = viewport.getBoundingClientRect();
    const zoom = clampZoom(Math.min(rect.width / (width * CELL), rect.height / (height * CELL)) * 0.96);
    view.zoom = zoom;
    view.x = rect.width / 2 - (x + width / 2) * CELL * zoom;
    view.y = rect.height / 2 - (y + height / 2) * CELL * zoom;
    applyView();
  }

  function frameFighters() {
    const visible = [...tokens.values()].map(t => t.data).filter(t => !t.hidden && !t.object && !t.item);
    if (!visible.length) return fit();
    const bounds = (axis, size, limit) => [
      Math.max(0, Math.min(...visible.map(t => t[axis])) - 4),
      Math.min(limit, Math.max(...visible.map(t => t[axis] + t[size])) + 4),
    ];
    const [x, right] = bounds("x", "size", map.width);
    const [y, bottom] = bounds("y", "height", map.height);
    fit({x, y, width: right - x, height: bottom - y});
  }

  function centerOn(x, y) {
    fitted = false;
    const rect = viewport.getBoundingClientRect();
    view.x = rect.width / 2 - (x + 0.5) * CELL * view.zoom;
    view.y = rect.height / 2 - (y + 0.5) * CELL * view.zoom;
    applyView();
  }

  function panBy(dx, dy) {
    fitted = false;
    cancelTip();
    view.x += dx; view.y += dy;
    applyView();
  }

  function cellAt(clientX, clientY, {continuous = false} = {}) {
    const rect = viewport.getBoundingClientRect();
    const bx = (clientX - rect.left - view.x) / (CELL * view.zoom);
    const by = (clientY - rect.top - view.y) / (CELL * view.zoom);
    if (continuous) return {x: bx, y: by};
    const x = Math.floor(bx), y = Math.floor(by);
    return x >= 0 && y >= 0 && x < map.width && y < map.height ? {x, y} : null;
  }

  // The height, in squares above the floor, of the token drawn in this square (0 when the square is
  // empty or its token stands on the ground). The map ruler attaches it to its ends so its length
  // counts height as the engine's third axis does. A token hidden by fog reads as ground, so
  // height never leaks through it; with several tokens on one square the highest is measured.
  // The engine stores altitude in whole five-foot steps (Position.z is an int), so a drawn height that
  // is not a whole square (an altitude like 7 ft, or a mid-flight animation) is rounded to the nearest
  // step; otherwise the ruler would report feet the engine can never choose.
  function heightAtCell(x, y) {
    let top = 0;
    for (const entry of tokens.values()) {
      const {data} = entry;
      if (data.hidden) continue;
      const drawn = entry.drawn || data;
      const width = Math.max(1, Number(data.size) || 1);
      const depth = Math.max(1, Number(data.height) || width);
      if (x >= drawn.x && y >= drawn.y && x < drawn.x + width && y < drawn.y + depth) {
        const height = Math.round(Number(drawn.z ?? creatureHeightFt(data) / 5) || 0);
        if (height > top) top = height;
      }
    }
    return top;
  }

  let drag = null;
  viewport.addEventListener("wheel", event => {
    event.preventDefault();
    zoomBy(Math.exp(-event.deltaY * 0.0015), event.clientX, event.clientY);
  }, {passive: false});
  viewport.addEventListener("contextmenu", event => event.preventDefault());
  viewport.addEventListener("pointermove", scene.wake);
  viewport.addEventListener("pointerdown", event => {
    if (handlers.onPointerDown?.(event, cellAt(event.clientX, event.clientY, {continuous: true})) === true) return;
    // With the ruler on the table, the right button measures (ruler.js) or opens the browser menu and
    // never pans. Leaving drag empty here also keeps a right release
    // from reaching onCellClick. Elsewhere a right-drag pans as it always did.
    if (event.button === 2 && options.rightDragMeasures) return;
    drag = {id: event.pointerId, sx: event.clientX, sy: event.clientY, vx: view.x, vy: view.y, moved: false, button: event.button};
    viewport.setPointerCapture(event.pointerId);
  });
  viewport.addEventListener("pointermove", event => {
    if (handlers.onPointerMove?.(event, cellAt(event.clientX, event.clientY, {continuous: true})) === true) return;
    if (drag && drag.id === event.pointerId) {
      const dx = event.clientX - drag.sx, dy = event.clientY - drag.sy;
      if (!drag.moved && Math.hypot(dx, dy) > 5) { drag.moved = true; viewport.classList.add("is-panning"); }
      if (drag.moved) { fitted = false; view.x = drag.vx + dx; view.y = drag.vy + dy; applyView(); }
      return;
    }
    handlers.onCellHover?.(cellAt(event.clientX, event.clientY), event);
  });
  const endDrag = event => {
    if (handlers.onPointerUp?.(event, cellAt(event.clientX, event.clientY, {continuous: true})) === true) { drag = null; return; }
    if (!drag || drag.id !== event.pointerId) return;
    const wasClick = !drag.moved && drag.button === 0;
    drag = null;
    viewport.classList.remove("is-panning");
    if (wasClick) handlers.onCellClick?.(cellAt(event.clientX, event.clientY), event);
  };
  viewport.addEventListener("pointerup", endDrag);
  viewport.addEventListener("pointercancel", () => { drag = null; viewport.classList.remove("is-panning"); });
  viewport.addEventListener("pointerleave", () => handlers.onCellHover?.(null));
  // The zone card waits for the pointer to rest, like the browser's own tooltip (instant, it covered
  // the Darkness they were trying to move through); moving on hides it until the pointer rests again.
  // Exception: moving ONTO the card, or across the gap between the square and the card, keeps it
  // up. Only moving to another square, or off the map, dismisses it. The shared card owns the actual closing.
  let tipTimer = null;
  let tokenTipTimer = null;
  const cancelZoneTipTimer = () => { clearTimeout(tipTimer); tipTimer = null; };
  const cancelTipTimer = () => {
    cancelZoneTipTimer();
    clearTimeout(tokenTipTimer); tokenTipTimer = null;
  };
  // Token and zone opens belong to the board even while another shared-card client owns the popup.
  // Cancel their delayed work for user dismissal or when another client replaces the card. A board opening its own
  // card is not a dismissal of the movement summary it already scheduled.
  hover.onDismiss?.((reason, isIncomingOwner) => {
    if (reason !== "close" && !(reason === "replacement" && isIncomingOwner)) cancelTipTimer();
  });
  const cancelTip = event => {
    cancelTipTimer();
    // A map press or map zoom is an explicit action, not a snapshot refresh.
    // The body popup consumes its own events before they can reach this handler.
    if (event && !card.owner) hover.close();
    else hideTip();
  };
  viewport.addEventListener("pointermove", event => {
    // Token pointermove events keep the independent 500 ms card timer alive; pointerleave cancels it.
    cancelZoneTipTimer();
    // Keep the shared pointer current even in event hosts without document
    // capture. Refresh guards below must use this move, not the opening anchor.
    if (hover.isOpen) hover.releasePointer(event);
    const tokenId = [...tokens].find(([, entry]) => entry.node === event.target?.closest?.(".tt-token"))?.[0];
    const cell = cellAt(event.clientX, event.clientY);
    const key = cell ? `${cell.x},${cell.y}` : "";
    const remembered = Boolean(cell && zoneSeen && !zoneSeen[cell.y * map.width + cell.x]
      && lastRemembered?.ghosts.includes(cell.y * map.width + cell.x));
    // The token is part of the hover bridge, but resting on it must still schedule its movement summary.
    const pointerInCardBridge = hover.ownsPointer({x: event.clientX, y: event.clientY})
      && (!tokenId || hover.trigger !== tokens.get(tokenId)?.node);
    if (pointerInCardBridge) {
      cancelTipTimer();
      // A remembered square can sit inside another card's broad approach
      // corridor. Keep the open card during travel, but let a deliberate rest
      // on that square replace it with the last-seen explanation.
      if (remembered && !event.buttons) {
        const rest = {clientX: event.clientX, clientY: event.clientY, buttons: 0, tokenId: null};
        tipTimer = setTimeout(() => { tipTimer = null; showTip(rest); }, GROUND_TIP_DELAY_MS);
      }
      return;
    }
    hideTip();
    if (drag?.moved || event.buttons) return;
    const quick = Boolean((key && zoneAt.get(key)?.length) || (key && movement?.destinations?.[key]));
    if (!cell && !tokenId) return;
    const rest = {clientX: event.clientX, clientY: event.clientY, buttons: 0, tokenId};
    tipTimer = setTimeout(() => { tipTimer = null; showTip(rest); }, quick || tokenId ? ZONE_TIP_DELAY_MS : GROUND_TIP_DELAY_MS);
  });
  viewport.addEventListener("pointerleave", event => {
    cancelTipTimer();
    hover.releasePointer(event);
  });
  viewport.addEventListener("pointerdown", cancelTip);
  viewport.addEventListener("wheel", cancelTip, {passive: true});

  measure();
  applyView();
  return {
    element: board, viewport, setMap, setTokens, setRoofView, closeHoverCard, setZones, setRulesOverlay, setMovementExplanation, animateMove, recall, setHighlights, setFog, setLight, setRemembered, showTip, hideTip, zonesAt, blockersAt, thingAt, strikes, glide, floatText, setDraft,
    wipe: scene.wipe, firstMap: scene.first, zoomBy, panBy, fit, frameFighters, centerOn, cellAt, heightAtCell, get view() { return {...view}; }, get map() { return map; }, get roofs() { return roofFades; },  // how much each painted roof covers now, 0 to 1
    tokenNode: id => tokens.get(id)?.node,
  };
}
