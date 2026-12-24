import test from 'node:test';
import assert from 'node:assert/strict';
import {durability} from '../../tests/object_defaults_fixture.mjs';
import {handleObjectToolClick} from './object-delete.js?v=r24';
import {editorObjectStats, objectFacing, tableObjectTokens} from './object-presentation.js?v=rel6-2';

// Every kind except the door,
// gate and window (another lane's) is a real top-down drawing: no glyph or emoji face, turned by its rotation.
const DRAWN = ['barricade', 'wall_section', 'pillar', 'statue', 'ice_block', 'crate', 'barrel', 'chest', 'cart', 'banner', 'rope', 'vine', 'bell', 'custom'];
const EMOJI = /\p{Extended_Pictographic}/u;

test('editor hover shows authoritative defaults and partial/full overrides', () => {
  const defaults = editorObjectStats({kind: 'door'}, 'Wooden door', durability);
  assert.equal(defaults.hp, 18);
  assert.equal(defaults.maxHp, 18);
  assert.match(defaults.detail, /18 HP \(default\)/);
  assert.match(defaults.detail, /15 AC \(default\)/);
  assert.doesNotMatch(defaults.detail, /1 HP|\? AC/);
  const partial = editorObjectStats({kind: 'door', hp: 9}, 'Wooden door', durability);
  assert.match(partial.detail, /9 HP \(override\).*15 AC \(default\)/);
  const acOnly = editorObjectStats({kind: 'door', ac: 12}, 'Wooden door', durability);
  assert.match(acOnly.detail, /18 HP \(default\).*12 AC \(override\)/);
  const material = editorObjectStats({kind: 'door', material: 'iron', size: 'small', resilient: false}, 'Iron door', durability);
  assert.match(material.detail, /3 HP \(default\).*19 AC \(default\)/);
  const overridden = editorObjectStats({kind: 'door', hp: 9, ac: 12}, 'Wooden door', durability);
  assert.equal(overridden.hp, 9);
  assert.match(overridden.detail, /9 HP \(override\)/);
  assert.match(overridden.detail, /12 AC \(override\)/);
});

test('editor and table infer the same door facing from wall cells', () => {
  const door = {id: 'object:map.1', kind: 'door', x: 3, y: 3};
  const blocked = [[3, 2], [3, 4]];
  const table = tableObjectTokens([door], new Set([door.id]), blocked, null, 8)[0];
  assert.equal(objectFacing(door, blocked), 'south');
  assert.equal(table.facing, 'south');
  assert.equal(table.targetable, true);
});

for (const tool of ['object', 'erase']) test(`${tool} token click removes object and undo restores it`, () => {
  const original = {objects: [{id: 8, kind: 'door'}]};
  const history = [];
  const doc = structuredClone(original);
  const change = mutator => { history.push(JSON.stringify(doc)); mutator(doc); };
  assert.equal(handleObjectToolClick(tool, doc, 8, change), true);
  assert.deepEqual(doc.objects, []);
  Object.assign(doc, JSON.parse(history.pop()));
  assert.deepEqual(doc, original);
});
