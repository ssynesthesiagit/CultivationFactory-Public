// node APP/static/tabletop/floor-art-indoor.browser.test.mjs
//
// Opt-in contact sheets for SON202's indoor floors/tiles and grass/forest variants. Each sheet is
// the real board (board.js) with every new style painted as a 4x4 tile block, a plain-name label under it, and
// a blended-edge strip where each style meets the map's flagstone background, saved as a screenshot for a
// person to judge. The 'junctions' sheet (fix round r1) for artificial floors shows three side-by-side style pairs at the same blend setting, to check the crisp/blended edge rule.
//   OBJART_BROWSER=1 node --test APP/static/tabletop/floor-art-indoor.browser.test.mjs
// OBJART_SHEETS=indoor,grass,forest,junctions limits which sheets are drawn. Screenshots go to OBJART_OUT
// (a temporary folder, deleted afterwards, when it is unset).
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile, mkdir, mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve, sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {launch} from '../../tests/playwright.mjs';
import {INDOOR_STYLES, GRASS_STYLES, FOREST_STYLES, painter} from './floor-art-indoor.js';
import {STYLES} from './textures.js';

const root = fileURLToPath(new URL('../../', import.meta.url));
const only = (process.env.OBJART_SHEETS || '').split(',').filter(Boolean);

// Every style as a 4x4 block with its plain name under it, then a one-square-wide strip per style at the foot
// of the sheet, each strip's edges left to blend (display.blend) into the map's own flagstone background.
function floorScene(styles) {
  const cols = 5, size = 4, gap = 1, W = cols * (size + gap) + gap, H = Math.ceil(styles.length / cols) * (size + gap) + gap + 5;
  const floors = [], labels = [];
  styles.forEach((style, i) => {
    const x0 = gap + (i % cols) * (size + gap), y0 = gap + Math.floor(i / cols) * (size + gap), cells = [];
    for (let dy = 0; dy < size; dy += 1) for (let dx = 0; dx < size; dx += 1) cells.push([x0 + dx, y0 + dy]);
    floors.push({style, cells});
    labels.push([x0 + size / 2, y0 + size + 0.15, STYLES[style]]);
  });
  const y0 = H - 4;
  styles.forEach((style, i) => {
    const cells = [];
    for (let dy = 0; dy < 3; dy += 1) cells.push([i, y0 + dy]);
    floors.push({style, cells});
  });
  labels.push([1, y0 + 3.3, 'blended edges (blend 0.6) against flagstone']);
  return {W: Math.max(W, styles.length + 1), H, floor: 'flagstone', floors, labels, blend: 0.6};
}

// A single cell painted with one style, nothing else: used to read back the real board's own composited pixels
// and compare them against this module's painter(), so a removed textures.js dispatch (SON202 review finding
// 2) shows up as a colour mismatch instead of silently passing.
const DISPATCH_STYLE = 'wood_palace';
const DISPATCH_SEED = 4; // matches the harness's hardcoded background.seed below
const DISPATCH_W = 8, DISPATCH_H = 8;
const DISPATCH_CELL = [4, 4];
const DISPATCH_PPS = Math.max(10, Math.min(36, Math.floor(1500 / Math.max(DISPATCH_W, DISPATCH_H))));
const DISPATCH_PX = DISPATCH_CELL[0] * DISPATCH_PPS + Math.floor(DISPATCH_PPS / 2);
const DISPATCH_PY = DISPATCH_CELL[1] * DISPATCH_PPS + Math.floor(DISPATCH_PPS / 2);
const dispatchScene = () =>
  ({W: DISPATCH_W, H: DISPATCH_H, floor: 'plain', floors: [{style: DISPATCH_STYLE, cells: [DISPATCH_CELL]}], labels: [], blend: 0});

// Artificial tiles mixing with other tiles get a sharper tile with a thin border; natural-to-natural stays blended. Three side-by-side pairs, same blend setting on
// all of them (0.6, same as the other sheets' blended-edge strip), so the only difference visible is the rule
// itself: artificial-vs-natural and artificial-vs-artificial get a crisp bordered seam, natural-vs-natural blurs.
const JUNCTION_PAIRS = [
  ['wood_palace', 'grass_meadow', 'Artificial vs natural (wood x grass)'],
  ['wood_palace', 'clay_tile', 'Artificial vs artificial (wood x clay tile)'],
  ['grass_meadow', 'forest_moss', 'Natural vs natural (grass x moss)'],
];
function junctionScene() {
  const size = 5, gap = 2;
  const W = JUNCTION_PAIRS.length * (size * 2 + gap) + gap, H = size + gap + 2;
  const floors = [], labels = [];
  JUNCTION_PAIRS.forEach(([styleA, styleB, caption], i) => {
    const x0 = gap + i * (size * 2 + gap), y0 = gap, cellsA = [], cellsB = [];
    for (let dy = 0; dy < size; dy += 1) for (let dx = 0; dx < size; dx += 1) {
      cellsA.push([x0 + dx, y0 + dy]); cellsB.push([x0 + size + dx, y0 + dy]);
    }
    floors.push({style: styleA, cells: cellsA}, {style: styleB, cells: cellsB});
    labels.push([x0 + size, y0 + size + 0.15, caption]);
  });
  return {W, H, floor: 'plain', floors, labels, blend: 0.6};
}

// SON202r2 review (finding 1): a natural cell with an artificial neighbour on ONE side must keep its soft
// feathering on its OTHER, natural-facing sides -- board.js was marking the whole cell hard the moment any one
// of its edges was crisp. One grass cell with a wood neighbour to its right (crisp) and nothing but the map's
// own 'plain' (natural, unpainted/transparent) background above, below and to its left (soft everywhere else).
const MIXED_SEED = 4; // matches the harness's hardcoded background.seed below
const MIXED_W = 10, MIXED_H = 10;
const MIXED_PPS = Math.max(10, Math.min(36, Math.floor(1500 / Math.max(MIXED_W, MIXED_H))));
const MIXED_GRASS_CELL = [5, 5], MIXED_WOOD_CELL = [6, 5];
const mixedJunctionScene = () => ({
  W: MIXED_W, H: MIXED_H, floor: 'plain', blend: 0.6, labels: [],
  floors: [{style: 'grass_meadow', cells: [MIXED_GRASS_CELL]}, {style: 'wood_palace', cells: [MIXED_WOOD_CELL]}],
});

// SON202r2 review, finding 1 continued (SON202r3): the per-side crisp tracking above only ever looks at a
// cell's direct N/E/S/W neighbour, so it never notices a cell that touches an artificial neighbour only at a
// CORNER. Three cells forming an L -- two grass cells stacked in a column, a wood cell to the right of only
// the LOWER one -- so the UPPER grass cell shares an edge with nothing artificial but shares its bottom-right
// corner point with the wood cell. Grown on all four sides (none of its own direct neighbours are crisp), its
// blur can bulge diagonally across that corner into wood's territory regardless of which row paints last.
const LSHAPE_SEED = 4; // matches the harness's hardcoded background.seed below
const LSHAPE_W = 10, LSHAPE_H = 10;
const LSHAPE_PPS = Math.max(10, Math.min(36, Math.floor(1500 / Math.max(LSHAPE_W, LSHAPE_H))));
const LSHAPE_GRASS_CELLS = [[4, 4], [4, 5]];
const LSHAPE_WOOD_CELL = [5, 5];
const lshapeScene = woodFirst => ({
  W: LSHAPE_W, H: LSHAPE_H, floor: 'plain', blend: 0.6, labels: [],
  floors: woodFirst
    ? [{style: 'wood_palace', cells: [LSHAPE_WOOD_CELL]}, {style: 'grass_meadow', cells: LSHAPE_GRASS_CELLS}]
    : [{style: 'grass_meadow', cells: LSHAPE_GRASS_CELLS}, {style: 'wood_palace', cells: [LSHAPE_WOOD_CELL]}],
});

// SON202r3 review (finding 1): board.js's destination-out punch excluded every `hardCells` member -- but
// `hardCells` holds BOTH sides of every crisp seam, including a NATURAL cell whose only crisp neighbour is
// some other, unrelated cell. Grass at (4,4) and moss at (4,5) share a natural-to-natural edge and should
// keep blending across it, but each also has its own wood neighbour to its right ((5,4) and (5,5)), so the
// old code put both of them in `hardCells` and punched their shared edge out of both blend masks, turning it
// into a hard cut. Tests both orders of the two natural floor rows, since the review flagged the defect as
// present "in either row order".
const SEAM_SEED = 4; // matches the harness's hardcoded background.seed below
const SEAM_W = 10, SEAM_H = 10;
const SEAM_PPS = Math.max(10, Math.min(36, Math.floor(1500 / Math.max(SEAM_W, SEAM_H))));
const SEAM_GRASS_CELL = [4, 4], SEAM_MOSS_CELL = [4, 5], SEAM_WOOD_CELLS = [[5, 4], [5, 5]];
const naturalSeamScene = mossFirst => ({
  W: SEAM_W, H: SEAM_H, floor: 'plain', blend: 0.6, labels: [],
  floors: mossFirst
    ? [{style: 'forest_moss', cells: [SEAM_MOSS_CELL]}, {style: 'grass_meadow', cells: [SEAM_GRASS_CELL]}, {style: 'wood_palace', cells: SEAM_WOOD_CELLS}]
    : [{style: 'grass_meadow', cells: [SEAM_GRASS_CELL]}, {style: 'forest_moss', cells: [SEAM_MOSS_CELL]}, {style: 'wood_palace', cells: SEAM_WOOD_CELLS}],
});

// SON202r5 review (finding 1): an artificial destination patch must keep its ENTIRE interior opaque with Blend
// enabled, not just the cells touching a seam against a different style. A solid 3x3 wood_palace block has a
// single interior cell, (4,4), with no differing neighbour on any side -- pre-fix it never entered `hardCells`
// (only seam-adjacent cells did) and its soft-blend contribution was then punched straight back out by the
// destination-out pass (its own destination style IS artificial), leaving nothing drawn there at all: fully
// transparent on a 'plain' background, or showing the background's OWN colour through on any other background.
// Two background variants ('plain' and 'flagstone', matching the review's own concrete example) so a bug that
// only shows through transparency (background colour happening to equal "nothing drawn") can't hide it.
const ARTCENTER_SEED = 4;
const ARTCENTER_W = 9, ARTCENTER_H = 9;
const ARTCENTER_PPS = Math.max(10, Math.min(36, Math.floor(1500 / Math.max(ARTCENTER_W, ARTCENTER_H))));
const ARTCENTER_STYLE = 'wood_palace';
const ARTCENTER_CELLS = [];
for (let y = 3; y <= 5; y += 1) for (let x = 3; x <= 5; x += 1) ARTCENTER_CELLS.push([x, y]);
const ARTCENTER_CENTER = [4, 4];
const artBlockCenterScene = bg => ({
  W: ARTCENTER_W, H: ARTCENTER_H, floor: bg, blend: 0.6, labels: [],
  floors: [{style: ARTCENTER_STYLE, cells: ARTCENTER_CELLS}],
});

// SON202r5 review (finding 1 continued): "A whole-map wood patch can disappear completely because there are no
// internal style seams." Every cell of the map is the same artificial style, so the edge-scan loop that builds
// `hardCells` never fires even once (every neighbour check is same-style or out-of-bounds) -- the most extreme
// case of the bug, where NO cell at all would previously have survived the destination-out punch.
const WHOLEMAP_SEED = 4;
const WHOLEMAP_W = 6, WHOLEMAP_H = 6;
const WHOLEMAP_PPS = Math.max(10, Math.min(36, Math.floor(1500 / Math.max(WHOLEMAP_W, WHOLEMAP_H))));
const WHOLEMAP_STYLE = 'clay_tile';
const WHOLEMAP_CELLS = [];
for (let y = 0; y < WHOLEMAP_H; y += 1) for (let x = 0; x < WHOLEMAP_W; x += 1) WHOLEMAP_CELLS.push([x, y]);
const wholeMapScene = () => ({
  W: WHOLEMAP_W, H: WHOLEMAP_H, floor: 'plain', blend: 0.6, labels: [],
  floors: [{style: WHOLEMAP_STYLE, cells: WHOLEMAP_CELLS}],
});

// SON202r5 review (finding 1 continued): "Legacy wood, tiles, and other artificial styles are affected too."
// `textures.js`'s own pre-SON202 styles (predating this lane) share board.js's one compositing path with the
// new indoor styles, so the same interior-eating bug applies to a map saved before this lane ever ran. Same
// 3x3-block-with-an-interior shape as the block-centre scene above, but with a legacy style (`wood`, not one of
// floor-art-indoor.js's `wood_palace` etc.). `textures.js` has no pure per-pixel `painter()` export to compare
// against the way `floor-art-indoor.js`'s styles do (it paints straight onto a canvas) -- verified instead via
// `window.readPatchPixel` added to the harness below, which calls the real `paintFloor()` board.js itself uses,
// independently of the compositing path under test.
const LEGACY_SEED = 4;
const LEGACY_W = 9, LEGACY_H = 9;
const LEGACY_PPS = Math.max(10, Math.min(36, Math.floor(1500 / Math.max(LEGACY_W, LEGACY_H))));
const LEGACY_STYLE = 'wood';
const LEGACY_CELLS = [];
for (let y = 3; y <= 5; y += 1) for (let x = 3; x <= 5; x += 1) LEGACY_CELLS.push([x, y]);
const LEGACY_CENTER = [4, 4];
const legacyMapScene = () => ({
  W: LEGACY_W, H: LEGACY_H, floor: 'flagstone', blend: 0.6, labels: [],
  floors: [{style: LEGACY_STYLE, cells: LEGACY_CELLS}],
});

const SHEETS = {
  indoor: () => floorScene(Object.keys(INDOOR_STYLES)),
  grass: () => floorScene(Object.keys(GRASS_STYLES)),
  forest: () => floorScene(Object.keys(FOREST_STYLES)),
  junctions: junctionScene,
  dispatch: dispatchScene,
  mixedJunction: mixedJunctionScene,
  lshapeGrassFirst: () => lshapeScene(false),
  lshapeWoodFirst: () => lshapeScene(true),
  naturalSeamGrassFirst: () => naturalSeamScene(false),
  naturalSeamMossFirst: () => naturalSeamScene(true),
  artBlockCenterPlain: () => artBlockCenterScene('plain'),
  artBlockCenterFlagstone: () => artBlockCenterScene('flagstone'),
  wholeMap: wholeMapScene,
  legacyMap: legacyMapScene,
};

const HARNESS = `<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/static/themes.css"><link rel="stylesheet" href="/static/tabletop/tabletop.css">
<style>html,body{margin:0;background:#111;} #vp{position:relative;overflow:hidden;}
.lbl{position:absolute;width:160px;margin-left:-48px;text-align:center;font:600 10px/1.1 sans-serif;color:#fff;
text-shadow:0 0 3px #000,0 0 3px #000;pointer-events:none;z-index:50}</style></head>
<body><div id="vp"></div><script type="module">
import {createBoard} from '/static/tabletop/board.js';
import {paintFloor} from '/static/tabletop/textures.js';
// SON202r5 review (finding 1): board.js's own compositing is the thing under test, so the "expected" pixel for
// a patch must come from a path that never goes through it. paintFloor() is the exact function board.js calls
// to build a row's patch canvas before compositing it; reading a pixel straight back off its own output (drawn
// onto a fresh canvas, bypassing every blend/mask/punch step) gives ground truth for styles that have no pure
// per-pixel painter() export of their own (textures.js's legacy styles paint straight onto a canvas).
window.readPatchPixel = (style, seed, w, h, px, py) => {
  const patch = paintFloor(style, seed, w, h, {patch: true});
  const ref = document.createElement('canvas');
  ref.width = patch.width; ref.height = patch.height;
  ref.getContext('2d').drawImage(patch, 0, 0);
  return Array.from(ref.getContext('2d').getImageData(px, py, 1, 1).data);
};
const scene = await (await fetch('/scene.json' + location.search)).json();
const vp = document.getElementById('vp');
vp.style.width = scene.W * 64 + 'px'; vp.style.height = scene.H * 64 + 'px';
const board = createBoard(vp, {});
board.setMap({width: scene.W, height: scene.H, centerlineCells: [], background: {url: null, opacity: 1, style: scene.floor, seed: 4},
  display: {gridOpacity: 0.25, detail: 1, blend: scene.blend || 0}, walls: [], trees: [], decor: [],
  cells: {blocked: [], sight: [], cover: [], hazard: [], difficult: []}, ruleTerrain: [], ground: {},
  floors: scene.floors || []});
const board_ = document.querySelector('.tt-board');
board_.style.transform = 'translate(0px, 0px) scale(1)'; board_.style.transformOrigin = '0 0';
for (const [x, y, text] of scene.labels) {
  const node = document.createElement('div');
  node.className = 'lbl'; node.textContent = text;
  node.style.left = x * 64 + 'px'; node.style.top = y * 64 + 'px';
  board.element.appendChild(node);
}
window.sheetReady = true;
</script></body></html>`;

// Shared server + chromium setup for both the contact-sheet test and the dispatch regression below.
async function withHarness(run) {
  const server = createServer(async (request, response) => {
    const url = new URL(request.url, 'http://localhost');
    if (url.pathname === '/sheet') { response.writeHead(200, {'content-type': 'text/html'}); response.end(HARNESS); return; }
    if (url.pathname === '/scene.json') { response.writeHead(200, {'content-type': 'application/json'}); response.end(JSON.stringify(SHEETS[url.searchParams.get('name')]())); return; }
    const file = resolve(root, `.${url.pathname}`);
    if (!file.startsWith(resolve(root) + sep)) { response.writeHead(404); response.end(); return; }
    try {
      const contents = await readFile(file);
      response.writeHead(200, {'content-type': file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'application/octet-stream'});
      response.end(contents);
    } catch { response.writeHead(404); response.end(); }
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  let browser;
  try {
    browser = await launch();
    const origin = `http://127.0.0.1:${server.address().port}`;
    await run({browser, origin});
  } finally {
    await browser?.close();
    await new Promise(done => server.close(done));
  }
}

test('contact sheets for SON202 indoor floors/tiles and grass/forest variants', {skip: process.env.OBJART_BROWSER !== '1'}, async t => {
  const out = process.env.OBJART_OUT || await mkdtemp(join(tmpdir(), 'floor-art-indoor-'));
  if (!process.env.OBJART_OUT) t.after(() => rm(out, {recursive: true, force: true}));
  await mkdir(out, {recursive: true});
  await withHarness(async ({browser, origin}) => {
    const nonSheets = ['dispatch', 'mixedJunction', 'lshapeGrassFirst', 'lshapeWoodFirst', 'naturalSeamGrassFirst', 'naturalSeamMossFirst',
      'artBlockCenterPlain', 'artBlockCenterFlagstone', 'wholeMap', 'legacyMap'];
    for (const name of Object.keys(SHEETS).filter(name => !nonSheets.includes(name) && (!only.length || only.includes(name)))) {
      const scene = SHEETS[name]();
      for (const scale of [1, 2]) {
        const page = await browser.newPage({viewport: {width: scene.W * 64, height: scene.H * 64}, deviceScaleFactor: scale});
        const errors = [];
        page.on('pageerror', error => errors.push(String(error)));
        await page.goto(`${origin}/sheet?name=${name}`);
        await page.waitForFunction(() => window.sheetReady, null, {timeout: 20000});
        await page.waitForTimeout(300);
        assert.deepEqual(errors, [], name);
        await page.screenshot({path: join(out, `${name}-${scale}x.png`)});
        await page.close();
      }
    }
  });
});

// Finding 2 of the SON202 review: the earlier regression only called this module's own painter() directly, so
// it would keep passing even if textures.js's dispatch to this module (textures.js's painter(), which falls
// through to extraPainter when a style isn't one of its own) were deleted and every new style silently painted
// as the inert fallback colour. This drives the real board (board.js -> textures.js paintFloor()) and reads
// the actual composited canvas pixel back, so it fails if that dispatch -- or the fallback colour it would
// paint instead -- changes.
test('the real board paints a new indoor style through textures.js\'s dispatch, not its generic fallback colour',
  {skip: process.env.OBJART_BROWSER !== '1'}, async () => {
  await withHarness(async ({browser, origin}) => {
    const page = await browser.newPage({viewport: {width: DISPATCH_W * 64, height: DISPATCH_H * 64}});
    await page.goto(`${origin}/sheet?name=dispatch`);
    await page.waitForFunction(() => window.sheetReady, null, {timeout: 20000});
    await page.waitForTimeout(150);
    const actual = await page.evaluate(([px, py]) => {
      const canvas = document.querySelector('.tt-bg-floor');
      return Array.from(canvas.getContext('2d').getImageData(px, py, 1, 1).data.slice(0, 3));
    }, [DISPATCH_PX, DISPATCH_PY]);
    await page.close();

    const expectedPaint = painter(DISPATCH_STYLE, DISPATCH_SEED, DISPATCH_W, DISPATCH_H);
    const [er, eg, eb] = expectedPaint((DISPATCH_PX + 0.5) / DISPATCH_PPS, (DISPATCH_PY + 0.5) / DISPATCH_PPS);
    const expected = [er, eg, eb].map(v => Math.max(0, Math.min(255, Math.round(v))));
    for (let i = 0; i < 3; i += 1) {
      assert.ok(Math.abs(actual[i] - expected[i]) <= 2,
        `channel ${i}: the real board painted ${actual}, floor-art-indoor.js's own painter() computed ${expected} -- textures.js's dispatch may be broken`);
    }
    const fallback = [34, 40, 38];
    assert.ok(actual.some((v, i) => Math.abs(v - fallback[i]) > 6),
      `the real board painted textures.js's generic fallback colour ${fallback} instead of ${DISPATCH_STYLE}`);
  });
});

// Finding 1 of the SON202r2 review: board.js was marking an entire cell "hard" (no blur mask at all) the moment
// ANY one of its edges was crisp, so a natural cell's OTHER, natural-facing edges lost their feathering too --
// per-cell instead of per-edge. Drives the real board through this grass/wood scene and reads the composited
// canvas back directly (not this module's own painter()), so it only passes if board.js's actual compositing --
// not just textures.js's pure edgeTreatment() data -- treats each side of the grass cell independently.
test('a natural cell keeps its soft blend on the side away from an artificial neighbour (per edge, not per cell)',
  {skip: process.env.OBJART_BROWSER !== '1'}, async () => {
  await withHarness(async ({browser, origin}) => {
    const page = await browser.newPage({viewport: {width: MIXED_W * 64, height: MIXED_H * 64}});
    await page.goto(`${origin}/sheet?name=mixedJunction`);
    await page.waitForFunction(() => window.sheetReady, null, {timeout: 20000});
    await page.waitForTimeout(150);

    const read = async (px, py) => page.evaluate(([px, py]) => {
      const canvas = document.querySelector('.tt-bg-floor');
      return Array.from(canvas.getContext('2d').getImageData(px, py, 1, 1).data);
    }, [px, py]);

    // Just above the grass cell: no floor patch there at all, so the map's own 'plain' background applies --
    // unpainted/transparent on its own (board.js skips drawing a 'plain' background), so any colour here can
    // only have come from the grass patch's own soft blend bleeding past its top edge.
    const naturalX = MIXED_GRASS_CELL[0] * MIXED_PPS + Math.floor(MIXED_PPS / 2);
    const naturalY = MIXED_GRASS_CELL[1] * MIXED_PPS - 3;
    const natural = await read(naturalX, naturalY);

    // A point far from every patch: confirms 'plain' really does paint nothing on its own, so the assertion
    // above is actually about grass bleeding outward and not some blanket background fill.
    const farAway = await read(MIXED_PPS + Math.floor(MIXED_PPS / 2), MIXED_PPS + Math.floor(MIXED_PPS / 2));

    // A few pixels inside the wood cell, past the crisp seam's thin border stroke: should still read as wood's
    // own colour, not grass bled across the crisp edge (the fix must not overcorrect finding 1 into un-fixing
    // the artificial-edge crispness the previous round already got right).
    const crispX = MIXED_WOOD_CELL[0] * MIXED_PPS + 5;
    const crispY = MIXED_WOOD_CELL[1] * MIXED_PPS + Math.floor(MIXED_PPS / 2);
    const crisp = await read(crispX, crispY);
    await page.close();

    assert.ok(farAway[3] <= 2, `'plain' background should paint nothing on its own; read alpha ${farAway[3]}`);
    assert.ok(natural[3] > 15,
      `grass's top edge (facing nothing but natural background) should still feather outward with blend 0.6; ` +
      `read alpha ${natural[3]} (same as the untouched background -- this is the per-cell-not-per-edge regression)`);

    const expectedWood = painter('wood_palace', MIXED_SEED, MIXED_W, MIXED_H);
    const [er, eg, eb] = expectedWood((crispX + 0.5) / MIXED_PPS, (crispY + 0.5) / MIXED_PPS);
    const expected = [er, eg, eb].map(v => Math.max(0, Math.min(255, Math.round(v))));
    for (let i = 0; i < 3; i += 1) {
      assert.ok(Math.abs(crisp[i] - expected[i]) <= 2,
        `wood's side of the crisp seam: channel ${i} read ${crisp[i]}, expected ${expected[i]} -- grass may be bleeding across the crisp edge`);
    }
  });
});

// SON202r3 review: finding 1 continued -- per-side crisp tracking only looks at a cell's direct N/E/S/W
// neighbour, so it never notices a cell that touches an artificial neighbour only at a CORNER (an L-shaped
// junction). Drives the real board through the L-shaped scene above and reads the composited pixel just
// inside the wood cell's corner that the upper grass cell only touches diagonally, in both paint orders --
// the bug's visibility depended on which row painted last (a later row's hard pass covers a bleed painted
// before it, but a bleed painted after it is composited on top and stays).
async function checkLshapeCorner(woodFirst) {
  await withHarness(async ({browser, origin}) => {
    const page = await browser.newPage({viewport: {width: LSHAPE_W * 64, height: LSHAPE_H * 64}});
    await page.goto(`${origin}/sheet?name=${woodFirst ? 'lshapeWoodFirst' : 'lshapeGrassFirst'}`);
    await page.waitForFunction(() => window.sheetReady, null, {timeout: 20000});
    await page.waitForTimeout(150);

    const read = async (px, py) => page.evaluate(([px, py]) => {
      const canvas = document.querySelector('.tt-bg-floor');
      return Array.from(canvas.getContext('2d').getImageData(px, py, 1, 1).data);
    }, [px, py]);

    // A few pixels inside the wood cell's top-left corner: the single point the upper grass cell (4,4) touches
    // at all. Pre-fix, grass (4,4) has no crisp side of its own (its right and bottom neighbours are 'plain'
    // background and its own same-style sibling), so it grows uniformly on every side and its blur bulges
    // across this corner into wood's territory regardless of row order.
    const cornerX = LSHAPE_WOOD_CELL[0] * LSHAPE_PPS + 3;
    const cornerY = LSHAPE_WOOD_CELL[1] * LSHAPE_PPS + 3;
    const corner = await read(cornerX, cornerY);

    const expectedWood = painter('wood_palace', LSHAPE_SEED, LSHAPE_W, LSHAPE_H);
    const [er, eg, eb] = expectedWood((cornerX + 0.5) / LSHAPE_PPS, (cornerY + 0.5) / LSHAPE_PPS);
    const expected = [er, eg, eb].map(v => Math.max(0, Math.min(255, Math.round(v))));
    await page.close();
    for (let i = 0; i < 3; i += 1) {
      assert.ok(Math.abs(corner[i] - expected[i]) <= 2,
        `wood cell's corner (touched only diagonally by the upper grass cell): channel ${i} read ${corner[i]}, ` +
        `expected ${expected[i]} (${woodFirst ? 'wood' : 'grass'} painted first) -- grass may be bleeding ` +
        `diagonally across the L-shaped junction's corner`);
    }
  });
}

test("an L-shaped junction does not let a natural cell bleed diagonally into an artificial cell's corner (grass painted first)",
  {skip: process.env.OBJART_BROWSER !== '1'}, () => checkLshapeCorner(false));

test("an L-shaped junction does not let a natural cell bleed diagonally into an artificial cell's corner (wood painted first)",
  {skip: process.env.OBJART_BROWSER !== '1'}, () => checkLshapeCorner(true));

// SON202r3 review, finding 1: real-board regression for the natural-seam-beside-artificial-floor scene above.
// Reads the composited pixels a few pixels either side of the grass/moss edge, comparing a point that should
// carry the OTHER natural cell's blurred patch (blended) against one that should read as pure, unblended
// paint. Under the overbroad fix, both cells were unconditionally punched out of each other's blend mask
// (each is a `hardCells` member on its own account, via its own wood neighbour), so the "blended" point below
// would instead read pure too and that assertion would fail, regardless of paint order.
//
// Which of the two border points is the "blended" one is itself order-dependent, independent of this fix:
// grass and moss are each still `hardCells` members (their own wood neighbour), so each row's hard pass is an
// unconditional, fully opaque redraw of its OWN cell every time that row is processed -- this erases whatever
// bled into it from an earlier-processed row, but a LATER-processed row's bleed into an already-finished
// neighbour is never overwritten again. So whichever natural row paints second is the one whose bleed
// survives (into the row that painted first); the reverse direction reads as pure. That half of the test
// (the "erased" side reading exactly pure) is a sanity check on this reasoning, not a product requirement --
// it would need revisiting if the row-processing order ever stops being "later row wins its own cell".
//
// Also checks the wood side of the seam stays crisp, so the destination-style-aware clip still excludes the
// actually-artificial cell.
async function checkNaturalSeam(mossFirst) {
  await withHarness(async ({browser, origin}) => {
    const page = await browser.newPage({viewport: {width: SEAM_W * 64, height: SEAM_H * 64}});
    await page.goto(`${origin}/sheet?name=${mossFirst ? 'naturalSeamMossFirst' : 'naturalSeamGrassFirst'}`);
    await page.waitForFunction(() => window.sheetReady, null, {timeout: 20000});
    await page.waitForTimeout(150);

    const read = async (px, py) => page.evaluate(([px, py]) => {
      const canvas = document.querySelector('.tt-bg-floor');
      return Array.from(canvas.getContext('2d').getImageData(px, py, 1, 1).data);
    }, [px, py]);

    const seamX = SEAM_GRASS_CELL[0] * SEAM_PPS + Math.floor(SEAM_PPS / 2);
    // A few pixels into moss from the shared grass/moss edge.
    const mossSideY = SEAM_MOSS_CELL[1] * SEAM_PPS + 2;
    const mossSide = await read(seamX, mossSideY);
    // A few pixels into grass from the same edge.
    const grassSideY = SEAM_GRASS_CELL[1] * SEAM_PPS + SEAM_PPS - 3;
    const grassSide = await read(seamX, grassSideY);
    // Just inside the wood cell, past the crisp seam's thin border stroke: should still read as pure wood,
    // confirming the fix did not also un-exclude the actually-artificial destination.
    const crispX = SEAM_WOOD_CELLS[0][0] * SEAM_PPS + 5;
    const crispY = SEAM_WOOD_CELLS[0][1] * SEAM_PPS + Math.floor(SEAM_PPS / 2);
    const crisp = await read(crispX, crispY);
    await page.close();

    const paintAt = (style, px, py) => {
      const paint = painter(style, SEAM_SEED, SEAM_W, SEAM_H);
      const [r, g, b] = paint((px + 0.5) / SEAM_PPS, (py + 0.5) / SEAM_PPS);
      return [r, g, b].map(v => Math.max(0, Math.min(255, Math.round(v))));
    };

    const pureMoss = paintAt('forest_moss', seamX, mossSideY);
    const pureGrass = paintAt('grass_meadow', seamX, grassSideY);

    // mossFirst=false: grass paints first, moss second -- moss's later bleed into grass survives (grassSide
    // is the blended point), and grass's earlier bleed into moss gets overwritten by moss's own later hard
    // pass (mossSide reads pure). mossFirst=true is the mirror image.
    const [blendedSide, blendedPure, blendedLabel] = mossFirst ? [mossSide, pureMoss, 'moss'] : [grassSide, pureGrass, 'grass'];
    const [purifiedSide, purifiedPure, purifiedLabel] = mossFirst ? [grassSide, pureGrass, 'grass'] : [mossSide, pureMoss, 'moss'];

    assert.ok(blendedSide.slice(0, 3).some((v, i) => Math.abs(v - blendedPure[i]) > 6),
      `${blendedLabel}'s side of the natural/natural seam read as pure unblended ${blendedLabel} ` +
      `${blendedSide.slice(0, 3)} (expected a visible blend away from ${blendedPure}) -- the other natural ` +
      `cell's soft blend may be getting punched out of a neighbouring NATURAL cell (${mossFirst ? 'moss' : 'grass'} painted first)`);

    for (let i = 0; i < 3; i += 1) {
      assert.ok(Math.abs(purifiedSide[i] - purifiedPure[i]) <= 2,
        `${purifiedLabel}'s side of the seam: channel ${i} read ${purifiedSide[i]}, expected ${purifiedPure[i]} ` +
        `(pure ${purifiedLabel}, since it painted after the other natural cell and its own later opaque redraw ` +
        `should have overwritten any earlier bleed) -- the paint-order assumption this test relies on may have shifted`);
    }

    const pureWood = paintAt('wood_palace', crispX, crispY);
    for (let i = 0; i < 3; i += 1) {
      assert.ok(Math.abs(crisp[i] - pureWood[i]) <= 2,
        `wood's side of the crisp seam: channel ${i} read ${crisp[i]}, expected ${pureWood[i]} -- the ` +
        `destination-style-aware clip may no longer be excluding the actually-artificial cell`);
    }
  });
}

test('a natural cell keeps its natural-to-natural blend next to a cell that is also beside an artificial floor (grass painted first)',
  {skip: process.env.OBJART_BROWSER !== '1'}, () => checkNaturalSeam(false));

test('a natural cell keeps its natural-to-natural blend next to a cell that is also beside an artificial floor (moss painted first)',
  {skip: process.env.OBJART_BROWSER !== '1'}, () => checkNaturalSeam(true));

// SON202r5 review (finding 1): board.js:321's destination-out punch removed every artificial destination cell
// from its row's own blend mask -- including cells that are themselves part of that same artificial row, with
// no seam to put them in `hardCells` in the first place. Reads the real board's composited pixel at the centre
// of a solid 3x3 wood_palace block (every neighbour of (4,4) is the same style, so it is a true interior cell
// with zero crisp sides) and compares it against `paintFloor()`'s own output -- the exact patch canvas board.js
// draws from -- read back independently via `window.readPatchPixel`. Two backgrounds so the bug can't hide
// behind one that happens to look like "nothing was drawn".
async function checkArtBlockCenter(bg) {
  await withHarness(async ({browser, origin}) => {
    const page = await browser.newPage({viewport: {width: ARTCENTER_W * 64, height: ARTCENTER_H * 64}});
    await page.goto(`${origin}/sheet?name=${bg === 'plain' ? 'artBlockCenterPlain' : 'artBlockCenterFlagstone'}`);
    await page.waitForFunction(() => window.sheetReady, null, {timeout: 20000});
    await page.waitForTimeout(150);

    const px = ARTCENTER_CENTER[0] * ARTCENTER_PPS + Math.floor(ARTCENTER_PPS / 2);
    const py = ARTCENTER_CENTER[1] * ARTCENTER_PPS + Math.floor(ARTCENTER_PPS / 2);
    const actual = await page.evaluate(([px, py]) => {
      const canvas = document.querySelector('.tt-bg-floor');
      return Array.from(canvas.getContext('2d').getImageData(px, py, 1, 1).data);
    }, [px, py]);
    const expected = await page.evaluate(
      ([style, seed, w, h, px, py]) => window.readPatchPixel(style, seed, w, h, px, py),
      [ARTCENTER_STYLE, ARTCENTER_SEED, ARTCENTER_W, ARTCENTER_H, px, py]);
    await page.close();

    assert.ok(actual[3] > 250,
      `artificial block's centre cell (no seam on any side) should be fully opaque on '${bg}' background; ` +
      `read alpha ${actual[3]} -- the destination-out punch may be erasing the patch's own interior`);
    for (let i = 0; i < 3; i += 1) {
      assert.ok(Math.abs(actual[i] - expected[i]) <= 2,
        `channel ${i}: block centre on '${bg}' background read ${actual[i]}, expected ${expected[i]} ` +
        `(paintFloor()'s own output) -- the patch's interior may be getting erased or replaced by the background`);
    }
  });
}

test("an artificial block's centre cell (no seam on any side) keeps its interior with Blend enabled (plain background)",
  {skip: process.env.OBJART_BROWSER !== '1'}, () => checkArtBlockCenter('plain'));

test("an artificial block's centre cell (no seam on any side) keeps its interior with Blend enabled (flagstone background)",
  {skip: process.env.OBJART_BROWSER !== '1'}, () => checkArtBlockCenter('flagstone'));

// SON202r5 review (finding 1 continued): the most extreme case -- a whole map painted as a single artificial
// style has no internal seam anywhere, so `hardCells` never gains a single member and, pre-fix, nothing on the
// entire map would have survived the destination-out punch. Samples five points spread across the map (all
// four corners plus the centre), not just one, since the bug's footprint here is the whole map.
test('a whole-map artificial patch (no internal seams anywhere) keeps its entire interior with Blend enabled',
  {skip: process.env.OBJART_BROWSER !== '1'}, async () => {
  await withHarness(async ({browser, origin}) => {
    const page = await browser.newPage({viewport: {width: WHOLEMAP_W * 64, height: WHOLEMAP_H * 64}});
    await page.goto(`${origin}/sheet?name=wholeMap`);
    await page.waitForFunction(() => window.sheetReady, null, {timeout: 20000});
    await page.waitForTimeout(150);

    const read = async (px, py) => page.evaluate(([px, py]) => {
      const canvas = document.querySelector('.tt-bg-floor');
      return Array.from(canvas.getContext('2d').getImageData(px, py, 1, 1).data);
    }, [px, py]);
    const expectedAt = async (px, py) => page.evaluate(
      ([style, seed, w, h, px, py]) => window.readPatchPixel(style, seed, w, h, px, py),
      [WHOLEMAP_STYLE, WHOLEMAP_SEED, WHOLEMAP_W, WHOLEMAP_H, px, py]);

    const samplePoints = [
      [0, 0], [WHOLEMAP_W - 1, 0], [0, WHOLEMAP_H - 1], [WHOLEMAP_W - 1, WHOLEMAP_H - 1],
      [Math.floor(WHOLEMAP_W / 2), Math.floor(WHOLEMAP_H / 2)],
    ];
    for (const [cx, cy] of samplePoints) {
      const px = cx * WHOLEMAP_PPS + Math.floor(WHOLEMAP_PPS / 2);
      const py = cy * WHOLEMAP_PPS + Math.floor(WHOLEMAP_PPS / 2);
      const actual = await read(px, py);
      const expected = await expectedAt(px, py);
      assert.ok(actual[3] > 250, `cell (${cx},${cy}) of the whole-map patch should be fully opaque; read alpha ${actual[3]}`);
      for (let i = 0; i < 3; i += 1) {
        assert.ok(Math.abs(actual[i] - expected[i]) <= 2,
          `cell (${cx},${cy}) channel ${i}: read ${actual[i]}, expected ${expected[i]} (paintFloor()'s own output)`);
      }
    }
    await page.close();
  });
});

// SON202r5 review (finding 1 continued): "Legacy wood, tiles, and other artificial styles are affected too."
// Same solid-3x3-block-with-an-interior shape as the block-centre scene above, but with a legacy, pre-SON202
// style (`wood`) that predates this lane and shares board.js's one compositing path with the new indoor styles
// -- so a map saved before this lane ever ran hits the exact same interior-eating bug.
test("a legacy (pre-SON202) artificial style's block centre keeps its interior with Blend enabled",
  {skip: process.env.OBJART_BROWSER !== '1'}, async () => {
  await withHarness(async ({browser, origin}) => {
    const page = await browser.newPage({viewport: {width: LEGACY_W * 64, height: LEGACY_H * 64}});
    await page.goto(`${origin}/sheet?name=legacyMap`);
    await page.waitForFunction(() => window.sheetReady, null, {timeout: 20000});
    await page.waitForTimeout(150);

    const px = LEGACY_CENTER[0] * LEGACY_PPS + Math.floor(LEGACY_PPS / 2);
    const py = LEGACY_CENTER[1] * LEGACY_PPS + Math.floor(LEGACY_PPS / 2);
    const actual = await page.evaluate(([px, py]) => {
      const canvas = document.querySelector('.tt-bg-floor');
      return Array.from(canvas.getContext('2d').getImageData(px, py, 1, 1).data);
    }, [px, py]);
    const expected = await page.evaluate(
      ([style, seed, w, h, px, py]) => window.readPatchPixel(style, seed, w, h, px, py),
      [LEGACY_STYLE, LEGACY_SEED, LEGACY_W, LEGACY_H, px, py]);
    await page.close();

    assert.ok(actual[3] > 250,
      `legacy '${LEGACY_STYLE}' block's centre cell should be fully opaque; read alpha ${actual[3]} -- ` +
      `legacy artificial styles share the same compositing path and the same bug`);
    for (let i = 0; i < 3; i += 1) {
      assert.ok(Math.abs(actual[i] - expected[i]) <= 2,
        `channel ${i}: legacy block centre read ${actual[i]}, expected ${expected[i]} (paintFloor()'s own output)`);
    }
  });
});
