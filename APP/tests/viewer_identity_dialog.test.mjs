import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {setImmediate as tick} from 'node:timers/promises';
import {fightSummaryHtml, summaryAutoOpen} from '../static/tabletop/fight-summary.js';
import {createViewerStore} from '../static/tabletop/viewer-identity.js';
import {renderFightSetup} from '../static/tabletop/fight-setup-prompt.js';
import {Element, installDOM} from './objects_dom_stub.mjs';
import {actor, createTableHarness, functionSource, IN, memoryStorage, OUT, tableState}
  from './viewer_identity_harness.mjs';
import {renderBindings} from './render_bindings.mjs';

// These are the production functions, compiled without the unrelated lobby and
// action panels. The final test imports the complete, unmodified entry point.
// The shared DOM models handlers and dialog state, not layout, focus or top-layer
// painting; those remain part of the browser review procedure.
function production(h, names, extras = {}) {
  const bindings = {app:h.app, currentViewer:h.currentViewer, renderFightSetup,
    $:selector => h.document.querySelector(selector), document:h.document, window:h.window,
    presentation:() => h.app.state?.presentation,
    actorById:id => h.app.state?.presentation.actors.find(row => row.entity_id === id),
    openViewerPicker:h.openViewerPicker, ...extras};
  return new Function(...Object.keys(bindings),
    `${names.map(name => functionSource(name)).join('\n')}\nreturn {${names.join(',')}};`)
    (...Object.values(bindings));
}

function reactionHandlers(h) {
  // The dialog answer path now goes through the production wireReactionDialog and its
  // cancel chain (91545a4e); slice the real definitions so the answer promise is bound
  // exactly as the shipped table binds it. The hint line is presentation only here.
  return production(h, ['wireReactionDialog', 'abilityChoiceActive', 'abilityReserved',
    'cancelAbilityChoice', 'askReactionInput', 'askReaction'], {
    decisionText:prompt => prompt.title || 'Reaction', closeChoice:() => {},
    ...renderBindings,
    hint:() => {}, answersHere:() => true,
    cancelTargeting:() => {}, releaseMapPick:() => {},
    escapeHtml:value => String(value ?? ''),
  });
}

const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
};

test('the open picker accepts its valid fighter while the same fight reload clears the live roster', async () => {
  const h = createTableHarness({roster:[actor('ren',OUT),actor('baili',IN,{controller:'LOCAL_AUTO',team_index:1})]});
  const stateRead = deferred();
  h.api = async url => {
    if (url.endsWith('/seat-status')) return {seats:{}};
    if (url.includes('/events?')) return {events:[],dice:[],last_sequence:1};
    return stateRead.promise;
  };
  const loading = h.loadMatch('match');
  assert.equal(h.app.state, null, 'the real load has cleared the current roster');
  h.document.querySelector('#ttViewerChoices').querySelectorAll('input')[0].checked = true;
  await h.document.querySelector('#ttViewerApply').click();
  assert.deepEqual(h.viewerStore.read('match')?.actor_ids, ['ren']);
  assert.equal(h.document.querySelector('#ttViewerPicker').open, false);
  assert.deepEqual(h.messages, []);
  stateRead.resolve(h.nextState);
  assert.equal(await loading, true);
  assert.equal(h.currentViewer().ready, true);
});

for (const nextMatch of ['match', 'other']) for (const fails of [false, true]) {
  test(`a newer ${nextMatch} load supersedes an older history read even when it ${fails ? 'fails' : 'succeeds'}`, async () => {
    const h = createTableHarness({roster:[actor('ren',OUT)],initialize:false});
    const history = deferred();
    let histories = 0;
    h.api = async url => {
      if (url.endsWith('/seat-status')) return {seats:{}};
      if (url.includes('/events?')) {
        if (++histories === 1) return history.promise;
        return {events:[],dice:[],last_sequence:20};
      }
      return tableState([actor(url.includes('/other/') ? 'other-fighter' : 'ren',OUT)],
        {matchId:url.includes('/other/') ? 'other' : 'match',sequence:20});
    };
    const old = h.loadMatch('match');
    await until(() => histories === 1, 'the older history read is pending');
    assert.equal(await h.loadMatch(nextMatch), true);
    if (fails) history.reject(Error('obsolete history read failed'));
    else history.resolve({events:[],dice:[],last_sequence:99});
    assert.equal(await old, false);
    assert.equal(h.app.matchId, nextMatch);
    assert.equal(h.app.state.presentation.match_id, nextMatch);
    assert.equal(h.app.lastSequence, 20);
    assert.equal(h.app.busy, false);
    assert.deepEqual(h.messages, []);
  });
}

test('a same-match refreshed snapshot owns the pending prompt when initial history completes', async () => {
  const h = createTableHarness({roster:[actor('ren',OUT)],boundIds:['ren'],initialize:false});
  h.nextState.pending_action = {request:{candidate_id:'obsolete'}};
  const history = deferred();
  let requested = false;
  h.api = async url => {
    if (url.endsWith('/seat-status')) return {seats:{}};
    if (url.includes('/events?')) { requested = true; return history.promise; }
    return h.nextState;
  };
  const loading = h.loadMatch('match');
  // History starts beside the state read on this branch, so the request flag alone no longer
  // implies the first paint happened. Wait for that paint while the history promise is still
  // unresolved (it is resolved below), which is the order this test protects: the refreshed
  // snapshot rendered next must be the last paint before history completes.
  await until(() => requested && h.app.state, 'initial history is pending and the first state has painted');
  const updated = {...h.nextState,pending_action:null};
  h.render(updated);
  history.resolve({events:[],dice:[],last_sequence:1});
  assert.equal(await loading, true);
  assert.deepEqual(h.prompts, [], 'a refresh that resolved the prompt cannot revive its old answer');
});

async function until(check, message) {
  for (let i = 0; i < 100 && !check(); i++) await tick();
  assert.ok(check(), message);
}

function installTableDOM() {
  const dom = installDOM(readFileSync(new URL('../static/tabletop/tabletop.html',import.meta.url),'utf8'));
  // The real information renderer needs the native document/child-node contract.
  // Supply it only on this panel; keep the shared minimal DOM unchanged.
  const information = dom.querySelector('#ttInformation');
  information.ownerDocument = dom;
  Object.defineProperty(information, 'childNodes', {get: () => information.children});
  return dom;
}

test('a question that waits while nobody is chosen is asked once a fighter is', async () => {
  const pending_action = {method:'act',request:{candidate_id:'pending'},reaction:{context:{reactor_id:'own'}}};
  const h = createTableHarness({state:{...tableState([actor('own',OUT)]),pending_action},initialize:false});
  assert.equal(await h.loadMatch('match'), true);
  assert.deepEqual(h.prompts, []);
  assert.equal(h.savePlayerView(['own']), true);
  assert.deepEqual(h.prompts, [pending_action]);
});

test('the marks of earlier blows appear once somebody looks at the fight', async () => {
  const h = createTableHarness({state:tableState([actor('own',OUT)]),initialize:false}), drawn = [];
  h.board.recall = events => drawn.push(events);
  assert.equal(await h.loadMatch('match'), true);
  assert.equal(drawn.length, 0);
  h.selectGMView();
  h.selectGMView();
  assert.equal(drawn.length, 1);
});

test('a new fight between computer players begins once somebody watches it, an old one waits for Play', async () => {
  for (const fresh of [true, false]) {
    const h = createTableHarness({state:tableState([actor('own',OUT,{controller_mode:'LOCAL_AUTO'})]),initialize:false});
    const played = [], timers = [];
    const {scheduleAutoPlay, applyViewerChange} = production(h, ['scheduleAutoPlay', 'recallMarks', 'applyViewerChange'], {
      ...renderBindings, scheduleAutoPlay:undefined, play:() => played.push(1), setTimeout:run => timers.push(run),
      serverDriving:() => false, automaticSlot:() => false, isManualActor:() => false, hasManualFighter:() => false,
      board:h.board, viewerStore:h.viewerStore, NO_FOG_VIEW:'none', DEFAULT_FOG_VIEW:'own', resetViewerPresentation() {}, menuHere:() => null, resumeServerPrompt() {},
    });
    const settle = () => { while (timers.length) timers.shift()(); };
    h.app.newFight = fresh ? 'match' : null;
    assert.equal(await h.loadMatch('match'), true);
    scheduleAutoPlay(); settle();
    assert.equal(played.length, 0);
    h.viewerStore.bindGM('match');
    applyViewerChange(); settle();
    assert.equal(played.length, fresh ? 1 : 0);
  }
});

test('player confirmation refuses empty, missing and nonprimary choices without opening the map', async () => {
  const h = createTableHarness({roster:[actor('a',OUT),
    actor('summon',IN,{primary_combatant:false,owner_id:'a',summon_status:'present'})]});
  const picker = h.document.querySelector('#ttViewerPicker');
  assert.equal(picker.open, true);
  await h.document.querySelector('#ttViewerApply').click();
  for (const ids of [['missing'], ['summon'], ['a','missing']]) assert.equal(h.savePlayerView(ids), false);
  assert.equal(h.viewerStore.read('match'), null);
  assert.equal(h.currentViewer().ready, false);
  assert.equal(picker.open, true, 'invalid confirmation keeps the picker usable');
  assert.equal(h.document.body.classList.contains('is-viewer-pending'), true);
  assert.ok(h.board.tokenNode('a').classList.contains('is-hidden'));
  assert.equal(h.calls.length, 0, 'choosing a view sends no fight mutation');
  assert.equal(h.messages.length, 4);
});

test('changing GM fog to a player mode requires an explicit fighter confirmation', async () => {
  const h = createTableHarness({gm:true,roster:[actor('a',OUT),actor('b',IN)]});
  const fog = h.document.querySelector('#ttFog');
  fog.value = 'team';
  await fog.dispatch('change');
  assert.equal(h.currentViewer().status, 'gm');
  assert.equal(h.viewerStore.readFog('match'), 'off');
  assert.equal(fog.value, 'off');
  assert.equal(h.document.querySelector('#ttViewerPicker').open, true);
  const choice = h.document.querySelector('#ttViewerChoices').querySelectorAll('input')
    .find(input => input.value === 'b');
  choice.checked = true;
  await h.document.querySelector('#ttViewerApply').click();
  assert.equal(h.currentViewer().status, 'player');
  assert.deepEqual([...h.currentViewer().ownedIds], ['b']);
  assert.equal(h.viewerStore.readFog('match'), 'own');
  assert.equal(fog.value, 'own');
  assert.equal(h.document.querySelector('#ttViewerPicker').open, false);
  assert.equal(h.calls.length, 0);
});

test('choosing another view closes the summary and seat dialogs', () => {
  const h = createTableHarness({boundIds:['own']});
  const dialogs = ['#ttSummary','#ttSeat'].map(id => h.document.querySelector(id));
  dialogs.forEach(dialog => dialog.showModal());
  h.selectGMView();
  assert.ok(dialogs.every(dialog => !dialog.open));
  assert.equal(h.calls.length, 0);
});

const summaryBindings = {fightSummaryHtml,initials:() => '',TEAM_COLORS:['#fff'],tokenImage:() => null};

test('a covered terminal fight preserves its one-time summary until the viewer is ready', async () => {
  const state = tableState([actor('own',OUT)]);
  state.presentation.terminal = true;
  state.summary = {actors:[],limitations:['A recorded summary is available.']};
  const h = createTableHarness({state});
  const {renderActionBar,openFightSummary} = production(h,
    ['renderActionBar','openFightSummary','fightSummaryOptions','maybeOpenFightSummary'],
    {...summaryBindings,summaryAutoOpen,openLobby:() => {}});
  await renderActionBar();
  openFightSummary();
  assert.equal(h.app.summaryShownFor, undefined);
  assert.ok(!h.document.querySelector('#ttSummary').open);
  assert.match(h.document.querySelector('#ttActionBar').textContent, /Choose fighters/);
  assert.equal(h.savePlayerView(['own']), true);
  await renderActionBar();
  assert.equal(h.app.summaryShownFor, 'match');
  assert.equal(h.document.querySelector('#ttSummary').open, true);
  assert.match(h.document.querySelector('#ttSummaryBody').innerHTML, /recorded summary/);
  h.document.querySelector('#ttSummary').close();
  await renderActionBar();
  assert.equal(h.document.querySelector('#ttSummary').open, false, 'automatic summary is still once per fight');
});

test('the complete production table binds b, replaces private facts on rebinding, and clears them for GM', async () => {
  const other = 'a';
  const dom = installTableDOM();
  assert.equal(dom.body.classList.contains('is-viewer-pending'), true, 'markup covers the first frame before script execution');
  const storage = memoryStorage();
  window.sessionStorage = storage;
  window.localStorage = memoryStorage([['tt-fog','off']]);
  location.search = '?match=dialog-boot&view=boot-view';
  location.origin = 'http://localhost';
  location.href = `http://localhost/tabletop${location.search}`;
  const state = tableState([actor('a',OUT),actor('b',IN)],{matchId:'dialog-boot'});
  state.observer_information = {
    a:{information_text:['Bloodsense: A senses spilled blood.']},
    b:{information_text:['Bloodsense: B senses a fresh wound.']},
  };
  Object.assign(state.presentation,{terminal:true,current_actor_id:null,teams:[],initiative_order:[]});
  const calls = [];
  globalThis.fetch = async (path,options = {}) => {
    calls.push({path,options});
    let result;
    if (path === '/api/session') result = {token:'test'};
    else if (path === '/api/tabletop/conditions') result = {conditions:{}};
    else if (path === '/api/tabletop/providers') result = {providers:[]};
    else if (path.endsWith('/seat-status')) result = {seats:{}};
    else if (path.includes('/events?')) result = {events:[],dice:[],last_sequence:1};
    else if (path.startsWith('/api/tabletop/matches/dialog-boot/state?')) result = structuredClone(state);
    else throw Error(`Unexpected boot API ${path}`);
    return new Response(JSON.stringify(result), {status: 200});
  };
  await import(`../static/tabletop/tabletop.js?viewer-identity-dialog-test-b`);
  for (let i = 0; i < 100 && !window.tabletop; i++) await tick();
  assert.ok(window.tabletop, dom.querySelector('.tt-toast.is-error')?.textContent || 'table startup settled');
  const {app,board} = window.tabletop;
  assert.equal(app.state?.presentation.match_id, 'dialog-boot');
  assert.equal(app.fog, 'own', 'an old origin-wide GM preference does not supply a role');
  assert.equal(dom.body.classList.contains('is-viewer-pending'), true);
  assert.equal(board.tokenNode('a').classList.contains('is-hidden'), true);
  assert.equal(board.tokenNode('b').classList.contains('is-hidden'), true);
  assert.equal(dom.querySelector('#ttInformation').hidden, true, 'private facts stay covered before confirmation');
  assert.equal(dom.querySelector('#ttViewerPicker').open, true);
  const choices = dom.querySelector('#ttViewerChoices').querySelectorAll('input');
  assert.deepEqual(choices.map(input => input.value), ['a','b']);
  choices.find(input => input.value === 'b').checked = true;
  await dom.querySelector('#ttViewerApply').click();
  assert.equal(dom.querySelector('#ttViewerPicker').open, false);
  assert.equal(dom.body.classList.contains('is-viewer-pending'), false);
  assert.equal(board.tokenNode('b').classList.contains('is-hidden'), false);
  assert.equal(board.tokenNode(other).classList.contains('is-hidden'), true);
  assert.equal(board.roofs[0], 0, 'the confirmed occupant opens its building');
  const reloaded = createViewerStore({viewId:'boot-view',storage});
  assert.deepEqual(reloaded.read('dialog-boot').actor_ids, ['b']);
  assert.ok(calls.filter(call => call.path.includes('/state?')).every(call => call.path.includes('fog=true')));
  assert.ok(calls.every(call => !call.options.method || call.options.method === 'GET'));
  assert.equal(dom.querySelector('.tt-toast.is-error'), null);
  const information = dom.querySelector('#ttInformation');
  assert.deepEqual(information.querySelectorAll('p').map(node => node.textContent),
    state.observer_information['b'].information_text, 'only the chosen fighter supplies private facts');
  assert.equal(information.hidden, false);
  await dom.querySelector('#ttViewerChange').click();
  const reboundChoices = dom.querySelector('#ttViewerChoices').querySelectorAll('input');
  for (const input of reboundChoices) input.checked = input.value === other;
  await dom.querySelector('#ttViewerApply').click();
  // Stores cache their own reads for a tab. Reconstruct one to check the
  // persisted rebind, just as a reload would, rather than reuse its old cache.
  assert.deepEqual(createViewerStore({viewId:'boot-view',storage}).read('dialog-boot').actor_ids, [other]);
  assert.deepEqual(information.querySelectorAll('p').map(node => node.textContent),
    state.observer_information[other].information_text, 'rebinding replaces the previous fighter\'s private facts');
  await dom.querySelector('#ttViewerChange').click();
  await dom.querySelector('#ttViewerGM').click();
  assert.equal(information.hidden, true, 'changing away from the player view clears private facts');
  assert.deepEqual(information.childNodes, []);
  assert.ok(calls.every(call => !call.options.method || call.options.method === 'GET'));
});
