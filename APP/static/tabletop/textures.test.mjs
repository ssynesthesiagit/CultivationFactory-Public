// MAPART2 (owner QA, 4a5521da visual pass): marble's stark two-tone checkerboard (ruined-spirit-shrine) read as a
// baked-in rule overlay rather than ground texture. The painter is shared by whichever builtin map picks the style,
// so these tests exercise the shared code directly, not one map's data.
// MAPPARTIAL1 (owner 2026-11-13): backgrounds paint no terrain-like features (graveyard headstones and mounds, marsh
// ponds); a map that wants one draws it as a feature with its own rule.
import test from 'node:test';
import assert from 'node:assert/strict';
import {painter} from './textures.js';

test('marble: the two alternating slab tones sit close in lightness, not a stark checkerboard', () => {
  const paint = painter('marble', 11, 12, 12);
  // Sample the quiet centre of a dark tile and a light tile (away from the gilt joint and any vein).
  const dark = paint(1.0, 1.0), light = paint(3.0, 1.0);
  const lum = ([r, g, b]) => (r + g + b) / 3;
  const gap = Math.abs(lum(dark) - lum(light));
  assert.ok(gap < 80, `slab tones differ by ${gap.toFixed(1)}, too stark to read as stone (was ~112)`);
});

test('marble: the joint between slabs blends, not a hard one-pixel line', () => {
  const paint = painter('marble', 11, 12, 12);
  // Walk across a slab seam at x=2 (tx boundary): the colour should change gradually, not jump.
  const samples = [1.90, 1.95, 1.98, 2.00, 2.02, 2.05, 2.10].map(x => paint(x, 1.0));
  const steps = samples.slice(1).map((c, i) => Math.hypot(c[0] - samples[i][0], c[1] - samples[i][1], c[2] - samples[i][2]));
  assert.ok(Math.max(...steps) < 90, `a single sample step changed by ${Math.max(...steps).toFixed(1)}, a hard edge`);
});

test('graveyard and marsh: low-contrast ground only, no headstones, mounds, ponds or reeds', () => {
  const placed = [];
  const context = new Proxy({}, {get: (_, key) => key === 'translate' ? (x, y) => placed.push([x, y]) : () => {}, set: () => true});
  let rand = 0.5;
  painter('graveyard', 3704, 24, 16).decorate(context, 20, () => (rand = (rand * 9301 + 49297) % 233280 / 233280));
  assert.deepEqual(placed, [], 'no headstone is placed');
  assert.equal(painter('marsh', 6101, 24, 16).decorate, undefined, 'the marsh draws no reeds');
  const lum = ([r, g, b]) => (r + g + b) / 3;
  const marsh = painter('marsh', 6101, 24, 16), samples = [];
  for (let y = 0.25; y < 16; y += 0.5) for (let x = 0.25; x < 24; x += 0.5) samples.push(lum(marsh(x, y)));
  assert.ok(Math.min(...samples) > 45, `no dark pond water (darkest ${Math.min(...samples).toFixed(1)})`);
});
