import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Element} from './objects_dom_stub.mjs';
import {checkMove} from '../static/tabletop/assisted-menu.js';
import {renderRankedMenu} from '../static/tabletop/ranked-menu.js';

globalThis.window = {confirm: () => { throw new Error('movement must not open a confirmation dialog'); }};
const tabletop = readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');
assert.doesNotMatch(tabletop, /confirmRouteQuote|window?\.confirm\(/,
  'deferred movement must not use a confirmation popup');
assert.match(tabletop, /endpoint = 'movement-path\/commit'/,
  'a quoted movement route still commits through the route endpoint');
assert.match(tabletop, /deferred\.hazard_exposure = !!quote\.candidate\.metadata\?\.hazard_exposure/,
  'the authoritative route hazard is preserved for the move preview');

const text = node => [node.textContent, ...(node.children || []).map(text)].join(' ');
const move = {candidate_id:'deferred:4,6', destination:{x:4,y:6,z:0}, cost_ft:15,
  movement_mode:'walk', deferred_route:true, hazard_exposure:false, path:[]};
const menu = {actions:[], moves:[move], ranked_slots:{Movement:[move.candidate_id]}};
const quote = {candidate:{candidate_id:'route-1', canonical_path:[{x:3,y:6,z:0},{x:4,y:6,z:0}],
  metadata:{hazard_exposure:true}}};
const root = renderRankedMenu(menu, {doc:{createElement:tag => new Element(tag)},
  onMove: submitted => { assert.equal(submitted, move); },
  onPreviewMove: row => checkMove(menu, row, async () => quote, () => true)});
const button = root.querySelectorAll('button')[0];
await button.click();
assert.equal(move.hazard_exposure, true);
assert.match(text(button), /Warning: this route crosses a known hazard/,
  'the existing move preview warns that the route crosses a known hazard');
await button.click();
assert.equal(move.route_checked, true);
console.log('deferred route preview warns about hazards and submits without a confirmation dialog');
