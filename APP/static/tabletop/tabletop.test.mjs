// node --test APP/static/tabletop/tabletop.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {DEFAULT_FOG_VIEW, NO_FOG_VIEW, fogOn, fogView} from './fog_view.js';
import {createViewerStore, resolveViewerIdentity} from './viewer-identity.js';
import {compactStatePath} from './movement-grid.js';

test('refresh drops an older response after the local fog view changes', async () => {
  const source = readFileSync(new URL('./tabletop.js?v=rel6-2', import.meta.url), 'utf8');
  const memoryStart = source.indexOf('function tokenIdsKey(');
  const refreshStart = source.indexOf('async function readTableState(');
  const refreshEnd = source.indexOf('\nasync function setControl(', refreshStart);
  const eventsStart = source.indexOf('async function eventsThroughState(');
  const eventsEnd = source.indexOf('\n}', eventsStart) + 2;
  assert.ok(eventsStart >= 0 && eventsEnd > eventsStart, 'find eventsThroughState');
  const selectorStart = source.indexOf('$("#ttFog").addEventListener("change"');
  const selectorEnd = source.indexOf('\n$("#ttViewerChange")', selectorStart);
  assert.ok(refreshStart >= 0 && refreshEnd > refreshStart, 'find readTableState and refresh');
  assert.ok(selectorStart >= 0 && selectorEnd > selectorStart, 'find the fog selector handler');

  const pending = [];
  const rendered = [];
  const localViews = [];
  const roster = [{entity_id: 'fighter', primary_combatant: true, controller: 'MANUAL', team_index: 0}];
  const viewerStore = createViewerStore({viewId: 'refresh-test'});
  viewerStore.bindPlayer('match-1', ['fighter']);
  viewerStore.writeFog('match-1', 'team');
  const app = {matchId: 'match-1', fog: 'team', lastSequence: 0,
    state: {presentation: {actors: roster}}, seatStatus: {seats: {}}};
  const api = path => {
    if (path.includes('/state?fog=')) {
      const fog = new URL(path, 'http://tabletop.local').searchParams.get('fog');
      assert.equal(fog, 'true', 'both views retain server perception for immediate local masking');
      return new Promise(resolve => pending.push(resolve));
    }
    if (path.includes('/events?')) return Promise.resolve({events: []});
    throw new Error(`Unexpected request: ${path}`);
  };
  const select = {addEventListener: (_event, handler) => { select.handler = handler; }};
  const bindings = {
    $: selector => selector === '#ttFog' ? select : null,
    app, api, enc: encodeURIComponent, sleep: async () => {}, playEvents: async () => {},
    render: state => rendered.push(state.setting), toast: message => { throw new Error(message); },
    viewerStore, DEFAULT_FOG_VIEW, NO_FOG_VIEW, fogOn, fogView, compactStatePath,
    preferenceStorage: {getItem: () => null},
    currentViewer: () => resolveViewerIdentity(viewerStore.read(app.matchId), roster, app.seatStatus),
    resetViewerPresentation() {}, renderTokens: () => localViews.push(app.fog), renderInspector() {}, renderHighlights() {},
    selectGMView() { throw new Error('this fixture remains an explicitly bound player'); },
    openViewerPicker() { throw new Error('the valid saved binding must not be reprompted'); },
    // The picker also restates the chosen view's help text (fog_view.js); this test is about
    // the stale response, so the picker is not exercised here. tests/fog_view.test.mjs covers it.
    setFogPicker() {},
    // Model seats (seats.js) load beside the state; none in this fight.
    loadSeats: async () => {}, resumeServerPrompt() {},
    // refresh() hands an unavailable fight to handleUnavailableFight; this fixture's fight is available.
    handleUnavailableFight: async () => false,
    // refresh() builds its state path through the movement-grid import; the fixture uses the real helper.
    compactStatePath,
  };
  const harness = new Function(...Object.keys(bindings), [
    'let refreshSequence = 0;',
    source.slice(eventsStart, eventsEnd),
    source.slice(memoryStart, refreshStart),
    source.slice(refreshStart, refreshEnd),
    source.slice(selectorStart, selectorEnd),
    'return {refresh, select: event => $("#ttFog").handler(event)};',
  ].join('\n'))(...Object.values(bindings));

  const older = harness.refresh();
  await new Promise(setImmediate);
  await harness.select({target: {value: 'own'}});
  assert.deepEqual(localViews, ['own'], 'the picker changes the displayed perception immediately');
  assert.equal(viewerStore.readFog('match-1'), 'own');
  assert.equal(pending.length, 1, 'changing local perception does not refetch state');
  const newer = harness.refresh();
  await new Promise(setImmediate);
  assert.equal(pending.length, 2);

  pending[1]({setting: 'newer', last_sequence: 0});
  await newer;
  pending[0]({setting: 'older', last_sequence: 0});
  await older;
  assert.deepEqual(rendered, ['newer']);
});
