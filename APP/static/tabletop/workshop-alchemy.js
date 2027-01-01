// Alchemy on the Workshop page: the stove, pills, fires and the furnace, the book, and the two Tables.
import {h} from "./dom.js?v=tablelook1";
import {GRADES, VIRTUES, cup, glyph, pill, stove} from "./workshop-art.js";
import {S, V, asks, btn, card, choice, choices, gauge, lines, list, open, pairs, pick, risk, send, show, word} from "./workshop-parts.js";

const FIELDS = {
  place: () => ({arg: "place", kind: "text", title: "Where", value: V.harvest?.region || "home"}),
  name: () => ({arg: "name", kind: "text", title: "Who"}),
  facts: () => ({arg: "facts", kind: "many", exactly: 2, title: "The two things you want to know", options: [["step", "Grade"], ["phase", "Phase"], ["temper", "Temper"]], value: ["step", "phase"]}),
  page: () => ({arg: "page", kind: "one", title: "Which page", options: V.alchemy.book.pages.filter(p => p.own).map(p => [p.index, p.name])}),
  victim: () => ({arg: "passive", kind: "text", number: true, title: "Their passive Perception", value: 10}),
};
const needs = row => typeof row.asks === "string" ? [FIELDS[row.asks]()] : row.asks ? Object.entries(row.asks).map(([arg, options]) => ({arg, kind: "one", title: {eats: "What it eats", furnace: "In the furnace, like", fight: "In a fight, like"}[arg], options: options.map(o => [o, o])})) : [];
asks(Object.fromEntries(["sell", "heir", "fingers", "order", "poison", "inherit"].map(act => [`alchemy.${act}`, needs])));
asks({
  "alchemy.virtue": () => [{arg: "name", kind: "text", title: "What it is called"}, {arg: "virtues", kind: "many", exactly: 2, title: "The two Virtues it has at once", options: VIRTUES.map(v => [v, v])}],
  "null.morning": () => [{arg: "pages", kind: "many", title: "Free pills for the morning", value: V.alchemy.morning, options: V.alchemy.book.pages.filter(p => p.free.fits).map(p => [p.index, p.name, p.free.words])}],
});

/* ---- the stove ---- */
function head(p, covered) {
  const sure = p.lines || 0;
  return h("section", {class: "pillbox"}, covered ? cup() : pill(p.phase, sure, p.most - sure), h("div", {},
    h("h2", {}, p.title), h("p", {}, h("b", {}, `${p.strength}. `), word(p.what.known, p.what.value, p.what.words)), h("p", {class: "muted small"}, word(p.road.known, p.road.value, p.road.words)), p.ring && h("p", {class: "ok"}, p.ring)));
}
function stoveView() {
  const a = V.alchemy, {panel} = a, working = Boolean(a.work.seats), choose = a.fires.choose, row = choose.find(f => f.chosen), yours = a.fires.yours[row?.args.lot];
  const seats = a.stove.seats, covered = working && "late" in a.work && !a.work.lift;
  const scene = stove({seats, fire: row?.title || "No fire", cold: yours && ["cold", "cool"].includes(yours.temper), glow: working ? a.work.high ? 320 : 240 : 150, busy: working, picked: S.pick?.row.act === "seat" ? S.pick.row.args.place : null, onSeat: seat, onFire: () => open({part: {...S.part, alchemy: "fires"}})});
  if (!panel) return {scene, work: [h("h2", {}, a.stove.empty.title), h("p", {class: "muted"}, a.stove.empty.words), h("p", {class: "muted small"}, "Press a seat to choose a Lot for it. An arrow between two seats is lit when one feeds the next.")]};
  return {scene, work: [panel.pill && head(panel.pill, covered), !working && panel.gauge && balance(panel.gauge), risk("alchemy", panel), working && panel.gauge && balance(panel.gauge)]};
}
const balance = g => h("section", {class: "block"}, h("div", {class: "row"}, h("h2", {}, "Lean"), h("span", {class: "muted"}, g.words)), gauge(g));
function seat(i) {
  const {seat: name, lot, lots} = V.alchemy.stove.seats[i], back = lot && btn(`Take back ${lot.name}`, () => void send("alchemy", "seat", {place: i}));
  void pick("alchemy", {act: "seat", args: {place: i}, title: name, lots}, {place: i}, back);
}

/* ---- pills, the belt, the body, a patient ---- */
const pillCard = p => card(p.name, [p.grade, `${p.band}, ${p.lines} ${p.lines === 1 ? "line" : "lines"}`, p.price, p.maker && `by ${p.maker}`].filter(Boolean).join(" · "), h("p", {}, p.words), h("details", {}, h("summary", {}, "How it is taken"), h("p", {class: "muted small"}, p.road)), choices("alchemy", p.acts));
function pills() {
  const a = V.alchemy, b = a.body, sick = a.patient, free = a.book.pages.filter(p => p.free.fits);
  const change = [b.max_hp && `${b.max_hp > 0 ? "+" : "−"}${Math.abs(b.max_hp)} maximum HP`, b.attack && `+${b.attack} on attack rolls`, b.save_dc && `+${b.save_dc} on your Save DC`, b.ac && `+${b.ac} AC`, b.breakthrough && `−${Math.abs(b.breakthrough)} on breakthroughs`, b.exhaustion && `${b.exhaustion} Exhaustion`, b.heals_only_from_pills && "only pills heal you"].filter(Boolean);
  return {list: [sick && list("Somebody is ill", h("div", {class: "cards"}, card(sick.name, sick.words, h("dl", {class: "grid"}, [["step", "Grade"], ["phase", "Phase"], ["temper", "Temper"]].map(([key, title]) => h("div", {}, h("dt", {}, title), h("dd", {class: sick.facts[key].known ? "" : "faint"}, sick.facts[key].known ? sick.facts[key].value : "not read yet")))), choices("alchemy", sick.acts)))),
    list("Pills", a.pills.length ? h("div", {class: "cards"}, a.pills.map(pillCard)) : h("p", {class: "muted"}, "You have none. What you cook lies here.")),
    list(`On your belt: ${a.belt.pills.length} of ${a.belt.room}`, a.belt.pills.length > 0 ? h("div", {class: "cards"}, a.belt.pills.map(pillCard)) : h("p", {class: "muted"}, "A pill on your belt is at hand in a fight."),
      free.length > 0 && h("div", {class: "narrow"}, choice(null, {act: "morning", args: {}, title: "What you cook every morning", gives: a.morning.length ? a.morning.map(i => a.book.pages[i].name).join(", ") : "Nothing yet. Small pages of your own cost you nothing.", available: true}))),
    list("Your body", h("p", {class: "num"}, `Impurity ${b.impurity}${b.next ? `. Something changes at ${b.next}.` : "."}`), change.length > 0 && h("p", {}, `${change.join(", ")}.`), lines(b.lines), h("div", {class: "narrow"}, choices("alchemy", b.acts)), a.dregs > 0 && h("p", {}, `${a.dregs} ${a.dregs > 1 ? "doses" : "dose"} of Bitter Dregs.`))]};
}

/* ---- fires and furnace ---- */
function fires() {
  const a = V.alchemy, f = a.fires, p = a.furnace, long = a.long;
  const furnace = card(p.name || "No furnace", p.kind && p.kind.toLowerCase() !== p.name.toLowerCase() ? p.kind : null, h("p", {}, p.words), p.spirit && pairs([[p.spirit.name, p.spirit.gives], ["It wants", p.spirit.wants], p.spirit.sulks && ["It sulks", "You denied it what it wants."]]),
    p.scars != null && p.next_scar && h("p", {class: "muted small num"}, `${p.scars} ${p.scars === 1 ? "Scar" : "Scars"}. At ${p.next_scar} it changes.`), choices("alchemy", p.acts));
  const fire = one => card(one.name, `${one.stage}, ${one.temper}. Eats what ${one.eats.toLowerCase()}.`, one.state && h("p", {class: "warn"}, one.state), pairs([["In the furnace", one.furnace.join(" ")], ["In a fight", one.fight.join(" ")], ["Its price", one.price]]), choices("alchemy", one.acts));
  const found = one => card(one.name, `${one.grade}. ${one.place}`, h("p", {}, one.refuses), choices("alchemy", [one.act]));
  const great = [...a.great.last_shelf.map(r => card(r.name, r.half ? "Half a page" : "The Last Shelf", word(!r.half, r.words, "The other half of this page is somewhere else."), lines(r.things.map(t => typeof t === "string" ? t : "The third thing is on the other half.")), choices("alchemy", r.acts))),
    ...a.great.formulas.map(r => card(r.name, r.grade, h("p", {}, r.words), choices("alchemy", [r.act])))];
  const slow = [...long.slow.map(s => card(s.name, s.grade, h("p", {}, s.words), choices("alchemy", s.acts))), ...long.works.map(w => card(w.name, w.words)), ...long.spirits.map(s => card(s.name || "A pill spirit", s.words))];
  return {list: [list("What burns under the furnace", h("div", {class: "chips"}, f.choose.map(row => h("button", {type: "button", class: "chip", "aria-pressed": String(Boolean(row.chosen)), disabled: !row.available, onclick: () => void send("alchemy", row.act, row.args)}, row.title))), f.choose.filter(row => row.why).map(row => h("p", {class: "muted small"}, `${row.title}: ${row.why}`))),
    list(null, h("div", {class: "cards"}, furnace, f.yours.map(fire), f.found.map(found), card("Ask after a strange fire", "A month of asking. Then you know where one burns.", choices("alchemy", f.seek)))),
    great.length > 0 && list("Great pills", h("div", {class: "cards"}, great)), (slow.length > 0 || long.acts.length > 0) && list("Work of years", h("div", {class: "cards"}, long.acts.length > 0 && choices("alchemy", long.acts), slow)),
    f.every && list("Every strange fire", h("div", {class: "cards"}, f.every.map(one => card(one.name, one.grade, word(one.known, one.value, "You have not met it.")))))]};
}

/* ---- the book ---- */
function book() {
  const {pages, named} = V.alchemy.book;
  const page = p => card(p.name, `${p.grade}, ${p.band}${p.own ? "" : " · somebody else's"}${p.sold.length ? ` · sold in ${p.sold.join(", ")}` : ""}`, h("p", {}, p.words),
    h("ul", {class: "seats"}, p.seats.map(s => h("li", {}, glyph(s.phase), h("span", {class: "muted"}, s.seat), h("span", {}, s.name)))), h("p", {class: "muted small"}, p.free.fits ? `For nothing, every morning: ${p.free.words}` : p.free.words), choices("alchemy", p.acts));
  const old = r => card(r.name, `${r.grade}, DC ${r.dc}, ${r.hours}`, h("p", {}, r.words), h("ul", {class: "seats"}, r.things.map(t => h("li", {class: t.have ? "ok" : ""}, h("span", {class: "muted"}, t.seat), h("span", {}, t.name, t.have && ", on your shelf")))), choices("alchemy", r.acts));
  return {list: [list("Pages you wrote", pages.length ? h("div", {class: "cards"}, pages.map(page)) : h("p", {class: "muted"}, "Every pill that works is written down here by itself.")), named.length > 0 && list("Old pages", h("div", {class: "cards"}, named.map(old)))]};
}

/* ---- Lords and Envoys: 144 pairs ---- */
function table() {
  const {lords, roads, mistakes, pairs: known} = V.alchemy.found, [lord, envoy] = S.cell, has = (l, e) => known.found.some(([a, b]) => a === l && b === e);
  const grid = h("div", {class: "book tables"}, h("span", {class: "c hd corner small"}, "Lord, then Envoy"), VIRTUES.map(v => h("span", {class: "c hd", "aria-hidden": "true"}, h("span", {class: "up"}, v))),
    VIRTUES.map(l => [h("span", {class: "c rw"}, l), VIRTUES.map(e => h("button", {type: "button", class: `c${has(l, e) ? " held" : ""}${l === lord ? " here" : ""}`, "aria-label": `Lord ${l}, Envoy ${e}${has(l, e) ? ", found" : ""}`, "aria-pressed": String(l === lord && e === envoy), onclick: () => show({cell: [l, e], seen: true})}, h("span", {class: "only-phone"}, e)))]));
  const wrong = mistakes[lord];
  return {list: [h("div", {class: "row"}, h("h2", {}, `${known.count} of ${known.of} pairs found`), h("span", {class: "muted"}, known.words)), h("div", {class: "only-phone"}, h("div", {class: "chips"}, VIRTUES.map(v => h("button", {type: "button", class: "chip", "aria-pressed": String(v === lord), onclick: () => show({cell: [v, envoy]})}, v)))), grid],
    over: S.seen, work: [h("section", {class: "block"}, h("h2", {}, `A Lord that ${lord.toLowerCase()}`), word(lords[lord].known, lords[lord].known && h("dl", {class: "facts"}, lords[lord].value.map((text, i) => h("div", {}, h("dt", {}, GRADES[i + 1]), h("dd", {}, text)))), `You haven't cooked anything that ${lord.toLowerCase()} yet.`)),
      h("section", {class: "block"}, h("h2", {}, `An Envoy that ${envoy.toLowerCase()}`), h("p", {}, word(roads[envoy].known, roads[envoy].value, `You haven't used an Envoy that ${envoy.toLowerCase()} yet.`))),
      h("section", {class: "block"}, h("h2", {}, "When it leans too far"), pairs([["Too hot", word(wrong.hot.known, wrong.hot.value, "You have not seen it.")], ["Too cold", word(wrong.cold.known, wrong.cold.value, "You have not seen it.")]]), (wrong.hot.known || wrong.cold.known) && h("p", {class: "muted small"}, "T is the tier of the pill."))]};
}

export const alchemy = {
  parts: [["stove", "Stove"], ["pills", "Pills"], ["fires", "Fires"], ["book", "Book"], ["pairs", "Pairs"]], rank: () => V.alchemy.rank.number,
  view: () => ({stove: stoveView, pills, fires, book, pairs: table})[S.part.alchemy](),
};
