// SOL196 review fix 3: the editor's Turn control turns ruled pieces too. The rotation is stored on the piece's terrain
// row, kept by the map normalizer (tests/test_sol196_map_art.py) and drawn turned at the table.
import test from 'node:test';
import assert from 'node:assert/strict';
import {placeDecor} from './decor-place.js';
import {terrainCellMarkup} from './terrain-art.js';

const blank = () => ({width_squares: 8, height_squares: 8, terrain: [], decor: []});

test('a turned ruled piece is stored with its rotation, in its own row', () => {
  const doc = blank();
  placeDecor(doc, [2, 3], 'wooden_fence', 90, 5);
  placeDecor(doc, [4, 3], 'wooden_fence', 0, 6);
  placeDecor(doc, [5, 3], 'wooden_fence', 90, 7);
  assert.deepEqual(doc.terrain, [
    {type: 'SIMPLE_COVER', look: 'wooden_fence', rotation: 90, cells: [[2, 3], [5, 3]]},
    {type: 'SIMPLE_COVER', look: 'wooden_fence', cells: [[4, 3]]},
  ]);
  assert.equal(placeDecor(doc, [2, 3], 'wooden_fence', 0, 8), 'removed');
  assert.deepEqual(doc.terrain[0].cells, [[5, 3]]);
});

test('a look-only piece keeps its rotation and seed in the decor list', () => {
  const doc = blank();
  placeDecor(doc, [1, 1], 'fern', 270, 9);
  assert.deepEqual(doc.decor, [{kind: 'fern', x: 1, y: 1, seed: 9, rotation: 270}]);
});

test('a ruled square is drawn turned at the table', () => {
  const turned = terrainCellMarkup('SIMPLE_COVER', 'wooden_fence', false, 7, 90);
  assert.match(turned, /rotate\(90 32 32\)/);
  assert.doesNotMatch(terrainCellMarkup('SIMPLE_COVER', 'wooden_fence', false, 7), /rotate\(\d+ 32 32\)/);
  assert.doesNotMatch(terrainCellMarkup('SIMPLE_COVER', 'wooden_fence', true, 7, 90), /rotate/, 'the rules overlay square never turns');
});
