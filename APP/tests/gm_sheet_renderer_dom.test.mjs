// Headless gate for the Character Sheets library: the real APP/static/app.js on an in-process DOM stub, no browser.
// Run: node --test APP/tests/gm_sheet_renderer_dom.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import {fileURLToPath} from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const WT = path.resolve(here, "..", "..");
const {documentStub, registry} = await import("./gm_sheet_dom_stub/domstub.js");

function readStatic(name) {
  return fs.readFileSync(path.join(WT, "APP", "static", name), "utf8");
}
const libraryRows = JSON.parse(fs.readFileSync(path.join(here, "fixtures/gm_sheet/scratch_library_rows.fixture.json"), "utf8"));
const SCRATCH_ID = "00000000-0000-4000-8000-000000000002";

function libraryCharacters() {
  return libraryRows.rows.map(row => ({
    ...row,
    has_sheet: row.project_id === SCRATCH_ID,
  }));
}

function flatten(el, depth = 0, omit = new Set()) {
  if (!el || depth > 14 || omit.has(el)) return "";
  let out = ` <${el.tagName || "?"} class="${el.className || ""}">`;
  if (el.textContent) out += el.textContent + "\n";
  for (const c of el.children || []) out += flatten(c, depth + 1, omit);
  return out;
}

const deferred = () => {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return {promise, resolve, reject};
};
const flushPromises = async () => { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); };

// One shared page whose api() each test can rewire.
const sandbox = {
  console,
  setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
  AbortController,
  fetch: async () => { throw new Error("network disabled in renderer gate"); },
  Option: class {
    constructor(text = "", value = "") { this.textContent = text; this.value = value; this.selected = false; this.disabled = false; }
  },
  location: {assign() {}, reload() {}},
  navigator: {userAgent: "renderer-gate"},
  document: documentStub,
  localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
sandbox.addEventListener = () => {};
sandbox.removeEventListener = () => {};
vm.createContext(sandbox);
vm.runInContext(readStatic("character_search.js"), sandbox, {filename: "character_search.js"});
vm.runInContext(readStatic("app.js"), sandbox, {filename: "app.js"});

test("character search filters real library cards and clear restores them without replacing the sheet", async () => {
  const characters = libraryCharacters().slice(0, 2).map((row, index) => ({
    ...row, name: index ? "Mira" : "Shen Lihuo", display_name: index ? "Mira" : "Shen Lihuo",
  }));
  sandbox.api = url => Promise.resolve(characters);
  await sandbox.renderCharacterLibrary();
  const host = registry.get("characterCardList");
  const cards = Array.from(host.querySelectorAll("[data-character-project-id]"));
  assert.equal(cards.length, 2);
  const input = documentStub.getElementById("characterSearchInput");
  const count = documentStub.getElementById("characterSearchCount");
  const clear = documentStub.getElementById("clearCharacterSearch");
  const sheet = documentStub.getElementById("ownerCharacterSheet");
  const priorChildren = [...sheet.children];
  input.value = "LIHUO";
  input.dispatchEventOfType("input");
  assert.deepEqual(cards.map(card => card.hidden), [false, true]);
  assert.equal(count.textContent, "1 of 2 characters");
  assert.equal(clear.hidden, false);
  input.value = "missing character";
  input.dispatchEventOfType("input");
  assert.deepEqual(cards.map(card => card.hidden), [true, true]);
  assert.equal(count.textContent, "0 of 2 characters");
  assert.equal(host.querySelector(".character-search-empty").textContent, "No characters match 'missing character'");
  clear.click();
  assert.equal(input.value, "");
  assert.deepEqual(cards.map(card => card.hidden), [false, false]);
  assert.equal(count.textContent, "2 of 2 characters");
  assert.equal(clear.hidden, true);
  assert.equal(host.querySelector(".character-search-empty"), null);
  assert.equal(documentStub.activeElement, input);
  assert.deepEqual(sheet.children, priorChildren);
});

test("a card shows its Path, its level and when it was last changed", async () => {
  const [row] = libraryCharacters();
  sandbox.api = async () => [{...row, path: "Body Refining · Iron Shirt", level: 7, updated_at: "2026-09-05T16:25:52Z"}];
  await sandbox.renderCharacterLibrary();
  assert.match(flatten(registry.get("characterCardList")), /Body Refining · Iron Shirt · CL 7 · Last changed \S/);
});

test("primary failure shows retry and a successful retry restores cards", async () => {
  let primaryAttempts = 0;
  sandbox.api = () => {
    primaryAttempts += 1;
    return primaryAttempts === 1 ? Promise.reject(new Error("primary unavailable")) : Promise.resolve(libraryCharacters());
  };
  await assert.rejects(() => sandbox.renderCharacterLibrary(), /primary unavailable/);
  const host = registry.get("characterCardList");
  assert.match(flatten(host), /Saved characters could not be loaded/);
  const retry = host.querySelector(".gm-library-retry");
  assert.ok(retry, "primary failure must expose retry");
  retry.click();
  await flushPromises();
  assert.equal(primaryAttempts, 2);
  assert.equal(Array.from(host.querySelectorAll(".character-library-card")).length, libraryRows.rows.length);
});

test("a slow earlier answer cannot replace a newer list", async () => {
  const slow = deferred();
  const [row] = libraryCharacters();
  sandbox.api = () => slow.promise;
  const first = sandbox.renderCharacterLibrary();
  sandbox.api = async () => [{...row, name: "Newer Name"}];
  await sandbox.renderCharacterLibrary();
  slow.resolve([{...row, name: "Older Name"}]);
  await first;
  assert.match(flatten(registry.get("characterCardList")), /Newer Name/);
});

test("a finished character opens its sheet page and can be saved to a file; an unfinished one says so", async () => {
  const characters = libraryCharacters();
  sandbox.api = async () => characters;
  await sandbox.renderCharacterLibrary();
  const cardOf = id => registry.get("characterCardList").querySelector(`[data-character-project-id="${id}"]`);
  const host = registry.get("ownerCharacterSheet");
  cardOf(SCRATCH_ID).querySelector(".card-main").onclick();
  assert.equal(host.children[1].src, `/tabletop/sheet?project=${SCRATCH_ID}`);
  const save = cardOf(SCRATCH_ID).querySelector(".character-card-actions").children.find(node => node.textContent === "Save a copy");
  assert.equal(save.href, `/api/characters/${SCRATCH_ID}/file`);
  const unfinished = cardOf(characters.find(row => !row.has_sheet).project_id);
  assert.doesNotMatch(flatten(unfinished), /Save a copy/);
  unfinished.querySelector(".card-main").onclick();
  assert.match(flatten(host), /was never finished/);
});

test("an imported character file is sent as it is, joins the list and opens", async () => {
  const file = {name: "Mei.zip"};
  const calls = [];
  sandbox.api = async (url, options) => {
    calls.push([url, options?.body]);
    return url === "/api/characters/import" ? {project_id: "imported", name: "Mei"} : [];
  };
  registry.get("characterFile").dispatchEventOfType("change", {target: {files: [file], value: "Mei.zip"}});
  await flushPromises(); await flushPromises();
  assert.deepEqual(calls, [["/api/characters/import", file], ["/api/character-library", undefined]]);
  assert.equal(registry.get("characterImportStatus").textContent, "Mei is here.");
  assert.equal(registry.get("ownerCharacterSheet").children[1].src, "/tabletop/sheet?project=imported");
});
