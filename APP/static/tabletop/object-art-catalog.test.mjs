// Node tests for the owner's 2026-10-08 object catalog expansion (object-art-catalog.js): every one of its 42
// kinds draws, turns with rotation, and never falls back to an emoji -- the same bar object-art.js's own props
// hold (APP/static/tabletop/objects.test.mjs), checked here against the catalog's own exports so this file does
// not need to duplicate or edit that shared suite.
import test from 'node:test';
import assert from 'node:assert/strict';
import {CATALOG_KNOWN, CATALOG_FACE} from './object-art-catalog.js?v=son198r2';
import {OBJECT_FACE, objectArt} from './object-art.js?v=sol201';

const EMOJI = /\p{Extended_Pictographic}/u;
// Drawn from a little off-vertical, like the owner's own bell, so it stays upright however the token is turned.
const UPRIGHT = new Set(['prayer_wheel']);

test('the catalog declares at least 40 new kinds, one face word each, no emoji', () => {
  assert.ok(CATALOG_KNOWN.size >= 40, `only ${CATALOG_KNOWN.size} catalog kinds`);
  for (const kind of CATALOG_KNOWN) {
    assert.ok(CATALOG_FACE[kind], `${kind} has no CATALOG_FACE label`);
    assert.doesNotMatch(CATALOG_FACE[kind], EMOJI, `${kind} face label is an emoji`);
  }
});

test('object-art.js known every catalog kind and gives every one a face', () => {
  for (const kind of CATALOG_KNOWN) {
    assert.equal(OBJECT_FACE[kind], CATALOG_FACE[kind], kind);
  }
});

test('every catalog kind is a real top-down SVG drawing, never a glyph or emoji', () => {
  for (const kind of CATALOG_KNOWN) {
    const art = objectArt(kind);
    assert.ok(art && art.startsWith('<svg viewBox="0 0 64 64"'), `${kind}: not a 64x64 svg`);
    assert.match(art, /<path|<rect|<circle|<ellipse/, `${kind}: no drawn shape`);
    assert.ok(art.length > 500, `${kind} is too sparse to be a real drawing (${art.length} chars)`);
    assert.doesNotMatch(art, EMOJI, `${kind}: emoji in the art`);
    assert.match(art, /feGaussianBlur/, `${kind}: no contact shadow`);
  }
});

test('every catalog kind honours rotation and facing (except the upright ones, by design)', () => {
  for (const kind of CATALOG_KNOWN) {
    if (UPRIGHT.has(kind)) continue;
    assert.match(objectArt(kind, {rotation: 90}), /rotate\(90 32 32\)/, kind);
    assert.match(objectArt(kind, {facing: 'west'}), /rotate\(180 32 32\)/, kind);
    assert.doesNotMatch(objectArt(kind), /rotate\(\d+ 32 32\)/, kind);
  }
});

test('the upright kinds stay upright however they are turned', () => {
  for (const kind of UPRIGHT) {
    assert.doesNotMatch(objectArt(kind, {rotation: 90}), /rotate\(90 32 32\)/, kind);
    assert.doesNotMatch(objectArt(kind, {facing: 'west'}), /rotate\(180 32 32\)/, kind);
  }
});

test('every catalog SVG has unique, correctly typed references across states, turns and placements', () => {
  // All catalog state inputs currently reach either the closed or open drawing path.
  const states = [{}, {open: false}, {open: true}, {state: 'closed'}, {state: 'open'}];
  const turns = [null, 0, 45, 90, 135, 180, 225, 270, 315, 360, -90].map(rotation => ({rotation}));
  turns.push(...['east', 'south', 'west', 'north'].map(facing => ({facing})));
  const ids = (art, label) => {
    const definitions = new Map();
    for (const [, tag, attrs] of art.matchAll(/<([A-Za-z][\w:-]*)\b([^<>]*)>/g)) {
      const id = attrs.match(/\bid="([^"]+)"/)?.[1];
      if (!id) continue;
      assert.ok(!definitions.has(id), `${label}: duplicate id ${id}`);
      definitions.set(id, tag);
    }
    assert.ok(definitions.size > 0, `${label}: no ids at all`);
    let references = 0;
    for (const [, , attrs] of art.matchAll(/<([A-Za-z][\w:-]*)\b([^<>]*)>/g)) {
      for (const [, property, id] of attrs.matchAll(/([\w-]+)\s*(?:=\s*["']|:\s*)url\(#([^\s)]+)\)/g)) {
        references += 1;
        assert.ok(definitions.has(id), `${label}: unresolved ${property} reference ${id}`);
        const types = {
          fill: ['linearGradient', 'radialGradient', 'pattern'],
          stroke: ['linearGradient', 'radialGradient', 'pattern'],
          filter: ['filter'], 'clip-path': ['clipPath'], mask: ['mask'],
          'marker-start': ['marker'], 'marker-mid': ['marker'], 'marker-end': ['marker'],
        }[property];
        assert.ok(types, `${label}: unchecked reference property ${property}`);
        assert.ok(types.includes(definitions.get(id)), `${label}: ${property} points to ${definitions.get(id)}`);
      }
      // Ensure no url reference escapes the property/type check above.
    }
    assert.equal(references, [...art.matchAll(/url\(#([^\s)]+)\)/g)].length, `${label}: unchecked url reference`);
    return definitions;
  };
  for (const kind of CATALOG_KNOWN) {
    for (const state of states) for (const turn of turns) {
      const options = {...state, ...turn}, label = `${kind} ${JSON.stringify(options)}`;
      const first = ids(objectArt(kind, options), label), second = ids(objectArt(kind, options), label);
      for (const id of first.keys()) assert.ok(!second.has(id), `${label}: shared id across two board placements ${id}`);
    }
  }
});

test('an unknown kind is still not drawn by the catalog', () => {
  assert.equal(objectArt('not_a_real_kind'), null);
  assert.ok(!CATALOG_KNOWN.has('not_a_real_kind'));
});
