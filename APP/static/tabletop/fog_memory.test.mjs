import test from 'node:test';
import assert from 'node:assert/strict';
import {emptyMemory, loadMemory, memoryKey, recordSeen, saveMemory} from './fog_memory.js';

const WIDTH = 4;
const at = (x, y) => y * WIDTH + x;
const seenOnly = indexes => {
  const seen = new Uint8Array(WIDTH * 4);
  for (const index of indexes) seen[index] = 1;
  return seen;
};
const perceivedFrom = world => index => ({
  tokens: (world.tokens[index] || []).map(id => ({id})),
  objects: (world.objects[index] || []).map(id => ({id})),
});

test('memory survives a reload through storage and is kept per match and viewer', () => {
  const store = new Map();
  const storage = {getItem: key => store.get(key) ?? null, setItem: (key, value) => store.set(key, value)};
  const key = memoryKey('m1', 'viewer-a:own');
  const world = {tokens: {[at(2, 2)]: ['goblin']}, objects: {}};
  saveMemory(storage, key, recordSeen(emptyMemory(), seenOnly([at(2, 2)]), perceivedFrom(world)));

  const reloaded = loadMemory(storage, key);
  assert.deepEqual(reloaded.cells[at(2, 2)].tokens, [{id: 'goblin'}]);
  assert.notEqual(memoryKey('m1', 'viewer-b:own'), key);
  assert.notEqual(memoryKey('m2', 'viewer-a:own'), key);
  assert.deepEqual(loadMemory(storage, memoryKey('m2', 'viewer-a:own')), emptyMemory());
  assert.notEqual(memoryKey('m1', 'viewer-a:own', 30, 20), memoryKey('m1', 'viewer-a:own', 40, 20), 'a resized map starts a fresh memory');
});
