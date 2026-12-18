// Opt-in contact sheets for the tree kinds and biome asset packs. Each sheet is the real board (board.js)
// on a painted floor, with a label under every asset, saved as a screenshot for a person to judge.
//   OBJART_BROWSER=1 node --test APP/static/tabletop/biome-art.browser.test.mjs
// OBJART_SHEETS=trees,forest limits which sheets are drawn. Screenshots go to OBJART_OUT
// (a temporary folder, deleted afterwards, when it is unset).
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile, mkdir, mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve, sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {launch} from '../../tests/playwright.mjs';
import {TREE_LOOKS} from './tree-art.js';
import {DECOR, DECOR_BIOMES} from './decor-art.js';
import {STYLES} from './textures.js';

// The floors added for the biome packs (phase 3); the owner's existing floors are not redrawn.
const NEW_FLOORS = ['jungle', 'forest_loam', 'scree_ground', 'dunes', 'snowfield', 'swamp_mud', 'temple_court', 'packed_dirt', 'churned_earth'];

const root = fileURLToPath(new URL('../../', import.meta.url));
const only = (process.env.OBJART_SHEETS || '').split(',').filter(Boolean);

// A scene: board size, floor, and the things on it, each with a label. Two halves on two floors where given.
function treeScene() {
  const looks = Object.keys(TREE_LOOKS), trees = [], labels = [];
  looks.forEach((look, i) => {
    const col = i % 5, band = Math.floor(i / 5), x = 1 + col * 6, y = band * 10;
    trees.push({x: x + 1, y: y + 1, size: 1, seed: 3 + i, look});
    labels.push([x + 1, y + 1, `${TREE_LOOKS[look]}`]);
    trees.push({x: x + 1, y: y + 5, size: 2, seed: 9 + i, look});
    labels.push([x + 1.5, y + 6, `great ${TREE_LOOKS[look].toLowerCase()}`]);
  });
  return {W: 31, H: 20, floor: 'grass', trees, labels};
}

function biomeScene(biome, floorA, floorB) {
  const kinds = Object.entries(DECOR).filter(([, row]) => row.biome === biome).map(([kind]) => kind);
  const decor = [], terrain = [], labels = [], cols = 5, half = cols * 2 + 1;
  const floors = [];
  const rows = Math.ceil(kinds.length / cols), H = rows * 2 + 1;
  for (let y = 0; y < H; y += 1) for (let x = half; x < half * 2; x += 1) floors.push([x, y]);
  for (const [x0] of [[0], [half]]) {
    kinds.forEach((kind, i) => {
      const x = x0 + 1 + (i % cols) * 2, y = 1 + Math.floor(i / cols) * 2, row = DECOR[kind];
      if (row.rule) terrain.push({type: row.rule, look: kind, cells: [[x, y]]});
      else decor.push({kind, x, y, seed: 5 + i});
      labels.push([x, y, row.name + (row.rule ? ` (${row.rule === 'SIMPLE_COVER' ? 'cover' : 'difficult'})` : '')]);
    });
  }
  return {W: half * 2, H, floor: floorA, floors: [{style: floorB, cells: floors}], decor, terrain, labels};
}

function floorScene() {
  const styles = NEW_FLOORS, floors = [], labels = [];
  const cols = 3, size = 5, W = cols * (size + 1) + 1, H = Math.ceil(styles.length / cols) * (size + 1) + 5;
  styles.forEach((style, i) => {
    const x0 = 1 + (i % cols) * (size + 1), y0 = 1 + Math.floor(i / cols) * (size + 1), cells = [];
    for (let dy = 0; dy < size; dy += 1) for (let dx = 0; dx < size; dx += 1) cells.push([x0 + dx, y0 + dy]);
    floors.push({style, cells});
    labels.push([x0 + 2, y0 + size - 0.8, STYLES[style]]);
  });
  // Blended edges: each new floor meeting grass and flagstone in a strip at the bottom.
  const y0 = H - 4;
  styles.forEach((style, i) => {
    const cells = [];
    for (let dy = 0; dy < 3; dy += 1) cells.push([i, y0 + dy]);
    floors.push({style, cells});
  });
  labels.push([1, y0 + 2.2, 'blended edges (blend 0.6), on flagstone']);
  return {W: Math.max(W, styles.length + 1), H, floor: 'flagstone', floors, labels, blend: 0.6};
}

const SHEETS = {
  trees: treeScene,
  ...Object.fromEntries(Object.entries(DECOR_BIOMES).map(([biome, {floors: [a, b]}]) => [biome, () => biomeScene(biome, a, b)])),
  ...(NEW_FLOORS.length ? {floors: floorScene} : {}),
};

const HARNESS = `<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/static/themes.css"><link rel="stylesheet" href="/static/tabletop/tabletop.css">
<style>html,body{margin:0;background:#111;} #vp{position:relative;overflow:hidden;}
.lbl{position:absolute;width:160px;margin-left:-48px;text-align:center;font:600 10px/1.1 sans-serif;color:#fff;
text-shadow:0 0 3px #000,0 0 3px #000;pointer-events:none;z-index:50}</style></head>
<body><div id="vp"></div><script type="module">
import {createBoard} from '/static/tabletop/board.js';
const scene = await (await fetch('/scene.json' + location.search)).json();
const vp = document.getElementById('vp');
vp.style.width = scene.W * 64 + 'px'; vp.style.height = scene.H * 64 + 'px';
const board = createBoard(vp, {});
board.setMap({width: scene.W, height: scene.H, centerlineCells: [], background: {url: null, opacity: 1, style: scene.floor, seed: 4},
  display: {gridOpacity: 0.25, detail: 1, blend: scene.blend || 0}, walls: [], trees: scene.trees || [], decor: scene.decor || [],
  cells: {blocked: [], sight: [], cover: [], hazard: [], difficult: []}, ruleTerrain: scene.terrain || [], ground: {},
  floors: scene.floors || []});
const board_ = document.querySelector('.tt-board');
board_.style.transform = 'translate(0px, 0px) scale(1)'; board_.style.transformOrigin = '0 0';
for (const [x, y, text] of scene.labels) {
  const node = document.createElement('div');
  node.className = 'lbl'; node.textContent = text;
  node.style.left = x * 64 + 'px'; node.style.top = (y * 64 + 64) + 'px';
  board.element.appendChild(node);
}
window.sheetReady = true;
</script></body></html>`;

test('contact sheets for tree kinds, biome packs and floors', {skip: process.env.OBJART_BROWSER !== '1'}, async t => {
  const out = process.env.OBJART_OUT || await mkdtemp(join(tmpdir(), 'biome-art-'));
  if (!process.env.OBJART_OUT) t.after(() => rm(out, {recursive: true, force: true}));
  const server = createServer(async (request, response) => {
    const url = new URL(request.url, 'http://localhost');
    if (url.pathname === '/sheet') { response.writeHead(200, {'content-type': 'text/html'}); response.end(HARNESS); return; }
    if (url.pathname === '/scene.json') { response.writeHead(200, {'content-type': 'application/json'}); response.end(JSON.stringify(SHEETS[url.searchParams.get('name')]())); return; }
    const file = resolve(root, `.${url.pathname}`);
    if (!file.startsWith(resolve(root) + sep)) { response.writeHead(404); response.end(); return; }
    try {
      const contents = await readFile(file);
      response.writeHead(200, {'content-type': file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'application/octet-stream'});
      response.end(contents);
    } catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  await mkdir(out, {recursive: true});
  let browser;
  try {
    browser = await launch();
    const origin = `http://127.0.0.1:${server.address().port}`;
    for (const name of Object.keys(SHEETS).filter(name => !only.length || only.includes(name))) {
      const scene = SHEETS[name]();
      for (const scale of [1, 2]) {
        const page = await browser.newPage({viewport: {width: scene.W * 64, height: scene.H * 64}, deviceScaleFactor: scale});
        const errors = [];
        page.on('pageerror', error => errors.push(String(error)));
        await page.goto(`${origin}/sheet?name=${name}`);
        await page.waitForFunction(() => window.sheetReady, null, {timeout: 20000});
        // trees and decoration are bitmap layers (scenery-raster.js), painted asynchronously
        await page.waitForFunction(() => [...document.querySelectorAll('canvas.tt-tree-raster, canvas.tt-decor-raster')]
          .every(c => c.hidden ? !c.dataset.pending : Boolean(c.dataset.ready)), null, {timeout: 30000});
        await page.waitForTimeout(300);
        await page.waitForTimeout(400);
        assert.deepEqual(errors, [], name);
        await page.screenshot({path: join(out, `phase${name === 'floors' ? 3 : 2}-${name}-${scale}x.png`)});
        await page.close();
      }
    }
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});
