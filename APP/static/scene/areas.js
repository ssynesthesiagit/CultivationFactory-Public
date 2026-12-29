// Turns an area the rules laid down (a list of squares) into the round, slanted or straight shape it stands for, and
// into the row scene.js draws. The squares stay the truth: a shape is used only when every counted square lies in it, and
// the squares inside it that do not count are handed over as `out`, so nothing is shown where the area is not.
import {hashSeed, zonePresentation} from "../tabletop/zones.js?v=r25x2";

const near = 1e-6;

// cells: [[x, y]]; about: {shape, size (squares), width (squares), centre: [x, y], from: [x, y]}. Returns {shape, out}.
export function trueShape(cells, {shape, size = 0, width = 1, centre, from} = {}, map, solid = new Set()) {
  const whole = {shape: {kind: "cells"}, out: []};
  if (!centre || cells.length < 2) return cells.length === 1 ? {shape: {kind: "circle", x: cells[0][0] + .5, y: cells[0][1] + .5, r: .62}, out: []} : whole;
  const own = new Set(cells.map(c => c.join())), [cx, cy] = centre;
  const far = (x, y) => Math.max(...cells.map(c => Math.hypot(c[0] - x, c[1] - y)));
  const fits = (rule, drawn) => {
    if (!cells.every(([x, y]) => rule(x, y))) return null;
    const reach = Math.ceil(drawn.r + (drawn.half || 0)) + 1, out = [];
    for (let y = Math.max(0, Math.floor(drawn.y - reach)); y < Math.min(map.height, drawn.y + reach); y++)
      for (let x = Math.max(0, Math.floor(drawn.x - reach)); x < Math.min(map.width, drawn.x + reach); x++)
        if (rule(x, y) && !own.has(`${x},${y}`) && !solid.has(`${x},${y}`)) out.push([x, y]);
    return out.length > cells.length * 1.5 ? null : {shape: drawn, out};
  };
  const circle = () => {
    const r = Math.max(size, 0) || far(cx, cy);
    return fits((x, y) => Math.hypot(x - cx, y - cy) <= r + near, {kind: "circle", x: cx + .5, y: cy + .5, r: r + .3});
  };
  const square = () => {
    const xs = cells.map(c => c[0] - cx), ys = cells.map(c => c[1] - cy), side = size || Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) + 1;
    const low = Math.ceil(-side / 2 - near), high = Math.ceil(side / 2 - near) - 1, half = (high - low + 1) / 2;
    return fits((x, y) => x - cx >= low && x - cx <= high && y - cy >= low && y - cy <= high, {kind: "square", x: cx + low + half, y: cy + low + half, r: half - .04});
  };
  const ray = cone => {
    if (!from || from[0] === cx && from[1] === cy) return null;
    const [sx, sy] = from, long = Math.hypot(cx - sx, cy - sy), dx = (cx - sx) / long, dy = (cy - sy) / long, half = width / 2;
    const along = (x, y) => (x - sx) * dx + (y - sy) * dy, across = (x, y) => Math.abs((y - sy) * dx - (x - sx) * dy);
    const r = cone ? far(sx, sy) : Math.max(...cells.map(c => along(...c)));
    const rule = (x, y) => along(x, y) > near && along(x, y) <= r + near && Math.hypot(x - sx, y - sy) <= far(sx, sy) + near && across(x, y) <= (cone ? along(x, y) * .5 : half) + .01;
    return cone ? fits(rule, {kind: "cone", x: sx + .5, y: sy + .5, dir: [dx, dy], r: r + .3})
      : fits(rule, {kind: "line", x: sx + .5 + dx * .5, y: sy + .5 + dy * .5, dir: [dx, dy], r: r, half: Math.max(half, .5) - .04});
  };
  const order = shape === "line" ? [() => ray(false)] : shape === "cone" ? [() => ray(true)] : shape === "cube" || shape === "square" ? [square]
    : shape ? [circle] : [circle, square, () => ray(false), () => ray(true)];
  // The one that fits best: the fewest squares inside it that do not count.
  return order.map(attempt => attempt()).filter(Boolean).sort((a, b) => a.out.length - b.out.length)[0] || whole;
}

const FT = 5, apart = keys => [...keys].map(k => k.split(",").map(Number));
const rgb = hex => [1, 3, 5].map(i => parseInt((hex.length === 4 ? "#" + [...hex.slice(1)].map(c => c + c).join("") : hex).slice(i, i + 2), 16) / 255);

// One active area as a row for scene.setAreas. look: zones.js zoneLook; colour: the edge; high: its height over the floor in squares; one in the air is thin, so the ground below it shows.
export function areaRow(zone, look, cells, {id, map, solid, colour, high = 0, known = [], centre: at}) {
  const profile = zone.trigger_profile || {}, terrain = zonePresentation(zone).mapTerrain, centre = at || (zone.center ? [zone.center.x, zone.center.y] : null);
  const true_ = terrain || profile.shape === "painted" || profile.wall || Number(profile.blocks) > 1 ? {shape: {kind: "cells"}, out: []}
    : trueShape(cells, {shape: profile.shape, size: (Number(profile.size_ft) || 0) / FT || Number(zone.radius_cells) || 0, width: (Number(profile.width_ft) || FT) / FT,
      centre, from: profile.area_vertex && !profile.placed ? profile.area_vertex.slice(0, 2) : null}, map, solid);
  const dark = {veil: [.5, 0, 1, 0], pitch: [.94, 0, 1, 0], tentacles: [.5, 1, 1, 0]}[look.darknessLook];
  const heavy = look.obscured === "heavy" && !look.darkness, cloud = heavy && !["smoke", "fog", "dust", "poison", "miasma"].includes(look.material);
  // An unnamed aura is only a breath of its owner's colour, and the wider it reaches the fainter it is.
  const plain = look.material === "generic" && !cloud, reach = Number(zone.radius_cells) || Math.sqrt(cells.length / 3), show = plain ? Math.max(.12, Math.min(1, 1.3 - reach / 9)) : 1;
  const forged = Boolean(look.techniqueId);
  return {id, show, forged, secondary: look.secondary, material: forged ? look.material : look.darkness ? "darkness" : cloud ? "smoke" : look.material, tone: plain && !profile.color ? colour : plain || cloud ? look.color : null,
    k: look.darkness && dark ? [dark[0], look.darknessTentacles ? 1 : dark[1], dark[2], 0] : null, shape: true_.shape, out: true_.out, cells, wall: Boolean(profile.wall), solid: apart(solid),
    known, top: high > 0 ? high + .01 : .9, above: high > 0, fill: high > 0 ? .4 : 1, edge: terrain ? null : [...rgb(colour), Math.min(1, show + .22)], seed: forged ? hashSeed(look.techniqueId) % 1e6 / 1e6 : hashSeed(zone.zone_id) % 1000 / 1000};
}

// Squares under aim, before anything is cast.
export function aimRow(cells, about, map, solid) {
  const {shape, out} = trueShape(cells, about, map, solid);
  return {id: "aim", material: "aim", shape, out, cells, solid: apart(solid), known: "all", top: 99, above: true, edge: [1, .86, .72, 1], seed: 0};
}
