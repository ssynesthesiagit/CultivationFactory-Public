// node --test APP/static/tabletop/fog_memory_board.test.mjs
//
// Remembered fog on the real board. rememberFog() is taken from tabletop.js and run against the real createBoard(),
// so what is recorded per viewer and what a greyed square shows are both checked on the same objects the table uses.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {installDOM} from '../../tests/objects_dom_stub.mjs';
import {createBoard, initials} from './board.js';
import {emptyMemory, ghostCells, loadMemory, memoryKey, recordSeen, saveMemory} from './fog_memory.js';
import {createFogMemoryStore} from './fog_memory_store.js';

installDOM('<body></body>');
const WIDTH = 4, HEIGHT = 2;
const at = (x, y) => y * WIDTH + x;
const seenOnly = indexes => {
  const seen = new Uint8Array(WIDTH * HEIGHT);
  for (const index of indexes) seen[index] = 1;
  return seen;
};

const tabletopSource = readFileSync(new URL('./tabletop.js', import.meta.url), 'utf8');
const tabletopFunction = name => {
  const start = tabletopSource.indexOf(`function ${name}(`);
  return tabletopSource.slice(start, tabletopSource.indexOf('\n}\n', start) + 3);
};
const rememberFogSource = tabletopFunction('rememberFog');
const rememberedCellsSource = tabletopFunction('rememberedCells');

const map = ruleTerrain => ({width: WIDTH, height: HEIGHT, background: {url: null, opacity: 1, style: 'flagstone', seed: 1},
  display: {}, walls: [], trees: [], ruleTerrain, cells: {blocked: [], cover: [], hazard: [], difficult: [], sightGhost: []}});
const coverRow = {type: 'SIMPLE_COVER', look: 'low_wall', cells: [[2, 1]]};
const zoneRow = {zone_id: 'ember', source_definition_id: 'fog.test', affected_cells: [[2, 1]], center: [2, 1], radius_cells: 0,
  trigger_profile: {kind: 'TYPED', name: 'Ember Pool', visual: {material: 'fire'}}};
const goblin = (id, x, y, team = 1) => ({entity_id: id, display_name: 'Goblin', position: {x, y}, team});

// A viewer's session: the real rememberFog bound to a real board and a storage that outlives a "reload".
function session({storage = new Map(), objects = [], owned = [], unseen = [], gm = false, backend} = {}) {
  const host = document.createElement('div');
  document.body.appendChild(host);
  let helpers;
  const board = createBoard(host);
  const store = {getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value)};
  const app = {matchId: 'match-1', fog: 'on', state: {objects}, fogMemory: null};
  const fogMemoryStore = backend ? createFogMemoryStore({storage: store, backend}) :
    {read: key => app.fogMemory?.key === key ? app.fogMemory.memory : loadMemory(store, key),
      ready: () => true, save: (key, memory) => saveMemory(store, key, memory)};
  const roster = new Map();
  // The service sends the complete roster, including creatures outside sight.
  for (const value of storage.values()) {
    try { for (const cell of Object.values(JSON.parse(value).cells || {})) for (const token of cell.tokens || [])
      roster.set(token.id, {entity_id: token.id}); } catch (_) { /* unrelated storage */ }
  }
  const bindings = {app, board, presentation: () => ({actors: app.state.roster || [...roster.values()]}), isGMView: () => gm, memoryKey, loadMemory, saveMemory, recordSeen, ghostCells, emptyMemory, fogMemoryStore,
    preferenceStorage: store, viewerStore: {viewId: 'viewer-a'},
    isOwnedActor: actor => owned.includes(actor.entity_id), unseenByViewers: actor => unseen.includes(actor.entity_id),
    initials, tokenImage: actor => actor.visual?.public_url || null, TEAM_HEX: ['#fff', '#f00'], teamIndex: actor => actor.team || 0};
  helpers = new Function(...Object.keys(bindings), `${rememberedCellsSource}\n${rememberFogSource}\nreturn {rememberedCells, rememberFog};`)(...Object.values(bindings));
  return {board, app, rememberFog: (seen, rows, objects) => {
    for (const row of rows) roster.set(row.entity_id, row);
    return helpers.rememberFog(seen, rows, objects);
  }, rememberedCells: helpers.rememberedCells, storage, fogMemoryStore};
}

// Draw the remembered squares the way tabletop.js does: one board, live map as given, memory as returned.
function look(s, {ruleTerrain = [], zones = [], seen, actors = []}) {
  s.board.setMap(map(ruleTerrain));
  s.board.setZones(zones, {round: 1});
  s.board.setFog(seen);
  s.board.setRemembered(s.rememberFog(seen, actors, new Set(s.app.state.objects.map(row => row.id))));
}


// A session whose fog canvas is a raster. Returns the session; the raster is the board's fog canvas.

test('GHOSTMARK1B seeing Sun Taitian elsewhere permanently clears old positions, including reload', () => {
  const storage = new Map(), s = session({storage});
  const sun = {...goblin('sun', 2, 1), display_name: 'Sun Taitian'};
  look(s, {seen: seenOnly([at(2, 1)]), actors: [sun]});
  look(s, {seen: seenOnly([at(0, 0)]), actors: [{...sun, position: {x: 0, y: 0}}]});
  assert.deepEqual(s.app.fogMemory.memory.cells[at(2, 1)].tokens, []);
  look(s, {seen: seenOnly([at(1, 0)]), actors: []});
  assert.equal(s.board.element.querySelectorAll('.tt-remembered-token').length, 1, 'only the newest unseen position remains');
  const reloaded = session({storage});
  look(reloaded, {seen: seenOnly([at(1, 0)]), actors: []});
  assert.deepEqual(reloaded.app.fogMemory.memory.cells[at(2, 1)].tokens, []);
});

test('GHOSTMARK1BF7 a creature in the match keeps its remembered mark while out of sight, though the viewer-filtered presentation omits it', () => {
  // Lead review BF6R: presentation().actors holds only what the viewer sees, so an out-of-sight creature is missing
  // from it. Purging by that list erased a real creature's mark. The match roster (ids from the service) decides.
  const tok = {id: 'sun', name: 'Sun Taitian', label: 'ST'};
  const key = memoryKey('match-1', 'viewer-a:on', WIDTH, HEIGHT);
  const memory = {version: 4, cells: {[at(2, 1)]: {tokens: [tok], objects: [], zones: [], terrain: []}}};
  const storage = new Map([[key, JSON.stringify(memory)]]), s = session({storage});
  s.app.state.roster = [];                       // viewer-filtered: nobody visible
  s.app.state.remembered_in_match = ['sun'];     // the service: sun is in the fight; goblin-2 was never asked
  look(s, {seen: seenOnly([at(0, 0)]), actors: []});
  assert.deepEqual(s.app.fogMemory.memory.cells[at(2, 1)].tokens, [tok], 'in-match creature keeps its mark');
  assert.equal(s.board.element.querySelectorAll('.tt-remembered-token').length, 1);
  assert.deepEqual(JSON.parse(storage.get(key)).cells[at(2, 1)].tokens, [tok], 'and it persists');
});

test('GHOSTMARK1BF5 an unseen creature keeps its remembered alias even when the full roster names it differently', () => {
  // Sol review: the roster's display name for a creature out of sight ("Sun Taitian") must not overwrite the alias
  // the viewer saw on that square ("A masked traveler"). The ghost, the stored record and the save all keep the alias.
  const key = memoryKey('match-1', 'viewer-a:on', WIDTH, HEIGHT);
  const alias = {id: 'sun', name: 'A masked traveler', label: initials('A masked traveler')};
  const memory = {version: 4, cells: {[at(2, 1)]: {tokens: [alias], objects: [], zones: [], terrain: []}}};
  const storage = new Map([[key, JSON.stringify(memory)]]);
  const s = session({storage});
  s.app.state.roster = [{...goblin('sun', 0, 0), display_name: 'Sun Taitian'}];
  s.app.state.remembered_in_match = ['sun'];
  look(s, {seen: seenOnly([at(0, 0)]), actors: []});   // the creature is out of sight; the roster still names it
  assert.deepEqual(s.app.fogMemory.memory.cells[at(2, 1)].tokens, [alias], 'the unseen alias is not rewritten');
  const ghost = s.board.element.querySelector('.tt-remembered-token');
  assert.match(ghost.querySelector('title').textContent, /^A masked traveler was here/);
  assert.doesNotMatch(s.board.element.innerHTML, /Sun Taitian/, 'the unseen creature’s roster name is not shown');
  assert.deepEqual(JSON.parse(storage.get(key)).cells[at(2, 1)].tokens, [alias], 'the saved memory keeps the alias');
});

test('GHOSTMARK1 table sight captures the known name and clears a departed creature on re-sight', () => {
  const s = session({storage: new Map()});
  const seen = seenOnly([at(2, 1)]);
  look(s, {seen, actors: [{...goblin('stranger', 2, 1), display_name: 'A masked traveler'}]});
  look(s, {seen: seenOnly([at(0, 0)]), actors: []});
  const ghost = s.board.element.querySelector('.tt-remembered-token');
  assert.ok(ghost);
  assert.match(ghost.querySelector('title').textContent, /^A masked traveler was here/);
  look(s, {seen, actors: []});
  assert.equal(s.board.element.querySelector('.tt-remembered-token'), null);
  look(s, {seen: seenOnly([at(0, 0)]), actors: []});
  assert.equal(s.board.element.querySelector('.tt-remembered-token'), null, 'the empty sight-time record survives losing sight again');
});

// visibility() from tabletop.js, bound to a session's board and saved record, with no live viewer to see from.

test('renderTokens hands the saved record to setFog as its fourth argument', () => {
  assert.match(tabletopSource, /board\.setFog\(seen, app\.explored, fogGeometry\(seen\), app\.savedExplored\);/);
});


// Partly lit square: a viewer in the left room sees through a doorway (wall x=2, gap y=1), so (3,0) is lit only at its
// lower-left corner. Its centre is dark, and the old seed read the centre, so it dimmed the whole square.

function frameExplored(indexes, explored = new Uint8Array(WIDTH * HEIGHT)) {
  for (const index of indexes) explored[index] = 1;
  return explored;
}


// A 2-step staircase across the 4x2 grid: (0,0)-(1,0) on top, (1,1)-(2,1) on the bottom, the two rows touching only
// at the single corner (1,0)/(2,1). This is what a continuous diagonal sight edge, quantised to cells, looks like:
// it must read as one soft frontier, not a lattice of squares each blurred and clipped on its own.

test('squares never seen, owned creatures and creatures the viewer cannot see are never recorded', () => {
  const storage = new Map();
  const s = session({storage, owned: ['mine'], unseen: ['ghost-foe']});
  look(s, {seen: seenOnly([at(0, 0)]), actors: [
    goblin('mine', 0, 0, 0), goblin('ghost-foe', 0, 0), goblin('dragon', 3, 1)]});
  const saved = JSON.stringify([...storage.values()]);
  assert.ok(JSON.parse([...storage.values()][0] || '{}').cells?.['0'], 'the seen square is saved in memory');
  assert.equal(saved.includes('dragon'), false, 'a creature on a never-seen square is not recorded');
  assert.equal(saved.includes('"mine"'), false, 'the viewer\'s own creature is not a remembered enemy');
  assert.equal(saved.includes('ghost-foe'), false, 'a creature the viewer cannot see is not recorded');
});

test('hovering a remembered square says so and gives no live terrain, while a square in view explains its terrain', () => {
  // The card waits for the pointer to rest; run that timer on the spot so the card is there to read.
  const realSetTimeout = globalThis.setTimeout;
  globalThis.setTimeout = callback => { callback(); return 0; };
  const words = node => [node.textContent, ...node.children.map(words)].filter(Boolean).join(' ');
  // A fresh board per hover, so the card from one hover cannot be read for another.
  const hoverOn = (x, y) => {
    for (const old of document.body.querySelectorAll('.tt-zone-tip')) old.remove();
    const s = session({storage: new Map(), objects: []});
    look(s, {ruleTerrain: [coverRow], seen: seenOnly([at(2, 1)])});
    look(s, {ruleTerrain: [coverRow], seen: seenOnly([at(0, 0)])});
    s.board.viewport.dispatch('pointermove', {clientX: x * 64 + 32, clientY: y * 64 + 32, buttons: 0});
    const card = document.body.querySelectorAll('.tt-zone-tip')[0];
    return card ? words(card) : '';
  };
  try {
    const ghostText = hoverOn(2, 1);
    assert.match(ghostText, /You remember this area as it looked when you last saw it\./, 'the remembered square says it is remembered');
    assert.doesNotMatch(ghostText, /Simple cover/, 'the live cover on an unseen square is not explained');
    const seenText = hoverOn(0, 0);
    assert.doesNotMatch(seenText, /You remember/, 'a square in view is not called remembered');
  } finally {
    globalThis.setTimeout = realSetTimeout;
  }
});

// Magical Darkness (owner 2026-10-13): a darkness area the viewer cannot see into stays drawn with its look over the dimmed
// map. Its colour comes from whose area it is, which the viewer does not need to see the darkness, so it must not make the
// square look changed.
