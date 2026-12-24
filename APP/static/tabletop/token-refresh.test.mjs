// Production board contract; this DOM checks updates and node identity, not pixels.
import test from 'node:test';
import assert from 'node:assert/strict';
import {installDOM} from '../../tests/objects_dom_stub.mjs';
import {createBoard} from './board.js';
import {afterimageGhostArt} from './afterimage-ghost.js';

const normalArt = value => value.replace(/ttwo\d+/g, 'WALL_ID').replace(/tto\d+/g, 'OBJECT_ID');
const prop = (extra = {}) => ({id: 'prop', object: true, kind: 'chest', name: 'Chest',
  x: 2, y: 2, hp: 10, maxHp: 10, ...extra});

function table() {
  const doc = installDOM('<html><body></body></html>');
  let roofVisits = 0;
  const create = doc.createElement;
  doc.createElement = (...args) => {
    const node = create(...args), toggle = node.classList.toggle;
    node.classList.toggle = (name, ...rest) => {
      if (name === 'is-roof-marker') roofVisits++;
      return toggle(name, ...rest);
    };
    return node;
  };
  const board = createBoard(doc.body);
  return {board, reset: () => { roofVisits = 0; }, get roofVisits() { return roofVisits; }};
}

test('unchanged art keeps its mounted nodes while live state and hover data advance', async () => {
  const {board} = table();
  const row = prop();
  board.setTokens([row]);
  const token = board.tokenNode(row.id), face = token.querySelector('.tt-token-face'), art = face.firstChild;
  for (const next of [
    {...row, hp: 6, selected: true, targetable: true},
    {...row, x: 3, hidden: true, unseen: true, down: true, conditions: [{name: 'Marked'}, {name: 'Slowed'}]},
  ]) {
    board.setTokens([next]);
    assert.strictEqual(face.firstChild, art, 'health, targeting and movement do not repaint the same object');
    assert.equal(token.classList.contains('is-hidden'), !!next.hidden);
    assert.equal(token.classList.contains('is-selected'), !!next.selected);
    assert.equal(token.classList.contains('is-targetable'), !!next.targetable);
    assert.equal(token.style.transform, `translate(${next.x * 64}px, ${next.y * 64}px)`);
    assert.match(token.getAttribute('aria-label'), new RegExp(`${next.hp} of 10 hit points`));
    assert.equal(token.querySelector('.tt-token-conds').hidden, !(next.conditions || []).length);
  }
  const updated = {...row, detail: 'Current rules, not the old description', ac: 18};
  board.setTokens([updated]);
  await token.dispatch('focus');
  assert.match(document.querySelector('.tt-hovercard').innerHTML, /Current rules, not the old description/);
});

test('portraits, glyphs, labels and afterimages transition without retaining old content', () => {
  const {board} = table();
  const cases = [prop({kind: 'unregistered', label: 'One'}), prop({kind: 'unregistered', label: 'Two'}),
    prop({kind: 'unregistered', image: '/portrait-a.png'}), prop({kind: 'unregistered', image: '/portrait-b.png'}),
    prop({kind: 'unregistered', image: null, name: 'Unknown Thing'}), prop({afterimage: true}),
    prop({afterimage: false}), {id: 'prop', x: 1, y: 1, name: 'New Fighter', hp: 10, maxHp: 10},
    {id: 'prop', x: 1, y: 1, name: 'Renamed Fighter', hp: 10, maxHp: 10}];
  for (const row of cases) {
    board.setTokens([row]);
    const token = board.tokenNode('prop'), face = token.querySelector('.tt-token-face');
    assert.equal(face.style.backgroundImage, row.image ? `url("${row.image}")` : '');
    assert.equal(token.classList.contains('is-afterimage'), !!row.afterimage);
    if (row.afterimage) assert.equal(face.innerHTML, afterimageGhostArt());
    if (!row.object) assert.equal(face.textContent, row.name === 'New Fighter' ? 'NF' : 'RF');
  }
});
