import test from 'node:test';
import assert from 'node:assert/strict';
import {area} from './area_elevation_fixture.mjs';
import {areaHeightFt, cellPlaneFt} from '../static/tabletop/area-elevation.js';

test('source height covers owner auras, anchors, emanations and independently placed areas without name checks', () => {
  const owner = {position: {z: 8}}, target = {position: {z: 3}};
  const lookup = id => ({caster: owner, target})[id];
  assert.equal(areaHeightFt(area(), lookup), 40);
  assert.equal(areaHeightFt(area({trigger_profile: {anchor_id: 'target'}}), lookup), 15);
  assert.equal(areaHeightFt(area({center: {z: 2}, trigger_profile: {follows_owner: true}}), lookup), 40);
  assert.equal(areaHeightFt(area({center: {z: 2}, trigger_profile: {shape: 'sphere'}}), lookup), 10);
  assert.equal(areaHeightFt(area({center: {z: 0}, trigger_profile: {shape: 'emanation'}}), lookup), 0);
  assert.equal(areaHeightFt(area({center: {z: 8}, affected_cells: [{x: 4, y: 4}],
    trigger_profile: {shape: 'painted'}}), lookup), 0, 'a painted ground area ignores its owner-centred centre');
});

test('a painted area is drawn on its recorded cells, never on a flying owner centre', () => {
  // Real producer payload (verdant_chassis.py grove_ground): centre = owner
  // position at z=8, cells are ground Positions that serialize without z.
  const payload = area({center: {x: 4, y: 4, z: 8},
    affected_cells: [{x: 1, y: 1}, {x: 2, y: 1}, {x: 2, y: 2}],
    trigger_profile: {shape: 'painted', follows_owner: false, aura: true}});
  assert.equal(cellPlaneFt(payload), 0);
  assert.equal(areaHeightFt(payload, () => null), 0, 'ground claims stay on the ground');
  // A claim painted on a roof follows its cells' height.
  assert.equal(areaHeightFt(area({center: {x: 4, y: 4, z: 0}, affected_cells: [{x: 1, y: 1, z: 3}],
    trigger_profile: {shape: 'painted'}}), () => null), 15);
  // The lowest cell wins when a painted area covers two levels.
  assert.equal(cellPlaneFt({affected_cells: [[1, 1, 2], [2, 1, 1]]}), 5);
});
