// The pop-out character sheet's page (/tabletop/sheet?project=<id>): it loads one character, draws it with
// character-sheet.js and keeps it in step with the fight on the table. Checks, saves and skills roll here; every other
// button is sent to the table, which runs it through the rules engine. The other tabs load when they are first opened.
//
// Channel "tianxia-tabletop"
//   both     reactions {all, each} (the settings of its reactions)
//   sends    sheet-hello, button {button_id, button}, roll {label, expression, result}, settings-pending/-saved/-flushed, sheet-closed
//   handles  actor (the fight's live state), result {ok, message}, fight-closed, settings-flush
import {createFight, createVitals, drawChecks} from "./character-sheet.js?v=tablerules1";
import {armTips, h, icon, put, relayed} from "./dom.js?v=tablelook1";
import {playerError, sheetLoadMessage} from "./error-text.js?v=olddata1";
import {reprice} from "./paying.js";
import {adopt} from "./reactions.js";
import {PresetQueue} from "./preset-queue.mjs?v=live-b3";

const HELLO_WAIT_MS = 2000, REHELLO_MS = 5000;
const params = new URLSearchParams(location.search);
const projectId = params.get("project") || "";
const isCreature = projectId.startsWith("beast."); // a creature of the bestiary: it is what its book says, nothing to level or learn
const $ = id => document.getElementById(id);
const url = path => `/api/tabletop/characters/${encodeURIComponent(projectId)}/${path}`;

let sheet = null, vitals = null, view = null; // view: the turn and the fight
let actor = null;      // the fight's live state of this character; null without a fight
let looking = true;    // no table has answered yet
const onLive = [];     // what the opened tabs repaint with each new state of the fight

// ------------------------------------------------------------------ server
async function fetchJson(address, options) {
  let response;
  try { response = await fetch(address, options); }
  catch { throw new Error(playerError()); }
  const body = await response.json().catch(() => null);
  if (!response.ok) throw Object.assign(new Error(playerError({code: body?.error?.code, status: response.status, path: address, message: body?.error?.message})), {body, status: response.status});
  return body;
}

async function send(address, body) {
  const {token} = await fetchJson("/api/session");
  return fetchJson(address, {method: "POST", headers: {"Content-Type": "application/json", "X-Foundry-Token": token}, body: JSON.stringify(body)});
}

function draw() {
  vitals = createVitals(sheet, press);
  view = createFight(sheet, {press, presets, saveReactions, savePools});
  vitals.update(actor);
  view.update(actor, looking);
  $("numbers").replaceChildren(vitals.numbers);
  $("state").replaceChildren(vitals.state);
  $("turn").replaceChildren(view.turn);
  $("checks-list").replaceChildren(...drawChecks(sheet, press));
  $("panel-fight").replaceChildren(view.fight);
  paintName();
  paintLive();
  const {open} = sheet.choices;
  $("open-choices").hidden = !open.length;
  $("open-choices").replaceChildren(`Not chosen yet: ${open.map(row => row.name).join(", ")}. `,
    relayed() ? "" : h("button", {type: "button", class: "btn", onclick: () => void openTab("grow", true)}, "Choose in Grow"));
  const {starting_loadout: start, armor_note: armor} = sheet.summary;
  $("equipment").replaceChildren(...[["Starting equipment", start?.note], ["Armor", armor]].filter(([, text]) => text)
    .map(([title, text]) => h("section", null, h("h2", null, title), h("p", {class: "muted"}, text))));
}

function paintName() {
  const s = sheet.summary;
  document.title = `${s.name} · Character Sheet`;
  $("char-name").textContent = s.name;
  if (s.concept) $("char-sub").dataset.tip = s.concept;
  $("portrait").style.backgroundImage = sheet.token_url ? `url("${sheet.token_url}")` : "";
  $("portrait").classList.toggle("has-token", Boolean(sheet.token_url));
  $("portrait-text").textContent = sheet.token_url ? "" : s.name[0];
}

// What else the fight can change: who plays the character, and what it holds and wears.
function paintLive() {
  const s = sheet.summary, held = actor?.equipment_state;
  put($("char-sub"), [s.rating || `CL ${s.cultivation_level}`, s.path_summary || s.paths?.join(" / ") || s.path, s.realm, s.species, s.size].filter(Boolean).join(", "));
  $("level-up").href = `/static/level/level.html?project=${encodeURIComponent(projectId)}`;
  $("tab-gu").hidden = !sheet.gu;
  $("level-up").hidden = isCreature || Boolean(actor) || s.cultivation_level >= (sheet.gu?.top || 40);
  $("workshop").href = `/static/tabletop/workshop.html?project=${encodeURIComponent(projectId)}`;
  $("workshop").hidden = !sheet.trades?.length || Boolean(actor);
  put($("held"), held ? `In this fight: ${held.left_hand} in the left hand, ${held.right_hand} in the right hand, wearing ${held.worn?.join(", ") || "nothing"}.` : "");
}

// ------------------------------------------------------------------ choices an attack remembers
const presets = new PresetQueue({
  send: async (scope, values) => {
    const address = scope ? `/api/tabletop/matches/${encodeURIComponent(scope)}/settings` : url("settings");
    const body = {actor_id: sheet.actor_id, request_id: crypto.randomUUID(), sources: values.map(v => v.replace(/^act:/, ""))};
    const saved = await send(address, body).catch(error => {
      // A lost reply may follow a saved change: ask once more for that same request, never for a refused one.
      if (scope && (!error.status || error.status >= 500)) return send(address, body);
      throw error;
    });
    const target = scope ? actor?.match_id === scope && actor : sheet;
    if (target && saved.modifier_rows) {
      const changed = new Set(saved.modifier_rows.map(row => row.button_id));
      target.attack_modifier_rows = [...(target.attack_modifier_rows || []).filter(row => !changed.has(row.button_id)), ...saved.modifier_rows];
    }
    return saved;
  },
  changed: () => view.settings(),
  error: (key, error) => toast("error", "Choice not saved", `The previous choice was restored. ${error.message}`),
  pending: (scope, pending, response, error) => {
    if (response && (!scope || actor?.match_id === scope)) {
      presets.acceptRefresh(scope, response.state_version);
      view.settings();
    }
    if (scope) post({type: pending ? "settings-pending" : "settings-saved", match_id: scope, sheet_id: sheetId, ok: !error,
      state_version: response?.state_version, unsaved: Boolean(error) || [...presets.next.values()].some(e => e.scope === scope)});
  },
});

// ------------------------------------------------------------------ the settings of the reactions
let saving = Promise.resolve();
function saveReactions() {
  const {all, each} = sheet.reaction_plan;
  post({type: "reactions", all, each});
  paintReactions();
  saving = saving.then(() => send(url("reactions"), {all, each})).catch(error => { toast("error", "Not saved", error.message); void page.reloadSheet(); });
}

// Which pool pays an ability, from now on and in the fight on the table. The prices follow once no newer pick is on its way.
let picks = 0;
function savePools(choices) {
  const mine = ++picks;
  saving = saving.then(() => send(url("powering"), {choices})).then(() => { post({type: "pools"}); if (mine === picks) return readPrices(); })
    .catch(error => { toast("error", "Not saved", error.message); void page.reloadSheet(); });
}

async function readPrices() {
  reprice(sheet, await fetchJson(url("sheet")));
  view.repriced();
  paintReactions();
}

// The Fight tab and the Set up tab show the same plan.
function paintReactions() {
  view.update(actor, looking);
  void opened.setup?.then(paint => paint());
}

// ------------------------------------------------------------------ pressing a button
async function press(row, element) {
  if (row.kind === "roll") { void roll(row.label, row.roll.expression, row.roll.kind || "check"); return; }
  const known = view.known(row);
  if (known) { toast("warn", row.label, known); return; }
  try { await presets.flush(actor?.match_id || ""); }
  catch (error) { toast("error", "Choice not saved", error.message); return; }
  view.sent(row);
  post({type: "button", project_id: projectId, button_id: row.id, button: row});
  element.classList.remove("is-sent");
  void element.offsetWidth; // start the answer to the press again
  element.classList.add("is-sent");
  if (!actor) toast("warn", "No fight is open", `“${row.label}” was sent, but no combat table answered. Open a fight on the table, then try again.`);
}

const DICE_FOR_STYLE = {lacquer: "crimson", celestial: "midnight", ember: "crimson", classic: "jade"};
const style = () => window.TianxiaAppearance?.current().style || "lacquer";
const rolls = [];
let dice = null; // the dice and their tray, loaded with the first roll

async function roll(label, expression, kind) {
  dice ||= import("/static/tabletop/dice3d.js?v=rollreason1").then(module => {
    const theme = () => module.THEMES[DICE_FOR_STYLE[style()]];
    const tray = module.createDiceTray({theme: theme()});
    window.TianxiaAppearance?.onChange(() => tray.setTheme(theme()));
    return {rollLocal: module.rollLocal, tray};
  });
  const {rollLocal, tray} = await dice;
  const r = rollLocal(expression), entry = {label, expression, ...r, pending: true};
  rolls.unshift(entry);
  rolls.length = Math.min(rolls.length, 12);
  paintLog();
  post({type: "roll", project_id: projectId, label, expression, result: {total: r.total, groups: r.groups, modifier: r.modifier}});
  await Promise.race([tray.roll(r.groups, {label, modifier: r.modifier, total: r.total, kind, discarded: r.discarded}), new Promise(done => setTimeout(done, 6000))])
    .catch(error => console.warn("Dice animation failed.", error));
  entry.pending = false;
  paintLog();
  return r;
}

function paintLog() {
  $("log").hidden = false;
  $("roll-log").replaceChildren(...rolls.map(r => {
    const d20 = r.groups.filter(g => g.sides === 20).map(g => g.value), dropped = r.discarded || [];
    const natural = r.pending ? "" : d20.includes(20) ? "natural 20" : d20.includes(1) ? "natural 1" : "";
    const sum = `${r.groups.map(g => g.value).join(" + ")}${dropped.length ? ` (dropped ${dropped.map(g => g.value).join(", ")})` : ""}${r.modifier ? ` ${r.modifier > 0 ? "+" : "−"} ${Math.abs(r.modifier)}` : ""}`;
    return h("li", {class: natural && `is-${natural.replace(" ", "-")}`}, h("span", null, r.label), h("b", null, r.pending ? "…" : r.total),
      h("small", null, r.pending ? r.expression : [r.expression, sum, natural].filter(Boolean).join(", ")));
  }));
}

function toast(kind, title, message, ms = 5200) {
  for (const old of $("toasts").children) if (old.heading === title) old.remove();
  const box = h("div", {class: `toast is-${kind}`, role: kind === "error" ? "alert" : "status"}, icon(kind === "ok" ? "ok" : "error"),
    h("div", null, h("b", null, title), message && h("p", null, message)),
    h("button", {type: "button", class: "icon-btn", "aria-label": "Dismiss notification", onclick: () => box.remove()}, icon("close")));
  box.heading = title; // a second message with the same title replaces the first
  $("toasts").append(box);
  while ($("toasts").children.length > 4) $("toasts").firstChild.remove();
  setTimeout(() => box.remove(), ms);
}

// ------------------------------------------------------------------ the fight on the table
let channel = null, sheetId = crypto.randomUUID(), helloTimer = 0, rehelloTimer = 0;
const post = message => channel.postMessage({actor_id: sheet.actor_id, ...message});
const hello = () => post({type: "sheet-hello", project_id: projectId, sheet_id: sheetId});

function show(live) {
  actor = live;
  looking = false;
  vitals.update(actor);
  view.update(actor);
  paintLive();
  for (const paint of onLive) paint();
}

function greet() {
  clearTimeout(helloTimer); clearInterval(rehelloTimer);
  hello();
  helloTimer = setTimeout(() => { if (looking) show(null); }, HELLO_WAIT_MS);
  rehelloTimer = setInterval(() => { if (looking || !actor) hello(); }, REHELLO_MS); // a fight opened later lights the sheet up
}

function connect() {
  channel = new BroadcastChannel(params.get("channel") || "tianxia-tabletop");
  channel.addEventListener("message", event => hear(event.data));
  greet();
  document.addEventListener("visibilitychange", () => { if (!document.hidden && !actor) hello(); });
  window.addEventListener("pagehide", () => {
    post({type: "sheet-closed", sheet_id: sheetId, match_id: actor?.match_id});
    clearInterval(rehelloTimer); clearTimeout(helloTimer);
  });
  window.addEventListener("pageshow", event => {
    if (!event.persisted) return;
    sheetId = crypto.randomUUID(); // pagehide retired the old one; late answers to it stay ignored
    looking = true;
    presets.announcePending();
    greet();
  });
}

function hear(message) {
  if (message?.actor_id !== sheet.actor_id) return;
  if (message.type === "actor") {
    presets.acceptRefresh(message.match_id, message.state_version);
    show(message);
  } else if (message.type === "fight-closed" && actor?.match_id === message.match_id) {
    show(null);
  } else if (message.type === "reactions") {
    adopt(sheet.reaction_plan, message);
    paintReactions();
  } else if (message.type === "pools") {
    void readPrices();
  } else if (message.type === "result") {
    const label = view.byId.get(message.button_id)?.label;
    if (message.ok) toast("ok", message.message || `${label || "Done"}.`);
    else toast("error", label || "Not allowed", message.message || "The table refused that action.");
  } else if (message.type === "settings-flush" && message.sheet_id === sheetId) {
    presets.flush(message.match_id).then(() => post({...message, type: "settings-flushed", ok: true}),
      error => post({...message, type: "settings-flushed", ok: false, message: error.message}));
  }
}

// ------------------------------------------------------------------ tabs
// What the tabs' modules are given. `sheet` and `view` are functions: a reload replaces both.
// redraw() draws the sheet again after a change made here; reloadSheet() asks the server for it first.
const page = {h, $, fetchJson, toast, press, roll, url, send, saveReactions, savePools, projectId: () => projectId, sheet: () => sheet, live: () => actor, view: () => view, onLive: paint => onLive.push(paint),
  redraw: async () => { draw(); for (const tab of ["abilities", "setup"]) (await opened[tab])?.(); },
  reloadSheet: async () => { sheet = await fetchJson(url("sheet")); await page.redraw(); }};
const opened = {}; // tab -> what draws it again, once its module has loaded
const TABS = {
  gu: async () => (await import("./gu.js")).initGu(page),
  abilities: async () => (await import("./sheet-abilities.js?v=tablelook1")).initAbilities(page),
  setup: async () => (await import("./sheet-setup.js?v=tablelook1")).initSetup(page),
  journal: async () => {
    const [journal, notes] = await Promise.all([import("./journal.js?v=journal1"), import("./notes.js?v=journal1")]), paint = journal.initJournal(page);
    notes.initNotes(page);
    return () => Promise.all([paint(), notes.loadNotes()]);
  },
  items: async () => { const items = await import("./items.js"); items.initItems(page); return items.renderItems; },
  grow: async () => { const grow = await import("./grow.js?v=journal1"); grow.initGrow(page); return grow.loadGrow; },
};
if (isCreature || relayed()) $("tab-grow").remove(); // it hands out anything for nothing: for practice on the game's own computer
const tabs = [...document.querySelectorAll("#tablist [role=tab]")];
let drawn; // the sheet's first drawing: a tab pressed before it fills afterwards

async function openTab(name, focus = false) {
  $("body").dataset.tab = name;
  for (const tab of tabs) {
    const on = tab.dataset.tab === name;
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
    if (tab.dataset.tab !== "checks") $(`panel-${tab.dataset.tab}`).hidden = !on;
    if (on && focus) tab.focus();
  }
  await drawn;
  if (TABS[name]) (await (opened[name] ||= TABS[name]()))();
}

function wireTabs() {
  for (const tab of tabs) {
    tab.addEventListener("click", () => void openTab(tab.dataset.tab));
    tab.addEventListener("keydown", event => {
      const shown = tabs.filter(t => t.offsetParent), at = shown.indexOf(tab);
      const next = {ArrowRight: shown[(at + 1) % shown.length], ArrowLeft: shown.at(at - 1), Home: shown[0], End: shown.at(-1)}[event.key];
      if (next) { event.preventDefault(); void openTab(next.dataset.tab, true); }
    });
  }
  // The checks have a tab of their own only where they do not fit beside the others.
  matchMedia("(min-width: 861px)").addEventListener("change", event => { if (event.matches && $("body").dataset.tab === "checks") void openTab("fight"); });
}

// The picture tools load when the portrait is pointed at, focused or pressed.
let pictures = null, picturesReady = false;
const loadPictures = () => pictures ||= import("./portrait.js").then(module => { module.initTokens(page); picturesReady = true; return module; });

// The way out of a sheet that has a page of its own; inside the table or the Factory the frame around it has one.
function goBack() {
  if (opener) close();
  else if (history.length > 1) history.back();
  else location.href = "/";
}

async function main() {
  armTips();
  $("back").hidden = self !== top;
  $("back").addEventListener("click", goBack);
  if (params.get("pick") === "1" || !projectId) return (await import("./sheet-list.js?v=tablelook1")).showList(page,
    projectId || params.get("pick") === "1" ? "Choose a character to open their sheet in this window:" : "Choose a character:");
  drawn = fetchJson(url("sheet")).then(loaded => { sheet = loaded; draw(); });
  wireTabs();
  try { await drawn; }
  catch (error) { return (await import("./sheet-list.js?v=tablelook1")).showList(page, sheetLoadMessage(error)); }
  for (const type of ["pointerenter", "focusin", "dragenter"]) $("portrait").addEventListener(type, loadPictures, {once: true});
  $("portrait").addEventListener("click", event => { if (!picturesReady) void loadPictures().then(() => event.target.closest("button, #portrait").click()); }); // a press that came first
  connect();
  const wanted = params.get("tab");
  if (tabs.some(tab => tab.dataset.tab === wanted)) void openTab(wanted);
  if (params.get("token") === "1") (await loadPictures()).openToken(); // the builder's "Make a token"
}

main().finally(() => $("sheet").setAttribute("aria-busy", "false"));
