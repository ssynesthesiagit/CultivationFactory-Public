// The Workshop (/static/tabletop/workshop.html?project=<id>): one shelf of Lots, and Harvest, Alchemy and Formations as tabs beside it.
// It reads GET /api/tabletop/characters/<id>/trades, does things with POST to the same address, and lets the table hand
// things out with POST …/advancement/trades, which the relay keeps from the players' phones.
import {api, enc} from "./api.js?v=menuspeed6f3";
import {armTips, h, relayed} from "./dom.js?v=tablelook1";
import {GRADES, PHASES, VIRTUES, glyph, line, seal, tint} from "./workshop-art.js";
import {S, V, asks, begin, btn, choice, choices, facts, like, list, lotRow, notches, older, open, pairs, phaseChips, picker, piles, receipt, seg, send, show, word} from "./workshop-parts.js";
import {alchemy} from "./workshop-alchemy.js";
import {formations} from "./workshop-formations.js";
import {harvest} from "./workshop-harvest.js";

const TRADES = {harvest, alchemy, formations}, NAME = {shelf: "The shelf", harvest: "Harvest", alchemy: "Alchemy", formations: "Formations"};

/* ---- the shelf ---- */
const SEATS = ["Lord", "Minister", "Assistant", "Envoy"];
function lot() {
  const one = V.lots[S.lot] || V.lots[0];
  if (!one) return null;
  const as = V.alchemy?.lots[one.index], gate = V.formations?.lots?.[one.index], stove = V.alchemy?.stove.seats, busy = V.alchemy?.work.seats;
  const extra = [["Hour", one.hour], ["Years", one.years && Math.floor(one.years).toLocaleString("en-US")], ["Lasts", gate?.lasts && `${gate.lasts} in the ground`]];
  return [h("section", {class: "lothead"}, seal(one), h("div", {}, h("h2", {}, one.name), h("p", {class: "muted"}, facts(one)), one.line && h("p", {class: "small"}, one.line))),
    pairs([as && ["As a Lord", word(as.as_lord.known, as.as_lord.words, as.as_lord.words)], as && ["As an Envoy", word(as.as_envoy.known, as.as_envoy.words, as.as_envoy.words)], gate && ["Under a kind gate", gate.kind], gate && ["Under an unkind gate", gate.unkind], ...extra]),
    as && !busy && h("section", {class: "block"}, h("h3", {}, "Put it on the stove"), h("div", {class: "chips"}, stove.map((seat, i) => btn(SEATS[i], () => { S.tab = "alchemy"; S.part.alchemy = "stove"; void send("alchemy", "seat", {place: i, lot: one.index}); }, {title: seat.lot && `${seat.lot.name} comes back`})))),
    gate && btn("Bury it under a gate", () => { S.part.formations = "gates"; open({tab: "formations"}); }), choices("harvest", one.uses)];
}
function lots() {
  const rows = V.lots.filter(one => !S.phase || one.phase === S.phase).sort((a, b) => b.step - a.step || PHASES.indexOf(a.phase) - PHASES.indexOf(b.phase) || a.name.localeCompare(b.name));
  const now = V.lots[S.lot] || V.lots[0];
  return {list: [h("div", {class: "filters"}, phaseChips()), rows.length ? h("div", {class: "lots"}, piles(rows, like).map(([one, count]) => lotRow(one, {count, pressed: like(one) === like(now), onclick: () => open({lot: one.index, seen: true})})))
    : h("p", {class: "muted"}, V.lots.length ? "Nothing of this Phase." : "Your shelf is empty. What you take, buy or are given lies here.")], over: S.seen, work: lot()};
}
const TEMPER = [-2, -1, 0, 1, 2], TEMPERED = ["cold", "cool", "even", "warm", "hot"];
function herbal() {
  const {squares, named, count, next} = V.harvest.herbal, names = {...named};
  for (const m of V.materials) names[`${m.phase} ${m.temper} ${m.virtue}`] ??= m.name;
  const [phase, temper, ...rest] = S.square.split(" "), virtue = rest.join(" "), got = squares[S.square], shown = S.phase || phase;
  const grid = h("div", {class: "book herb"}, h("span", {class: "c hd"}), PHASES.map(p => TEMPER.map((t, i) => h("span", {class: `c hd small${p === shown ? " here" : ""}`, title: `${p}, ${TEMPERED[i]}`}, i === 2 ? glyph(p) : ""))),
    VIRTUES.map(v => [h("span", {class: "c rw"}, v), PHASES.map(p => TEMPER.map(t => { const key = `${p} ${t} ${v}`, name = squares[key]?.name || names[key];
      return h("button", {type: "button", class: `c${p === shown ? " here" : ""}${squares[key] ? " held" : name ? " named" : ""}`, style: {"--p": tint(p)}, "aria-label": `${p}, ${TEMPERED[t + 2]}, ${v}: ${squares[key] ? `${name}, drawn` : name || "blank"}`, "aria-pressed": String(key === S.square), onclick: () => show({square: key, seen: true})}); }))]));
  const same = V.lots.filter(one => `${one.phase} ${one.temper} ${one.virtue}` === S.square);
  return {list: [h("div", {class: "row"}, h("h2", {}, `${count} of 300 squares drawn`), next && h("span", {class: "muted"}, `Something changes at ${next}.`)), h("div", {class: "only-phone"}, phaseChips(false, shown)), grid,
    h("p", {class: "muted small"}, "Within a Phase the squares run from cold to hot. A full square is drawn, a ring has a name, an empty one nobody has held.")], over: S.seen,
  work: [h("section", {class: "block"}, h("h2", {}, got?.name || names[S.square] || "A blank square"), h("p", {class: "muted"}, `${phase}, ${TEMPERED[+temper + 2]}, ${virtue.toLowerCase()}.`), got ? lotRow(got) : h("p", {}, names[S.square] ? "It has a name, and you have not drawn it yet." : "Nobody has a name for this one. Cross two plants whose child falls here, or find it, and the name is yours.")),
    same.length > 0 && list("On your shelf", h("div", {class: "lots"}, piles(same, like).map(([one, count]) => lotRow(one, {count}))))]};
}
const shelf = {parts: () => V.harvest ? [["lots", "Lots"], ["herbal", "Herbal"]] : [], view: () => S.part.shelf === "herbal" && V.harvest ? herbal() : lots()};

/* ---- the nine ranks ---- */
function ladder(trade) {
  const rank = TRADES[trade].rank();
  return {list: [h("ol", {class: "ladder"}, V.ladders[trade].map((row, i) => h("li", {class: i < rank ? "got" : i === rank ? "now" : ""}, h("span", {class: "n num"}, i + 1), h("h3", {}, row.name), h("p", {class: "deed"}, row.deed), h("p", {class: "opens"}, row.opens))))]};
}

/* ---- at the table: time, rest, and what somebody hands out ---- */
const lotNames = () => V.materials.map(m => [m.name, `${m.name} (${GRADES[m.step]} ${m.phase.toLowerCase()})`]).sort((a, b) => a[0].localeCompare(b[0]));
asks({
  "null.time": () => [{arg: "days", kind: "one", title: "How long", options: [[1, "A day"], [7, "A week"], [30, "A month"], [90, "A season"], [365, "A year"]]}],
  "null.give": row => row.money ? [{arg: "gt", kind: "text", number: true, title: "Gold Taels", value: 100}]
    : [{arg: "name", kind: "one", title: "Which Lot", options: lotNames()}, {arg: "quality", kind: "one", title: "Quality", value: "Normal", options: ["Bruised", "Normal", "Pure", "Perfect"].map(q => [q, q])}, {arg: "count", kind: "count", title: "How many", low: 1, high: 20}],
  "harvest.find": () => [{arg: "name", kind: "one", title: "What stands there", options: lotNames()}, {arg: "site", kind: "text", title: "Where, if they may come back to it", optional: true}],
  "alchemy.page": () => [{arg: "name", kind: "one", title: "Which page", options: V.table.pages.map(n => [n, n])}],
  "alchemy.illness": () => [{arg: "name", kind: "one", title: "What they have", options: V.table.illnesses.map(n => [n, n])}, {arg: "cl", kind: "count", title: "Level of whoever is ill, or laid the curse", low: 1, high: 40}],
  "formations.witness": () => [{arg: "deed", kind: "one", title: "What was done", options: V.table.deeds.map(([key, words]) => [key, words])}],
  "formations.squares": row => row.given ? [{arg: "stakes", kind: "text", title: "What is at stake"}] : row.paint ? [{arg: "paint", kind: "one", title: "You may paint one stone", options: [[null, "Leave them"], ...PHASES.flatMap(a => PHASES.filter(b => a !== b).map(b => [[a, b], `${a} into ${b}`]))]}] : [],
});
const gift = (act, title, more = {}) => ({act, args: {}, title, available: true, ...more});
function drawer() {
  const set = V.formations?.set, rows = [[null, gift("time", "Let time pass")], [null, gift("rest", "Rest for an hour", {args: {long: false}})], [null, gift("rest", "Sleep through the night", {args: {long: true}})], [null, gift("give", "Hand out a Lot")], [null, gift("give", "Hand out money", {money: true})],
    V.harvest && ["harvest", gift("find", "A source stands before them"), "taking"], V.alchemy && ["alchemy", gift("page", "An old page turns up"), "book"], V.alchemy && ["alchemy", gift("illness", "Somebody is ill"), "pills"],
    set && ["formations", {act: "enter", args: {}, title: "They come upon a standing array", available: true, asks: "place", given: true}, "gates"], set && ["formations", gift("squares", "Somebody sits down to Nine Squares", {given: true}), "world"], set && ["formations", gift("witness", "A deed was seen"), "gates"]].filter(Boolean);
  return h("aside", {class: "over-sheet", "aria-label": "At the table"}, h("div", {class: "row"}, h("h2", {}, "At the table"), h("button", {type: "button", class: "link", onclick: () => open({drawer: false})}, "Close")), h("p", {class: "muted"}, "Time, rest and what the world puts before them. Only here, never on a phone."),
    S.error && h("p", {class: "bad"}, S.error), h("div", {class: "choices"}, rows.map(([trade, row, part]) => choice(trade, row, {given: part || true}))));
}

/* ---- the frame ---- */
export function draw() {
  const tab = S.tab, trade = TRADES[tab], parts = trade ? trade.parts : shelf.parts(), rank = trade?.rank(), go = key => { S.log = []; open({tab: key, ladder: false, seen: false, flag: null}); };
  const view = S.ladder && trade ? ladder(tab) : trade ? trade.view() : shelf.view(), purse = V.purse, tabs = ["shelf", ...V.trades];
  const back = `/tabletop/sheet?project=${enc(project)}`, table = !relayed() && V.table, rankName = key => V.ladders[key][TRADES[key].rank() - 1]?.name || "No rank yet";
  const news = receipt(), choosing = S.pick && !S.drawer && picker(), work = view.scene && choosing ? [choosing] : view.work;
  const money = () => h("p", {class: "purse num"}, h("span", {}, purse.money), h("span", {}, `${purse.hp[0]} of ${purse.hp[1]} HP`), purse.cp[1] > 0 && h("span", {}, `${purse.cp[0]} of ${purse.cp[1]} CP`), purse.more.map(text => h("span", {}, text)));
  return h("div", {class: "app"},
    h("aside", {class: "rail"}, h("div", {class: "who"}, h("a", {href: back}, line("back"), "Character sheet"), h("h1", {}, V.name), h("p", {}, `Level ${V.level}`)),
      h("nav", {class: "nav", "aria-label": "Workshop"}, tabs.map(key => h("button", {type: "button", "aria-current": key === tab ? "page" : null, onclick: () => go(key)}, line(key), h("b", {}, NAME[key]), h("span", {class: "sub"}, key === "shelf" ? `${V.lots.length} ${V.lots.length === 1 ? "Lot" : "Lots"}` : rankName(key)), key !== "shelf" && notches(TRADES[key].rank())))),
      money(), table && btn("At the table", () => open({drawer: true}))),
    h("header", {class: "topbar"}, h("a", {href: back, "aria-label": "Back to the character sheet"}, line("back")), h("b", {class: "serif"}, V.name), table && btn("At the table", () => open({drawer: true})), money()),
    h("main", {}, h("div", {class: "head"}, h("h1", {}, NAME[tab]), parts.length > 1 && seg(parts, S.ladder ? "" : S.part[tab], key => { S.log = []; open({part: {...S.part, [tab]: key}, ladder: false, seen: false}); }, NAME[tab]),
      trade && h("button", {type: "button", class: "rankbtn", "aria-pressed": String(S.ladder), onclick: () => open({ladder: !S.ladder})}, h("span", {}, rankName(tab)), notches(rank))),
    h("div", {class: `body${view.scene || view.work ? "" : " wide"}${view.scene ? " placed" : ""}`}, view.scene || h("div", {class: "page"}, !view.scene && news, view.list, !view.scene && older()),
      (view.scene || view.work) && h("div", {class: `work${view.over && !view.scene ? " over-sheet" : ""}`}, view.over && h("button", {type: "button", class: "link only-phone", onclick: () => show({seen: false})}, "Close"), view.scene && news, work, view.scene && older()))),
    h("nav", {class: "tabs", "aria-label": "Workshop"}, tabs.map(key => h("button", {type: "button", "aria-current": key === tab ? "page" : null, onclick: () => go(key)}, line(key), NAME[key]))),
    choosing && !view.scene && h("aside", {class: "over-sheet", "aria-label": "Choose a Lot"}, choosing), S.drawer && table && drawer());
}

const project = new URLSearchParams(globalThis.location?.search).get("project"), root = globalThis.document?.getElementById("app");
let last = "";
/** Draw it all again, and leave the eye and the keyboard where they were. `fresh`: something has happened, so show what. */
function paint(fresh) {
  const parts = () => [".page", ".work", ".over-sheet"].map(name => root.querySelector(name)), keys = () => [...root.querySelectorAll("button,input,select,a,summary")];
  const here = JSON.stringify([S.tab, S.part[S.tab], S.ladder]), tops = parts().map(el => el?.scrollTop || 0), at = keys().indexOf(document.activeElement), top = scrollY;
  root.replaceChildren(draw());
  if (here === last) { parts().forEach((el, i) => { if (el) el.scrollTop = tops[i]; }); scrollTo(0, top); if (at >= 0) keys()[at]?.focus({preventScroll: true}); } else scrollTo(0, 0);
  last = here;
  if (fresh) { root.querySelector(S.pick ? ".work, .over-sheet" : ".receipt")?.scrollIntoView({block: "nearest"}); document.getElementById("said").textContent = S.error || S.log[0]?.message || ""; }
}
if (project && root) {
  const address = `/api/tabletop/characters/${enc(project)}`;
  try { begin(address, await api(`${address}/trades?open_book=${!relayed()}`), paint); document.title = `${V.name} · Workshop`; paint(); } catch (error) { root.replaceChildren(h("p", {class: "alone"}, error.message)); }
  armTips();
}
