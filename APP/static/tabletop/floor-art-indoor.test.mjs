// node APP/static/tabletop/floor-art-indoor.test.mjs
//
// SON202 (owner 2026-10-08): every indoor floor/tile and grass/forest variant paints a finite, deterministic
// colour across many tiled squares, and the module is wired into textures.js (STYLES, painter()) without a
// key colliding with any floor that was already there.
import test from 'node:test';
import assert from 'node:assert/strict';
import {ALL_STYLES, painter} from './floor-art-indoor.js';
import {STYLES, edgeTreatment} from './textures.js';

test('textures.js STYLES and painter() both see every new key, through the real hook', () => {
  for (const [key, label] of Object.entries(ALL_STYLES)) {
    assert.equal(STYLES[key], label, `${key} is missing from textures.js STYLES`);
    assert.equal(typeof painter(key, 7, 10, 8), 'function', `${key} has no painter through textures.js's hook`);
  }
});

test('every new floor style paints a finite colour across many tiled squares, deterministically', () => {
  for (const style of Object.keys(ALL_STYLES)) {
    const paint = painter(style, 4242, 16, 16);
    const paintAgain = painter(style, 4242, 16, 16);
    assert.equal(typeof paint, 'function', `${style} has no painter`);
    for (let y = 0; y < 16; y += 0.73) {
      for (let x = 0; x < 16; x += 0.73) {
        const [r, g, b] = paint(x, y);
        assert.ok([r, g, b].every(Number.isFinite), `${style} painted a non-finite colour at ${x},${y}`);
        assert.deepEqual(paintAgain(x, y), [r, g, b], `${style} is not deterministic at ${x},${y}`);
      }
    }
  }
});

// A minimal 2D context: every drawing call is inert (never asserted on), but a gradient object is real enough
// for a decorate pass to call addColorStop on it without throwing.
function fakeContext() {
  const noop = () => {};
  return new Proxy({createRadialGradient: () => ({addColorStop: noop}), createLinearGradient: () => ({addColorStop: noop})},
    {get: (target, key) => target[key] ?? noop});
}

test('every decorate pass runs to completion without throwing', () => {
  for (const style of Object.keys(ALL_STYLES)) {
    const paint = painter(style, 99, 10, 8);
    if (!paint.decorate) continue;
    let state = 0.137;
    const rand = () => { state = (state + 0.0917) % 1; return state; };
    assert.doesNotThrow(() => paint.decorate(fakeContext(), 24, rand), style);
  }
});

// The edge rule board.js's per-cell compositing reads to decide crisp+bordered vs blended.
test('edgeTreatment: same style is never a seam', () => {
  for (const style of Object.keys(STYLES)) assert.equal(edgeTreatment(style, style), null, style);
});

test('edgeTreatment: two different natural styles blend, with no border', () => {
  const result = edgeTreatment('grass_meadow', 'forest_moss');
  assert.equal(result.crisp, false);
  assert.equal(result.borderColor, null);
});

test('edgeTreatment: an artificial style meeting a natural one is crisp, bordered in the artificial side\'s colour', () => {
  const forward = edgeTreatment('wood_palace', 'grass_meadow');
  assert.equal(forward.crisp, true);
  assert.deepEqual(forward.borderColor, [36, 26, 18]);
  const backward = edgeTreatment('grass_meadow', 'wood_palace');
  assert.equal(backward.crisp, true);
  assert.deepEqual(backward.borderColor, [36, 26, 18]);
});

test('edgeTreatment: two different artificial styles are crisp too, bordered in the first side\'s colour', () => {
  const result = edgeTreatment('wood_palace', 'clay_tile');
  assert.equal(result.crisp, true);
  assert.deepEqual(result.borderColor, [36, 26, 18]);
});
