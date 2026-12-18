// Deterministic module/DOM checks; no browser is launched.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {installDOM} from '../../tests/objects_dom_stub.mjs';
import {createBoard} from './board.js';
import {tokenSensePresentation, tokenHiddenByFog} from './vision.js';

const viewer = {entity_id: 'owner'}, ally = {entity_id: 'ally'}, target = {entity_id: 'target'};
const projection = {
  owner: {creatures: ['target'], sensed_creatures: {target: ['spiritual_sense']}},
  ally: {creatures: ['target'], sensed_creatures: {}},
};

test('Allies sight wins over sensing regardless of viewer order; unselected sight does not count', () => {
  assert.deepEqual(tokenSensePresentation(target, [viewer], projection), {
    sensed: true, senseText: "You can't see this creature; you sense it with Spiritual Sense.",
  });
  for (const viewers of [[viewer, ally], [ally, viewer]]) {
    assert.deepEqual(tokenSensePresentation(target, viewers, projection), {sensed: false, senseText: ''});
  }
  assert.equal(tokenSensePresentation(target, [viewer], projection, false).sensed, false);
  assert.equal(tokenSensePresentation(viewer, [viewer], projection).sensed, false);
  const stale = {owner: {creatures: [], sensed_creatures: {target: ['spiritual_sense']}}};
  assert.equal(tokenHiddenByFog(target, [viewer], stale), true);
  assert.equal(tokenSensePresentation(target, [viewer], stale).senseText, '');
});

test('pinpointing and allied location use plain words without inventing hearing', () => {
  for (const [reason, words] of [['tremorsense', 'vibrations'], ['blindsight', 'Blindsight'],
    ['spiritual_truesight', 'spiritual location'], ['pinpointed', 'effect tells'],
    ['allied_location', "ally's location"], ['known_location', 'know its location']]) {
    const row = {owner: {creatures: ['target'], sensed_creatures: {target: [reason]}}};
    const look = tokenSensePresentation(target, [viewer], row);
    assert.equal(look.sensed, true);
    assert.ok(look.senseText.includes(words));
    assert.ok(!look.senseText.includes('hear'));
  }
});

test('a normally seen creature has no cannot-see explanation', () => {
  const seen = {owner: {creatures: ['target'], sensed_creatures: {}}};
  assert.deepEqual(tokenSensePresentation(target, [viewer], seen), {sensed: false, senseText: ''});
  assert.ok(!tokenSensePresentation(target, [viewer], seen).senseText.includes("can't see"));
});

test('an unblinded viewer who detects an invisible creature gets the sensed look and Spiritual Sense explanation', async () => {
  const serverProjection = {
    owner: {creatures: ['target'], sensed_creatures: {target: ['spiritual_sense']}},
  };
  const look = tokenSensePresentation(target, [viewer], serverProjection);
  assert.deepEqual(look, {
    sensed: true, senseText: "You can't see this creature; you sense it with Spiritual Sense.",
  });
});

test('real board adds a subtle sensed look and hover line, then clears both when seen', async () => {
  installDOM('<body></body>');
  const host = document.createElement('div');
  document.body.appendChild(host);
  const board = createBoard(host);
  const token = {id: 'target', x: 1, y: 1, name: 'Enemy', hp: 10, maxHp: 10,
    conditions: [], ...tokenSensePresentation(target, [viewer], projection)};
  board.setTokens([token]);
  const node = board.tokenNode('target');
  assert.equal(node.classList.contains('is-sensed'), true);
  await node.dispatch('focus');  // focus opens the card at once (pointer hover waits 500 ms)
  assert.match(document.querySelector('.tt-token-card').innerHTML, /can't see this creature; you sense it with Spiritual Sense/);
  const css = readFileSync(new URL('./tabletop.css', import.meta.url), 'utf8');
  assert.match(css, /\.tt-token\.is-sensed \.tt-token-ring\s*\{[^}]*border-style: dashed/);
  assert.match(css, /\.tt-token\.is-sensed \.tt-token-face\s*\{[^}]*opacity: \.5/);
  board.setTokens([{...token, ...tokenSensePresentation(target, [viewer, ally], projection)}]);
  assert.equal(node.classList.contains('is-sensed'), false);
  await node.dispatch('focus');  // focus opens the card at once (pointer hover waits 500 ms)
  assert.ok(!document.querySelector('.tt-token-card').innerHTML.includes("can't see"));
});
