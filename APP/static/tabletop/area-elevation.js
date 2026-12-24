// Table area composition. Height is a presentation plane, not a
// new targeting or volume rule.
//
// Presentation-height contract (AURALAYER1 F3, finding 1). An area is drawn on
// exactly one plane:
//   1. Attached to a token -- an explicit `anchor_id`, or an aura that follows
//      its owner (`follows_owner`) -- uses that token's displayed height.
//      Merely owning an area (`follows_owner:false`) never lifts it when the
//      caster flies away.
//   2. Painted (`shape:'painted'`) is cell-defined: the recorded cells ARE the
//      area, so it sits on its own cells' plane, the lowest recorded cell. A
//      producer may centre such an area on its owner (verdant_chassis.py
//      `grove_ground` centres ground Living Claims on the flying owner), yet the
//      foliage is still planned and drawn on the ground; a claim painted on a
//      roof (its cells carry `z`) follows that roof's height.
//   3. Otherwise the area keeps its own center height, so an independently
//      placed area stays where it was cast.
// A ground cell serializes without `z` (gate2 Position omits a zero), so a
// missing height on a painted cell is ground.
import {creatureHeightFt} from './roof-regions.js?v=rel6-2';

const cellZ = cell => Array.isArray(cell) ? cell[2] : cell?.z;

// The plane of a cell-painted area: its lowest recorded cell, or `fallback`
// when it records no cells.
export function cellPlaneFt(zone, fallback = 0) {
  const cells = Array.isArray(zone?.affected_cells) ? zone.affected_cells : [];
  if (!cells.length) return fallback;
  return Math.min(...cells.map(cell => { const z = cellZ(cell); return Number.isFinite(z) ? z * 5 : 0; }));
}

export function areaHeightFt(zone, creatureAt = () => null) {
  const profile = zone.trigger_profile || {};
  const id = profile.anchor_id || (profile.follows_owner && zone.owner_id);
  const source = id && creatureAt(id);
  if (source) { const height = creatureHeightFt(source); return Number.isFinite(height) ? height : 0; }
  const height = profile.shape === 'painted'
    ? cellPlaneFt(zone, creatureHeightFt(zone.center || {}))
    : creatureHeightFt(zone.center || {});
  return Number.isFinite(height) ? height : 0;
}
