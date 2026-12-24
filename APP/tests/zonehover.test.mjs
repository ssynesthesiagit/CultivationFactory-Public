import test from 'node:test';
import assert from 'node:assert/strict';
import {zoneLook, zoneTooltip} from '../static/tabletop/zones.js';

test('Zone hover tells the placed size and the effects', () => {
  const zone = {trigger_profile: {name: 'Forged spear area', shape: 'sphere', size_ft: 30, follows_owner: true,
    numbers: {save_dc: 15}, triggers: [{on: ['enter', 'start'], who: 'hostile',
      effects: [{type: 'save', ability: 'DEX', on_fail: [{type: 'damage', dice: {count: 3, sides: 6}, damage_types: ['force']}], on_success: [{type: 'half_damage'}]}]}]}};
  const {lines} = zoneTooltip(zone, zoneLook(zone));
  assert.equal(lines[0], '30-foot-radius sphere, moves with its creator');
  assert.match(lines[1], /Entering it or starting a turn in it.*creator's foes.*Dexterity save DC 15.*3d6 force damage.*half damage/);
});
