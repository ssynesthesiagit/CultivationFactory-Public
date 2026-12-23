// Execute the real fighter panel render and tier click, without a browser or server.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {installDOM} from './objects_dom_stub.mjs';
import {h, icon, put} from '../static/tabletop/dom.js';
import {addDecisions, createThinking} from '../static/tabletop/thinking.js';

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

const weighed = {id: 'd1', state_version: 4, actor_id: 'a', round: 2, dao: 'Guardian', goal: '', why: 'Best damage for the resources left.', weighed: 9, options: [
  {name: 'Spear', targets: ['Bo'], score: 40, chosen: true, reasons: [{text: 'Could finish a target', value: 25}, {text: 'What it spends', value: -5}]},
  {name: 'Dodge', targets: [], score: 10, chosen: false, reasons: [{text: 'Staying alive', value: 10}]}]};
const words = node => (node.children || []).map(words).join('') + (node.textContent || '');
const isOpen = node => node.open ?? node.hasAttribute('open');
const planned = {id: 'm1', state_version: 5, actor_id: 'a', round: 2, text: 'Ana plans: Strike.', model: 'm1', seconds: 2.3, instead: 'Dash'};

test('thinking: the newest decision stands on top and open, with its options, scores and reasons; a model plan stands among them', () => {
  installDOM('<body><ol id="list"></ol></body>');
  const list = document.getElementById('list');
  addDecisions(list, [weighed, planned, {...weighed, id: 'd2', actor_id: 'b', state_version: 6}], id => ({a: 'Ana', b: 'Bo'})[id]);
  const turns = [...list.children].map(words);
  assert.match(turns[0], /^BoRound 2, Guardian.*Spear on Bo40Best damage.*Could finish a target\+25What it spends−5.*Dodge10.*Staying alive\+10.*and 7 more/);
  assert.match(turns[1], /^AnaRound 2, Guardian.*Ana plans: Strike\..*would have chosen: Dash.*m1, 2\.3 s.*Spear on Bo40/);
  const [newest, , oldest] = list.querySelectorAll('.tt-thought');
  assert.deepEqual([isOpen(newest.firstElementChild), isOpen(oldest.firstElementChild)], [true, false]);
});

test('thinking: a closed panel asks for nothing; an open one asks for the watched fighters and waits for the table to show the outcome', async () => {
  installDOM('<body><ol id="list"></ol></body>');
  const list = document.getElementById('list'), asked = [];
  let shown = false, version = 4;
  list.checkVisibility = () => shown;
  const update = createThinking({list, fighters: () => ['a'], nameOf: String, state: () => ({presentation: {match_id: 'm', state_version: version}}),
    read: async (match, query) => { asked.push(`${match}?${query}`); return {decisions: [weighed]}; }});
  await update();
  assert.deepEqual(asked, []);
  shown = true;
  await update(); await update();
  assert.deepEqual([asked, list.children.length], [['m?since=0&actor=a'], 0]);
  version = 5;
  await update(); await update(true);
  assert.deepEqual([asked.slice(1), list.querySelectorAll('.tt-thought').length], [['m?since=0&actor=a', 'm?since=4&actor=a'], 1]);
});
