// Headless gate for the Character Sheets library: the real APP/static/app.js on an in-process DOM stub, no browser.
// Run: node --test APP/tests/gm_sheet_renderer_dom.test.mjs
import test, {after} from "node:test";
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

function sheetPayload() {
  return {
    project_id: SCRATCH_ID,
    build_status: "CHARACTER_SHEET_READY",
    workflow: {active_run: null, latest_run: null},
    factory_workspace: {status: "NOT_ATTEMPTED"},
    gm_export: {available: false, blockers: ["GM tactical authoring has not been attempted."], next_step: null},
  };
}

function libraryCharacters() {
  return libraryRows.rows.map(row => ({
    ...row,
    lifecycle: {display_label: "Saved / existing"},
    build_status: row.project_id === SCRATCH_ID ? "CHARACTER_SHEET_READY" : "SAVED_DRAFT",
    has_sheet: row.project_id === SCRATCH_ID,
    plain_summary: "Open the character sheet to inspect this saved project.",
    workflow: {active_run: null, latest_run: null},
  }));
}

function flatten(el, depth = 0, omit = new Set()) {
  if (!el || depth > 14 || omit.has(el)) return "";
  let out = ` <${el.tagName || "?"} class="${el.className || ""}">`;
  if (el.textContent) out += el.textContent + "\n";
  for (const c of el.children || []) out += flatten(c, depth + 1, omit);
  return out;
}

class FakeClock {
  constructor() { this.now = 0; this.nextId = 1; this.tasks = new Map(); }
  setTimeout(fn, delay = 0) {
    const id = this.nextId++;
    this.tasks.set(id, {at: this.now + Number(delay || 0), fn});
    return id;
  }
  clearTimeout(id) { this.tasks.delete(id); }
  tick(ms) {
    const target = this.now + ms;
    while (true) {
      const due = [...this.tasks.entries()].filter(([, task]) => task.at <= target).sort((a, b) => a[1].at - b[1].at || a[0] - b[0]);
      if (!due.length) break;
      const [id, task] = due[0];
      this.tasks.delete(id);
      this.now = task.at;
      task.fn();
    }
    this.now = target;
  }
}
const clock = new FakeClock();
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return {promise, resolve, reject};
};
const flushPromises = async () => { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); };

// Build one shared sandbox whose api() stub each test can rewire.
const intervals = new Set();
after(() => { for (const timer of intervals) clearInterval(timer); });
const sandbox = {
  console,
  setTimeout: clock.setTimeout.bind(clock),
  clearTimeout: clock.clearTimeout.bind(clock),
  setInterval(fn, delay) {
    const timer = setInterval(fn, delay);
    intervals.add(timer);
    return timer;
  },
  clearInterval(timer) { clearInterval(timer); intervals.delete(timer); },
  AbortController,
  // Keep the portrait's real image-probe path executable without network I/O.
  // No load event means no saved token; the renderer retains its initials.
  Image: class { constructor() { this.src = ""; } },
  // Production budget for the optional /api/characters enrichment. The stub
  // must use it, not a shortened value, or the late-success race below can
  // never be exercised.
  __TIANXIA_LIBRARY_ENRICHMENT_TIMEOUT_MS__: 5000,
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
for (const file of ["aspect_talent_logic.js", "sheet_view_model.js", "complete_request_save.js", "character_search.js"]) {
  vm.runInContext(readStatic(file), sandbox, {filename: file});
}
vm.runInContext(readStatic("app.js"), sandbox, {filename: "app.js"});

test("in-place library updates preserve deferred-delete controls and disclosures", () => {
  const character = {...libraryCharacters()[0], lifecycle: {persistence_state: "saved_draft"}};
  const card = sandbox.gmCreateCharacterLibraryCard(character);
  const main = card.querySelector(".card-main");
  const advanced = card.querySelector(".character-card-advanced");
  advanced.open = true;
  assert.match(flatten(card), /Delete permanently/);
  assert.equal(main.getAttribute("role"), "button");
  const queued = {...character, deletion_status: "queued", deletion_reason: "Hidden until restart"};
  assert.equal(sandbox.gmUpdateCharacterLibraryCard(card, queued), card);
  assert.equal(card.querySelector(".character-card-advanced"), advanced);
  assert.equal(advanced.open, true);
  assert.match(flatten(card), /Undo delete/);
  assert.match(flatten(card), /Hidden until restart/);
  assert.match(flatten(card), /Will be deleted when the Factory next restarts/);
  assert.doesNotMatch(flatten(card.querySelector(".character-card-actions")), /Delete permanently|Resume draft|Continue build/);
  assert.equal(main.getAttribute("role"), null);
  assert.equal(main.onclick, null);
  assert.equal(main.onkeydown, null);
  sandbox.gmUpdateCharacterLibraryCard(card, character);
  assert.equal(main.getAttribute("role"), "button");
  assert.equal(typeof main.onclick, "function");
  assert.match(flatten(card), /Delete permanently/);
  assert.doesNotMatch(flatten(card), /Undo delete|Hidden until restart/);
  assert.equal(advanced.open, true);
});

test("character search filters real library cards and clear restores them without replacing the sheet", async () => {
  const characters = libraryCharacters().slice(0, 2).map((row, index) => ({
    ...row, name: index ? "Mira" : "Shen Lihuo", display_name: index ? "Mira" : "Shen Lihuo",
  }));
  sandbox.api = url => url === "/api/character-library" ? Promise.resolve(characters) : deferred().promise;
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

test("library cards render explicit saves, ordinary updates, and no invented dates", async () => {
  const rows = libraryCharacters().map(row => ({...row}));
  rows[0].updated_at = "2026-09-05T16:25:52Z";
  rows[0].lifecycle = {
    display_label: "Saved Draft",
    lifecycle_source: "owner_save_draft",
    updated_at: "2026-09-05T16:29:34Z",
  };
  rows[1].updated_at = "2026-09-05T16:25:52Z";
  rows[1].lifecycle = {display_label: "Saved / existing"};
  rows[2].updated_at = "2026-02-30T12:00:00Z";
  rows[2].lifecycle = {display_label: "Saved / existing"};
  sandbox.api = async url => rows;
  await sandbox.renderCharacterLibrary();
  await flushPromises();
  const details = Array.from(registry.get("characterCardList")
    .querySelectorAll(".character-library-card"))
    .map(card => card.querySelector(".character-card-detail")?.textContent || "");
  assert.match(details[0], /^Saved \S/);
  assert.match(details[1], /^Last updated \S/);
  assert.doesNotMatch(details[2], /^Last updated /);
});

test("saved pre-run cards resume the selected project without starting a build", async () => {
  const draftId = "701f2361-52da-4100-9918-eaa2dc2ea5ef";
  const lifecycle = {
    persistence_state: "saved_draft",
    is_temporary: false,
    display_label: "Saved Draft",
    plain_explanation: "This character draft is retained for later.",
    lifecycle_source: "owner_save_draft",
  };
  const characters = [{
    project_id: draftId,
    name: "AI-proposed character",
    lifecycle,
    build_status: "stage_1",
    plain_summary: "Saved draft.",
    workflow: {active: false, active_run: null, latest_run: null},
  }];
  const project = {
    project_id: draftId,
    working_name: "AI-proposed character",
    status: "stage_1",
    revision: 1,
    builder_persistence_state: "saved_draft",
    character_creation_run_count: 0,
    builder_lifecycle: lifecycle,
  };
  const calls = [];
  let recovery = [];
  sandbox.api = async (url, options = {}) => {
    calls.push({url, options});
    if (url === "/api/character-library") return characters;
    if (url === "/api/characters") return [];
    if (url === "/api/projects") return [project];
    if (url === "/api/character-builder/recovery") return recovery;
    if (url === `/api/projects/${draftId}`) return {
      project: {
        project_id: draftId,
        user_locks: [
          {field: "character.identity.display_name", value: null},
          {field: "concept", value: "A patient fire"},
          {field: "target_cl", value: 15},
          {field: "power_band", value: "rival/boss"},
        ],
      },
      builder_lifecycle: lifecycle,
    };
    if (url === `/api/projects/${draftId}/character-creation/preference`) return {execution_mode: "MANUAL_CHAT"};
    throw new Error(`unexpected API call: ${url}`);
  };

  documentStub.getElementById("builderAI").scrollIntoView = () => {};
  await sandbox.renderCharacterLibrary();
  await flushPromises();
  const card = registry.get("characterCardList").querySelector(`[data-character-project-id="${draftId}"]`);
  const resume = card.querySelector(".character-card-actions").children.find(button => button.textContent === "Resume draft");
  assert.ok(resume, "saved pre-run cards expose Resume draft");
  resume.click();
  for (let attempt = 0; attempt < 4; attempt += 1) await flushPromises();

  assert.equal(registry.get("guidedName").value, "", "a null display-name lock stays blank");
  assert.equal(registry.get("guidedConcept").value, "A patient fire");
  assert.equal(registry.get("guidedLevel").value, "15");
  assert.equal(registry.get("guidedPower").value, "rival/boss");
  assert.equal(registry.get("guidedPersistenceLabel").textContent, "Saved Draft");
  assert.equal(registry.get("builderAI").hidden, false, "resume opens the build mode step");
  assert.equal(calls.some(({options}) => options.method && options.method !== "GET"), false, "resume uses reads only");
  assert.equal(calls.some(({url}) => url.includes("character-builder/projects") || url.includes("character-creation/runs")), false, "resume does not create or start a run");

  project.status = "draft";
  project.character_creation_run_count = 1;
  characters[0].source_revision = 7; // library write counter, not project revision
  characters[0].workflow.latest_run = {status: "CANCELLED", starting_revision: 1};
  recovery = [{project_id: draftId, project_revision: 1, active_run: null, latest_run: characters[0].workflow.latest_run}];
  registry.get("guidedConcept").value = "";
  await sandbox.renderCharacterLibrary();
  await flushPromises();
  const cancelledCard = registry.get("characterCardList").querySelector(`[data-character-project-id="${draftId}"]`);
  const cancelledResume = cancelledCard.querySelector(".character-card-actions").children.find(button => button.textContent === "Resume draft");
  assert.ok(cancelledResume, "cancelled saved draft exposes Resume");
  cancelledResume.click();
  for (let attempt = 0; attempt < 6; attempt += 1) await flushPromises();
  assert.equal(registry.get("guidedConcept").value, "A patient fire");
  assert.equal(registry.get("builderAI").hidden, false);
  // The live region is on the actual library screen, not the hidden builder.
  const html = readStatic("index.html");
  const libraryMarkup = html.slice(html.indexOf('<section id="screen-projects"'), html.indexOf('<section id="screen-settings"'));
  assert.match(libraryMarkup, /<\/div>\s*<p id="characterLibraryResumeStatus" class="friendly-status error" role="status"><\/p>/);
  sandbox.showScreen("projects");
  recovery[0].project_revision = 2; // project list can be stale
  cancelledResume.click();
  for (let attempt = 0; attempt < 6; attempt += 1) await flushPromises();
  assert.match(registry.get("characterLibraryResumeStatus").textContent, /changed since its last build/);
  recovery[0].active_run = {status: "PREPARING_REQUEST"};
  assert.equal(await sandbox.resumeCharacterLibraryDraft(draftId), false, "active build is refused");
  assert.match(registry.get("characterLibraryResumeStatus").textContent, /still running/);
  assert.equal(calls.some(({options}) => options.method && options.method !== "GET"), false, "retry leaves run history untouched");
});

test("primary library success paints while optional enrichment remains pending forever", async () => {
  const enrichment = deferred();
  sandbox.api = url => url === "/api/character-library" ? Promise.resolve(libraryCharacters()) : enrichment.promise;
  const rows = await sandbox.renderCharacterLibrary();
  assert.equal(rows.length, libraryRows.rows.length);
  const host = registry.get("characterCardList");
  assert.equal(Array.from(host.querySelectorAll(".character-library-card")).length, libraryRows.rows.length);
  assert.doesNotMatch(flatten(host), /Loading saved characters/);
});

test("pending cards automatically receive completed facts and order despite enrichment failure", async () => {
  const complete = libraryCharacters().slice(0, 2).map((row, i) => ({
    ...row, name: `Finished ${i}`, path: "Sword", target_cl: 7, summary_pending: false,
  })).reverse();
  const partial = complete.slice().reverse().map(row => ({...row, name: "", path: null, target_cl: null, summary_pending: true}));
  let requests = 0;
  sandbox.api = url => {
    if (url !== "/api/character-library") return Promise.reject(new Error("optional offline"));
    requests += 1;
    if (requests === 2) return Promise.reject(new Error("temporary poll failure"));
    return Promise.resolve(requests === 1 ? partial : complete);
  };
  await sandbox.renderCharacterLibrary();
  await flushPromises();
  const host = registry.get("characterCardList");
  assert.equal(Array.from(host.querySelectorAll(".character-library-card")).length, 2);
  assert.match(flatten(host), /Character details are loading/);
  clock.tick(1000);
  await flushPromises();
  assert.equal(Array.from(host.querySelectorAll(".character-library-card")).length, 2, "poll errors retain partial cards");
  clock.tick(2000);
  await flushPromises();
  const cards = Array.from(host.querySelectorAll(".character-library-card"));
  assert.deepEqual(cards.map(card => card.dataset.characterProjectId), complete.map(row => row.project_id));
  assert.deepEqual(cards.map(card => card.querySelector(".character-card-name").textContent), complete.map(row => row.name));
  assert.match(flatten(host), /Sword/);
  assert.match(flatten(host), /Target CL 7/);
  assert.doesNotMatch(flatten(host), /Character details are loading/);
  clock.tick(10000);
  await flushPromises();
  assert.equal(requests, 3, "polling stops when summaries are complete");
});

test("enrichment that lands after a summary completes cannot undo the refreshed summary", async () => {
  // The production shape of the race: /api/characters is read before an
  // acceptance lands, the acceptance completes the summary and advances the
  // source version, and the slow read finally returns inside its 5 s budget.
  const enrichment = deferred();
  const pending = libraryCharacters().slice(0, 2).map(row => ({
    ...row, name: "", path: null, target_cl: null, summary_pending: true, source_revision: 7,
  }));
  const completed = pending.map((row, index) => ({
    ...row, name: `Accepted Name ${index}`, path: "Sword", target_cl: 7,
    summary_pending: false, source_revision: 8,
  })).reverse();
  let requests = 0;
  sandbox.api = url => {
    if (url !== "/api/character-library") return enrichment.promise;
    requests += 1;
    return Promise.resolve(requests === 1 ? pending : completed);
  };
  await sandbox.renderCharacterLibrary();
  const host = registry.get("characterCardList");
  assert.match(flatten(host), /Character details are loading/);
  clock.tick(1000);
  await flushPromises();
  assert.doesNotMatch(flatten(host), /Character details are loading/, "the summary completed");
  assert.match(flatten(host), /Accepted Name 0/);
  // The pre-completion read finally returns, still inside the production budget.
  clock.tick(3000);
  enrichment.resolve(pending.map(row => ({...row, name: "Stale Accepted Name", source_revision: 7})));
  await flushPromises();
  const text = flatten(host);
  assert.match(text, /Accepted Name 0/, "the completed summary stays on the card");
  assert.doesNotMatch(text, /Stale Accepted Name/, "an older read never overwrites a refreshed summary");
  assert.doesNotMatch(text, /Character details are loading/);
});

test("enrichment from the current source version still updates the card", async () => {
  const enrichment = deferred();
  const rows = libraryCharacters().slice(0, 2).map(row => ({...row, source_revision: 9}));
  sandbox.api = url => url === "/api/character-library" ? Promise.resolve(rows) : enrichment.promise;
  await sandbox.renderCharacterLibrary();
  enrichment.resolve(rows.map(row => ({...row, name: "Current Source Name"})));
  await flushPromises();
  assert.match(flatten(registry.get("characterCardList")), /Current Source Name/);
});

// The stub's selector matcher only understands ids, classes and data attributes,
// so the disclosure's summary is reached the way the renderer reaches it: by tag.
function advancedSummaryOf(card) {
  const details = card.querySelector(".character-card-advanced");
  return details.children.find(node => node.tagName === "SUMMARY");
}

test("an open, focused Advanced details survives unchanged and reordering polls", async () => {
  // The player-facing shape: the owner tabs to "Advanced details" on a card
  // while its details are still filling, and the background repaint must not
  // take that keyboard focus or collapse the disclosure underneath them.
  const pending = libraryCharacters().slice(0, 2).map(row => ({
    ...row, name: "", path: null, target_cl: null, summary_pending: true,
  }));
  const completed = pending.map((row, index) => ({
    ...row, name: `Finished ${index}`, path: "Sword", target_cl: 7, summary_pending: false,
  })).reverse();
  let requests = 0;
  let complete = false;
  sandbox.api = url => {
    if (url !== "/api/character-library") return Promise.reject(new Error("optional offline"));
    requests += 1;
    // Polls keep returning the same still-filling rows until the flag flips, so
    // the owner is left with an unchanged list for several repaints.
    return Promise.resolve(complete ? completed : pending);
  };
  await sandbox.renderCharacterLibrary();
  const host = registry.get("characterCardList");
  const card = Array.from(host.querySelectorAll("[data-character-project-id]")).find(row => row.dataset.characterProjectId === SCRATCH_ID);
  assert.equal(host.children[1], card, "the card to focus starts second, so reversing the list moves it with insertBefore");
  const details = card.querySelector(".character-card-advanced");
  details.open = true;
  const summary = advancedSummaryOf(card);
  summary.focus();
  assert.equal(documentStub.activeElement, summary, "the disclosure summary takes the keyboard");

  for (const step of [1000, 2000, 4000]) { clock.tick(step); await flushPromises(); }
  assert.ok(requests >= 4, `the pending summary was polled repeatedly, saw ${requests} requests`);
  assert.equal(documentStub.activeElement, summary, "an unchanged poll leaves focus on the Advanced details summary");
  assert.equal(card.querySelector(".character-card-advanced").open, true, "an unchanged poll leaves the disclosure open");
  assert.equal(card.querySelector(".character-card-name").textContent, "Unnamed character in progress", "the card is still awaiting its details, so the list is genuinely unchanged");

  // Move the focused card itself: ordinary insertBefore loses focus before
  // reconciliation restores it. Moving only its neighbour would hide the bug.
  const insertBefore = host.insertBefore;
  let movedFocusedCard = false;
  let focusAfterMove = summary;
  host.insertBefore = function(node, reference) {
    const result = insertBefore.call(this, node, reference);
    if (node === card) {
      movedFocusedCard = true;
      focusAfterMove = documentStub.activeElement;
    }
    return result;
  };
  complete = true;
  try {
    clock.tick(5000);
    await flushPromises();
  } finally {
    host.insertBefore = insertBefore;
  }
  assert.equal(movedFocusedCard, true, "reconciliation actually moved the focused subtree");
  assert.equal(focusAfterMove, null, "the ordinary DOM move drops focus before restoration");
  const after = Array.from(host.querySelectorAll(".character-library-card"));
  assert.deepEqual(after.map(row => row.dataset.characterProjectId), completed.map(row => row.project_id), "the completing poll reordered the cards");
  const sameCard = after.find(row => row.dataset.characterProjectId === SCRATCH_ID);
  assert.equal(sameCard, card, "the focused card element is reused across the reorder");
  assert.equal(sameCard.querySelector(".character-card-advanced").open, true, "a reordering poll leaves the disclosure open");
  assert.equal(documentStub.activeElement, summary, "a reordering poll leaves focus on the Advanced details summary");
  assert.equal(summary.textContent, "Advanced details", "the focused summary is still the one the owner was reading");
});

test("late enrichment updates cards in place without losing focus or scroll", async () => {
  const enrichment = deferred();
  sandbox.api = url => url === "/api/character-library" ? Promise.resolve(libraryCharacters()) : enrichment.promise;
  await sandbox.renderCharacterLibrary();
  const host = registry.get("characterCardList");
  const card = Array.from(host.querySelectorAll("[data-character-project-id]")).find(row => row.dataset.characterProjectId === SCRATCH_ID);
  const main = card.querySelector(".card-main");
  host.scrollTop = 73;
  main.focus();
  enrichment.resolve(libraryCharacters().map(row => ({...row, name: row.project_id === SCRATCH_ID ? "Scratch Late" : row.name})));
  await flushPromises();

  const sameCard = Array.from(host.querySelectorAll("[data-character-project-id]")).find(row => row.dataset.characterProjectId === SCRATCH_ID);
  assert.equal(sameCard, card);
  assert.equal(host.scrollTop, 73);
  assert.equal(documentStub.activeElement, main);
  assert.equal(sameCard.querySelector(".character-card-name").textContent, "Scratch Late");
});

test("a stale prior enrichment response cannot overwrite a newer retry", async () => {
  const oldEnrichment = deferred();
  let round = 1;
  sandbox.api = url => {
    if (url === "/api/character-library") return Promise.resolve(libraryCharacters());
    if (round === 1) return oldEnrichment.promise;
    return Promise.resolve(libraryCharacters().map(row => ({...row, name: row.project_id === SCRATCH_ID ? "Newer Name" : row.name})));
  };
  await sandbox.renderCharacterLibrary();
  round = 2;
  await sandbox.renderCharacterLibrary();
  await flushPromises();
  oldEnrichment.resolve(libraryCharacters().map(row => ({...row, name: row.project_id === SCRATCH_ID ? "Stale Wrong Name" : row.name})));
  await flushPromises();
  const text = flatten(registry.get("characterCardList"));
  assert.match(text, /Newer Name/);
  assert.doesNotMatch(text, /Stale Wrong Name/);
});

test("primary failure shows retry and a successful retry restores cards", async () => {
  let primaryAttempts = 0;
  sandbox.api = url => {
    if (url === "/api/character-library") {
      primaryAttempts += 1;
      return primaryAttempts === 1 ? Promise.reject(new Error("primary unavailable")) : Promise.resolve(libraryCharacters());
    }
    return deferred().promise;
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

test("opening a library character shows its sheet page and, with the panel open, loads its Cultivation panel", async () => {
  const calls = [];
  const project = {
    project: {
      name: "Wayfinder",
      revision: 1,
      content_lock: {catalog_build_id: "fixture"},
      user_locks: [],
    },
  };
  const authorityStatus = {
    status: "READY",
    method_count: 1,
    orthodox_foundation_count: 1,
    operative_pairwise_authority_rows: 1,
  };
  sandbox.api = async url => {
    calls.push(url);
    if (url === "/api/character-library") return libraryCharacters();
    if (url === "/api/characters") return [];
    if (url === `/api/characters/${SCRATCH_ID}/sheet`) return sheetPayload();
    if (url === `/api/characters/${SCRATCH_ID}/factory-workspace/view`) return {available: false};
    if (url === `/api/projects/${SCRATCH_ID}`) return project;
    if (url === `/api/projects/${SCRATCH_ID}/character-creation/preference`) return {};
    if (url === `/api/projects/${SCRATCH_ID}/read-models`) return {};
    if (url === `/api/projects/${SCRATCH_ID}/stage1/status`) return {project_id: SCRATCH_ID, project_revision: 1};
    if (url === `/api/projects/${SCRATCH_ID}/stage2/status`) return {artifacts: []};
    if (url === "/api/non-aspect/authority/status") return authorityStatus;
    if (url === "/api/non-aspect/paths") return {records: []};
    if (url === "/api/non-aspect/foundations") return {orthodox: []};
    if (url === `/api/non-aspect/projects/${SCRATCH_ID}/state`) return {
      access_source_records: [], primary_method_id: null, foundation_id: null, paths: [], target_cl: 5,
    };
    if (url === `/api/non-aspect/methods?project_id=${SCRATCH_ID}`) return {records: []};
    if (url === `/api/non-aspect/projects/${SCRATCH_ID}/readiness`) return {ready: false, blockers: []};
    if (url === `/api/non-aspect/projects/${SCRATCH_ID}/ap-eligibility`) return {paths: []};
    if (url === `/api/non-aspect/projects/${SCRATCH_ID}/evidence`) return {evidence: []};
    return {};
  };
  await sandbox.renderCharacterLibrary();
  const card = registry.get("characterCardList").querySelector(`[data-character-project-id="${SCRATCH_ID}"]`);
  registry.get("characterManagement").open = true;
  await card.querySelector(".card-main").onclick();
  await flushPromises();
  assert.equal(registry.get("ownerCharacterSheet").children[1].src, `/tabletop/sheet?project=${SCRATCH_ID}`);
  assert.ok(calls.includes(`/api/non-aspect/projects/${SCRATCH_ID}/state`));
  assert.match(registry.get("nonAspectAuthorityStatus").textContent, /READY/);
});

test("a slow Cultivation response for a prior selection cannot replace the current panel", async () => {
  const stale = deferred();
  const stalePayload = {
    access_source_records: [], primary_method_id: null, foundation_id: null, paths: [], target_cl: 5,
    records: [], ready: false, blockers: [{message: "stale project"}], evidence: [],
  };
  sandbox.api = async url => {
    if (url.includes("project-a")) return stale.promise;
    if (url.includes("project-b") && url.endsWith("/readiness")) return {ready: true, blockers: []};
    if (url.includes("project-b") && url.endsWith("/state")) return {
      access_source_records: [], primary_method_id: null, foundation_id: null, paths: [], target_cl: 5,
    };
    if (url.includes("project-b") && url.endsWith("/ap-eligibility")) return {paths: []};
    if (url.includes("project-b") && url.endsWith("/evidence")) return {evidence: []};
    if (url.includes("project-b") && url.includes("/methods?")) return {records: []};
    return {};
  };
  vm.runInContext("selectedProject = 'project-a'", sandbox);
  const staleLoad = sandbox.loadNonAspectAuthorityPanel("project-a");
  await flushPromises();
  vm.runInContext("selectedProject = 'project-b'", sandbox);
  await sandbox.loadNonAspectAuthorityPanel("project-b");
  assert.match(registry.get("nonAspectReadiness").textContent, /This character's cultivation is complete/);
  stale.resolve(stalePayload);
  await staleLoad;
  await flushPromises();
  assert.match(registry.get("nonAspectReadiness").textContent, /This character's cultivation is complete/);
  assert.doesNotMatch(registry.get("nonAspectTechnical").textContent, /stale project/);
});

function nonAspectPanelState(projectId) {
  return {
    access_source_records: [],
    primary_method_id: null,
    foundation_id: null,
    paths: [],
    target_cl: 5,
    project_id: projectId,
  };
}

function nonAspectPanelApi(url, projectId, {post = null, state = null} = {}) {
  if (url === "/api/non-aspect/authority/status") return {status: "READY", method_count: 1, orthodox_foundation_count: 1, operative_pairwise_authority_rows: 1};
  if (url === "/api/non-aspect/paths") return {records: []};
  if (url === "/api/non-aspect/foundations") return {orthodox: []};
  if (url === `/api/non-aspect/projects/${projectId}/state`) return state || nonAspectPanelState(projectId);
  if (url === `/api/non-aspect/methods?project_id=${projectId}`) return {records: [{method_id: `method-${projectId}`, name: "Bounded Method", disposition: {state: "known", selectable_as_primary: true}}]};
  if (url === `/api/non-aspect/projects/${projectId}/readiness`) return {ready: true, blockers: []};
  if (url === `/api/non-aspect/projects/${projectId}/ap-eligibility`) return {paths: []};
  if (url === `/api/non-aspect/projects/${projectId}/evidence`) return {evidence: []};
  if (post && url === `/api/non-aspect/projects/${projectId}/primary-method`) return post;
  return {};
}

test("a late Cultivation action result cannot overwrite the current project panel", async () => {
  const late = deferred();
  const calls = [];
  sandbox.api = async url => {
    calls.push(url);
    if (url === "/api/non-aspect/projects/project-a/primary-method") return late.promise;
    return nonAspectPanelApi(url, url.includes("project-b") ? "project-b" : "project-a", {post: {project_id: "project-b", status: "saved-b"}});
  };
  vm.runInContext("selectedProject = 'project-a'; nonAspectCatalogCache = null", sandbox);
  await sandbox.loadNonAspectAuthorityPanel("project-a");
  registry.get("nonAspectPrimaryMethod").value = "method-project-a";
  registry.get("setNonAspectPrimaryMethod").onclick();
  assert.ok(calls.includes("/api/non-aspect/projects/project-a/primary-method"));

  vm.runInContext("selectedProject = 'project-b'", sandbox);
  await sandbox.loadNonAspectAuthorityPanel("project-b");
  assert.match(registry.get("nonAspectAuthorityStatus").textContent, /READY/);
  late.resolve({project_id: "project-a", status: "late-a-success"});
  await flushPromises();
  assert.doesNotMatch(registry.get("nonAspectTechnical").textContent, /late-a-success/);
  assert.match(registry.get("nonAspectTechnical").textContent, /project-b/);
});

test("stale Cultivation controls are rejected before posting to a newer project", async () => {
  const bState = deferred();
  const calls = [];
  sandbox.api = async url => {
    calls.push(url);
    if (url === "/api/non-aspect/projects/project-b/state") return bState.promise;
    return nonAspectPanelApi(url, url.includes("project-b") ? "project-b" : "project-a", {post: {project_id: "project-b", status: "saved-b"}});
  };
  vm.runInContext("selectedProject = 'project-a'; nonAspectCatalogCache = null", sandbox);
  await sandbox.loadNonAspectAuthorityPanel("project-a");
  registry.get("nonAspectPrimaryMethod").value = "method-project-a";

  vm.runInContext("selectedProject = 'project-b'", sandbox);
  const loadingB = sandbox.loadNonAspectAuthorityPanel("project-b");
  await flushPromises();
  registry.get("setNonAspectPrimaryMethod").onclick();
  assert.equal(calls.filter(url => url.includes("/primary-method")).length, 0, "A's control cannot post while B is loading");
  assert.match(registry.get("nonAspectTechnical").textContent, /stale for the current character/i);

  bState.resolve(nonAspectPanelState("project-b"));
  await loadingB;
  registry.get("nonAspectPrimaryMethod").value = "method-project-b";
  registry.get("setNonAspectPrimaryMethod").onclick();
  await flushPromises();
  assert.ok(calls.includes("/api/non-aspect/projects/project-b/primary-method"));
  assert.doesNotMatch(calls.join("\n"), /project-a\/primary-method/);
});
