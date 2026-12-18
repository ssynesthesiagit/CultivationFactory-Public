import test from 'node:test';
import assert from 'node:assert/strict';
import {startHeightLevel} from './flight-ui.js';

test('height picker starts at the creature\'s current height (owner 2026-10-12)', () => {
  assert.equal(startHeightLevel({altitude_ft: 20, position: {x: 1, y: 2}}), 4, 'table rows carry altitude_ft without z');
  assert.equal(startHeightLevel({position: {x: 0, y: 0, z: 3}}), 3);
  assert.equal(startHeightLevel({position: {x: 0, y: 0}}), 0);
  assert.equal(startHeightLevel(undefined), 0);
});
