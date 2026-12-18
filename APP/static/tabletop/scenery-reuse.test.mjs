// SOL196 review (speed): the production scenery layer (scenery-raster.js createSpriteLayer, used by board.js for trees
// and decoration) reuses drawings, never redraws unchanged content, ignores stale results, keeps its sprite cache within
// its byte limit, and falls back to live SVG -- then retries -- when a drawing fails to decode. A fake window stands in
// for the browser's image decoder and canvas. Timings live in perf.browser.test.mjs.
import test from 'node:test';
import assert from 'node:assert/strict';
import {TREE_LOOKS, TREE_VARIANTS, treeLayerMarkup, treeMarkup, treeScene} from './tree-art.js';
import {decorLayerMarkup, DECOR_VARIANTS} from './decor-art.js';
import {clearSpriteCache, createSpriteLayer, setSpriteCacheLimit, spriteCacheStats} from './scenery-raster.js';

const looks = Object.keys(TREE_LOOKS);
const forest = Array.from({length: 150}, (_, i) => ({x: i % 24, y: Math.floor(i / 24) * 2, size: i < 30 ? 2 : 1, seed: i * 7919 + 3, look: looks[i % 10]}));

// A browser stand-in: Image decodes asynchronously (or fails when told to), canvases record what is stamped on them.
function fakeWindow({failing = () => false} = {}) {
  const timers = [];
  const win = {
    devicePixelRatio: 1, decodes: 0,
    Blob: class { constructor(parts) { this.text = parts.join(''); } },
    URL: {createObjectURL: blob => { win.lastBlob = blob; win.decodes += 1; return `blob:${win.decodes}`; }, revokeObjectURL() {}},
    setTimeout: fn => timers.push(fn),
    runTimers: () => { while (timers.length) timers.shift()(); },
  };
  win.Image = class {
    set src(url) { const blob = win.lastBlob; queueMicrotask(() => (failing(blob.text) ? this.onerror() : this.onload())); }
  };
  win.document = {defaultView: win, createElement: () => ({style: {}, dataset: {}, hidden: false, stamps: 0,
    getContext() { const c = this; return {drawImage() { c.stamps += 1; }, clearRect() {}, save() {}, restore() {}, translate() {}, rotate() {}}; }})};
  return win;
}
const settle = () => new Promise(r => setTimeout(r, 5));
function layerFor(win) {
  let svg = '';
  const svgLayer = {set innerHTML(v) { svg = v; }, get innerHTML() { return svg; }, replaceChildren() { svg = ''; }};
  const layer = createSpriteLayer(win.document, {insertBefore() {}}, null, 'tt-tree-raster', svgLayer, 64);
  return {layer, svgLayer};
}
// A layer canvas also counts the sprite stamps of the sprites themselves (each sprite canvas draws its image once):
// count only stamps on the layer canvas.
const stamps = layer => layer.canvas.stamps;

test('a forest is a few shared drawings placed many times', () => {
  const scene = treeScene(forest);
  assert.equal(scene.placements.length, 150);
  assert.ok(scene.shapes.size <= looks.length * 2 * TREE_VARIANTS, `${scene.shapes.size} shared drawings`);
  // MAPART2 raised TREE_VARIANTS (3 -> 8, owner QA: a 210-tree border cycling only 3 silhouettes read
  // as stamped) so this 150-tree, 10-look sample now shares fewer placements per shape; still real
  // compression (close to half size), just not quite the old threshold tuned for 3 variants.
  assert.ok(treeLayerMarkup(forest).length < forest.map(tree => treeMarkup(tree)).join('').length * 0.6);
  const decor = decorLayerMarkup(Array.from({length: 200}, (_, i) => ({kind: ['fern', 'reeds', 'pottery'][i % 3], x: i % 24, y: i % 16, seed: i})));
  assert.equal(decor.match(/<use /g).length, 200);
  assert.ok(decor.match(/<g id="tt-dp-/g).length <= 3 * DECOR_VARIANTS);
});

// MAPART2 (owner QA, emerald-canopy and realm-maple-shrine's 210-tree border): one look/size used to
// cycle only 3 cached silhouettes, so a big stand of trees read as a few shapes repeated over and
// over. At 8 variants, a long run of the same look still shows real silhouette variety.
test('a long run of one tree look does not cycle through only a handful of silhouettes', () => {
  const run = Array.from({length: 40}, (_, i) => ({x: i, y: 0, size: 1, seed: i * 101 + 9001, look: 'maple'}));
  for (const size of [1, 2]) {
    const scene = treeScene(run.map(tree => ({...tree, size})));
    // Count actual path geometry, excluding cache IDs, colour and placement. Identical
    // art under eight different IDs must fail just as the old three-variant bank does.
    const silhouettes = new Set([...scene.shapes.values()].map(({markup}) =>
      [...markup.matchAll(/<path\b[^>]*\bd="([^"]+)"/g)].map(match => match[1]).join('|')));
    assert.ok(silhouettes.size >= 7, `only ${silhouettes.size} distinct rendered silhouettes across 40 size-${size} trees`);
  }
});

test('each drawing is decoded once, stamped per tree, and an unchanged layer is not redrawn', async () => {
  clearSpriteCache();
  const win = fakeWindow(), {layer} = layerFor(win);
  const scene = treeScene(forest);
  assert.equal(layer.draw(scene, [-3, -3, 30, 22], 'a'), true);
  await settle();
  assert.equal(win.decodes, scene.shapes.size, 'one decode per distinct drawing');
  assert.equal(stamps(layer), 150, 'one stamp per tree');
  assert.ok(layer.canvas.dataset.ready && !layer.canvas.hidden);
  assert.equal(layer.draw(scene, [-3, -3, 30, 22], 'a'), false, 'same content: nothing redrawn');
  // A second map with the same kinds decodes nothing new.
  const second = layerFor(win).layer;
  second.draw(treeScene(forest.slice(0, 40)), [-3, -3, 30, 22], 'b');
  await settle();
  assert.equal(win.decodes, scene.shapes.size);
  assert.equal(stamps(second), 40);
});

test('a newer draw replaces an older one still decoding', async () => {
  clearSpriteCache();
  const win = fakeWindow(), {layer} = layerFor(win);
  layer.draw(treeScene(forest), [-3, -3, 30, 22], 'old');
  layer.draw(treeScene(forest.slice(0, 3)), [-3, -3, 30, 22], 'new');
  await settle();
  assert.equal(stamps(layer), 3, 'only the newest content is stamped');
});

test('the sprite cache stays within its byte limit, dropping the least recently used drawings', async () => {
  clearSpriteCache();
  const limit = 3 * 1024 * 1024;
  setSpriteCacheLimit(limit);
  try {
    const win = fakeWindow();
    for (const [round, bounds] of [[0, [-3, -3, 30, 22]], [1, [-3, -3, 80, 60]], [2, [-3, -3, 30, 22]]]) {
      const {layer} = layerFor(win);
      layer.draw(treeScene(forest), bounds, `r${round}`);
      await settle();
      assert.ok(spriteCacheStats().bytes <= limit + 1024 * 1024, `${spriteCacheStats().bytes} bytes cached`);
      assert.equal(stamps(layer), 150, 'every tree still drawn');
    }
  } finally {
    setSpriteCacheLimit(96 * 1024 * 1024);
  }
});

test('a drawing that fails to decode falls back to live SVG and is retried later', async () => {
  clearSpriteCache();
  let broken = true;
  const win = fakeWindow({failing: text => broken && text.includes('tt-tree-maple')}), {layer, svgLayer} = layerFor(win);
  const scene = treeScene(forest.slice(0, 20));
  layer.draw(scene, [-3, -3, 30, 22], 'f');
  await settle();
  assert.ok(layer.canvas.hidden, 'no half-drawn bitmap');
  assert.equal((svgLayer.innerHTML.match(/<use /g) || []).length, 20, 'every tree drawn as live SVG instead');
  assert.ok(spriteCacheStats().entries < scene.shapes.size, 'the failed drawing is not cached');
  broken = false;
  win.runTimers();
  await settle();
  assert.ok(!layer.canvas.hidden && layer.canvas.dataset.ready, 'the retry paints the bitmap');
  assert.equal(svgLayer.innerHTML, '', 'and removes the live-SVG stand-in');
});
