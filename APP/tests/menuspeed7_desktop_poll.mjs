// Exercise production desktop inspection callbacks, observed-state polling and
// ranked controls against native service responses. No browser or network runs.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {setImmediate as nextTurn} from 'node:timers/promises';
import {installDOM} from './objects_dom_stub.mjs';
import {functionSource, constSource} from './viewer_identity_harness.mjs';
import {tabletopBindings} from './tabletop_bindings.mjs';
import * as assisted from '../static/tabletop/assisted-menu.js';
import {renderBindings} from './render_bindings.mjs';

const {state, source, expansion, quote} = JSON.parse(readFileSync(0, 'utf8'));
const kind = process.argv[2];
assert.ok(['source', 'move'].includes(kind));
const clone = x => structuredClone(x);
const text = n => [n.textContent, ...(n.children || []).map(text)].join(' ');
const constants = ['presentation', 'offMap', 'actors', 'actorById', 'teamIndex', 'isManualActor', 'automaticSlot'];
const functions = ['render', 'renderObservedState', 'renderActionBar', 'appendActionBarRankedChoice',
  'mapFromState', 'groveCells', 'useGroup', 'movementLeft', 'moveHeight', 'selectedMoves', 'draftOptionRows',
  'costTag', 'refuseCoveredView', 'openSeatLog', 'toggleAIPlayback', 'openFightSummary', 'openLobby'];
const controllerSource = [
  'let menuLoadingTimer = null, menuLoadingActor = null;',
  ...constants.map(name => constSource(name)), ...functions.map(name => functionSource(name)),
  'return {render, renderObservedState};',
].join('\n');

const changes = {
  unchanged() {},
  reordered(s) {s.menu.movement_grid.reverse(); s.menu.actions.reverse();},
  match(s) {s.presentation.match_id += '-other';},
  decision(s) {s.menu.decision_id += '-other';},
  version(s) {s.menu.state_version++;},
  actor(s) {
    s.menu.actor_id = s.presentation.actors.find(actor => actor.entity_id !== s.menu.actor_id && actor.active !== false).entity_id;
  },
  control(s) {s.menu.control_mode = 'MANUAL';},
  turnMode(s) {s.menu.turn_mode = 'Manual';},
  automatic(s) {s.menu.manual = false;},
  pending(s) {s.pending_action = {method: 'act'};},
  terminal(s) {s.presentation.terminal = true;},
  busy(s, app) {app.busy = true;},
  covered(s, app) {app.covered = true;},
  modelSeat(s, app) {app.seatStatus = {seats: {[s.menu.actor_id]: {control: 'MODEL'}}};},
  missing(s) {
    if (kind === 'source') s.menu.actions = s.menu.actions.filter(g => g.source_definition_id !== source);
    else s.menu.movement_grid.shift();
  },
  mode(s) {if (kind === 'move') s.menu.movement_grid[0][4] += '-other';
    else s.menu.actions = s.menu.actions.filter(g => g.source_definition_id !== source);},
};

for (const [name, change] of Object.entries(changes)) {
  const initial = clone(state);
  const sourceGroup = initial.menu.actions.find(g => g.source_definition_id === source);
  assert.ok(sourceGroup?.lazy);
  // Guarantee that the requested source is visible independently of ranking.
  initial.menu.ranked_slots = {Action: [assisted.sourceRankId(sourceGroup)], Movement: ['movement:compact']};
  const app = {matchId: initial.presentation.match_id, busy: false, selected: new Set(), lastSequence: 0};
  const doc = installDOM('<body><span id="ttMatchName"></span><span id="ttRound"></span><section id="ttActionBar"></section></body>');
  const bar = doc.getElementById('ttActionBar');
  const rankedButtons = () => bar.querySelector('.tt-ab-groups').querySelectorAll('button');
  let release;
  const calls = [], commits = [];
  const reply = clone(kind === 'source' ? expansion : quote);
  if (kind === 'move') {
    // Disclosure and allowlisting controls; never display arbitrary quote metadata.
    reply.candidate.metadata.hazard_exposure = true;
    reply.candidate.metadata.expected_opportunity_attacks = [{display_name: 'Hidden spy'}];
  }
  const env = {...tabletopBindings, ...renderBindings, app, document: doc, $: selector => doc.querySelector(selector),
    board: {setMap(map) {this.map = map;}, setRoofView() {}},
    currentViewer: () => ({ready: !app.covered}), isGMView: () => false,
    sheetFor: () => null, toast() {},
    api: async (path, options) => {
      calls.push({path, options});
      return new Promise(resolve => {release = resolve;});
    },
    actOnce: id => commits.push({id}), moveTo: move => commits.push({move})};
  const controller = new Function(...Object.keys(env), controllerSource)(...Object.values(env));
  controller.render(clone(initial));
  await nextTurn(); // renderActionBar awaits the sheet before installing its controls.
  const before = app.menu;
  const oldRow = kind === 'source' ? before.actions.find(g => g.source_definition_id === source) : before.moves[0];
  const button = rankedButtons().find(b => text(b).includes(kind === 'source' ? sourceGroup.label :
    `to (${oldRow.destination.x}, ${oldRow.destination.y})`));
  assert.ok(button, `${kind}: initial inspection control`);
  const checking = button.click();
  assert.equal(calls.length, 1);
  assert.equal(commits.length, 0);
  controller.renderObservedState(clone(initial));
  assert.equal(app.menu, before, 'An identical poll keeps the current controls');
  // Advance the public journal cursor without changing the menu decision. This poll
  // must install fresh rows while the inspection request is still unresolved.
  const next = clone(initial);
  next.last_sequence++;
  change(next, app);
  controller.renderObservedState(next);
  await nextTurn();
  assert.notEqual(app.menu, before, 'A changed snapshot must exercise menu replacement');
  const currentMenu = app.menu;
  const fresh = kind === 'source' ? currentMenu?.actions.find(g => g.source_definition_id === source) :
    currentMenu?.moves.find(m => assisted.moveKey(m) === assisted.moveKey(oldRow));
  const freshId = fresh?.candidate_id, freshCost = fresh?.cost_ft;
  release(reply); await checking;
  assert.equal(commits.length, 0, 'An inspection never commits');
  const valid = ['unchanged', 'reordered'].includes(name);
  if (!valid) {
    assert.ok(!fresh?.expanded_from_lazy && !fresh?.route_checked, `${kind} ${name}: reject late response`);
    continue;
  }
  assert.ok(fresh && fresh !== oldRow);
  // Reordering may put the inspected route outside the first five. It must
  // remain explicitly confirmable through the normal More control.
  for (const more of rankedButtons().filter(b => text(b).startsWith('More…'))) await more.click();
  let confirm;
  if (kind === 'source') {
    assert.equal(fresh.lazy, false, `${name}: response must expand the CURRENT source`);
    const native = expansion.actions.find(g => g.source_definition_id === source);
    assert.deepEqual(fresh.options, native.options, 'Every native option remains reachable');
    for (const option of native.options) assert.ok(rankedButtons().some(b =>
      text(b).includes(sourceGroup.label) && text(b).includes(option.label)), 'More exposes every inspected option');
    confirm = rankedButtons().find(b => text(b).includes(sourceGroup.label) && text(b).includes(native.options[0].label));
    assert.ok(confirm, 'The CURRENT visible action bar must offer the inspected target');
    await confirm.click();
    assert.deepEqual(commits, [{id: native.options[0].candidate_id}]);
  } else {
    assert.ok(fresh.route_checked, `${name}: response must check the CURRENT route`);
    assert.equal(fresh.candidate_id, freshId, 'Retain the fresh local handle after reordering');
    assert.equal(fresh.cost_ft, freshCost, 'Retain the current effective movement cost');
    assert.deepEqual(fresh.path, quote.candidate.canonical_path);
    assert.equal(fresh.route_candidate_id, quote.candidate.candidate_id);
    assert.equal(new Set(currentMenu.moves.map(m => m.candidate_id)).size, currentMenu.moves.length);
    confirm = rankedButtons().find(b => text(b).startsWith(' Confirm') &&
      text(b).includes(`to (${fresh.destination.x}, ${fresh.destination.y})`));
    assert.ok(confirm, 'The CURRENT visible action bar must offer explicit route confirmation');
    assert.match(text(confirm), /Warning: this route crosses a known hazard/);
    assert.ok(!text(bar).includes('Hidden spy'));
    await confirm.click();
    assert.equal(commits.length, 1); assert.equal(commits[0].move, fresh);
  }
  assert.equal(calls.length, 1, 'No second inspection after a poll');
  console.log(`desktop ${kind}: ${name} in-flight poll -> current row -> explicit confirmation PASS`);
}
console.log(`desktop ${kind}: changed boundaries, missing rows, busy/covered/model seats reject late replies PASS`);
