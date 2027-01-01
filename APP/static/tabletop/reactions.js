// The Reactions of a fighter, as every page shows them: the sign that says whether its Reaction is left, and the one list
// where its player sets for each of them: ask, auto or off. The question itself is reaction-window.js.
// `plan` is what the character's sheet sends: {all, each, choices: [{id, name, when, takes_reaction, price, setting, paid_by}],
// by_itself: [{id, name, paid_by}]} (combat/reaction_plan.py). `reaction` is what the fight says about a fighter a player holds: {ready, text, quiet, auto,
// source_id} (combat/reaction_spent.py).
import {h} from "./dom.js?v=tablelook1";
import {payFrom} from "./paying.js";
import {renderReadableRules} from "./rules.js?v=tablelook1";

const SETTINGS = [["ask", "Ask"], ["auto", "Auto"], ["off", "Off"]];
const HALVES = [[true, "Takes your Reaction"], [false, "Your Reaction stays"]], FOLDED = "tt-reactions-folded";

/** A drawing of a few strokes. */
export function strokes(name, ...shapes) {
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
  for (const [key, value] of Object.entries({class: name, viewBox: "0 0 24 24", "aria-hidden": "true"})) svg.setAttribute(key, value);
  svg.append(...shapes.map(shape => {
    const node = document.createElementNS(ns, shape === "disc" ? "circle" : "path");
    for (const [key, value] of Object.entries(shape === "disc" ? {cx: 12, cy: 12, r: 11} : {d: shape})) node.setAttribute(key, value);
    return node;
  }));
  return svg;
}

/** The one sign of the Reaction: a filled disc with a returning stroke, and an empty ring once it is spent. */
export const sign = ready => strokes(ready ? "rx-sign" : "rx-sign is-spent", "disc", "M16.5 17v-2.8a4 4 0 0 0-4-4H7.6M10.8 6.9 7.4 10.2l3.4 3.3");

/** The sign in words, as a button that opens the list. */
export const reactionLine = ({ready, text}, {mine = false, open}) => h("button", {type: "button", class: "rx-line", title: "Open your reactions", onclick: open},
  sign(ready), h("b", null, ready ? mine ? "Reaction" : "Reaction ready" : "Reaction spent"), !ready && h("small", null, text));

/** Set these reactions, in the plan itself: everything that shows it reads the same one. */
export function choose(plan, rows, value) {
  if (rows.length === plan.choices.length) Object.assign(plan, {all: value, each: {}});
  else plan.each = {...plan.each, ...Object.fromEntries(rows.map(row => [row.id, value]))};
  for (const row of rows) row.setting = value;
}

/** Take over what was set in another window. */
export function adopt(plan, {all, each}) {
  Object.assign(plan, {all, each});
  for (const row of plan.choices) row.setting = each[row.id] || all;
}

/** The switch of one reaction or of several. */
export const setting = (rows, label, set) => h("span", {class: "rx-set", role: "group", "aria-label": `${label}: when it is used`}, SETTINGS.map(([value, text]) =>
  h("button", {type: "button", "data-v": value, "aria-pressed": String(rows.every(row => row.setting === value)), onclick: () => set(value)}, text)));

/** {node, draw(quiet), find(query)}: `save` keeps the changed plan, `savePools` which pool pays, `rules(id)` gives a reaction's
 * printed text. */
export function createReactions(plan, {save, savePools, rules}) {
  const node = h("div", {class: "rx-list"}), open = new Set(), folded = new Set(JSON.parse(localStorage.getItem(FOLDED) || "[]"));
  let quiet = [], query = "", drawn = "";
  const found = () => plan.choices.filter(row => !query || `${row.name} ${row.when}`.toLowerCase().includes(query));
  const change = (rows, label) => setting(rows, label, value => { choose(plan, rows, value); draw(quiet); save(); });

  function line(row) {
    const shown = open.has(row.id), text = rules(row.id);
    return h("li", {class: row.setting === "off" ? "is-off" : null},
      h("button", {type: "button", class: "about-row", "aria-expanded": String(shown), onclick: () => { shown ? open.delete(row.id) : open.add(row.id); draw(quiet); }},
        h("b", null, row.name), row.price && h("span", {class: "cost"}, row.price), h("span", {class: "when"}, row.when)),
      change([row], row.name), payFrom([row], row.name, savePools)?.node, quiet.includes(row.id) && h("span", {class: "hush"}, "Quiet until your turn"),
      shown && renderReadableRules(document, text));
  }

  function fold(title) {
    if (!folded.delete(title)) folded.add(title);
    localStorage.setItem(FOLDED, JSON.stringify([...folded]));
    draw(quiet);
  }

  function draw(now = []) {
    quiet = now;
    const state = JSON.stringify([plan.choices.map(row => [row.setting, row.paid_by?.pool]), plan.by_itself.map(row => row.paid_by.pool), quiet, query, [...open], [...folded]]);
    if (drawn === (drawn = state)) return;
    const at = node.contains(document.activeElement) ? [...node.querySelectorAll("button")].indexOf(document.activeElement) : -1;
    node.replaceChildren(
      ...query ? [] : [h("div", {class: "head"}, h("h3", null, "All reactions"), change(plan.choices, "All reactions")),
        h("p", {class: "note"}, "Ask: you are asked every time. Auto: the table picks for you. Off: never. It counts at once, also in this fight.")],
      ...HALVES.flatMap(([takes, title]) => {
        const rows = found().filter(row => row.takes_reaction === takes), shown = Boolean(query) || !folded.has(title);
        return rows.length ? [h("section", {"aria-label": title},
          h("div", {class: "head"}, h("h3", null, h("button", {type: "button", "aria-expanded": String(shown), onclick: () => fold(title)}, takes && sign(true), title, h("small", null, `${rows.length}`))), change(rows, title)),
          shown && h("ul", null, rows.map(line)))] : [];
      }),
      ...savePools && !query && plan.by_itself.length ? [h("section", {"aria-label": "Happens by itself"}, h("div", {class: "head"}, h("h3", null, "Happens by itself")),
        h("ul", null, plan.by_itself.map(row => h("li", null, h("b", null, row.name), payFrom([row], row.name, savePools).node))))] : []);
    if (at >= 0) node.querySelectorAll("button")[at]?.focus({preventScroll: true});
  }
  draw();
  return {node, draw, find(text) { query = text; draw(quiet); return found().length; }};
}
