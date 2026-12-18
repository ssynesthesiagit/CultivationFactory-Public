import test from "node:test";
import assert from "node:assert/strict";
import { liveStats } from "./live-stats.mjs?v=r24";

test("connected sheet uses current combat AC from the table", () => {
  assert.deepEqual(liveStats({ armor_class: 15 }, { armor_class: 13 }), { armorClass: 15, speedFt: null });
});

test("unconnected sheet keeps its character summary AC", () => {
  assert.deepEqual(liveStats(null, { armor_class: 13 }), { armorClass: 13, speedFt: null });
});

test("connected sheet uses current combat Speed from the table", () => {
  assert.deepEqual(liveStats({ speed_ft: 5 }, { speed_ft: 30 }), { armorClass: null, speedFt: 5 });
});
