// Production request code, no GUI, network or model inference.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {renderBindings} from './render_bindings.mjs';

const source = readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');
function piece(name, async = false) {
  const start = source.indexOf(`${async ? 'async ' : ''}function ${name}(`);
  assert.ok(start >= 0);
  return source.slice(start, source.indexOf('\n}', start) + 2);
}
function deferred() {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return {promise, resolve};
}
const flush = () => new Promise(done => setImmediate(done));

test('menu read starts during commit playback and applies after it', async () => {
  const playback = deferred(), fetchedRead = deferred();
  const oldMenu = {decision_id: 'old', state_version: 10, actor_id: 'p', actions: [], end_turn: 'end'};
  const app = {matchId: 'm', state: {menu: oldMenu}, menu: oldMenu, lastSequence: 20};
  const next = {menu: null, menu_pending: {state_version: 11}, last_sequence: 21};
  const fetched = {menu: {decision_id: 'next', state_version: 11, actor_id: 'p', actions: [], end_turn: 'end'}, last_sequence: 21};
  let reads = 0, readArgs = null;
  const bindings = {
    app, hint() {}, synchronizePresets: async () => {}, refuseCoveredView: () => false,
    document: {body: {classList: {add() {}, remove() {}}}}, enc: encodeURIComponent,
    withReactions: send => send([]), api: async () => ({status: 'COMMITTED', state: next, events: {}}),
    ...renderBindings,
    playEvents: async () => { app.eventPlayback = playback.promise; await playback.promise; },
    readTableState: (...args) => { reads++; readArgs = args; return fetchedRead.promise; },
    refresh: () => { throw new Error('deferred menu must not use the refresh waterfall'); },
    menuReadFor: () => ({}), resumeServerPrompt() {}, gmNotice() {}, toast() {}, handleUnavailableFight: async () => false,
  };
  const code = `let refreshSequence=0; let deferredMenuRead=null;
    ${piece('requestDeferredMenu')}
    function render(state) { app.state=state; app.menu=state.menu; app.lastSequence=Math.max(app.lastSequence, state.last_sequence || 0); if (state.menu_pending) requestDeferredMenu(); }
    ${piece('act', true)}
    return {act, requestDeferredMenu};`;
  const ui = Function(...Object.keys(bindings), code)(...Object.values(bindings));
  const pending = ui.act('end');
  await flush();
  assert.equal(reads, 1); // the menu read started while playback is still pending
  assert.equal(readArgs[0], 'm');
  assert.equal(readArgs[2], true);
  assert.equal(app.menu, null); // old choices cleared at commit
  assert.equal(ui.requestDeferredMenu(next), ui.requestDeferredMenu(next)); // render/polls cannot supersede
  assert.equal(reads, 1);
  playback.resolve();
  // act() returns while the fetched read is still pending: it must not
  // await the kicked read (the read itself waits on app.eventPlayback).
  assert.equal(await pending, true);
  assert.notEqual(app.state, fetched); // fetched state applies only on its own read resolving
  fetchedRead.resolve(fetched);
  await flush();
  await flush();
  assert.equal(app.busy, false);
  assert.equal(app.state, fetched);
  assert.equal(app.menu, fetched.menu);
});

test('a fetched menu ahead of the played cursor plays its tail before render', async () => {
  const tailRows = [22, 23, 24, 25].map(event_sequence => ({event_sequence, event_type: 'TEST_EVENT'}));
  const fetched = {menu: {decision_id: 'next', state_version: 11, actor_id: 'p', actions: [], end_turn: 'end'}, last_sequence: 25};
  const app = {matchId: 'm', fog: 'own', lastSequence: 21, menu: null,
    state: {menu_pending: {state_version: 11}, last_sequence: 21}};
  const order = [];
  let played = null, apiPath = null, prompted = null, toastMessage = null;
  const api = async path => { apiPath = path; return {events: tailRows, dice: [], last_sequence: 25}; };
  const realEventsThroughState = Function('api', 'enc',
    `${piece('eventsThroughState', true)}; return eventsThroughState;`)(api, encodeURIComponent);
  const bindings = {
    app, hint() {}, enc: encodeURIComponent, isManualActor: () => false,
    readTableState: async () => fetched,
    api, eventsThroughState: realEventsThroughState,
    playEvents: async result => { order.push('play'); played = result;
      app.lastSequence = Math.max(app.lastSequence, result.last_sequence || 0); },
    render: s => { order.push('render'); app.state = s; app.menu = s.menu;
      app.lastSequence = Math.max(app.lastSequence, s.last_sequence || 0); },
    resumeServerPrompt: s => { prompted = s; },
    handleUnavailableFight: async () => false, toast: m => { toastMessage = m; },
  };
  const read = Function(...Object.keys(bindings), `let refreshSequence=0; let deferredMenuRead=null;
    ${piece('requestDeferredMenu')}
    return requestDeferredMenu;`)(...Object.values(bindings));
  await read();
  assert.equal(toastMessage, null);
  assert.equal(apiPath, '/api/tabletop/matches/m/events?after=21');
  assert.deepEqual(order, ['play', 'render']); // tail plays before render advances the cursor
  assert.deepEqual(played.events.map(row => row.event_sequence), [22, 23, 24, 25]);
  assert.equal(played.last_sequence, 25);
  assert.equal(app.state, fetched);
  assert.equal(app.menu, fetched.menu);
  assert.equal(prompted, fetched);
});

test('a late next-menu read cannot overwrite a newer commit or another match', async () => {
  for (const change of ['commit', 'match']) {
    const wait = deferred(), displayed = [];
    const app = {matchId: 'm', fog: 'own', lastSequence: 21, state: {menu_pending: {state_version: 11}}};
    const bindings = {
      app, hint() {}, enc: encodeURIComponent,
      readTableState: () => wait.promise,
      render: s => displayed.push(s), resumeServerPrompt() {},
      handleUnavailableFight: async () => false, toast() {},
    };
    const ui = Function(...Object.keys(bindings), `let refreshSequence=0; let deferredMenuRead=null;
      ${piece('requestDeferredMenu')}
      return {read: requestDeferredMenu, newer: () => {refreshSequence++;}};`)(...Object.values(bindings));
    const read = ui.read();
    await Promise.resolve();
    if (change === 'commit') ui.newer();
    else app.matchId = 'other';
    wait.resolve({menu: {decision_id: 'late', state_version: 11}, last_sequence: 21});
    await read;
    assert.deepEqual(displayed, []);
  }
});

test('automatic playback does not start while a human menu is pending', async () => {
  const app = {matchId: 'm', state: {menu_pending: {state_version: 11}}, busy: false, menu: null};
  const play = Function('app', 'presentation', 'actorById', 'isManualActor',
    `${piece('play', true)}; return play;`)(app, () => ({current_actor_id: 'human'}),
      () => ({active: true, controller: 'MANUAL'}), () => true);
  // The old per-decision loop no longer exists. Its replacement must still
  // yield to a human WITHOUT a start command or a deferred binding read.
  assert.equal(await play(), false);
});

test('a different committed version starts its own menu read', async () => {
  const app = {matchId: 'm', state: {menu_pending: {state_version: 11}}};
  const waits = [deferred(), deferred()];
  const rendered = [];
  let reads = 0;
  const request = Function('app', 'readTableState', 'render', 'resumeServerPrompt',
    'handleUnavailableFight', 'toast',
    `let refreshSequence=0; let deferredMenuRead=null; const hint = () => {};
    ${piece('requestDeferredMenu')}; return requestDeferredMenu;`)(
    app, () => waits[reads++].promise, s => rendered.push(s), () => {}, async () => false, () => {});
  const first = request();
  assert.equal(request(), first);
  app.state.menu_pending.state_version = 12;
  const second = request();
  assert.notEqual(second, first);
  waits[0].resolve({menu: {decision_id: 'v11', state_version: 11}, last_sequence: 21});
  await first;
  assert.deepEqual(rendered, []); // the stale version is dropped, not rendered
  assert.equal(request(), second); // the old finally cannot clear the new read
  waits[1].resolve({menu: {decision_id: 'v12', state_version: 12}, last_sequence: 22});
  await second;
  assert.equal(reads, 2);
  assert.equal(rendered.length, 1);
  assert.equal(rendered[0].menu.decision_id, 'v12');
});

test('an acknowledgement for a closed fight cannot clear another fight menu', async () => {
  const started = deferred(), acknowledgement = deferred();
  const app = {matchId: 'm', menu: {manual: true}, state: {menu: {decision_id: 'old', state_version: 10}}, lastSequence: 20};
  const forbidden = () => { throw new Error('old fight touched the new table'); };
  const bindings = {
    app, hint() {}, synchronizePresets: async () => {}, refuseCoveredView: () => false,
    document: {body: {classList: {add() {}, remove() {}}}}, enc: encodeURIComponent,
    withReactions: send => send([]), api: () => { started.resolve(); return acknowledgement.promise; },
    invalidateTargeting: forbidden, renderActionBar: forbidden, playEvents: forbidden,
    render: forbidden, refresh: forbidden, requestDeferredMenu: forbidden, gmNotice: forbidden,
    toast: forbidden, menuReadFor: () => ({}), handleUnavailableFight: async () => false,
  };
  const act = Function(...Object.keys(bindings), `let refreshSequence=0;
    ${piece('act', true)}; return act;`)(...Object.values(bindings));
  const pending = act('end');
  await started.promise;
  const newState = {menu: {decision_id: 'new', state_version: 30}};
  app.matchId = 'other'; app.state = newState; app.menu = newState.menu;
  acknowledgement.resolve({status: 'COMMITTED', state: {menu: null, menu_pending: {state_version: 11}}});
  assert.equal(await pending, false);
  assert.equal(app.state, newState);
  assert.equal(app.menu, newState.menu);
});
