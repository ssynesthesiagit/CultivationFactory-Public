// The shipped table's own reaction dialog, driven end to end without a browser and without a network.
//
// This is the module that owns askReaction: the COMPLETE static/tabletop/tabletop.js entry point is imported (a fresh
// cache-busted URL per boot), the reaction prompt reaches it the way a reopened fight does -- as the state's saved
// pending_action, through the real loadMatch -> resumePendingAction -> askReaction path -- and the answer leaves
// through the real #ttReaction buttons as the reactions body the table posts back. Only HTTP transport and browser
// layout are stubbed, exactly as tests/viewer_identity_dialog.test.mjs drives the same entry point. No source text is
// cut by markers or by function name, and no production name is bound to a stand-in.
//
// Usage:  node tests/reaction_dialog_harness.mjs --print <fixture.json>
// Fixture: {"prompt": <the reaction object the table sent>, "option": "<option id>" | null}
// Stdout:  REACTION_DIALOG {"title","text","options":[...],"answers":[...],"reactions":<posted answer>}
import {readFileSync} from 'node:fs';
import {setImmediate as tick} from 'node:timers/promises';
import {installDOM} from './objects_dom_stub.mjs';
import {createViewerStore} from '../static/tabletop/viewer-identity.js';

const MATCH = 'reaction-dialog', VIEW = 'view-reaction-dialog';
const OWNER = 'actor:reaction-dialog-browser', FOE = 'actor:reaction-dialog-browser-foe';
const DEADLINE_MS = 20000;

function memoryStorage() {
  const values = new Map();
  return {getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, String(value)), removeItem: key => values.delete(key)};
}

function actor(id, position) {
  return {entity_id: id, display_name: id, controller: 'MANUAL', team_index: 0, primary_combatant: true,
    active: true, position, conditions: [], footprint: {width_cells: 1, height_cells: 1},
    hit_points: {current: 10, maximum: 10}};
}

async function until(check, message) {
  const deadline = Date.now() + DEADLINE_MS;
  while (!check() && Date.now() < deadline) await tick();
  if (!check()) throw Error(message);
}

// The real markup. The information panel is the one node whose child list the synthesizer reads, and the stub DOM
// models markup rather than layout, so it exposes the child list it already keeps.
function installTableDOM() {
  const dom = installDOM(readFileSync(new URL('../static/tabletop/tabletop.html', import.meta.url), 'utf8'));
  const panel = dom.querySelector('#ttInformation');
  Object.defineProperty(panel, 'childNodes', {get: () => panel.children});
  return dom;
}

// One page per boot: real markup, this screen's viewer binding, and the fight's saved reaction prompt as the
// state's pending_action -- the same payload TabletopService._pending_action hands a reopened fight.
export async function reactionDialog(prompt, option) {
  const dom = installTableDOM();
  const storage = memoryStorage();
  createViewerStore({viewId: VIEW, storage}).bindPlayer(MATCH, [OWNER]);
  window.sessionStorage = storage;
  window.localStorage = memoryStorage();
  Object.assign(location, {search: `?match=${MATCH}&view=${VIEW}`, origin: 'http://localhost',
    href: `http://localhost/tabletop?match=${MATCH}&view=${VIEW}`});
  const menu = {actor_id: OWNER, decision_id: 'turn-1', state_version: 1, actions: [], moves: [], end_turn: 'end-turn'};
  const state = {last_sequence: 1, items: [], objects: [], menu: null,
    map: {width_squares: 12, height_squares: 8, walls: [], floors: []},
    presentation: {match_id: MATCH, display_name: 'Reaction dialog', round_number: 1, current_actor_id: OWNER,
      terminal: false, teams: [], initiative_order: [],
      actors: [actor(OWNER, {x: 3, y: 6}), actor(FOE, {x: 4, y: 6})], zones: [],
      battlefield: {display_name: 'Reaction arena', width_squares: 12, height_squares: 8, blocked_cells: [],
        cover_cells: [], hazard_cells: [], difficult_cells: [], terrain_regions: []}},
    fog_perception: {[OWNER]: {cells: [[3, 6], [4, 6]], creatures: [OWNER, FOE]}}};
  let saved = {...state, pending_action: {schema: 'TabletopPendingAction.v2',
    request: {candidate_id: 'strike', decision_id: 'turn-1', state_version: 1, actor_id: OWNER},
    method: 'act', reaction: prompt, reactions: []}};
  const answered = {...state, menu};
  const events = {events: [], dice: [], last_sequence: 1};
  const sent = [];
  const response = body => new Response(JSON.stringify(body), {status: 200});
  globalThis.fetch = async (path, options = {}) => {
    if (path.endsWith('/act') || path.endsWith('/auto-step')) {
      sent.push(JSON.parse(options.body));
      saved = answered;
      return response({status: 'COMMITTED', state: answered, events});
    }
    if (path.endsWith('/seat-status')) return response({seats: {}});
    if (path === '/api/session') return response({token: 'test'});
    if (path === '/api/tabletop/conditions') return response({conditions: {}});
    if (path === '/api/tabletop/providers') return response({providers: []});
    if (path.includes('/events?')) return response(events);
    if (path.includes('/state?')) return response(structuredClone(saved));
    throw Error(`Unexpected production API ${path}`);
  };
  globalThis.__reactionDialogSerial = (globalThis.__reactionDialogSerial || 0) + 1;
  await import(`../static/tabletop/tabletop.js?reaction-dialog-${globalThis.__reactionDialogSerial}`);
  const dialog = dom.querySelector('#ttReaction');
  // The prompt is the boot signal: a reopened fight presents it from the saved pending_action while the match loads.
  await until(() => dialog.open || sent.length, 'the shipped table presents the saved reaction prompt');
  const shown = {
    title: dialog.querySelector('#ttReactionTitle').textContent,
    // Exactly what the production dialog renderer wrote into #ttReactionText: rules, limits and the option labels.
    text: dialog.querySelector('#ttReactionText').innerHTML,
    options: [...dialog.querySelectorAll('[data-option]')].map(node => node.dataset.option),
    answers: [...dialog.querySelectorAll('[data-answer]')].filter(node => !node.hidden).map(node => node.dataset.answer),
  };
  if (!sent.length) {
    const button = option === null
      ? dialog.querySelector('[data-answer="DECLINE"]')
      : [...dialog.querySelectorAll('[data-option]')].find(node => node.dataset.option === option);
    if (!button) throw Error(`The dialog offered no ${option}; it showed ${JSON.stringify(shown)}`);
    button.onclick();
    await until(() => sent.length, 'the answered prompt reaches the table');
  }
  return {...shown, reactions: sent.at(-1).reactions};
}

if (process.argv[2] === '--print') {
  // A fixture file, so a Python test needs no stdin plumbing through Node's test runner.
  const input = JSON.parse(readFileSync(process.argv[3] || process.env.PI_NODE_TEST_FIXTURE || 0, 'utf8'));
  const shown = await reactionDialog(input.prompt, input.option ?? null);
  process.stdout.write(`REACTION_DIALOG ${JSON.stringify(shown)}\n`);
}
