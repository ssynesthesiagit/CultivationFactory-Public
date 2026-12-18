// Opt-in render-cost measurement (SOL196 review fix 1; owner: speed is a top priority). A 24x16 map with 150 trees
// (30 great, 120 single, mixed looks) and 200 decor pieces on the real board.js, in Chromium:
//   - first draw: setMap time until the next painted frame, and DOM elements under the board;
//   - an editor edit: setMap again with one decor piece moved (what the map editor does on every change);
//   - pan/zoom: 120 frames alternating zoom in/out and panning, mean and worst frame time.
//   OBJART_BROWSER=1 node --test APP/static/tabletop/perf.browser.test.mjs [--root <APP dir>]
// --root measures another copy of the app (e.g. an export of the base commit) with the same scene.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile, writeFile} from 'node:fs/promises';
import {resolve, sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {launch} from '../../tests/playwright.mjs';

const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const root = resolve(arg('--root') || fileURLToPath(new URL('../../', import.meta.url)));
const out = arg('--out');

function scene() {
  const looks = ['broadleaf', 'maple', 'cherry', 'willow', 'pine', 'snowy_pine', 'dead', 'ancient', 'bamboo_stand', 'golden_bamboo'];
  const kinds = ['fern', 'mushrooms', 'leaf_litter', 'forest_bush', 'wildflowers', 'reeds', 'lily_pads', 'pottery', 'baskets', 'broken_weapons'];
  let s = 12345; const rand = () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296;
  const used = new Set(), trees = [], decor = [];
  const free = (x, y, n) => { for (let dx = 0; dx < n; dx += 1) for (let dy = 0; dy < n; dy += 1) if (used.has(`${x + dx},${y + dy}`) || x + dx >= 24 || y + dy >= 16) return false; return true; };
  const take = (x, y, n) => { for (let dx = 0; dx < n; dx += 1) for (let dy = 0; dy < n; dy += 1) used.add(`${x + dx},${y + dy}`); };
  while (trees.filter(t => t.size === 2).length < 30) { const x = rand() * 23 | 0, y = rand() * 15 | 0; if (free(x, y, 2)) { take(x, y, 2); trees.push({x, y, size: 2, seed: 1 + (rand() * 1e6 | 0), look: looks[trees.length % 10]}); } }
  while (trees.length < 150) { const x = rand() * 24 | 0, y = rand() * 16 | 0; if (free(x, y, 1)) { take(x, y, 1); trees.push({x, y, size: 1, seed: 1 + (rand() * 1e6 | 0), look: looks[trees.length % 10]}); } }
  for (let i = 0; i < 200; i += 1) decor.push({kind: kinds[i % 10], x: rand() * 24 | 0, y: rand() * 16 | 0, seed: 1 + (rand() * 1e6 | 0)});
  return {trees, decor};
}

const HARNESS = `<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/static/themes.css"><link rel="stylesheet" href="/static/tabletop/tabletop.css">
<style>html,body{margin:0;background:#111}#vp{position:relative;width:1400px;height:900px;overflow:hidden}</style></head>
<body><div id="vp"></div><script type="module">
import {createBoard} from '/static/tabletop/board.js';
const {trees, decor} = await (await fetch('/scene.json')).json();
const board = createBoard(document.getElementById('vp'), {});
const map = d => ({width: 24, height: 16, centerlineCells: [], background: {url: null, opacity: 1, style: 'grass', seed: 4},
  display: {gridOpacity: 0.25, detail: 1, blend: 0}, walls: [], trees, decor: d,
  cells: {blocked: [], sight: [], cover: [], hazard: [], difficult: []}, ruleTerrain: [], ground: {}, floors: []});
const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
// With bitmap layers (scenery-raster.js) a draw is only finished once both bitmaps are painted.
const painted = async () => {
  for (let i = 0; i < 400; i += 1) {
    const layers = [...document.querySelectorAll('canvas.tt-tree-raster, canvas.tt-decor-raster')];
    if (layers.every(c => !c.hidden && c.dataset.ready)) break;
    await new Promise(r => setTimeout(r, 5));
  }
  await frame();
};
window.measure = async () => {
  await frame();
  let t = performance.now(); board.setMap(map(decor)); await painted(); const first = performance.now() - t;
  const nodes = document.querySelectorAll('.tt-board *').length;
  const moved = decor.map((row, i) => i ? row : {...row, x: (row.x + 1) % 24});
  const before = document.querySelector('canvas.tt-decor-raster')?.dataset.ready;
  t = performance.now(); board.setMap(map(moved));
  for (let i = 0; i < 400 && document.querySelector('canvas.tt-decor-raster') && document.querySelector('canvas.tt-decor-raster').dataset.ready === before; i += 1) await new Promise(r => setTimeout(r, 5));
  await painted(); const edit = performance.now() - t;
  board.fit(); await frame();
  const times = []; let last = performance.now();
  for (let i = 0; i < 120; i += 1) {
    board.zoomBy(i % 2 ? 1 / 1.08 : 1.08, 700 + (i % 7) * 10, 450);
    await new Promise(r => requestAnimationFrame(r));
    const now = performance.now(); times.push(now - last); last = now;
  }
  times.sort((a, b) => a - b);
  // Reopening a map in the same page (the editor's map list, the table's next fight): drawings already made are reused.
  const second = document.createElement('div'); second.style.cssText = 'position:absolute;left:0;top:0;width:1400px;height:900px;overflow:hidden';
  document.body.appendChild(second); document.getElementById('vp').remove();
  const again = createBoard(second, {});
  t = performance.now(); again.setMap(map(decor)); await painted(); const reopen = performance.now() - t;
  return {first_draw_ms: Math.round(first), reopen_ms: Math.round(reopen), editor_edit_ms: Math.round(edit), board_dom_elements: nodes,
          pan_zoom_mean_frame_ms: +(times.reduce((a, b) => a + b, 0) / times.length).toFixed(1),
          pan_zoom_p95_frame_ms: +times[Math.floor(times.length * 0.95)].toFixed(1), pan_zoom_worst_frame_ms: +times.at(-1).toFixed(1)};
};
window.ready = true;
</script></body></html>`;

test('render cost of a 150-tree, 200-decor map', {skip: process.env.OBJART_BROWSER !== '1'}, async () => {
  const data = JSON.stringify(scene());
  const server = createServer(async (request, response) => {
    const path = new URL(request.url, 'http://localhost').pathname;
    if (path === '/perf') { response.writeHead(200, {'content-type': 'text/html'}); response.end(HARNESS); return; }
    if (path === '/scene.json') { response.writeHead(200, {'content-type': 'application/json'}); response.end(data); return; }
    const file = resolve(root, `.${path}`);
    if (!file.startsWith(root + sep)) { response.writeHead(404); response.end(); return; }
    try { const contents = await readFile(file); response.writeHead(200, {'content-type': file.endsWith('.js') ? 'text/javascript' : 'text/css'}); response.end(contents); }
    catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  let browser;
  try {
    browser = await launch();
    const runs = [];
    for (let i = 0; i < 3; i += 1) {
      const page = await browser.newPage({viewport: {width: 1400, height: 900}});
      await page.goto(`http://127.0.0.1:${server.address().port}/perf`);
      await page.waitForFunction(() => window.ready, null, {timeout: 30000});
      runs.push(await page.evaluate(() => window.measure()));
      await page.close();
    }
    const median = key => runs.map(r => r[key]).sort((a, b) => a - b)[1];
    const result = {root, runs, median: Object.fromEntries(Object.keys(runs[0]).map(k => [k, median(k)]))};
    console.log(JSON.stringify(result.median));
    if (out) await writeFile(out, JSON.stringify(result, null, 2) + '\n');
    assert.ok(result.median.board_dom_elements > 0);
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});
