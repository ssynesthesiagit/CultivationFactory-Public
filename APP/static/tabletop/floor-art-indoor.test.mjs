// node APP/static/tabletop/floor-art-indoor.test.mjs
//
// SON202 (owner 2026-10-08): every indoor floor/tile and grass/forest variant paints a finite, deterministic
// colour across many tiled squares, and the module is wired into textures.js (STYLES, painter()) without a
// key colliding with any floor that was already there.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {ALL_STYLES, GROUPS, INDOOR_STYLES, GRASS_STYLES, FOREST_STYLES, STYLE_KIND, painter} from './floor-art-indoor.js';
import {STYLES, STYLE_KIND as MERGED_STYLE_KIND, edgeTreatment} from './textures.js';

const texturesSource = readFileSync(fileURLToPath(new URL('./textures.js', import.meta.url)), 'utf8');

test('the owner asked for at least 14 indoor floors, and 4-6 each of grass and forest', () => {
  assert.ok(Object.keys(INDOOR_STYLES).length >= 14, `only ${Object.keys(INDOOR_STYLES).length} indoor floors`);
  assert.ok(Object.keys(GRASS_STYLES).length >= 4 && Object.keys(GRASS_STYLES).length <= 6);
  assert.ok(Object.keys(FOREST_STYLES).length >= 4 && Object.keys(FOREST_STYLES).length <= 6);
});

test('GROUPS cover exactly ALL_STYLES, under the owner\'s plain group names', () => {
  assert.deepEqual(GROUPS.map(group => group.label), ['Indoor', 'Grass', 'Forest floor']);
  assert.deepEqual(Object.assign({}, ...GROUPS.map(group => group.styles)), ALL_STYLES);
});

test('no new style key collides with a floor textures.js already had', () => {
  const literalKeys = [...texturesSource.matchAll(/^  (\w+): "[^"]+",/gm)].map(match => match[1]);
  const combined = [...literalKeys, ...Object.keys(ALL_STYLES)];
  assert.equal(new Set(combined).size, combined.length, 'a style key is defined twice');
});

test('textures.js STYLES and painter() both see every new key, through the real hook', () => {
  for (const [key, label] of Object.entries(ALL_STYLES)) {
    assert.equal(STYLES[key], label, `${key} is missing from textures.js STYLES`);
    assert.equal(typeof painter(key, 7, 10, 8), 'function', `${key} has no painter through textures.js's hook`);
  }
});

test('painter() returns null for a style it does not know', () => {
  assert.equal(painter('not-a-real-style', 1, 8, 8), null);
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

// Every indoor floor is artificial (built/laid surfaces), every grass and forest
// floor is natural (ground cover), classified as data, not special cases.
test('every indoor style is artificial; every grass and forest style is natural', () => {
  for (const key of Object.keys(INDOOR_STYLES)) assert.equal(STYLE_KIND[key], 'artificial', key);
  for (const key of Object.keys(GRASS_STYLES)) assert.equal(STYLE_KIND[key], 'natural', key);
  for (const key of Object.keys(FOREST_STYLES)) assert.equal(STYLE_KIND[key], 'natural', key);
});

test('textures.js merges this module\'s STYLE_KIND the same way it merges STYLES', () => {
  for (const key of Object.keys(ALL_STYLES)) assert.equal(MERGED_STYLE_KIND[key], STYLE_KIND[key], key);
});

// The edge rule board.js's per-cell compositing reads to decide crisp+bordered vs blended (board.js itself
// needs a DOM canvas, so this is exercised through the real board in floor-art-indoor.browser.test.mjs's
// 'junctions' contact sheet instead; this is the rule it's built on, checked directly).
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

test('edgeTreatment: an unclassified legacy style defaults to natural (blends, never breaks old maps)', () => {
  const result = edgeTreatment('not-a-real-style', 'grass_meadow');
  assert.equal(result.crisp, false);
});

// SON202r2 review: the previous pass was diagonal basket weave (a pinwheel of two PARALLEL bricks per square
// block, just evaluated in a rotated frame) rather than true herringbone. Rotation alone can't turn one into the
// other -- it never changes which bricks are adjacent to which -- so this checks adjacency geometry, not just
// that *something* renders at 45 degrees. Both the old basket-weave formula (reconstructed here from the commit
// this round replaces) and the new herringbone formula place their flat, exact mortar colour [58,50,42] at
// different (x,y) locations; this finds every point where the two formulas disagree about mortar-vs-brick and
// asserts the real, shipped painter() always sides with herringbone. Confirmed this actually discriminates: run
// against the pre-fix basket-weave code, every one of these points flips to match basket weave instead (verified
// with a throwaway script before porting this in, alongside a rendered PNG that visually shows true interlocking
// herringbone chevrons, not basket weave).
test('herringbone_brick is true staggered herringbone, not diagonal basket weave', () => {
  const w = 0.4, L = w * 2, root2 = Math.SQRT2;
  function herringboneIsMortar(a, b) {
    const i = Math.floor(a / w), j = Math.floor(b / w);
    const s = (((i + j) % 4) + 4) % 4;
    let bi, bj, horizontal;
    if (s === 0) { bi = i; bj = j; horizontal = true; }
    else if (s === 1) { bi = i - 1; bj = j; horizontal = true; }
    else if (s === 2) { bi = i; bj = j; horizontal = false; }
    else { bi = i; bj = j - 1; horizontal = false; }
    const u = horizontal ? (a - bi * w) / (2 * w) : (b - bj * w) / (2 * w);
    const v = horizontal ? (b - bj * w) / w : (a - bi * w) / w;
    return u < 0.04 || u > 0.96 || v < 0.06 || v > 0.94;
  }
  function basketWeaveIsMortar(a, b) {
    const blockA = Math.floor(a / L), blockB = Math.floor(b / L);
    const pinwheel = (((blockA + blockB) % 2) + 2) % 2;
    const la = a - blockA * L, lb = b - blockB * L;
    let u, v;
    if (pinwheel === 0) { const row = lb < w ? 0 : 1; u = la / L; v = (lb - row * w) / w; }
    else { const col = la < w ? 0 : 1; u = lb / L; v = (la - col * w) / w; }
    return u < 0.04 || u > 0.96 || v < 0.06 || v > 0.94;
  }
  const paint = painter('herringbone_brick', 11, 20, 20);
  const isMortarColor = ([r, g, b]) => Math.abs(r - 58) < 1 && Math.abs(g - 50) < 1 && Math.abs(b - 42) < 1;
  let checked = 0, wrong = 0;
  const N = 300, R = 4;
  for (let iy = 0; iy < N; iy += 1) {
    for (let ix = 0; ix < N; ix += 1) {
      const x = -R + (2 * R * ix) / N, y = -R + (2 * R * iy) / N;
      const a = (x + y) / root2, b = (x - y) / root2;
      const hb = herringboneIsMortar(a, b), bw = basketWeaveIsMortar(a, b);
      if (hb === bw) continue; // not a diagnostic point -- both patterns agree here
      checked += 1;
      if (isMortarColor(paint(x, y)) !== hb) wrong += 1;
    }
  }
  assert.ok(checked > 1000, `only ${checked} diagnostic (herringbone vs basket-weave disagreement) points found`);
  assert.equal(wrong, 0, `${wrong}/${checked} diagnostic points matched basket weave's mortar placement instead of herringbone's`);
});
