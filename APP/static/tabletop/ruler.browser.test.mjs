// Opt-in screenshot gate for the map ruler (RULER1, owner feedback desk FD-17): a right-drag
// across the board must draw the line and the "N ft (M squares)" tag. The lead runs this OUTSIDE
// the sandbox, which is where Chromium is allowed:
//   RULER_BROWSER=1 node --test APP/static/tabletop/ruler.browser.test.mjs
// Screenshots go to RULER_OUT (a temp folder's ruler-label.png, deleted afterwards, when it is unset).
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {mkdir, mkdtemp, rm} from 'node:fs/promises';
import {readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve, sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {launch} from '../../tests/playwright.mjs';

const root = fileURLToPath(new URL('../../', import.meta.url));

const W = 10, H = 7;
const HARNESS = `<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/static/themes.css"><link rel="stylesheet" href="/static/tabletop/tabletop.css"><link rel="stylesheet" href="/static/tabletop/ruler.css">
<style>html,body{margin:0;background:#111;} #vp{position:relative;overflow:hidden;width:${W * 64}px;height:${H * 64}px;}</style>
</head><body><div id="vp"></div><script type="module">
import {CELL, createBoard} from '/static/tabletop/board.js';
import {createMapRuler} from '/static/tabletop/ruler.js';
const vp = document.getElementById('vp');
const board = createBoard(vp, {});
board.setMap({width: ${W}, height: ${H}, square_size_ft: 5, centerlineCells: [],
  background: {url: null, opacity: 1, style: 'flagstone', seed: 4},
  display: {gridOpacity: 0.45, detail: 1, blend: 0}, walls: [], trees: [], decor: [],
  cells: {blocked: [], sight: [], cover: [], hazard: [], difficult: []}, ruleTerrain: [], ground: {}, floors: []});
board.fit();
// Exactly the wiring tabletop.js uses, so the screenshot is the shipped behaviour.
const ruler = createMapRuler({
  viewport: vp,
  cellAt: (x, y) => board.cellAt(x, y),
  toPixels: cell => { const view = board.view; return {x: view.x + (cell.x + 0.5) * CELL * view.zoom, y: view.y + (cell.y + 0.5) * CELL * view.zoom}; },
  squareSizeFt: () => board.map.square_size_ft || 5,
});
window.rulerReady = {board, ruler};
</script></body></html>`;

test('a right-drag draws the ruler line and its length tag', {skip: process.env.RULER_BROWSER !== '1'}, async t => {
  const out = process.env.RULER_OUT || join(await mkdtemp(join(tmpdir(), 'ruler-')), 'ruler-label.png');
  if (!process.env.RULER_OUT) t.after(() => rm(join(out, '..'), {recursive: true, force: true}));
  const server = createServer(async (request, response) => {
    const url = new URL(request.url, 'http://localhost');
    if (url.pathname === '/ruler') { response.writeHead(200, {'content-type': 'text/html'}); response.end(HARNESS); return; }
    const file = resolve(root, `.${url.pathname}`);
    if (!file.startsWith(resolve(root) + sep)) { response.writeHead(404); response.end(); return; }
    try {
      const contents = await readFile(file);
      response.writeHead(200, {'content-type': file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'application/octet-stream'});
      response.end(contents);
    } catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  let browser;
  try {
    browser = await launch();
    const page = await browser.newPage({viewport: {width: W * 64, height: H * 64}, deviceScaleFactor: 2});
    const errors = [];
    page.on('pageerror', error => errors.push(String(error)));
    await page.goto(`http://127.0.0.1:${server.address().port}/ruler`);
    await page.waitForFunction(() => window.rulerReady);
    // Squares (1,1) -> (4,4) is a diagonal of three: the engine (and so the tag) says 15 ft.
    const centre = (x, y) => page.evaluate(({x, y}) => {
      const {board} = window.rulerReady, view = board.view;
      return {x: view.x + (x + 0.5) * 64 * view.zoom, y: view.y + (y + 0.5) * 64 * view.zoom};
    }, {x, y});
    const start = await centre(1, 1), end = await centre(4, 4);
    await page.mouse.move(start.x, start.y);
    await page.mouse.down({button: 'right'});
    await page.mouse.move((start.x + end.x) / 2, (start.y + end.y) / 2, {steps: 4});
    await page.mouse.move(end.x, end.y, {steps: 4});
    const tag = await page.locator('.tt-ruler-label').textContent();
    assert.match(tag, /15 ft \(3 squares\)/);
    assert.match(tag, /ground distance/);
    assert.deepEqual(errors, []);
    await mkdir(join(out, '..'), {recursive: true});
    await page.screenshot({path: out});
    await page.mouse.up({button: 'right'});
    assert.equal(await page.locator('.tt-ruler-line').count(), 0, 'releasing the button removes the ruler');
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});
