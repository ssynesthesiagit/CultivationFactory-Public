// The shipped entry point on an ordinary, unfinished turn: real key handler, action bar and useGroup choice.
// HTTP and DOM layout are stubbed. Until somebody is chosen the map is covered, but the menu is already on the page:
// no key and no sheet button may spend the turn the player cannot see.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {setImmediate as tick} from 'node:timers/promises';
import {createViewerStore} from '../static/tabletop/viewer-identity.js';
import {installDOM} from './objects_dom_stub.mjs';
import {actor, IN, OUT, memoryStorage, tableState} from './viewer_identity_harness.mjs';

async function until(check, message) {
  for (let i = 0; i < 200 && !check(); i++) await tick();
  assert.ok(check(), message);
}

let instance = 0;
async function manualTurn({manual = true, chosen = true} = {}) {
  const id = ++instance, matchId = `turn-guard-${id}`, viewId = `view-${id}`;
  const dom = installDOM(readFileSync(new URL('../static/tabletop/tabletop.html', import.meta.url), 'utf8'));
  const storage = memoryStorage();
  if (chosen) createViewerStore({viewId, storage}).bindPlayer(matchId, ['a']);
  window.sessionStorage = storage;
  window.localStorage = memoryStorage();
  Object.assign(location, {search: `?match=${matchId}&view=${viewId}`,
    origin: 'http://localhost', href: `http://localhost/tabletop?match=${matchId}&view=${viewId}`});
  globalThis.setInterval = () => 0;
  // The fight is not over and it is the bound fighter's turn: the engine offers the
  // actions of that turn, one needing a target picked and one that ends the turn.
  // manual=false is the same fight as the table projects it for a fighter who does not
  // own the menu -- the state still holds it, but this screen has no action bar. Since
  // Slice A (f6c9aa84b) Run turn (S) only starts the server's run for an AI-run fighter; with
  // every fighter AI-run the table waits for Play or S instead of starting the turn by itself.
  const ai = manual ? {} : {controller: 'LOCAL_AUTO'};
  const state = tableState([actor('a', IN, ai), actor('b', OUT, ai)], {matchId});
  state.menu = {actor_id: 'a', decision_id: 'decision-1', state_version: 3, manual,
    end_turn: 'end-turn-1', moves: [],
    actions: [{source_definition_id: 'strike', label: 'Strike', description: 'Hit a creature.',
      options: [{candidate_id: 'strike-b', label: 'Strike B', target_ids: ['b'], option_ids: []},
        {candidate_id: 'strike-a', label: 'Strike yourself', target_ids: ['a'], option_ids: []}]}]};
  Object.assign(state.presentation, {terminal: false, teams: [], initiative_order: []});
  const events = {events: [], dice: [], last_sequence: state.last_sequence};
  const calls = [];
  const response = result => new Response(JSON.stringify(result), {status: 200});
  globalThis.fetch = async (path, options = {}) => {
    calls.push({path, body: options.body ? JSON.parse(options.body) : null});
    if (path.endsWith('/act') || path.endsWith('/auto-step')) return response({status: 'COMMITTED', state, events});
    // S (Run turn) starts the server-owned automatic run since Slice A (f6c9aa84b); it finishes at once here.
    if (path.endsWith('/automatic-run')) return response({running: false, seats: {}});
    if (path.endsWith('/seat-status')) return response({seats: {}});
    if (path === '/api/session') return response({token: 'test'});
    if (path === '/api/tabletop/conditions') return response({conditions: {}});
    if (path === '/api/tabletop/providers') return response({providers: []});
    if (path.includes('/events?')) return response(events);
    if (path.includes('/state?')) return response(structuredClone(state));
    throw Error(`Unexpected production API ${path}`);
  };
  await import(`../static/tabletop/tabletop.js?turn-guard-${id}`);
  await until(() => window.tabletop?.app.matchId === matchId, 'complete table boots');
  const {app} = window.tabletop;
  if (manual) await until(() => app.menu?.end_turn, 'the manual turn is on screen');
  else await until(() => app.state && !app.menu, 'the table is on screen without the fighter action bar');
  // A "write" is the submitted act or automatic-run start, the thing the covered guards must stop.
  const writes = () => calls.filter(call => call.body && /\/act$|\/automatic-run$/.test(call.path));
  const key = (name, code) => dom.dispatch('keydown', {target: dom.body, key: name, code: code || name});
  return {dom, app, writes, space: () => key(' ', 'Space'), step: () => key('s', 'KeyS'), endTurn: 'end-turn-1'};
}

test('Space ends a visible turn once; before anybody is chosen it and a sheet button send nothing', async () => {
  const covered = await manualTurn({chosen: false});
  covered.dom.querySelector('#ttViewerPicker').close();
  await covered.space();
  const [strike] = covered.app.menu.actions;
  assert.equal(await window.tabletop.useGroup({...strike, options: strike.options.slice(0, 1)}), false);
  for (let i = 0; i < 20; i++) await tick();        // a submission would reach /act within these turns
  assert.deepEqual(covered.writes(), []);
  assert.match(covered.dom.querySelector('#ttToasts').children.map(node => node.textContent).join(), /Nothing was sent/);

  const h = await manualTurn();
  await h.space();
  await until(() => h.writes().length === 1, 'Space ends the turn when the view is available');
  assert.equal(h.writes()[0].body.candidate_id, h.endTurn);
  await until(() => !h.app.busy, 'the turn is settled before the next page opens');
});

test('S steps a visible fight and nothing before anybody is chosen', async () => {
  const covered = await manualTurn({manual: false, chosen: false});
  covered.dom.querySelector('#ttViewerPicker').close();
  await covered.step();
  for (let i = 0; i < 20; i++) await tick();        // a step would reach /automatic-run within these turns
  assert.deepEqual(covered.writes(), []);

  const h = await manualTurn({manual: false});
  await h.step();
  await until(() => h.writes().length === 1, 'a visible S lets the fight move on');
  assert.match(h.writes()[0].path, /automatic-run$/);
  await until(() => !h.app.busy && !h.app.automaticRun, 'the visible step settles');
});
