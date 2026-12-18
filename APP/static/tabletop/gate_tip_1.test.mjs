// node --test APP/static/tabletop/gate_tip_1.test.mjs
//
// GATETIP1: hovering an unseen square that lies inside a heavily obscured zone (Gate of the Inner Sea) still shows
// that zone's card plus one plain line saying why the square is dark. Hovering a square hidden by nothing the client
// already knows shows no new information.
import test from 'node:test';
import assert from 'node:assert/strict';
import {installDOM} from '../../tests/objects_dom_stub.mjs';
installDOM('<body></body>');
import {createBoard, CELL} from './board.js';

function collectText(node) {
  let text = node?.textContent || '';
  for (const child of node?.children || []) text += ' ' + collectText(child);
  return text.replace(/\s+/g, ' ').trim();
}

test('hovering an unseen square inside a known obscuring zone shows that zone and a why-line', () => {
  installDOM('<body></body>');
  const host = document.createElement('div');
  document.body.appendChild(host);
  const board = createBoard(host);
  board.setMap({width: 2, height: 2, background: {url: null, opacity: 1, style: 'flagstone', seed: 1}, display: {},
    walls: [], trees: [], ruleTerrain: [],
    cells: {blocked: [], cover: [], hazard: [], difficult: [], sightGhost: []}});
  const zone = {zone_id: 'z', source_definition_id: 'test', affected_cells: [[1, 0]], center: [1, 0], radius_cells: 0,
    trigger_profile: {kind: 'TYPED', name: 'Gate of the Inner Sea', visual: {material: 'water', obscured: 'heavy'}}};
  board.setZones([zone], {round: 1, teamOf: () => ({color: '#f00', owner: 'Cai Xiao', foe: true})});
  const seen = new Uint8Array(4);
  seen[0] = 1; // (1,0) is unseen
  board.setFog(seen);

  board.showTip({clientX: 1 * CELL + 32, clientY: 0 * CELL + 32, buttons: 0});

  const card = document.querySelector('.tt-hovercard');
  assert.equal(card.hidden, false, 'the card opens on the unseen square');
  const text = collectText(card);
  assert.match(text, /You can't see in here: Gate of the Inner Sea \(Cai Xiao\) — heavily obscured\./);
  assert.match(text, /Gate of the Inner Sea/);
});

test('hovering a square hidden by nothing the client knows shows no new information', () => {
  installDOM('<body></body>');
  const host = document.createElement('div');
  document.body.appendChild(host);
  const board = createBoard(host);
  board.setMap({width: 2, height: 2, background: {url: null, opacity: 1, style: 'flagstone', seed: 1}, display: {},
    walls: [], trees: [], ruleTerrain: [],
    cells: {blocked: [], cover: [], hazard: [], difficult: [], sightGhost: []}});
  const zone = {zone_id: 'z', source_definition_id: 'test', affected_cells: [[1, 0]], center: [1, 0], radius_cells: 0,
    trigger_profile: {kind: 'TYPED', name: 'Gate of the Inner Sea', visual: {material: 'water', obscured: 'heavy'}}};
  board.setZones([zone], {round: 1, teamOf: () => ({color: '#f00', owner: 'Cai Xiao', foe: true})});
  const seen = new Uint8Array(4);
  seen[0] = 1; // (0,1) is unseen and not inside the known zone
  board.setFog(seen);

  board.showTip({clientX: 0 * CELL + 32, clientY: 1 * CELL + 32, buttons: 0});

  const card = document.querySelector('.tt-hovercard');
  assert.equal(card.hidden, false, 'the coordinate is always available');
  assert.equal(collectText(card), '(0, 1)', 'no unknown zone or ground details are revealed');
});
