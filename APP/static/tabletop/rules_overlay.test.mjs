// node --test APP/static/tabletop/rules_overlay.test.mjs
// The "Show rules on map" control, driven the way a player drives it (owner 2026-09-30,
// checklist 7): a real click on the real button, and a real Shift+R keypress, both handled by the
// real tabletop.js and mapeditor.js code -- not by calling the board directly, and not by reading
// the sources.  The pages below are loaded for real, so a handler that quietly stopped working
// (an empty body, a shortcut aimed at the wrong button) fails here instead of in a browser.
//
// No browser is needed and nothing is measured on screen: a small DOM stands in for it, and what
// is asserted is what the player ends up seeing -- frames, hatching and names drawn on the map --
// plus the button's pressed state and the choice kept in the browser.
import test from 'node:test';
import assert from 'node:assert/strict';

const HERE = import.meta.dirname;
const TABLETOP = `${HERE}/tabletop.js`;
const EDITOR = `${HERE}/mapeditor.js`;

// ---------------------------------------------------------------- a DOM small enough for node
// It is faithful where it matters to these tests: class lists, attributes, parent/child links and
// event listeners are real, so a listener the page registers is the one a dispatched event reaches.
// The canvas records instead of drawing, since no test here looks at pixels.
function stubStyle() {
  return {setProperty(name, value) { this[name] = value; }, getPropertyValue(name) { return this[name] ?? ''; }};
}

// A 2D context that accepts every drawing call and remembers none of them.  Unknown methods
// resolve to a no-op, so a page can draw whatever it likes without the stub having to know it.
function recordingContext() {
  const context = {
    createImageData: (width, height) => ({data: new Uint8ClampedArray(Math.max(1, width * height * 4)), width, height}),
    getImageData: (x, y, width, height) => ({data: new Uint8ClampedArray(Math.max(1, width * height * 4)), width, height}),
    putImageData() {},
    createLinearGradient: () => ({addColorStop() {}}),
    createRadialGradient: () => ({addColorStop() {}}),
    createPattern: () => ({}),
    measureText: () => ({width: 0}),
  };
  return new Proxy(context, {get: (target, key) => (key in target ? target[key] : () => {}), set: (target, key, value) => (target[key] = value, true)});
}

// One simple selector -- "div", ".tt-token-face", "#ttFeed" or "[data-x]" -- against one element.
function matchesSimple(node, selector) {
  if (selector.startsWith('.')) return node.classList.contains(selector.slice(1));
  if (selector.startsWith('#')) return node.getAttribute('id') === selector.slice(1);
  if (selector.startsWith('[')) {
    const [name, value] = selector.slice(1, -1).split('=');
    return value === undefined ? node.hasAttribute(name) : node.getAttribute(name) === value.replace(/^["']|["']$/g, '');
  }
  return node.tagName === selector.toUpperCase();
}

// Tags that stand on their own, with no closing tag, as in a real document.
const VOID_TAGS = new Set(['AREA', 'BASE', 'BR', 'COL', 'EMBED', 'HR', 'IMG', 'INPUT', 'LINK', 'META', 'SOURCE', 'TRACK', 'WBR']);

// Just enough HTML to build the fragments the pages assign to innerHTML -- board.js makes a
// token's face, name, badge and health bar that way.  Open and close tags, plain attributes and
// text are all that appear in those fragments, so anything richer is left as text rather than
// guessed at.  Comments and script/style bodies are skipped whole, as a browser would.
function parseHtml(html, make) {
  const root = new StubElement('#fragment');
  const stack = [root];
  const open = () => stack[stack.length - 1];
  const addText = text => { if (!text) return; const node = make('text'); node.tagName = '#TEXT'; node._text = text; open().appendChild(node); };
  let index = 0;
  const source = String(html);
  while (index < source.length) {
    const next = source.indexOf('<', index);
    if (next < 0) { addText(source.slice(index)); break; }
    addText(source.slice(index, next));
    if (source.startsWith('<!--', next)) { const end = source.indexOf('-->', next); index = end < 0 ? source.length : end + 3; continue; }
    if (source.startsWith('<!', next)) { const end = source.indexOf('>', next); index = end < 0 ? source.length : end + 1; continue; }
    const close = /^<\/([a-zA-Z][\w:-]*)/.exec(source.slice(next));
    if (close) {
      const tag = close[1].toUpperCase();
      const end = source.indexOf('>', next);
      index = end < 0 ? source.length : end + 1;
      // Close the nearest matching open tag, so stray closers cannot unbalance the tree.
      for (let depth = stack.length - 1; depth > 0; depth -= 1) {
        if (stack[depth].tagName === tag) { stack.length = depth; break; }
      }
      continue;
    }
    const openTag = /^<([a-zA-Z][\w:-]*)((?:\s+[^\s/>"'=]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'>]+))?)*)\s*(\/?)>/.exec(source.slice(next));
    if (!openTag) { addText('<'); index = next + 1; continue; }
    const [whole, tag, attributes, selfClosing] = openTag;
    index = next + whole.length;
    const node = make(tag);
    const attribute = /([^\s/>"'=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g;
    let found;
    while ((found = attribute.exec(attributes)) !== null) {
      const name = found[1];
      const value = found[2] ?? found[3] ?? found[4] ?? '';
      node.setAttribute(name, value);
      if (name === 'hidden') node.hidden = true;
    }
    open().appendChild(node);
    if (!selfClosing && !VOID_TAGS.has(node.tagName)) stack.push(node);
  }
  return root;
}

class StubElement {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.className = '';
    this._text = '';
    this.childNodes = [];
    this.parentNode = null;
    this.attributes = new Map();
    this.style = stubStyle();
    this.dataset = {};
    this.listeners = new Map();
    this.hidden = false;
    this.open = false;
    this.value = '';
    this.checked = false;
    this.width = 0;
    this.height = 0;
    this.offsetWidth = 180;
    this.offsetHeight = 90;
    this._context = null;
  }
  // Like the real DOM: textContent reads back the descendants, and writing it replaces them.
  get textContent() { return this.childNodes.length ? this.childNodes.map(child => child.textContent).join('') : this._text; }
  set textContent(value) { for (const child of [...this.childNodes]) this.removeChild(child); this._text = String(value); }
  // innerHTML replaces the children, as it does in a browser.  The markup is parsed just far
  // enough for a page to find the parts it built; nothing here is a full HTML implementation.
  get innerHTML() { return this._html || ''; }
  set innerHTML(value) {
    for (const child of [...this.childNodes]) this.removeChild(child);
    this._html = String(value);
    this._text = '';
    for (const child of [...parseHtml(this._html, tag => new StubElement(tag)).childNodes]) this.appendChild(child);
  }
  get children() { return this.childNodes; }
  get firstChild() { return this.childNodes[0] || null; }
  get lastChild() { return this.childNodes.at(-1) || null; }
  get classList() {
    const owner = this;
    const read = () => owner.className.split(/\s+/).filter(Boolean);
    const write = items => { owner.className = [...new Set(items)].join(' '); };
    return {
      add: (...names) => write([...read(), ...names]),
      remove: (...names) => write(read().filter(item => !names.includes(item))),
      contains: name => read().includes(name),
      toggle: (name, force) => {
        const items = read();
        const next = force === undefined ? !items.includes(name) : Boolean(force);
        write(next ? [...items, name] : items.filter(item => item !== name));
        return next;
      },
    };
  }
  appendChild(child) { if (child.parentNode) child.parentNode.removeChild(child); child.parentNode = this; this.childNodes.push(child); return child; }
  removeChild(child) {
    const at = this.childNodes.indexOf(child);
    if (at >= 0) this.childNodes.splice(at, 1);
    if (child.parentNode === this) child.parentNode = null;
    return child;
  }
  replaceChildren(...nodes) { for (const child of [...this.childNodes]) this.removeChild(child); for (const node of nodes) this.appendChild(node); }
  remove() { this.parentNode?.removeChild(this); }
  // The real DOM keeps setAttribute("class", ...) and className in step; the board paints its
  // SVG layers that way, so the stub has to as well or classList would never see an outline.
  setAttribute(name, value) { this.attributes.set(name, String(value)); if (name === 'class') this.className = String(value); }
  getAttribute(name) { return name === 'class' ? this.className : (this.attributes.has(name) ? this.attributes.get(name) : null); }
  hasAttribute(name) { return this.attributes.has(name); }
  removeAttribute(name) { this.attributes.delete(name); }
  toggleAttribute(name, force) { const on = force === undefined ? !this.attributes.has(name) : Boolean(force); on ? this.attributes.set(name, '') : this.attributes.delete(name); return on; }
  getBoundingClientRect() { return {left: 0, top: 0, right: 1280, bottom: 896, width: 1280, height: 896}; }
  getContext() { if (!this._context) this._context = recordingContext(); return this._context; }
  toDataURL() { return 'data:image/png;base64,stub'; }
  setPointerCapture() {}
  addEventListener(type, fn) { if (!this.listeners.has(type)) this.listeners.set(type, []); this.listeners.get(type).push(fn); }
  removeEventListener(type, fn) {
    const list = this.listeners.get(type);
    if (list) this.listeners.set(type, list.filter(entry => entry !== fn));
  }
  // closest answers tag lists, which is all the pages ask of it here ("input, select, textarea,
  // dialog" for the shortcut guard, ".tt-token" for hit-testing).  A button is not an input, so the
  // guard lets the shortcut through; a focused text box is one, so it stops it.
  closest(selector) {
    if (typeof selector !== 'string' || selector.startsWith('.')) return null;
    return selector.split(',').map(part => part.trim().toUpperCase()).includes(this.tagName) ? this : null;
  }
  // A real descendant search, so a page can look up the parts it built itself (board.js asks each
  // token for its face, name, badge and health bar by class).  It understands the simple shapes
  // these pages write: tag, .class, #id and [attribute], chained with spaces for descendants.
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  querySelectorAll(selector) {
    const groups = String(selector).split(',').map(group => group.trim()).filter(Boolean);
    const out = [];
    this.walk(node => {
      if (node === this) return;
      const matched = groups.some(group => {
        const steps = group.split(/\s+/).filter(Boolean);
        if (!steps.length || !matchesSimple(node, steps[steps.length - 1])) return false;
        // ".tt-token-hp i" wants an <i> inside something carrying that class: the last step is
        // the node itself, and each earlier step is met somewhere up through its parents.
        let ancestor = node.parentNode;
        for (let step = steps.length - 2; step >= 0; step -= 1) {
          let found = false;
          while (ancestor) {
            if (matchesSimple(ancestor, steps[step])) { ancestor = ancestor.parentNode; found = true; break; }
            ancestor = ancestor.parentNode;
          }
          if (!found) return false;
        }
        return true;
      });
      if (matched) out.push(node);
    });
    return out;
  }
  showModal() { this.open = true; }
  close() { this.open = false; }
  focus() {}
  blur() {}
  select() {}
  // A player clicking a button, or a shortcut reaching it, both end up here.
  click() { this.dispatch('click', {}); }
  dispatch(type, event = {}) {
    let prevented = false;
    for (const fn of [...(this.listeners.get(type) || [])]) fn({target: this, currentTarget: this, preventDefault() { prevented = true; }, stopPropagation() {}, ...event});
    return !prevented;
  }
  walk(visit) { visit(this); for (const child of [...this.childNodes]) child.walk(visit); return this; }
  find(predicate) { const out = []; this.walk(node => { if (predicate(node)) out.push(node); }); return out; }
  findClass(name) { return this.find(node => node.classList.contains(name)); }
}

// Installs the globals the pages read, and hands back the preference store so a test can prove
// what was remembered.  "stored" pre-loads the saved choice, the way a returning player arrives.
const GLOBALS = ['document', 'window', 'localStorage', 'location', 'requestAnimationFrame', 'setInterval', 'clearInterval', 'fetch'];

function installDom(stored = undefined) {
  const bySelector = new Map();
  const pageListeners = new Map();
  const store = new Map(stored === undefined ? [] : [['tt-rules-overlay', String(stored)]]);
  const body = new StubElement('body');
  const document = {
    body,
    documentElement: new StubElement('html'),
    querySelector(selector) { if (!bySelector.has(selector)) bySelector.set(selector, new StubElement(selector)); return bySelector.get(selector); },
    querySelectorAll: () => [],
    createElement: tag => new StubElement(tag),
    createElementNS: (_ns, tag) => new StubElement(tag),
    createTextNode(text) { const node = new StubElement('#text'); node._text = text; return node; },
    getElementById: id => bySelector.get(`#${id}`) || null,
    addEventListener(type, fn) { if (!pageListeners.has(type)) pageListeners.set(type, []); pageListeners.get(type).push(fn); },
    removeEventListener(type, fn) {
      const list = pageListeners.get(type);
      if (list) pageListeners.set(type, list.filter(entry => entry !== fn));
    },
    // A keypress on the page, aimed at whatever the player has focused.
    press(type, event = {}) {
      let prevented = false;
      for (const fn of [...(pageListeners.get(type) || [])]) fn({target: body, preventDefault() { prevented = true; }, stopPropagation() {}, ...event});
      return !prevented;
    },
    fullscreenElement: null,
    exitFullscreen: () => Promise.resolve(),
    pictureInPictureEnabled: false,
  };
  const window = {
    document, innerWidth: 1280, innerHeight: 896,
    addEventListener() {}, removeEventListener() {},
    open: () => null, confirm: () => true, focus() {},
  };
  const previous = Object.fromEntries(GLOBALS.map(key => [key, globalThis[key]]));
  globalThis.document = document;
  globalThis.window = window;
  globalThis.localStorage = {
    getItem: key => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => { store.set(key, String(value)); },
    removeItem: key => { store.delete(key); },
  };
  // Browser-global localStorage and window.localStorage are the same store.
  // The table captures the latter for restricted-storage-safe preferences.
  window.localStorage = globalThis.localStorage;
  globalThis.location = {search: '', href: 'file:///tabletop.html'};
  globalThis.requestAnimationFrame = fn => { fn(); return 1; };
  // The fight table polls the server every three seconds; a test has no server and must be able to exit.
  globalThis.setInterval = () => 0;
  globalThis.clearInterval = () => {};
  const answers = {'/api/tabletop/maps': {maps: [], builtin: []}, '/api/tabletop/terrains': {terrains: []}, '/api/session': {token: 'test-token'}};
  globalThis.fetch = path => {
    // The fight list is left hanging on purpose: it is not what these tests are about, and a page
    // still waiting for it is a page whose controls are already wired.
    if (String(path) === '/api/combat/matches') return new Promise(() => {});
    const text = JSON.stringify(answers[String(path)] ?? {});
    return Promise.resolve({ok: true, status: 200, json: () => Promise.resolve(JSON.parse(text)), text: () => Promise.resolve(text)});
  };
  // Everything this stub put in front of the pages, kept together so a test can put one page's
  // world back and take it away again without guessing which globals were involved.
  const globals = Object.fromEntries(GLOBALS.map(key => [key, globalThis[key]]));
  return {store, bySelector, document, window, globals, previous, restore() { for (const [key, value] of Object.entries(previous)) globalThis[key] = value; }};
}

// ---------------------------------------------------------------- the map the control is judged on
// Three kinds of ground, each on its own squares.  The scenery is deliberately not bamboo: the old
// code exempted bamboo by material name, so only a different terrain shows that ground is
// recognised by who owns it rather than what it looks like.
const scenery = {zone_id: 'zone:map:ford', source_definition_id: 'system:battlefield.terrain', owner_id: 'map',
  center: {x: 2, y: 2}, radius_cells: 0, active: true, duration_rounds: null, created_round: 0,
  affected_cells: [{x: 2, y: 2}, {x: 3, y: 2}, {x: 2, y: 3}, {x: 3, y: 3}],
  trigger_profile: {kind: 'TYPED', name: 'Muddy Ford', shape: 'painted', difficult: 'all', obscured: 'light',
    visual: {material: 'mud', obscured: 'light'}}};
const technique = {zone_id: 'zone:gate:actor:a:1:0', source_definition_id: 'action:typed.vermilion_gate.guardian_at_the_gate',
  owner_id: 'actor:a', center: {x: 9, y: 6}, radius_cells: 1, active: true, duration_rounds: 10, created_round: 1,
  affected_cells: [{x: 8, y: 6}, {x: 9, y: 6}, {x: 10, y: 6}],
  trigger_profile: {kind: 'TYPED', name: 'Guarded Threshold', shape: 'painted', difficult: 'hostile', visual: {material: 'glyphs'}}};
const legacy = {zone_id: 'old-zone', center: {x: 5, y: 9}, radius_cells: 0, active: true, duration_rounds: 5, created_round: 1,
  affected_cells: [{x: 5, y: 9}], trigger_profile: {kind: 'SPELL', name: 'Cloud Of Daggers', shape: 'painted', difficult: 'hostile'}};

const FIXTURES = [scenery, technique, legacy];

// A patch that is being replaced fades out for half a second before it is taken off the map.
const FADE_MS = 600;
// The clock is mocked so the wait is exact and the tests do not idle for real: node:test controls
// the fade the same way a browser's animation frame would, one tick at a time.
const settle = t => t.mock.timers.tick(FADE_MS);

// ---------------------------------------------------------------- loading the two real pages
// Each page is loaded once into its own DOM and stays loaded.  A surface remembers which stub to
// put back in front of the globals, so a test can act on either page whatever order they run in.
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function openSurface({file, button, stored, findBoard, tag}) {
  const dom = installDom(stored);
  // A separate copy of the page per surface, so two loaded pages never share one board.
  await import(`${file}?rules_overlay=${tag}`);
  // The page finishes wiring its own controls in a start-up step that awaits a module import.
  for (let i = 0; i < 6; i += 1) await sleep(0);
  const surface = {
    dom,
    page: dom.window,
    button: dom.bySelector.get(button),
    board: findBoard(dom.window),
    get stored() { return dom.store.get('tt-rules-overlay'); },
    // Puts this page's DOM back in front of the globals, which is what its own handlers read.
    activate() {
      for (const [key, value] of Object.entries(dom.globals)) globalThis[key] = value;
      return surface;
    },
    // Shows the fixture map on this page's own board, the way a fight or a saved map would.
    showMap() {
      surface.activate();
      surface.board.setMap({width: 20, height: 14, background: {style: 'plain'}, floors: []});
      surface.board.setZones(FIXTURES, {round: 3, teamOf: owner => (owner === 'actor:a' ? '#3d7ab8' : null)});
      return surface;
    },
    labels: () => surface.board.element.findClass('tt-zone-label').map(node => node.textContent),
    count: name => surface.board.element.findClass(name).length,
  };
  return surface;
}

// Brings a page's control to a known state using the page's own button, so a test never depends on
// what an earlier one happened to leave behind.  The control only ever flips, so this runs at most
// twice; the bound is here to make a broken button fail the test rather than hang it.
async function setOverlay(surface, t, wanted) {
  for (let attempt = 0; attempt < 3 && surface.stored !== wanted; attempt += 1) {
    surface.button.click();
    settle(t);
  }
  return surface;
}

// All four pages are loaded before any test runs: the fixture map is what the control changes, and
// the fight table's fight list is deliberately still loading, so nothing waits on a server.  The
// second pair stands for a player returning to a page they had already turned on, and is loaded
// here for the same reason the others are: a test should not have to load a page mid-run.
const PAGES = [
  {name: 'fight table', file: TABLETOP, button: '#ttRulesOverlay', board: win => win.tabletop.board},
  {name: 'map editor', file: EDITOR, button: '#meRulesOverlay', board: win => win.mapEditor.board},
];
const loaded = {};
for (const page of PAGES) {
  const load = (tag, stored) => openSurface({file: page.file, button: page.button, stored, tag: `${page.name}-${tag}`, findBoard: page.board});
  loaded[page.name] = await load('first', undefined);
  loaded[`${page.name} again`] = await load('again', 'true');
}

test.after(() => {
  for (const surface of Object.values(loaded)) surface.dom.restore();
});

// ---------------------------------------------------------------- the two ways a player turns it on
// The same three promises are made twice, once per page: the button works, the Shift+R shortcut
// works, and the choice is remembered for the next visit.
for (const page of PAGES) {
  test(`clicking "Show rules on map" on the ${page.name} draws the rules and taking them off again puts the ground back`, async t => {
    t.mock.timers.enable({apis: ['setTimeout']});
    const surface = await setOverlay(loaded[page.name].showMap(), t, 'false');

    // Arriving for the first time: the map shows the ground itself, not the rules written on it.
    assert.equal(surface.count('tt-zone-hatch'), 0, 'no ground is hatched as difficult yet');
    assert.equal(surface.count('tt-zone-edge-natural'), 2, 'the technique and the legacy zone wear the soft rim');
    assert.equal(surface.button.getAttribute('aria-pressed'), 'false', 'the button reads as off');
    assert.equal(surface.button.classList.contains('is-on'), false, 'and is not lit up');
    assert.deepEqual(surface.labels(), ['Guarded Threshold', 'Cloud Of Daggers'], 'the terrain itself is not named');

    // The player clicks the button.
    surface.button.click();
    settle(t);
    assert.equal(surface.stored, 'true', 'the choice is remembered for the next visit');
    assert.equal(surface.button.getAttribute('aria-pressed'), 'true', 'the button now reads as on');
    assert.equal(surface.button.classList.contains('is-on'), true, 'and is lit up');
    assert.equal(surface.count('tt-zone-edge'), 3, 'the terrain is outlined like every other patch');
    assert.equal(surface.count('tt-zone-edge-natural'), 0, 'the soft rim is gone: the overlay draws rule marks');
    assert.equal(surface.count('tt-zone-edge-map'), 1, 'terrain keeps its own edge class so it can be told apart');
    assert.equal(surface.count('tt-zone-hatch'), 3, 'each patch that slows movement is hatched');
    assert.deepEqual(surface.labels(), ['Muddy Ford', 'Guarded Threshold', 'Cloud Of Daggers'], 'every zone is named at once');
    assert.ok(surface.board.element.findClass('tt-zone-label').every(node => !node.classList.contains('tt-zone-label-hover')),
      'no name waits for a hover while the rules are shown');
    assert.equal(surface.count('tt-zone-air'), 1, 'the overlay shows the terrain\'s own obscurement');

    // The same player clicks it again.
    surface.button.click();
    settle(t);
    assert.equal(surface.stored, 'false', 'turning it off is remembered too');
    assert.equal(surface.button.getAttribute('aria-pressed'), 'false', 'the button reads as off again');
    assert.equal(surface.button.classList.contains('is-on'), false, 'and is unlit');
    assert.equal(surface.count('tt-zone-edge-natural'), 2, 'the technique and legacy rim come back');
    assert.equal(surface.count('tt-zone-hatch'), 0, 'hatching is dropped again');
    assert.deepEqual(surface.labels(), ['Guarded Threshold', 'Cloud Of Daggers'], 'and the names go back to waiting for a hover');
    assert.ok(surface.board.element.findClass('tt-zone-label').every(node => node.classList.contains('tt-zone-label-hover')));
  });

  test(`Shift+R on the ${page.name} does the same as the button, but never while the player is typing`, async t => {
    t.mock.timers.enable({apis: ['setTimeout']});
    const surface = await setOverlay(loaded[page.name].showMap(), t, 'false');
    const dom = surface.activate().dom;

    // The player presses Shift+R instead of finding the button.
    assert.equal(dom.document.press('keydown', {key: 'R', shiftKey: true}), false,
      'the page claims the key, so the browser does not type an "R" into the fight');
    settle(t);
    assert.equal(surface.stored, 'true', 'the shortcut turns the rules on');
    assert.equal(surface.button.getAttribute('aria-pressed'), 'true', 'and the button shows it, so the two never disagree');
    assert.equal(surface.count('tt-zone-hatch'), 3, 'the same hatching the button draws');
    assert.deepEqual(surface.labels(), ['Muddy Ford', 'Guarded Threshold', 'Cloud Of Daggers'], 'and the same names');
    assert.equal(surface.count('tt-zone-edge-natural'), 0, 'with the soft rim gone, as the button leaves it');

    dom.document.press('keydown', {key: 'r', shiftKey: true});  // the letter is typed, not the capital
    settle(t);
    assert.equal(surface.stored, 'false', 'pressing it again puts it back, whichever shift the keyboard sends');
    assert.equal(surface.count('tt-zone-hatch'), 0);
    assert.equal(surface.button.getAttribute('aria-pressed'), 'false', 'and the button follows');

    // A plain R is somebody's name being typed, not a request to redraw the map.
    dom.document.press('keydown', {key: 'r', shiftKey: false});
    settle(t);
    assert.equal(surface.stored, 'false', 'an R without shift is left alone');

    // A shortcut that fired while a text box had focus would swallow a character mid-word.
    const box = new StubElement('input');
    dom.document.press('keydown', {key: 'R', shiftKey: true, target: box});
    settle(t);
    assert.equal(surface.stored, 'false', 'typing in a box is never interrupted by the shortcut');
    assert.equal(surface.button.getAttribute('aria-pressed'), 'false', 'and the button still agrees with the map');

    // Once focus is back on the page, the shortcut works again.
    dom.document.press('keydown', {key: 'R', shiftKey: true});
    settle(t);
    assert.equal(surface.stored, 'true', 'the shortcut is working again once the player is not typing');
  });
}

// ---------------------------------------------------------------- remembered across a visit
test('the fight table rules toggle stays usable when browser preference reads and writes are denied', async t => {
  t.mock.timers.enable({apis: ['setTimeout']});
  const surface = await setOverlay(loaded['fight table'].showMap(), t, 'false');
  const storage = surface.dom.window.localStorage;
  t.mock.method(storage, 'getItem', () => { throw new Error('browser storage denied'); });
  t.mock.method(storage, 'setItem', () => { throw new Error('browser storage denied'); });

  surface.button.click();
  settle(t);
  assert.equal(surface.button.getAttribute('aria-pressed'), 'true', 'the button follows the visible rules without storage');
  assert.equal(surface.button.classList.contains('is-on'), true);
  assert.equal(surface.count('tt-zone-hatch'), 3, 'the same three rule zones are shown');
  assert.deepEqual(surface.labels(), ['Muddy Ford', 'Guarded Threshold', 'Cloud Of Daggers']);

  surface.button.click();
  settle(t);
  assert.equal(surface.button.getAttribute('aria-pressed'), 'false', 'a second click turns the rules off again');
  assert.equal(surface.button.classList.contains('is-on'), false);
  assert.equal(surface.count('tt-zone-hatch'), 0);
  assert.deepEqual(surface.labels(), ['Guarded Threshold', 'Cloud Of Daggers']);
  assert.equal(surface.stored, 'false', 'the successful behavior did not depend on a persisted write');
});

for (const page of PAGES) {
  test(`a ${page.name} player who left the rules on finds them on when they come back`, async t => {
    t.mock.timers.enable({apis: ['setTimeout']});
    // The player turns the rules on and leaves the page.
    const surface = await setOverlay(loaded[page.name].showMap(), t, 'false');
    surface.button.click();
    settle(t);
    assert.equal(surface.stored, 'true', `${page.name} remembers being turned on`);

    // The page is opened again with that choice already waiting in the browser.
    const reopened = loaded[`${page.name} again`].showMap();
    assert.equal(reopened.stored, 'true', `${page.name} reopens in the state it was left in`);
    assert.equal(reopened.button.getAttribute('aria-pressed'), 'true', 'and its button is already lit, before any click');
    assert.equal(reopened.button.classList.contains('is-on'), true, 'the button is lit up, not merely marked as on');
    assert.equal(reopened.count('tt-zone-hatch'), 3, 'so the map is drawn with the rules on from the first frame');
    assert.deepEqual(reopened.labels(), ['Muddy Ford', 'Guarded Threshold', 'Cloud Of Daggers'], 'with every zone named');
    assert.equal(reopened.count('tt-zone-edge-natural'), 0, 'and no soft rim left over from the bare-ground view');

    // Putting it away on the second visit is remembered too, not just turning it on.
    reopened.button.click();
    settle(t);
    assert.equal(reopened.stored, 'false', `turning it off on a later ${page.name} visit is remembered as well`);
    assert.equal(reopened.count('tt-zone-hatch'), 0, 'and the ground goes back to being bare');
    assert.equal(reopened.button.getAttribute('aria-pressed'), 'false', 'with the button agreeing');
  });
}
