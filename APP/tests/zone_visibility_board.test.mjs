import test from 'node:test';
import assert from 'node:assert/strict';
import {installDOM} from './objects_dom_stub.mjs';
import {createBoard, CELL} from '../static/tabletop/board.js';
import {zoneLook} from '../static/tabletop/zones.js';
import {map, zones} from './zone_visibility_fixture.mjs';

test('overlapping clouds and darkness: the hover card names what is seen and only the cause of what is not', async () => {
  const doc = installDOM('<html><body><div id="v"></div></body></html>');
  const viewport = doc.getElementById('v'), board = createBoard(viewport);
  board.setMap(map);
  board.setZones(zones, {round: 4});
  assert.equal(zoneLook(zones.find(z => z.zone_id === 'dust')).material, 'dust', 'dust retains its own material');
  board.fit();
  const seen = new Uint8Array(64); seen[3 * 8 + 3] = 1;
  board.setFog(seen, null, {squareFog: true});
  const hover = async (x, y) => {
    const callbacks = [], before = globalThis.setTimeout;
    globalThis.setTimeout = callback => {callbacks.push(callback); return callbacks.length;};
    try {
      const v = board.view, event = {clientX: v.x + (x + .5) * CELL * v.zoom,
        clientY: v.y + (y + .5) * CELL * v.zoom, buttons: 0, target: viewport};
      await doc.dispatch('pointermove', event);
      await viewport.dispatch('pointermove', event);
      for (const callback of callbacks) callback();
    } finally {globalThis.setTimeout = before;}
    const card = doc.querySelector('.tt-hovercard');
    if (card.hidden) return '';
    return card.querySelectorAll('.tt-zone-tip-item').map(item => item.textContent + item.children.map(child => child.textContent).join(' | ')).join('\n');
  };
  const hidden = await hover(4, 3);
  // Main's GATETIP1 explicitly permits the known cause of an unseen square.
  // It does not authorize current zone state, or non-obscuring zones there.
  assert.match(hidden, /You can't see in here: (Smoke Veil|Darkness)/);
  assert.doesNotMatch(hidden, /Dust Cloud|Airborne dust|rounds left|Concentration|miss chance/,
    'hidden cells disclose only their known cause, not live zone details');
  assert.equal(await hover(7, 7), '', 'a hidden square without a known cause reveals nothing');
  const text = await hover(3, 3);
  for (const name of ['Dust Cloud', 'Smoke Veil', 'Darkness', 'Cloud caster', '7 rounds left', 'Concentration']) assert.ok(text.includes(name), name);
  assert.match(text, /17% miss chance \(concealment\)/);
  assert.match(text, /43% miss chance \(total concealment\)/);
  assert.match(text, /can't see have Disadvantage/);
  assert.doesNotMatch(text, /Ended cloud/);
  board.setFog(null);
  assert.match(await hover(4, 3), /Dust Cloud/);
});

test('a creature on the ground stands on top of the picture of an area in the air over it', () => {
  const doc = installDOM('<html><body><div id="v"></div></body></html>');
  const board = createBoard(doc.getElementById('v')), dark = {...zones.find(z => z.zone_id === 'dark'), center: {x: 3, y: 3, z: 9}};
  board.setMap(map);
  board.setTokens([['under', 3, 3], ['beside', 6, 6]].map(([id, x, y]) => ({id, name: id, x, y, hp: 1, maxHp: 1})));
  const onTop = id => board.tokenNode(id).parentNode.className.includes('tt-tokens-high');
  board.setZones([dark]);
  assert.deepEqual([onTop('under'), onTop('beside')], [true, false]);
  board.setZones([{...dark, center: {x: 3, y: 3}}]);
  assert.equal(onTop('under'), false, 'an area on the ground is already painted below it');
});
