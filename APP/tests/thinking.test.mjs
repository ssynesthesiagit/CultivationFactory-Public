// The page of what the computer's fighters thought (static/tabletop/thinking.js), without a browser or server.
import test from 'node:test';
import assert from 'node:assert/strict';
import {installDOM} from './objects_dom_stub.mjs';
import {addDecisions, createThinking} from '../static/tabletop/thinking.js';

const weighed = {id: 'd1', state_version: 4, actor_id: 'a', round: 2, dao: 'Guardian', why: 'Best damage for the resources left.', weighed: 9, options: [
  {name: 'Spear', targets: ['Bo'], score: 40, chosen: true, reasons: [{text: 'Could finish a target', value: 25}, {text: 'What it spends', value: -5}]},
  {name: 'Dodge', targets: [], score: 10, chosen: false, reasons: [{text: 'Staying alive', value: 10}]}]};
const words = node => (node.children || []).map(words).join('') + (node.textContent || '');
const isOpen = node => node.open ?? node.hasAttribute('open');
const planned = {id: 'm1', state_version: 5, actor_id: 'a', round: 2, text: 'Ana plans: Strike.', model: 'm1', seconds: 2.3, instead: 'Dash'};

test('thinking: the newest decision stands on top and open, with its options, scores and reasons; a model plan stands among them', () => {
  installDOM('<body><ol id="list"></ol></body>');
  const list = document.getElementById('list');
  addDecisions(list, [weighed, planned, {...weighed, id: 'd2', actor_id: 'b', state_version: 6}], id => ({a: 'Ana', b: 'Bo'})[id]);
  const turns = [...list.children].map(words);
  assert.match(turns[0], /^BoRound 2, Guardian.*Spear on Bo40Best damage.*Could finish a target\+25What it spends−5.*Dodge10.*Staying alive\+10.*and 7 more/);
  assert.match(turns[1], /^AnaRound 2, Guardian.*Ana plans: Strike\..*would have chosen: Dash.*m1, 2\.3 s.*Spear on Bo40/);
  const [newest, , oldest] = list.querySelectorAll('.tt-thought');
  assert.deepEqual([isOpen(newest.firstElementChild), isOpen(oldest.firstElementChild)], [true, false]);
});

test('thinking: a closed panel asks for nothing; an open one asks for the watched fighters and waits for the table to show the outcome', async () => {
  installDOM('<body><ol id="list"></ol></body>');
  const list = document.getElementById('list'), asked = [];
  let shown = false, version = 4;
  list.checkVisibility = () => shown;
  const update = createThinking({list, fighters: () => ['a'], nameOf: String, state: () => ({presentation: {match_id: 'm', state_version: version}}),
    read: async (match, query) => { asked.push(`${match}?${query}`); return {decisions: [weighed]}; }});
  await update();
  assert.deepEqual(asked, []);
  shown = true;
  await update(); await update();
  assert.deepEqual([asked, list.children.length], [['m?since=0&actor=a'], 0]);
  version = 5;
  await update(); await update(true);
  assert.deepEqual([asked.slice(1), list.querySelectorAll('.tt-thought').length], [['m?since=0&actor=a', 'm?since=4&actor=a'], 1]);
});
