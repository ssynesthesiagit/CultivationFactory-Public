import test from "node:test";
import assert from "node:assert/strict";
import {describe, matchesQuery} from "../static/tabletop/fighter-picker.js";

const summary = "Spirit Awakening (Soulstring Dancer) + Body Refining (Göruden)";
const row = {project_id: "sol197", name: "Two Paths", path: "Spirit Awakening", subpath: "Soulstring Dancer",
  path_summary: summary, current_cl: 10, cultivation_level: 10, workflow: {}};

test("fighter picker displays and searches second Subpath; single Path is unchanged", () => {
  assert.equal(describe(row), `CL 10 · ${summary}`);
  assert.ok(matchesQuery(row, "goruden"));
  assert.equal(describe({...row, path_summary: null}), "CL 10 · Spirit Awakening · Soulstring Dancer");
});
