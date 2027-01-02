// The question of a moment (reaction-window.js) and the list of a fighter's reactions (reactions.js), as the player uses them.
import test from 'node:test';
import assert from 'node:assert/strict';
import {installDOM} from './objects_dom_stub.mjs';
import {askWindow, total} from '../static/tabletop/reaction-window.js';
import {adopt, createReactions} from '../static/tabletop/reactions.js';

const text = node => node.nodeType === 3 ? node.textContent : (node.textContent || '') + (node.children || []).map(text).join('');
const answer = (id, more) => ({id, asks: `reaction:${id}`, feature_id: `ability.${id}`, name: id, does: `${id} helps.`, price: '', takes_reaction: false,
  ready: false, if_needed: false, held: null, opens: [], options: [{id, label: id}], usual: id, rules: `The rules of ${id}.`, ...more});
const row = (id, setting, takes_reaction = true) => ({id, name: id, when: 'When you are hit', takes_reaction, price: '', setting});

const shield = answer('shield', {takes_reaction: true, price: '2 Stamina'}), counter = answer('counter', {takes_reaction: true, price: '1 CP'});
const focus = answer('focus', {price: '1 Stamina'}), charm = answer('charm', {ready: true});

function ask(answers, {plan = null, changed = () => {}, cancel = null, ...more} = {}) {
  const document = installDOM('<body><dialog id="ttAsk"></dialog></body>'), dialog = document.querySelector('#ttAsk'), said = [];
  const window = askWindow(dialog, {trigger: 'A hits you', context: {reactor_id: 'me'}, choice: answers.length > 1 ? {} : null,
    window: {title: 'A hits you with a sword.', stakes: 'You lose 9 Hit Points.', hp: {now: 20, max: 30, after: 11}, step: 1, answers, turn: 3, ...more}},
  {faces: {}, plan, changed, cancel, done: given => said.push(given)});
  const button = name => dialog.querySelectorAll('button').find(node => text(node).includes(name));
  return {dialog, said, button, window, main: () => dialog.querySelector('[data-answer=USE]'), pick: id => dialog.querySelectorAll('button').find(node => node.dataset.key === id).click(),
    press: key => window.key({key, target: dialog, preventDefault() {}})};
}

test('one answer that takes the Reaction gives way to another, free ones are added, and the button repeats the whole price', () => {
  const h = ask([shield, counter, focus, charm]);
  assert.match(text(h.main()), /^Use charmReaction stays$/, 'nothing that costs is picked beforehand');
  h.pick('shield');
  h.pick('counter');
  h.pick('focus');
  assert.equal(h.main().hasAttribute('disabled'), false);
  assert.match(text(h.main()), /^Use counter and 2 moreYour Reaction, 1 CP and 1 Stamina$/);
  h.main().click();
  assert.deepEqual(h.said, [{selection: 'USE', option_ids: ['counter', 'focus', 'charm']}]);
});

test('an answer names the trigger it has in the fighter\'s own rules', () => {
  const h = ask([shield, focus], {plan: {all: true, each: {}, by_itself: [], choices: [{...row('ability.shield', 'ask'), when: 'An enemy within 30 feet attacks'}]}});
  assert.match(text(h.dialog), /Trigger: An enemy within 30 feet attacks/);
});

test('a pass spends nothing and can hold until the turn', () => {
  const h = ask([shield, focus]);
  h.button('Spend nothing').click();
  h.button('until my turn').click();
  assert.deepEqual(h.said, [{selection: 'DECLINE'}, {selection: 'DECLINE', quiet: {turn: 3, abilities: ['ability.shield', 'ability.focus']}}]);
});

test('a single answer takes one press and sends no options', () => {
  const h = ask([shield]);
  assert.match(text(h.main()), /^Use shieldYour Reaction and 2 Stamina$/);
  h.press('Enter');
  assert.deepEqual(h.said, [{selection: 'USE'}]);
});

test('the number keys pick in the order of the window, and Enter without a pick sends nothing', () => {
  const h = ask([shield, focus]);
  h.press('Enter');
  assert.deepEqual(h.said, []);
  h.press('2');
  h.press('Enter');
  assert.deepEqual(h.said, [{selection: 'USE', option_ids: ['focus']}]);
});

test('an answer that another one opens stands under it, and is sent only together with it', () => {
  const h = ask([{...shield, opens: ['focus']}, focus]);
  assert.equal(h.dialog.querySelector('[data-key=focus]'), null);
  h.pick('shield');
  h.pick('focus');
  h.main().click();
  assert.deepEqual(h.said.pop().option_ids, ['shield', 'focus']);
  h.pick('shield');
  assert.ok(h.main().hasAttribute('disabled'), 'without its opener nothing is left to use');
});

test('the amount of an answer is picked in the window and priced there', () => {
  const pool = answer('pool', {price: '1 Stamina', held: 4, usual: 'pool:1', options: [1, 2].map(n => ({id: `pool:${n}`, label: `${n}`, price: `${n} Stamina`}))});
  const h = ask([pool, shield]);
  h.pick('pool');
  h.pick('pool:2');
  assert.match(text(h.main()), /2 Stamina\. Reaction stays$/);
  h.main().click();
  assert.deepEqual(h.said, [{selection: 'USE', option_ids: ['pool:2']}]);
});

test('the setting of an answer can be changed inside the question without answering it', () => {
  const plan = {all: 'ask', each: {}, by_itself: [], choices: [row('ability.shield', 'ask'), row('ability.focus', 'ask', false)]};
  let changed = 0;
  const h = ask([shield, focus], {plan, changed: () => changed++});
  h.pick('i shield');
  h.dialog.querySelector('[data-v=auto]').click();
  assert.deepEqual([plan.each, changed, h.said], [{'ability.shield': 'auto'}, 1, []]);
});

test('the window says what is still possible later, what cannot be used and why', () => {
  const h = ask([shield], {later: ['counter'], blocked: [['Parry', 'Needs a drawn sword']], to_act: 2});
  const said = text(h.dialog);
  for (const part of ['You lose 9 Hit Points.', 'If you pass: 11', '2 foes still to act', 'if you pass and it goes on: counter.', 'Parry: Needs a drawn sword']) assert.ok(said.includes(part), part);
  assert.equal(h.dialog.querySelector('[aria-current=step]').children[0].textContent, 'Hit');
  assert.equal(h.button('Cancel ability'), undefined);
});

test('prices of one pool are added up', () => assert.equal(total(['2 Stamina + 1 CP', '1 Stamina', '', null]), '3 Stamina and 1 CP'));

test('the list sets one reaction, one half or all, and follows what another window set', () => {
  installDOM('<body></body>');
  const plan = {all: 'ask', each: {}, by_itself: [], choices: [row('a', 'ask'), row('b', 'ask'), row('c', 'ask', false)]};
  let saves = 0;
  const list = createReactions(plan, {save: () => saves++, rules: () => 'Printed rules.'});
  const set = (label, value) => list.node.querySelectorAll('.rx-set').find(node => node.getAttribute('aria-label').startsWith(`${label}:`))
    .querySelector(`[data-v=${value}]`).click();
  const settings = () => plan.choices.map(one => one.setting);
  set('b', 'off');
  assert.deepEqual(plan.each, {b: 'off'});
  set('Takes your Reaction', 'auto');
  assert.deepEqual([settings(), plan.each], [['auto', 'auto', 'ask'], {a: 'auto', b: 'auto'}]);
  set('All reactions', 'off');
  assert.deepEqual([plan.all, plan.each, saves], ['off', {}, 3]);
  adopt(plan, {all: 'ask', each: {c: 'auto'}});
  list.draw(['a']);
  assert.deepEqual(settings(), ['ask', 'ask', 'auto']);
  assert.match(text(list.node), /Quiet until your turn/);
  list.node.querySelector('h3 button').click();
  assert.equal(list.node.querySelectorAll('li').length, 1, 'a folded half keeps only its heading');
  assert.equal(list.find('b'), 1);
  assert.equal(list.node.querySelectorAll('li').length, 1, 'a search looks into a folded half too');
});

test('the sheet away from the table shows its reactions in its own section', async () => {
  installDOM('<body></body>');
  const {createFight} = await import('../static/tabletop/character-sheet.js');
  const view = createFight({buttons: [], reaction_plan: {all: 'ask', each: {}, by_itself: [], choices: [row('shield', 'ask')]}}, {press() {}, presets: {}, saveReactions() {}});
  assert.match(text(view.fight), /shield/);
});

test('the name of an ability with several ways answers to hover like the ways themselves', async () => {
  installDOM('<body></body>');
  const {createFight} = await import('../static/tabletop/character-sheet.js');
  const way = name => ({id: name, label: `Shove: ${name}`, group: 'actions', economy: 'ACTION', detail: {}});
  const view = createFight({buttons: [way('Prone'), way('Push')], reaction_plan: {choices: []}}, {press() {}, presets: {}, saveReactions() {}});
  const head = view.fight.querySelector('.entry-head');
  assert.match(text(head), /^Shove/);
  assert.equal(head.dataset.tipFrom, 'tipText');
});

test('the window says what the ability it answers does, and the ability and every answer have a hover card', () => {
  const h = ask([shield], {cause: {name: 'Drying Line', does: 'The watcher gains Truesight.', text: 'Cost: 5 Nectar.\nThe watcher gains Truesight.', card: null}});
  const cause = h.dialog.querySelector('.cause');
  assert.match(text(cause), /^Drying Line: The watcher gains Truesight\./);
  assert.equal(cause.querySelector('p').dataset.tipFrom, 'tipText');
  assert.equal(h.dialog.querySelector('.pick').dataset.tipFrom, 'tipText');
  cause.querySelector('.more').click();
  assert.match(text(h.dialog.querySelector('.cause .detail')), /5 Nectar/, 'a press opens all of it where nothing hovers');
});
