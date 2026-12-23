// The Abilities tab: everything the character has, each listed once, with its rules and how the table handles it.
import {idName} from "./entries.js?v=tablelook1";
import {actionCardModel, cleanRules, renderReadableRules, renderTipCard, ruleSummary} from "./rules.js?v=tablelook1";
import {layoutText} from "./presentation.js?v=mmx104r2";

const STATUS = {
  action: ["Button", "A button runs it through the rules engine."],
  partial: ["Partly automated", "The button runs the roll, damage and movement; some extra lines are not automated yet."],
  auto: ["Automatic", "Always on, or happens by itself; the engine applies it."],
  gm: ["Not automated yet", "The fight skips it for now."],
  build: ["Chosen when built", "Already part of the character; nothing to run in a fight."],
  outside: ["Outside fights", "Rituals and other uses away from the table’s fights."],
  definition: ["Rules definition", "A term other abilities use; nothing of its own to run."],
  table: ["Not on the table yet", "It needs climbing, elevation, falling or mounts the table does not have yet."],
  info: ["Reference", "Not a combat rule."],
};
const words = text => String(text || "").trim().toLowerCase();

/** The first line of an ability's rules, without the name it repeats. */
export function abilityLine(item) {
  const text = ruleSummary(item.text) || cleanRules(item.summary) || item.changes || "";
  return text.startsWith(item.name) ? text.slice(item.name.length).replace(/^[^:]{0,40}:\s*/, "") : text;
}

/** An ability's rules, drawn as on every other card. */
export const abilityCard = (doc, item) => renderTipCard(doc, actionCardModel({label: item.name, hover: item.hover}, {rules: layoutText(item.hover) || item.text || item.summary}));

export function initAbilities({h, $, press, sheet, view, ...page}) {
  const root = $("panel-abilities"), open = new Set();
  let groups = [], uses = [];
  const input = h("input", {type: "search", class: "input", "aria-label": "Search abilities", placeholder: "Search names and rules", oninput: () => { clearTimeout(input.timer); input.timer = setTimeout(filter, 120); }});
  const section = h("select", {"aria-label": "Section", onchange: filter});
  const status = h("select", {"aria-label": "How the table handles it", onchange: filter}, h("option", {value: ""}, "However it is handled"), Object.entries(STATUS).map(([key, [label]]) => h("option", {value: key}, label)));
  const count = h("p", {class: "muted", role: "status"}), list = h("div");
  root.replaceChildren(h("div", {class: "tools-row"}, input, section, status), count, list);

  // The library's own groups, then what the character has that the library does not name.
  function read() {
    const {library, choices, features = {}} = sheet();
    groups = library.groups.flatMap(g => g.aspects
      ? g.aspects.map(a => ({title: a.id ? `${a.name} Aspect` : a.name, about: a.text, items: a.entries.map(item => ({...item}))}))
      : [{title: g.title, items: g.entries.map(item => ({...item}))}]);
    const byName = new Map(groups.flatMap(g => g.items).map(item => [words(item.name), item])), byId = new Map(groups.flatMap(g => g.items).map(item => [item.id, item]));
    const others = [];
    const find = id => {
      const known = byId.get(String(id).split("#")[0]) || byName.get(words(idName(id)));
      if (known) return known;
      const item = {id, name: idName(id), status: "info"};
      others.push(item); byName.set(words(item.name), item);
      return item;
    };
    const drop = /\.(mark_caps|opportunity_attack)$/; // a counter of the engine, and a button of its own
    for (const [key, mark] of [["automated_passives", "auto"], ["automated_reactions", "auto"], ["gm_passives", "gm"], ["gm_reactions", "gm"],
      ["build_features", "build"], ["outside_fights", "outside"], ["definitions", "definition"], ["table_limits", "table"]]) {
      for (const id of (features[key] || []).filter(id => !drop.test(id))) {
        const item = find(id);
        if (item.status === "gm" || item.status === "info") item.status = mark;
      }
    }
    for (const row of features.modifiers || []) {
      const item = byId.get(row.id) || find(row.name);
      item.status = row.status === "applied" ? "auto" : "gm";
      item.changes = row.status !== "applied" ? row.not_automated_targets?.length ? `Changes ${row.not_automated_targets.join(", ")} (not automated yet).` : row.status === "no matching ability" ? "You do not have the ability it changes." : "Nothing it adds is automated yet."
        : row.applied?.length ? `Always part of ${row.applied.join(", ")}.` : `A choice under ${(row.targets || []).join(", ")}.`;
    }
    // A lasting choice reads in the ability's own name line.
    for (const row of choices.made) if (byId.has(row.id)) byId.get(row.id).picked = row.picked;
    for (const row of choices.open) if (byId.has(row.id)) byId.get(row.id).picked = "not chosen yet";
    if (others.length) groups.push({title: "Also on this character", items: others});
  }

  function draw() {
    read();
    uses = [];
    const chosen = section.value;
    section.replaceChildren(h("option", {value: ""}, "All abilities"), ...groups.map(g => h("option", {value: g.title}, `${g.title} (${g.items.length})`)));
    section.value = groups.some(g => g.title === chosen) ? chosen : "";
    list.replaceChildren(...groups.map(group => {
      group.node = h("section", null, h("h2", null, group.title),
        group.about && fold(h("details", {class: "ability"}, h("summary", null, h("b", null, "About this Aspect"))), () => renderReadableRules(document, group.about)),
        group.items.map(item => item.node = row(item)));
      return group.node;
    }));
    filter();
  }

  // Rules are drawn when a row is first opened.
  function fold(node, content, key) {
    node.addEventListener("toggle", () => {
      if (key) open[node.open ? "add" : "delete"](key);
      if (node.open && node.children.length === 1) { node.append(h("div", {class: "ability-rules"}, content())); mark(); }
    });
    if (open.has(key)) node.open = true;
    return node;
  }

  function row(item) {
    const [label, about] = STATUS[item.status] || STATUS.info;
    item.find = words([item.name, item.picked, item.kind, item.economy, cleanRules(item.summary), cleanRules(item.text)].join(" "));
    return fold(h("details", {class: "ability"}, h("summary", null, h("b", null, item.name, item.picked && `: ${item.picked}`),
      h("span", {class: "muted"}, [item.kind, item.economy, item.cl && `CL ${item.cl}`].filter(Boolean).join(", ")),
      h("span", {class: `status is-${item.status}`, title: about}, label),
      h("span", {class: "ability-line"}, abilityLine(item)))),
    () => [useButtons(item), [item.automation, item.changes].filter(Boolean).map(text => h("p", {class: "muted"}, text)),
      (item.text || item.hover) && abilityCard(document, item)], item.id);
  }

  // The same buttons as the Fight tab, greyed by the same rule.
  function useButtons(item) {
    const rows = [...new Set([item.button_id, ...(item.button_ids || [])])].map(id => view().byId.get(id)).filter(Boolean);
    const own = rows.map(row => ({row, node: h("button", {type: "button", class: "btn way", tip: () => ({row, sheet: sheet(), refusal: view().refusal(row)}), onclick: event => press(row, event.currentTarget)}, rows.length > 1 ? row.label : `Use ${row.label}`)}));
    uses.push(...own);
    own.forEach(paintUse);
    return own.length > 0 && h("div", {class: "ways"}, own.map(use => use.node));
  }

  function paintUse({row, node}) {
    const refusal = view().refusal(row);
    node.classList.toggle("is-refused", Boolean(refusal));
    if (refusal) node.setAttribute("aria-description", `Not available: ${refusal}`); else node.removeAttribute("aria-description");
  }

  function filter() {
    const query = words(input.value);
    let shown = 0;
    for (const group of groups) {
      let here = 0;
      for (const item of group.items) {
        item.node.hidden = Boolean(query && !item.find.includes(query) || status.value && item.status !== status.value);
        here += !item.node.hidden;
      }
      const about = query && words(group.about).includes(query);
      group.node.hidden = section.value ? section.value !== group.title : !here && !about;
      if (!group.node.hidden) shown += here;
    }
    count.textContent = shown ? `${shown} ${shown === 1 ? "ability" : "abilities"}` : "Nothing matches that search.";
    mark();
  }

  // Show the searched words where they stand, without touching the text.
  function mark() {
    const query = words(input.value), ranges = [];
    if (query) {
      const walk = document.createTreeWalker(list, NodeFilter.SHOW_TEXT);
      while (walk.nextNode()) {
        const node = walk.currentNode, text = node.data.toLowerCase();
        for (let at = text.indexOf(query); at >= 0; at = text.indexOf(query, at + query.length)) {
          const range = new Range();
          range.setStart(node, at); range.setEnd(node, at + query.length);
          ranges.push(range);
        }
      }
    }
    CSS.highlights?.set("found", new Highlight(...ranges));
  }

  page.onLive(() => uses.forEach(paintUse));
  let drawn = null;
  return () => { if (drawn !== view()) { drawn = view(); draw(); } }; // opening the tab again keeps what was open
}
