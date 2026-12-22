import test from 'node:test';
import assert from 'node:assert/strict';
import {AFTERIMAGE_DETAIL, isAfterimageMarker} from './afterimage-ghost.js';
import {tableObjectTokens} from './object-presentation.js?v=afterimage-ghost-1';

// Owner-neutral row as the table sends an Afterimage (combat/tabletop_service.py map_marker rows): no HP, no owner.
const marker = {id: 'image:1', x: 4, y: 5, name: 'Afterimage', kind: 'TEMPORARY_IMAGE', altitude_ft: 0, height_ft: null,
  hp: null, max_hp: null, ac: null, blocks: false, map_marker: 1, footprint: 'medium',
  detail: 'A visible image left by movement. Creator: Sera the Owl'};
const crate = {id: 'crate:1', x: 1, y: 1, name: 'Crate', kind: 'crate', altitude_ft: 0, hp: 12, max_hp: 15, detail: 'AC 13'};

test('an Afterimage marker is flagged as an afterimage and gets the generic card, with no HP and no owner text', () => {
  const [token] = tableObjectTokens([marker], new Set(), [], null, 10, '', null);
  assert.equal(token.afterimage, true);
  assert.equal(token.hp, null);
  assert.equal(token.maxHp, null);
  assert.equal(token.detail, AFTERIMAGE_DETAIL);
  assert.equal(token.name, 'Afterimage');
  assert.doesNotMatch(JSON.stringify(token), /Sera|Owl/);
  assert.match(AFTERIMAGE_DETAIL, /disappears when successfully targeted or at the start of its creator's next turn/);
});

test('ordinary objects keep their own stats and are not afterimages', () => {
  const [token] = tableObjectTokens([crate], new Set(), [], null, 10, '', null);
  assert.equal(token.afterimage, false);
  assert.equal(token.hp, 12);
  assert.equal(token.maxHp, 15);
  assert.equal(isAfterimageMarker(crate), false);
  assert.equal(isAfterimageMarker(marker), true);
});
