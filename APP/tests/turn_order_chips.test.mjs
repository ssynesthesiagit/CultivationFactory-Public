// Turn-order chips: token art, labelled hit points, whose turn it is. Runs the page's real renderer.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {test} from 'node:test';
import {h, put} from '../static/tabletop/dom.js';
import {installDOM} from './objects_dom_stub.mjs';

const page = fs.readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');
function body(name) {
  const start = page.indexOf(`function ${name}(`);
  assert.ok(start >= 0, name);
  return page.slice(start, page.indexOf('\n}', start) + 2);
}

function render(rows, {tokens = {}, currentActorId = rows[0].entity_id, terminal = false} = {}) {
  const document = installDOM('<body><ol id="ttInitiative"></ol></body>'), calls = [];
  const bindings = {h, put, $: selector => document.querySelector(selector), app: {state: {tokens}, chips: new Map()},
    presentation: () => ({initiative_order: rows.map(a => a.entity_id), current_actor_id: currentActorId, terminal}),
    actorById: id => rows.find(a => a.entity_id === id), TEAM_COLORS: ['red'], teamIndex: () => 0,
    initials: n => n.slice(0, 2).toUpperCase(), playedBy: () => 'you', lifeWord: () => '', holds: () => false,
    selectActor: id => calls.push(['select', id]), phone: {on: false}, board: {centerOn: (x, y) => calls.push(['center', x, y])}};
  Function(...Object.keys(bindings), ['tokenImage', 'faceOf', 'chipFor', 'renderInitiative'].map(body).join('\n')
    + '\nrenderInitiative();')(...Object.values(bindings));
  const list = document.querySelector('#ttInitiative');
  return {chips: list.children.map(li => li.children[0]), classes: list.children.map(li => li.className), calls};
}

const actor = (id, extra = {}) => ({entity_id: id, display_name: `Name ${id}`, active: true, hit_points: {current: 40},
  position: {x: 3, y: 4}, ...extra});

test('chip uses the token map first, then the fight image, else initials', () => {
  const {chips} = render([actor('a', {visual: {kind: 'image', public_url: '/v/a.png'}}),
    actor('b', {visual: {kind: 'image', public_url: '/v/b.png'}}), actor('c')], {tokens: {a: '/t/a.png'}});
  assert.equal(chips[0].querySelector('img').getAttribute('src'), '/t/a.png');
  assert.equal(chips[1].querySelector('img').getAttribute('src'), '/v/b.png');
  assert.equal(chips[2].children[0].children[0].textContent, 'NA');
});

test('a broken image falls back to initials', () => {
  const {chips} = render([actor('a')], {tokens: {a: '/missing.png'}});
  const shown = [];
  for (const failed of chips[0].querySelector('img').listeners.get('error')) failed({target: {replaceWith: text => shown.push(text)}});
  assert.deepEqual(shown, ['NA']);
});

test('hit points are labelled; the rolled initiative stands in the hover text, zero included', () => {
  const {chips} = render([actor('a', {initiative: 17}), actor('b', {initiative: 0}), actor('c', {initiative: null})]);
  assert.equal(chips[0].querySelector('b').children[0].textContent, 'Name a');
  assert.equal(chips[0].querySelector('small').textContent, 'HP 40');
  assert.deepEqual(chips.map(chip => chip.dataset.tip),
    ['Initiative 17 · Played by you', 'Initiative 0 · Played by you', 'Played by you']);
});

test('clicking a chip still selects and centres on the creature', () => {
  const {chips, calls} = render([actor('a')]);
  chips[0].click();
  assert.deepEqual(calls, [['select', 'a'], ['center', 3, 4]]);
});

test('a skipped defeated slot stays visible but never has the acting highlight', () => {
  const {chips, classes} = render([actor('dead', {active: false, hit_points: {current: 0}}), actor('living')],
    {currentActorId: 'living'});
  assert.equal(chips.length, 2);
  assert.ok(classes[0].includes('is-down'));
  assert.ok(!classes[0].includes('is-current'));
  assert.ok(classes[1].includes('is-current'));
});

test('a terminal fight never highlights its last nominal slot as acting', () => {
  const {classes} = render([actor('dead', {active: false})], {terminal: true});
  assert.ok(classes[0].includes('is-down'));
  assert.ok(!classes[0].includes('is-current'));
});
