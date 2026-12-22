// SOL197: real card and sheet renderers, without a browser or network.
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

test("real owner sheet header uses the server summary once", () => {
  // Minimal synthetic snapshot: only the fields the sheet view model reads for
  // the header, with invented values. The GM scratch fixture is not shipped
  // publicly, and this header test asserts none of its record sections.
  const snapshot = {
    identity: {display_name: "Fixture Traveller", cultivation_level: 10, path: "Spirit Awakening",
      species: "Human", proficiency_bonus: 3},
    ability_scores_and_statistics: {abilities: [], skills: []},
    background_and_origin: {},
    path_and_subpath: {paths: [{path_id: "fixture-path", display_name: "Spirit Awakening"}],
      subpaths: [{owning_path_id: "fixture-path", name: "Soulstring Dancer"}]},
    aspects_and_talents: {aspect_record_ids: [], learned_talent_record_ids: [],
      cultivation_insight_record_ids: [], automatic_aspect_component_record_ids: []},
    method: {display_name: "Fixture Method"},
    foundation: {display_name: "Fixture Foundation"},
    owner_facing_action_feature_index: [],
    selected_record_sections: {},
    advancement_history: {levels: []},
  };
  sandbox.renderOwnerSheet({project_id: "sol197", name: "Two Paths", identity: {name: "Two Paths", current_cl: 10},
    path_summary: summary, owner_character_sheet: snapshot, sections: {}, readiness: {}, gm_export: {available: false}});
  const pills = descendants(registry.get("ownerCharacterSheet")).filter(n => n.className === "gm-pill gm-path-summary");
  assert.equal(pills.length, 1);
  assert.equal(pills[0].textContent, summary);
});

test("pop-out sheet header displays both Paths without changing single-Path text", () => {
  const source = fs.readFileSync(path.join(root, "tabletop/sheet.js"), "utf8");
  const header = source.slice(source.indexOf("function renderHeader()"), source.indexOf("// 2024 Carrying Capacity"));
  const context = {document: documentStub, $: id => documentStub.getElementById(id),
    showToken() {}, initials: () => "TP", state: {sheet: {}, summary: {
      name: "Two Paths", cultivation_level: 10, path: "Spirit Awakening", path_summary: summary}}};
  vm.createContext(context);
  vm.runInContext(header + "\nrenderHeader();", context);
  assert.equal(registry.get("char-sub").textContent, `CL 10 · ${summary}`);
  context.state.summary.path_summary = null;
  vm.runInContext("renderHeader();", context);
  assert.equal(registry.get("char-sub").textContent, "CL 10 · Spirit Awakening");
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
