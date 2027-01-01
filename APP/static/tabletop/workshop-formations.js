// Formations on the Workshop page: the gates and the flags, diagrams, and everything out in the world.
import {h} from "./dom.js?v=tablelook1";
import {GRADES, PHASES, VIRTUES, WINDS, array, flag, glyph} from "./workshop-art.js";
import {S, V, asks, card, choice, choices, gauge, lines, list, lotRow, open, risk, send, show} from "./workshop-parts.js";

const FIELDS = {
  set: row => [{arg: "name", kind: "text", title: "What you call them"}, {arg: "kind", kind: "one", title: "What they are", options: row.kinds.map(k => [k.kind, k.kind[0].toUpperCase() + k.kind.slice(1), k.words])},
    {arg: "phase", kind: "one", title: "The Phase of the Lot that comes with them", options: PHASES.map(p => [p, p])}, {arg: "virtue", kind: "one", title: "What it does", options: VIRTUES.map(v => [v, v]), value: "Binds"},
    {arg: "material", kind: "text", title: "What they are made of", optional: true}],
  place: row => [row.places ? {arg: "place", kind: "one", title: "Where", options: row.places.map(p => [p, p])} : {arg: "place", kind: "text", title: "Where", known: (V.formations.veins || []).map(v => v.place)},
    row.star?.length > 0 && {arg: "star", kind: "one", title: "Under which star", options: row.star.map(s => [s.star, s.star, s.words])}, row.city && {arg: "city", kind: "one", title: "Around", options: [[false, "A sect"], [true, "A city"]]},
    row.act === "build" && {arg: "stones", kind: "one", title: "Paid in", options: [[false, "Gold Taels"], [true, "Low Spirit Stones"]]},
    row.given && {arg: "step", kind: "one", title: "How strong it is", options: GRADES.slice(1).map((name, i) => [i + 1, name])}],
  people: () => [{arg: "people", kind: "text", split: true, title: "Their names, with commas between them"}],
  payment: () => [{arg: "payment", kind: "text", title: "What you give it"}],
  sleepers: () => [{arg: "sleepers", kind: "text", split: true, optional: true, title: "Who slept on it: up to five names"}],
  destination: () => [{arg: "destination", kind: "text", title: "Where it should run"}, {arg: "miles", kind: "text", number: true, title: "How many miles", value: 1}],
  lands: () => [{arg: "lands", kind: "text", split: true, title: "The two lands, with a comma between them"}],
  pages: () => [{arg: "name", kind: "one", title: "The page you give", options: V.formations.pages.known.map(d => [d.name, d.name])}, {arg: "names", kind: "text", split: true, title: "The page you ask for", known: V.formations.pages.shop.map(d => d.name)}],
  "gates:3": () => [{arg: "name", kind: "text", title: "What it is called"}, {arg: "gates", kind: "many", exactly: 3, title: "Three gates", options: V.formations.pages.writing.gates.map(g => [g.gate, `${g.gate}: ${g.name}`])}],
  "gates:2": row => [{arg: "gates", kind: "many", exactly: 2, title: "Two more gates", options: (row.gates || []).map(g => [g, g])}],
};
asks(Object.fromEntries(["kit", "enter", "vein", "build", "drill", "feed", "sky", "diagram", "write"].map(act => [`formations.${act}`, row => row.asks ? FIELDS[row.asks](row) : []])));

/* ---- gates and flags ---- */
function gates() {
  const f = V.formations, a = f.array;
  const scene = array({gates: a.gates, links: a.links, turned: S.turned, picked: S.gate, onGate: gate => open({gate, flag: null}), onTurn: by => show({turned: (S.turned + by + 8) % 8})});
  if (f.panel) return {scene, work: [f.panel.place && h("h2", {}, f.panel.place), risk("formations", f.panel), doors(f.panel)]};
  const g = a.gates.find(one => one.gate === S.gate) || a.gates[0], i = a.gates.indexOf(g), now = a.crossings.filter(c => c.now && (c.known || c.met));
  return {scene, work: [h("section", {class: "block"}, h("div", {class: "row"}, h("h2", {}, g.gate), g.side !== "eye" && h("span", {class: "muted"}, `in the ${WINDS[(i + S.turned) % 8]}`)), g.line && h("p", {class: "muted"}, g.line),
    h("p", {}, g.words), g.why && h("p", {class: "bad"}, g.why), g.lot && [lotRow({...g.lot, name: g.name}, {would: `${g.silent ? "Silent" : `Weight ${g.weight}${g.fed ? ", fed" : ""}`}. ${g.lasts}`})],
    choices("formations", [{act: "arrange", args: {}, title: g.lot ? "Bury something else here" : "Bury a Lot here", lots: g.gate, available: true}, ...(g.acts || [])], {})),
  h("section", {class: "block"}, h("div", {class: "row"}, h("h2", {}, `${a.buried} of ${a.room} Lots buried`), a.wins > 0 && h("span", {class: "muted"}, `${a.wins} ${a.wins > 1 ? "fights" : "fight"} won like this`)), h("p", {class: "muted"}, a.temper.words), gauge(a.temper),
    a.circle && h("p", {class: "ok"}, a.circle), now.map(c => h("p", {}, h("b", {class: "gold"}, `${c.name}. `), c.effect)), a.answers && h("p", {class: "gold"}, "Something answers across the Eye."),
    a.veins.length > 0 && choices("formations", a.veins.map(row => ({...row, title: `Lay it on the vein: ${row.title}`})))),
  flags(f.set)]};
}
function flags(set) {
  const one = set.flags.find(row => row.flag === S.flag);
  return h("section", {class: "block"}, h("h2", {}, set.name), set.words && h("p", {class: "warn"}, set.words),
    h("div", {class: "flags"}, set.flags.map(row => h("button", {type: "button", class: "flag", "aria-pressed": String(row === one), onclick: () => open({flag: row === one ? null : row.flag})}, flag(row.lot), row.lot ? row.under || "at hand" : row.words === "Ash." ? "ash" : "empty"))),
    one && h("div", {class: "block"}, one.lot && lotRow({...one.lot, name: one.name}), h("p", {class: "muted"}, `${one.words}${one.torn ? " It is torn. One long sleep mends it." : ""}`), choices("formations", one.acts)),
    set.spirit.known ? [h("p", {}, h("b", {}, "The one in your flags. "), `${set.spirit.nature} ${set.spirit.words}`), h("p", {class: set.spirit.hungry ? "warn" : "muted"}, set.spirit.wants), choices("formations", [set.spirit.act])] : set.spirit.words && h("p", {class: "muted"}, set.spirit.words),
    set.others.length > 0 && [h("h3", {}, "Other sets"), choices("formations", set.others)]);
}
const doors = panel => panel.doors && h("section", {class: "block"}, h("h2", {}, "Or go through a door"), h("div", {class: "doors"}, panel.doors.map(door => choice("formations", {...door, words: door.known ? door.name : "You do not know this one."}))));

/* ---- diagrams ---- */
function diagrams() {
  const p = V.formations.pages, met = V.formations.array.crossings.filter(c => c.met);
  const page = d => card(d.name, [d.grade, d.price, d.author && `by ${d.author}`, d.wicked && "wicked"].filter(Boolean).join(" · "), h("p", {}, d.law), d.wish && h("p", {class: d.wished ? "ok small" : "muted small"}, d.wish), d.spent && h("p", {class: "warn"}, "You have laid it. It is ready again after a rest."), choices("formations", d.acts));
  return {list: [list(p.may_keep ? `Diagrams you know: ${p.ready} ready, ${p.may_keep} at most` : "Diagrams you know", p.known.length ? h("div", {class: "cards"}, p.known.map(page)) : h("p", {class: "muted"}, "None yet. A diagram is laid in a fight, over the gates as they lie.")),
    p.desk.length > 0 && list("On your desk", h("div", {class: "cards"}, p.desk.map(page))), p.shop.length > 0 && list("For sale", h("div", {class: "cards"}, p.shop.map(page))),
    p.others.count > 0 && h("p", {class: "muted block"}, `There are ${p.others.count} more that nobody sells to you yet.`),
    list("Your own hand", h("div", {class: "narrow"}, choices("formations", [...p.writing.rows, p.letter]))),
    met.length > 0 && list("What answers across the Eye", h("div", {class: "cards"}, met.map(c => card(c.name, c.pair, h("p", {}, c.effect)))))]};
}

/* ---- out in the world ---- */
function board(g) {
  const play = g.turn === 0 && g.winner == null, hand = g.hands[0], mine = hand.includes(S.stone) ? S.stone : hand[0], first = g.board.every(cell => !cell);
  return h("section", {class: "block"}, h("h2", {}, "Nine Squares"), g.stakes && h("p", {class: "muted"}, `For ${g.stakes}.`), h("p", {}, `${g.words} ${g.turn != null ? `You hold ${g.mine}.` : ""}`),
    h("div", {class: "nine"}, g.board.map((cell, i) => h("button", {type: "button", class: `cell${cell ? ` by${cell[0]}` : ""}`, "aria-label": cell ? `${cell[1]}, ${cell[0] ? "theirs" : "yours"}` : `Square ${i + 1}`, disabled: !play || Boolean(cell) || first && i !== 4, onclick: () => send("formations", "squares", {cell: i, phase: mine})}, cell && glyph(cell[1])))),
    play && h("div", {class: "chips"}, hand.map(phase => h("button", {type: "button", class: "chip", "aria-pressed": String(phase === mine), onclick: () => show({stone: phase})}, glyph(phase), phase))), choices("formations", g.acts));
}
function world() {
  const f = V.formations, w = f.works, acts = f.acts.filter(row => row.act !== "rest"), sites = Object.entries(f.sites || {}), veins = f.veins.filter(v => v.size || v.acts.length), bare = f.veins.filter(v => !veins.includes(v));
  return {list: [f.game && h("div", {class: "narrow block"}, board(f.game)),
    list("Work", h("div", {class: "cards"}, acts.map(row => choice("formations", row)))), f.drilled.length > 0 && h("p", {class: "muted"}, `Drilled to your gates: ${f.drilled.join(", ")}.`),
    veins.length + bare.length > 0 && list("Veins", veins.length > 0 && h("div", {class: "cards"}, veins.map(v => card(v.place, v.size && `${v.size}, ${v.phase.toLowerCase()}, ${v.virtue.toLowerCase()}`, h("p", {}, v.words), lines(v.so_far || []), choices("formations", v.acts)))), bare.length > 0 && h("p", {class: "muted"}, `No vein lies here: ${bare.map(v => v.place).join(", ")}.`)),
    sites.length > 0 && list("Arrays you know", h("div", {class: "cards"}, sites.map(([place, s]) => card(place, `${s.grade}, ${s.radius} ft`, s.owned && h("p", {class: "ok"}, "It is yours."), s.lodged && h("p", {class: "warn"}, `Your ${s.lodged} is still in there.`), s.lost.length > 0 && h("p", {class: "warn"}, `It keeps ${s.lost.join(", ")}.`))))),
    (w.acts.length + w.going.length + w.standing.length > 0) && list("Great arrays", h("div", {class: "cards"}, w.acts.length > 0 && choices("formations", w.acts), w.going.map(one => card(one.name, one.place, h("p", {}, one.words))), w.standing.map(one => card(one.name, one.place, h("p", {class: "ok"}, "It stands."))))),
    f.body.length > 0 && list("What it has done to you", h("div", {class: "cards"}, f.body.map(one => card(one.name, null, one.gives && h("p", {class: "ok"}, one.gives), one.costs && h("p", {}, one.costs), one.act && choices("formations", [one.act])))))]};
}

export const formations = {
  parts: [["gates", "Gates"], ["diagrams", "Diagrams"], ["world", "Out in the world"]], rank: () => V.formations.rank.now?.number || 0,
  view: () => V.formations.set ? ({gates, diagrams, world})[S.part.formations]() : {list: [h("h2", {}, "You have no flags yet"), h("p", {class: "muted"}, V.formations.words || "Your first set is made for you, and with it comes the first Lot to bury."), h("div", {class: "narrow"}, choices("formations", V.formations.acts, {main: true}))]},
};
