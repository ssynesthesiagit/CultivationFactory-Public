// The character sheet's one reading of the server's buttons (static/tabletop/entries.js): which rows are one ability,
// which row a press sends, and why it cannot be used now. The reasons are always the server's own words when it has any.
import test from "node:test";
import assert from "node:assert/strict";
import {buildEntries, facts, readWay, refuser, UNSAID} from "../static/tabletop/entries.js";

const PRONE = "You must be Prone to use this.";
const id = name => `act:action:typed.test.sheetavail2.${name}`;
const button = (name, label, more = {}) => ({id: id(name), label, kind: "combat", group: "actions", economy: "ACTION",
  combat: {source_definition_id: id(name).slice(4)}, detail: {}, ...more});
const attack = (name, label, more = {}) => button(name, label, {group: "attacks", detail: {to_hit: "+5", damage: "1d6 + 3", range: "5 ft", attacks: 1}, ...more});
const actor = (more = {}) => ({match_id: "match:test", legal_button_ids: [], unavailable_reasons: {}, weapon_copies: [],
  turn: {is_current: true, manual: true, action: true, bonus_action: true, reaction: true}, ...more});
const names = entries => entries.map(entry => entry.name);
const labels = ways => ways.map(way => way.label);

test("a row says why it cannot be used: the server's reason first, whatever kind of row it is", () => {
  const spin = button("capoeira_spin", "Capoeira Spin", {economy: "BONUS_ACTION"}), technique = button("technique", "A technique", {kind: "technique"});
  const dash = button("dash", "Dash"), roll = {id: "roll:athletics", kind: "roll", label: "Athletics"};
  const refuse = refuser(actor({legal_button_ids: [dash.id], unavailable_reasons: {[spin.id]: PRONE, [technique.id]: PRONE}}), new Map());
  assert.deepEqual([spin, technique, dash, roll].map(refuse), [PRONE, PRONE, "", ""]);
  assert.equal(refuse.known(spin), PRONE, "known before the press, so it is not sent");
  const spent = refuser(actor({turn: {is_current: true, manual: true, action: false, bonus_action: true, reaction: true}}), new Map());
  assert.equal(spent(dash), "Action already used this turn.");
  assert.equal(spent(spin), UNSAID);
  assert.equal(spent.known(spin), "", "the table is asked, and answers why");
});

test("without a fight, or on another turn, every row says so and a skill still rolls", () => {
  const dash = button("dash", "Dash"), roll = {id: "roll:athletics", kind: "roll", label: "Athletics"};
  const none = refuser(null, new Map()), other = refuser(actor({legal_button_ids: [dash.id], turn: {is_current: false, manual: true}}), new Map());
  assert.equal(none(dash), "No fight is open on the table for this character.");
  assert.equal(other(dash), "It is not this character’s turn.");
  assert.equal(none(roll) + other(roll), "");
});

test("one ability is listed once, with its choices as its ways", () => {
  const entries = buildEntries([attack("fan", "Fan attack"), attack("fan#thrown", "Fan thrown (30 ft)"),
    button("shove.prone", "Shove: Prone"), button("shove.push", "Shove: Push 5 ft"), button("dash", "Dash", {group: "basic"}),
    button("dodge", "Hidden Step"), {id: "turn:end", label: "End turn", kind: "system"}], new Set([id("dodge")]));
  assert.deepEqual(names(entries), ["Fan", "Shove", "Dash"]);
  assert.equal(entries[0].ways.length, 2);
  assert.deepEqual(labels(entries[1].ways), ["Prone", "Push 5 ft"]);
});

test("a choice belongs to its ability, and keeps it on the list when only the ability is hidden", () => {
  const rows = [button("cultivate", "Cultivate Blossom"), button("pick", "Cultivate Blossom: Thorned", {parent: id("cultivate").slice(4)})];
  const entries = buildEntries(rows, new Set([rows[0].id]));
  assert.deepEqual(names(entries), ["Cultivate Blossom"]);
  assert.deepEqual(labels(entries[0].options), ["Thorned"]);
  assert.deepEqual(buildEntries(rows, new Set(rows.map(row => row.id))), [], "hiding both hides the ability");
  assert.deepEqual(names(buildEntries([rows[1]])), ["Cultivate Blossom: Thorned"], "without its ability it stands by itself");
});

test("a press uses the copy of a weapon that is still carried", () => {
  const first = attack("fan", "Fan attack", {copies: 2}), second = attack("fan.copy2", "Fan attack", {copies: 2, copy_of: first.id});
  const [entry] = buildEntries([first, second]);
  assert.equal(entry.ways.length, 1);
  const refuse = refuser(actor({legal_button_ids: [second.id], weapon_copies: [second.combat.source_definition_id]}), new Map());
  const now = readWay(entry.ways[0], refuse);
  assert.equal(now.row.id, second.id);
  assert.equal(now.refusal, "");
});

test("facts keep one order, and name the action type only where the section does not", () => {
  const strike = attack("palm", "Palm attack", {detail: {to_hit: "-1", damage: "1d4", range: "5 ft", attacks: 2, cost: "1 Qi"}});
  assert.deepEqual(facts(strike, "attacks").map(([, words]) => words), ["−1 to hit", "1d4", "5 ft", "2 attacks", "1 Qi"]);
  assert.deepEqual(facts(button("guard", "Guard", {economy: "REACTION"}), "attacks"), [["type", "Reaction"]]);
});
