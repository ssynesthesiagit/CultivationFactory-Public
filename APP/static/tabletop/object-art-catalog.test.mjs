// Node tests for the owner's 2026-10-08 object catalog expansion (object-art-catalog.js): every one of its 42
// kinds draws, turns with rotation, and never falls back to an emoji -- the same bar object-art.js's own props
// hold (APP/static/tabletop/objects.test.mjs), checked here against the catalog's own exports so this file does
// not need to duplicate or edit that shared suite.
import test from 'node:test';
import assert from 'node:assert/strict';
import {CATALOG_KNOWN} from './object-art-catalog.js?v=son198r2';
import {objectArt} from './object-art.js?v=sol201';

const EMOJI = /\p{Extended_Pictographic}/u;
// Drawn from a little off-vertical, like the owner's own bell, so it stays upright however the token is turned.
const UPRIGHT = new Set(['prayer_wheel']);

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
