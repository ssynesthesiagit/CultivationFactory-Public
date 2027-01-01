// A card must be reachable by Tab, and a card for something inside a window opens inside that window.
import test from 'node:test';
import assert from 'node:assert/strict';
import {h} from '../static/tabletop/dom.js';
import {createHoverCard} from '../static/tabletop/hovercard.js';

class Element {
  constructor(tag) { Object.assign(this, {tagName: tag, children: [], dataset: {}, attributes: {}, style: {}, classList: {add() {}, remove() {}}}); }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  getAttribute(k) { return this.attributes[k] ?? null; }
  hasAttribute(k) { return k in this.attributes; }
  removeAttribute(k) { delete this.attributes[k]; }
  addEventListener() {}
  removeEventListener() {}
  append(...kids) { for (const kid of kids.filter(k => typeof k === 'object')) { if (kid.parentNode) kid.parentNode.children = kid.parentNode.children.filter(k => k !== kid); kid.parentNode = kid.parentElement = this; this.children.push(kid); } }
  appendChild(kid) { this.append(kid); return kid; }
  matches(s) { return s.split(',').some(q => q === 'dialog[open]' ? this.tagName === 'dialog' && this.open : q === '[tabindex]' ? this.tabIndex !== undefined : q === this.tagName); }
  closest(s) { return this.matches(s) ? this : this.parentElement?.closest(s) || null; }
  querySelector(s) { return this.children.find(k => k.matches?.(s)) || null; }
  querySelectorAll() { return []; }
  contains(k) { return k === this || this.children.some(c => c.contains?.(k)); }
  getBoundingClientRect() { return {left: 10, top: 10, right: 110, bottom: 40, width: 100, height: 30}; }
}
const doc = new Element('#document');
doc.createElement = tag => new Element(tag);
doc.body = new Element('body');
globalThis.document = doc;

test('plain text with a card takes keyboard focus; a control, or text holding one, does not need to', () => {
  assert.equal(h('span', {title: 'How this number is made up'}, '= 13 base + 1').tabIndex, 0);
  assert.equal(h('button', {title: 'Roll'}, 'Roll').tabIndex, undefined);
  assert.equal(h('label', {title: 'Bring it to fights'}, h('input', {type: 'checkbox'})).tabIndex, undefined);
});

test('a card for something inside an open window is put in that window, and back on the page after', () => {
  const card = createHoverCard({doc, win: {innerWidth: 900, innerHeight: 700}});
  const window_ = new Element('dialog'), inside = new Element('span'), outside = new Element('span');
  window_.open = true; window_.append(inside); doc.body.append(window_, outside);
  card.open({trigger: inside});
  assert.equal(card.node.parentNode, window_);
  card.open({trigger: outside});
  assert.equal(card.node.parentNode, doc.body);
});
