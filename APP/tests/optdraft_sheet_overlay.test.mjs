import test from 'node:test';
import assert from 'node:assert/strict';
import {OptionDraft} from '../static/tabletop/option-composition.js';
import {liveActor} from '../static/tabletop/live-state.js';

// Sheet rows for two creatures. "plain" and "pure" are alternatives under one slot
// (same key), as the server issues them; the augments toggle independently.
const manifest = {
  pureC: {key: ['choice', 'darkness'], mode: 'select', source: 'pure', family: 'darkness'},
  plainC: {key: ['choice', 'darkness'], mode: 'select', source: 'plain', family: 'darkness'},
  eternalC: {key: ['augment', 'darkness', 'eternal'], mode: 'toggle', source: 'eternal', family: 'darkness'},
  greaterC: {key: ['augment', 'darkness', 'greater'], mode: 'toggle', source: 'greater', family: 'darkness'},
  clearC: {key: ['augment', 'darkness', null], mode: 'clear', source: 'clear', family: 'darkness'},
};
const shapes = {
  me: [{base: 'darkness', name: 'Darkness', options: [], modifiers: [],
    choices: [
      {label: 'Pure Darkness', button_id: 'act:pure', active: false, candidate_id: 'pureC'},
      {label: 'plain Darkness', button_id: 'act:plain', active: true, candidate_id: 'plainC'},
    ],
    augments: [
      {name: 'Eternal Darkness', button_id: 'act:eternal', on: false, candidate_id: 'eternalC'},
      {name: 'Greater Darkness', button_id: 'act:greater', on: true, candidate_id: 'greaterC'},
    ]}],
  other: [{base: 'darkness', name: 'Darkness', options: [], modifiers: [],
    choices: [
      {label: 'Pure Darkness', button_id: 'act:pure', active: false, candidate_id: 'pureC'},
      {label: 'plain Darkness', button_id: 'act:plain', active: true, candidate_id: 'plainC'},
    ], augments: []}],
};
const serverStates = {
  me: {'act:pure': {active: false}, 'act:plain': {active: true}, 'act:eternal': {active: false}, 'act:greater': {active: true}},
  other: {'act:pure': {active: false}, 'act:plain': {active: true}},
};
const menu = {actor_id: 'me', decision_id: 'decision:1', state_version: 4, manual: true, composition: manifest, actions: []};
const state = {menu, button_states: serverStates, shapes, presentation: {current_actor_id: 'me', actors: []}};
const statesOf = (id, draft) => liveActor({entity_id: id, hit_points: {current: 1, maximum: 1}}, {state, matchId: 'match', manual: true, draft}).button_states;
const active = states => Object.fromEntries(Object.entries(states).map(([id, row]) => [id, row.active]));

test('without a draft the sheet keeps the server saved states', () => {
  assert.equal(statesOf('me', null), serverStates.me);
});

test('a draft pick marks the chosen row Active, unmarks the default and toggles augments on the draft creature sheet', () => {
  const draft = new OptionDraft(menu, 'match');
  draft.choose('pureC');
  draft.choose('eternalC');
  draft.choose('greaterC'); // toggles the server-on augment off
  assert.deepEqual(active(statesOf('me', draft)),
    {'act:pure': true, 'act:plain': false, 'act:eternal': true, 'act:greater': false});
  // The server's copy is untouched; only what the views read is overlaid.
  assert.equal(serverStates.me['act:plain'].active, true);
  assert.equal(serverStates.me['act:greater'].active, true);
});
