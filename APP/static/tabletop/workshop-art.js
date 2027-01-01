// The pictures of the Workshop: the seal of a Lot, a flag, a pill, and the places seen from above.
// Every game picture is colour above, height below; prop() and ground() show the upper half only.
import {h} from "./dom.js?v=tablelook1";

export const PHASES = ["Wood", "Fire", "Earth", "Metal", "Water"];
export const VIRTUES = ["Wakes", "Opens", "Shows", "Mends", "Feeds", "Carries", "Stills", "Binds", "Hides", "Kills", "Turns", "Hardens"];
export const GRADES = ["", "Common", "Uncommon", "Rare", "Very Rare", "Legendary", "Secret"];
export const TEMPERS = ["cold", "cool", "even", "warm", "hot"];
export const SEATS = ["Lord", "Minister", "Assistant", "Envoy"];
export const sign = n => n > 0 ? `+${n}` : n < 0 ? `−${-n}` : "0";
export const tint = phase => `var(--cf-phase-${phase.toLowerCase()})`;

/** Our own drawing, as a node. Names that a player typed never go in here. */
export function art(html, cls = "art") {
  const el = h("span", {class: cls});
  el.innerHTML = html;
  return el;
}

const GLYPH = {
  Wood: '<path d="M12 2.5c5.4 4.2 6.3 11 0 18.5-6.3-7.5-5.4-14.3 0-18.5z"/><path d="M12 8v13.5" fill="none" stroke="var(--cf-bg-deep)" stroke-width="1.6"/>',
  Fire: '<path d="M12.5 2.5c.8 4.6 6 6.3 6 11.7a6.5 6.5 0 0 1-13 0c0-3.4 2.3-4.3 3.2-7.2 1.5 1.3 2.1 2.3 2.6 3.9 1.3-2.3 1.7-5 1.2-8.4z"/>',
  Earth: '<path d="M2.5 19.5l6.5-12 4 6.5 2.3-3.2 6.2 8.7z"/>',
  Metal: '<path d="M12 2.5l8 9.5-8 9.5-8-9.5z"/><path d="M12 7.5l3.8 4.5-3.8 4.5-3.8-4.5z" fill="none" stroke="var(--cf-bg-deep)" stroke-width="1.6"/>',
  Water: '<path d="M2.5 8.5c3.2-3.6 6.3 3.6 9.5 0s6.3 3.6 9.500 0M2.5 15.5c3.2-3.6 6.3 3.6 9.5 0s6.3 3.6 9.5 0" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/>',
};
export const glyph = phase => art(`<svg viewBox="0 0 24 24" aria-hidden="true" style="color:${tint(phase)}"><g fill="currentColor">${GLYPH[phase]}</g></svg>`);

const ICON = {
  shelf: "M4 4h16v16H4zM4 9.3h16M4 14.7h16M9 9.3v5.4M15 14.7V20M14 4v5.3",
  harvest: "M12 20v-8M12 12c0-4 3-6 7-6 0 4-3 6-7 6zM12 14c0-3-2.5-5-6-5 0 3 2.5 5 6 5zM4 20h16",
  alchemy: "M5 10h14l-1.5 8.5h-11zM3 10h18M9 6.500c0-1.5 1.5-1.5 1.5-3M14 6.5c0-1.5 1.5-1.5 1.5-3M8 18.5V21M16 18.5V21",
  formations: "M12 3l6.4 2.6L21 12l-2.6 6.4L12 21l-6.4-2.6L3 12l2.6-6.4zM12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5zM12 3v6.5M12 14.5V21M3 12h6.5M14.5 12H21",
  left: "M9 5L4 10l5 5M4 10h9a6 6 0 0 1 0 12", right: "M15 5l5 5-5 5M20 10h-9a6 6 0 0 0 0 12",
  check: "M4 12.5l5.5 5.5L20 6.5", plus: "M12 5v14M5 12h14", minus: "M5 12h14", back: "M15 5l-7 7 7 7",
};
export const line = name => art(`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICON[name]}"/></svg>`);

const polar = (r, deg) => [32 + r * Math.sin(deg * Math.PI / 180), 32 - r * Math.cos(deg * Math.PI / 180)].map(x => x.toFixed(1));
/** Colour and sign = Phase, studs below = Grade, bead above = Temper (left cold, right hot), rings inside = Quality. */
export function seal(lot, {off = false} = {}) {
  if (!lot) return art('<svg class="seal empty-seal" viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="22" fill="#1b1113b0" stroke="#b09c96" stroke-width="1.5" stroke-dasharray="4 4"/><path d="M32 25v14M25 32h14" stroke="#f2e9e1" stroke-width="2"/></svg>');
  const p = tint(lot.phase), [a, b] = [polar(28.5, -62), polar(28.5, 62)], bead = polar(28.5, lot.temper * 28);
  const studs = Array.from({length: lot.step}, (_, i) => polar(28.5, 180 + (i - (lot.step - 1) / 2) * -15)).map(([x, y]) => `<circle cx="${x}" cy="${y}" r="2.5" fill="#ecca94"/>`).join("");
  const ring = (r, width) => `<circle cx="32" cy="32" r="${r}" fill="none" stroke="#f7efe6" stroke-width="${width}"/>`;
  const rings = {Pure: ring(18.5, 1.2), Perfect: ring(18.5, 1.2) + ring(16, 1)}[lot.quality] || "";
  return art(`<svg class="seal" viewBox="0 0 64 64" aria-hidden="true"${off ? ' opacity=".45"' : ""}><circle cx="32" cy="32" r="31.5" fill="#1b1113d9"/>
    <circle cx="32" cy="32" r="22" fill="color-mix(in srgb,${p} 34%,#1b1113)" stroke="${p}" stroke-width="2"${lot.quality === "Bruised" ? ' stroke-dasharray="7 4"' : ""}/>${rings}
    <path d="M${a} A28.5 28.5 0 0 1 ${b}" fill="none" stroke="#f2e9e14d" stroke-width="1.2"/><circle cx="${bead[0]}" cy="${bead[1]}" r="3.3" fill="${lot.temper < 0 ? "#8fc2ea" : lot.temper > 0 ? "#f08a5f" : "#f2e9e1"}"/>${studs}
    <g transform="translate(19 19) scale(1.083)" fill="currentColor" style="--cf-bg-deep:#1b1113;color:color-mix(in srgb,${p} 78%,#fff)">${GLYPH[lot.phase]}</g>${off ? '<path d="M14 50L50 14" stroke="#f2e9e1" stroke-width="2.5"/>' : ""}</svg>`);
}

export function flag(lot) {
  const c = lot ? tint(lot.phase) : "var(--cf-line-strong)";
  return art(`<svg viewBox="0 0 44 64" aria-hidden="true"><path d="M7 2v60" stroke="#8a6a52" stroke-width="3" stroke-linecap="round"/><path d="M8.5 5L41 15l-9 8 9 9-32.5 8z" fill="${lot ? `color-mix(in srgb,${c} 45%,#1b1113)` : "none"}" stroke="${c}" stroke-width="1.6" ${lot ? "" : 'stroke-dasharray="4 3"'}/>${lot ? `<g transform="translate(11 11.5) scale(.8)" fill="currentColor" style="--cf-bg-deep:#1b1113;color:${c}">${GLYPH[lot.phase]}</g>` : ""}</svg>`);
}

/** A pill with its lines: those that are there, and those it could still have. */
export function pill(phase, sure, hope = 0) {
  const lines = Array.from({length: Math.min(9, sure + hope)}, (_, i) => `<circle cx="60" cy="60" r="${24 + i * 4}" fill="none" stroke="var(--cf-text)" stroke-width="1.3" ${i >= sure ? 'stroke-dasharray="2 4" opacity=".55"' : ""}/>`).join("");
  return art(`<svg viewBox="0 0 120 120" aria-hidden="true"><defs><radialGradient id="pg" cx=".36" cy=".3"><stop offset="0" stop-color="#fff6ea"/><stop offset=".25" stop-color="${tint(phase)}"/><stop offset="1" stop-color="#2b1b1d"/></radialGradient></defs>${lines}<circle cx="60" cy="60" r="20" fill="url(#pg)"/></svg>`);
}
export const cup = () => art('<svg viewBox="0 0 120 120" aria-hidden="true"><defs><radialGradient id="cg" cx=".38" cy=".32"><stop offset="0" stop-color="#a9d6d6"/><stop offset=".45" stop-color="#4f7c7c"/><stop offset="1" stop-color="#1d3334"/></radialGradient></defs><circle cx="60" cy="60" r="50" fill="url(#cg)"/><circle cx="60" cy="60" r="50" fill="none" stroke="#f2e9e1" stroke-width="1.5" opacity=".6"/><circle cx="60" cy="60" r="21" fill="#35595a" stroke="#c4e6e6" stroke-width="3"/><circle cx="60" cy="60" r="14" fill="#223c3d"/></svg>');

/* ---- the places ---- */
const SIZE = { // width and height of the colour half of each picture
  "array_lines-0": [357, 357], "basket-0": [77, 59], "bonsai-0": [77, 55], "bush-0": [184, 192], "celandine-0": [166, 163], "cook_pot-0": [118, 121], "crystals-0": [122, 122],
  "fern-0": [114, 128], "fern-1": [128, 116], "furnace-0": [147, 117], "herb_rack-0": [164, 79], "lotus-1": [177, 192], "medicine_drawers-0": [152, 51], "moss_patch-1": [158, 123],
  "mortar-0": [79, 79], "mushrooms-0": [68, 77], "nest-0": [166, 156], "pebbles-1": [87, 89], "potted_plant-0": [72, 77], "red_herb_bed-0": [241, 112], "spade-0": [15, 94], "spirit_herbs-0": [100, 102], "spirit_lamp-0": [60, 60],
  "stepping_stones-0": [93, 430], "stone_hearth-0": [123, 122], "stone_lantern-0": [102, 89], "weeds-1": [115, 103], "well-0": [192, 175], "white_flowers-0": [110, 94],
};
const prop = (name, x, y, w, turn = 0) => `<div class="prop" style="left:${x}%;top:${y}%;width:${w}%;--r:${turn}deg"><i style="aspect-ratio:${SIZE[name].join("/")};background-image:url(/static/scene/props/${name}.webp)"></i></div>`;
const tile = (id, name, w) => `<pattern id="${id}" width="${w}" height="${w}" patternUnits="userSpaceOnUse"><image href="/static/scene/ground/${name}.webp" width="${w}" height="${2 * w}" preserveAspectRatio="none"/></pattern>`;
const over = (defs, body) => `<svg class="over" viewBox="0 0 1000 1000" aria-hidden="true"><defs>${defs}${[["feeds", "#b9e2e2"], ["breaks", "#ff9d8b"]].map(([id, c]) => `<marker id="${id}" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="4" markerHeight="4" orient="auto"><path d="M0 0L10 5 0 10 3 5z" fill="${c}"/></marker>`).join("")}</defs>${body}</svg>`;
const scene = (cls, ground, html, spots, after) => h("div", {class: `scene ${cls}`},
  art(`<svg class="floor" aria-hidden="true"><defs>${tile("floor", ground, 340)}</defs><rect width="100%" height="100%" fill="url(#floor)"/></svg>`),
  h("div", {class: "stage"}, art(html), spots), after);
const place = (x, y, w, attrs, ...kids) => h("button", {type: "button", class: "at", ...attrs, style: {left: `${x}%`, top: `${y}%`, width: `${w}%`, ...attrs.style}}, kids);
const plate = (name, words, cls = "") => h("span", {class: `plate ${cls}`}, h("b", {}, name), words && h("span", {class: "more"}, words));

const SEATAT = [[50, 15], [85, 50], [50, 84], [15, 50]];
/** ``glow``: how far the fire reaches. ``seats``: {seat, lot, feeds}. */
export function stove({seats, fire, cold, glow, busy, picked, onSeat, onFire}) {
  const points = SEATAT.map(at => at.map(x => x * 10));
  const arrows = [3, 2, 1].map(i => {
    const A = points[i], B = points[i - 1], on = seats[i].feeds;
    const mid = [0, 1].map(k => (A[k] + B[k]) / 2 + (A[k] + B[k] - 1000) * .22);
    const at = t => [0, 1].map(k => (1 - t) ** 2 * A[k] + 2 * t * (1 - t) * mid[k] + t * t * B[k]), s = at(.27), m = at(.5), e = at(.73);
    const d = `M${s} Q${[0, 1].map(k => 2 * m[k] - (s[k] + e[k]) / 2)} ${e}`;
    return `<path d="${d}" fill="none" stroke="#0d0607" stroke-width="13" opacity=".5"/><path d="${d}" fill="none" stroke="${on ? "#b9e2e2" : "#cdbdb6"}" stroke-width="${on ? 6 : 4}" ${on ? 'marker-end="url(#feeds)"' : 'stroke-dasharray="3 13" stroke-linecap="round"'}/>`;
  }).join("");
  const c = cold ? "#9fd6ff" : "#ff9a4a";
  return scene(busy ? "busy" : "", "wood_floor_worn",
    prop("medicine_drawers-0", 11, 8, 24) + prop("herb_rack-0", 91, 11, 21, 90) + prop("mortar-0", 88, 84, 7, 20) + prop("basket-0", 10, 88, 10, -15) + prop("spirit_lamp-0", 30, 92, 5)
    + over(`<radialGradient id="glow"><stop offset="0" stop-color="#fff"/><stop offset=".25" stop-color="${c}" stop-opacity=".85"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></radialGradient>`, `<circle cx="500" cy="500" r="${glow}" fill="url(#glow)" opacity="${busy ? .85 : .4}"/>${arrows}`)
    + prop("furnace-0", 50, 50, 24),
    [...seats.map((s, i) => place(...SEATAT[i], 25, {disabled: busy, "aria-pressed": String(picked === i), onclick: () => onSeat(i)},
      h("span", {class: "dish", style: {width: "66%"}}, seal(s.lot)), h("span", {class: "plate hang"}, h("b", {}, s.seat), h("br"), s.lot?.name || "empty"))),
    place(50, 65, 24, {disabled: busy, onclick: onFire, title: "Your fires and your furnace"}, plate(fire, null))]);
}

const KINDS = {kind: "#7cc49a", unkind: "#e8705c", view: "#ecca94", eye: "#9ccfd1"};
const RING = [[0, -2], [2, -2], [2, 0], [2, 2], [0, 2], [-2, 2], [-2, 0], [-2, -2]];
export const WINDS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];
/** ``turned``: by how many steps the ring is turned in the picture. */
export function array({gates, links, turned, picked, onGate, onTurn}) {
  const names = gates.map(g => g.gate), ring = gates.slice(0, 8), c = 100, o = 500;
  const bearing = (x, y) => { const a = Math.abs(x), b = Math.abs(y); return a > 2 * b ? (x > 0 ? 2 : 6) : b > 2 * a ? (y > 0 ? 4 : 0) : x > 0 ? (y > 0 ? 3 : 1) : y > 0 ? 5 : 7; };
  const node = i => RING[(i + turned) % 8].map(v => o + v * c);
  let squares = "";
  for (let x = -4; x <= 4; x++) for (let y = -4; y <= 4; y++) {
    if (x * x + y * y > 20.5 || (!x && !y)) continue;
    const gate = ring[(bearing(x, y) - turned + 8) % 8], on = gate.gate === picked;
    squares += `<rect x="${o + x * c - 48}" y="${o + y * c - 48}" width="96" height="96" rx="4" fill="${KINDS[gate.side]}" opacity="${on ? .5 : .17}" stroke="#f2e9e1" stroke-opacity="${on ? .9 : .25}" stroke-width="2"/>`;
  }
  const rim = deg => { const k = (deg - 90) * Math.PI / 180; return [o + 384 * Math.cos(k), o + 384 * Math.sin(k)].map(v => v.toFixed(1)); };
  const drawn = links.map(({from, to, kind, onward}) => {
    const a = names.indexOf(from), b = names.indexOf(to);
    if (kind === "crossing") return `<path d="M${node(a)}L${node(b)}" stroke="#f7efe6" stroke-width="16" opacity=".35"/><path d="M${node(a)}L${node(b)}" stroke="#ecca94" stroke-width="5"/>`;
    const A = (a + turned) % 8 * 45, B = (b + turned) % 8 * 45, s = onward ? 1 : -1, arc = ((onward ? B - A : A - B) + 360) % 360;
    const d = `M${rim(A + s * 7)}A384 384 0 ${arc - 15 > 180 ? 1 : 0} ${onward ? 1 : 0} ${rim(A + s * (arc - 8))}`, feeds = kind === "feeds";
    return `<path d="${d}" fill="none" stroke="#0d0607" stroke-width="19" opacity=".6"/><path d="${d}" fill="none" stroke="${feeds ? "#b9e2e2" : "#ff9d8b"}" stroke-width="8" ${feeds ? "" : 'stroke-dasharray="18 12"'} marker-end="url(#${kind})"/>`;
  }).join("");
  const spot = (g, x, y, w) => place(x / 10, y / 10, w, {"aria-pressed": String(g.gate === picked), onclick: () => onGate(g.gate)},
    h("span", {style: {width: "62%"}}, seal(g.lot, {off: g.silent})), g.flag != null && h("span", {class: "pennant"}, flag(g.lot)),
    h("span", {class: "plate hang"}, h("b", {}, g.gate), g.lot && h("span", {class: "more"}, g.silent ? "silent" : `weight ${g.weight}`)));
  return scene("tools", "raked_dirt",
    prop("array_lines-0", 50, 50, 84) + over("", `${squares}${drawn}<circle cx="500" cy="500" r="34" fill="#1b1113" stroke="#f7efe6" stroke-width="4"/><circle cx="500" cy="500" r="13" fill="#9ccfd1"/>`),
    gates.map((g, i) => g.side === "eye" ? spot(g, 500, 500, 14) : spot(g, ...node(i), 19)),
    h("div", {class: "ring-tools"}, h("button", {type: "button", class: "btn", onclick: () => onTurn(-1)}, line("left"), "Turn left"), h("button", {type: "button", class: "btn", onclick: () => onTurn(1)}, "Turn right", line("right"))));
}

const PLANT = {Wood: ["bush-0", 16], Fire: ["red_herb_bed-0", 19], Earth: ["bonsai-0", 14], Metal: ["white_flowers-0", 15], Water: ["lotus-1", 16]};
const THING = {"A hearth": ["stone_hearth-0", 14], "A pot of broth": ["cook_pot-0", 12], "A lizard": ["nest-0", 14], "A peach stone": ["potted_plant-0", 9]};
const SIX = [[50, 15], [81, 31], [81, 69], [50, 85], [19, 69], [19, 31]];
const around = n => n === 6 ? SIX : Array.from({length: n}, (_, i) => { const a = 2 * Math.PI * i / n; return [50 + 35 * Math.sin(a), 50 - 35 * Math.cos(a)]; });
/** ``beds`` as the view has them, ``borders`` {from, to, kind}, ``pairs`` of neighbours that can be crossed. */
export function garden({beds, borders, pairs, picked, pair, onBed, onPair}) {
  const at = around(beds.length), p = at.map(xy => xy.map(v => v * 10)), r = Math.min(112, 690 / beds.length), size = r / 112;
  const soil = beds.map((b, i) => {
    const [x, y] = p[i], round = 2 * Math.PI * r, on = pair ? pair.includes(i) : i === picked;
    return `<circle cx="${x}" cy="${y}" r="${r}" fill="url(#soil)" stroke="#1b1113" stroke-width="12"/><circle cx="${x}" cy="${y}" r="${r}" fill="none" stroke="#6b5148" stroke-width="7"/>`
      + (b.part != null ? `<circle cx="${x}" cy="${y}" r="${r}" fill="none" stroke="${b.facts ? tint(b.facts.phase) : b.fuel === 0 ? "#ecca94" : "#cdbdb6"}" stroke-width="8" stroke-linecap="round" stroke-dasharray="${b.part * round} ${round}" transform="rotate(-90 ${x} ${y})"/>` : "")
      + (on ? `<circle cx="${x}" cy="${y}" r="${r + 12}" fill="none" stroke="#f2e9e1" stroke-width="4"/>` : pair && b.empty ? `<circle cx="${x}" cy="${y}" r="${r + 12}" fill="none" stroke="#ecca94" stroke-width="5" stroke-dasharray="14 10"/>` : "");
  }).join("");
  const arrows = borders.map(({from, to, kind}) => {
    const A = p[from], B = p[to], long = Math.hypot(A[0] - B[0], A[1] - B[1]), gap = Math.min(.4, (r + 8) / long), point = t => [A[0] + (B[0] - A[0]) * t, A[1] + (B[1] - A[1]) * t], d = `M${point(gap)}L${point(1 - gap - 14 / long)}`;
    return `<path d="${d}" stroke="#0d0607" stroke-width="15" opacity=".5"/><path d="${d}" stroke="${kind === "feeds" ? "#b9e2e2" : "#ff9d8b"}" stroke-width="6" ${kind === "feeds" ? "" : 'stroke-dasharray="16 11"'} marker-end="url(#${kind})"/>`;
  }).join("");
  const plants = beds.map((b, i) => {
    if (b.empty) return "";
    const [name, w] = THING[b.project] || (b.facts?.virtue && b.part != null ? PLANT[b.facts.phase] : ["crystals-0", 12]);
    return prop(name, at[i][0], at[i][1] - 1, w * size);
  }).join("");
  return scene("", "leafy_grass",
    prop("stone_lantern-0", 4, 8, 9) + prop("fern-0", 95, 10, 13) + prop("moss_patch-1", 93, 92, 18) + prop("weeds-1", 6, 93, 11) + prop("spade-0", 63, 57, 2.2, 38)
    + over(tile("soil", "brown_mud", 300), soil + arrows) + prop("well-0", 50, 50, 17) + plants,
    [...beds.map((b, i) => place(...at[i], 24 * size, {style: {height: `${24 * size}%`, "align-content": "end"}, "aria-pressed": String(!pair && i === picked), onclick: () => onBed(i)}, plate(b.empty ? "Empty bed" : b.name, b.project ? b.words : b.grade, b.fuel === 0 ? "gold" : ""))),
    ...pairs.map(([a, b]) => place((at[a][0] + at[b][0]) / 2, (at[a][1] + at[b][1]) / 2, 9, {style: {height: "9%"}, title: `Cross ${beds[a].name} with ${beds[b].name}`, "aria-label": `Cross ${beds[a].name} with ${beds[b].name}`, "aria-pressed": String(pair?.[0] === a && pair?.[1] === b), onclick: () => onPair([a, b])}, h("span", {class: "cross"}, "✕")))]);
}

/** A wild source. ``hour``: it stands in its hour, ``night`` if that is a dark one. */
export function wild({name, words, hour, night, held, gone}) {
  return scene(name ? "busy" : "", "leafy_grass",
    prop("moss_patch-1", 50, 52, 62) + prop("stepping_stones-0", 74, 80, 8, 40) + prop("fern-1", 20, 24, 18) + prop("fern-0", 80, 20, 17, 30) + prop("celandine-0", 18, 72, 20) + prop("weeds-1", 84, 58, 13) + prop("mushrooms-0", 33, 84, 7) + prop("pebbles-1", 66, 26, 9)
    + over('<radialGradient id="light"><stop offset="0" stop-color="#f7e3a8" stop-opacity=".75"/><stop offset="1" stop-color="#f7e3a8" stop-opacity="0"/></radialGradient>',
      `${night ? '<rect x="-900" y="-900" width="2800" height="2800" fill="#0a1230" opacity=".5"/>' : ""}${name ? `<circle cx="500" cy="480" r="230" fill="url(#light)" opacity="${hour ? .9 : .5}"/>` : ""}${held ? '<circle cx="500" cy="480" r="150" fill="none" stroke="#f2e9e1" stroke-width="5" stroke-dasharray="26 9"/>' : ""}`)
    + (!name ? "" : gone ? prop("moss_patch-1", 50, 48, 16) : prop("spirit_herbs-0", 50, 48, 19)),
    name && h("div", {class: "at", style: {left: "50%", top: "68%"}}, h("span", {class: "plate"}, h("b", {}, name), words && [h("br"), words])));
}

/** The circle of the twelve Virtues with two parents and what can come of them. */
export function virtues(a, b, children) {
  const at = (v, r) => [110 + r * Math.sin(v * Math.PI / 6), 110 - r * Math.cos(v * Math.PI / 6)], [x, y] = [a, b].map(v => VIRTUES.indexOf(v));
  return art(`<svg viewBox="-34 0 288 220" class="virtues" role="img" aria-label="The circle of Virtues"><circle cx="110" cy="110" r="68" fill="none" stroke="var(--cf-line-strong)"/><path d="M${at(x, 68)}A68 68 0 0 ${(y - x + 12) % 12 <= 6 ? 1 : 0} ${at(y, 68)}" fill="none" stroke="var(--cf-accent)" stroke-width="4"/>${VIRTUES.map((name, v) => {
    const [cx, cy] = at(v, 68), [u, w] = at(v, 88), child = children.includes(name), parent = v === x || v === y;
    return `<circle cx="${cx}" cy="${cy}" r="${child ? 8 : parent ? 6 : 3}" fill="var(${child ? "--cf-gold" : parent ? "--cf-accent" : "--cf-line-strong"})"/><text x="${u}" y="${w + 5}" font-size="14" font-weight="${child || parent ? 600 : 400}" fill="var(${child ? "--cf-gold-text" : parent ? "--cf-accent-text" : "--cf-muted"})" text-anchor="${u > 116 ? "start" : u < 104 ? "end" : "middle"}">${name}</text>`;
  }).join("")}</svg>`);
}
