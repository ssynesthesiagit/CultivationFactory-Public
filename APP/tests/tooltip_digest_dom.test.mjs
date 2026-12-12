// SOL192: the compact Armor Class card rendered through renderTipCard.
// (Runtime ability-card digests were superseded by player_card in 9831157c87; those cases are retired.)
// Run: node --test APP/tests/tooltip_digest_dom.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {renderTipCard} from '../static/tabletop/rules.js';
import TianxiaSheetViewModel from '../static/sheet_view_model.js';

class Node {
  constructor(tag) { this.tagName = tag; this.children = []; this.attributes = {}; this.dataset = {}; this.style = {};
    this.className = ''; this.listeners = {}; this.hidden = false;
    this.classList = {add: c => { if (!this.className.split(' ').includes(c)) this.className = `${this.className} ${c}`.trim(); },
      remove: c => { this.className = this.className.split(' ').filter(x => x !== c).join(' '); }}; }
  get nodeType() { return 1; }
  append(...kids) { for (const kid of kids) { if (typeof kid === 'object') kid.parentElement = this; this.children.push(kid); } }
  appendChild(kid) { this.append(kid); return kid; }
  replaceChildren(...kids) { this.children = []; this.append(...kids); }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  getAttribute(k) { return this.attributes[k] ?? null; }
  hasAttribute(k) { return k in this.attributes; }
  removeAttribute(k) { delete this.attributes[k]; }
  addEventListener(k, fn) { (this.listeners[k] ||= []).push(fn); }
  removeEventListener() {}
  set textContent(v) { this.children = [String(v)]; }
  get textContent() { return this.children.map(k => typeof k === 'object' ? k.textContent : k).join(''); }
  matches(s) { return s === '[data-tip]' ? 'tip' in this.dataset : false; }
  closest(s) { return this.matches(s) ? this : this.parentElement?.closest?.(s) || null; }
  contains(k) { return k === this || this.children.some(c => typeof c === 'object' && c.contains(k)); }
  querySelectorAll(s) { return this.children.filter(k => typeof k === 'object').flatMap(k => [...(k.matches(s) ? [k] : []), ...k.querySelectorAll(s)]); }
  all(cls) { return this.children.filter(k => typeof k === 'object').flatMap(k => [...(String(k.className).split(' ').includes(cls) ? [k] : []), ...k.all(cls)]); }
  getBoundingClientRect() { return {left: 10, top: 10, right: 200, bottom: 40, width: 190, height: 30}; }
}
const doc = {createElement: tag => new Node(tag), createTextNode: text => String(text)};
// Visible text: a closed <details> shows only its summary.
const visible = node => typeof node !== 'object' ? node
  : node.tagName === 'details' && !node.hasAttribute('open')
    ? visible(node.children.find(k => k.tagName === 'summary'))
    : node.children.map(visible).join('');

test('Armor Class card: one equation first, the full calculation under an expander', () => {
  const breakdown = {effective_value: 12, formula_trace: {root: {op: 'add', value: 12, terms: [{op: 'constant', value: 10}, {op: 'ability_modifier', ability: 'DEX', value: 2}]}},
    combat_terms: [{source: 'unarmored calculation', value: 12}], conditional_note: 'Qi Armor: +3 AC while it is active.'};
  const model = TianxiaSheetViewModel.armorCard(breakdown, {armor_class: 17, armor_base: 12, armor_modifiers: [{source: 'Shield spell', value: 5}]});
  assert.equal(model.headline, 'AC 17 = 10 + 2 Dex + 5 Shield spell (this fight).');
  assert.equal(model.lines[0], 'Only sometimes: Qi Armor: +3 AC while it is active.');
  const text = visible(renderTipCard(doc, model));
  assert.match(text, /Full calculation/);
  assert.doesNotMatch(text, /Use one base calculation/);       // the long explanation is collapsed
  assert.match(model.full.text, /Use one base calculation/);    // but kept, complete
  const sheetOnly = TianxiaSheetViewModel.armorCard(breakdown, null);
  assert.equal(sheetOnly.headline, 'AC 12 = 10 + 2 Dex.');
  const unexplained = TianxiaSheetViewModel.armorCard(breakdown, {armor_class: 19, armor_modifiers: [{source: 'Shield spell', value: 5}]});
  assert.equal(unexplained.headline, 'AC 19 = 10 + 2 Dex + 5 Shield spell (this fight) + 2 other active defenses.');
});
