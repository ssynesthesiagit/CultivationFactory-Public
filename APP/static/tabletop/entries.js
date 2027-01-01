// One reading of the buttons the server compiled for a character: which rows are one ability, where the ability
// belongs, what it costs and does, and why it cannot be used now. DESIGN.md ("Showing a character in a fight") holds
// the rules in words. No drawing here, and no button id is ever rebuilt: a way always holds the server's own rows.
import {attackSource, chipAsk, chipChoice, chipLabel, groupAttackRows, readAttack} from "./attack-groups.js?v=variants1";

export const ECONOMY_LABELS = {ACTION: "Action", BONUS_ACTION: "Bonus Action", REACTION: "Reaction", NONE: "No action", FREE: "Free", MOVE: "Move"};
export const SECTIONS = [["attacks", "Attacks"], ["actions", "Actions"], ["bonus", "Bonus Actions"], ["reactions", "Reactions"],
  ["free", "No action"], ["combos", "Combos"]];
const SECTION_OF = {ACTION: "actions", BONUS_ACTION: "bonus", REACTION: "reactions"};
const SPENDS = {ACTION: "action", BONUS_ACTION: "bonus_action", REACTION: "reaction"};
export const UNSAID = "The table is not offering this now. Press it to see why.";
export const ASKED = "Used when its moment comes.";

export const sectionOf = row => row.kind === "combo" ? "combos" : row.id === "act:system:combat.ready" ? "reactions"  // one spends an Action to have it
  : row.group === "attacks" && row.economy === "ACTION" ? "attacks" : SECTION_OF[row.economy] || "free";
const isCombat = row => row.kind !== "roll" && row.id !== "turn:end";
const capital = text => text.charAt(0).toUpperCase() + text.slice(1);
const head = label => label.slice(0, Math.max(0, label.indexOf(": ")));

/** "tianxia.path.body_refining.feature.stamina_guard" -> "Stamina Guard", for the few ids the library does not name. */
export function idName(id) {
  const last = String(id).split(/[#@]/)[0].split(".").pop();
  if (last.includes(" ")) return last;
  return last.replace(/_s(?=_|$)/g, "’s").split("_").map((word, i) =>
    i && /^(of|the|and|a|an|in|on|to|for|at|by|with|from|or)$/.test(word) ? word : word[0].toUpperCase() + word.slice(1)).join(" ");
}

/**
 * [{key, name, section, ways, tools, options}] in the server's order.
 * ways: the choices of one ability, each {label, choice, version, rows}. tools: draw, stow and pick up of a weapon.
 * options: what changes its next use.
 */
export function buildEntries(buttons, hidden = new Set()) {
  const combat = buttons.filter(isCombat);
  const byId = new Map(combat.map(b => [b.id, b]));
  const needed = new Set(combat.filter(b => b.parent && !hidden.has(b.id)).map(b => b.parent)); // a visible choice keeps its ability
  const rows = combat.filter(b => !hidden.has(b.copy_of || b.id) || needed.has(attackSource(b)));
  const entries = new Map(), attacks = new Map(); // attacks: a weapon's or strike's own id -> the entry it is part of
  const isAttack = b => b.group === "attacks" && !b.parent && !b.attack_modifier;
  const isFree = b => readAttack(attackSource(b)).free;
  const usual = groupAttackRows(rows.filter(b => isAttack(b) && !isFree(b)));
  const strikes = [...usual, ...groupAttackRows(rows.filter(b => isAttack(b) && isFree(b)))].map(group => {
    const label = group.baseRow.label.replace(/\s*×\d+$/, "");
    const [, name = label.endsWith(" Attack") ? label : group.name, kind, note] = /^(.+?) (attack|thrown)(?: \((.+)\))?$/.exec(label) || [];
    return {group, name, note: note || (kind === "thrown" ? "thrown" : "")};
  });
  // "Shove: Prone" and "Shove: Push 5 ft" are one ability with two choices; so are a strike and its longer reach.
  const nameOf = b => b.variant?.base_label || byId.get(b.variant_of)?.label || b.label;
  const heads = new Map();
  for (const name of new Set([...strikes.map(s => s.name), ...rows.filter(b => !isAttack(b) && !b.parent).map(nameOf)])) {
    heads.set(head(name), (heads.get(head(name)) || 0) + 1);
  }
  const entryOf = (key, name, section) => {
    if (!entries.has(key)) entries.set(key, {key, name, section, ways: [], tools: [], options: []});
    return entries.get(key);
  };
  for (const {group, name, note} of strikes) {
    const family = heads.get(head(name)) > 1 && head(name), section = sectionOf(group.rows.find(row => row.economy === "ACTION") || group.rows[0]);
    const entry = entryOf(`${section}:${family || name}`, family || name, section), own = capital(family ? name.slice(family.length + 2) : note);
    entry.group ||= group;
    if (!attacks.has(group.key)) attacks.set(group.key, entry);
    for (const chip of group.chips) {
      const base = chip.mode.addOn ? group.chips.find(c => !c.mode.addOn && ["batter", "thrown", "variant"].every(k => c.mode[k] === chip.mode[k])) : chip;
      const label = base ? chipLabel(group, base) : "Attack";
      addWay(entry.ways, !own ? label : label === "Attack" ? own : `${own}: ${label}`, chip.mode.addOn ? versionOf(chip.rows[0]) : "", chip.rows);
    }
  }
  const later = [];
  for (const b of rows) {
    if (isAttack(b)) continue;
    if (b.parent || b.attack_modifier) { later.push(b); continue; }
    const source = attackSource(b);
    const grip = b.variant?.choices?.[0]?.axis === "grip", pickup = source.endsWith(".pickup");
    const weapon = attacks.get(readAttack(grip ? b.variant.base_key : source.replace(/\.pickup$/, "")).family);
    if ((grip || pickup) && weapon) { addWay(weapon.tools, grip ? b.variant.choices[0].label : "Pick up", "", [b]); continue; }
    const name = nameOf(b), family = heads.get(head(name)) > 1 ? head(name) : heads.has(name) ? name : "";
    const {economy} = byId.get(b.variant_of) || b;
    const key = b.detail?.grade && economy !== "REACTION" ? "call" : economy;
    const entry = entryOf(`${key}:${family || name}`, family || name, sectionOf(b));
    if (key === "call" && economy === "ACTION") entry.section = "actions";
    addWay(entry.ways, family && family !== name ? name.slice(family.length + 2) : "", versionOf(b), [b]);
  }
  const all = [...entries.values()];
  for (const b of later) {
    const owner = attacks.get(readAttack(b.parent || attackSource(byId.get(b.variant_of))).family) || all.find(e => e.ways.some(w => w.rows.some(row => attackSource(row) === b.parent)));
    // The switch of one improvement is the same switch on every choice of the ability.
    if (owner) addWay(owner.options, b.modifier?.name || (b.label.startsWith(`${owner.name}: `) ? b.label.slice(owner.name.length + 2) : b.label), "", [b]);
    else addWay(entryOf(b.id, b.label, sectionOf(b)).ways, "", "", [b]);
  }
  for (const {ways} of entries.values()) {
    const choices = new Set(ways.map(way => way.choice)).size;
    for (const way of ways) way.label = choices > 1 ? way.choice || "Standard" : way.version || way.choice || "Standard";
  }
  return [...entries.values()];
}

/** What a row adds to the plain ability: an improvement, or another way to pay. */
const versionOf = b => b.variant?.choices?.map(part => part.label).join(" + ") || b.variant_of && b.modifier?.name || "";

function addWay(ways, choice, version, rows) {
  const same = ways.find(way => way.choice === choice && way.version === version);
  if (same) same.rows.push(...rows); else ways.push({choice, version, label: choice, rows});
}

/** The versions to pick from before the choice, or none: with one choice only, its versions are the buttons themselves. */
export function versionsOf(entry) {
  const versions = [...new Set(entry.ways.map(way => way.version))];
  return versions.length > 1 && new Set(entry.ways.map(way => way.choice)).size > 1 ? versions : [];
}

/** The one rule for "can this be used now?": returns row => "" when it can, else the reason in words. */
export function refuser(actor, byId) {
  const turn = actor?.turn, legal = new Set(actor?.legal_button_ids), reasons = actor?.unavailable_reasons || {};
  const waiting = !actor ? "No fight is open on the table for this character."
    : !turn.is_current ? "It is not this character’s turn." : !turn.manual ? "The table plays this character." : "";
  // `known`: the table already said no and why, so the press need not be sent. Any other press goes to the table.
  const refuse = row => {
    if (row.kind === "roll") return "";
    if (waiting) return waiting;
    if (row.kind === "combo") {
      const first = row.steps.map(step => byId.get(step.button)).find(b => b?.kind === "combat");
      return first ? refuse(first) : "";
    }
    if (legal.has(row.id)) return "";
    if (row.economy === "REACTION") return turn.reaction ? ASKED : "Reaction already used."; // never begun by a press
    if (reasons[row.id]) return reasons[row.id];
    return SPENDS[row.economy] && !turn[SPENDS[row.economy]] ? `${ECONOMY_LABELS[row.economy]} already used this turn.` : UNSAID;
  };
  refuse.waiting = waiting;
  refuse.known = row => row.economy === "REACTION" ? refuse(row) : reasons[row.id] || "";
  refuse.carried = actor ? new Set(actor.weapon_copies) : null;
  return refuse;
}

/** The row a press on this way sends now, and why not when it cannot. Of several identical weapons the first usable
 * one still carried is used. `ask` is set when the Attack action holds several attacks and each could be chosen. */
export function readWay(way, refuse) {
  const held = refuse.carried && way.rows.length > 1 ? way.rows.filter(row => !row.copies || refuse.carried.has(copySource(row))) : way.rows;
  const rows = held.length ? held : way.rows;
  const why = new Map(rows.map(row => [row, refuse(row)]));
  const choice = chipChoice({rows}, row => !why.get(row));
  return {row: choice.row, ask: chipAsk(choice), refusal: choice.available ? "" : [...why.values()].find(text => text !== UNSAID) || UNSAID};
}

function copySource(row) {
  const {family, copy} = readAttack(attackSource(row));
  return copy > 1 ? `${family}.copy${copy}` : family;
}

/** How many of a weapon's identical copies are still carried: [carried, all]. */
export function copiesOf(entry, refuse) {
  const rows = entry.group ? [...entry.group.copies.values()].map(list => list[0]) : [];
  return [refuse.carried ? rows.filter(row => refuse.carried.has(copySource(row))).length : rows.length, rows.length];
}

/** What a row does as [kind, words], always in this order. The action type is named only where the section does not. */
export function facts(row, section = "") {
  const d = row.detail || {};
  const usual = (SECTION_OF[row.economy] || "free") === section || (section === "attacks" && row.economy === "ACTION");
  return [["grade", d.grade], ["hit", d.to_hit && `${d.to_hit.replace("-", "−")} to hit`], ["save", d.save], ["damage", d.damage], ["range", d.range],
    ["area", d.area], ["attacks", d.attacks > 1 && `${d.attacks} attacks`], ["cost", d.cost],
    ["type", !usual && row.kind !== "combo" && ECONOMY_LABELS[row.economy]], ["when", row.modifier?.precondition]].filter(([, words]) => words);
}
