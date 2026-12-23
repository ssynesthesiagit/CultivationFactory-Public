import test from "node:test";
import assert from "node:assert/strict";
import {shownCondition} from "../static/tabletop/live-state.js";

test("hidden housekeeping conditions do not appear in token or condition lists", () => {
  assert.equal(shownCondition({condition_id: "condition:typed.concentration_deadline", hidden: true}), false);
  assert.equal(shownCondition({condition_id: "condition:core.blinded", hidden: false}), true);
});
