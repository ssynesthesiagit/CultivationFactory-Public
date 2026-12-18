// SOL196 phase 2: every tree
// kind and every biome piece draws, and their look never decides a rule.
import test from 'node:test';
import assert from 'node:assert/strict';
import {TREE_LOOKS, treeLook, treeMarkup, treeDefs} from './tree-art.js';
import {DECOR, DECOR_BIOMES, DECOR_KINDS, decorMarkup} from './decor-art.js';
import {TERRAIN_LOOKS, terrainCellMarkup} from './terrain-art.js';

test('a tree saved without a look is the broadleaf it always was', () => {
  assert.equal(treeLook({x: 1, y: 1}), 'broadleaf');
  assert.equal(treeLook({x: 1, y: 1, look: 'palm'}), 'broadleaf');
  assert.equal(treeMarkup({x: 1, y: 1, size: 1, seed: 3}), treeMarkup({x: 1, y: 1, size: 1, seed: 3, look: 'broadleaf'}));
});

test('every tree kind draws in both sizes, centred on its trunk', () => {
  for (const look of Object.keys(TREE_LOOKS)) {
    for (const size of [1, 2]) {
      const markup = treeMarkup({x: 3, y: 4, size, seed: 5, look});
      assert.match(markup, new RegExp(`data-tree-look="${look}"`));
      assert.ok(markup.length > 2000, `${look} ${size} is too sparse`);
      assert.doesNotMatch(markup, /NaN|undefined/, look);
    }
  }
  for (const look of ['broadleaf', 'maple', 'cherry', 'ancient', 'willow']) assert.match(treeDefs(), new RegExp(`id="tt-tree-${look}"`));
});

test('every biome piece draws, belongs to a pack, and uses only an existing rule or none', () => {
  assert.ok(Object.keys(DECOR_BIOMES).length >= 8);
  for (const [kind, piece] of Object.entries(DECOR)) {
    assert.ok(DECOR_BIOMES[piece.biome], kind);
    assert.ok([null, 'SIMPLE_COVER', 'DIFFICULT'].includes(piece.rule), kind);
    const markup = decorMarkup(kind, {seed: 4, rotation: 90});
    assert.match(markup, /rotate\(90 32 32\)/, kind);
    assert.doesNotMatch(markup, /NaN|undefined/, kind);
  }
  for (const biome of Object.keys(DECOR_BIOMES)) {
    const count = DECOR_KINDS.filter(kind => DECOR[kind].biome === biome).length;
    assert.ok(count >= 6 && count <= 16, `${biome} has ${count} pieces`);
  }
});

test('ruled pieces are looks for ordinary cover and difficult squares; look-only pieces are not', () => {
  for (const [kind, piece] of Object.entries(DECOR)) {
    assert.equal(TERRAIN_LOOKS.includes(kind), Boolean(piece.rule), kind);
    if (piece.rule) {
      const markup = terrainCellMarkup(piece.rule, kind);
      assert.match(markup, new RegExp(`tt-rule-terrain-${piece.rule.toLowerCase()}`));
      assert.match(markup, piece.rule === 'SIMPLE_COVER' ? /\+2 AC/ : /extra foot/);
      assert.doesNotMatch(markup, /<rect/, `${kind} draws a square frame`);
    }
  }
});
