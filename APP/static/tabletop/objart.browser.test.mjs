// Opt-in contact sheet for every drawn map asset. It renders the real board (board.js, the same module the
// table and the editor use) with every placed object, every terrain look, trees, great trees and bamboo, half on
// a wooden floor and half on grass, and saves screenshots for a person to judge.
//   OBJART_BROWSER=1 node --test APP/static/tabletop/objart.browser.test.mjs
// Screenshots go to OBJART_OUT (a temporary folder, deleted afterwards, when it is unset).
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile, mkdir, mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve, sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {launch} from '../../tests/playwright.mjs';

const root = fileURLToPath(new URL('../../', import.meta.url));

// A screenshot folder per test: OBJART_OUT when the lead gives one, else a temp folder cleaned after the test.
async function outDir(t) {
  const dir = process.env.OBJART_OUT || await mkdtemp(join(tmpdir(), 'objart-'));
  if (!process.env.OBJART_OUT) t.after(() => rm(dir, {recursive: true, force: true}));
  return dir;
}

// Every asset, where it stands on the sheet, and the label printed under it.
export const SHEET_OBJECTS = [
  ['barricade', {}], ['wall_section', {}], ['pillar', {}], ['statue', {}], ['ice_block', {}], ['crate', {}], ['barrel', {}],
  ['chest', {}], ['cart', {}], ['banner', {}], ['rope', {}], ['vine', {}], ['bell', {}], ['custom', {}],
  ['chest', {open: true}, 'chest open'], ['cart', {rotation: 90}, 'cart 90°'], ['banner', {rotation: 180}, 'banner 180°'],
  ['barricade', {rotation: 90}, 'barricade 90°'], ['wall_section', {rotation: 90}, 'wall 90°'], ['statue', {rotation: 270}, 'statue 270°'],
  ['bell', {rotation: 90}, 'bell 90°'],
];
const LOOKS = ['boulder', 'bamboo_clump', 'broken_tiles', 'lantern', 'low_wall', 'pillar_rubble', 'roots', 'rubble', 'scree', 'statue_plinth', 'stones'];

const HARNESS = `<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/static/themes.css">
<link rel="stylesheet" href="/static/tabletop/tabletop.css">
<style>html,body{margin:0;background:#111;} #vp{position:relative;width:1088px;height:1600px;overflow:hidden;}
.lbl{position:absolute;width:128px;margin-left:-32px;text-align:center;font:600 10px/1.1 sans-serif;color:#fff;
text-shadow:0 0 3px #000,0 0 3px #000;pointer-events:none;z-index:50}</style></head>
<body><div id="vp"></div><script type="module">
import {createBoard, OBJECT_FACE} from '/static/tabletop/board.js';
const objects = ${JSON.stringify(SHEET_OBJECTS)}, looks = ${JSON.stringify(LOOKS)};
const W = 17, H = 25, half = 8;
const vp = document.getElementById('vp');
const board = createBoard(vp, {});
// Left half wood, right half grass; each half holds the same assets.
const grass = [];
for (let y = 0; y < H; y += 1) for (let x = half + 1; x < W; x += 1) grass.push([x, y]);
const labels = [], tokens = [], rule = [], trees = [], bamboo = [];
for (const [side, x0] of [['wood', 0], ['grass', half + 1]]) {
  objects.forEach(([kind, opts, label], i) => {
    const x = x0 + (i % 4) * 2, y = Math.floor(i / 4) * 2;
    tokens.push({id: side + i, x, y, kind, name: kind, object: true, label: OBJECT_FACE[kind], hp: 5, maxHp: 5, color: '#a08a5c', ...opts});
    labels.push([x, y, label || kind]);
  });
  looks.forEach((look, i) => {
    const x = x0 + (i % 4) * 2, y = 12 + Math.floor(i / 4) * 2;
    const type = look === 'roots' || look === 'scree' || look === 'stones' || look === 'broken_tiles' ? 'DIFFICULT' : 'SIMPLE_COVER';
    rule.push({type, look, cells: [[x, y]]});
    labels.push([x, y, look]);
  });
  trees.push({x: x0 + 1, y: 19, size: 1, seed: 3});
  labels.push([x0 + 1, 19, 'tree']);
  trees.push({x: x0 + 5, y: 18, size: 2, seed: 5});
  labels.push([x0 + 5.5, 19, 'great tree']);
  const patch = [];
  for (let dy = 0; dy < 2; dy += 1) for (let dx = 0; dx < 2; dx += 1) patch.push([x0 + 1 + dx, 22 + dy]);
  bamboo.push(patch); labels.push([x0 + 1.5, 23, 'bamboo 2x2']);
  bamboo.push([[x0 + 5, 23]]); labels.push([x0 + 5, 23, 'bamboo 1']);
}
board.setMap({width: W, height: H, centerlineCells: [], background: {url: null, opacity: 1, style: 'wood', seed: 4},
  display: {gridOpacity: 0.3, detail: 1, blend: 0}, walls: [], trees,
  cells: {blocked: [], sight: [], cover: [], hazard: [], difficult: []}, ruleTerrain: rule, ground: {},
  floors: [{style: 'grass', cells: grass}]});
board.setZones(bamboo.map((cells, i) => ({zone_id: 'bamboo' + i, owner_id: null, active: true, affected_cells: cells,
  trigger_profile: {kind: 'TYPED', map: true, name: 'Bamboo thicket', difficult: true, visual: {material: 'bamboo', obscured: 'light'}}})));
board.setTokens(tokens);
for (const [x, y, text] of labels) {
  const node = document.createElement('div');
  node.className = 'lbl'; node.textContent = text;
  node.style.left = x * 64 + 'px'; node.style.top = (y * 64 + 64) + 'px';
  board.element.appendChild(node);
}
window.sheetReady = true;
</script></body></html>`;

test('contact sheet of every map asset on wood and grass', {skip: process.env.OBJART_BROWSER !== '1'}, async t => {
  const out = await outDir(t);
  const server = createServer(async (request, response) => {
    const path = new URL(request.url, 'http://localhost').pathname;
    if (path === '/sheet') { response.writeHead(200, {'content-type': 'text/html'}); response.end(HARNESS); return; }
    const file = resolve(root, `.${path}`);
    if (!file.startsWith(resolve(root) + sep)) { response.writeHead(404); response.end(); return; }
    try {
      const contents = await readFile(file);
      const type = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'application/octet-stream';
      response.writeHead(200, {'content-type': type}); response.end(contents);
    } catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  await mkdir(out, {recursive: true});
  let browser;
  try {
    browser = await launch();
    const origin = `http://127.0.0.1:${server.address().port}`;
    for (const [scale, zoom, name] of [[1, 1, 'sheet-1x.png'], [2, 1, 'sheet-2x.png'], [1, 0.75, 'sheet-48px.png']]) {
      const page = await browser.newPage({viewport: {width: 1088, height: 1600}, deviceScaleFactor: scale});
      const errors = [];
      page.on('pageerror', error => errors.push(String(error)));
      await page.goto(`${origin}/sheet`);
      await page.waitForFunction(() => window.sheetReady, null, {timeout: 15000});
      await page.waitForFunction(() => [...document.querySelectorAll('canvas.tt-tree-raster')].every(c => !c.hidden && c.dataset.ready), null, {timeout: 20000});
      await page.evaluate(zoom => {
        const board = document.querySelector('.tt-board');
        board.style.transform = `translate(0px, 0px) scale(${zoom})`; board.style.transformOrigin = '0 0';
      }, zoom);
      await page.waitForTimeout(400);
      assert.deepEqual(errors, []);
      assert.equal(await page.locator('.tt-token.is-object').count(), SHEET_OBJECTS.length * 2);
      await page.screenshot({path: join(out, name), clip: {x: 0, y: 0, width: Math.ceil(1088 * zoom), height: Math.ceil(1600 * zoom)}});
      if (scale === 2) {
        // Close-ups at 2x: the objects, the terrain looks, and the trees and bamboo.
        await page.screenshot({path: join(out, 'objects-2x.png'), clip: {x: 0, y: 0, width: 1088, height: 12 * 64}});
        await page.screenshot({path: join(out, 'terrain-2x.png'), clip: {x: 0, y: 12 * 64, width: 1088, height: 6 * 64}});
        await page.screenshot({path: join(out, 'flora-2x.png'), clip: {x: 0, y: 16.5 * 64, width: 1088, height: 8.5 * 64}});
      }
      await page.close();
    }
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});

// The real map editor (mapeditor.html, every API call answered here) with each prop, terrain look and tree placed on
// a wooden floor: the same page the owner uses, never the live service.
test('the real map editor shows the new assets', {skip: process.env.OBJART_BROWSER !== '1'}, async t => {
  const out = await outDir(t);
  const server = createServer(async (request, response) => {
    const path = new URL(request.url, 'http://localhost').pathname;
    const file = resolve(root, path === '/tabletop/maps' ? 'static/tabletop/mapeditor.html' : `.${path}`);
    if (!file.startsWith(resolve(root) + sep)) { response.writeHead(404); response.end(); return; }
    try {
      const contents = await readFile(file);
      const type = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : file.endsWith('.html') ? 'text/html' : 'application/octet-stream';
      response.writeHead(200, {'content-type': type}); response.end(contents);
    } catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  let browser;
  try {
    browser = await launch();
    const page = await browser.newPage({viewport: {width: 1500, height: 1000}});
    const kinds = [...new Set(SHEET_OBJECTS.map(([kind]) => kind))];
    let saved = {map_id: 'sol196', display_name: 'Asset yard', width_squares: 14, height_squares: 9,
      background: {style: 'wood', seed: 4}, walls: [], materials: [], starts: {team1: [], team2: []},
      objects: kinds.map((kind, i) => ({id: i + 1, kind, x: 1 + (i % 7) * 2, y: 1 + Math.floor(i / 7) * 2})),
      terrain: LOOKS.map((look, i) => ({type: ['roots', 'scree', 'stones', 'broken_tiles'].includes(look) ? 'DIFFICULT' : 'SIMPLE_COVER', look, cells: [[(i % 7) * 2, 5 + Math.floor(i / 7) * 2]]})),
      trees: [{x: 11, y: 6, size: 2, seed: 2, look: 'maple'}, {x: 9, y: 8, size: 1, seed: 7, look: 'pine'}],
      // Phase 2 biome pieces: two look-only decorations and one cover piece (an ordinary SIMPLE_COVER terrain row).
      decor: [{kind: 'fern', x: 13, y: 1, seed: 3}, {kind: 'koi_pond_edge', x: 13, y: 3, seed: 4}]};
    saved.terrain.push({type: 'SIMPLE_COVER', look: 'brazier', cells: [[13, 5]]});
    saved.terrain.push({type: 'SIMPLE_COVER', look: 'wooden_fence', rotation: 90, cells: [[13, 7]]});  // review fix 3: a turned ruled piece
    let posted = null;
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      let result;
      const body = route.request().postDataJSON?.();
      if (path === '/api/session') result = {token: 'test'};
      else if (path === '/api/tabletop/terrains') result = {terrains: []};
      else if (path === '/api/tabletop/conditions') result = {conditions: {}};
      else if (path === '/api/tabletop/maps' && body) { posted = body.map; result = saved = {...body.map, map_id: 'sol196'}; }
      else if (path === '/api/tabletop/maps') result = {maps: [saved], builtin: [], object_defaults: {}};
      else if (path === '/api/tabletop/maps/sol196') result = saved;
      else { await route.abort(); return; }
      await route.fulfill({json: result});
    });
    await page.goto(`http://127.0.0.1:${server.address().port}/tabletop/maps?map=sol196`);
    await page.waitForFunction(() => window.mapEditor);
    await page.waitForTimeout(600);
    // Every placed object is drawn with real art, never a bare glyph. A destructible wall piece (wall_section here,
    // sandbag_wall too) is painted by the wall painter, not the prop painter (wall-object-art.js), so it counts
    // apart from the ordinary props.
    const propKinds = kinds.filter(kind => kind !== 'wall_section' && kind !== 'sandbag_wall');
    assert.equal(await page.locator('.tt-token.is-object .tt-prop-art').count(), propKinds.length);
    assert.equal(await page.locator('.tt-token.is-object .tt-wall-object-art').count(), kinds.length - propKinds.length);
    // Trees and decoration are painted into bitmap layers (scenery-raster.js): wait for both to be drawn.
    await page.waitForFunction(() => [...document.querySelectorAll('canvas.tt-tree-raster, canvas.tt-decor-raster')]
      .every(c => !c.hidden && c.dataset.ready), null, {timeout: 20000});
    assert.equal(await page.locator('.tt-rule-terrain[transform="rotate(90 32 32)"]').count(), 1);
    assert.equal(await page.locator('#meDecorKind optgroup').count(), 9);  // one per biome pack (decor-art.js DECOR_BIOMES)
    assert.ok(await page.locator('#meTreeLook option').count() >= 10);
    // The Turn control itself: choose a fence, turn it 90°, click a square, save; the saved map carries the turn and the
    // board draws it turned.
    await page.locator('[data-tool="decor"]').click();
    await page.selectOption('#meDecorKind', 'wooden_fence');
    await page.selectOption('#meDecorTurn', '90');
    const box = await page.locator('.tt-board').boundingBox(), cellPx = box.width / 14;
    await page.mouse.click(box.x + 3.5 * cellPx, box.y + 8.5 * cellPx);
    assert.equal(await page.locator('.tt-rule-terrain[transform="rotate(90 32 32)"]').count(), 2);
    await page.locator('#meSave').click();
    await page.waitForFunction(() => !window.mapEditor.editor.dirty, null, {timeout: 10000});
    const fence = posted.terrain.find(row => row.look === 'wooden_fence' && row.cells.some(([x, y]) => x === 3 && y === 8));
    assert.ok(fence, 'the placed fence was saved');
    assert.equal(fence.rotation, 90);
    assert.equal(fence.type, 'SIMPLE_COVER');
    await page.screenshot({path: join(out, 'editor-real.png')});
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});

// Phase 5 (owner 2026-10-08: the door art "doesnt look very good"): doors, gates and windows mounted in straight walls
// in the real editor, closed and open, in horizontal and vertical walls, on wood and grass, at 1x and 2x.
test('doors, gates and windows in walls', {skip: process.env.OBJART_BROWSER !== '1'}, async t => {
  const out = await outDir(t);
  const server = createServer(async (request, response) => {
    const path = new URL(request.url, 'http://localhost').pathname;
    const file = resolve(root, path === '/tabletop/maps' ? 'static/tabletop/mapeditor.html' : `.${path}`);
    if (!file.startsWith(resolve(root) + sep)) { response.writeHead(404); response.end(); return; }
    try {
      const contents = await readFile(file);
      const type = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : file.endsWith('.html') ? 'text/html' : 'application/octet-stream';
      response.writeHead(200, {'content-type': type}); response.end(contents);
    } catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  let browser;
  try {
    browser = await launch();
    const kinds = ['door', 'door', 'gate', 'gate', 'window', 'window'];
    const objects = [];
    let id = 1;
    for (const line of [3, 7]) kinds.forEach((kind, i) => objects.push({id: id++, kind, x: 1 + i * 2, y: line, mount_axis: 'h', mount_line: line * 100,
      blocks: i % 2 === 0, ...(kind === 'door' ? {interaction: 'simple_door', door_open: i % 2, door_locked: 0, door_jammed: 0} : {})}));
    ['door', 'gate', 'window'].forEach((kind, i) => objects.push({id: id++, kind, x: 14, y: 1 + i * 3, mount_axis: 'v', mount_line: 1400, blocks: i !== 1}));
    const saved = {map_id: 'sol196doors', display_name: 'Openings', width_squares: 16, height_squares: 10,
      background: {style: 'wood', seed: 4}, materials: [{material: 'floor:grass', cells: Array.from({length: 50}, (_, i) => [i % 16, 5 + Math.floor(i / 16)]).filter(([x, y]) => y < 10)}],
      walls: [{shape: 'line', points: [[0, 3], [13, 3]], filled: false, blocks: 'sight_and_movement'},
              {shape: 'line', points: [[0, 7], [13, 7]], filled: false, blocks: 'sight_and_movement'},
              {shape: 'line', points: [[14, 0], [14, 10]], filled: false, blocks: 'sight_and_movement'}],
      starts: {team1: [], team2: []}, terrain: [], trees: [], objects};
    for (const scale of [1, 2]) {
      const page = await browser.newPage({viewport: {width: 1500, height: 1000}, deviceScaleFactor: scale});
      await page.route('**/api/**', async route => {
        const path = new URL(route.request().url()).pathname;
        let result;
        if (path === '/api/session') result = {token: 'test'};
        else if (path === '/api/tabletop/terrains') result = {terrains: []};
        else if (path === '/api/tabletop/conditions') result = {conditions: {}};
        else if (path === '/api/tabletop/maps') result = {maps: [saved], builtin: [], object_defaults: {}};
        else if (path === '/api/tabletop/maps/sol196doors') result = saved;
        else { await route.abort(); return; }
        await route.fulfill({json: result});
      });
      await page.goto(`http://127.0.0.1:${server.address().port}/tabletop/maps?map=sol196doors`);
      await page.waitForFunction(() => window.mapEditor);
      await page.waitForTimeout(600);
      assert.equal(await page.locator('.tt-opening-art').count(), objects.length);
      assert.equal(await page.locator('.tt-opening-art .tt-art-arc').count(), 2 * 1 + 2 * 2 + 2 * 2 + 1 * 2);
      const box = await page.locator('.tt-board').boundingBox();
      await page.screenshot({path: join(out, `phase5-openings-${scale}x.png`), clip: box});
      await page.close();
    }
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});

// Review fix F2, on the real board: if drawing the scenery bitmaps fails, every tree is still drawn (as live SVG) and the
// bitmap is retried and replaces it once decoding works again.
test('scenery stays visible when bitmap decoding fails, and recovers', {skip: process.env.OBJART_BROWSER !== '1'}, async t => {
  const out = await outDir(t);
  const server = createServer(async (request, response) => {
    const path = new URL(request.url, 'http://localhost').pathname;
    const file = resolve(root, path === '/tabletop/maps' ? 'static/tabletop/mapeditor.html' : `.${path}`);
    if (!file.startsWith(resolve(root) + sep)) { response.writeHead(404); response.end(); return; }
    try {
      const contents = await readFile(file);
      const type = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : file.endsWith('.html') ? 'text/html' : 'application/octet-stream';
      response.writeHead(200, {'content-type': type}); response.end(contents);
    } catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  let browser;
  try {
    browser = await launch();
    const page = await browser.newPage({viewport: {width: 1300, height: 900}});
    // The first image decodes fail, as a transient decoder failure would.
    await page.addInitScript(() => {
      const Real = window.Image;
      let failures = 0;
      window.Image = class extends Real {
        set src(url) { if (window.failDecodes && failures < 200) { failures += 1; setTimeout(() => this.onerror?.(), 0); } else super.src = url; }
        get src() { return super.src; }
      };
      window.failDecodes = true;
    });
    const saved = {map_id: 'fallback', display_name: 'Fallback', width_squares: 10, height_squares: 8, background: {style: 'grass', seed: 2},
      walls: [], materials: [], starts: {team1: [], team2: []}, objects: [], terrain: [],
      trees: [{x: 2, y: 2, size: 1, seed: 5, look: 'maple'}, {x: 6, y: 4, size: 2, seed: 9, look: 'pine'}]};
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      const result = path === '/api/session' ? {token: 'test'} : path === '/api/tabletop/terrains' ? {terrains: []}
        : path === '/api/tabletop/conditions' ? {conditions: {}} : path === '/api/tabletop/maps' ? {maps: [saved], builtin: [], object_defaults: {}}
        : path === '/api/tabletop/maps/fallback' ? saved : null;
      if (!result) { await route.abort(); return; }
      await route.fulfill({json: result});
    });
    await page.goto(`http://127.0.0.1:${server.address().port}/tabletop/maps?map=fallback`);
    await page.waitForFunction(() => document.querySelector('canvas.tt-tree-raster')?.dataset.fallback, null, {timeout: 15000});
    assert.equal(await page.locator('svg.tt-trees use').count(), 2, 'both trees drawn as live SVG while the bitmap failed');
    assert.equal(await page.locator('canvas.tt-tree-raster').evaluate(c => c.hidden), true);
    await page.evaluate(() => { window.failDecodes = false; });
    await page.waitForFunction(() => document.querySelector('canvas.tt-tree-raster')?.dataset.ready, null, {timeout: 15000});
    assert.equal(await page.locator('svg.tt-trees use').count(), 0, 'the bitmap replaced the stand-in');
    await page.screenshot({path: join(out, 'fallback-recovered.png')});
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});
