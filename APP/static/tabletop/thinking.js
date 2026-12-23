// What the computer's fighters thought: the other page of the Story panel. Every decision is one entry, newest on top, with
// what else it could have done and, one tap deeper, what counted for and against each choice.
import {h, signed} from "./dom.js?v=tablelook1";

const FIXED = 5000; // a rule that settles the choice outright scores this much or more: no number says that better than a word
const points = score => Math.abs(score) < FIXED ? String(score).replace("-", "−") : score > 0 ? "always first" : "ruled out";
const reasons = option => option.reasons.length
  ? h("ul", {class: "tt-reasons"}, option.reasons.map(({text, value}) => h("li", null, h("span", null, text), h("span", null, Math.abs(value) < FIXED ? signed(value) : ""))))
  : h("p", {class: "tt-reasons"}, "Nothing counted for or against it.");

/** One choice on a line: its name, whom it is aimed at, its score, and a bar against the best one. */
function choice(option, best) {
  return h("span", {class: "tt-option"}, h("span", null, option.name, option.targets.length > 0 && h("small", null, ` on ${option.targets.join(", ")}`)),
    h("b", null, points(option.score)), h("span", {class: "meter", style: {"--fill": best > 0 ? Math.max(0, option.score / best) : 0}}, h("i")));
}

/** One decision: what was chosen and why, and inside it the rest that was weighed. */
export function decisionNode(row, open = false) {
  if (!row.options) return h("li", {class: `tt-thought${row.failed ? " is-fallback" : ""}`}, h("p", null, row.text),
    row.instead && h("small", null, `The built-in AI would have chosen: ${row.instead}`),
    row.model && h("small", null, `${row.model}, ${row.seconds} s`));
  const [chosen, ...others] = row.options, best = chosen.score, more = row.weighed - row.options.length;
  return h("li", {class: "tt-thought"}, h("details", {open},
    h("summary", null, choice(chosen, best), h("span", {class: "tt-why"}, row.why)),
    row.goal && h("p", null, h("b", null, "Goal: "), row.goal),
    chosen.reasons.length > 0 && reasons(chosen),
    others.length > 0 && h("h4", null, "It also weighed"),
    others.map(option => h("details", null, h("summary", null, choice(option, best)), reasons(option))),
    more > 0 && h("small", null, `and ${more} more`)));
}

/** Put new decisions, oldest first, on top of the list, one group for each turn. The newest one stands open. */
export function addDecisions(list, rows, nameOf) {
  for (const row of rows) {
    let group = list.firstElementChild;
    const round = row.round ?? group?.turn.round;
    if (!group || group.turn.actor !== row.actor_id || group.turn.round !== round) {
      group = h("li", {class: "tt-thoughts"}, h("h3", null, h("span", null, row.actor_id ? nameOf(row.actor_id) : "The computer"),
        h("small", null, [round && `Round ${round}`, row.dao].filter(Boolean).join(", "))), h("ol"));
      group.turn = {actor: row.actor_id, round};
      list.prepend(group);
    }
    if (list.newest) list.newest.open = false;
    const node = decisionNode(row, true), details = list.newest = row.options && node.firstElementChild;
    // Opened or closed by hand: it stays the way you left it.
    details?.firstElementChild.addEventListener("click", () => { if (list.newest === details) list.newest = null; });
    group.lastElementChild.prepend(node);
  }
}

/** The page itself. `fighters()` are the ones this window may read, `read(query)` asks the server. */
export function createThinking({list, fighters, read, nameOf, state}) {
  let of = "", drawn = -1, since = 0, busy = false;
  const known = new Set();
  return async function update(again = false) {
    if (busy || !list.checkVisibility()) return;
    const {match_id: match, state_version: version} = state().presentation, ids = fighters(), key = JSON.stringify([match, ids]);
    if (key !== of) { of = key; since = 0; known.clear(); list.replaceChildren(); }
    else if (drawn === version && !again) return;
    busy = true;
    try {
      const rows = (await read(match, new URLSearchParams([["since", since], ...ids.map(id => ["actor", id])]))).decisions;
      if (key !== of) return;
      // A choice is shown once the table has shown what came of it; a model says its plan beforehand.
      const fresh = rows.filter(row => !known.has(row.id) && (!row.options || row.state_version < version)).reverse();
      for (const row of fresh) { known.add(row.id); since = row.state_version; }
      addDecisions(list, fresh, nameOf);
      drawn = version;
    } catch (error) { list.replaceChildren(h("li", {class: "tt-muted"}, error.message)); of = ""; }
    finally { busy = false; }
    if (state()?.presentation.state_version !== version) return update();
  };
}
