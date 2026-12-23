// Execute the real fighter panel render and tier click, without a browser or server.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {installDOM} from './objects_dom_stub.mjs';
import {h, icon, put} from '../static/tabletop/dom.js';

const source = readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');
const start = source.indexOf('function showCreature(');
assert.ok(start >= 0);
const renderSource = source.slice(start, source.indexOf('\n}', start) + 2);

test('clicking TRICKY preserves stored API_AUTO, not a display label', async () => {
  const document = installDOM('<body><div id="ttFighter"></div><div id="ttFighterState"></div></body>');
  const actor = {entity_id: 'fighter', display_name: 'Mira', primary_combatant: true,
    controller: 'Played by a model', ai_tier: 'MASTERMIND',
    hit_points: {current: 20, maximum: 20}};
  const stored = {fighter: 'API_AUTO', other: 'SUGGESTED'};
  const before = {...stored}, requests = [], notices = [];
  let savedTier = actor.ai_tier, refreshes = 0;
  const app = {shown: {}, matchId: 'fight', state: {}, providers: [],
    seatStatus: {seats: {'model-seat': {provider_id: 'fake'}}}};
  const noop = () => {};
  const bindings = {
    app, h, icon, put, faceOf: () => h('span'), loadedSheet: () => null, NO_SHEET: {}, liveOf: row => row,
    createVitals: () => ({numbers: h('div'), state: h('div'), update: noop}), createPips: () => ({node: h('div'), update: noop}),
    projectOf: () => null,
    concentrationCard: () => '', unseenByViewers: () => false,
    playedByHtml: () => '',
    modelOwner: () => 'model-seat', providerLabel: () => 'Model', escapeHtml: String,
    openSeatLog: noop,
    playedByWord: () => 'a model',
    isManualActor: () => false, controlOf: () => 'MODEL', presentation: () => ({terminal: false}),
    enc: encodeURIComponent, refresh: async () => { refreshes++; }, toast: text => notices.push(text),
    api: async (path, options) => {
      requests.push({path, options});
      if (!options?.body) {
        assert.equal(path, '/api/combat/matches/fight');
        return {metadata: {participant_control_modes: {...stored}}};
      }
      assert.equal(path, '/api/combat/matches/fight/controller-mode');
      assert.equal(options.body.actor_id, 'fighter');
      assert.equal(options.body.controller_mode, 'API_AUTO');
      stored.fighter = options.body.controller_mode;
      savedTier = options.body.ai_tier;
    },
  };
  const showCreature = Function(...Object.keys(bindings), renderSource + '; return showCreature;')(...Object.values(bindings));
  showCreature('panel', actor, document.querySelector('#ttFighter'), document.querySelector('#ttFighterState'));
  const button = document.querySelector(`[data-ai-tier="TRICKY"]`);
  assert.ok(button, 'tier remains available beside who plays the fighter');
  await button.click();
  assert.deepEqual(notices, []);
  assert.equal(savedTier, 'TRICKY');
  assert.deepEqual(stored, before, 'tier change must not hand the fighter to a different controller');
  assert.equal(refreshes, 1);
  assert.equal(requests.length, 2, 'read the stored modes before submitting a tier change');
});
