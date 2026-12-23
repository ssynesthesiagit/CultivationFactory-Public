import test from "node:test";
import assert from "node:assert/strict";
import {conditionText} from "../static/tabletop/live-state.js";

test("a row's own detail wins over the catalog (Numbing Darkness)", () => {
  const row = {condition_id: "condition:typed.some_area_effect", detail: "The area's own words."};
  assert.match(conditionText(row, {some_area_effect: {reading: "The catalog's words."}}), /^The area's own words\. Pill colour: red/);
});
