// Focused tests for the character name choice and the Armor Class text.
// Run: node --test APP/tests/gm_sheet_view_model.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import {createRequire} from "node:module";
import path from "node:path";
import {fileURLToPath} from "node:url";

const require = createRequire(import.meta.url);
const here = path.dirname(fileURLToPath(import.meta.url));
const vm = require(path.join(here, "..", "static", "sheet_view_model.js"));

test("final-name precedence falls back to the resolved workflow name", () => {
  const resolved = vm.resolveOwnerFinalName({
    characterListName: "",
    resolvedWorkflowName: "Wayfinder",
    libraryName: "AI-proposed character",
  });
  assert.equal(resolved, "Wayfinder");
});

test("every-placeholder inputs resolve to empty instead of an invented name", () => {
  const resolved = vm.resolveOwnerFinalName({
    characterListName: undefined,
    resolvedWorkflowName: null,
    libraryName: "AI-proposed character",
  });
  assert.equal(resolved, "");
});

test("SOL191 current AC includes named temporary effects without assuming cover is standing AC", () => {
  const record = {value: 14, combat_terms: [{source: "unarmored calculation", value: 12}, {source: "shield", value: 2}]};
  const text = vm.armorBreakdown(record,
    {armor_class: 21, armor_base: 14, armor_modifiers: [{source: "Shield spell", value: 5}]});
  assert.match(text, /12 unarmored calculation \+ 2 shield = 14/);
  assert.match(text, /Current AC in this fight: 21/);
  assert.match(text, /Shield spell: \+5 AC/);
  assert.match(text, /Other active defenses: \+2/);
  assert.match(text, /Cover.*when that attack resolves/);
  assert.doesNotMatch(text, /undefined|NaN/);
});
