// SOL196 review fix 2: inside every drawing each id is defined once, and each url(#id) points at the right kind of
// element (a filter attribute at a <filter>, a fill or stroke at a gradient). Two copies never share an id.
import test from 'node:test';
import assert from 'node:assert/strict';
import {OBJECT_FACE, objectArt} from './object-art.js';
import {treeDefs, treeMarkup, TREE_LOOKS} from './tree-art.js';
import {DECOR, decorMarkup} from './decor-art.js';
import {TERRAIN_LOOKS, terrainCellMarkup} from './terrain-art.js';

function checkIds(svg, label) {
  const defined = new Map();
  for (const match of svg.matchAll(/<(\w+)[^>]*\bid="([^"]+)"/g)) {
    assert.ok(!defined.has(match[2]), `${label}: id ${match[2]} defined twice`);
    defined.set(match[2], match[1]);
  }
  for (const match of svg.matchAll(/(filter|fill|stroke)(?:="|:)url\(#([^)]+)\)/g)) {
    const tag = defined.get(match[2]);
    assert.ok(tag, `${label}: url(#${match[2]}) has no definition`);
    if (match[1] === 'filter') assert.equal(tag, 'filter', `${label}: filter points at <${tag}>`);
    else assert.match(tag, /Gradient$/, `${label}: ${match[1]} points at <${tag}>`);
  }
  return [...defined.keys()];
}

test('every object drawing, every state and turn, has its own well-formed ids', () => {
  for (const kind of Object.keys(OBJECT_FACE)) for (const open of [false, true]) for (const rotation of [0, 90]) {
    const first = objectArt(kind, {open, rotation}), second = objectArt(kind, {open, rotation});
    if (!first) continue;
    const a = checkIds(first, `${kind} open=${open}`), b = checkIds(second, kind);
    assert.equal(a.filter(id => b.includes(id)).length, 0, `${kind}: two copies share an id`);
  }
});

test('tree, decor and terrain drawings reference only defined paint servers', () => {
  const defs = treeDefs();
  for (const look of Object.keys(TREE_LOOKS)) checkIds(defs + treeMarkup({x: 1, y: 1, size: 2, seed: 3, look}), look);
  for (const kind of Object.keys(DECOR)) checkIds(decorMarkup(kind, {seed: 2}), kind);
  for (const look of TERRAIN_LOOKS) checkIds(terrainCellMarkup('SIMPLE_COVER', look), look);
});
