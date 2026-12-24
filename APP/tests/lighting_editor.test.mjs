import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {editorLightPreview} from "../static/tabletop/mapeditor-light.js";

const editor = readFileSync(new URL("../static/tabletop/mapeditor.js", import.meta.url), "utf8");
test("editor lighting preview reflects authored time, painted cells and lit sources", () => {
  const result = editorLightPreview({width_squares: 4, height_squares: 1,
    ambient: {time_of_day: "night"}, ambient_regions: [{level: "bright", cells: [[3, 0]]}],
    lights: [{x: 0, y: 0, bright_ft: 5, dim_ft: 10, color: "#ffaa00", lit: true},
      {x: 3, y: 0, bright_ft: 10, dim_ft: 20, lit: false}]});
  assert.deepEqual([...Uint8Array.from(atob(result.cells), c => c.charCodeAt(0))], [0b10011010]);
  assert.deepEqual(result.sources, [{x: 0, y: 0, bright_ft: 5, dim_ft: 10, color: "#ffaa00"}]);
  assert.match(editor, /board\.setLight\(doc\.display\?\.run_ambient \? editorLightPreview\(doc\) : null, null, \{preview: true\}\)/);
});
