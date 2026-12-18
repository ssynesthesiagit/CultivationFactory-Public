// Opt-in only: the lead must run this outside the sandbox.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {resolve, sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {durability} from '../../tests/object_defaults_fixture.mjs';
import {launch} from '../../tests/playwright.mjs';

const root = fileURLToPath(new URL('../../', import.meta.url));

test('real editor/table: removal, history, durability, targeting and destruction',
  {skip: process.env.RUN_TABLETOP_BROWSER_TESTS !== '1'}, async () => {
  const server = createServer(async (request, response) => {
    const path = new URL(request.url, 'http://localhost').pathname;
    const file = resolve(root, path === '/tabletop/maps' ? 'static/tabletop/mapeditor.html'
      : path === '/tabletop' ? 'static/tabletop/tabletop.html' : `.${path}`);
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
    const page = await browser.newPage();
    const origin = `http://127.0.0.1:${server.address().port}`;
    let saved = {map_id: 'sol69', display_name: 'Door yard', width_squares: 8, height_squares: 8,
      background: {style: 'plain'}, walls: [], terrain: [], materials: [], trees: [],
      starts: {team1: [], team2: []}, objects: [{id: 1, kind: 'door', x: 3, y: 3}]};
    const menu = {manual: true, actor_id: 'actor:test', decision_id: 'decision', state_version: 1, moves: [], actions: [
      {label: 'Break obstacle', source_definition_id: 'test:attack', options: [
        {candidate_id: 'break-door', target_ids: ['object:map.1']}, {candidate_id: 'break-other', target_ids: ['object:other']}]}]};
    let state = {menu: null, last_sequence: 0, map: {background: {style: 'plain'}},
      presentation: {battlefield: {display_name: 'Yard', width_squares: 8, height_squares: 8, blocked_cells: []},
        actors: [], teams: [], zones: [], initiative_order: [], round_number: 1, terminal: true},
      objects: [{id: 'object:map.1', kind: 'door', x: 3, y: 3, name: 'Wooden door', hp: 7, max_hp: 18, detail: 'AC 15 · wood'}]};
    let submitted;
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      const body = route.request().postDataJSON();
      let result;
      if (path === '/api/session') result = {token: 'test'};
      else if (path === '/api/tabletop/terrains') result = {terrains: []};
      else if (path === '/api/tabletop/conditions') result = {conditions: {}};
      else if (path === '/api/tabletop/maps' && body) result = saved = {...body.map, map_id: 'sol69'};
      else if (path === '/api/tabletop/maps') result = {maps: [saved], builtin: [], object_defaults: durability};
      else if (path === '/api/tabletop/maps/sol69') result = saved;
      else if (path.endsWith('/events')) result = {events: [], last_sequence: 0};
      else if (path.endsWith('/seat-status')) result = {seats: {}};
      else if (path.endsWith('/state')) result = state;
      else if (path.endsWith('/act')) { submitted = body; state = {...state, menu: null, objects: []}; result = {status: 'COMMITTED', state, events: {events: [], last_sequence: 1}}; }
      else { await route.abort(); return; }
      await route.fulfill({json: result});
    });
    page.on('dialog', dialog => dialog.accept());
    // The Objects tool selects a placed object so it can be turned or removed from the panel; only the Erase tool
    // (X) removes it on click (mapeditor.js setTool hint: "click a placed object to select and edit it ... X erases").
    // Both tools then run the same removal, history, save and reload round-trip.
    for (const tool of ['object', 'erase']) {
      saved.objects = [{id: 1, kind: 'door', x: 3, y: 3}];
      await page.goto(`${origin}/tabletop/maps?map=sol69`);
      await page.waitForFunction(() => window.mapEditor);
      const token = page.locator('.tt-token.is-object');
      await token.hover();
      assert.match(await page.locator('.tt-token-card').innerText(), /18 HP \(default\).*15 AC \(default\)/s);
      for (const selector of ['.tt-token-ring', '.tt-token-hp']) assert.equal(await token.locator(selector).evaluate(node => getComputedStyle(node).display), 'none');
      await page.locator(`[data-tool="${tool}"]`).click();
      await token.click();
      if (tool === 'object') {
        assert.equal(await token.count(), 1, 'the Objects tool selects a placed object, it does not remove it');
        assert.match(await page.locator('#meObjectSelected').textContent(), /^Selected:/);
        await page.locator('#meObjectRemove').click();
      }
      assert.equal(await token.count(), 0);
      await page.locator('#meUndo').click();
      assert.equal(await token.count(), 1);
      await page.locator('#meRedo').click();
      assert.equal(await token.count(), 0);
      await page.locator('#meSave').click();
      await page.waitForFunction(() => !window.mapEditor.editor.dirty);
      assert.equal(saved.objects.length, 0);
      await page.reload();
      await page.waitForFunction(() => window.mapEditor);
      assert.equal(await token.count(), 0);
    }
    await page.goto(`${origin}/tabletop?match=sol69`);
    await page.waitForFunction(() => window.tabletop);
    // This object-only fixture has no player fighters. Choose the full view through
    // the shipped picker before checking the board's hover and targeting behavior.
    await page.locator('#ttViewerGM').click();
    assert.equal(await page.locator('#ttViewerStatus').innerText(), 'Viewing as: Game Master');
    const summary = page.locator('#ttSummary');
    if (await summary.isVisible()) await summary.getByRole('button', {name: 'Close', exact: true}).click();
    const token = page.locator('.tt-token.is-object');
    await token.hover();
    assert.equal(await token.getAttribute('aria-label'), 'Wooden door, 7 of 18 hit points');
    assert.match(await page.locator('.tt-token-card').innerText(), /7 \/ 18 HP/);
    assert.match(await page.locator('.tt-token-card').innerText(), /AC 15/);
    await page.evaluate(menu => {
      const table = window.tabletop;
      table.app.menu = menu; table.app.state.menu = menu;
      window.attackResult = table.runButton({label: 'Break obstacle', combat: {source_definition_id: 'test:attack'}}, menu.actor_id);
    }, menu);
    assert.match(await token.getAttribute('class'), /is-targetable/);
    assert.notEqual(await token.locator('.tt-token-face').evaluate(node => getComputedStyle(node).filter), 'none');
    await token.click();
    assert.equal((await page.evaluate(() => window.attackResult)).ok, true);
    assert.equal(submitted.candidate_id, 'break-door');
    assert.equal(await token.count(), 0);
    await page.reload();
    await page.waitForFunction(() => window.tabletop);
    assert.equal(await token.count(), 0);
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
});
