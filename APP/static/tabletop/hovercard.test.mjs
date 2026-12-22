// node --test APP/static/tabletop/hovercard.test.mjs
// The shared hover card.
//
// This is the regression for that report, at the level it showed. The card used to be painted with
// pointer-events: none and given no height limit, so a long zone card (Darkness and its four riders, then a Court)
// ran off the bottom of the screen and the pointer could never reach it: no scrolling, no selecting, and moving
// towards it closed it. The tests below pin each of those four things, on the real hovercard.js and the real CSS.
//
// No browser: a small DOM double stands in for layout (getBoundingClientRect from the placed left/top and the
// card's size) and a fake clock drives the grace period, so nothing here waits on a real timer.
import test from 'node:test';
import assert from 'node:assert/strict';
import {GRACE_MS, HOVER_OPEN_DELAY_MS, bindTipTargets, createHoverCard, place} from './hovercard.js?v=tipdelay-1';

// ----------------------------------------------------------------- the DOM double
class FakeElement {
  constructor(tag = 'div') {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.parentNode = null;
    this.attributes = {};
    this.style = {};
    this.listeners = [];
    this.textContent = '';
    this.hidden = false;
    this.className = '';
    this.offsetWidth = 0;
    this.offsetHeight = 0;
    this.rect = null;                 // set directly to fake a trigger's place on screen
    this.contentHeight = 0;           // how tall the text INSIDE a scroll box is, so overflow can be modelled
    this._scrollTop = 0;
    const attributes = this.attributes;
    // The real DOM reflects dataset writes to data-* attributes, and closest("[data-tip]") reads the attribute.
    // Reflect both ways so a test can use the same `el.dataset.tip = ...` the sheet's h() helper uses.
    const data = {};
    this.dataset = new Proxy(data, {
      get: (store, key) => store[key],
      set: (store, key, value) => { store[key] = String(value); attributes[`data-${key.replace(/[A-Z]/g, c => `-${c.toLowerCase()}`)}`] = String(value); return true; },
      has: (store, key) => key in store,
    });
  }
  get offsetParent() { return this.parentNode; }
  // A real scroll box: it reports how tall its content is, and scrollTop only moves between the top and the bottom.
  // Modelling that is what lets a test say "the wheel scrolled the long text", not just "the wheel was cancelled".
  get clientHeight() { return this.offsetHeight; }
  get scrollHeight() { return Math.max(this.offsetHeight, this.contentHeight); }
  get scrollTop() { return this._scrollTop; }
  set scrollTop(value) {
    const room = Math.max(0, this.scrollHeight - this.clientHeight);
    this._scrollTop = Math.min(Math.max(0, Number(value) || 0), room);
  }
  getBoundingClientRect() {
    if (this.rect) return this.rect;
    const left = parseFloat(this.style.left) || 0;
    const top = parseFloat(this.style.top) || 0;
    return {left, top, right: left + this.offsetWidth, bottom: top + this.offsetHeight,
            width: this.offsetWidth, height: this.offsetHeight};
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name.startsWith('data-')) this.dataset[name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = String(value);
  }
  getAttribute(name) { return name in this.attributes ? this.attributes[name] : null; }
  hasAttribute(name) { return name in this.attributes; }
  removeAttribute(name) { delete this.attributes[name]; }
  appendChild(node) { node.parentNode = this; this.children.push(node); return node; }
  contains(other) {
    for (let node = other; node; node = node.parentNode) if (node === this) return true;
    return false;
  }
  replaceChildren(...nodes) {
    for (const child of this.children) child.parentNode = null;
    this.children = [];
    for (const node of nodes) this.appendChild(node);
  }
  closest(selector) {
    for (let node = this; node; node = node.parentNode) {
      const tag = selector.replace(/^\[|\]$/g, '').split('=')[0].replace(/[\[\]]/g, '');
      if (node.hasAttribute(tag)) return node;
      if (node.tagName === selector.toUpperCase()) return node;
    }
    return null;
  }
  addEventListener(type, fn, options) {
    const capture = options === true || (options && typeof options === 'object' && Boolean(options.capture));
    this.listeners.push({type, fn, capture});
  }
  removeEventListener(type, fn, options) {
    const capture = options === true || (options && typeof options === 'object' && Boolean(options.capture));
    this.listeners = this.listeners.filter(row => !(row.type === type && row.fn === fn && row.capture === capture));
  }
  // Walk root -> target (capture) then target -> root, like the browser, so a document-level capture
  // listener registered by the card really does see an event aimed at the card.
  fire(type, detail = {}) {
    const path = [];
    for (let node = this; node; node = node.parentNode) path.unshift(node);
    const event = {type, target: this, defaultPrevented: false, propagationStopped: false,
                   preventDefault() { this.defaultPrevented = true; }, stopPropagation() { this.propagationStopped = true; },
                   ...detail};
    for (const node of path) {
      if (event.propagationStopped) break;
      for (const row of node.listeners.filter(r => r.type === type && r.capture)) row.fn.call(node, event);
    }
    for (const node of [...path].reverse()) {
      if (event.propagationStopped) break;
      for (const row of node.listeners.filter(r => r.type === type && !r.capture)) row.fn.call(node, event);
    }
    return event;
  }
}

function makeDoc() {
  const doc = new FakeElement('#document');
  doc.body = new FakeElement('body');
  doc.documentElement = doc;
  doc.createElement = tag => new FakeElement(tag);
  doc.body.parentNode = doc;
  doc.appendChild(doc.body);
  return doc;
}

function fakeClock() {
  let now = 0;
  let nextId = 1;
  const jobs = new Map();
  return {
    setTimer(fn, ms) { const id = nextId++; jobs.set(id, {fn, at: now + (ms || 0)}); return id; },
    clearTimer(id) { jobs.delete(id); },
    advance(ms) { now += ms; for (const [id, job] of [...jobs]) if (job.at <= now) { jobs.delete(id); job.fn(); } },
    get pending() { return jobs.size; },
  };
}

// A card that is 240x300 sitting where the code put it, on a 1200x800 window.
function harness({width = 240, height = 300} = {}) {
  const doc = makeDoc();
  const clock = fakeClock();
  const win = {innerWidth: 1200, innerHeight: 800};
  const card = createHoverCard({doc, win, setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  card.node.offsetWidth = width;
  card.node.offsetHeight = height;
  return {doc, clock, win, card};
}

test('800x900 card is measured at its eventual width before avoiding the action button', () => {
  const {card, win, doc, clock} = harness({width: 380, height: 336});
  win.innerWidth = 800; win.innerHeight = 900;
  // Browser fixed-position auto width shrinks against the right viewport edge. A previous
  // card left here makes the next measurement narrow, but moving it left lets it grow.
  card.node.style.left = '600px';
  Object.defineProperty(card.node, 'offsetWidth', {configurable: true, get() {
    return this.style.width && this.style.width !== 'auto'
      ? Number.parseFloat(this.style.width)
      : Math.min(380, 800 - (Number.parseFloat(this.style.left) || 0));
  }});
  const trigger = new FakeElement('button');
  trigger.rect = {left: 502, top: 831, right: 634, bottom: 891, width: 132, height: 60};
  trigger.dataset.tip = 'Rules';
  doc.body.appendChild(trigger);
  bindTipTargets(card, doc, {setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  trigger.fire('pointerover');
  clock.advance(HOVER_OPEN_DELAY_MS);
  assert.equal(card.isOpen, true);
  const r = card.node.getBoundingClientRect(), b = trigger.rect;
  assert.equal(r.width, 380);
  assert.ok(r.right <= b.left || r.left >= b.right || r.bottom <= b.top || r.top >= b.bottom,
    `card ${JSON.stringify(r)} covers its action button`);
});

test('expanding a visible card repositions it away from its trigger', () => {
  const doc = makeDoc();
  let observer;
  const win = {innerWidth: 800, innerHeight: 900, ResizeObserver: class {
    constructor(callback) { this.callback = callback; observer = this; }
    observe(node) { this.node = node; }
    disconnect() { this.node = null; }
  }};
  const card = createHoverCard({doc, win});
  card.node.offsetWidth = 380;
  card.node.offsetHeight = 280;
  const trigger = new FakeElement('button');
  trigger.rect = {left: 502, top: 831, right: 634, bottom: 891, width: 132, height: 60};
  card.open({trigger, anchor: {x: 568, y: 891}});
  assert.equal(observer.node, card.node);
  card.node.offsetHeight = 337;
  observer.callback();
  const r = card.node.getBoundingClientRect(), b = trigger.rect;
  assert.ok(r.right <= b.left || r.left >= b.right || r.bottom <= b.top || r.top >= b.bottom,
    `expanded card ${JSON.stringify(r)} covers its action button`);
  card.close();
  assert.equal(observer.node, null);
});

// ----------------------------------------------------------------- 2. placement
test('place() puts the card beside the trigger, never on it, and never off the window', () => {
  const view = {width: 1200, height: 800};
  const size = {width: 240, height: 300};
  // Trigger in the middle of the screen: the card must not overlap it in any of the sides it tries.
  const avoid = {left: 500, top: 400, right: 580, bottom: 440};
  const spot = place({anchor: {x: 540, y: 440}, avoid, size, view});
  const box = {left: spot.left, top: spot.top, right: spot.left + 240, bottom: spot.top + 300};
  const covers = box.left < avoid.right && box.right > avoid.left && box.top < avoid.bottom && box.bottom > avoid.top;
  assert.equal(covers, false, 'the card must not cover the thing the pointer is on');
  assert.ok(box.left >= 8 && box.top >= 8 && box.right <= 1200 - 8 && box.bottom <= 800 - 8, 'the card stays on screen');

  // A trigger hard against the bottom-right: the card is flipped up and left rather than pushed off screen.
  const corner = {left: 1150, top: 760, right: 1190, bottom: 795};
  const flipped = place({anchor: {x: 1170, y: 760}, avoid: corner, size, view});
  assert.ok(flipped.top + 300 <= 800 - 8, 'a card near the bottom fits on screen');
  assert.ok(flipped.left >= 8, 'a card near the right edge fits on screen');

  // On a phone a full-height rules card cannot fit beside the action button.
  // It must shrink and scroll above the button, rather than cover a touch in progress.
  const phone = harness({width: 374, height: 828});
  phone.win.innerWidth = 390;
  phone.win.innerHeight = 844;
  const button = new FakeElement('button');
  button.rect = {left: 120, top: 700, right: 260, bottom: 740, width: 140, height: 40};
  phone.card.open({trigger: button, anchor: {x: 190, y: 740}, build: node => { node.contentHeight = 1500; }});
  assert.equal(phone.card.node.style.maxHeight, '678px', 'long phone help leaves the trigger clear');
  assert.equal(phone.card.node.style.overflowY, 'auto', 'the remaining rules stay scrollable');
});

// ----------------------------------------------------------------- 3. the grace period
test('the card survives the pointer leaving the trigger for the grace period, then closes', () => {
  const {clock, card} = harness();
  const trigger = new FakeElement('button');
  trigger.rect = {left: 100, top: 100, right: 180, bottom: 140, width: 80, height: 40};
  card.open({trigger, anchor: {x: 140, y: 100}, build: node => { node.textContent = 'Darkness'; }});
  assert.equal(card.isOpen, true, 'the card is up while the pointer is on the trigger');

  trigger.fire('pointerleave', {clientX: 90, clientY: 90});   // stepping off towards the card
  assert.equal(card.isOpen, true, 'leaving the trigger does not close the card straight away');
  clock.advance(GRACE_MS - 1);
  assert.equal(card.isOpen, true, 'still up just before the grace period ends');
  clock.advance(1);
  assert.equal(card.isOpen, false, 'the card closes once the pointer has been gone for the grace period');
});

// ----------------------------------------------------------------- 5. the wheel
test('the wheel scrolls the long card itself, and never reaches the map underneath it', () => {
  const {card} = harness();
  card.node.contentHeight = 900;   // 900px of rules in a 300px card: there is something to scroll
  card.open({build: node => { node.textContent = 'Darkness'; }});
  // The map's wheel handler zooms; if the event escaped the card the map would zoom under the pointer.
  assert.equal(card.node.listeners.filter(r => r.type === 'wheel').length, 1, 'the card owns the wheel while it is open');

  // This is the owner's actual request: hover, wait, move onto the card, and roll the wheel down the text.
  card.node.fire('wheel', {deltaY: 120});
  assert.equal(card.node.scrollTop, 120, 'the wheel scrolls the card down by its own amount');
  card.node.fire('wheel', {deltaY: -60});
  assert.equal(card.node.scrollTop, 60, 'and back up again');
  // Reaching the end stops there instead of carrying on into the map (overscroll-behavior: contain).
  card.node.fire('wheel', {deltaY: 5000});
  assert.equal(card.node.scrollTop, 600, 'the card stops at the end of its own text, it does not run off');
  // The owner asked for the MIDDLE mouse wheel specifically; a wheel event carries the button that rolled it.
  card.node.scrollTop = 0;
  card.node.fire('wheel', {deltaY: 100, button: 1});
  assert.equal(card.node.scrollTop, 100, 'the middle mouse wheel scrolls the card too');
  // Firefox counts a notch in LINES rather than pixels, and a line is not a fraction of a pixel.
  card.node.scrollTop = 0;
  card.node.fire('wheel', {deltaY: 3, deltaMode: 1});
  assert.equal(card.node.scrollTop, 48, 'a wheel measured in lines moves the card by whole lines');

  const event = card.node.fire('wheel', {deltaY: 30});
  assert.equal(event.defaultPrevented, true, 'the wheel is consumed: the page must not scroll behind the card');
  assert.equal(event.propagationStopped, true, 'the wheel never reaches the map zoom handler');
});

test('a middle-button press on the card does not start the browser autoscroll', () => {
  // The card scrolls its own wheel, so the browser's middle-drag autoscroll (which would scroll the same box a
  // second way, or paste) is stopped here on purpose.
  const {card} = harness();
  card.open({build: node => { node.textContent = 'Darkness'; }});
  const event = card.node.fire('mousedown', {button: 1});
  assert.equal(event.defaultPrevented, true, 'middle-click autoscroll/paste is suppressed on the card');
});

test('a press somewhere else closes the card, but a press on the card does not', () => {
  const {doc, card} = harness();
  card.open({build: node => { node.textContent = 'Darkness'; }});
  const box = card.node.getBoundingClientRect();
  doc.fire('pointerdown', {clientX: box.left + 10, clientY: box.top + 10});
  assert.equal(card.isOpen, true, 'pressing on the card is not a dismiss');
  doc.fire('pointerdown', {clientX: 900, clientY: 700});
  assert.equal(card.isOpen, false, 'pressing elsewhere dismisses the card');
});

// ----------------------------------------------------------------- 8. the binder
test('stat breakdown click and keyboard opt in to the same single hover card', () => {
  const doc = makeDoc();
  const clock = fakeClock();
  const card = createHoverCard({doc, win: {innerWidth: 1200, innerHeight: 800},
    setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  bindTipTargets(card, doc, {setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  const stat = doc.createElement('button');
  stat.dataset.tip = 'AC: 10 base + 2 Dexterity = 12';
  stat.rect = {left: 20, top: 30, right: 120, bottom: 54, width: 100, height: 24};
  doc.body.appendChild(stat);
  stat.fire('click');
  assert.equal(card.isOpen, false, 'existing rows do not acquire click behavior');
  stat.setAttribute('data-tip-click', '');
  stat.fire('click');
  assert.equal(card.node.textContent, stat.dataset.tip);
  card.close();
  stat.fire('keydown', {key: 'Enter'});
  assert.equal(card.isOpen, true);
  assert.equal(stat.getAttribute('title'), null);
});
test('a condition pill or sheet row opens the shared card, and points at it while it is open', () => {
  const doc = makeDoc();
  const clock = fakeClock();
  const card = createHoverCard({doc, win: {innerWidth: 1200, innerHeight: 800},
                               setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  bindTipTargets(card, doc, {delay: 0, setTimer: clock.setTimer, clearTimer: clock.clearTimer});

  const pill = doc.createElement('span');
  pill.dataset.tip = 'Blinded: you cannot see, and you automatically fail any check that needs sight.';
  pill.rect = {left: 20, top: 30, right: 120, bottom: 54, width: 100, height: 24};
  doc.body.appendChild(pill);

  pill.fire('pointerover', {});
  clock.advance(1);
  assert.equal(card.isOpen, true, 'hovering a pill opens the shared card');
  assert.equal(card.node.textContent, 'Blinded: you cannot see, and you automatically fail any check that needs sight.');
  assert.equal(pill.getAttribute('aria-describedby'), card.node.id,
               'while the card is up, the pill points at it, so a screen reader reads the same words');
  assert.equal(pill.getAttribute('title'), null, 'no native tooltip is left to double up with the card');

  card.close();
  assert.equal(pill.getAttribute('aria-describedby'), null, 'closing the card removes the pointer again');
});

test('pointer hover waits half a second, leaving cancels, and keyboard focus opens immediately', () => {
  const {doc, clock, card} = harness();
  bindTipTargets(card, doc, {setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  const row = doc.createElement('button');
  row.dataset.tip = 'A delayed hover card';
  doc.body.appendChild(row);

  row.fire('pointerover');
  clock.advance(HOVER_OPEN_DELAY_MS - 1);
  assert.equal(card.isOpen, false, 'pointer hover does not open before 500 ms');
  clock.advance(1);
  assert.equal(card.isOpen, true, 'pointer hover opens at 500 ms');
  card.close();

  row.fire('pointerover');
  row.fire('pointerout', {relatedTarget: doc.body});
  clock.advance(HOVER_OPEN_DELAY_MS);
  assert.equal(card.isOpen, false, 'leaving before the delay cancels the pending card');

  row.fire('focusin');
  assert.equal(card.isOpen, true, 'keyboard focus opens without the pointer delay');
});

test('Escape cancels a pending delegated open from another row', () => {
  const {doc, clock, card} = harness();
  bindTipTargets(card, doc, {setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  const rowA = doc.createElement('button');
  rowA.dataset.tip = 'Action A';
  const rowB = doc.createElement('button');
  rowB.dataset.tip = 'Action B';
  doc.body.appendChild(rowA);
  doc.body.appendChild(rowB);

  rowA.fire('focusin');
  assert.equal(card.trigger, rowA, 'A is open before the second row is hovered');
  rowB.fire('pointerover');
  assert.equal(clock.pending, 1, 'B has a delegated open waiting');
  doc.fire('keydown', {key: 'Escape'});
  assert.equal(card.isOpen, false, 'Escape dismisses A');
  clock.advance(HOVER_OPEN_DELAY_MS + 1);
  assert.equal(card.isOpen, false, 'the pending hover cannot reopen a card after dismissal');
});

test('a pill with no hover text opens nothing', () => {
  const doc = makeDoc();
  const clock = fakeClock();
  const card = createHoverCard({doc, win: {innerWidth: 1200, innerHeight: 800},
                               setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  bindTipTargets(card, doc, {delay: 0, setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  const bare = doc.createElement('span');
  bare.rect = {left: 0, top: 0, right: 10, bottom: 10, width: 10, height: 10};
  doc.body.appendChild(bare);
  bare.fire('pointerover', {});
  clock.advance(1);
  assert.equal(card.isOpen, false, 'nothing to say means no card');
});

// ----------------------------------------------------------------- 9. the helpers
test('departing a pending row cancels its open (delay=30, existing card=true)', () => {
  const {doc, clock, card} = harness();
  bindTipTargets(card, doc, {delay: 30, setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  const previous = doc.createElement('button');
  previous.dataset.tip = 'Previous action';
  doc.body.appendChild(previous);
  previous.fire('focusin');
  const row = doc.createElement('button');
  row.dataset.tip = 'Departed action';
  doc.body.appendChild(row);
  row.fire('pointerover');
  row.fire('pointerout', {relatedTarget: doc.body});
  assert.equal(clock.pending, 0, 'departure cancels the open even before this row is displayed');
  clock.advance(30 + 1);
  assert.equal(card.isOpen, true);
  assert.equal(card.trigger, previous);
});

for (const change of ['replace', 'remove tip']) {
  test(`a render cannot open an obsolete pending row: ${change}`, () => {
    const {doc, clock, card} = harness();
    const root = doc.createElement('section');
    doc.body.appendChild(root);
    bindTipTargets(card, root, {setTimer: clock.setTimer, clearTimer: clock.clearTimer});
    const row = doc.createElement('button');
    row.dataset.tip = 'Old action';
    root.appendChild(row);
    row.fire('pointerover');
    if (change === 'remove tip') row.removeAttribute('data-tip');
    else {
      root.replaceChildren();
      if (change === 'move outside root') doc.body.appendChild(row);
      if (change === 'replace') {
        const replacement = doc.createElement('button');
        replacement.dataset.tip = 'Replacement action';
        root.appendChild(replacement);
      }
    }
    clock.advance(HOVER_OPEN_DELAY_MS + 1);
    assert.equal(clock.pending, 0, 'the delayed callback has run before checking the obsolete row');
    assert.equal(card.isOpen, false, 'no pointerout is needed to reject an obsolete row');
    assert.equal(row.getAttribute('aria-describedby'), null);
  });
}

test('moving between children preserves the pending row and its original open delay', () => {
  const {doc, clock, card} = harness();
  bindTipTargets(card, doc, {delay: 30, setTimer: clock.setTimer, clearTimer: clock.clearTimer});
  const row = doc.createElement('button');
  row.dataset.tip = 'Action with two child labels';
  doc.body.appendChild(row);
  const first = row.appendChild(doc.createElement('span'));
  const second = row.appendChild(doc.createElement('span'));
  first.fire('pointerover');
  clock.advance(20);
  first.fire('pointerout', {relatedTarget: second});
  second.fire('pointerover', {relatedTarget: first});
  clock.advance(10);
  assert.equal(card.trigger, row, 'child transitions neither cancel nor restart the delay');
});

for (const next of ['another row', 'empty row', 'current card', 'keyboard focus']) {
  test(`a pending row is superseded by ${next}`, () => {
    const {doc, clock, card} = harness();
    const {show} = bindTipTargets(card, doc, {delay: 0, setTimer: clock.setTimer, clearTimer: clock.clearTimer});
    const old = doc.createElement('button');
    old.dataset.tip = 'Obsolete action';
    doc.body.appendChild(old);
    const target = doc.createElement('button');
    target.dataset.tip = next === 'empty row' ? '' : 'Current action';
    doc.body.appendChild(target);
    if (next === 'current card') show(target);
    old.fire('pointerover');
    target.fire(next === 'keyboard focus' ? 'focusin' : 'pointerover');
    clock.advance(1);
    assert.equal(card.isOpen, next !== 'empty row');
    assert.equal(card.trigger, next === 'empty row' ? null : target);
  });
}

// ----------------------------------------------------------------- 10. reaching the card
// The card used to be PLACED AGAIN every time the pointer reached it, so it walked out from under the pointer: a
// card opened at (154,114) moved to (174,134) as the pointer entered it at (160,120), and the pointer was outside
// again. A card you cannot keep your pointer on is a card you cannot scroll.
test('reaching the card does not move it: it is placed once, where it opened', () => {
  const {card, doc} = harness();
  const trigger = new FakeElement('button');
  trigger.rect = {left: 100, top: 100, right: 180, bottom: 140, width: 80, height: 40};
  card.open({trigger, anchor: {x: 140, y: 100}, avoid: {left: 100, top: 100, right: 180, bottom: 140},
             build: node => { node.textContent = 'Darkness'; }});
  const where = `${card.node.style.left},${card.node.style.top}`;
  const box = card.node.getBoundingClientRect();

  // The pointer walks off the trigger, across the gap, and onto the card. The document's capture handler sees every
  // one of those moves before the card's own handlers do, which is exactly how it used to re-place the card.
  for (const point of [{x: 160, y: 120},                                     // entering the card
                       {x: (180 + box.left) / 2, y: 120},                   // the gap between trigger and card
                       {x: box.left + 10, y: box.top + 10},                 // on the card
                       {x: box.left + box.width / 2, y: box.top + 40}]) {   // reading / scrolling it
    doc.fire('pointermove', {clientX: point.x, clientY: point.y});
    card.node.fire('pointerenter', {clientX: point.x, clientY: point.y});
    card.node.fire('pointermove', {clientX: point.x, clientY: point.y});
    assert.equal(`${card.node.style.left},${card.node.style.top}`, where,
                 `the card must not slide while the pointer travels to ${point.x},${point.y}`);
  }
  // And the pointer is still on the card it reached, which is the whole point of the owner's request.
  assert.equal(card.ownsPointer({x: box.left + box.width / 2, y: box.top + 40}), true,
               'the card is still under the pointer that reached it');
});

test('a map square card still follows the pointer between squares, but freezes once the pointer is on it', () => {
  // bridge: "card" (the map's zone card) is triggered by the pointer RESTING on a square, so moving to the next
  // square must move the card -- but not while the player is reading or scrolling the card itself.
  const {card} = harness();
  card.node.offsetHeight = 300;
  const open = (x, y) => card.open({bridge: 'card', anchor: {x, y}, avoid: {left: x - 32, top: y - 32, right: x + 32, bottom: y + 32},
                                    key: 'Darkness', build: node => { node.textContent = 'Darkness'; }});
  open(200, 200);
  const first = `${card.node.style.left},${card.node.style.top}`;
  open(600, 200);                     // the next square along: the same words, so the card is not rebuilt
  assert.notEqual(`${card.node.style.left},${card.node.style.top}`, first,
                  'a card for a square you moved to must move with you');
  const onCard = {x: parseFloat(card.node.style.left) + 5, y: parseFloat(card.node.style.top) + 5};
  const where = `${card.node.style.left},${card.node.style.top}`;
  open(onCard.x, onCard.y);           // the pointer is on the card: it must hold still
  assert.equal(`${card.node.style.left},${card.node.style.top}`, where, 'a card being read stays where it is');
});

// ----------------------------------------------------------------- 11. the bridge comes back
test('coming back onto the card cancels a close that was already armed', () => {
  // The card used to arm a close the moment the pointer left it and never take it back, so a player who stepped off
  // the trigger, found the gap, and stepped onto the card had the card shut in their face as they arrived.
  const {card, doc, clock} = harness();
  const trigger = new FakeElement('button');
  trigger.rect = {left: 100, top: 100, right: 180, bottom: 140, width: 80, height: 40};
  card.open({trigger, anchor: {x: 140, y: 100}, avoid: {left: 100, top: 100, right: 180, bottom: 140},
             build: node => { node.textContent = 'Darkness'; }});
  const box = card.node.getBoundingClientRect();

  doc.fire('pointermove', {clientX: 900, clientY: 700});    // away from both the trigger and the card
  assert.equal(clock.pending, 1, 'being off both arms the grace timer');
  doc.fire('pointermove', {clientX: box.left + 5, clientY: box.top + 5});   // back onto the card
  assert.equal(clock.pending, 0, 'coming back onto the card cancels the pending close');
  clock.advance(GRACE_MS * 5);
  assert.equal(card.isOpen, true, 'the card must not shut itself as the player arrives');
  // A pointer that stays away still dismisses it, so returning is not a way to keep a card up forever.
  doc.fire('pointermove', {clientX: 900, clientY: 700});
  clock.advance(GRACE_MS);
  assert.equal(card.isOpen, false, 'a pointer that stays away still dismisses the card');
});

test('every trigger on the map ends up with a card that is on screen and off the trigger', () => {
  // The property the bug was really about, swept over the whole window: a card is placed beside a trigger, clamped
  // into the window, and CHECKED AGAIN after the clamp, so no trigger anywhere can end up under the card. A card
  // that covers a token steals the click meant for the token.
  const view = {width: 1200, height: 800};
  const size = {width: 240, height: 300};
  for (let x = 4; x < view.width; x += 37) {
    for (let y = 4; y < view.height; y += 37) {
      const trigger = {left: x, top: y, right: x + 80, bottom: y + 40};
      const spot = place({anchor: {x: x + 40, y}, avoid: trigger, size, view});
      const box = {left: spot.left, top: spot.top, right: spot.left + size.width, bottom: spot.top + size.height};
      const where = `trigger at ${x},${y}`;
      assert.ok(box.left >= 8 && box.top >= 8 && box.right <= view.width - 8 && box.bottom <= view.height - 8,
                `the card stays on screen for a ${where}`);
      assert.ok(!(box.left < trigger.right && box.right > trigger.left && box.top < trigger.bottom && box.bottom > trigger.top),
                `the card must not cover a ${where}, even after it was clamped into the window`);
    }
  }
});
