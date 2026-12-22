import test from 'node:test';
import assert from 'node:assert/strict';
import {createFogMemoryStore} from './fog_memory_store.js';
import {emptyMemory, memoryKey, recordSeen, saveMemory} from './fog_memory.js';

function quotaStorage(limit) {
  const values = new Map();
  return {values, getItem: key => values.get(key) ?? null, setItem(key, value) {
    const bytes = [...values].filter(([k]) => k !== key).reduce((n, [k, v]) => n + 2 * (k.length + v.length), 0)
      + 2 * (key.length + value.length);
    if (bytes > limit) throw new Error('QuotaExceededError');
    values.set(key, value);
  }};
}
function durableBackend() {
  const values = new Map();
  return {values, get: async key => structuredClone(values.get(key)),
    set: async (key, value) => { values.set(key, structuredClone(value)); }};
}

test('quota-limited storage reload preserves all accumulated captures and the existing saved snapshot', async () => {
  const storage = quotaStorage(5 * 1024 * 1024);
  const backend = durableBackend();
  const key = memoryKey('large-map', 'viewer:on', 80, 60);
  const old = {version: 3, cells: {0: {floor: {swatch: 'sight-time-old'}, tokens: [{id: 'goblin'}], objects: [{id: 'chest'}]}}};
  assert.equal(saveMemory(storage, key, old), true);
  const store = createFogMemoryStore({storage, backend});
  await store.flush(key);
  assert.deepEqual(store.read(key), old, 'legacy snapshot is migrated without changing unseen records');
  const seen = new Uint8Array(4800).fill(1);
  seen[0] = 0;
  const next = recordSeen(store.read(key), seen, index => ({
    // Synthetic unique, detailed 16x16 PNG-sized strings; no image/model server.
    floor: {swatch: `data:image/png;base64,${String(index).padStart(4, '0')}${'abcd'.repeat(400)}`},
    tokens: [{id: `seen-${index}`}], objects: [{id: `object-${index}`}], zones: [], terrain: [],
  }));
  const bytes = 2 * JSON.stringify(next).length;
  assert.ok(bytes > 5 * 1024 * 1024, `aggregate ${bytes} bytes exceeds the legacy quota`);
  assert.equal(saveMemory(storage, key, next), false, 'the former save path fails and leaves an older snapshot');
  assert.deepEqual(JSON.parse(storage.getItem(key)), old);
  store.save(key, next);
  await store.flush(key);
  const reloaded = createFogMemoryStore({storage, backend});
  await reloaded.flush(key);
  assert.deepEqual(reloaded.read(key), next, 'reload retains every floor, token, and object exactly');
  assert.equal(Object.keys(reloaded.read(key).cells).length, 4800);
  await reloaded.flush(memoryKey('other', 'viewer:on', 80, 60));
  assert.deepEqual(reloaded.read(memoryKey('other', 'viewer:on', 80, 60)), emptyMemory());
});

test('loading gates capture and serialized saves cannot replace a newer snapshot with an older one', async () => {
  const backend = durableBackend();
  let release;
  backend.get = () => new Promise(resolve => { release = resolve; });
  const store = createFogMemoryStore({backend});
  store.read('k');
  assert.equal(store.ready('k'), false);
  assert.equal(store.save('k', emptyMemory()), false);
  release({version: 3, cells: {1: {floor: {swatch: 'old-unseen'}}}});
  await store.flush('k');
  const writes = [];
  backend.set = (key, value) => new Promise(resolve => { writes.push({key, value, resolve}); });
  const first = {version: 3, cells: {...store.read('k').cells, 2: {floor: {swatch: 'first'}}}};
  const latest = {version: 3, cells: {...first.cells, 3: {floor: {swatch: 'latest'}}}};
  store.save('k', first);
  store.save('k', latest);
  assert.equal(writes.length, 1);
  writes[0].resolve();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(writes.length, 2);
  assert.deepEqual(writes[1].value, latest);
  writes[1].resolve();
  await store.flush('k');
});
