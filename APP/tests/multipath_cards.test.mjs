// SOL197: real card renderers, without a browser or network.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import {fileURLToPath} from "node:url";
import {documentStub, registry} from "./gm_sheet_dom_stub/domstub.js";
import {describe, matchesQuery} from "../static/tabletop/fighter-picker.js";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../static");
const sandbox = {
  console, document: documentStub, AbortController,
  setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
  fetch: async () => { throw new Error("network disabled"); },
  navigator: {userAgent: "sol197"}, location: {assign() {}, reload() {}},
  localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
  Option: class { constructor(text = "", value = "") { this.textContent = text; this.value = value; } },
  addEventListener() {}, removeEventListener() {}, confirm: () => false, alert() {},
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
for (const file of ["aspect_talent_logic.js", "sheet_view_model.js", "complete_request_save.js", "app.js"])
  vm.runInContext(fs.readFileSync(path.join(root, file), "utf8"), sandbox, {filename: file});
const descendants = node => [node, ...(node.children || []).flatMap(descendants)];
const summary = "Spirit Awakening (Soulstring Dancer) + Body Refining (Göruden)";
const row = {project_id: "sol197", name: "Two Paths", path: "Spirit Awakening", subpath: "Soulstring Dancer",
  path_summary: summary, current_cl: 10, cultivation_level: 10, workflow: {}};

test("actual library card includes both owned Subpaths, enrichment and single-path fallback", () => {
  sandbox.gmRenderCharacterLibraryRows([row]);
  const detail = descendants(registry.get("characterCardList")).find(n => n.className === "character-card-detail");
  assert.equal(detail.textContent, `${summary} · CL 10`);
  assert.equal(sandbox.gmCharacterCardDetail({...row, path_summary: null}, row), `${summary} · CL 10`);
  assert.equal(sandbox.gmCharacterCardDetail({...row, path_summary: null}, null), "Spirit Awakening · CL 10");
});

test("fighter picker displays and searches second Subpath; single Path is unchanged", () => {
  assert.equal(describe(row), `CL 10 · ${summary}`);
  assert.ok(matchesQuery(row, "goruden"));
  assert.equal(describe({...row, path_summary: null}), "CL 10 · Spirit Awakening · Soulstring Dancer");
});

test("Aspect explanation shows the printed opening and then every automatic ability", () => {
  const host = documentStub.createElement("div");
  const ability = name => ({name, player_card: {html: `${name} rules`}});
  sandbox.appendAspectBrowseCard(host, {choice_id: "fixture-aspect", name: "Fixture Aspect",
    player_card: {html: "printed opening"}, resolved_automatic_base_abilities: [ability("First"), ability("Second")]},
    false, new Set(), {});
  const panel = descendants(host).find(n => n.className === "aspect-browse-explanation-panel");
  assert.deepEqual(panel.children.map(n => n.innerHTML || n.textContent),
    ["printed opening", "First", "First rules", "Second", "Second rules"]);
});
