// node --test APP/static/tabletop/vision.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {perceivedCells, perceivedObjects, perceivedCreatures, tokenHiddenByFog, tokenSensePresentation} from './vision.js?v=rel6-2';
import {tableObjectTokens} from './object-presentation.js?v=rel6-2';
import {createViewerStore, resolveViewerIdentity} from './viewer-identity.js';
import {heightFeet, flightText} from './flight-ui.js';
import {combineLightPayloads} from './light_layer.js';

test('fog combines only the selected viewers server perception', () => {
  const owner = {entity_id: 'owner'}, foe = {entity_id: 'foe'};
  const perception = {
    owner: {cells: [[1, 2], [99, 99]], creatures: ['owner', 'foe']},
    foe: {cells: [[3, 4]], creatures: ['foe']},
  };
  assert.deepEqual([...perceivedCells(5, 5, [foe], perception)], [
    0, 0, 0, 0, 0,
    0, 0, 0, 0, 0,
    0, 0, 0, 0, 0,
    0, 0, 0, 0, 0,
    0, 0, 0, 1, 0,
  ]);
  assert.deepEqual([...perceivedCreatures([foe], perception)], ['foe']);
  assert.deepEqual([...perceivedCreatures([owner], perception)], ['owner', 'foe']);
});

test('rendering keeps perceived fallen tokens and hides unseen targets', () => {
  const viewer = {entity_id: 'viewer'};
  const down = {entity_id: 'down', active: false, life_state: 'DYING'};
  const defeated = {entity_id: 'defeated', active: false};
  const perception = {viewer: {cells: [[2, 2]], creatures: ['down', 'defeated']}};
  assert.equal(tokenHiddenByFog(down, [viewer], perception), false);
  assert.equal(tokenHiddenByFog(defeated, [viewer], perception), false);
  assert.equal(tokenHiddenByFog({entity_id: 'unseen'}, [viewer], perception), true);
  assert.equal(tokenHiddenByFog(down, [viewer], {}, false), false);
});

test('inside-outward and suppressed cells render the server decision', () => {
  const viewer = {entity_id: 'inside'};
  const perception = {inside: {cells: [[0, 0], [4, 0]], creatures: ['outward']}};
  assert.deepEqual([...perceivedCells(5, 1, [viewer], perception)], [1, 0, 0, 0, 1]);
  assert.equal(tokenHiddenByFog({entity_id: 'outward'}, [viewer], perception), false);
});

test('actual renderTokens sends visible fallen tokens and fogged items to the board', () => {
  const source = readFileSync(new URL('./tabletop.js?v=rel6-2', import.meta.url), 'utf8');
  const start = source.indexOf('function renderTokens(');
  const render = source.slice(start, source.indexOf('\n}', start) + 2);
  const imageStart = source.indexOf('function tokenImage(');
  assert.notEqual(imageStart, -1);
  const tokenImage = source.slice(imageStart, source.indexOf('\n}', imageStart) + 2);
  const rows = [
    {entity_id: 'viewer', active: true},
    {entity_id: 'fallen', active: false, life_state: 'DYING'},
    {entity_id: 'unseen', active: false},
  ].map(row => ({...row, primary_combatant: true, controller: 'MANUAL', team_index: 0,
    display_name: row.entity_id, position: {x: 1, y: 0},
    hit_points: {current: row.active ? 10 : 0, maximum: 10}, conditions: []}));
  const viewers = [rows[0]], perception = {viewer: {cells: [[1, 0]], creatures: ['fallen'],
    sensed_creatures: {fallen: ['spiritual_sense'], unseen: ['spiritual_sense']}}};
  const seen = perceivedCells(3, 1, viewers, perception);
  const app = {matchId: 'vision-test', selected: new Set(), targeting: null, explored: seen,
    state: {tokens: {}, fog_perception: perception, presentation: {battlefield: {blocked_cells: []}}, items: [{id: 'item', x: 2, y: 0, name: 'Spear'}],
      objects: [{id: 'object', x: 2, y: 0, name: 'Door', hp: 10, max_hp: 10}]}};
  const viewerStore = createViewerStore({viewId: 'fallen-tokens-test'});
  viewerStore.bindPlayer(app.matchId, ['viewer']);
  const currentViewer = () => resolveViewerIdentity(viewerStore.read(app.matchId), rows, {seats: {}});
  let tokens, fogArgs;
  const board = {map: {width: 3}, setTokens: rows => {tokens = rows;}, setFog: (...args) => {fogArgs = args;}, setRoofView() {}, setRemembered() {}, setLight() {}};
  const bindings = {app, board, presentation: () => ({}), tokenLabels: () => new Map(),
    visibility: () => seen, fogGeometry: () => ({polygons: [{points: [[0, 0], [1, 0], [0, 1]]}], blockers: []}),
    actors: () => rows, tokenGeometry: () => ({width: 1, height: 1}),
    unseenByViewers: actor => tokenHiddenByFog(actor, viewers, perception),
    tokenSensePresentation, combineLightPayloads, fogAudience: () => viewers,
    heightFeet, flightText, TEAM_HEX: ['white'], teamIndex: () => 0, isManualActor: () => true,
    currentViewer, isOwnedActor: actor => currentViewer().isOwned(actor), isGMView: () => false,
    roofAudience: () => viewers, reconcileViewerIdentity: () => false, resumeViewerDialogs() {},
    fogAudience: () => viewers, perceivedObjects, rememberFog: () => null,
    document: {body: {classList: {toggle() {}}}},
    shownCondition: () => true, conditionText: () => '', conditionTone: () => '', OBJECT_FACE: {}, tableObjectTokens};
  new Function(...Object.keys(bindings), tokenImage + '\n' + render + '\nrenderTokens();')(...Object.values(bindings));
  assert.equal(tokens.find(row => row.id === 'fallen').hidden, false);
  assert.equal(tokens.find(row => row.id === 'fallen').down, true);
  assert.equal(tokens.find(row => row.id === 'fallen').badge, 'Dying');
  assert.equal(tokens.find(row => row.id === 'fallen').sensed, true);
  assert.match(tokens.find(row => row.id === 'fallen').senseText, /can't see.*Spiritual Sense/);
  assert.equal(tokens.find(row => row.id === 'unseen').hidden, true);
  assert.equal(tokens.find(row => row.id === 'unseen').sensed, false);
  assert.equal(tokens.find(row => row.id === 'item').hidden, true);
  assert.equal(tokens.find(row => row.id === 'object').hidden, true);
  assert.equal(tokens.find(row => row.id === 'viewer').yours, true);
  assert.equal(tokens.find(row => row.id === 'fallen').yours, false, 'a perceived fallen fighter is not thereby owned');
  assert.equal(fogArgs[2].polygons.length, 1, 'the visual fog receives its polygon geometry');
});
