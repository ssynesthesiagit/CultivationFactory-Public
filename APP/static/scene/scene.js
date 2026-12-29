// The fight table's picture. One WebGL2 context paints two canvases: the scene under the creatures (ground, props,
// areas) and the sky above them (smoke, crowns, roofs). The still map is painted once into two textures; a frame is
// then one quad per canvas plus the areas that move.
import {QUAD, GROUND, SPRITE_V, SPRITE, HEIGHT, LIGHT, NOISE, MASS, SHOW, VEIL, CANOPY, WEATHER, THING, THING_V} from "./bake.js";
import {AREA_V, LOOKS, MATERIALS, EDGE, MARK, MARKS, BURST, BURSTS, program as look} from "./effects.js";

const KIND = {circle: 0, cone: 1, line: 2, square: 3, ring: 4, cells: 5};
const HARD = /^(stone|wood|tile)_floor$/;   // laid stone and boards keep their pattern and a crisp edge
const LIGHTS = {   // to = towards the sun; slope = how steeply it stands; lamp = how much brighter lamps look in it
  dawn: {sun: [2.1, 1.35, .85], sky: [.72, .74, .92], slope: .8, to: [.93, -.37]},
  day: {sun: [2.0, 1.80, 1.44], sky: [.92, 1.03, 1.16], slope: 1.5, to: [-.78, -.63]},
  dusk: {sun: [2.3, 1.25, .62], sky: [.62, .60, .86], slope: .8, to: [-.93, -.37]},
  night: {sun: [.34, .50, .86], sky: [.23, .31, .56], lamp: 2.4, slope: 1.2, to: [-.78, -.63]},
  underground: {sun: [.70, .62, .52], sky: [.86, .84, .86], slope: 2.6, to: [-.78, -.63]},
};
const WEATHERS = {mist: 1, rain: 2, snow: 3};
const BIRTH = .7, DEATH = .9, EASE = .28;   // seconds: an area spreads, an area goes out, a thing swings, slides or breaks
const pace = look => look === "aim" ? .15 : 1;   // where a power would land answers at once
const random = n => { const v = Math.sin(n * 127.1 + 11.7) * 43758.5453; return v - Math.floor(v); };
const key = (x, y) => x + y * 4096;
const spread = (points, i) => { const v = points.map(p => p[i]); return [Math.min(...v), Math.max(...v)]; };
const linear = hex => [1, 3, 5].map(i => (parseInt((hex.length < 7 ? hex.replace(/\w/g, "$&$&") : hex).slice(i, i + 2), 16) / 255) ** 2);

export function createScene(under, over, air, {base = "/static/scene/", catalog, pxPerSquare = 128, budget = 11e6, lost = () => {}} = {}) {
  const canvas = new OffscreenCanvas(2, 2);
  canvas.addEventListener("webglcontextlost", lost, {once: true});
  const gl = canvas.getContext("webgl2", {alpha: true, premultipliedAlpha: true, antialias: false, depth: false, powerPreference: "low-power"});
  gl.getExtension("EXT_color_buffer_float"); gl.getExtension("EXT_color_buffer_half_float");   // some phones only have the second
  const show = [under, over, air].map(c => c.getContext("bitmaprenderer"));
  const ground = Object.fromEntries(catalog.ground.map(g => [g.id, g])), props = Object.fromEntries([...catalog.props, ...catalog.walls].map(p => [p.id, p]));
  const roofs = Object.fromEntries(catalog.roofs.map(p => [p.id, p])), corners = gl.createBuffer(), programs = new Map();
  gl.bindBuffer(gl.ARRAY_BUFFER, corners);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

  function start(vertex, fragment) {   // compiled in the background where the browser can; finish() waits for it
    const p = gl.createProgram();
    for (const [type, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
      const s = gl.createShader(type);
      gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(p, s);
    }
    ["corner", "iBox", "iMore"].forEach((name, i) => gl.bindAttribLocation(p, i, name)); gl.linkProgram(p);
    return {p};
  }
  function finish(entry) {
    if (entry.at) return entry;
    if (!gl.getProgramParameter(entry.p, gl.LINK_STATUS)) throw Error(gl.getAttachedShaders(entry.p).map(s => gl.getShaderInfoLog(s)).join("\n") || gl.getProgramInfoLog(entry.p));
    entry.at = {};
    for (let i = gl.getProgramParameter(entry.p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) {
      const u = gl.getActiveUniform(entry.p, i), name = u.name.replace("[0]", "");
      entry.at[name] = {where: gl.getUniformLocation(entry.p, u.name), type: u.type, size: u.size};
    }
    return entry;
  }
  const warm = (key, vertex, fragment) => { if (!programs.has(key)) programs.set(key, start(vertex, fragment)); return programs.get(key); };
  function use(key, vertex, fragment, values) {
    const {p, at} = finish(warm(key, vertex, fragment));
    gl.useProgram(p);
    set(at, values);
    return at;
  }
  function set(at, values) {
    let unit = 0;
    for (const [name, v] of Object.entries(values)) {
      const u = at[name];
      if (!u) { if (v?.tex) unit++; continue; }
      if (v?.tex) { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(v.kind || gl.TEXTURE_2D, v.tex); gl.uniform1i(u.where, unit++); }
      else if (u.type === gl.INT) gl.uniform1iv(u.where, [].concat(v));
      else if (u.type === gl.FLOAT) gl.uniform1fv(u.where, [].concat(v));
      else if (u.type === gl.FLOAT_VEC2) gl.uniform2fv(u.where, v);
      else if (u.type === gl.FLOAT_VEC3) gl.uniform3fv(u.where, v);
      else gl.uniform4fv(u.where, v);
    }
  }
  const quad = () => gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

  function texture(w, h, format = gl.RGBA8, {mip = false, wrap = gl.CLAMP_TO_EDGE, layers = 0} = {}) {
    const kind = layers ? gl.TEXTURE_2D_ARRAY : gl.TEXTURE_2D, tex = gl.createTexture(), levels = mip ? Math.floor(Math.log2(Math.max(w, h))) + 1 : 1;
    gl.bindTexture(kind, tex);
    layers ? gl.texStorage3D(kind, levels, format, w, h, layers) : gl.texStorage2D(kind, levels, format, w, h);
    gl.texParameteri(kind, gl.TEXTURE_MIN_FILTER, mip ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
    gl.texParameteri(kind, gl.TEXTURE_WRAP_S, wrap); gl.texParameteri(kind, gl.TEXTURE_WRAP_T, wrap);
    return {tex, kind, w, h};
  }
  function target(...textures) {
    const f = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, f);
    textures.forEach((t, i) => gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0 + i, gl.TEXTURE_2D, t.tex, 0));
    gl.drawBuffers(textures.map((t, i) => gl.COLOR_ATTACHMENT0 + i));
    gl.viewport(0, 0, textures[0].w, textures[0].h);
    return f;
  }
  const mips = t => { gl.bindTexture(t.kind, t.tex); gl.generateMipmap(t.kind); };
  const drop = (...ts) => ts.forEach(t => gl.deleteTexture(t.tex));

  for (const [name, ...text] of [["mark", AREA_V, MARK], ["sprite", SPRITE_V, SPRITE], ["height", SPRITE_V, HEIGHT], ["light", QUAD, LIGHT], ["show", AREA_V, SHOW], ["veil", AREA_V, VEIL], ["canopy", AREA_V, CANOPY], ["thing", THING_V, THING],
    ["mass", SPRITE_V, MASS("paint")], ["massHigh", SPRITE_V, MASS("height")]]) warm(name, ...text);
  const noise = texture(512, 512, gl.RGBA16F, {mip: true, wrap: gl.REPEAT});
  gl.deleteFramebuffer((() => { const f = target(noise); use("noise", QUAD, NOISE, {uSize: [1, 1]}); quad(); mips(noise); return f; })());

  // Every picture file has two halves: colour above, surface below.
  async function picture(file) {
    const raw = {premultiplyAlpha: "none", colorSpaceConversion: "none"}, blob = await (await fetch(`${base}${file}?${catalog.version}`)).blob(), both = await createImageBitmap(blob, raw), w = both.width, h = both.height / 2;
    const pair = await Promise.all([createImageBitmap(blob, 0, 0, w, h, {...raw, premultiplyAlpha: "premultiply"}), createImageBitmap(both, 0, h, w, h, raw)]);
    both.close();
    return pair;
  }
  function upload(bitmap, options) {
    const t = texture(bitmap.width, bitmap.height, gl.RGBA8, {mip: true, ...options});
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, bitmap);
    mips(t); bitmap.close();
    return t;
  }

  let leaving = [], map = null, still = null, crowns = null, high = null, houses = null, sun = LIGHTS.day, areas = [], creatures = [], fades = [1], homes = [0, 0], grid = .35, bursts = [];
  const flat = value => { const t = texture(1, 1); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(value)); return t; };
  const open = flat([255, 255, 255, 255]), shut = flat([0, 0, 0, 0]);
  let marks = shut;   // what the fight has left on the ground, as one picture of the map
  const sight = {from: open, to: open, known: open, since: null}, lamps = {level: open, at: [0, 0, 0, 0], color: [0, 0, 0], count: 0};

  async function load(next, light = "day") {
    const t0 = performance.now(), {width, height} = next, size = [width, height], masses = next.masses || [];
    const px = Math.floor(Math.min(pxPerSquare, Math.sqrt(budget / (width * height)), gl.getParameter(gl.MAX_TEXTURE_SIZE) / Math.max(width, height)));
    const beds = [{look: next.ground}, ...next.features.filter(f => ground[f.look])], used = [...new Set([...beds, ...masses.filter(m => m.kind !== "roof")].map(b => b.look))];
    const tile = 512, rows = placed(next), sheets = new Map();
    warm("ground" + beds.length, QUAD, GROUND(beds.length));
    const [floors, sprites] = await Promise.all([
      Promise.all(used.map(id => picture(ground[id].file))),
      Promise.all([...new Set(rows.map(r => r.file))].map(async f => [f, await picture(`props/${f}.webp`)])),
    ]);
    const t1 = performance.now();
    gl.bindTexture(gl.TEXTURE_2D_ARRAY, null);
    const [diff, relief] = [0, 1].map(k => {
      const t = texture(tile, tile, gl.RGBA8, {mip: true, wrap: gl.REPEAT, layers: used.length});
      floors.forEach((pair, i) => { gl.texSubImage3D(t.kind, 0, 0, 0, i, tile, tile, 1, gl.RGBA, gl.UNSIGNED_BYTE, pair[k]); pair[k].close(); });
      mips(t);
      return t;
    });
    const mask = masks(beds, width, height), W = width * px, H = height * px;
    for (const [f, [pic, surf]] of sprites) { const wrap = {wrap: rows.find(r => r.file === f).strip ? gl.REPEAT : gl.CLAMP_TO_EDGE}; sheets.set(f, [upload(pic, wrap), upload(surf, wrap)]); }

    if (high) drop(high);
    const color = texture(W, H), normal = texture(W, H);
    high = texture(W >> 1, H >> 1, gl.RG16F);
    let house = 0;
    const fields = masses.map((m, i) => ({m, ...field(m), house: m.canopy ? ++house : 0, seed: i * .377 % 1}));
    const raise = (canopy, name, part) => {
      for (const {m, t, box, seed} of fields) if (!!m.canopy === canopy) {
        const g = m.kind === "roof" ? roofs[m.look] : ground[m.look];
        use(name, SPRITE_V, MASS(part), {uDiff: diff, uRelief: relief, uField: t, uNoise: noise, uSize: size, uFieldBox: box, uBox: [box[0] + box[2] / 2, box[1] + box[3] / 2, box[2], box[3]], uTurn: [1, 0], uUV: [1, 0], uRise: [m.base || 0, m.high], uSeed: seed, uCanopy: canopy ? 1 : 0,
          uKind: {rock: 0, built: 1, roof: 2}[m.kind], uTex: Math.max(used.indexOf(m.look), 0), uSpan: g.squares || 4, uTint: g.tint || [1, 1, 1], uCap: g.cap || [1, 1, 1], uTile: g.tile || [0, 0]});
        quad();
      }
    };
    const per = pick => beds.map(b => pick(b, ground[b.look]));
    const fPaint = target(color, normal);
    gl.disable(gl.BLEND);
    use("ground" + beds.length, QUAD, GROUND(beds.length), {uDiff: diff, uRelief: relief, uMask: mask, uNoise: noise, uSize: size, uCount: beds.length, uKind: per((b, g) => ({water: 1, ice: 2})[g.family] || 0), uFlow: next.flow || [1, 0],
      uTex: per(b => used.indexOf(b.look)), uTint: per((b, g) => g.tint || [1, 1, 1]).flat(), uSpan: per((b, g) => g.squares), uHex: per((b, g) => HARD.test(g.family) ? 0 : 1),
      uEdge: per((b, g) => HARD.test(g.family) ? .02 : g.family === "water" ? .16 : g.family === "ice" ? .3 : g.family === "dirt" ? .42 : .8), uSink: per((b, g) => g.family === "water" ? .16 : HARD.test(g.family) ? -.03 : g.family === "dirt" ? .05 : 0)});
    quad();
    const paint = (list, key, fragment, more) => {
      gl.enable(gl.BLEND);
      const at = use(key, SPRITE_V, fragment, {uSize: size, uNoise: noise, ...more});
      for (const r of list) {
        const [pic, surf] = sheets.get(r.file);
        set(at, {uPic: pic, uSurf: surf, uBox: [r.x, r.y, r.w, r.h], uTurn: [Math.cos(r.turn), Math.sin(r.turn)], uUV: r.uv || [1, 0], uRise: [r.base, r.high], uTone: r.tone});
        quad();
      }
    };
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    const low = rows.filter(r => !r.canopy), tall = rows.filter(r => r.canopy);
    if (next.photo) {   // a picture the map maker brought along lies over the ground
      sheets.set("photo", [upload(next.photo), flat([128, 128, 0, 255])]);
      paint([{file: "photo", x: width / 2, y: height / 2, w: width, h: height, turn: 0, base: 0, high: 0, tone: [1, 1, 1, 0]}], "sprite", SPRITE, {});
    }
    raise(false, "mass", "paint"); paint(low, "sprite", SPRITE, {});
    const fHigh = target(high);
    gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND); gl.blendEquation(gl.MAX); raise(false, "massHigh", "height"); raise(true, "massHigh", "height"); paint(low, "height", HEIGHT, {uCanopy: 0}); paint(tall, "height", HEIGHT, {uCanopy: 1}); gl.blendEquation(gl.FUNC_ADD);
    if (houses && houses !== shut) drop(houses);
    houses = indexed(fields.filter(f => f.house), width, height);
    const L = sun = LIGHTS[light] || LIGHTS.day, lit = uCanopy => use("light", QUAD, LIGHT, {uColor: color, uNormal: normal, uHeight: high, uNoise: noise, uHouse: houses, uSize: size, uCanopy, uSun: L.sun, uSky: L.sky, uSlope: L.slope, uTo: L.to});
    if (still) drop(still, crowns);
    still = texture(W, H, gl.RGBA8, {mip: true});
    gl.disable(gl.BLEND);
    const fStill = target(still); lit(0); quad(); mips(still);
    gl.bindFramebuffer(gl.FRAMEBUFFER, fPaint); gl.viewport(0, 0, W, H); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); raise(true, "mass", "paint"); paint(tall, "sprite", SPRITE, {});
    crowns = texture(W, H, gl.RGBA8, {mip: true});
    gl.disable(gl.BLEND);
    const fCrowns = target(crowns); lit(1); quad(); mips(crowns);
    [fPaint, fHigh, fStill, fCrowns].forEach(f => gl.deleteFramebuffer(f));
    fields.forEach(f => drop(f.t));
    drop(diff, relief, mask, color, normal, ...[...sheets.values()].flat());
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    if (!map || marks === shut || map.width !== width || map.height !== height || map.ground !== next.ground) wipe(next);
    if (!WEATHERS[next.weather]) show[2].transferFromImageBitmap(null);
    map = next; fades = [1, ...fields.filter(f => f.house).map((f, i) => fades[i + 1] ?? 1)];
    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
    return {px, fetched: t1 - t0, painted: performance.now() - t1, bytes: W * H * 4 * 2 * 4 / 3};
  }

  function wipe({width, height}) {
    if (marks !== shut) drop(marks);
    const s = Math.min(48, Math.sqrt(budget / 6 / (width * height)));
    marks = texture(Math.ceil(width * s), Math.ceil(height * s));
    const f = target(marks);
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.deleteFramebuffer(f);
  }
  // Paints one mark, once. shape: the uniforms and box of an area, or of a round spot {uA, uB}.
  function stamp(name, box, shape, {rays = 0, drops = 0} = {}) {
    const {stain, cover, grain} = MARKS[name], f = target(marks);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    use("mark", AREA_V, MARK, {uNoise: noise, uHigh: high, uSize: [map.width, map.height], uView: [0, map.height, 1 / map.width, -1 / map.height], uBox: box, ...shape, uStain: stain, uMark: [cover, rays, drops, grain]});
    quad(); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.deleteFramebuffer(f);
  }

  // Every picture to lay down, lowest first.
  function placed(next) {
    const rows = [], tone = (p, k) => { const v = Math.sin(k * 91.7) * .5; return [...(p.tone || [1, 1, 1]).map((c, i) => c * (1 + v * [.13, .10, .06][i])), k % 7 / 7]; };
    next.props.forEach((q, k) => {
      const p = props[q.id];
      if (!p) return;
      const f = p.files[(q.variant || 0) % p.files.length], s = q.scale || 1;
      rows.push({file: f.file, x: q.x, y: q.y, w: f.w * s, h: f.h * s, turn: (q.rot || 0) * Math.PI / 180, base: q.base || 0, high: f.ft / 5 * s, canopy: !!p.canopy, order: (q.base || 0) * 5 + f.ft * s, tone: tone(p, k)});
    });
    (next.walls || []).forEach((wall, n) => {
      const p = props[wall.id], [a, b] = [wall.from, wall.to], len = Math.hypot(b[0] - a[0], b[1] - a[1]), turn = Math.atan2(b[1] - a[1], b[0] - a[0]), f = p.files[(wall.variant || 0) % p.files.length];
      rows.push({file: f.file, strip: true, x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2, w: len, h: f.h, turn, base: 0, high: f.ft / 5, order: f.ft, uv: [len / f.w, n * .37], tone: tone(p, n)});
    });
    return rows.sort((a, b) => a.order - b.order);
  }

  // The signed distance to a mass's outline, eight samples a square, positive inside.
  function field({cells, circle, outline}) {
    const s = 8, xs = outline ? spread(outline, 0) : circle ? [circle[0] - circle[2], circle[0] + circle[2]] : [Math.min(...cells.map(c => c[0])), Math.max(...cells.map(c => c[0])) + 1], ys = outline ? spread(outline, 1) : circle ? [circle[1] - circle[2], circle[1] + circle[2]] : [Math.min(...cells.map(c => c[1])), Math.max(...cells.map(c => c[1])) + 1];
    const box = [xs[0] - 1, ys[0] - 1, xs[1] - xs[0] + 2, ys[1] - ys[0] + 2], w = Math.ceil(box[2] * s), h = Math.ceil(box[3] * s), data = new Float32Array(w * h), own = new Set((cells || []).map(c => key(...c))), edges = [];
    for (const [x, y] of cells || []) {
      for (const [dx, dy, ...e] of [[0, -1, x, y, x + 1, y], [0, 1, x, y + 1, x + 1, y + 1], [-1, 0, x, y, x, y + 1], [1, 0, x + 1, y, x + 1, y + 1]]) if (!own.has(key(x + dx, y + dy))) {
        const last = edges.find(o => (e[1] === e[3] ? o[1] === o[3] && o[1] === e[1] && (o[2] === e[0] || o[0] === e[2]) : o[0] === o[2] && o[0] === e[0] && (o[3] === e[1] || o[1] === e[3])));
        if (last) { last[0] = Math.min(last[0], e[0]); last[1] = Math.min(last[1], e[1]); last[2] = Math.max(last[2], e[2]); last[3] = Math.max(last[3], e[3]); } else edges.push(e);
      }
    }
    // A line drawn there and back leads to a hole and is no edge.
    const sides = (outline || []).map((a, k) => [...a, ...outline[(k + 1) % outline.length]]), drawn = new Set(sides.map(String)), lines = sides.filter(([ax, ay, bx, by]) => !drawn.has(String([bx, by, ax, ay])));
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
      const x = box[0] + (i + .5) / s, y = box[1] + (j + .5) / s;
      if (circle) { data[j * w + i] = circle[2] - Math.hypot(x - circle[0], y - circle[1]); continue; }
      let best = 1e9;
      if (outline) {   // distance to the drawn line, below zero outside it
        let inside = false;
        lines.forEach(([ax, ay, bx, by]) => {
          const u = bx - ax, v = by - ay, t = Math.max(0, Math.min(1, ((x - ax) * u + (y - ay) * v) / (u * u + v * v || 1)));
          best = Math.min(best, (x - ax - u * t) ** 2 + (y - ay - v * t) ** 2);
          if ((ay <= y) !== (by <= y) && x < ax + (y - ay) * u / v) inside = !inside;
        });
        data[j * w + i] = Math.sqrt(best) * (inside ? 1 : -1); continue;
      }
      for (const [x0, y0, x1, y1] of edges) { const dx = Math.max(x0 - x, 0, x - x1), dy = Math.max(y0 - y, 0, y - y1); best = Math.min(best, dx * dx + dy * dy); }
      data[j * w + i] = Math.sqrt(best) * (own.has(key(Math.floor(x), Math.floor(y))) ? 1 : -1);
    }
    const t = texture(w, h, gl.R16F);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, w, h, gl.RED, gl.FLOAT, data);
    return {t, box, w, h, data};
  }
  // Which roof lies over each place, so a house can open on its own; +128 over its rooms, not its walls.
  function indexed(list, width, height) {
    if (!list.length) return shut;
    const s = 8, data = new Uint8Array(width * s * height * s);
    for (const f of list) for (let j = 0, rooms = new Set(f.m.rooms.map(c => c.join())); j < f.h; j++) for (let i = 0; i < f.w; i++) {
      const x = Math.round(f.box[0] * s) + i, y = Math.round(f.box[1] * s) + j;
      if (f.data[j * f.w + i] > -.42 && x >= 0 && y >= 0 && x < width * s && y < height * s) data[y * width * s + x] = f.house + (rooms.has(`${Math.floor(x / s)},${Math.floor(y / s)}`) ? 128 : 0);
    }
    const t = texture(width * s, height * s, gl.R8);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, width * s, height * s, gl.RED, gl.UNSIGNED_BYTE, data);
    return t;
  }

  // Where each ground lies, as soft pictures with a margin of two squares.
  function masks(beds, width, height) {
    const s = 16, w = (width + 4) * s, h = (height + 4) * s, t = texture(w, h, gl.R8, {layers: beds.length}), raw = new OffscreenCanvas(w, h), c = new OffscreenCanvas(w, h), pen = c.getContext("2d");
    beds.forEach((bed, i) => {
      if (!i) return;
      const family = ground[bed.look].family;
      const plain = raw.getContext("2d");
      plain.setTransform(1, 0, 0, 1, 0, 0); plain.fillStyle = "#000"; plain.fillRect(0, 0, w, h);
      plain.setTransform(s, 0, 0, s, 2 * s, 2 * s); plain.fillStyle = plain.strokeStyle = "#fff"; plain.lineCap = plain.lineJoin = "round"; plain.lineWidth = bed.width || 0;
      if (bed.cells) bed.cells.forEach(([x, y]) => plain.fillRect(x, y, 1, 1));
      else { plain.beginPath(); (bed.path || bed.area).forEach(([x, y], k) => k ? plain.lineTo(x, y) : plain.moveTo(x, y));
      bed.area ? (plain.closePath(), plain.fill()) : plain.stroke(); }
      pen.filter = `blur(${(HARD.test(family) ? .07 : family === "water" ? .62 : .5) * s}px)`;
      pen.drawImage(raw, 0, 0);
      gl.texSubImage3D(t.kind, 0, 0, 0, i, w, h, 1, gl.RED, gl.UNSIGNED_BYTE, c);
    });
    return t;
  }

  // What the viewer sees now and has seen, as pictures whose alpha is the answer; null = everything. A change flows in.
  function setSight(seen, known) {
    const up = c => { if (!c) return open; const t = texture(c.width, c.height); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, c); return t; };
    for (const t of [sight.from, sight.known]) if (t !== open && t !== sight.to) drop(t);
    const fresh = sight.known === open && sight.to === open;
    sight.from = fresh ? null : sight.to; sight.to = up(seen); sight.known = up(known); sight.since = null; sight.from ||= sight.to;
  }
  // levels: one number per square (0 dark, 1 dim, 2 bright) or null; sources: {x, y, reach, full, color} in squares.
  function setLight(levels, sources = []) {
    if (lamps.level !== open) drop(lamps.level);
    lamps.level = open;
    if (levels) {
      const w = map.width, h = map.height, data = Uint8Array.from(levels, v => v * 127.5);
      lamps.level = texture(w, h, gl.R8);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, w, h, gl.RED, gl.UNSIGNED_BYTE, data); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
    }
    moveLamps(sources);
  }
  function moveLamps(sources) {
    const list = [...sources].sort((a, b) => b.reach - a.reach).slice(0, 24);   // the furthest-reaching ones, if there are more
    lamps.count = list.length;
    if (list.length) { lamps.at = list.flatMap(l => [l.x, l.y, l.reach, l.full]); lamps.color = list.flatMap(l => linear(l.color || "#fff1c4")); }
  }

  // Pictures of things, fetched the first time one is needed.
  const pictures = new Map();
  let arrived = () => {};
  function sheet(file) {
    if (!pictures.has(file)) {
      pictures.set(file, null);
      picture(`props/${file}.webp`).then(([a, b]) => { pictures.set(file, [upload(a), upload(b)]); arrived(); });
    }
    return pictures.get(file);
  }
  const instances = gl.createBuffer();
  let things = [], stood = null, easing = 0;
  // rows: {look, x, y, rot, scale, variant, show, tone}; grouped by picture, each group is one draw.
  function batches(rows) {
    const by = new Map();
    for (const q of rows) {
      const p = props[q.look], f = p.files[(q.variant || 0) % p.files.length], s = q.scale || 1, a = (q.rot || 0) * Math.PI / 180;
      if (!by.has(f.file)) { by.set(f.file, {file: f.file, span: [f.w, f.h], data: []}); sheet(f.file); }
      by.get(f.file).data.push(q.x, q.y, f.w * s, f.h * s, Math.cos(a), Math.sin(a), q.tone || 1, Math.min(63, Math.round(f.ft / 5 * s * 16)) + (q.show ?? 1) * .999);
    }
    return [...by.values()].map(b => ({...b, data: new Float32Array(b.data)}));
  }
  function lay(groups, shared, more) {
    gl.bindBuffer(gl.ARRAY_BUFFER, instances);
    for (const b of groups) {
      const sheets = pictures.get(b.file);
      if (!sheets) continue;
      use("thing", THING_V, THING, {...shared, uPic: sheets[0], uSurf: sheets[1], uTo: sun.to, uSun: sun.sun, uSky: sun.sky, uSpan: b.span, uShown: 1, ...more});
      gl.bufferData(gl.ARRAY_BUFFER, b.data, gl.DYNAMIC_DRAW);
      for (const k of [1, 2]) { gl.enableVertexAttribArray(k); gl.vertexAttribPointer(k, 4, gl.FLOAT, false, 32, (k - 1) * 16); gl.vertexAttribDivisor(k, 1); }
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, b.data.length / 8);
    }
    gl.disableVertexAttribArray(1); gl.disableVertexAttribArray(2);
  }

  // rows: {id, look, x, y, rot, scale, broken ...}. What swings, slides or breaks does so before the eye.
  function setThings(rows) {
    const now = performance.now() / 1000, next = new Map();
    for (const row of rows.filter(q => props[q.look])) {
      const had = stood?.get(row.id), same = had && ["x", "y", "rot", "look"].every(k => had.row[k] === row[k]);
      next.set(row.id, same ? {...had, row} : {row, from: had && at(had, now), since: stood ? now : -9});
      if (stood && !same) easing = now + EASE;
      if (had && row.broken && !had.row.broken) burst({kind: "fall", to: [row.x, row.y], size: 1.1, ms: 700, mark: {kind: "dust", size: 1.1, rays: 1}});
    }
    stood = next; things = null;
  }
  function at({row, from, since}, now) {
    const t = Math.min((now - since) / EASE, 1), k = t * t * (3 - 2 * t);
    if (t >= 1) return row;
    if (!from || from.look !== row.look) return {...row, show: k};
    const turn = ((row.rot - from.rot + 540) % 360 + 360) % 360 - 180;
    return {...row, x: from.x + (row.x - from.x) * k, y: from.y + (row.y - from.y) * k, rot: from.rot + turn * k};
  }
  function standing() {
    if (things) return things;
    const now = performance.now() / 1000, rows = batches([...(stood?.values() || [])].flatMap(q => q.from && q.from.look !== q.row.look && now - q.since < EASE ? [{...q.from, show: 1 - (now - q.since) / EASE}, at(q, now)] : [at(q, now)]));
    if (now > easing) things = rows;
    return rows;
  }

  // Areas, in squares: {id, material, tone, amount, shape: {kind, x, y, dir, r, half, inner}, cells, out, solid, known, shown, top, above, edge, show, seed, shift}.
  // cells = the squares the rules count; out = squares inside the true shape they do not; known = remembered squares; top = its height.
  const kept = new Map();
  function setAreas(rows) {
    const live = new Set();
    areas = rows.map(a => {
      const want = JSON.stringify([a.material, a.shape, a.cells, a.out, a.known, a.solid]), M = MATERIALS[a.material] || MATERIALS.generic;
      live.add(a.id);
      let had = kept.get(a.id);
      if (had?.want !== want) { const born = had?.born; if (had) drop(had.out); kept.set(a.id, had = {want, born, ...plan(a)}); }
      const tone = M.tone && !a.tone ? M.tone : linear(a.tone || "#8f97a3").map(v => v * (M.self ? 1.5 : 1));
      const second = MATERIALS[a.secondary];
      const accent = second && {look: second.look, uTone: second.tone || linear("#8f97a3"), uDeep: second.deep, uK: second.k, uSelf: second.self ? 1 : 0, uForge: 2};
      return had.row = {id: a.id, look: M.look, accent, had, above: a.above, fill: a.fill ?? 1, edge: a.edge, shift: a.shift || [0, 0], leaves: M.leaves, bits: pieces(a, M, second),
        values: {uKind: KIND[a.shape.kind], uA: [a.shape.x || 0, a.shape.y || 0, ...(a.shape.dir || [1, 0])], uB: [a.shape.r || 0, a.shape.half || 0, a.shape.inner || 0, a.top ?? 99], uSeed: a.seed || 0, uShow: a.show ?? 1, uTone: tone, uDeep: M.deep, uK: a.k || M.k, uForge: a.forged ? 1 : 0, uSelf: M.self ? 1 : 0}};
    });
    for (const [id, had] of kept) if (!live.has(id)) { kept.delete(id); leaving.push(had); }
    for (const a of areas.flatMap(a => a.accent ? [a, a.accent] : [a])) for (const side of ["under", "over"]) warm(a.look + side, AREA_V, look(a.look, side));
    if (areas.length) warm("edge", AREA_V, EDGE);
  }
  // What lies in an area. In a wall the first kind stands close together, square by square.
  function pieces(a, {bits = []}, second) {
    if (second?.bits) bits = bits.concat(second.bits.map(([id, share, scale]) => [id, share * .32, scale]));
    return batches(bits.flatMap(([id, share, scale], n) => (a.shown || a.cells).flatMap(([x, y]) => {
      const r = k => random(x * 31.7 + y * 17.3 + (a.seed || 0) * 91 + n * 7.9 + k), body = a.wall && !n, away = body ? .22 : .55;
      return body || r(1) < share ? [{look: id, x: x + .5 + (r(2) - .5) * away, y: y + .5 + (r(3) - .5) * away, rot: r(4) * 360, scale: (body ? 1.05 / Math.max(props[id].w, props[id].h) : scale) * (.8 + r(5) * .45), variant: Math.floor(r(6) * 9), tone: .8 + r(7) * .4}] : [];
    })));
  }
  function plan(a) {
    const s = a.shape, reach = Math.max(LOOKS[(MATERIALS[a.material] || MATERIALS.generic).look].reach, s.kind === "cells" || a.out?.length ? 1.5 : 0), d = s.dir || [1, 0];
    const xs = [], ys = [], wide = (x, y, r) => { xs.push(x - r, x + r); ys.push(y - r, y + r); };
    if (s.kind === "cells") a.cells.forEach(([x, y]) => wide(x + .5, y + .5, .5));
    else if (s.kind === "line") { wide(s.x, s.y, s.half); wide(s.x + d[0] * s.r, s.y + d[1] * s.r, s.half); }
    else wide(s.x, s.y, s.r);
    const box = [Math.max(Math.min(...xs) - reach, -reach), Math.max(Math.min(...ys) - reach, -reach), Math.min(Math.max(...xs), map.width) + reach, Math.min(Math.max(...ys), map.height) + reach];
    const from = s.kind === "cells" ? [a.cells[0][0] + .5, a.cells[0][1] + .5] : [s.x, s.y], far = Math.hypot(Math.max(from[0] - box[0], box[2] - from[0]), Math.max(from[1] - box[1], box[3] - from[1]));
    return {box, from: [...from, far], out: bounds(a, box), outBox: [box[0], box[1], box[2] - box[0], box[3] - box[1]]};
  }
  // Four samples a square: red = depth inside squares the rules took out, blue = distance to the area's own squares, green = remembered.
  // Inside a solid square both sides meet halfway, so an area lies right against a thin wall and does not leak behind it.
  function bounds(a, box) {
    const s = 4, w = Math.ceil((box[2] - box[0]) * s), h = Math.ceil((box[3] - box[1]) * s), data = new Uint8Array(w * h * 4), everywhere = a.known === "all";
    // One byte a square, two spare squares all round.
    const W = Math.ceil(box[2] - box[0]) + 7, H = Math.ceil(box[3] - box[1]) + 7, X = Math.floor(box[0]) - 3, Y = Math.floor(box[1]) - 3, mark = new Uint8Array(W * H), put = (cells, bit) => { for (const [x, y] of cells) if (x >= X && y >= Y && x < X + W && y < Y + H) mark[(y - Y) * W + x - X] |= bit; };
    put(a.cells, 1); put(a.out || [], 2); put(a.solid || [], 4); if (!everywhere) put(a.known || [], 8);
    const near = (x, y, test) => { const cx = Math.floor(x), cy = Math.floor(y); let best = 2.5; for (let v = cy - 2; v < cy + 3; v++) for (let u = cx - 2; u < cx + 3; u++) if (test(mark[(v - Y) * W + u - X])) { const dx = Math.max(u - x, 0, x - u - 1), dy = Math.max(v - y, 0, y - v - 1); best = Math.min(best, Math.hypot(dx, dy)); } return best; };
    const code = d => Math.max(0, Math.min(255, (d + 2) / 5 * 255)), byCells = a.shape.kind === "cells", cuts = a.out?.length > 0;
    const union = byCells && new Float32Array(w * h), cut = cuts && new Float32Array(w * h);
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
      const x = box[0] + (i + .5) / s, y = box[1] + (j + .5) / s, at = j * w + i, inside = near(x, y, k => k & 1), here = mark[(Math.floor(y) - Y) * W + Math.floor(x) - X], half = here & 4 ? .5 : 1;
      if (cuts) cut[at] = (inside - near(x, y, k => k & 2)) * half;
      if (byCells) union[at] = (inside - near(x, y, k => !(k & 5))) * half;
      data[at * 4 + 1] = everywhere || here & 8 ? 255 : 0; data[at * 4 + 3] = 255;
    }
    // Steps of squares become slanted and round lines. The middle of every square stays on its own side of the border.
    const round = (field, taken) => {
      for (let pass = 0; pass < 3; pass++) for (const [step, line, lines, size] of [[1, w, h, w], [w, 1, w, h]]) {
        const was = field.slice();
        for (let l = 0; l < lines; l++) for (let i = 0; i < size; i++) { let sum = 0, n = 0; for (let k = Math.max(0, i - 2); k < Math.min(size, i + 3); k++) { sum += was[l * line + k * step]; n++; } field[l * line + i * step] = sum / n; }
      }
      // A row one square wide stays one band: from the middle of each square to the middle of the next, straight or aslant.
      const line = (x, y, a, b, c, d) => { const p = c - a, q = d - b, t = Math.max(0, Math.min(1, ((x - a) * p + (y - b) * q) / (p * p + q * q))); return Math.hypot(x - a - p * t, y - b - q * t); };
      const band = (x, y, u, v) => {
        const is = (a, b) => mark[(v + b - Y) * W + u + a - X] & 1, own = is(0, 0);
        let best = own ? Math.hypot(x, y) : 9;
        for (const a of [-1, 1]) {
          if (own && is(a, 0)) best = Math.min(best, line(x, y, 0, 0, a, 0));
          if (own && is(0, a)) best = Math.min(best, line(x, y, 0, 0, 0, a));
          for (const b of [-1, 1]) if (own && is(a, b)) best = Math.min(best, line(x, y, 0, 0, a, b)); else if (!own && is(a, 0) && is(0, b)) best = Math.min(best, line(x, y, a, 0, 0, b));
        }
        return best - .38;
      };
      for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
        const x = box[0] + (i + .5) / s, y = box[1] + (j + .5) / s, u = Math.floor(x), v = Math.floor(y), k = mark[(v - Y) * W + u - X], off = Math.hypot(x - u - .5, y - v - .5), at = j * w + i;
        if (!(k & 4)) field[at] = Math.min(field[at], band(x - u - .5, y - v - .5, u, v));
        if (!(k & 1) && taken(k)) field[at] = Math.max(field[at], .3 - off);
      }
    };
    if (cuts) round(cut, k => k & 2);
    if (byCells) round(union, k => !(k & 4));
    for (let at = 0; at < w * h; at++) { data[at * 4] = cuts ? code(-cut[at]) : 255; if (byCells) data[at * 4 + 2] = code(union[at]); }
    const t = texture(w, h);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, data);
    return t;
  }

  // {kind, from, to, size, tint: "#rrggbb", ms, wait, mark: {kind, size, rays, drops}}: mark = what it leaves on the ground (effects.js MARKS)
  function burst(row) { bursts.push({size: 1.2, ms: 600, wait: 0, tint: "#ffd9a0", ...row, from: row.from || row.to, seed: Math.random(), start: null}); warm("burst", AREA_V, BURST); }
  function spot({from, to, mark: {kind, size, rays, drops}}) {
    const x = to[0] - from[0], y = to[1] - from[1], d = Math.hypot(x, y), m = size * 1.8 + .4, turn = Math.random() * 6.28;
    stamp(kind, [to[0] - m, to[1] - m, to[0] + m, to[1] + m], {uKind: 0, uA: [...to, ...d > .1 ? [x / d, y / d] : [Math.cos(turn), Math.sin(turn)]], uB: [size * .75, 0, 0, 99], uSeed: Math.random(), uOut: open, uOutBox: [0, 0, 1, 1]}, {rays, drops});
  }
  const alive = time => bursts.length > 0 || leaving.length > 0 || areas.some(a => !(time - a.had.born > BIRTH * pace(a.look))) || performance.now() / 1000 < easing + .1 || sight.from !== sight.to && (sight.since === null || time - sight.since < .28);
  // What moves by itself, and how many milliseconds may pass between two pictures of it: "all" the scene, or only the "air" (mist drifts slowly).
  const moving = () => areas.length ? {what: "all", every: 30} : WEATHERS[map?.weather] ? {what: "air", every: map.weather === "mist" ? 60 : 30} : null;

  // view = {x, y, w, h}: the squares the canvases show; pixels = [w, h] of the canvases; time in seconds; what = "air": only the weather, which lies on a sheet of its own.
  function draw(view, pixels, time, what = "all") {
    if (!map) return;
    const [w, h] = pixels, size = [map.width, map.height], uView = [view.x, view.y, 1 / view.w, 1 / view.h], all = [0, 0, ...size];
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    sight.since ??= time;
    const flow = Math.min((time - sight.since) / .26, 1), shared = {uNoise: noise, uSize: size, uView, uSeenA: sight.from, uSeenB: sight.to, uSeenMix: flow * flow * (3 - 2 * flow), uKnown: sight.known, uLevel: lamps.level, uLamp: lamps.at, uLampC: lamps.color.map(v => v * (sun.lamp || 1)), uLamps: lamps.count};
    const clear = () => { gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); }, put = k => show[k].transferFromImageBitmap(canvas.transferToImageBitmap());
    if (WEATHERS[map.weather]) { clear(); use("weather", AREA_V, WEATHER, {...shared, uHouse: houses, uFade: fades, uBox: all, uTime: time, uWeather: WEATHERS[map.weather]}); quad(); put(2); }
    if (what === "air") return;
    leaving = leaving.filter(had => { if (!had.gone) { had.gone = time; const {row} = had; if (row.leaves) stamp(row.leaves, had.box.map((v, i) => v + row.shift[i % 2]), {uOut: had.out, uOutBox: had.outBox.map((v, i) => v + (row.shift[i] || 0)), ...row.values, uA: row.values.uA.map((v, i) => v + (row.shift[i] || 0))}); } if (time - had.gone < DEATH * pace(had.row.look)) return true; drop(had.out); return false; });
    for (const a of areas) a.had.born ??= time;
    const shows = [...leaving.map(had => ({...had.row, had, fade: 1 - (time - had.gone) / DEATH / pace(had.row.look), grow: -1 + (time - had.gone) / DEATH / pace(had.row.look)})), ...areas.map(a => ({...a, fade: Math.min((time - a.had.born) / BIRTH / pace(a.look), 1), grow: Math.min((time - a.had.born) / BIRTH / pace(a.look), 1)}))].map(a => ({...a, box: a.had.box.map((v, i) => v + a.shift[i % 2])})).filter(a => a.box[0] < view.x + view.w && a.box[2] > view.x && a.box[1] < view.y + view.h && a.box[3] > view.y);
    const area = (a, name, text, more) => {
      const [sx, sy] = a.shift, v = a.values;
      use(name, AREA_V, text, {...shared, uScene: still, uOut: a.had.out, uHigh: high, uCrown: crowns, uTime: time, uBox: a.box, uOutBox: [a.had.outBox[0] + sx, a.had.outBox[1] + sy, a.had.outBox[2], a.had.outBox[3]], ...v, uGrow: [a.had.from[0] + sx, a.had.from[1] + sy, a.had.from[2], a.grow], uA: [v.uA[0] + sx, v.uA[1] + sy, v.uA[2], v.uA[3]], ...more});
      quad();
    };
    const paint = (a, side) => {
      const uShow = a.values.uShow * a.fill;
      area(a, a.look + side, null, {uShow});
      if (a.accent) area(a, a.accent.look + side, null, {...a.accent, uShow});
    };
    bursts = bursts.filter(b => { b.start ??= time + b.wait / 1000; if (b.mark && time >= b.start) { spot(b); delete b.mark; } return time < b.start + b.ms / 1000; });
    ["under", "over"].forEach((side, k) => {
      clear();
      if (!k) { use("show", AREA_V, SHOW, {...shared, uMap: still, uMarks: marks, uBox: all, uGrid: grid}); quad(); }
      for (const a of shows) if (!a.above) paint(a, side);
      if (!k) {
        for (const a of shows) if (a.edge && !a.above) area(a, "edge", EDGE, {uEdge: a.edge, uAbove: 0});
        for (const a of shows) lay(a.bits, shared, {uShown: a.fade}); lay(standing(), shared);
        use("veil", AREA_V, VEIL, {...shared, uMap: still, uBox: all}); quad();
      } else {
        const near = creatures.slice(0, 32);
        use("canopy", AREA_V, CANOPY, {...shared, uMap: crowns, uHouse: houses, uBox: all, uUnder: near.length ? near.flat() : [0, 0, 0], uCount: near.length, uFade: fades, uHome: homes}); quad();
        for (const a of shows) if (a.above) { paint(a, "under"); paint(a, "over"); if (a.edge) area(a, "edge", EDGE, {uEdge: a.edge, uAbove: 0}); }
          else if (a.edge) area(a, "edge", EDGE, {uEdge: a.edge, uAbove: 1, uHouse: houses, uFade: fades, uHome: homes});
        for (const b of bursts) if (time >= b.start) {
          const m = b.size * 1.7 + .5, box = [Math.min(b.from[0], b.to[0]) - m, Math.min(b.from[1], b.to[1]) - m, Math.max(b.from[0], b.to[0]) + m, Math.max(b.from[1], b.to[1]) + m];
          use("burst", AREA_V, BURST, {uNoise: noise, uView, uBox: box, uA: [...b.from, ...b.to], uB: [(time - b.start) / b.ms * 1000, b.size, b.seed, 0], uTint: linear(b.tint).map(v => v * 1.4), uBurst: BURSTS[b.kind], uTime: time}); quad();
        }
      }
      put(k);
    });
  }
  return {load, draw, burst, mark: spot, alive, moving, setAreas, setSight, setLight, moveLamps, gl,
    shiftArea: (id, shift) => { const a = kept.get(id)?.row; if (a) a.shift = shift; },
    setThings, wipe() { if (map) wipe(map); stood = null; },   // another fight: no marks, and nothing slides into place
    setCreatures: rows => { creatures = rows; },   // [x, y, radius] of who stands below the crowns and roofs
    setRoofs: list => { fades = [1, ...list.map(r => r.fade)]; homes = [0, 0, ...list.flatMap(r => [+r.open, +r.known])]; }, setGrid: v => { grid = v; }, onPicture: f => { arrived = f; }};
}
