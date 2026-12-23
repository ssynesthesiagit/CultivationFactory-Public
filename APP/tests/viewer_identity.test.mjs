import test from 'node:test';
import assert from 'node:assert/strict';
import {resolveViewerIdentity} from '../static/tabletop/viewer-identity.js';

const fighter = (id, extra = {}) => ({entity_id: id, display_name: id, primary_combatant: true,
  owner_id: null, controller: 'MANUAL', team_index: 0, active: true, position: {x: 4, y: 4}, ...extra});
const summon = (id, ownerId, extra = {}) => fighter(id, {primary_combatant: false, owner_id: ownerId,
  summon_status: 'present', ...extra});
const binding = (...ids) => ({version: 1, role: 'player', actor_ids: ids});
const owned = resolved => [...resolved.ownedIds].sort();

test('a player on either side owns only their selected primaries; shared teams follow all bound sides', () => {
  const roster = [fighter('A'), fighter('B'), fighter('C', {team_index: 2})];
  const b = resolveViewerIdentity(binding('B'), roster);
  assert.deepEqual(owned(b), ['B']);
  const mixed = resolveViewerIdentity(binding('A', 'C'), roster);
  assert.deepEqual(owned(mixed), ['A', 'C']);
  assert.deepEqual([...mixed.teams], [0, 2]);
  assert.equal(mixed.isOwned({...roster[2], position: {x: 20, y: 15}}), true, 'playback copies use canonical identity');
});

test('a chosen fighter the computer plays is seen through like any other, with its summons', () => {
  const roster = [fighter('A', {controller: 'LOCAL_AUTO'}), summon('wolf', 'A', {controller: 'LOCAL_AUTO'}), fighter('B')];
  const view = resolveViewerIdentity(binding('A'), roster);
  assert.equal(view.ready, true);
  assert.deepEqual(owned(view), ['A', 'wolf']);
});

test('summons follow multihop owners, later arrivals, and off-map ancestors without changing the binding', () => {
  const primary = fighter('A'), child = summon('child', 'A'), late = summon('late', 'child');
  const roster = [primary, child];
  assert.deepEqual(owned(resolveViewerIdentity(binding('A'), roster)), ['A', 'child']);
  roster.push(late);
  assert.deepEqual(owned(resolveViewerIdentity(binding('A'), roster)), ['A', 'child', 'late']);
  child.active = false; child.summon_status = 'dismissed';
  assert.deepEqual(owned(resolveViewerIdentity(binding('A'), roster)), ['A', 'child', 'late'],
    'ownership is retained; each audience separately filters activity and presence');
});
