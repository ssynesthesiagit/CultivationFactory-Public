// Opt-in contact sheet for the wall looks, in the real map editor: every look as a straight run with a door and a window, an L corner, a T join
// and a filled block, on a wooden and a flagstone floor, at 1x and 2x.
//   OBJART_BROWSER=1 node --test APP/static/tabletop/walls.browser.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile, mkdir, mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve, sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {WALL_LOOKS} from './wall-art.js';
import {launch} from '../../tests/playwright.mjs';

const root = fileURLToPath(new URL('../../', import.meta.url));

// A screenshot folder per test: OBJART_OUT when the lead gives one, else a temp folder cleaned after the test.
async function outDir(t) {
  const dir = process.env.OBJART_OUT || await mkdtemp(join(tmpdir(), 'walls-'));
  if (!process.env.OBJART_OUT) t.after(() => rm(dir, {recursive: true, force: true}));
  return dir;
}

export function wallScene(style) {
  const looks = [null, ...Object.keys(WALL_LOOKS)], walls = [], objects = [], labels = [];
  let id = 1;
  looks.forEach((look, i) => {
    const x0 = 1 + (i % 4) * 6, y0 = 1 + Math.floor(i / 4) * 6, L = look ? {look} : {};
    const line = (points, extra = {}) => walls.push({shape: 'line', points, filled: false, blocks: look === 'formation_barrier' || look === 'timber_lattice' ? 'sight' : 'sight_and_movement', ...L, ...extra});
    line([[x0, y0 + 1], [x0 + 5, y0 + 1]]);                                   // straight run with a door and a window
    objects.push({id: id++, kind: 'door', x: x0 + 1, y: y0 + 1, mount_axis: 'h', mount_line: (y0 + 1) * 100, blocks: true, interaction: 'simple_door', door_open: 0, door_locked: 0, door_jammed: 0});
    objects.push({id: id++, kind: 'window', x: x0 + 3, y: y0 + 1, mount_axis: 'h', mount_line: (y0 + 1) * 100, blocks: true});
    line([[x0, y0 + 2], [x0, y0 + 5], [x0 + 2, y0 + 5]]);                    // an L corner
    line([[x0 + 3, y0 + 3], [x0 + 5, y0 + 3]]); line([[x0 + 4, y0 + 3], [x0 + 4, y0 + 5]]);  // a T join
    walls.push({shape: 'rect', points: [[x0 + 1, y0 + 2.5], [x0 + 2, y0 + 3.5]], filled: true, blocks: 'sight_and_movement', ...L});  // a filled block
    labels.push([x0 + 2.5, y0 + 0.15, look ? WALL_LOOKS[look] : 'Plain stone (no look)']);
  });
  return {map_id: `walls-${style}`, display_name: 'Wall looks', width_squares: 25, height_squares: 19, background: {style, seed: 3},
    walls, objects, materials: [], starts: {team1: [], team2: []}, terrain: [], trees: [], labels};
}

test('contact sheets of every wall look', {skip: process.env.OBJART_BROWSER !== '1'}, async t => {
  const out = await outDir(t);
  const server = createServer(async (request, response) => {
    const path = new URL(request.url, 'http://localhost').pathname;
    const file = resolve(root, path === '/tabletop/maps' ? 'static/tabletop/mapeditor.html' : `.${path}`);
    if (!file.startsWith(resolve(root) + sep)) { response.writeHead(404); response.end(); return; }
    try {
      const contents = await readFile(file);
      response.writeHead(200, {'content-type': file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : file.endsWith('.html') ? 'text/html' : 'application/octet-stream'});
      response.end(contents);
    } catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  await mkdir(out, {recursive: true});
  let browser;
  try {
    browser = await launch();
    for (const style of ['wood', 'flagstone']) for (const scale of [1, 2]) {
      const saved = wallScene(style);
      const page = await browser.newPage({viewport: {width: 2200, height: 1700}, deviceScaleFactor: scale});
      const errors = [];
      page.on('pageerror', error => errors.push(String(error)));
      await page.route('**/api/**', async route => {
        const path = new URL(route.request().url()).pathname;
        const result = path === '/api/session' ? {token: 'test'} : path === '/api/tabletop/terrains' ? {terrains: []}
          : path === '/api/tabletop/conditions' ? {conditions: {}} : path === '/api/tabletop/maps' ? {maps: [saved], builtin: [], object_defaults: {}}
          : path === `/api/tabletop/maps/${saved.map_id}` ? saved : null;
        if (!result) { await route.abort(); return; }
        await route.fulfill({json: result});
      });
      await page.goto(`http://127.0.0.1:${server.address().port}/tabletop/maps?map=${saved.map_id}`);
      await page.waitForFunction(() => window.mapEditor);
      await page.evaluate(labels => {
        const board = document.querySelector('.tt-board');
        for (const [x, y, text] of labels) {
          const node = document.createElement('div');
          node.textContent = text;
          node.style.cssText = `position:absolute;left:${x * 64 - 100}px;top:${y * 64 - 14}px;width:200px;text-align:center;font:600 11px sans-serif;color:#fff;text-shadow:0 0 3px #000,0 0 3px #000;z-index:60`;
          board.appendChild(node);
        }
      }, saved.labels);
      await page.waitForTimeout(500);
      assert.deepEqual(errors, []);
      assert.equal(await page.locator('.tt-walls .tt-wall-styled').count() >= Object.keys(WALL_LOOKS).length * 5, true);
      const box = await page.locator('.tt-board').boundingBox();
      await page.screenshot({path: join(out, `phase6-walls-${style}-${scale}x.png`), clip: box});
      await page.close();
    }
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});

// The editor: the Look picker gives a newly drawn wall its look, the wall list changes an existing wall's look, and the
// saved map carries both.
test('the editor saves wall looks', {skip: process.env.OBJART_BROWSER !== '1'}, async t => {
  const out = await outDir(t);
  const server = createServer(async (request, response) => {
    const path = new URL(request.url, 'http://localhost').pathname;
    const file = resolve(root, path === '/tabletop/maps' ? 'static/tabletop/mapeditor.html' : `.${path}`);
    if (!file.startsWith(resolve(root) + sep)) { response.writeHead(404); response.end(); return; }
    try {
      const contents = await readFile(file);
      response.writeHead(200, {'content-type': file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : file.endsWith('.html') ? 'text/html' : 'application/octet-stream'});
      response.end(contents);
    } catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  let browser;
  try {
    browser = await launch();
    const page = await browser.newPage({viewport: {width: 1400, height: 900}});
    let saved = {map_id: 'wl', display_name: 'Wall looks', width_squares: 10, height_squares: 8, background: {style: 'flagstone', seed: 1},
      walls: [{shape: 'line', points: [[1, 2], [6, 2]], filled: false, blocks: 'sight_and_movement'}],
      objects: [], materials: [], starts: {team1: [], team2: []}, terrain: [], trees: []};
    let posted = null;
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname, body = route.request().postDataJSON?.();
      let result;
      if (path === '/api/session') result = {token: 'test'};
      else if (path === '/api/tabletop/terrains') result = {terrains: []};
      else if (path === '/api/tabletop/conditions') result = {conditions: {}};
      else if (path === '/api/tabletop/maps' && body) { posted = body.map; result = saved = {...body.map, map_id: 'wl'}; }
      else if (path === '/api/tabletop/maps') result = {maps: [saved], builtin: [], object_defaults: {}};
      else if (path === '/api/tabletop/maps/wl') result = saved;
      else { await route.abort(); return; }
      await route.fulfill({json: result});
    });
    await page.goto(`http://127.0.0.1:${server.address().port}/tabletop/maps?map=wl`);
    await page.waitForFunction(() => window.mapEditor);
    // an existing wall: give it a look from the wall list
    await page.locator('#meWallList select').first().selectOption('red_palace');
    assert.equal(await page.locator('.tt-walls [data-wall-look="red_palace"]').count(), 1);
    // a new wall: pick a look, then draw it
    await page.locator('[data-tool="line"]').click();
    await page.selectOption('#meWallLook', 'bamboo_fence');
    const box = await page.locator('.tt-board').boundingBox(), cell = box.width / 10;
    await page.mouse.move(box.x + 2 * cell, box.y + 5 * cell);
    await page.mouse.down();
    await page.mouse.move(box.x + 7 * cell, box.y + 5 * cell, {steps: 8});
    await page.mouse.up();
    assert.equal(await page.locator('.tt-walls [data-wall-look="bamboo_fence"]').count(), 1);
    await page.locator('#meSave').click();
    await page.waitForFunction(() => !window.mapEditor.editor.dirty, null, {timeout: 10000});
    assert.deepEqual(posted.walls.map(wall => wall.look ?? null), ['red_palace', 'bamboo_fence']);
    assert.equal(posted.walls[1].blocks, 'sight_and_movement', 'the look never changes what the wall blocks');
    // back to plain: the look is removed, not left behind
    await page.locator('#meWallList select').first().selectOption('');
    await page.locator('#meSave').click();
    await page.waitForFunction(() => !window.mapEditor.editor.dirty, null, {timeout: 10000});
    assert.equal('look' in posted.walls[0], false);
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});

// SOL196w review: each wall's look select fits inside the details panel at editor widths from 1024 to 1920 px, nothing
// in the wall list overflows sideways, and every select and Delete button is really clickable (not covered or clipped).
test('the wall list look controls stay inside the details panel', {skip: process.env.OBJART_BROWSER !== '1'}, async t => {
  const out = await outDir(t);
  const server = createServer(async (request, response) => {
    const path = new URL(request.url, 'http://localhost').pathname;
    const file = resolve(root, path === '/tabletop/maps' ? 'static/tabletop/mapeditor.html' : `.${path}`);
    if (!file.startsWith(resolve(root) + sep)) { response.writeHead(404); response.end(); return; }
    try {
      const contents = await readFile(file);
      response.writeHead(200, {'content-type': file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : file.endsWith('.html') ? 'text/html' : 'application/octet-stream'});
      response.end(contents);
    } catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  let browser;
  try {
    browser = await launch();
    const looks = Object.keys(WALL_LOOKS);
    for (const width of [1024, 1366, 1920]) {
      const page = await browser.newPage({viewport: {width, height: 900}});
      const saved = {map_id: 'wl2', display_name: 'Many walls', width_squares: 12, height_squares: 10, background: {style: 'flagstone', seed: 1},
        walls: [
          ...Array.from({length: 5}, (_, i) => ({shape: 'line', points: [[1, 1 + i], [8, 1 + i], [8, 6 + i * 0.5]], filled: false, blocks: 'sight_and_movement'})),
          {shape: 'rect', points: [[9, 1], [11, 3]], filled: true, blocks: 'sight'}, {shape: 'circle', points: [[10, 7], [11, 7]], filled: false, blocks: 'sight_and_movement'}],
        objects: [], materials: [], starts: {team1: [], team2: []}, terrain: [], trees: []};
      await page.route('**/api/**', async route => {
        const path = new URL(route.request().url()).pathname;
        const result = path === '/api/session' ? {token: 'test'} : path === '/api/tabletop/terrains' ? {terrains: []}
          : path === '/api/tabletop/conditions' ? {conditions: {}} : path === '/api/tabletop/maps' ? {maps: [saved], builtin: [], object_defaults: {}}
          : path === '/api/tabletop/maps/wl2' ? saved : null;
        if (!result) { await route.abort(); return; }
        await route.fulfill({json: result});
      });
      await page.goto(`http://127.0.0.1:${server.address().port}/tabletop/maps?map=wl2`);
      await page.waitForFunction(() => window.mapEditor);
      const rows = page.locator('#meWallList li');
      assert.equal(await rows.count(), saved.walls.length);
      for (let i = 0; i < saved.walls.length; i += 1) {
        // operate the select as a person does: click it, then choose with the keyboard
        const select = rows.nth(i).locator('select');
        await select.scrollIntoViewIfNeeded();
        await select.click();
        await select.selectOption(looks[(i * 3) % looks.length]);
        await page.keyboard.press('Escape');
      }
      assert.equal(await page.locator('.tt-walls .tt-wall-styled').count() >= saved.walls.length, true, `${width}px: every wall got its look`);
      const geometry = await page.evaluate(() => {
        const panel = document.querySelector('.tt-right'), list = document.querySelector('#meWallList');
        const pr = panel.getBoundingClientRect(), problems = [];
        if (list.scrollWidth > list.clientWidth + 1) problems.push(`list scrolls sideways ${list.scrollWidth} > ${list.clientWidth}`);
        if (panel.scrollWidth > panel.clientWidth + 1) problems.push(`panel scrolls sideways ${panel.scrollWidth} > ${panel.clientWidth}`);
        for (const [i, li] of [...list.children].entries()) {
          li.scrollIntoView({block: 'nearest'});
          const lr = li.getBoundingClientRect();
          for (const control of li.querySelectorAll('select, button')) {
            const r = control.getBoundingClientRect();
            if (r.left < lr.left - 0.5 || r.right > lr.right + 0.5 || r.right > pr.right + 0.5) problems.push(`row ${i} ${control.tagName} outside its row/panel`);
            const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            if (hit !== control && !control.contains(hit)) problems.push(`row ${i} ${control.tagName} covered by ${hit?.tagName}`);
          }
        }
        return problems;
      });
      assert.deepEqual(geometry, [], `${width}px`);
      // Delete stays usable: click the last row's Delete with the pointer
      const before = await rows.count();
      await rows.nth(before - 1).locator('button').click();
      assert.equal(await rows.count(), before - 1);
      await page.screenshot({path: join(out, `phase6-wall-list-${width}.png`), clip: await page.locator('.tt-right').boundingBox()});
      await page.close();
    }
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});
