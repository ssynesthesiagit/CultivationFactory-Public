// What the trades on the Workshop page share: what is open, how an act is sent, and how a Lot, a balance and a risky act look.
// The server says what can be done, at what odds and price; nothing here works out a rule.
import {api} from "./api.js?v=menuspeed6f3";
import {h, icon, relayed} from "./dom.js?v=tablelook1";
import {GRADES, PHASES, TEMPERS, glyph, line, seal, sign} from "./workshop-art.js";

/** The page as the server gave it. */
export let V = null;
/** What the player has open. */
export const S = {
  tab: "shelf", part: {shelf: "lots", harvest: "ground", alchemy: "stove", formations: "gates"}, ladder: false, drawer: false,
  lot: 0, seen: false, phase: "", square: "Wood 0 Mends", cell: ["Mends", "Mends"], bed: null, pair: null, gate: "Rest", turned: 0, stone: null,
  pick: null, form: "", values: {}, extra: {}, log: [], error: "",
};
let base = "", redraw = () => {}, busy = false;
const CLOSED = {pick: null, form: "", values: {}, extra: {}, error: ""};

export function begin(address, view, draw) { base = address; V = view; redraw = draw; }
export function show(change) { Object.assign(S, change); redraw(); }
/** Open something else: what was half filled in is gone. */
export const open = change => show({...CLOSED, ...change});

async function post(body, given) { return api(`${base}${given ? "/advancement" : ""}/trades`, {body: {...body, open_book: !relayed()}}); }

// Moving a Lot can be undone and shows at once where it lies: no words about it.
const QUIET = ["alchemy.seat", "formations.arrange"];
/** Do it. `given`: somebody at the table hands it out; the name of the part of the page that shows it. */
export async function send(trade, act, args, given = false) {
  if (busy) return;
  busy = true;
  let fresh = true;
  try {
    const {told, page} = await post({trade, do: act, args}, given);
    V = page;
    fresh = !QUIET.includes(`${trade}.${act}`);
    Object.assign(S, CLOSED, {log: fresh ? [told, ...S.log] : S.log, seen: false, drawer: false}, given && trade && {tab: trade, part: {...S.part, [trade]: given}});
  } catch (error) { S.error = error.message; }
  busy = false;
  redraw(fresh);
}

/* ---- small things ---- */
export const word = (known, value, otherwise) => known ? value : h("span", {class: "dash"}, otherwise);
export const btn = (title, onclick, more = {}) => h("button", {type: "button", class: "btn", onclick, ...more}, title);
export const seg = (items, now, choose, label) => h("span", {class: "seg", role: "group", "aria-label": label}, items.map(([key, title]) =>
  h("button", {type: "button", "aria-pressed": String(key === now), onclick: () => choose(key)}, title)));
export const notches = rank => h("span", {class: "notches", "aria-hidden": "true"}, Array.from({length: 9}, (_, i) => h("i", {class: i < rank ? "got" : i === rank ? "next" : ""})));
export const facts = lot => [`${GRADES[lot.step]} ${lot.phase.toLowerCase()}`, TEMPERS[lot.temper + 2], lot.virtue?.toLowerCase(), lot.quality && lot.quality !== "Normal" && lot.quality.toLowerCase()].filter(Boolean).join(", ");
export const list = (title, ...rows) => rows.flat().some(Boolean) && h("section", {class: "block"}, title && h("h2", {}, title), rows);
export const lines = texts => texts.length > 0 && h("ul", {class: "plain"}, texts.map(text => h("li", {}, text)));
export const card = (title, sub, ...rest) => h("article", {class: "card"}, title && h("h3", {}, title), sub && h("p", {class: "muted small"}, sub), rest);
export const pairs = rows => h("dl", {class: "facts"}, rows.filter(row => row && row[1]).map(([name, text]) => h("div", {}, h("dt", {}, name), h("dd", {}, text))));
const stepper = (value, low, high, set, title) => h("span", {class: "step"},
  h("button", {type: "button", "aria-label": `${title}: one less`, disabled: value <= low, onclick: () => set(value - 1)}, line("minus")), h("span", {class: "num"}, value),
  h("button", {type: "button", "aria-label": `${title}: one more`, disabled: value >= high, onclick: () => set(value + 1)}, line("plus")));

export function lotRow(lot, {count, would, off, pressed, onclick} = {}) {
  return h(onclick ? "button" : "div", {...(onclick && {type: "button", onclick}), class: `lot${off ? " off" : ""}`, "aria-pressed": pressed == null ? null : String(pressed), disabled: off},
    seal(lot), h("b", {}, lot.name), h("span", {class: "about"}, facts(lot)), count > 1 && h("span", {class: "cnt num"}, count), would && h("span", {class: "would"}, would));
}
/** Equal Lots lie on one pile: [first of them, how many]. */
export function piles(rows, same) {
  const found = new Map();
  for (const row of rows) { const key = same(row), pile = found.get(key); if (pile) pile[1]++; else found.set(key, [row, 1]); }
  return [...found.values()];
}
export const like = lot => [lot.name, lot.step, lot.phase, lot.temper, lot.virtue, lot.quality, lot.sealed].join("|");
export const phaseChips = (all = true, now = S.phase, choose = phase => show({phase})) => h("div", {class: "chips", role: "group", "aria-label": "Phase"}, [...(all ? [""] : []), ...PHASES].map(phase =>
  h("button", {type: "button", class: "chip", "aria-pressed": String(now === phase), onclick: () => choose(phase)}, phase && glyph(phase), phase || "Every Phase")));

/* ---- one gauge for every balance ---- */
const ZONES = {lost: "lost", cold: "cold", hot: "hot", good: "good", best: "best", even: "best", plain: "good"};
export function gauge({value, low, high, ends, bands, parts, ghosts = []}) {
  const at = n => `${(Math.max(low, Math.min(high, n)) - low + .5) / (high - low + 1) * 100}%`, middle = (bands.length - 1) / 2;
  const zone = (band, i) => ZONES[band.name] || (i < middle ? "hot" : i > middle ? "best" : "good");
  return h("div", {}, h("div", {class: "gauge", role: "img", "aria-label": sign(value), style: {"--n": high - low + 1}},
    h("div", {class: "track"}, bands.flatMap((band, i) => Array.from({length: band.high - band.low + 1}, () => h("i", {class: zone(band, i), title: band.words && `${band.name}. ${band.words}`})))),
    ghosts.map(n => h("span", {class: "ghost", style: {left: at(n)}})), h("span", {class: "pin num", style: {left: at(value)}}, sign(value)),
    h("div", {class: "ends"}, (ends || [bands[0].name, bands.at(-1).name]).map(text => h("span", {}, text)))),
  parts && h("dl", {class: "sum num"}, parts.map(([name, n]) => [h("dt", {}, name), h("dd", {}, sign(n))])));
}

/* ---- something to do ---- */
const ASKS = {};
/** What an act needs to be told first: `"trade.act": row => [field, …]`. */
export const asks = fields => Object.assign(ASKS, fields);
const fieldsOf = (trade, row) => (ASKS[`${trade}.${row.act}`]?.(row) || []).filter(Boolean);
const MANY = {"harvest.deepen": 5, "harvest.pay": 0, "alchemy.virtue": 12}; // 0: as many as it wants
const idOf = (trade, row) => JSON.stringify([trade, row.act, row.args, row.title]);

/** A field's value, or the first of its options. */
function valueOf(field) {
  if (field.arg in S.values) return S.values[field.arg];
  return field.value ?? (field.kind === "one" ? field.options[0]?.[0] : field.kind === "many" ? [] : field.kind === "count" ? field.low : "");
}
function filled(fields) {
  const args = {};
  for (const field of fields) {
    const value = valueOf(field);
    if (value === "" || value == null) continue;
    if (field.whole) Object.assign(args, value); else args[field.arg] = field.number ? Number(value) : field.split ? value.split(",").map(text => text.trim()).filter(Boolean) : value;
  }
  return args;
}
const ready = fields => fields.every(f => f.kind !== "many" || !f.exactly || valueOf(f).length === f.exactly);

function drawField(field) {
  const now = valueOf(field), set = value => show({values: {...S.values, [field.arg]: value}}), same = value => JSON.stringify(value) === JSON.stringify(now);
  if (field.kind === "text") {
    return h("label", {class: "field"}, h("span", {}, field.title), h("input", {type: field.number ? "number" : "text", min: field.number && 1, value: now, required: !field.optional, maxlength: 80, autocomplete: "off", list: field.known?.length ? `known-${field.arg}` : null,
      oninput: event => { S.values[field.arg] = event.target.value; }}), field.known?.length > 0 && h("datalist", {id: `known-${field.arg}`}, field.known.map(value => h("option", {value}))));
  }
  if (field.kind === "count") return h("div", {class: "row"}, h("span", {}, field.title), stepper(now, field.low, field.high, set, field.title));
  const press = value => field.kind === "one" ? set(value) : set(now.includes(value) ? now.filter(v => v !== value) : now.length === field.exactly ? now : [...now, value]);
  const on = value => field.kind === "one" ? same(value) : now.includes(value);
  const title = field.title && h("legend", {}, field.title);
  if (field.options.length > 12 && field.kind === "one") {
    return h("label", {class: "field"}, h("span", {}, field.title), h("select", {onchange: event => set(field.options[event.target.value][0])}, field.options.map(([value, text], i) => h("option", {value: i, selected: same(value)}, text))));
  }
  return h("fieldset", {class: "field"}, title, h("div", {class: field.lots ? "lots" : "chips"}, field.options.map(([value, text, about]) => field.lots
    ? lotRow(field.lots(value), {pressed: on(value), onclick: () => press(value)})
    : h("button", {type: "button", class: "chip", "aria-pressed": String(on(value)), title: about, onclick: () => press(value)}, PHASES.includes(text) && glyph(text), text))),
  field.kind === "one" && field.options.find(([value]) => same(value))?.[2] && h("p", {class: "muted small"}, field.options.find(([value]) => same(value))[2]));
}

/** What belongs to every choice of a panel: Cultivation Points, the talents, a hidden hand. */
function extras(panel) {
  const set = (arg, value) => show({extra: {...S.extra, [arg]: value}}), toggle = (args, on) => {
    const rest = Object.fromEntries(Object.entries(S.extra).filter(([key]) => !(key in args)));
    show({extra: on ? rest : {...rest, ...args}});
  };
  const check = (args, title, words) => { const on = Object.keys(args).every(key => S.extra[key] === args[key]);
    return h("button", {type: "button", class: "chip", "aria-pressed": String(on), title: words, onclick: () => toggle(args, on)}, title, words && h("span", {class: "about"}, words)); };
  const {spend, ways = [], hide, methods = []} = panel, rows = [];
  for (const way of [...(spend ? [{...spend, title: spend.words, words: null}] : []), ...ways]) {
    const now = S.extra[way.arg];
    if (way.high != null) rows.push(h("div", {class: "row"}, h("span", {}, way.title, way.words && h("span", {class: "about"}, way.words)), stepper(now ?? way.low, way.low, way.high, value => set(way.arg, value), way.title)));
    else if (way.options) {
      const options = Array.isArray(way.options) ? way.options : Object.entries(way.options);
      rows.push(h("label", {class: "field"}, h("span", {}, way.title, way.words && h("span", {class: "about"}, way.words)), h("select", {onchange: e => set(way.arg, options[e.target.value]?.[0])},
        h("option", {value: ""}, "No"), options.map(([value, text], i) => h("option", {value: i, selected: value === now}, text)))));
    } else rows.push(check({[way.arg]: true}, way.title, way.words));
  }
  if (hide) rows.push(check({[hide.arg]: true}, hide.title, hide.words));
  for (const row of methods) rows.push(check(row.arg, row.title, row.cp ? `${row.cp} CP` : row.harder ? `DC ${row.harder} higher` : ""));
  return rows.length > 0 && h("div", {class: "extras"}, rows);
}

function odds(row, lose) {
  const near = row.near || 0, bad = 100 - row.chance - near, parts = [["o", row.chance, row.win || "It works."], ["w", near, "A near miss."], ["b", bad, lose || (near ? "Ruined." : "It does not.")]].filter(part => part[1] > 0);
  return [h("span", {class: "odds", "aria-hidden": "true"}, parts.map(([kind, n]) => h("i", {class: kind, style: {flex: n}}))),
    h("span", {class: "legend"}, parts.map(([kind, n, text]) => h("span", {class: kind}, h("b", {class: "num"}, `${n}%`), h("span", {}, text))))];
}

/** One thing to do. `row.gone`: what it takes for good, said before a second press. `stop`: ends the risk, as big as going on. `main`: the one thing this panel is for. */
export function choice(trade, row, {panel, stop, main, given, quiet} = {}) {
  const fields = fieldsOf(trade, row), form = fields.length > 0 || Boolean(row.gone), id = idOf(trade, row), isOpen = S.form === id, mine = panel && row.act === panel.choices[0]?.act;
  const shown = mine && row.by_cp && panel.spend ? {...row, ...row.by_cp[S.extra[panel.spend.arg] || 0]} : row;
  const args = () => ({...row.args, ...(mine ? S.extra : {})}), sure = shown.chance == null;
  const press = () => row.lots ? pick(trade, row, args()) : form ? open({form: isOpen ? "" : id, extra: S.extra}) : send(trade, row.act, args(), given);
  const button = h("button", {type: "button", class: `choice${stop ? " stop" : main ? " take" : ""}`, disabled: !row.available, "aria-expanded": form ? String(isOpen) : null, onclick: press},
    h("span", {class: "top"}, h("b", {}, row.title), h("span", {class: "dc num"}, [shown.dc != null && `DC ${shown.dc}`, row.price].filter(Boolean).join(" · "))),
    row.why ? h("span", {class: "what"}, row.why) : [
      [row.words, row.gives].filter(Boolean).map(text => h("span", {class: "what"}, text)), sure && row.win && h("span", {class: "what ok"}, row.win),
      (sure || shown.chance === 100) && !quiet && row.lose && h("span", {class: "what warn"}, row.lose), !sure && odds(shown, quiet ? "" : row.lose)]);
  return isOpen ? h("form", {class: "open", onsubmit: event => { event.preventDefault(); if (ready(fields)) void send(trade, row.act, {...args(), ...filled(fields)}, given); }},
    button, h("div", {class: "form"}, row.gone && h("p", {class: "warn"}, row.gone), fields.map(drawField), h("button", {class: "btn main", disabled: !ready(fields)}, row.title))) : button;
}
export const choices = (trade, rows, more) => rows.length > 0 && h("div", {class: "choices"}, rows.map(row => choice(trade, row, more)));

/** The one panel for every risky act: what has happened, what each choice can win and lose, and what stopping gives. */
export function risk(trade, panel, title = panel.title) {
  const same = panel.choices.length > 1 && panel.choices.every(row => row.lose === panel.choices[0].lose) && panel.choices[0].lose;
  return h("section", {class: "block"},
    panel.so_far?.length > 0 && h("ul", {class: "sofar"}, panel.so_far.map(text => h("li", {}, line("check"), h("span", {}, text)))),
    title && h("h2", {}, title), panel.words && h("p", {class: "muted"}, panel.words), panel.coming && h("p", {}, panel.coming), panel.wakes && h("p", {}, `${panel.wakes.join(" or ")} opens its eyes.`),
    extras(panel), choices(trade, panel.choices, {panel, quiet: Boolean(same)}), same && h("p", {class: "small warn"}, `If it goes wrong: ${same}`),
    panel.stop && choice(trade, panel.stop, {panel, stop: true}), panel.win && h("p", {class: "muted small"}, panel.win),
    panel.others?.length > 0 && choices(trade, panel.others));
}

/* ---- choosing from the shelf ---- */
const given = (trade, row, picked) => {
  const [one] = picked, all = picked.map(o => o.index);
  if (`${trade}.${row.act}` in MANY) return trade === "harvest" ? {indices: all} : {lots: all};
  if (row.act === "arrange") return one.flag != null ? {flags: {[row.lots]: one.flag}} : {lots: {[row.lots]: one.index}};
  return row.act === "last" ? {prodigy: one.index} : trade === "alchemy" ? {lot: one.index} : {index: one.index};
};
export async function pick(trade, row, args = row.args, back) {
  open({pick: {trade, row, args, back, offers: null, chosen: [], phase: ""}, extra: S.extra});
  const mine = S.pick;
  try { mine.offers = await post({trade, place: row.lots}); } catch (error) { S.error = error.message; }
  if (S.pick === mine) redraw(true);
}
const offered = o => o.flag != null ? V.formations.set.flags[o.flag].lot : V.lots[o.index];

export function picker() {
  const {trade, row, args, back, offers, chosen, phase, sure} = S.pick, many = MANY[`${trade}.${row.act}`], fields = fieldsOf(trade, row);
  const take = picked => send(trade, row.act, {...args, ...filled(fields), ...given(trade, row, picked)});
  const rows = (offers || []).map(o => ({...o, lot: offered(o)})).filter(o => o.lot && (!phase || o.lot.phase === phase));
  const shown = many == null ? piles(rows, o => `${like(o.lot)}|${o.words}|${o.flag ?? ""}`) : rows.map(o => [o, 1]), fits = shown.filter(([o]) => o.fits), off = shown.filter(([o]) => !o.fits);
  const spent = o => V.lots[o.index]?.once && !["seat", "arrange", "place"].includes(row.act); // there is only one, and this uses it up
  const press = o => many == null ? spent(o) ? show({pick: {...S.pick, sure: o.index}}) : take([o]) : show({pick: {...S.pick, chosen: chosen.includes(o.index) ? chosen.filter(i => i !== o.index) : [...chosen, o.index]}});
  return h("section", {class: "block"}, h("div", {class: "row"}, h("h2", {}, row.title), h("button", {type: "button", class: "link", onclick: () => open({})}, "Back")),
    row.price && h("p", {class: "muted"}, `${row.price}.`), back, fields.map(drawField), phaseChips(true, phase, chosen => { S.pick.phase = chosen; show({}); }),
    h("div", {class: "lots"}, fits.map(([o, count]) => [lotRow(o.lot, {count, would: o.words, pressed: many == null ? null : chosen.includes(o.index), onclick: () => press(o)}),
      many == null && sure != null && sure === o.index && h("div", {class: "form"}, h("p", {class: "warn"}, "There is only one in the world, and this uses it up."), btn(row.title, () => take([o]), {class: "btn main"}))])),
    offers && !fits.length && h("p", {class: "muted"}, phase ? "Nothing of this Phase fits." : new Set(off.map(([o]) => o.words)).size === 1 ? off[0][0].words : "Nothing on your shelf fits."),
    many != null && h("button", {type: "button", class: "btn main", disabled: many ? chosen.length !== many : !chosen.length, onclick: () => take(chosen.map(index => ({index})))}, many ? `Take these (${chosen.length} of ${many})` : "Give these"),
    off.length > 0 && h("details", {}, h("summary", {}, `${off.length} that ${off.length > 1 ? "don't" : "doesn't"} fit`), h("div", {class: "lots"}, off.map(([o, count]) => lotRow(o.lot, {count, would: o.words, off: true})))));
}

/* ---- what happened ---- */
function told(t) {
  return [t.roll && h("p", {class: "roll num"}, `You rolled ${t.roll.die}. That makes ${t.roll.total}${t.roll.dc != null ? ` against DC ${t.roll.dc}` : ""}.`), h("p", {class: "said"}, t.message),
    (t.changes.length > 0 || t.days > 0) && h("p", {class: "changes num"}, t.days > 0 && h("span", {class: "muted"}, `${t.days.toLocaleString("en-US")} ${t.days > 1 ? "days" : "day"}`), t.changes.map(c => h("span", {class: c.good ? "ok" : "bad"}, c.words))),
    t.gained.length > 0 && h("div", {class: "lots"}, piles(t.gained, like).map(([lot, count]) => lotRow(lot, {count}))), lines(t.events), t.encounter && h("p", {class: "warn"}, t.encounter)];
}
export function receipt() {
  const news = !S.log.length && V.news.length > 0;
  return (S.error || S.log.length > 0 || news) && h("section", {class: "receipt"}, S.error && h("p", {class: "bad"}, icon("error"), S.error), !S.error && S.log.length > 0 && told(S.log[0]), !S.error && news && lines(V.news));
}
export const older = () => S.log.length > 1 && h("section", {class: "block"}, h("h2", {}, "Before that"), h("ul", {class: "before"}, S.log.slice(1, 4).map(t => h("li", {}, told(t)))));
