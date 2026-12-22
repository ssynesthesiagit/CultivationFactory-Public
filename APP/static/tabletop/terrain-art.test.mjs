import test from 'node:test';
import assert from 'node:assert/strict';
import {terrainCellMarkup, terrainLook, terrainTooltip} from './terrain-art.js';
test('floor materials choose sensible default art for each rules terrain type', () => {
  assert.equal(terrainLook({type: 'DIFFICULT'}, 'mountain'), 'scree');
  assert.equal(terrainLook({type: 'DIFFICULT'}, 'bamboo'), 'roots');
  assert.equal(terrainLook({type: 'SIMPLE_COVER'}, 'shrine'), 'pillar_rubble');
  assert.equal(terrainLook({type: 'SIMPLE_COVER'}, 'pillar'), 'statue_plinth');
});

test('terrain hover explains movement, cover, and hazard rules in player language', () => {
  assert.match(terrainTooltip('DIFFICULT').line, /each foot of movement.*one extra foot/i);
  assert.match(terrainTooltip('SIMPLE_COVER').line, /creature protected.*\+2 AC/i);
  assert.match(terrainTooltip('QI_HAZARD').line, /trigger and save rules/i);
});

// MAPART1 (owner playtest 2026-10-13): a big block of one look (the fortress wall's rubble field) must
// not draw the exact same icon on every square -- board.js hands each square its own seed from a hash
// of its x,y, so a run of neighbouring cells should get visibly different markup.
test('a big field of one look never repeats the same drawing square to square', () => {
  // the same per-cell seed formula board.js uses, over a 10x10 run the size of a real rubble field
  const seedAt = (x, y) => 1 + Math.abs((x * 73856093) ^ (y * 19349663)) % 997;
  for (const look of ['rubble', 'scree', 'roots', 'boulder', 'stones', 'low_wall', 'bamboo_clump', 'mangrove_roots',
    'pillar_rubble', 'broken_tiles', 'statue_plinth', 'lantern', 'loose_gravel']) {
    const seeds = new Set(), drawings = new Set();
    for (let x = 0; x < 10; x += 1) for (let y = 0; y < 10; y += 1) {
      seeds.add(seedAt(x, y));
      drawings.add(terrainCellMarkup('DIFFICULT', look, false, seedAt(x, y)));
    }
    // Two squares that land on the same hashed seed may legitimately share a drawing; the bug was every
    // square sharing one, so what matters is that distinct seeds keep drawing distinct art.
    assert.equal(drawings.size, seeds.size, `${look}: two different seeds drew the same square`);
    assert.ok(seeds.size > 80, `${look}: the sample seed spread is too narrow to prove anything`);
  }
});

// MAPART1 round 2 (owner playtest 2026-10-13): round 1's fix still read as "the same rock-cluster icon
// centred in every square" -- distinct markup strings (the test above) can come from nothing more than
// the per-square nudge/wobble, which is invisible at normal zoom. This test proves the rocks themselves
// move: it counts actual rock bodies per square (two `stroke-linejoin="round"` paths per rock() call) and
// the position of the first rock's first vertex, and requires both to range widely across a real field.
test('rock-pile looks vary rock count and position across a field, not just a shared icon nudged slightly', () => {
  const seedAt = (x, y) => 1 + Math.abs((x * 73856093) ^ (y * 19349663)) % 997;
  for (const look of ['rubble', 'scree', 'boulder']) {
    const counts = new Set(), firstX = [], firstY = [];
    for (let x = 0; x < 10; x += 1) for (let y = 0; y < 10; y += 1) {
      const markup = terrainCellMarkup('DIFFICULT', look, false, seedAt(x, y));
      counts.add((markup.match(/stroke-linejoin="round"/g) || []).length / 2);
      const vertex = /<path d="M(-?[\d.]+) (-?[\d.]+)L/.exec(markup);
      if (vertex) { firstX.push(Number(vertex[1])); firstY.push(Number(vertex[2])); }
    }
    assert.ok(counts.size > 1, `${look}: rock count never varies across the field`);
    const spread = arr => Math.max(...arr) - Math.min(...arr);
    assert.ok(spread(firstX) > 20, `${look}: rock x-position barely moves across the field (spread ${spread(firstX)})`);
    assert.ok(spread(firstY) > 20, `${look}: rock y-position barely moves across the field (spread ${spread(firstY)})`);
  }
});

// MAPART1 round 3 (owner playtest 2026-10-13): round 2's fix gave the rockField-based looks (rubble,
// scree, boulder) real position/count/size variety, but the fixed hand-drawn pieces -- a toppled
// pillar, a dry-stone wall -- still drew the exact same silhouette every time (only their small internal
// rock facets changed), so two of them side by side read as "paired identical blocks". This proves the
// actual geometry moves, the same way the rock-pile test above proves it for the rockField looks.
test('small fixed-shape pieces (pillar, wall, tiles) vary their own geometry, not just a shared icon nudged', () => {
  const seedAt = (x, y) => 1 + Math.abs((x * 73856093) ^ (y * 19349663)) % 997;
  const innerArt = markup => /rotate\([^)]* 32 32\)">(.*)<\/g><\/g>$/s.exec(markup)?.[1];
  for (const look of ['pillar_rubble', 'broken_tiles', 'statue_plinth']) {
    const transforms = new Set();
    for (let x = 0; x < 10; x += 1) for (let y = 0; y < 10; y += 1) {
      const art = innerArt(terrainCellMarkup('SIMPLE_COVER', look, false, seedAt(x, y)));
      assert.ok(art, `${look}: could not isolate artwork from the generic per-square wrapper`);
      const variant = /<g transform="(translate\([^)]+\) rotate\([^)]+ 32 32\) translate\(32 32\) scale\([^)]+\) translate\(-32 -32\))">/.exec(art);
      assert.ok(variant, `${look}: expected its own seeded geometry transform`);
      transforms.add(variant[1]);
    }
    assert.ok(transforms.size > 20, `${look}: inner variant transform barely varies (${transforms.size} distinct)`);
  }
  // low_wall uses seeded stone positions, counts and sizes instead of variantWrap. Inspect its actual
  // geometry after removing the generic outer nudge so that wrapper-only changes cannot satisfy this.
  // low_wall lays its stones out from the seed (jittered positions/sizes, ~1 in 8 stones
  // dropped), so the actual stone bodies -- their count and where each one sits -- must vary.
  // Counting distinct full artwork strings is not enough: the old fixed-centre layout still
  // varied every stone's facets with the seed and would pass that weaker check.
  const stoneCounts = new Set();
  const stoneLayouts = new Set();
  for (let x = 0; x < 10; x += 1) for (let y = 0; y < 10; y += 1) {
    const art = innerArt(terrainCellMarkup('SIMPLE_COVER', 'low_wall', false, seedAt(x, y)));
    assert.ok(art, 'low_wall: could not isolate artwork from the generic per-square wrapper');
    const stones = [...art.matchAll(/<path d="M(-?[\d.]+) (-?[\d.]+)L[^"]*?" fill="[^"]*" stroke="[^"]*" stroke-width="1\.1" stroke-linejoin="round"\/>/g)];
    stoneCounts.add(stones.length);
    stoneLayouts.add(`${stones.length}:${stones.map(m => `${m[1]},${m[2]}`).join(';')}`);
  }
  assert.ok(stoneCounts.size > 1, `low_wall: stone count never varies across the field (${[...stoneCounts]})`);
  assert.ok(Math.min(...stoneCounts) < 9, `low_wall: no seed ever drops a stone (counts ${[...stoneCounts]})`);
  assert.ok(stoneLayouts.size > 20, `low_wall: stone layout barely varies (${stoneLayouts.size} distinct counts/positions)`);
});

// MAPART1 round 3: loose_gravel used to fill a flat margin on all four sides of every square, so a field
// of them read as a pasted rectangular tile with a dead straight edge. Each pebble now fades out as it
// nears its own square's (rippled) edge, and pebbles past the fade threshold are dropped outright, so
// both pebble count and opacity should vary a lot across a field instead of being the same fixed stamp.
test('loose gravel feathers near its own edges instead of filling a hard-edged rectangle', () => {
  const seedAt = (x, y) => 1 + Math.abs((x * 73856093) ^ (y * 19349663)) % 997;
  const counts = new Set();
  for (let x = 0; x < 10; x += 1) for (let y = 0; y < 10; y += 1) {
    const markup = terrainCellMarkup('DIFFICULT', 'loose_gravel', false, seedAt(x, y));
    counts.add((markup.match(/<ellipse/g) || []).length);
  }
  assert.ok(counts.size > 1, 'loose_gravel: pebble count never varies -- edges never feather or cull');
  const markup = terrainCellMarkup('DIFFICULT', 'loose_gravel', false, 777);
  const opacities = [...markup.matchAll(/opacity="([\d.]+)"/g)].map(m => Number(m[1]));
  const distinct = new Set(opacities.map(o => o.toFixed(2)));
  assert.ok(distinct.size > 5, `loose_gravel: pebble opacity barely varies (${distinct.size} distinct) -- no soft feathering toward the edge`);
});
