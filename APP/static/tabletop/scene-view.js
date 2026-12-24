// The painted battlefield behind and above the tokens: two canvases that always cover the visible part of the board.
// The board says what is there (setMap, setAreas, setThings, setSight, setLight ...); this file decides when to draw.
// A quiet table draws nothing. Living areas draw 30 times a second; moves and short effects as often as the screen can.
import {createScene} from "../scene/scene.js";
import {names, sceneMap, lightOf} from "../scene/map.js";
import rows from "../scene/catalog.json" with {type: "json"};

const BASE = "/static/scene/";
export const CATALOG = {...rows, byName: names([...rows.props, ...rows.walls])};

const small = () => Math.min(globalThis.screen?.width || 1e4, globalThis.screen?.height || 1e4) < 700;   // a phone: a third of the pixels, a third of the memory
const still = () => globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

// The board's CELL pixels a square; live() is asked before each frame: {moving, creatures: [[x, y, r, above]], lamps, shifts}.
export function createSceneView(under, over, {cell, live, ready = () => {}}) {
  let drawn, scene = null, wanted = null, held = null, loading = false, frame = 0, dirty = false, last = 0, size = [0, 0], view = {x: 0, y: 0, zoom: 1};
  const first = new Promise(done => { drawn = done; });   // the first map stands on the board
  const now = {areas: [], sight: [null, null], light: [null], things: [], roofs: [], grid: .35};
  const lost = () => { scene = null; wanted ||= held; shown(); };   // the graphics card took its memory back (a phone does, in the background)

  async function shown() {
    if (loading) return;
    loading = true;
    try {
      // Made at once, before the map is known: its programs are ready by the time the map arrives.
      scene ||= createScene(under, over, {base: BASE, catalog: CATALOG, budget: small() ? 6e6 : 11e6, lost});
      if (!wanted) return;
      while (wanted) {
        await null;   // the areas that belong to the ground come right after the map: one painting for both
        const {map, terrain} = held = wanted;
        wanted = null;
        const next = sceneMap(map, CATALOG, terrain);
        if (map.background?.url) next.photo = await photo(map);
        await scene.load(next, lightOf(map));
      }
      scene.onPicture(request);
      apply();
      under.classList.add("is-ready"); over.classList.add("is-ready");
      ready();
    } catch (error) {
      under.dataset.error = error.message;   // the fight still works: tokens, squares and rules are not drawn here
    } finally { loading = false; if (wanted || held) drawn(); }
  }
  // The map maker's own picture, cut to the board as they asked, on its transparent surround.
  async function photo({background, width, height}) {
    const image = await createImageBitmap(await (await fetch(background.url)).blob()), k = Math.min(64, 4096 / Math.max(width, height));
    const canvas = new OffscreenCanvas(width * k, height * k), pen = canvas.getContext("2d"), [w, h] = [canvas.width, canvas.height];
    const fill = Math.max(w / image.width, h / image.height), dw = background.fit === "stretch" ? w : image.width * fill, dh = background.fit === "stretch" ? h : image.height * fill;
    pen.globalAlpha = background.opacity ?? 1;
    pen.drawImage(image, (w - dw) / 2, (h - dh) / 2, dw, dh);
    return createImageBitmap(canvas, {premultiplyAlpha: "premultiply"});
  }
  function apply() {
    scene.setGrid(now.grid); scene.setRoofs(now.roofs); scene.setSight(...now.sight); scene.setLight(...now.light); scene.setThings(now.things); scene.setAreas(now.areas);
    request();
  }
  const set = (name, method) => (...values) => { now[name] = name === "sight" || name === "light" ? values : values[0]; if (scene && !loading) { scene[method](...values); request(); } };

  function request() { dirty = true; frame ||= globalThis.requestAnimationFrame?.(tick) || 0; }
  // The board has just moved: the picture moves with it in the same frame.
  function follow() { globalThis.cancelAnimationFrame?.(frame); dirty = true; tick(performance.now()); }
  function tick(time) {
    frame = 0;
    if (!scene || loading || document.hidden) return;
    const state = live(), seconds = time / 1000, quick = state.moving || scene.alive(seconds), slow = scene.moving() && !still();
    if (dirty || quick && time > last || slow && time - last > 30) {
      dirty = false; last = time;
      const [w, h] = size, square = cell * view.zoom, sharp = Math.min(globalThis.devicePixelRatio || 1, 2, Math.sqrt(5.5e6 / Math.max(w * h, 1)));
      for (const canvas of [under, over]) Object.assign(canvas.style, {width: `${w}px`, height: `${h}px`, transform: `scale(${1 / view.zoom}) translate(${-view.x}px, ${-view.y}px)`});
      scene.setCreatures(state.creatures); scene.moveLamps(state.lamps);
      for (const [id, shift] of state.shifts) scene.shiftArea(id, shift);
      if (w && h) scene.draw({x: -view.x / square, y: -view.y / square, w: w / square, h: h / square}, [Math.round(w * sharp), Math.round(h * sharp)], seconds);
    }
    if (quick || slow || dirty) frame = requestAnimationFrame(tick);
  }
  globalThis.document?.addEventListener?.("visibilitychange", request);
  shown();

  return {
    request, first,
    setMap(map, terrain) { wanted = {map, terrain}; shown(); },
    setView(next, w, h) { view = next; size = [w, h]; follow(); },
    setAreas: set("areas", "setAreas"), setThings: set("things", "setThings"), setRoofs: set("roofs", "setRoofs"), setGrid: set("grid", "setGrid"),
    setSight: set("sight", "setSight"), setLight: set("light", "setLight"),
    wipe() { scene?.wipe(); },
    burst(row) { if (scene && !loading && !document.hidden && !still()) { scene.burst(row); request(); } },
    get catalog() { return CATALOG; },
  };
}
