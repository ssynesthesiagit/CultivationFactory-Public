// The SHIPPED condition resolver, lifted out of static/tabletop/tabletop.js and run.
import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";

const table = readFileSync(new URL("../static/tabletop/tabletop.js", import.meta.url), "utf8");

function section(source, start, end) {
  const from = source.indexOf(start);
  const to = source.indexOf(end, from + start.length);
  assert.ok(from >= 0 && to > from, `Missing tabletop.js source boundary: ${start}`);
  return source.slice(from, to);
}

// The real resolver, verbatim, with an empty catalog. conditionText is the one function every
// surface (map hover, actor message, sheet pill) sends a condition row through, so this is the shipped path.
const context = {conditionInfo: {rows: {}}};
runInNewContext(section(table, "const TONE_MEANING", "// The combat log"), context);
const conditionText = row => runInNewContext("conditionText(row)", Object.assign(context, {row}));

test("a row's own detail still wins over the catalog (Numbing Darkness)", () => {
  assert.equal(runInNewContext("conditionTextBody(row)", Object.assign(context, {
    row: {condition_id: "condition:typed.some_area_effect", detail: "The area's own words."}})),
    "The area's own words.");
  assert.match(conditionText({condition_id: "condition:typed.some_area_effect", detail: "The area's own words."}),
    /The area's own words.*Pill colour: red/);
});
