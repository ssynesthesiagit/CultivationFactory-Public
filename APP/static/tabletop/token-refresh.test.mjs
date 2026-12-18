// Production board contract; this DOM checks updates and node identity, not pixels.
import test from 'node:test';
import assert from 'node:assert/strict';
import {installDOM} from '../../tests/objects_dom_stub.mjs';
import {createBoard} from './board.js';
import {objectArt} from './object-art.js';
import {afterimageGhostArt} from './afterimage-ghost.js';
import {wallObjectArt} from './wall-object-art.js';
import {sky} from './sky.js';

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

test('a synchronous token batch projects every final roof layer once', () => {
  const h = table();
  const rows = Array.from({length: 40}, (_, i) => ({id: `fighter-${i}`, name: `Fighter ${i}`,
    x: i % 10, y: Math.floor(i / 10), hp: 10, maxHp: 10, hidden: i % 3 === 0}));
  h.board.setTokens(rows);
  assert.equal(h.roofVisits, rows.length, 'initial token construction must not reproject every prefix');
  h.reset();
  h.board.setTokens(rows.map(row => ({...row, x: row.x + 1, hp: 7})));
  assert.equal(h.roofVisits, rows.length, 'all simultaneous relocations share their final roof projection');
  for (const row of rows) {
    const node = h.board.tokenNode(row.id);
    assert.equal(node.style.transform, `translate(${(row.x + 1) * 64}px, ${row.y * 64}px)`);
    assert.equal(node.classList.contains('is-hidden'), row.hidden);
    assert.match(node.getAttribute('aria-label'), /7 of 10 hit points/);
  }
  h.reset();
  h.board.setTokens(rows.slice(0, 5));
  assert.equal(h.roofVisits, 5, 'removed tokens do not enter the final projection');
  assert.equal(h.board.tokenNode('fighter-39'), undefined);
});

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

test('every object-art input invalidates only its mounted face, including in-place edits', () => {
  const {board} = table();
  const row = prop({kind: 'door', name: 'Door'}), sibling = prop({id: 'untouched', x: 7});
  let previous, untouched, previousArt, previousShared;
  for (const patch of [{}, {open: true}, {open: false, state: 'open'}, {state: 'closed'},
    {door_locked: true}, {door_locked: false, door_jammed: true}, {door_jammed: false},
    {rotation: 90}, {rotation: null, facing: 'west'}, {kind: 'chest'}, {kind: 'barrel'},
    {shared: true}, {shared: false}]) {
    Object.assign(row, patch);
    board.setTokens([row, sibling]);
    const face = board.tokenNode(row.id).querySelector('.tt-token-face');
    const expected = objectArt(row.kind, {open: row.open || row.state === 'open', locked: row.door_locked,
      jammed: row.door_jammed, rotation: row.rotation, facing: row.facing, skyModel: sky()});
    assert.equal(normalArt(face.innerHTML), normalArt(expected), JSON.stringify(patch));
    if (previous) {
      if (previousArt !== normalArt(expected) || previousShared !== !!row.shared)
        assert.notStrictEqual(face.firstChild, previous, JSON.stringify(patch));
      else assert.strictEqual(face.firstChild, previous, 'equivalent door-state representations retain the same drawing');
    }
    assert.equal(board.tokenNode(row.id).style.pointerEvents, row.shared ? 'none' : '');
    const stable = board.tokenNode(sibling.id).querySelector('.tt-token-face').firstChild;
    if (untouched) assert.strictEqual(stable, untouched);
    previous = face.firstChild; untouched = stable; previousArt = normalArt(expected); previousShared = !!row.shared;
  }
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
    if (row.label && !row.image) assert.equal(face.textContent, row.label);
    if (!row.object) assert.equal(face.textContent, row.name === 'New Fighter' ? 'NF' : 'RF');
  }
});

test('ambient light rebuilds prop shadows and removed tokens release their drawing', () => {
  const {board} = table();
  const map = {width: 8, height: 8, background: {style: 'plain'}, objects: []};
  const row = prop({kind: 'statue'});
  let previous;
  for (const time_of_day of ['day', 'night', 'dawn']) {
    board.setMap({...map, ambient: {time_of_day}}); board.setTokens([row]);
    const face = board.tokenNode('prop').querySelector('.tt-token-face');
    if (previous) assert.notStrictEqual(face.firstChild, previous);
    assert.equal(normalArt(face.innerHTML), normalArt(objectArt(row.kind, {skyModel: sky(time_of_day)})));
    previous = face.firstChild;
  }
  board.setTokens([]); board.setTokens([row]);
  assert.notStrictEqual(board.tokenNode('prop').querySelector('.tt-token-face').firstChild, previous);
});

test('retained wall art equals fresh art through all neighbour and geometry changes', () => {
  const kept = new Map();
  const wall = prop({kind: 'wall_section', x: 2, y: 2}), neighbour = prop({id: 'neighbour', kind: 'wall_section', x: 3, y: 2});
  let authored = [wall, neighbour].map(row => ({...row}));
  const normalize = art => [...art].map(([id, markup]) => [id, normalArt(markup)]);
  const compare = rows => {
    const cached = wallObjectArt(rows, authored, kept), fresh = wallObjectArt(rows, authored);
    assert.deepEqual(normalize(cached), normalize(fresh));
    assert.equal(kept.size, cached.size, 'only currently visible full-cell walls are retained');
    return cached;
  };
  const first = compare([wall, neighbour]);
  assert.equal(compare(structuredClone([wall, neighbour])).get(wall.id), first.get(wall.id), 'same wall retains unique paint IDs');
  for (const patch of [{hidden: true}, {hidden: false, hp: 0}, {hp: 10, destroyed: true},
    {destroyed: false, state: 'destroyed'}, {state: 'whole', x: 4}, {x: 2, y: 3},
    {shared: true}, {shared: false, scale: 0.5}, {scale: 1, offsetX: 0.25},
    {offsetX: 0, kind: 'sandbag_wall'}, {kind: 'wall_section', look: 'red_palace'}]) {
    Object.assign(neighbour, patch); compare([wall, neighbour]);
  }
  authored = [{...wall}, {...wall, x: 2, y: 3}]; compare([wall]);
  authored = [{...wall, rotation: 90}]; compare([wall]);
  compare([]); assert.equal(kept.size, 0);
});

test('wall neighbour disclosure updates the mounted edge without repainting unrelated props', () => {
  const {board} = table();
  const rows = [prop({kind: 'wall_section', x: 1, y: 1}), prop({id: 'neighbour', kind: 'wall_section', x: 2, y: 1}),
    prop({id: 'chest', x: 5, y: 5})];
  board.setTokens(rows);
  const wallFace = board.tokenNode('prop').querySelector('.tt-token-face');
  const wallNode = wallFace.firstChild, chest = board.tokenNode('chest').querySelector('.tt-token-face').firstChild;
  assert.doesNotMatch(wallFace.innerHTML, /data-wall-edges="[^"]*e/);
  rows[1].hidden = true; board.setTokens(rows);
  assert.notStrictEqual(wallFace.firstChild, wallNode);
  assert.match(wallFace.innerHTML, /data-wall-edges="[^"]*e/);
  assert.strictEqual(board.tokenNode('chest').querySelector('.tt-token-face').firstChild, chest);
  assert.equal(board.tokenNode('neighbour').classList.contains('is-hidden'), true);
});

test('separate boards keep independent unique SVG resource IDs', () => {
  const {board} = table();
  const other = createBoard(document.body), rows = [prop(), prop({id: 'wall', kind: 'wall_section'})];
  board.setTokens(rows); other.setTokens(rows);
  const ids = b => rows.flatMap(row => [...b.tokenNode(row.id).querySelector('.tt-token-face').innerHTML.matchAll(/\bid="([^"]+)"/g)].map(m => m[1]));
  const left = ids(board), right = new Set(ids(other));
  assert.ok(left.length > 0);
  assert.equal(left.some(id => right.has(id)), false);
  board.setTokens(structuredClone(rows));
  assert.deepEqual(ids(board), left, 'an unchanged refresh keeps the original IDs');
});
