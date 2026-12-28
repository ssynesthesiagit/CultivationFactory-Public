// Model seats at the table (owner 2026-10-06/07): who plays a fighter and the model picker.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {controlOf, isModelSeat, modelOwner, pickerHtml, playedByHtml, providerLabel, serverDriving} from '../static/tabletop/seats.js';
import {resolveViewerIdentity} from '../static/tabletop/viewer-identity.js';
import {renderFightSetup} from '../static/tabletop/fight-setup-prompt.js';
import {renderBindings} from './render_bindings.mjs';

// These controller/lifecycle fixtures explicitly choose GM presentation. The
// independent player binding and first-frame gate are tested in the identity suite.
const currentViewer = () => resolveViewerIdentity({version:1,role:'gm',actor_ids:[]},[],{seats:{}});

const providers = [{id: 'local', label: 'Local Qwen', kind: 'local', model: 'qwen3:8b'}, {id: 'api', label: 'My <API>', kind: 'openai_compatible', model: 'm1', vision: true}];
const status = {seats: {a: {control: 'MODEL', provider_id: 'api'}, b: {control: 'AI'}}, status: 'DECIDING', actor_id: 'a', text: 'A is deciding…'};

test('seat helpers read the saved seats', () => {
  assert.equal(isModelSeat(status, 'a'), true);
  assert.equal(isModelSeat(status, 'b'), false);
  assert.equal(isModelSeat(null, 'a'), false);
  assert.equal(controlOf(status, 'a', true), 'MODEL');
  assert.equal(controlOf(status, 'c', true), 'MANUAL');
  assert.equal(controlOf(status, 'c', false), 'LOCAL_AUTO');
  assert.equal(providerLabel(providers, 'api'), 'My <API>');
  assert.equal(providerLabel(providers, 'gone'), 'a model');
});

test('Model button only when a provider is installed', () => {
  assert.match(playedByHtml(providers), /data-control="MODEL"/);
  assert.doesNotMatch(playedByHtml([]), /data-control="MODEL"/);
});

test('picker lists providers escaped, preselects the current one, explains when none exist', () => {
  const html = pickerHtml(providers, 'api');
  assert.match(html, /value="api" checked/);
  assert.doesNotMatch(html, /value="local" checked/);
  assert.match(html, /My &lt;API&gt;/);
  assert.match(html, /API · m1 · sees the map/);
  assert.match(pickerHtml(providers, null), /value="local" checked/);
  assert.match(pickerHtml([], null), /No models are set up yet/);
});

// The real table code: a model's turn shows "is deciding…" and never this player's menu.
test('action bar on a model turn shows who decides, not the menu', async () => {
  const source = readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');
  const from = source.indexOf('function renderActionBar(');
  const to = source.indexOf('\n}', from) + 2;
  const el = () => ({listeners: {}, textContent: '', addEventListener(t, f) { this.listeners[t] = f; }});
  const bar = {html: '', parts: {}, set innerHTML(v) { this.html = v; this.parts = {}; }, get innerHTML() { return this.html; },
    querySelector(sel) { return (this.parts[sel] ||= el()); }};
  const app = {seatStatus: status, providers, menu: {actor_id: 'a', actions: [{label: 'Strike'}]}};
  const p = {match_id: 'm', current_actor_id: 'a', actors: [{entity_id: 'a', display_name: 'Ana'}]};
  const render = new Function('$', 'app', 'presentation', 'actorById', 'modelOwner', 'providerLabel', 'serverDriving', 'toggleAIPlayback', 'currentViewer',
    source.slice(from, to) + '\nreturn renderActionBar;')(
    () => bar, app, () => p, id => p.actors.find(a => a.entity_id === id), modelOwner, providerLabel, serverDriving, () => {}, currentViewer);
  await render();
  assert.equal(bar.parts.strong.textContent, 'Ana');
  assert.equal(bar.parts['.tt-muted'].textContent, 'is deciding… (played by My <API>)');
  assert.doesNotMatch(bar.html, /Strike/);
});

test('a summon follows its owner\'s model seat; a defeated slot never belongs to the model', () => {
  assert.equal(modelOwner(status, {entity_id: 'a'}), 'a');
  assert.equal(modelOwner(status, {entity_id: 'spirit', owner_id: 'a'}), 'a');
  assert.equal(modelOwner(status, {entity_id: 'a', active: false}), null);
  assert.equal(modelOwner(status, {entity_id: 'b'}), null);
});

// The real refresh / render-scheduling / prompt-answer code (scheduleSeatPoll, resumeServerPrompt, refresh and
// resumePendingAction) against a scripted server. Only the network, the reaction dialog and the clock are stubs; timers
// are cancellable like the browser's.
function lifecycle(states, {postFails = 0, readFails = 0, actionBarDOM = false} = {}) {
  const source = readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');
  const piece = (name, async = false) => {
    const from = source.indexOf(`${async ? 'async ' : ''}function ${name}(`);
    return source.slice(from, source.indexOf('\n}', from) + 2);
  };
  const timers = new Map(); let nextTimer = 1;
  const dom = actionBarDOM ? actionBarDocument() : null;
  const asked = [], posts = [], usedGroups = [];
  const app = {seatStatus: {seats: {a: {control: 'MODEL', provider_id: 'api'}}, status: 'IDLE'}, busy: false, menu: null,
    matchId: 'm', state: states[0], fog: 'off', lastSequence: states[0].last_sequence ?? 0, promptInFlight: null, seatPoll: null, docks: new Map()};
  let reads = 0, renders = 0, failReads = readFails, failPosts = postFails, server = 0;
  const env = {
    app, pausedNote: () => '', presentation: () => app.state?.presentation, serverDriving, enc: encodeURIComponent,
    ...renderBindings,
    currentViewer, reconcileViewerIdentity:()=>false,
    document: dom?.document || {hidden: false}, $: () => dom?.bar,
    isManualActor: () => true, actorById: id => app.state?.presentation.actors.find(a => a.entity_id === id) || {},
    setTimeout: fn => { const id = nextTimer++; timers.set(id, fn); return id; }, clearTimeout: id => { timers.delete(id); },
    readTableState: async () => { reads++; if (failReads > 0) { failReads--; throw new Error('offline'); } return states[Math.min(server, states.length - 1)]; },
    loadSeats: async () => {}, playEvents: async () => {}, gmNotice() {}, toast: () => {}, handleUnavailableFight: async () => false,
    api: async (path, options) => {
      if (!options?.body) return {events: [], last_sequence: 0};          // the events read in refresh
      posts.push(options.body);
      if (failPosts > 0) { failPosts--; throw new Error('post failed'); }  // the answer did not commit
      server++;                                                          // the server moves to its next state
      const next = states[Math.min(server, states.length - 1)];
      return next.pending_action ? {status: 'REACTION_REQUIRED', reaction: next.pending_action.reaction} : {status: 'COMMITTED', state: next, events: {events: []}};
    },
    // The dialog: the player answers "Pass" at once.
    askReaction: async prompt => { asked.push(prompt.context.checkpoint); return 'DECLINE'; },
    render: state => { renders++; app.state = state; app.menu = state.menu || null; env.renderActionBar(); fns.scheduleSeatPoll(); },
  };
  if (dom) {
    // The real bar; the fighter's own turn (its dock) stands for itself.
    const controls = dom.document.createElement('div');
    controls.className = 'tt-dock';
    const helpers = {...env, modelOwner, automaticSlot: () => false, renderFightSetup, useGroup(group) { usedGroups.push(group); },
      dockFor: () => ({node: controls, note: {}, controls, ranked: {}, view: {update() {}}}), dockControls: () => [], assist() {}, liveOf: actor => actor};
    env.renderActionBar = new Function(...Object.keys(helpers), piece('renderActionBar') + '\nreturn renderActionBar;')(...Object.values(helpers));
  }
  let fns;
  fns = new Function(...Object.keys(env), ['let refreshSequence = 0; let deferredMenuRead = null;', piece('appendReactionAnswer'), piece('scheduleSeatPoll'), piece('resumeServerPrompt'), piece('renderObservedState'),
    piece('eventsThroughState', true), piece('refresh', true), piece('pollTable', true), piece('resumePendingAction', true), 'return {scheduleSeatPoll, resumeServerPrompt, refresh, pollTable};'].join('\n'))(...Object.values(env));
  const settle = () => new Promise(r => setTimeout(r, 0));
  const tick = async () => { const [id, fn] = timers.entries().next().value || []; if (!fn) return false; timers.delete(id); await fn(); await settle(); return true; };
  return {app, fns, timers, asked, posts, usedGroups, tick, settle, dom, renderActionBar: env.renderActionBar, advance: () => { server++; }, get reads() { return reads; }, get renders() { return renders; }};
}

// Minimal DOM platform for the real renderer: node replacement drops focus,
// details default closed, and scroll belongs to the existing node. This is a
// Node lifecycle check; the lead verifies actual Chromium layout separately.
function actionBarDocument() {
  const document = {hidden: false, activeElement: null};
  class Element {
    constructor(tag) { this.tagName = tag; this.children = []; this.parentNode = null; this.dataset = {}; this.open = false; this.scrollTop = 0; this.listeners = {}; this.ownerDocument = document; }
    get lastChild() { return this.children.at(-1); }
    appendChild(node) {
      if (node.parentNode) node.parentNode.children.splice(node.parentNode.children.indexOf(node), 1);
      node.parentNode = this; this.children.push(node); return node;
    }
    append(...nodes) { for (const node of nodes) if (typeof node === 'object') this.appendChild(node); }
    contains(node) { return this === node || this.children.some(child => child.contains(node)); }
    replaceChildren(...nodes) {
      if (this.contains(document.activeElement)) document.activeElement = null;
      for (const child of this.children) child.parentNode = null;
      this.children = [];
      this.append(...nodes);
    }
    set innerHTML(value) {
      this.html = value;
      this.replaceChildren();
      for (const match of value.matchAll(/<(h3|div|b|small|strong|span)\b([^>]*)>/g)) {
        const child = new Element(match[1]);
        child.className = /class="([^"]*)"/.exec(match[2])?.[1] || '';
        this.appendChild(child);
      }
    }
    querySelector(selector) {
      const [first, ...rest] = selector.split(' ');
      const matches = node => first.startsWith('.') ? (node.className || '').split(' ').includes(first.slice(1)) : node.tagName === first;
      const search = node => { for (const child of node.children) { if (matches(child)) return child; const found = search(child); if (found) return found; } return null; };
      const found = search(this);
      return rest.length ? found?.querySelector(rest.join(' ')) : found;
    }
    setAttribute(name, value) { this[name] = value; }
    getAttribute(name) { return this[name] ?? null; }
    addEventListener(type, listener) { this.listeners[type] = listener; }
    click() { this.listeners.click?.(); }
    focus() { document.activeElement = this; }
  }
  document.createElement = tag => new Element(tag);
  const bar = new Element('div');
  return {document, bar};
}
const driving = {presentation: {terminal: false, current_actor_id: 'b', actors: []}};
const prompt = checkpoint => ({...driving, pending_action: {method: 'auto_step', request: {after: 1}, reaction: {context: {reactor_id: 'me', checkpoint}}}});

test('a busy moment skips a tick but never ends the observer; only one timer is ever pending', async () => {
  const h = lifecycle([driving]);
  await h.fns.refresh();
  assert.equal(h.timers.size, 1);
  h.app.busy = true;
  await h.tick();
  assert.equal(h.reads, 1);
  assert.equal(h.timers.size, 1);
  h.app.busy = false;
  await h.tick();
  assert.equal(h.reads, 2);
  assert.equal(h.timers.size, 1);          // render's reschedule cancelled the older handle
});

test('a failed refresh keeps the observer going', async () => {
  const h = lifecycle([driving], {readFails: 1});
  h.fns.scheduleSeatPoll();               // no state yet: still a model fight, so it starts
  h.app.state = driving;
  h.fns.scheduleSeatPoll();
  await h.tick();                          // the read fails
  assert.equal(h.reads, 1);
  assert.equal(h.timers.size, 1);          // and polling continues
  await h.tick();
  assert.equal(h.reads, 2);
});

test('a server prompt goes through the real answer path; a failed POST reopens it; success reaches the next prompt', async () => {
  const h = lifecycle([prompt('HIT'), prompt('SAVE'), driving], {postFails: 1});
  await h.fns.refresh(); await h.settle(); await h.settle();
  assert.deepEqual(h.asked, ['HIT']);      // opened and answered once
  assert.equal(h.posts.length, 1);         // that answer's POST failed …
  assert.equal(h.app.busy, false);         // … and the page is not stuck busy
  assert.equal(h.timers.size, 1);         // … and still observing
  await h.tick(); await h.settle();
  // Exactly: the same outstanding prompt once more for an explicit retry, then the next prompt once, nothing duplicated.
  assert.deepEqual(h.asked, ['HIT', 'HIT', 'SAVE']);
  assert.equal(h.posts.length, 3);         // failed HIT, retried HIT, SAVE
  assert.equal(h.app.busy, false);
  await h.tick(); await h.settle();
  assert.deepEqual(h.asked, ['HIT', 'HIT', 'SAVE']);   // later refreshes open nothing again
});

test('a running observer keeps a human menu observed and stops when the fight ends', async () => {
  const h = lifecycle([driving, {...driving, menu: {actor_id: 'me'}}]);
  await h.fns.refresh();
  assert.equal(h.timers.size, 1);
  h.app.state = {...driving, menu: {actor_id: 'me'}}; h.app.menu = h.app.state.menu;
  h.fns.scheduleSeatPoll();
  assert.equal(h.timers.size, 1);          // server reactions can suspend this menu
  const h2 = lifecycle([driving]);
  await h2.fns.refresh();
  h2.app.state = {presentation: {terminal: true, actors: []}};
  h2.fns.scheduleSeatPoll();
  assert.equal(h2.timers.size, 0);
});

test('human action, blocked model reaction, human follow-up: real refresh/resume path with no committed events', async () => {
  const menu = {actor_id: 'me', manual: true, actions: []};
  const waiting = {...driving, menu, model_deciding: true, last_sequence: 0};
  const human = {...prompt('FOOTWORK'), menu, last_sequence: 0};
  const h = lifecycle([waiting, human, {...driving, menu, last_sequence: 1}]);
  h.app.seatStatus.status = 'DECIDING';
  await h.fns.refresh();
  assert.equal(h.app.menu, menu);
  assert.equal(h.timers.size, 1);
  assert.deepEqual(h.asked, []);
  await h.tick();                         // still blocked; no clicks and no committed events
  assert.deepEqual(h.asked, []);
  h.advance(); h.app.seatStatus.status = 'IDLE';
  await h.tick(); await h.settle();
  assert.deepEqual(h.asked, ['FOOTWORK']);
  assert.equal(h.posts.length, 1);
  assert.equal(h.app.busy, false);
  await h.tick();
  assert.deepEqual(h.asked, ['FOOTWORK']);
});

test('idle observation keeps an unchanged human menu without cancelling its target pick', async () => {
  const state = {...driving, menu: {actor_id: 'me', manual: true, actions: []}};
  const h = lifecycle([state]);
  await h.fns.refresh();
  assert.equal(h.renders, 1);
  await h.tick();
  await h.fns.pollTable();
  assert.equal(h.reads, 3);
  assert.equal(h.renders, 1);  // full render invalidates targeting; the observer must leave it alone
  assert.equal(h.timers.size, 1);
});

test('fight setup is visible in the real action bar, activates its group, and leaves when complete', async () => {
  const group = {source_definition_id: 'system:combat.fight_setup', options: [{candidate_id: 'setup-choice'}]};
  const state = {presentation: {terminal: false, current_actor_id: 'me', actors: [
      {entity_id: 'me', display_name: 'Player'}, {entity_id: 'other', display_name: 'Other Fighter'}]},
    setup_owners: ['other'], menu: {actor_id: 'me', manual: true, actions: [group]}};
  // The player's view is opened first (refresh), as a player reaches the bar; renderActionBar alone returns at the viewer guard.
  const done = {presentation: state.presentation, setup_owners: [], last_sequence: 1,
    menu: {actor_id: 'me', manual: true, moves: [], actions: [{source_definition_id: 'ability', label: 'Strike', description: 'Strike one creature.', options: []}]}};
  const h = lifecycle([state, done], {actionBarDOM: true});
  await h.fns.refresh(); await h.settle();
  assert.equal(h.dom.bar.children[0].querySelector('strong').textContent, 'Finish fight setup');
  assert.match(h.dom.bar.children[0].children[1].textContent, /Still to choose: Other Fighter/);
  h.app.state.pending_action = {method: 'auto_step'};
  await h.renderActionBar();
  assert.equal(h.dom.bar.querySelector('button').disabled, true);
  h.app.state.pending_action = null;
  await h.renderActionBar();
  h.dom.bar.querySelector('button').click();
  assert.deepEqual(h.usedGroups, [group]);

  h.advance();  // the server has finished the setup and sends the ordinary turn
  await h.fns.refresh(); await h.settle();
  assert.notEqual(h.dom.bar.children[0]?.querySelector('strong')?.textContent, 'Finish fight setup');
  assert.equal(h.dom.bar.children[0].className, 'tt-dock', 'ordinary turn controls return');
});

test('pollTable opens a follow-up prompt with a retained human menu and an empty event feed', async () => {
  const menu = {actor_id: 'me', manual: true};
  const h = lifecycle([{...driving, menu, model_deciding: true}, {...prompt('HIT'), menu}, {...driving, menu}]);
  await h.fns.refresh();
  h.advance();
  await h.fns.pollTable(); await h.settle();
  assert.deepEqual(h.asked, ['HIT']);
  assert.equal(h.posts.length, 1);
});

// Since session-owned automatic turns (f6c9aa84b, Slice A) Play is the server's automatic-run start (play()), which
// clears the persisted Pause itself (agent_seats/runner.py start); the browser never runs AI turns.
test('Pause posts the fight flag and refreshes; Play resumes through the server-owned automatic run', async () => {
  const source = readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');
  const from = source.indexOf('async function toggleAIPlayback(');
  const piece = source.slice(from, source.indexOf('\n}', from) + 2);
  const app = {seatStatus: {...status, paused: false, running: true}, matchId: 'm', playing: false};
  const posts = []; let refreshed = 0, played = 0;
  const toggle = new Function('app', 'serverDriving', 'api', 'enc', 'refresh', 'toast', 'play', 'renderActionBar',
    piece + '\nreturn toggleAIPlayback;')(app, serverDriving, async (url, options) => {
      posts.push([url, options.body]); return {...status, paused: options.body.paused};
    }, encodeURIComponent, async () => { refreshed++; }, () => {}, () => { played++; }, () => {});
  await toggle();
  assert.equal(app.userPaused, true);
  assert.equal(app.seatStatus.paused, true);
  assert.equal(refreshed, 1);
  await toggle();
  assert.deepEqual(posts, [['/api/tabletop/matches/m/playback', {paused: true}]]);
  assert.equal(app.userPaused, false);
  assert.equal(played, 1);
});

test('paused model and built-in turns show Paused and wire the same Play control', async () => {
  const source = readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');
  const from = source.indexOf('function renderActionBar(');
  const piece = source.slice(from, source.indexOf('\n}', from) + 2);
  for (const id of ['a', 'b']) {
    const parts = {};
    const bar = {innerHTML: '', querySelector: sel => (parts[sel] ||= {textContent: '', addEventListener(type, fn) { this[type] = fn; }})};
    const app = {seatStatus: {...status, paused: true}, providers, menu: null};
    const actor = {entity_id: id, display_name: id};
    const toggle = () => {};
    const env = {$: () => bar, app, presentation: () => ({current_actor_id: id}), actorById: () => actor, currentViewer,
      modelOwner, serverDriving, providerLabel, toggleAIPlayback: toggle,
      isManualActor: () => false, automaticSlot: () => false, autoStep() {}, setControl() {}, playsHere: () => true,
      renderFightSetup, useGroup() {}};  // no setup owners here: the fight-setup path is covered by the lifecycle test above
    const render = new Function(...Object.keys(env), piece + '\nreturn renderActionBar;')(...Object.values(env));
    await render();
    assert.equal(parts['.tt-muted'].textContent, 'Paused');
    assert.match(bar.innerHTML, /Play AI turns/);
    assert.equal(parts['[data-play]'].click, toggle);
    if (id === 'b') assert.equal(parts['[data-step]'].disabled, true);
  }
});

test('play style follows the model suggestion and only sends an override', async () => {
  const {suggestedStyle, styleToSend, styleHtml} = await import('../static/tabletop/seats.js');
  const qwen = {id: 'qwen', prompt_profile: 'choices'}, big = {id: 'big'};
  assert.equal(suggestedStyle(qwen), 'choices');
  assert.equal(suggestedStyle(big), 'full');
  assert.equal(suggestedStyle({prompt_profile: 'compact'}), 'full');
  assert.equal(styleToSend(qwen, 'choices'), null);
  assert.equal(styleToSend(qwen, 'full'), 'full');
  assert.equal(styleToSend(big, 'choices'), 'choices');
  assert.equal(styleToSend(big, undefined), null);
  const html = styleHtml(qwen, null);
  assert.match(html, /value="choices" checked/);
  assert.match(html, /Pick from a short list \(suggested for this model\)/);
  assert.doesNotMatch(html, /value="full" checked/);
  assert.match(styleHtml(qwen, 'full'), /value="full" checked/);
  assert.equal(styleHtml(undefined, null), '');
});

test('whole-turn planning overrides a compact or tiny model; a saved override is shown and re-sent', async () => {
  const {styleToSend, styleHtml} = await import('../static/tabletop/seats.js');
  for (const profile of ['compact', 'tiny']) {
    const p = {id: 'mid', prompt_profile: profile};
    assert.equal(styleToSend(p, 'full'), 'full');
    assert.equal(styleToSend(p, 'choices'), 'choices');
  }
  assert.equal(styleToSend({id: 'big', prompt_profile: 'full'}, 'full'), null);
  const qwen = {id: 'qwen', prompt_profile: 'choices'};
  const saved = styleHtml(qwen, 'full');
  assert.match(saved, /value="full" checked/);
  assert.equal(styleToSend(qwen, 'full'), 'full');
});

test('fight setup offers installed models and splits a model choice into AI + model seat', async () => {
  const {setupControlHtml, splitSetupControl, MODEL_PREFIX} = await import('../static/tabletop/seats.js');
  const html = setupControlHtml([{id: 'haiku55', label: 'Claude Haiku 5.5'}, {id: 'x"<', label: 'Bad <name>'}]);
  assert.match(html, /<option value="MANUAL">You<\/option><option value="SUGGESTED">You, with suggestions<\/option><option value="LOCAL_AUTO">AI · Mixed<\/option>/);
  assert.match(html, /<option value="MODEL:haiku55">Claude Haiku 5\.5<\/option>/);
  assert.doesNotMatch(html, /Bad <name>/);
  assert.equal(setupControlHtml([]), '<option value="MANUAL">You</option><option value="SUGGESTED">You, with suggestions</option><option value="LOCAL_AUTO">AI · Mixed</option><option value="LOCAL_TACTICS">AI · Tactics</option><option value="LOCAL_DAOHEART">AI · Daoheart</option>');
  assert.match(setupControlHtml([{id: 'internal-code'}]), />Installed model 1<\/option>/);
  assert.doesNotMatch(setupControlHtml([{id: 'internal-code'}]), />internal-code</);
  assert.deepEqual(splitSetupControl(MODEL_PREFIX + 'haiku55'), {mode: 'LOCAL_AUTO', provider: 'haiku55'});
  assert.deepEqual(splitSetupControl('MANUAL'), {mode: 'MANUAL', provider: null});
  assert.deepEqual(splitSetupControl('LOCAL_AUTO'), {mode: 'LOCAL_AUTO', provider: null});
  for (const mode of ['LOCAL_TACTICS', 'LOCAL_DAOHEART']) {
    assert.deepEqual(splitSetupControl(mode), {mode: 'LOCAL_AUTO', provider: null});
  }
  assert.deepEqual(splitSetupControl(''), {mode: 'LOCAL_AUTO', provider: null});
});

test("the GM can identify the saved player and level without revealing the roll on a player's screen", () => {
  const text = readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');
  const start = text.indexOf("const PLAYERS =");
  const end = text.indexOf("\n}", text.indexOf("function playedBy(actor)", start));
  assert.ok(start >= 0 && end > start);
  let gm = true;
  const playedBy = Function("app", "modelOwner", "providerLabel", "isManualActor", "isGMView",
    text.slice(start, end + 2) + "\nreturn playedBy;")(
    {seatStatus: status, providers}, modelOwner, providerLabel, a => a.controller === "MANUAL", () => gm);
  const actor = {entity_id: "b", controller: "LOCAL_AUTO", computer_player: "tactics", computer_skill: 5};
  assert.equal(playedBy(actor), "Tactics · Level 5");
  assert.equal(playedBy({...actor, computer_player: "daoheart", computer_skill: 2}), "Daoheart · Level 2");
  assert.equal(playedBy({...actor, computer_player: "instinct", computer_skill: -1}), "the AI");
  assert.equal(playedBy({...actor, entity_id: "a"}), "My <API>");
  assert.equal(playedBy({...actor, controller: "MANUAL"}), "you");
  assert.equal(playedBy({...actor, controller: "SUGGESTED"}), "you, with suggestions");
  gm = false;
  assert.equal(playedBy(actor), "the AI");
});
