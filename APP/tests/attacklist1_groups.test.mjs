// The rows the server compiled for a character read as one card per ability: identical weapons merged, a version picked
// before the choice, one switch per improvement, and every button still the server's own row. The rows of the first tests are
// the compiled buttons of a fighter with four javelins, two swords, Brutal Strike and Heaven-Shaking Batter.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import {attackTally, groupAttackRows} from "../static/tabletop/attack-groups.js";
import {buildEntries, copiesOf, readWay, refuser, versionsOf} from "../static/tabletop/entries.js";

const rows = JSON.parse(fs.readFileSync(new URL("./fixtures/attacklist1_longtongling_typed_rows.json", import.meta.url), "utf8"));
const entries = buildEntries(rows), javelin = entries[1];
const ways = (entry, version) => entry.ways.filter(way => way.version === version).map(way => way.label);
const row = (source, label, more = {}) => ({id: "act:" + source, label, group: "actions", kind: "combat", economy: "ACTION",
  combat: {source_definition_id: source}, detail: {}, ...more});

test("forty-one rows become four cards, and no row is lost", () => {
  assert.deepEqual(entries.map(entry => entry.name), ["Unarmed Strike", "Biao Qiang (Javelin)", "Jian (Straight Sword)", "Xi Jian (Rapier)"]);
  const held = entries.flatMap(entry => [...entry.ways, ...entry.options].flatMap(way => way.rows));
  assert.deepEqual(new Set(held), new Set(rows));
  assert.equal(held.length, rows.length);
});

test("a weapon lists its choices once, for the version picked", () => {
  assert.deepEqual(versionsOf(javelin), ["", "Brutal Strike"]);
  assert.deepEqual(ways(javelin, ""), ["Melee", "Thrown", "Batter", "Batter (thrown)"]);
  assert.deepEqual(ways(javelin, "Brutal Strike"), ["Batter", "Batter (thrown)"]);
  assert.deepEqual(javelin.options.map(way => way.label), ["Heaven-Shaking Batter"]);
});

test("a spent copy hands over to the next one still carried", () => {
  const melee = javelin.ways[0], source = n => melee.rows[n].combat.source_definition_id;
  const actor = {turn: {is_current: true, manual: true, action: true}, legal_button_ids: melee.rows.map(r => r.id), weapon_copies: [source(2), source(3)]};
  const refuse = refuser(actor, new Map(rows.map(r => [r.id, r])));
  assert.deepEqual(copiesOf(javelin, refuse), [2, 4]);
  assert.equal(readWay({rows: melee.rows.map(r => ({...r, copies: 4}))}, refuse).row.id, melee.rows[2].id);
});

test("an ability with several choices is one card, with one switch for all of them", () => {
  const wards = ["Acid", "Cold"].flatMap((name, i) => {
    const plain = row(`x.WARD#opt${i}`, `Ward: ${name}`, {option_label: name, variant: {base_key: `x.WARD#opt${i}`, base_label: `Ward: ${name}`, choices: []}});
    const own = {variant_of: plain.id};
    return [plain, row(`x.WARD#opt${i}+a0a7a70a9d`, `Ward: ${name} + Reach`, {...own, variant: {...plain.variant, choices: [{axis: "modifier:reach", label: "Reach"}]}, modifier: {name: "Reach"}}),
      row(`x.WARD#opt${i}.toggle.52721577`, `Augment Ward: ${name}: Persistent`, {...own, economy: "NONE", parent: `x.WARD#opt${i}`, augment: true, modifier: {name: "Persistent"}})];
  });
  const [ward, ...rest] = buildEntries(wards);
  assert.deepEqual([ward.name, rest.length], ["Ward", 0]);
  assert.deepEqual([versionsOf(ward), ways(ward, ""), ways(ward, "Reach")], [["", "Reach"], ["Acid", "Cold"], ["Acid", "Cold"]]);
  assert.deepEqual(ward.options.map(way => [way.label, way.rows.length]), [["Persistent", 2]]);
});

test("with one choice only, its versions are the buttons", () => {
  const plain = row("x.HEAL", "Heal", {variant: {base_key: "x.HEAL", base_label: "Heal", choices: []}});
  const [heal] = buildEntries([plain, row("x.HEAL+a0a7a70a9d", "Heal + Reach", {variant_of: plain.id, variant: {...plain.variant, choices: [{axis: "modifier:reach", label: "Reach"}]}})]);
  assert.deepEqual([versionsOf(heal), heal.ways.map(way => way.label)], [[], ["Standard", "Reach"]]);
});

test("a form's numbers replace the usual ones; the use without an Action is a card of its own", () => {
  const strike = (source, more) => row(source, "Wind Lash: Lift" + (more.economy ? " (free)" : ""), {group: "attacks", option_label: "Lift", ...more});
  const cards = buildEntries([strike("x.LASH#opt3", {detail: {range: "60 ft"}}), strike("x.LASH+sky_sovereign_incarnation#opt3", {detail: {range: "300 ft"}}),
    strike("x.LASH#opt3+free1", {economy: "NONE"})]);
  assert.deepEqual(cards.map(card => [card.section, card.ways.length]), [["attacks", 1], ["free", 1]]);
  const form = cards[0].ways[0].rows[1];
  assert.equal(readWay(cards[0].ways[0], r => r === form ? "" : "Not in this form.").row, form);
});

test("two attacks in the Attack action ask, and the count is said only when it is known", () => {
  const claw = suffix => row("x.weapon.claw" + suffix, "Claw attack", {group: "attacks", detail: {attacks: 2}});
  const [full, begin, rest] = ["", ".attack_action_begin", ".attack_action_rest"].map(claw), [entry] = buildEntries([full, begin, rest]);
  const fresh = readWay(entry.ways[0], () => "");
  assert.deepEqual([fresh.ask.attacks, fresh.ask.allRow, fresh.ask.eachRow], [2, full, begin]);
  const started = r => r !== rest, spent = readWay(entry.ways[0], r => started(r) ? "spent" : "");
  assert.deepEqual([spent.ask, spent.row], [null, rest]);
  const [group] = groupAttackRows([full, begin, rest]), usable = r => !started(r);
  assert.deepEqual([attackTally(group).left, attackTally(group, {usable, spent: 1}).left, attackTally(group, {usable}).known], [2, 1, false]);
});
