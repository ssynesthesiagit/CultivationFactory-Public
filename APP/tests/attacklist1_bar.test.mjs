// A press on the bar or on a sheet in another window that the table refuses says why, once. Runs the real pressButton() and
// the table's own channel handler.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const source = fs.readFileSync(new URL("../static/tabletop/tabletop.js", import.meta.url), "utf8");
function extract(start, end) {
  const from = source.indexOf(start);
  const to = source.indexOf(end, from + start.length);
  assert.ok(from >= 0 && to > from, "missing source boundary: " + start);
  return source.slice(from, to);
}

const REFUSED = "Lingfeng is under the table's control right now.";
const BLESS = {
  id: "act:action:typed.test.bless", label: "Bless", group: "actions", kind: "combat", economy: "ACTION",
  combat: {source_definition_id: "action:typed.test.bless"}, detail: {},
};

test("a refused press from the pop-out sheet adds exactly one error toast", async () => {
  const posted = [], toasts = [];
  let receive = null;
  const app = {channel: {postMessage: message => posted.push(message), addEventListener: (_type, fn) => { receive = fn; }}};
  const context = vm.createContext({app, handlePresetMessage: () => false, runButton: async () => ({ok: false, message: REFUSED}),
    toast: (message, error) => toasts.push({message, error})});
  vm.runInContext(extract("async function pressButton(", "async function runButton("), context);
  vm.runInContext(extract("app.channel?.addEventListener(\"message\", async event => {", "\n});") + "\n});", context);
  await receive({data: {type: "button", button: BLESS, actor_id: "actor:longtongling", button_id: BLESS.id}});
  assert.deepEqual(toasts, [{message: REFUSED, error: true}], "one error toast, not two");
  assert.deepEqual(JSON.parse(JSON.stringify(posted)), [{type: "result", actor_id: "actor:longtongling", button_id: BLESS.id, ok: false, message: REFUSED}],
    "the sheet still hears the refusal");
});


test("a cancelled or already reported action is not reported again, even in a combo", async () => {
  const toasts = [];
  let report = false;
  const app = {busy: false, menu: {actor_id: "actor", actions: [{source_definition_id: BLESS.combat.source_definition_id}]}};
  const context = vm.createContext({
    app, synchronizePresets: async () => {}, actorById: () => null,
    preferredTargets: () => [], sheetFor: async () => ({buttons: [BLESS]}),
    useGroup: async () => { if (report) toasts.push({message: "Specific failure", error: true}); return false; },
    toast: (message, error) => toasts.push({message, error}),
  });
  vm.runInContext(extract("async function pressButton(", "async function localRoll("), context);
  const press = vm.runInContext("pressButton", context);
  await press(BLESS, "actor");
  assert.deepEqual(toasts, [], "closing the chooser is silent");
  report = true;
  await press(BLESS, "actor");
  assert.deepEqual(toasts, [{message: "Specific failure", error: true}], "a specific error is not followed by a generic one");
  toasts.length = 0;
  await press({kind: "combo", label: "Combo", steps: [{button: BLESS.id}]}, "actor");
  assert.deepEqual(toasts, [{message: "Specific failure", error: true}], "a combo does not repeat an already reported error");
});
