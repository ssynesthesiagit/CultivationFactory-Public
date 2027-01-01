import {unsealShapes} from './unseal-shapes.js';
// Tianxia Table: human-played and AI combat on one grid.
//
// The engine decides every rule.  The table shows the state, offers the engine's legal
// choices for the fighter whose turn it is as buttons, sends back the chosen candidate
// and animates what happened (paths, dice, damage).  Fog of war uses the engine's own
// line of sight (vision.js).  A pop-out character sheet (sheet.html) talks to the table
// over BroadcastChannel "tianxia-tabletop".

import {api, enc} from "./api.js?v=menuspeed6f3";
import {InstantToggles} from './instant-toggle.js';
import {combineLightPayloads, darkStretches} from "./light_layer.js";
import {compactStatePath, expandMovementGrid} from './movement-grid.js?v=menuspeed6f3';
import {OptionDraft} from "./option-composition.js?v=optdraft1";
import {createFight, createPips, createVitals} from "./character-sheet.js?v=tablerules1";
import {armTips, h, icon, put} from "./dom.js?v=tablelook1";
import {conditionText, conditionTone, liveActor, NO_SHEET, shownCondition} from "./live-state.js?v=tablelook1";
import {doorMenu} from "./door-interaction.js";
import {expandSource, retainMenuInspection, menuInspectionKey} from './assisted-menu.js';
import {heightControl, heightFeet, flightText, movesAtHeight, heightMovement, startHeightLevel, roofLevelsAt, movementVerb, routeText, movementControl, appendTip} from "./flight-ui.js?v=rel6-2";
import {renderFightSetup} from "./fight-setup-prompt.js?v=setupgate1";
import {foldSummary, mapObjectFeed, summaryPieces, visibleParts} from "./feed-presentation.js?v=tablelook1";
import {rollModeHover, rollModeLabel} from "./roll_mode_display.js?v=rollreason1";
import {concentrationCard} from "./concentration.js?v=sol179";
import {renderInformation} from "./information.js?v=bloodsense-1";
import {cleanRules, riderNotice} from "./rules.js?v=tablelook1";
import {createHoverCard} from "./hovercard.js?v=barheight-4";
import {decisionChanged} from "./pending-decision.js?v=live-b3";
import {offerSavedFightRemoval} from "../saved_fight_unavailable.js?v=p20261010-06";
import {toggleSound} from "./strike-sound.js";
import {CELL, createBoard, initials, treeCells} from "./board.js?v=routernl1-route-newlines-ruler4-attacklist1-3-aimslow1-barheight3-setupgate1-walllookf5-variantpick1-auralayer1-feedsummary1";
import {opacityGrid, lineOfSight, perceivedCells, perceivedObjects, tokenHiddenByFog, tokenSensePresentation, placedWallCells, centerlineTerrain} from "./vision.js?v=rel6-2";
import {wallSightCells} from "./zones.js?v=sol124-r25x2";
import {emptyMemory, ghostCells, memoryKey, recordSeen} from "./fog_memory.js?v=ghostmark1bf2";
import {createFogMemoryStore, indexedMemoryBackend} from "./fog_memory_store.js";
import {objectOn, tableObjectTokens} from "./object-presentation.js?v=afterimage-ghost-1";
import {createPrefightRow, renderPrefightList} from "./prefight_row.js?v=variants25-l40";
import {automaticTurn} from "./automatic-turn.js";
import {createFightStream} from "./fight-stream.js";
import {controlOf, isModelSeat, modelOwner, pickerHtml, playedByHtml, providerLabel, serverDriving, styleHtml, styleToSend, MODEL_PREFIX, savePlayer, setupControlHtml, splitSetupControl, refreshSetupControl} from "./seats.js?v=mixed-1";
import {createProviderList} from "./provider-list.js";
import {fightSummaryHtml, summaryAutoOpen} from "./fight-summary.js?v=tablelook1";
import {canAddFighter, MAX_FIGHTERS_PER_SIDE} from "./limits.js?v=r25";
import {applyPick, creatureName, fighterPicker} from "./fighter-picker.js?v=templates1";
import {openNewMap} from "./new-map.js";
import {blockerSegments, visibilityPolygons} from "./fog_polygon.js?v=loslines3f5";
import {altitudeVisibilityPolygons, viewerEye} from './fog-altitude.js?v=loslines3f8';
import {DEFAULT_FOG_VIEW, NO_FOG_VIEW, fogOn, fogView, fogViewers} from "./fog_view.js?v=uirel-1";
import {createViewerStore, isPrimaryFighter, isValidViewId, mintViewId, resolveViewerIdentity} from "./viewer-identity.js?v=uirel-1";
import {createMapRuler} from "./ruler.js?v=ruler2";
import {wireMapKeys} from "./map-keys.js";
import {createThinking} from "./thinking.js?v=watch1";
import {createPhone} from "./phone.js?v=phone1";

// The shared hover card.
// The condition pills, the action buttons and the sheet rows used to hang their text off the browser's own tooltip,
// which cannot be scrolled, cannot be selected and closes the moment you move towards it. They now go through the
// same card as the map's zone and token cards, so all of them wait, keep still while the pointer travels onto them,
// scroll, take a selection, and close on Escape. The words are unchanged; only the way they are shown moved.
const hoverCard = createHoverCard({doc: document, win: window});
armTips(hoverCard);

const $ = selector => document.querySelector(selector);
const TEAM_COLORS = ["var(--team-0)", "var(--team-1)", "var(--team-2)", "var(--team-3)"];
const TEAM_HEX = {0: "#5fb8e8", 1: "#e8795f", 2: "#c9a2ff", 3: "#e8d25f"};
const FACTORY = "actor:factory.";
// A use that recorded nothing but these ran no rules of its own: its GM note is shown as a toast (gmNotice).
const GM_ONLY_EVENTS = new Set(["REACTION_WINDOW_OPENED", "INTENT_ACCEPTED", "RESOURCE_SPENT", "TURN_ENDED", "MATCH_CREATED", "GM_RIDER"]);

// What each condition does, loaded once from /api/tabletop/conditions; the hover cards of tokens and conditions show it.
const conditionInfo = {rows: {}, loading: null};
function loadConditionInfo() {
  conditionInfo.loading ||= fetch("/api/tabletop/conditions").then(response => (response.ok ? response.json() : null))
    .then(body => { conditionInfo.rows = body?.conditions || {}; if (app.state) { renderTokens(); renderInspector(); } }).catch(() => {});
  return conditionInfo.loading;
}
// The combat log follows new entries unless the owner has scrolled up to read (settleFeed below).
const feedFollow = {on: true, unseen: 0, top: 0};
const app = {
  matchId: null, state: null, menu: null, lastSequence: 0, busy: false, playing: false,
  instantToggles: new InstantToggles(),
  selected: new Set(), pendingTurnSelection: null, fog: DEFAULT_FOG_VIEW, explored: null, fogGeometryKey: "", fogEyes: new Map(), fogPolygons: [], dice: null, diceOn: true, speed: 0.7,
  viewerKey: "", viewerPromptKey: "",
  targeting: null, mapPick: null, showMoves: true, sheets: new Map(), docks: new Map(), chips: new Map(), shown: {}, picked: null, hoverCell: null, dragMove: null, mapKey: "", opaqueKey: "",
  // One open choice for the whole table, shared by the main window and every pop-out sheet. The
  // sheet asks the table to act, so the choice lives here and both windows see the same one
  // (a sheet click was refused as "not your turn" while the table
  // was waiting for the player to choose where to centre a Darkness).
  pendingChoice: null,
  // Model seats (seats.js): installed providers and this fight's saved seats / "is deciding" status.
  providers: [], seatStatus: null, seatPoll: null,
  channel: "BroadcastChannel" in window ? new BroadcastChannel("tianxia-tabletop") : null,
};
let refreshSequence = 0;
let seatReadSequence = 0;

// A logical view is local to this tab and match. The URL handle is not authority;
// only a choice made on this screen supplies the binding in sessionStorage.
function browserStorage(name) {
  try { return window[name] || null; } catch { return null; }
}
const requestedView = new URLSearchParams(location.search).get("view");
const viewerStore = createViewerStore({
  viewId: isValidViewId(requestedView) ? requestedView : mintViewId(),
  storage: browserStorage("sessionStorage"),
});
const preferenceStorage = browserStorage("localStorage");
const fogMemoryStore = createFogMemoryStore({
  storage: preferenceStorage,
  backend: indexedMemoryBackend(browserStorage("indexedDB")),
  onReady: () => { app.explored = null; if (app.state) render(app.state); },  // paint the saved squares, not the empty first answer
  onError: () => toast("Remembered squares could not be saved on this device. Keep this tab open; reloading may lose recent memories. Free browser storage to save them.", true),
});
function readPreference(key) {
  try { return preferenceStorage?.getItem(key) ?? null; } catch { return null; }
}
function writePreference(key, value) {
  try { preferenceStorage?.setItem(key, value); } catch { /* optional appearance preference */ }
}

// ------------------------------------------------------------------ setup
let phone = null;
const board = createBoard($("#ttViewport"), {
  onCellClick: cell => onCellClick(cell),
  onCellHover: cell => onCellHover(cell),
  onTokenClick: (id, event) => onTokenClick(id, event),
  onTokenDoubleClick: id => { if (!String(id).startsWith("item:") && !String(id).startsWith("object:")) openSheetFor(id); },
  onTokenPointerDown: (id, event) => onTokenPointerDown(id, event),
  onReady: () => app.state && renderTokens(),
  onView: () => phone?.markEdges(),
  atRest: () => Boolean(app.state?.presentation?.terminal),
}, {rightDragMeasures: true});
phone = createPhone({app, board, actors: () => actors(), actorById: id => actorById(id), actingId: () => presentation()?.current_actor_id, isOwned: actor => isOwnedActor(actor), liveOf: actor => liveOf(actor),
  teamIndex: actor => teamIndex(actor), faceOf: actor => faceOf(actor), select: id => selectActor(id), hint: (...words) => hint(...words),
  tapCell: cell => onCellClick(cell), tapToken: (id, event) => onTokenClick(id, event), hoverCell: cell => onCellHover(cell),
  choices: group => expandGroup(group), press: (row, node) => app.docks.get(app.menu.actor_id).press(row, node)});

// The ruler reads the same squares the
// engine measures from, using the engine's own distance rule (ruler.js), and writes nothing.
function wireMapRuler(viewport) {
  return createMapRuler({
    viewport,
    // Each end carries the height of the token standing in that square (board.heightAtCell), because
    // the engine counts height as a third axis: a flyer four squares up is 20 ft from the square next
    // to it, not 5 ft. Without it the ruler would report ground distance for an airborne token.
    cellAt: (x, y) => {
      const cell = board.cellAt(x, y);
      if (!cell) return null;
      const z = board.heightAtCell(cell.x, cell.y) || 0;
      return z ? {...cell, z} : cell;
    },
    // Square centres in viewport pixels; the layer is not scaled with the map, so the tag stays readable.
    toPixels: cell => {
      const view = board.view;
      return {x: view.x + (cell.x + 0.5) * CELL * view.zoom, y: view.y + (cell.y + 0.5) * CELL * view.zoom};
    },
    squareSizeFt: () => board.map.square_size_ft || 5,
    onPlainRightClick: () => { if (abilityChoiceActive()) cancelAbilityChoice(); },
  });
}
const ruler = wireMapRuler($("#ttViewport"));
wireMapKeys(board);

function toast(message, error = false, stays = false) {
  const node = document.createElement("div");
  node.className = `tt-toast${error ? " is-error" : ""}`;
  node.textContent = message;
  $("#ttToasts").appendChild(node);
  if (!stays) setTimeout(() => node.remove(), 4200);
  return node;
}

function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }

// The table follows the app style (Settings > Appearance, /static/appearance-boot.js); its picker
// changes that shared style, so the Factory, the pop-out sheet and the map editor match.
const appearance = window.TianxiaAppearance;
function currentStyle() { return appearance?.current().style || "lacquer"; }

function setTheme(style) {
  if (appearance && style !== currentStyle()) appearance.setStyle(style);
  else showStyle();
}

function showStyle() {
  $("#ttTheme").value = currentStyle();
  app.dice?.setTheme?.(diceTheme());
}

function diceTheme() {
  const themes = app.diceThemes || {};
  return themes[{lacquer: "crimson", celestial: "midnight", ember: "crimson", classic: "jade"}[currentStyle()]] || themes.crimson;
}

async function loadDice() {
  try {
    const module = await import('./dice3d.js?v=rollreason1');
    app.diceThemes = module.THEMES || {};
    app.dice = module.createDiceTray({theme: diceTheme(), durationMs: 700, area: () => [$(".tt-stage").getBoundingClientRect().right, phone.floor()]});
    app.rollLocal = module.rollLocal;
  } catch (error) {
    console.info("3D dice unavailable", error);
  }
}

// ------------------------------------------------------------------ helpers over the state
const presentation = () => app.state?.presentation;
// A summoned creature that is not out (waiting to be called, dismissed or destroyed) is off the map (combat/summons.py).
const offMap = actor => Boolean(actor.summon_status && actor.summon_status !== "present");
const actors = () => (presentation()?.actors || []).filter(actor => !offMap(actor));
const actorById = id => actors().find(actor => actor.entity_id === id);
const objectById = id => (app.state?.objects || []).find(object => object.id === id);
const projectOf = id => (String(id).startsWith(FACTORY) ? String(id).slice(FACTORY.length) : null);
const teamIndex = actor => Number(actor?.team_index ?? 0);
// Global manual control, independent of this screen's fighter binding. Models
// submit through the engine's manual path but keep their own action controls.
const isManualActor = actor => ["MANUAL", "SUGGESTED"].includes(actor?.controller) && !modelOwner(app.seatStatus, actor);
const automaticSlot = actor => actor && actor.active === false;
// Whose eyes this screen sees through, whoever plays them. Fog and roofs share one resolver over the complete roster,
// including inactive/off-map owners. Who may press a fighter's buttons is isManualActor and playsHere.
const isOwnedActor = actor => currentViewer().isOwned(actor);

function currentViewer() {
  return resolveViewerIdentity(app.matchId ? viewerStore.read(app.matchId) : null, presentation()?.actors || []);
}

function isGMView() {
  return currentViewer().status === "gm";
}

// A question is asked on the screen of the player whose fighter must answer it. The Game Master view may answer for
// anyone, and a player always answers for the fighter whose action they started on this screen.
const playerOf = actor => actorById(actor?.owner_id) || actor;
function answersHere(prompt) {
  if (!currentViewer().ready || isGMView()) return true;
  const reactor = actorById(prompt.context?.reactor_id), player = playerOf(reactor);
  return !isManualActor(player) || isOwnedActor(reactor)
    || player === playerOf(actorById(app.abilityChoice?.binding?.actor_id));
}
// "Waiting for <name>…" while a question is on another player's screen; "" when it is answered here.
function waitingFor(prompt) {
  return !prompt || answersHere(prompt) ? "" : `Waiting for ${playerOf(actorById(prompt.context.reactor_id)).display_name}…`;
}

function resetViewerPresentation() {
  const count = (board.map?.width || 0) * (board.map?.height || 0);
  app.explored = count ? new Uint8Array(count) : null;
  app.fogGeometryKey = "";
  app.fogPolygons = [];
  app.selected.clear();
  app.lastTarget = null;
  document.body.classList.add("is-viewer-pending");
  for (const id of ["#ttSummary", "#ttSeat"]) $(id)?.close?.();
  hoverCard.close();
  board.closeHoverCard();
}

function renderViewerIdentity(view = currentViewer()) {
  const names = view.primaryActors.map(actor => actor.display_name || "Unnamed fighter");
  const label = view.status === "gm" ? "Game Master"
    : view.status === "player" ? names.join(", ") : "Nobody yet";
  const status = $("#ttViewerStatus");
  if (status) status.textContent = `Viewing as: ${label}`;
  const gate = $("#ttViewerGateText");
  if (gate) gate.textContent = !app.matchId ? "Open a fight to choose your view."
    : view.status === "stale" ? "The fighters you chose are no longer in this fight. Choose again."
    : "Choose the fighters you play or watch. You see the map through their eyes.";
  if (!view.ready) document.body.classList.add("is-viewer-pending");
  const change = $("#ttViewerChange"), choose = $("#ttViewerGateChoose"), another = $("#ttViewerAnother");
  if (change) change.disabled = !app.state;
  if (choose) choose.disabled = !app.state;
  if (another) another.disabled = !app.matchId;
  const roofs = $("#ttRoofs");
  if (roofs) { roofs.disabled = view.status !== "gm"; roofs.hidden = view.status !== "gm"; }
  setFogPicker();
}

// Revalidate before every scene, including controller-only and playback refreshes.
// Remembered exploration belongs to the effective identity that acquired it.
function reconcileViewerIdentity() {
  const view = currentViewer();
  const key = JSON.stringify([viewerStore.viewId, app.matchId, view.status, view.ready,
    view.primaryActors.map(actor => actor.entity_id).sort(), [...view.ownedIds].sort(), [...view.teams].sort()]);
  const changed = key !== app.viewerKey;
  if (changed) {
    app.viewerKey = key;
    resetViewerPresentation();
    // A reading belongs to the fighter who learned it, even when the screen changes hands.
    const feed = $("#ttFeed");
    for (const item of feed.children) {
      if (item.summaryEntry?.parts.some(part => part.audience)) renderSummaryEntry(item.summaryEntry);
    }
    if (feed.lastElementChild?.summaryEntry) phone.say(feed);
  }
  if (view.status === "gm") app.fog = NO_FOG_VIEW;
  else if (!view.ready || !fogOn(app.fog)) app.fog = DEFAULT_FOG_VIEW;
  renderViewerIdentity(view);
  app.waitingReaction?.viewChanged?.();
  if (app.state && ["unbound", "stale"].includes(view.status) && app.viewerPromptKey !== key) {
    app.viewerPromptKey = key;
    openViewerPicker();
  }
  return changed;
}

// The blows struck before this page opened leave their marks once, as soon as somebody is there to see them.
function recallMarks() {
  if (!app.past || !currentViewer().ready) return;
  board.recall(app.past);
  app.past = null;
}

function applyViewerChange() {
  // Remove the prior view's pixels synchronously. State/event reads remain valid:
  // they always include perception and every render resolves the current binding.
  // Fencing those reads here would discard initial history when the picker is
  // confirmed while loadMatch is still fetching it.
  app.viewerKey = "";
  app.viewerPromptKey = "";
  resetViewerPresentation();
  app.fog = currentViewer().status === "gm" ? NO_FOG_VIEW : (viewerStore.readFog(app.matchId) || DEFAULT_FOG_VIEW);
  if (app.state) {
    app.menu = menuHere(app.state);
    // A committed animation can be ahead of the last state snapshot. Repaint the
    // displayed positions without asking render() to accept an older snapshot.
    renderTokens();
    recallMarks();
    renderInspector();
    renderHighlights();
    renderActionBar();
    phone.update();
    broadcastActors();
    renderPip();
    showThinking();
    resumeServerPrompt(app.state);
    scheduleAutoPlay();
  } else renderViewerIdentity();
}

function savePlayerView(ids) {
  const picker = app.viewerPicker || {matchId: app.matchId, roster: presentation()?.actors || []};
  const candidate = {version: 1, role: "player", actor_ids: ids};
  if (resolveViewerIdentity(candidate, picker.roster).status !== "player") {
    toast("Choose at least one fighter still in this fight.", true);
    return false;
  }
  viewerStore.bindPlayer(picker.matchId, ids);
  $("#ttViewerPicker")?.close();
  if (app.matchId === picker.matchId) applyViewerChange();
  return true;
}

function selectGMView() {
  if (!app.matchId) return;
  viewerStore.bindGM(app.matchId);
  $("#ttViewerPicker")?.close();
  applyViewerChange();
}

function openViewerPicker(selectedIds = null) {
  const dialog = $("#ttViewerPicker"), choices = $("#ttViewerChoices");
  if (!dialog || !choices || !app.state) return;
  const binding = viewerStore.read(app.matchId);
  const checked = new Set(Array.isArray(selectedIds) ? selectedIds : dialog.open
    ? [...choices.querySelectorAll("input")].filter(box => box.checked).map(box => box.value)
    : binding?.role === "player" && Array.isArray(binding.actor_ids) ? binding.actor_ids : []);
  const roster = (presentation()?.actors || []).filter(isPrimaryFighter);
  app.viewerPicker = {matchId: app.matchId, roster};
  const choice = actor => {
    const row = document.createElement("label"), box = document.createElement("input"), text = document.createElement("span");
    row.className = "tt-tile";
    box.type = "checkbox";
    box.name = "my-fighters";
    box.value = actor.entity_id;
    box.checked = checked.has(actor.entity_id);
    const name = document.createElement("strong"), detail = document.createElement("span");
    name.textContent = actor.display_name || "Unnamed fighter";
    detail.className = "tt-sub";
    detail.textContent = `${actor.team_display_name}${actor.active === false ? " · Fallen" : ""}`
      + (isModelSeat(app.seatStatus, actor.entity_id) ? " · Played by a model" : !isManualActor(actor) ? " · Played by AI" : "");
    text.append(name, detail);
    row.append(box, text);
    return row;
  };
  const wholeSide = (side, ids) => {
    const all = document.createElement("button");
    all.type = "button";
    all.className = "tt-tool";
    all.textContent = `All: ${side}`;
    all.addEventListener("click", () => {
      const boxes = [...choices.querySelectorAll("input")].filter(box => ids.includes(box.value)), tick = boxes.some(box => !box.checked);
      for (const box of boxes) box.checked = tick;
    });
    return all;
  };
  const rows = [...new Set(roster.map(teamIndex))].sort().flatMap(side => {
    const own = roster.filter(actor => teamIndex(actor) === side);
    return own.length > 2 ? [wholeSide(own[0].team_display_name, own.map(actor => actor.entity_id)), ...own.map(choice)] : own.map(choice);
  });
  // The fight goes on loading behind the open window; the same rows stay, so a tap is never lost under the finger.
  if (selectedIds || !dialog.open || rows.length !== choices.children.length || rows.some((row, i) => !row.isEqualNode(choices.children[i]))) choices.replaceChildren(...rows);
  const note = $("#ttViewerPickerNote");
  if (note) note.textContent = roster.length
    ? "Their summoned creatures come along."
    : "This fight has no fighters to choose. The Game Master view shows the whole map.";
  const apply = $("#ttViewerApply");
  if (apply) apply.disabled = !roster.length;
  if (!dialog.open) dialog.showModal();
}

function mapFromState(state) {
  const battlefield = state.presentation.battlefield;
  const table = state.map || {};
  const {walls, features, props} = unsealShapes(table);
  const regions = battlefield.terrain_regions || [];
  const background = table.background || {};
  return {
    width: battlefield.width_squares, height: battlefield.height_squares,
    ambient: {...table.ambient, ...Object.values(state.light || {})[0]?.ambient},
    background: background.asset ? {url: `/api/tabletop/map-assets/${background.asset}`, opacity: (background.opacity_pct ?? 100) / 100, fit: background.fit}
      : {url: null, opacity: 1, style: background.style || "flagstone", seed: background.seed || 1},
    display: {gridOpacity: (table.display?.grid_opacity_pct ?? 35) / 100},
    walls,
    openings: table.openings || [],
    objects: table.objects || [],  // authored layout, independent of breaches/fog
    roofs: table.roofs,
    floors: table.floors || [],  // floor patches painted in the map editor
    features,
    ruleTerrain: table.terrain || [],
    terrainRegions: regions,
    materials: table.materials || [],
    // What every ground material and named terrain is called and what it does, so hovering a square
    // can name its material (combat/ground_text.py on the state payload).
    ground: state.ground || {},
    trees: table.trees || [],  // trees planted in the map editor (their trunks are in blocked_cells)
    props,  // what they do in the fight is already in the walls, trees and terrain marked from_props
    centerlineCells: centerlineTerrain(regions, state.terrain_occlusion_policy),
    cells: {
      blocked: battlefield.blocked_cells || [], cover: battlefield.cover_cells || [], hazard: battlefield.hazard_cells || [],
      difficult: battlefield.difficult_cells || [],
      // Every square that blocks sight, for the fog.
      sight: regions.filter(region => region.terrain_type === "SIGHT_BLOCKED").flatMap(region => region.cells),
    },
  };
}

// ------------------------------------------------------------------ loading and rendering
// True only after the table and its event history opened; busy, stale and failed reads return false.
async function loadMatch(matchId) {
  if (app.busy && !app.loadRequest) return false;
  const loadRequest = app.loadRequest = {};
  const isCurrent = () => app.loadRequest === loadRequest && app.matchId === matchId;
  fightStream.stop();
  // Reserve the page before the first await/render can schedule autoplay or a click.
  app.busy = true;
  app.loadingMatch = matchId;
  app.playing = false;
  void loadConditionInfo();
  // Opening a different fight throws away any choice this window was holding. Settle its promise
  // instead of dropping it, so nothing is left waiting for a cell in a fight that no longer exists.
  if (app.targeting) cancelTargeting();
  closeChoice();
  const picker = $("#ttViewerPicker");
  const pickerSelection = picker?.open && app.matchId === matchId
    ? [...$("#ttViewerChoices").querySelectorAll("input")].filter(box => box.checked).map(box => box.value) : null;
  if (picker?.open) picker.close();
  if (app.matchId !== matchId) app.viewerPicker = null;
  app.matchId = matchId;
  seatReadSequence++;
  // Viewer reset clears the old state before this load can fail. Keep its
  // sheet bindings until the load completes so failure can disconnect them.
  app.loadingPresentation = app.state?.presentation;
  app.state = null;
  app.menu = null;
  app.viewerKey = "";
  app.viewerPromptKey = "";
  resetViewerPresentation();
  const binding = viewerStore.read(matchId);
  app.fog = binding?.role === "gm" ? NO_FOG_VIEW : (viewerStore.readFog(matchId) || DEFAULT_FOG_VIEW);
  renderViewerIdentity();
  app.lastSequence = 0;
  app.playedSequence = 0;
  app.movePositions = new Map();
  refreshSequence++;
  const fog = app.fog;
  app.selected.clear();
  app.explored = null;
  app.past = null;
  app.mapKey = "";
  history.replaceState(null, "", tabletopUrl(matchId));
  $("#ttFeed").replaceChildren();
  showNewest();
  let loaded = false;
  try {
    // The table is not settled until the initial history has been shown below: the first paint
    // finishes before that history arrives, so without this mark the board can look ready with an empty log.
    // Set only here, inside the try: the synchronous reset above cannot be painted over, and a throw
    // there must not leave the mark (and its pointer-events) stuck on.
    document.body.classList.add("is-working");
    // readTableState retries a transient save-in-progress once. A rejected saved
    // format has its own code and opens the notice below without retrying.
    app.seatStatus = null;
    // Seats and providers load beside the state; neither can fail the fight's opening (each catches its own errors).
    const seats = Promise.all([loadSeats(), app.providers?.length ? null : loadProviders()]);
    binding?.actor_ids?.forEach(id => sheetFor(id)); // the slowest read, and your buttons wait for it
    const state = await readTableState(matchId, fog, false);
    await seats;
    if (!isCurrent()) return false;
    // The state provides the first paint and its cursor; the initial history can arrive later.
    // render resolves the stored binding before the first map or token is drawn.
    render(state, {fit: true});
    // The whole history is a long read that would keep the server from giving out the map and its pictures: it comes after them.
    await board.firstMap;
    const everything = await api(`/api/tabletop/matches/${enc(matchId)}/events?after=0`);
    if (!isCurrent()) return false;
    app.lastSequence = Math.max(app.lastSequence, everything.last_sequence || 0);
    const first = state.presentation.initiative_order?.map(actorById).filter(Boolean).map(actor => actor.display_name).join(", ");
    appendTableLine(`Fight started on ${state.presentation.battlefield.display_name}. Initiative: ${first || "—"}.`);
    appendFeed(everything.events);
    app.past = everything.events;
    recallMarks();
    if (pickerSelection) openViewerPicker(pickerSelection);
    app.loadingMatch = null;
    // With nobody chosen yet the question waits: choosing fighters asks it (applyViewerChange).
    if (app.state?.pending_action && currentViewer().ready) await resumePendingAction(app.state.pending_action, true);
    loaded = isCurrent() && Boolean(app.state);
  } catch (error) {
    if (!isCurrent()) return false;
    if (await handleUnavailableFight(error, matchId)) return false;
    closeLoadedFight();
    toast(error.code === "COMBAT_CONTENT_NOT_READY"
      ? "This fight is still being saved or cannot be opened with these rules. Open it again from Fights; if it still fails, keep the saved fight and ask the GM for help."
      : `Could not open the fight: ${error.message}`, true);
    openLobby();
  } finally {
    if (app.loadRequest === loadRequest) {
      app.loadRequest = null;
      app.busy = false;
      document.body.classList.remove("is-working");
      app.loadingMatch = null;
      app.loadingPresentation = null;
      renderActionBar();
      if (loaded) { fightStream.watch(matchId, () => app.lastSequence); scheduleAutoPlay(); resumeServerPrompt(app.state); }
    }
  }
  return loaded;
}

// Failed loads must not leave the previous fight's buttons, actors or pending
// choices live. Invalidate in-flight reads before opening any recovery dialog.
function closeLoadedFight() {
  fightStream.stop();
  const previous = app.state?.presentation || app.loadingPresentation;
  if (app.state?.trial) {
    $("#ttWave").hidden = true;
    $("#ttViewport").classList.remove("tt-storm");
  }
  refreshSequence++;
  clearTimeout(app.seatPoll);
  if (app.targeting) cancelTargeting();
  app.waitingReaction?.stop(null);
  app.finishReaction?.("DECLINE");
  app.mapPick?.close?.("DECLINE");
  closeChoice();
  app.viewerPicker = null;
  for (const id of ["#ttSeat", "#ttSummary", "#ttViewerPicker"]) {
    const dialog = $(id);
    if (dialog?.open) dialog.close();
  }
  Object.assign(app, {matchId: null, state: null, menu: null, loadingPresentation: null, playing: false, seatStatus: null,
    seatPoll: null, targeting: null, mapPick: null, pendingChoice: null, waitingReaction: null,
    finishReaction: null, dragMove: null, pendingMove: null, hoverCell: null, hoverTarget: null,
    lastTarget: null, lastCurrent: null, pendingTurnSelection: null, lastSequence: 0, playedSequence: 0, explored: null,
    mapKey: "", opaqueKey: "", showItems: false, movePositions: new Map()});
  app.selected.clear();
  app.docks.clear();
  document.body.classList.remove("is-working", "is-map-pick");
  hint(null);
  board.wipe();
  board.setTokens([]);
  board.setZones([]);
  board.setHighlights({});
  board.setMovementExplanation(null);
  board.setFog(null);
  app.chips.clear();
  for (const id of ["#ttInitiative", "#ttFeed", "#ttThinking"]) $(id).replaceChildren();
  $("#ttMatchName").textContent = "No fight open";
  $("#ttRound").textContent = "";
  $("#ttFeedJump").hidden = true;
  history.replaceState(null, "", `/tabletop${squareFogDebug() ? "?fogSquares=1" : ""}`);
  renderInspector(); renderItemsPanel(); renderActionBar();
  for (const actor of previous?.actors || []) {
    app.channel?.postMessage({type: "fight-closed", actor_id: actor.entity_id, match_id: previous.match_id});
  }
}

async function handleUnavailableFight(error, matchId = app.matchId) {
  if (error.code !== "COMBAT_SAVED_FIGHT_UNSUPPORTED" || !matchId || app.matchId !== matchId) return false;
  closeLoadedFight();
  try {
    if (await offerSavedFightRemoval(matchId)) toast("Saved fight deleted.");
  } catch (deleteError) { toast(deleteError.message, true); }
  openLobby();
  return true;
}

// A native action may commit before its menu is built. Keep only the local
// settings across that gap; never carry candidates or choices into another turn.
function reconcileOptionDraft(state) {
  if (app.optionDraft && !app.optionDraft.matches(app.menu, app.matchId)) {
    app.optionDraft = null;
    app.composedAction = null;
  }
  const pending = app.pendingOptionDraft;
  if (pending) {
    const sameTurn = pending.matchId === app.matchId
      && pending.draft.actorId === state.presentation?.current_actor_id
      && pending.round === state.presentation?.round_number && !state.presentation?.terminal;
    if (!sameTurn || !state.menu_pending) {
      app.pendingOptionDraft = null;
      if (sameTurn) app.optionDraft = pending.draft.rebase(app.menu, app.matchId);
    }
  }
}

// The menu this view may press: a fighter played here, and not by a model on the server.
function menuHere(state) {
  const actor = state.menu && (state.presentation?.actors || []).find(a => a.entity_id === state.menu.actor_id);
  return state.menu?.manual && playsHere(actor) && !modelOwner(app.seatStatus, actor) ? state.menu : null;
}

function render(state, {fit = false} = {}) {
  // Keep what the server actually sent, as a copy taken before anything touches it. A poll delivers the compact
  // movement grid, and the copy rendered below has it expanded. The rows are also written in place (useGroup,
  // expandSource, retainMenuInspection); a reference would drift from the next poll and every poll would redraw the table.
  const received = JSON.parse(JSON.stringify(state));
  if (state.menu?.movement_grid) state = {...state, menu: expandMovementGrid(state.menu)};
  // A state read can precede the events already played. It is drawn while it is newer than what the table shows
  // (movePositions keeps every fighter where it has walked since); one that brings nothing new is dropped.
  // The ended snapshot is different: nothing moves after MATCH_ENDED, and it is the
  // one that carries the summary, so draw it even when its cursor trails events.
  if (state.presentation?.match_id === app.matchId && state.last_sequence < (app.playedSequence || 0)
      && state.last_sequence <= app.state?.last_sequence && !state.presentation?.terminal) return;
  if (state.trial || app.state?.trial) {
    $("#ttViewport").classList.toggle("tt-storm", Boolean(state.trial));
    $("#ttViewport").style.setProperty("--sky", .76 - .10 * (state.trial?.round || 0));
    $("#ttWave").hidden = !state.trial;
    $("#ttWave").textContent = state.trial?.text || "";
  }
  retainMenuInspection(app.state, state);
  app.state = state;
  app.receivedState = {shown: state, received, seats: JSON.stringify(app.seatStatus)};
  reconcileViewerIdentity();
  if ($("#ttViewerPicker")?.open) openViewerPicker();
  if (!state.pending_action) {
    for (const [id, move] of app.movePositions || []) if (move.pause) app.movePositions.delete(id);
  }
  app.menu = menuHere(state);
  reconcileOptionDraft(state);
  invalidateTargeting();
  app.lastSequence = Math.max(app.lastSequence, state.last_sequence || 0);
  const p = state.presentation;
  $("#ttMatchName").textContent = p.display_name || "Fight";
  $("#ttRound").textContent = p.terminal ? "Fight over" : `Round ${p.round_number}`;
  const map = mapFromState(state);
  // The shared board defaults to GM for map-editor previews. Supply the table's
  // explicit role before setMap/setTokens can use that default, even under cover.
  board.setRoofView({gm: isGMView(), viewers: [], enabled: !isGMView() || !$("#ttRoofs")?.classList.contains('is-off'),
    seen: isGMView() ? null : new Uint8Array(map.width * map.height)});
  const key = JSON.stringify([map.width, map.height, map.walls, map.terrainRegions, map.objects, map.trees, map.props, map.background.url, map.cells.blocked, map.cells.sight, map.centerlineCells, map.floors.length]);
  if (key !== app.mapKey) {
    board.setMap(map);
    app.mapKey = key;
    app.explored = new Uint8Array(map.width * map.height);
    if (fit) requestAnimationFrame(() => phone.on ? phone.frame() : board.frameFighters());
  }
  // Ambient changes redraw in place without resetting explored fog or the view.
  if (map.ambient?.time_of_day !== board.map?.ambient?.time_of_day) board.setMap(map);
  // What hides sight: the map's walls and screens, and the walls fighters have raised,
  // rebuilt when the map changes or a wall rises, falls or has a fighter step into or out of it.
  const owners = new Map((p.actors || []).map(actor => [actor.entity_id, actor]));
  const walls = wallSightCells(p.zones || [], {occupied: (p.actors || []).filter(actor => actor.active && actor.position).map(actor => actor.position),
    hostile: zone => { const owner = owners.get(zone.owner_id); return !owner || teamIndex(owner) === 1; }});
  const opaqueKey = JSON.stringify([key, walls]);
  if (opaqueKey !== app.opaqueKey) {
    app.opaqueKey = opaqueKey;
    app.opaque = opacityGrid(map.width, map.height, [map.cells.blocked, map.cells.sight], map.centerlineCells);
    for (const [x,y] of walls) app.opaque[y * map.width + x] = 1;
  }
  // When your fighter's turn starts, show it in the inspector; otherwise keep the owner's selection.
  if (p.current_actor_id !== app.lastCurrent) {
    app.lastCurrent = p.current_actor_id;
    app.pendingTurnSelection = null;
    // Chosen-token perception follows only actual clicks, not an automatic turn
    // selection. The normal action/inspector selection still follows turns.
    if (app.fog !== "selected") {
      if (app.menu || app.selected.size === 0) { app.selected.clear(); app.selected.add(p.current_actor_id); }
      else if (state.menu_pending) app.pendingTurnSelection = p.current_actor_id;
    }
  } else if (app.pendingTurnSelection === p.current_actor_id && (app.menu || !state.menu_pending)) {
    // The committed snapshot can precede this human's menu. Complete its turn
    // selection once choices arrive, unless a deliberate token click cancelled
    // it during loading. AI turns and chosen-token perception keep their selection.
    app.pendingTurnSelection = null;
    if (app.menu && app.fog !== "selected") { app.selected.clear(); app.selected.add(p.current_actor_id); }
  }
  // Zones first: the fog-memory snapshot taken inside renderTokens() reads the board's current zone index.
  renderZones();
  renderTokens();
  if (app.fogMemoryInputs) board.setRemembered(rememberFog(...app.fogMemoryInputs));
  renderInitiative();
  renderInspector();
  renderActionBar();
  phone.update();
  showThinking();
  renderItemsPanel();  // the Items panel follows the fight (it closes when it isn't your fighter's turn)
  scheduleAutoPlay();
  renderHighlights({tokens: false});
  broadcastActors();
  renderPip();
  maybeOpenFightSummary();
  scheduleSeatPoll();
  if (state.menu_pending && isManualActor(actorById(p.current_actor_id))
      && actorById(p.current_actor_id)?.active !== false) requestDeferredMenu();
}

let deferredMenuRead = null;
function requestDeferredMenu(state = app.state) {
  // Only choices wait for this read. The committed tokens/feed are already
  // visible, and render cleared the previous candidate/decision binding.
  // `state` lets a committer start the read before render replaces app.state.
  const stateVersion = state?.menu_pending?.state_version;
  if (deferredMenuRead?.matchId === app.matchId && deferredMenuRead.stateVersion === stateVersion)
    return deferredMenuRead.promise;
  const read = {matchId: app.matchId, stateVersion};
  const cancellation = new Promise(resolve => {
    read.stop = () => {
      read.cancelled = true;
      // Release ownership now, not when the abandoned transport eventually settles.
      if (deferredMenuRead === read) deferredMenuRead = null;
      resolve();
    };
  });
  // Deferred state reads also run during AI/model turns. Only a manual
  // player waiting for their menu has choices to cancel here.
  const current = state?.presentation?.actors?.find(actor => actor.entity_id === state.presentation.current_actor_id);
  read.loadingHint = !!state?.menu_pending && !app.menu && current
    && isManualActor(current) && playsHere(current) && current.active !== false;
  if (read.loadingHint) hint("Loading your turn choices…", () => cancelAbilityChoice());
  const matchId = app.matchId, fog = app.fog;
  const request = ++refreshSequence;
  const isCurrent = () => !read.cancelled && request === refreshSequence && app.matchId === matchId && app.fog === fog;
  read.promise = Promise.race([(async () => {
    try {
      const fetched = await readTableState(matchId, fog, true);
      if (!isCurrent() || !fetched) return;
      // The committer already holds its events; the fetch overlaps their
      // playback and this apply waits for that queued playback to finish.
      await app.eventPlayback?.catch(() => {});
      if (!isCurrent()) return;
      // A seat runner may have acted while playback ran, leaving fetched
      // ahead of the played cursor. Play that tail before render advances
      // the cursor past it (the same prefix cap pollTable uses).
      if (fetched.last_sequence > app.lastSequence) {
        const events = await api(`/api/tabletop/matches/${enc(matchId)}/events?after=${app.lastSequence}`);
        if (!isCurrent()) return;
        const complete = await eventsThroughState(events, fetched, matchId);
        if (!isCurrent()) return;
        const prefix = (complete.events || []).filter(row => row.event_sequence <= fetched.last_sequence);
        const rolls = new Set(prefix.map(row => row.roll_id).filter(Boolean));
        await playEvents({...complete, events: prefix,
          dice: (complete.dice || []).filter(roll => rolls.has(roll.roll_id)),
          last_sequence: fetched.last_sequence});
        if (!isCurrent()) return;
      }
      if (app.waitingReaction?.changed(fetched)) app.waitingReaction.stop(fetched);
      render(fetched);
      resumeServerPrompt(fetched);
    } catch (error) {
      if (isCurrent() && !await handleUnavailableFight(error, matchId)) toast(error.message, true);
    }
  })(), cancellation]).finally(() => {
    if (deferredMenuRead === read) {
      deferredMenuRead = null;
      if (read.loadingHint && !app.abilityChoice && !app.targeting && !app.mapPick && !app.listPick && !app.waitingReaction) hint(null);
    }
  });
  deferredMenuRead = read;
  return read.promise;
}

// The creatures whose perception the chosen Fog view shows (fog_view.js): this
// screen's chosen fighters, their allies, or explicitly chosen tokens.
// Shared perception follows the bound fighters' sides without granting ownership.
function fogAudience() {
  const view = currentViewer();
  if (view.status !== "player" || !view.ready) return [];
  const rows = actors();
  const owned = rows.filter(view.isOwned);
  if (app.fog === "team") {
    const shared = new Map();
    for (const team of view.teams) for (const actor of fogViewers("team", rows, {owned, team})) shared.set(actor.entity_id, actor);
    return [...shared.values()];
  }
  return fogViewers(app.fog, rows, {owned, selected: app.selected});
}

// Roof occupancy is independent of whose eyes the Fog picker shows. Consume the same
// displayed positions as tokens, but only active, present, positioned owned creatures.
// isOwnedActor resolves this tab's confirmed fighters and their owner chains.
function roofAudience(displayedActors = actors()) {
  return displayedActors.filter(actor => actor && actor.active !== false && actor.position
    && !offMap(actor) && isOwnedActor(actor));
}

function visibility() {
  if (isGMView()) return null;
  const map = board.map;
  if (!map) return new Uint8Array(0);
  const count = map.width * map.height;
  if (!app.explored || app.explored.length !== count) app.explored = new Uint8Array(count);
  app.savedExplored = new Uint8Array(count);
  if (!app.state) return new Uint8Array(count);
  for (const index of Object.keys(rememberedCells().cells)) {
    app.explored[Number(index)] = 1;
    app.savedExplored[Number(index)] = 1;
  }
  const viewers = fogAudience();
  if (!viewers.length) return new Uint8Array(count);
  // The service applies grid LOS, obscurement, directional rules, conditions and senses.
  // The browser only unions each chosen viewer's already-decided perception.
  const perception = app.state.fog_perception || {};
  const seen = perceivedCells(map.width, map.height, viewers, perception);
  for (let index = 0; index < seen.length; index += 1) if (seen[index]) app.explored[index] = 1;
  return seen;
}

// The saved remembered-fog record for this viewer and map (fog_memory.js), read once per page state.
function rememberedCells() {
  if (!app.matchId) return emptyMemory();
  const width = board.map.width;
  const key = memoryKey(app.matchId, `${viewerStore.viewId}:${app.fog}`, width, board.map.height);
  return fogMemoryStore.read(key);
}

// ?fogSquares=1 is a local visual diagnostic for the pre-polygon square mask.
function squareFogDebug() {
  return new URLSearchParams(location.search).get("fogSquares") === "1";
}

// Loading a fight rewrites the address bar to the canonical match address. Local
// visual diagnostics are kept across that rewrite, or ?fogSquares=1 would silently
// stop working on the first refresh.
function tabletopUrl(matchId, viewId = viewerStore.viewId) {
  return `/tabletop?match=${enc(matchId)}&view=${enc(viewId)}${squareFogDebug() ? "&fogSquares=1" : ""}`;
}

function fogGeometry(seen) {
  // Only GM view may use live blocker sources without a perception mask.
  if ((!seen && !isGMView()) || !app.state) return {polygons: []};
  const map = board.map, p = presentation();
  const viewers = fogAudience().filter(actor => actor.position)
    .map(actor => ({entity_id: actor.entity_id, team_index: actor.team_index, altitude_ft: actor.altitude_ft,
      footprint: actor.footprint, position: {
      x: actor.position.x + (actor.footprint?.width_cells || 1) / 2,
      y: actor.position.y + (actor.footprint?.height_cells || 1) / 2,
      z: actor.position.z ?? 0,
    }}));
  const treeKeys = new Set(map.trees.flatMap(treeCells).map(([x, y]) => `${x},${y}`));
  const wallKeys = new Set();
  const walls = map.walls.map(wall => {
    const cells = [...placedWallCells(wall, map.width, map.height, [], map.walls)].map(index => [index % map.width, Math.floor(index / map.width)]);
    cells.forEach(([x, y]) => wallKeys.add(`${x},${y}`));
    return {...wall, occluder: app.state.terrain_occlusion_policy === 'cross-v1' ? wall.occluder : 'cell', cells};
  });
  // Physical walls already have authoritative bound geometry, including
  // occupied-cell exemptions. Only obscures-only walls need a supplement.
  const zoneRows = Object.values(p.zones || {});
  const dynamicZones = app.state.fog_geometry?.lines ? zoneRows.filter(zone =>
    !zone?.trigger_profile?.wall?.blocks_movement && !zone?.trigger_profile?.wall?.blocks_sight) : zoneRows;
  const dynamicCells = wallSightCells(dynamicZones, {occupied: [], hostile: () => true});
  const owners = new Map((p.actors || []).map(actor => [actor.entity_id, actor]));
  const viewerCells = viewers.map(viewer => wallSightCells(dynamicZones, {occupied: [],
    hostile: zone => { const owner = owners.get(zone.owner_id);
      return !owner || Number(owner.team_index ?? 0) !== Number(viewer.team_index ?? 0); }}));
  const blockedCells = [...map.cells.blocked, ...map.cells.sight]
    .filter(cell => { const x = Array.isArray(cell) ? cell[0] : cell.x, y = Array.isArray(cell) ? cell[1] : cell.y;
      return !wallKeys.has(`${x},${y}`) && !treeKeys.has(`${x},${y}`); });
  const objects = (app.state.objects || []).filter(row => row.hp > 0);
  const bound = app.state.fog_geometry;
  const key = JSON.stringify([bound, walls, map.trees, objects, blockedCells, dynamicCells, map.centerlineCells,
    map.width, map.height]);
  if (key !== app.fogGeometryKey) {
    app.fogGeometryKey = key;
    const centerlineCells=bound?.lines ? (bound.volumes || []).filter(r=>r.mode==='centerline' && r.bottom_ft<=0 && (r.top_ft==null || r.top_ft>0)).map(r=>[r.x,r.y]) : map.centerlineCells;
    app.fogBlockerGeometry = {walls, trees: map.trees, objects, blockedCells, dynamicCells, sources:bound?.lines, centerlineCells, width: map.width, height: map.height};
    app.fogEyes = new Map();
  }
  // What each viewer sees is kept until it moves or the scenery or the light changes.
  const eyes = new Map(viewers.map((viewer, index) => {
    const dark = darkStretches(app.state.light?.[viewer.entity_id],
      perceivedCells(map.width, map.height, [viewer], app.state.fog_perception), map.width, map.height);
    const eye = JSON.stringify([viewer, viewerCells[index], dark]);
    return [eye, app.fogEyes.get(eye) || (bound && viewerEye(viewer) > 0
      ? altitudeVisibilityPolygons([viewer], bound, map.width, map.height)
      : visibilityPolygons([viewer], blockerSegments({...app.fogBlockerGeometry,dynamicCells:viewerCells[index]}), map.width, map.height))
      .map(polygon => dark.length ? {...polygon, covered: [...(polygon.covered || []), ...dark]} : polygon)];
  }));
  if (eyes.size !== app.fogEyes.size || [...eyes.keys()].some(eye => !app.fogEyes.has(eye))) app.fogPolygons = [...eyes.values()].flat();
  app.fogEyes = eyes;
  // ?fogSquares=1 is a local visual diagnostic for the pre-polygon square mask.
  const marks = {blockerGeometry:app.fogBlockerGeometry, blockerHeights:app.state.fog_geometry};
  return squareFogDebug()
    ? {squareFog: true,...marks} : {polygons: app.fogPolygons,...marks};
}

// Remembered fog (fog_memory.js): snapshot what each viewer perceives on the squares they see now,
// and return the greyed copies of squares they saw earlier. GM view and fog-off return nothing.
// A snapshot holds only what was perceived on that square: its terrain and zones as the board showed them,
// and the enemies and objects the viewers could see there.
function rememberFog(seen, displayedActors, perceivedObjectIds) {
  if (!seen || isGMView() || !app.matchId || !app.state) return null;
  const width = board.map.width;
  const key = memoryKey(app.matchId, `${viewerStore.viewId}:${app.fog}`, width, board.map.height);
  const memory = rememberedCells();
  if (!fogMemoryStore.ready(key)) return null;
  const enemies = displayedActors.filter(actor => !isOwnedActor(actor) && !unseenByViewers(actor));
  const objects = (app.state.objects || []).filter(row => perceivedObjectIds?.has(row.id));
  const next = recordSeen(memory, seen, index => {
    const x = index % width, y = Math.floor(index / width);
    return {
      zones: board.zonesAt(x, y),
      blockers: board.blockersAt(x, y),
      tokens: enemies.filter(actor => Math.floor(actor.position.x) === x && Math.floor(actor.position.y) === y)
        .map(actor => ({id: actor.entity_id, name: actor.display_name, label: initials(actor.display_name),
          color: TEAM_HEX[teamIndex(actor)] || TEAM_HEX[0], image: tokenImage(actor), x, y})),
      objects: objects.filter(row => row.x === x && row.y === y).map(row => {
        const thing = board.thingAt(row.id);   // its picture as it was seen: turned, open, in its place
        return {id: row.id, name: row.name, kind: row.kind, floor: row.floor, hp: row.hp, x, y, ...(thing ? {thing} : {})};
      }),
    };
  }, {visibleTokenIds: displayedActors.filter(actor => !unseenByViewers(actor)).map(actor => actor.entity_id),
    // Ids the service confirmed are in this fight, plus the creatures the viewer sees now. Without a confirmation
    // (no snapshot recorded yet) nothing is purged by identity.
    validTokenIds: app.state.remembered_in_match
      ? new Set([...app.state.remembered_in_match, ...displayedActors.filter(actor => !unseenByViewers(actor)).map(actor => actor.entity_id)])
      : null,
    // Names come only from creatures the viewer sees right now. The full roster also names creatures outside sight,
    // and using it would rewrite an unseen creature's remembered alias with its real name (a leak).
    rosterNames: new Map(displayedActors.filter(actor => !unseenByViewers(actor)).map(actor => [actor.entity_id,
      {name: actor.display_name, label: initials(actor.display_name)}]))});
  app.fogMemory = {key, memory: next};
  fogMemoryStore.save(key, next);
  const rememberedIds = new Set();
  for (const cell of Object.values(next.cells)) for (const token of cell.tokens || []) if (token.id) rememberedIds.add(token.id);
  try { preferenceStorage?.setItem(tokenIdsKey(app.matchId, app.fog), JSON.stringify([...rememberedIds].slice(0, 400))); }
  catch { /* optional: the next read then asks for nothing and purges nothing by identity */ }
  const ghosts = ghostCells(next, seen);
  return {cells: next.cells, ghosts};
}

// Invisible or Hidden: with fog on, a fighter off the viewing side is left off the map unless one of the
// viewers perceives it according to the server's shared perception result.
function viewerIds() {
  if (isGMView()) return null;
  return new Set(fogAudience().map(actor => actor.entity_id));
}

function unseenByViewers(actor) {
  const viewers = viewerIds();
  if (viewers === null) return false;
  // The shared vision helper's legacy empty-list behavior is permissive. A
  // player with no effective viewer must hide every creature, including tokens
  // drawn above the fog canvas.
  if (!viewers.size) return true;
  const selected = actors().filter(row => viewers?.has(row.entity_id));
  return tokenHiddenByFog(actor, selected, app.state?.fog_perception || {}, true);
}

// Initials, numbered when two fighters share them (Lian Feng / Lingyue Frostveil -> LF1, LF2).
function tokenLabels() {
  const counts = new Map(), seen = new Map(), labels = new Map();
  for (const actor of actors()) counts.set(initials(actor.display_name), (counts.get(initials(actor.display_name)) || 0) + 1);
  for (const actor of actors()) {
    const base = initials(actor.display_name);
    if (counts.get(base) > 1) { seen.set(base, (seen.get(base) || 0) + 1); labels.set(actor.entity_id, `${base}${seen.get(base)}`); }
    else labels.set(actor.entity_id, base);
  }
  return labels;
}

// Use the projected creature footprint, with a smaller rider centred over its mount.
// This geometry also anchors target outlines to the creature the player chose.
function tokenGeometry(actor, displayedActors = actors()) {
  const bond = (actor.conditions || []).find(row => row.condition_id === "condition:typed.mounted" && row.source_actor_id);
  const mount = bond && displayedActors.find(row => row.entity_id === bond.source_actor_id);
  const width = actor.footprint?.width_cells || 1, height = actor.footprint?.height_cells || 1;
  const scale = mount ? 0.8 : 1;
  return {width, height, scale, ridingOn: mount?.entity_id || null,
    offsetX: mount ? mount.position.x + ((mount.footprint?.width_cells || 1) - width * scale) / 2 - actor.position.x : 0,
    offsetY: mount ? mount.position.y + ((mount.footprint?.height_cells || 1) - height * scale) / 2 - actor.position.y : 0};
}

function renderTokens() {
  reconcileViewerIdentity();
  const p = presentation();
  if (!p) return;
  const labels = tokenLabels();
  const seen = visibility();
  const width = board.map.width;
  const targetable = new Set(app.targeting ? app.targeting.byTarget.keys() : []);
  // The request rolls back while waiting for an answer. Show its pause snapshot without
  // changing committed state; mounted offsets must use the same temporary positions.
  const displayedActors = actors().map(actor => {
    const move = app.movePositions?.get(actor.entity_id);
    if (move && app.state.last_sequence >= move.sequence) app.movePositions.delete(actor.entity_id);
    const position = app.mapPick?.positions?.get(actor.entity_id)
      || (app.movePositions?.get(actor.entity_id)?.position);
    return position ? {...actor, position} : actor;
  }).filter(actor => actor.position);
  const objectPerceived = seen ? perceivedObjects(fogAudience(), app.state.fog_perception, app.state.objects) : null;
  board.setTokens(displayedActors.map(actor => {
    const geometry = tokenGeometry(actor, displayedActors);
    const hiddenByFog = unseenByViewers(actor);
    return {
      // Presentation positions may contain only x/y; altitude_ft supplies their height.
      // Explicit event/placement z still wins while showing a temporary position.
      id: actor.entity_id, x: actor.position.x, y: actor.position.y, z: actor.position.z ?? heightFeet(actor) / 5, name: actor.display_name, label: labels.get(actor.entity_id),
      altitudeFt: heightFeet(actor), flightDetail: flightText({...actor, altitude_ft: heightFeet(actor)}, board.map),
      equipmentText: actor.equipment_state ? `Left hand: ${actor.equipment_state.left_hand} · Right hand: ${actor.equipment_state.right_hand} · Worn: ${actor.equipment_state.worn.join(", ") || "nothing"}` : "",
      fly_speed_ft: actor.fly_speed_ft, hover: actor.hover,
      movementSummary: !app.targeting && app.state?.menu?.movement_explanation?.summary?.actor_id === actor.entity_id
        ? app.state.menu.movement_explanation.summary : null,
      color: TEAM_HEX[teamIndex(actor)] || TEAM_HEX[0], hp: actor.hit_points.current, maxHp: actor.hit_points.maximum,
      current: actor.entity_id === p.current_actor_id && !p.terminal, selected: app.selected.has(actor.entity_id),
      targetable: targetable.has(actor.entity_id), down: !actor.active, hidden: hiddenByFog, yours: isOwnedActor(actor),
      ...tokenSensePresentation(actor, fogAudience(), app.state?.fog_perception || {}, !isGMView()),
      lifeStatus: actor.soul ? soulWord(actor.soul) : actor.life_status_text || "", summoned: Boolean(actor.summon_status),
      unseen: (actor.conditions || []).some(row => ["condition:typed.invisible", "condition:typed.hidden"].includes(row.condition_id)),
      badge: actor.life_status_text === "Dead" ? "Dead" : actor.life_state === "DYING" ? "Dying" : actor.life_state === "STABLE" ? "Stable" : actor.life_state === "CONSCIOUS" ? "Conscious at 0 HP" : "",
      size: geometry.width, height: geometry.height, scale: geometry.scale,
      ridingOn: geometry.ridingOn, offsetX: geometry.offsetX, offsetY: geometry.offsetY,
      // Its conditions, shown on hover and marked on the token.
      conditions: hiddenByFog || actor.life_status_text === "Dead" ? [] : (actor.conditions || []).filter(shownCondition).map(row => ({
        name: row.display_name || "Condition",
        stacks: row.stacks || 1, until: row.expires_on || null, player_card: row.hover?.player_card, text: conditionText(row, conditionInfo.rows), tone: conditionTone(row)}))
        .concat((actor.roll_effects || []).map(text => ({name: "Roll effect", text, stacks: 1}))),
      temp: actor.hit_points.temporary || 0,
      // Its circle token (combat/portraits.py), else a token image the fight carries.
      image: tokenImage(actor),
      eye: app.state.trial?.eyes[actor.entity_id],
      kneeling: actor.conditions?.some(c => c.display_name === "Kneeling"),
      dao: actor.dao_image, painting: actor.dao_picture, spirit: actor.dao_spirit, soul: actor.soul && !actor.soul.outcome,
      // A fighter that sheds light ({radius_ft, color, level}, e.g. a Ghost Lantern) glows on the floor.
      light: actor.light || null,
    };
  }).concat((app.state.items || []).map(item => ({
    // A weapon knocked away by a Disarm, lying where it fell until its owner picks it up.
    // (A formation array's Eye, Node or Anchor is drawn the same way, with its own symbol and colour.)
    id: item.id, x: item.x, y: item.y, name: item.name, label: item.label || "⚔", item: true, color: item.color || "#9aa3ad", hp: 1, maxHp: 1,
    hidden: Boolean(seen && !seen[item.y * width + item.x]),
  }))).concat(tableObjectTokens(app.state.objects, targetable, app.state.presentation.battlefield.blocked_cells || [], seen, width, String(app.state.map?.background?.seed ?? app.state.map?.map_id ?? ""), objectPerceived)));
  board.setRoofView({viewers: roofAudience(displayedActors),
    gm: isGMView(), enabled: !isGMView() || !$("#ttRoofs")?.classList.contains('is-off'), seen});
  board.setFog(seen, app.explored, fogGeometry(seen), app.savedExplored);
  // The map's own lights; a creature's or an area's light ({radius_ft, color, level}) the board takes from its row.
  const lightSources = app.state.map?.lights || [];
  const lightViewers = fogAudience();
  const lightPayloads = app.state.light || {};
  // Shared view combines the selected viewers' own fields (order-independent). GM view has no viewer, so it shows no
  // creature's field: a borrowed first-actor field would light the GM's Dark squares for a Darkvision creature.
  const lightPayload = isGMView() ? null : combineLightPayloads(lightViewers.map(viewer => lightPayloads[viewer.entity_id ?? viewer.id]));
  board.setLight(lightPayload, seen, {sources: lightSources});
  app.fogMemoryInputs = [seen, displayedActors, objectPerceived];  // snapshot taken by refresh after zones and tokens
  // This is the only release of the HTML's initial cover, after tokens, fog and
  // roofs all reflect the same validated identity in this synchronous render.
  document.body.classList.toggle("is-viewer-pending", !currentViewer().ready);
}

// Lasting zones: each drawn with its own material, haze, darkness or light,
// edged in its owner's team colour.  The engine decides what a zone does; this only shows it.
function renderZones() {
  const p = presentation();
  const everyone = p?.actors || [];  // including summons off the map: a zone outlives its caster's position
  board.setZones(p?.zones || [], {
    round: p?.round_number ?? 0,
    teamOf: ownerId => {
      const owner = everyone.find(actor => actor.entity_id === ownerId);
      return owner ? {color: TEAM_HEX[teamIndex(owner)] || TEAM_HEX[0], owner: owner.display_name, foe: teamIndex(owner) === 1} : null;
    },
  });
}

// A creature's token art: its circle portrait (combat/portraits.py), else an image the fight carries.
function tokenImage(actor) {
  return (app.state.tokens || {})[actor.entity_id] || (actor.visual && actor.visual.kind === "image" ? actor.visual.public_url : null);
}

// The face of a creature: its token art when it has one, else its initials, ringed in its team colour.
function faceOf(actor, face = h("span", {class: "tt-face"})) {
  const image = tokenImage(actor);
  face.style.setProperty("--team", TEAM_COLORS[teamIndex(actor)] || TEAM_COLORS[0]);
  // Anima can finish after the turn strip and the inspector are already on screen.
  if (face.portrait !== image) {
    face.portrait = image;
    const letters = initials(actor.display_name);
    face.replaceChildren(image ? h("img", {src: image, alt: "", onerror: event => event.target.replaceWith(letters)}) : letters);
  }
  return face;
}

const soulWord = ({outcome, holder, turns_left}) => outcome ? "Soul " + outcome : holder ? "Soul held"
  : `Fleeing soul · ${turns_left} turn${turns_left === 1 ? "" : "s"} left`;
const lifeWord = actor => ({DYING: "Dying", CONSCIOUS: "Conscious at 0 HP"})[actor.life_state] || (actor.life_state ? "Stable" : "");

// One chip for each creature, drawn once: a redraw changes only its numbers, so the meter glides and the light of a new turn
// crosses the strip once. Creatures without a place of their own in the order (a mount, a summon) stand after it.
function chipFor(actor) {
  const id = actor.entity_id;
  if (!app.chips.has(id)) {
    const chip = {numbers: h("small"), meter: h("i"), face: h("span", {class: "tt-face"})};
    chip.button = h("button", {type: "button", onclick: () => { selectActor(id); if (phone.on) return phone.aim(id); const {x, y} = actorById(id).position; board.centerOn(x, y); }},
      chip.face, h("span", null, h("b", null, actor.display_name), chip.numbers, h("span", {class: "meter", "aria-hidden": "true"}, chip.meter)));
    chip.node = h("li", null, chip.button);
    app.chips.set(id, chip);
  }
  return app.chips.get(id);
}

function renderInitiative() {
  const p = presentation(), order = p.initiative_order || [];
  const rows = [...order, ...(p.teams || []).flatMap(team => team.actor_ids).filter(id => !order.includes(id))].map(actorById).filter(Boolean);
  const chips = rows.map(actor => {
    const chip = chipFor(actor), {current, maximum} = actor.hit_points, now = !p.terminal && actor.entity_id === p.current_actor_id;
    put(chip.numbers, actor.soul ? soulWord(actor.soul) : [`HP ${current}`, lifeWord(actor)].filter(Boolean).join(" · "));
    faceOf(actor, chip.face);
    chip.meter.style.setProperty("--fill", maximum ? Math.min(1, current / maximum) : 0);
    chip.node.className = `${now ? "is-current" : ""} ${actor.active ? "" : "is-down"}`;
    chip.button.setAttribute("aria-current", String(now));
    chip.button.dataset.tip = [actor.initiative == null ? "" : `Initiative ${actor.initiative}`, actor.team_display_name, `Played by ${playedBy(actor)}`].filter(Boolean).join(" · ");
    return chip.node;
  });
  const list = $("#ttInitiative");
  if (chips.length !== list.children.length || chips.some((node, i) => node !== list.children[i])) list.replaceChildren(...chips);
  if (app.chipShown !== (app.chipShown = p.current_actor_id)) app.chips.get(p.current_actor_id)?.node.scrollIntoView({block: "nearest", inline: "nearest"});
}

function movementLeft(actor) {
  const walking = actor.walking_distance_remaining_ft == null ? `${actor.movement_remaining_ft} ft` :
    `Crawl up to ${actor.walking_distance_remaining_ft} ft (${actor.movement_remaining_ft} ft movement)`;
  return walking + (actor.fly_speed_ft ? ` · fly up to ${actor.flying_movement_remaining_ft} ft` : "");
}

// Whose sheet the panel shows: whichever of your fighters acts now; on another turn the last one; with none of your own, whoever acts.
function panelActor() {
  const current = actorById(presentation()?.current_actor_id);
  if (app.menu) return actorById(app.menu.actor_id);
  const own = isOwnedActor(current) ? [current] : actors().filter(isOwnedActor);
  return own.find(actor => actor.entity_id === app.panelId) || own[0] || current;
}

function renderInspector() {
  renderInformation($("#ttInformation"), app.state,
    currentViewer().status === "player" && currentViewer().ready ? actors().filter(isOwnedActor) : [], () => board.fit());
  const mine = panelActor(), picked = app.picked !== mine?.entity_id && actorById(app.picked);
  app.panelId = mine?.entity_id;
  showCreature("panel", mine, $("#ttFighter"), $("#ttFighterState"));
  showCreature("picked", picked, $("#ttInspector"), $("#ttInspector"));
  $("#ttInspector").hidden = !picked;
}

// A creature's name plate and state, as on its sheet, and what this screen can change about it. Drawn once for a creature and
// updated; `plate` and `body` are where the two halves go.
function showCreature(place, actor, plate, body) {
  if (!actor) { delete app.shown[place]; plate.replaceChildren(); body.replaceChildren(); return; }
  const id = actor.entity_id, sheet = loadedSheet(id) || NO_SHEET, primary = Boolean(actor.primary_combatant);
  let shown = app.shown[place];
  if (shown?.id !== id || shown.sheet !== sheet || shown.team !== actor.team_id) {
    const button = (name, label, attrs) => h("button", {type: "button", class: "icon-btn", "aria-label": label, title: label, ...attrs}, icon(name));
    const vitals = createVitals(sheet, row => void pressButton(row, id)), pips = place === "picked" ? createPips() : null;
    const controls = h("div");
    shown = app.shown[place] = {id, sheet, team: actor.team_id, vitals, pips, controls, face: h("span", {class: "tt-face"}), name: h("p"), rest: h("div")};
    plate.replaceChildren(...[h("div", {class: "tt-plate-head"}, shown.face, h("h2", null, actor.display_name), shown.name,
      h("div", {class: "tt-plate-tools"}, primary && button("person", "Who plays this fighter, and on which side", {popovertarget: `ttWho-${place}`}),
        primary && projectOf(id) && button("sheet", "Open the full sheet", {onclick: () => openSheetFor(id)}),
        place === "picked" && button("close", "Close", {"data-opens": "", onclick: () => { app.picked = null; renderInspector(); }}))), vitals.numbers,
      place === "panel" && h("button", {type: "button", class: "tt-phone tt-plate-more", "data-opens": "you", "aria-expanded": "false", "aria-label": `More about ${actor.display_name}`}),
      primary && h("div", {class: "tt-menu tt-who", id: `ttWho-${place}`, popover: "auto"}, h("h2", null, `Who plays ${actor.display_name}`), controls)].filter(Boolean));
    const parts = [pips?.node, vitals.state, shown.rest].filter(Boolean);
    if (plate === body) body.append(...parts); else body.replaceChildren(...parts);
  }
  faceOf(actor, shown.face);
  const {vitals, pips, rest, controls} = shown, live = liveOf(actor);
  vitals.update(live);
  pips?.update(live);
  const seat = modelOwner(app.seatStatus, actor);
  if (place === "picked") put(shown.name, `${actor.team_display_name ? `${actor.team_display_name}, played` : "Played"} by ${playedBy(actor)}`);
  rest.innerHTML = `
    ${concentrationCard(actor, !unseenByViewers(actor))}
    ${actor.death_saves ? `<p>Death saving throws: ${actor.death_saves.ok} successes, ${actor.death_saves.bad} failures (3 successes: Stable; 3 failures: dies).</p>` : ""}
    ${(actor.roll_effects || []).map(text => `<p>${escapeHtml(text)}</p>`).join("")}
    ${(app.state?.private_information?.[id] || []).map(row => `<p><strong>${escapeHtml(row.title || "Private reading")}</strong>: ${escapeHtml(row.text || "")}</p>`).join("")}`;
  if (!primary) return;
  const over = Boolean(presentation().terminal);
  // Buttons, not a dropdown: a focused <select> changed on a mouse-wheel turn or a typed "a" and handed a played
  // character to the AI. Only a click on the other button changes who plays.
  const current = seat ? "MODEL" : actor.controller === "SUGGESTED" ? "SUGGESTED" : controlOf(app.seatStatus, id, isManualActor(actor));
  const drawn = JSON.stringify([current, actor.team_index, over, app.providers]);
  if (shown.drawn === drawn) return;
  shown.drawn = drawn;
  controls.innerHTML = playedByHtml(app.providers);
  for (const control of controls.querySelectorAll("[data-control]")) {
    const mine = control.dataset.control === current;
    control.setAttribute("aria-pressed", String(mine));
    control.disabled = over;
    control.addEventListener("click", () => {
      if (control.dataset.control === "MODEL") openSeatPicker(id);
      else if (!mine) setControl(id, control.dataset.control);
    });
  }
  controls.append(h("h2", null, "On which side"), h("span", {class: "tt-control", role: "group", "aria-label": "Side"}, SIDES.map(([team, name], index) =>
    h("button", {type: "button", class: "tt-tool", "aria-pressed": String(index === actor.team_index), disabled: over,
      onclick: () => index !== actorById(id).team_index && changeSide(id, team)}, name))));
}

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, char => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[char]));
}

// ------------------------------------------------------------------ action bar
// The sheet of a character, asked for once; the panels are drawn again when it arrives.
function sheetFor(actorId) {
  const project = projectOf(actorId);
  if (!project) return NO_SHEET;
  if (!app.sheets.has(project)) {
    const entry = {};
    entry.read = api(`/api/tabletop/characters/${enc(project)}/sheet`).catch(() => NO_SHEET).then(sheet => {
      entry.sheet = sheet;
      if (app.state) { renderInspector(); renderActionBar(); broadcastActors(); }
      return sheet;
    });
    app.sheets.set(project, entry);
  }
  return app.sheets.get(project).read;
}

// The sheet if it is here; if not, it is on its way.
function loadedSheet(actorId) {
  const sheet = sheetFor(actorId);
  return sheet === NO_SHEET ? sheet : app.sheets.get(projectOf(actorId)).sheet;
}

const liveOf = actor => liveActor(actor, {state: app.state, matchId: app.matchId, manual: isManualActor(actor),
  sheet: projectOf(actor.entity_id) ? app.sheets.get(projectOf(actor.entity_id))?.sheet : NO_SHEET, pendingChoice: app.pendingChoice || otherQuestion(), conditionInfo: conditionInfo.rows,
  draft: app.optionDraft?.actorId === actor.entity_id && app.optionDraft.matches(app.menu, app.matchId) ? app.optionDraft : null});

// The end-of-fight summary: every fighter's recorded damage, healing, hits, saves and costs (fight-summary.js).
function openFightSummary() {
  const p = presentation();
  const dialog = $("#ttSummary");
  if (!p || !dialog || !currentViewer().ready) return false;
  $("#ttSummaryBody").innerHTML = fightSummaryHtml(app.state?.summary, fightSummaryOptions(p));
  if (!dialog.open) dialog.showModal();
  return true;
}

function fightSummaryOptions(p) {
  const teamOf = id => (p.teams || []).find(team => team.team_id === id);
  const result = p.terminal_result || {};
  return {
    // Every actor, including summons that have left the map, so a departed summon keeps its name and portrait.
    nameOf: id => (p.actors || []).find(actor => actor.entity_id === id)?.display_name,
    imageOf: id => { const actor = (p.actors || []).find(row => row.entity_id === id); return actor ? tokenImage(actor) : null; },
    initials, teamName: id => teamOf(id)?.display_name || "Team",
    teamColor: id => TEAM_COLORS[teamOf(id)?.team_index ?? 0],
    winner: result.winning_team_id || null, reason: result.reason,
  };
}

// The fight can finish on any refresh path (a poll, a seat poll, an action's
// committed state). Try here on every render so the summary opens the moment the
// end reaches the table; a render that cannot open it (the view is not ready yet)
// leaves the once-per-fight mark unset and the next render retries.
function maybeOpenFightSummary() {
  const p = presentation();
  if (!p?.terminal || !app.state?.summary) return;
  if (!summaryAutoOpen(app, p.match_id)) return;
  if (!openFightSummary()) app.summaryShownFor = null;
}

// ------------------------------------------------------------------ model seats (seats.js)
// Who plays a fighter, as it stands after "Played by".
const SIDES = [["team:factory", "Your characters"], ["team:opponents", "Opponents"], ["team:neutral", "Neutral"]];
const PLAYERS = {MANUAL: "you", SUGGESTED: "you, with suggestions", LOCAL_AUTO: "the AI"};
function playedBy(actor) {
  const seat = modelOwner(app.seatStatus, actor);
  if (seat) return providerLabel(app.providers, app.seatStatus.seats[seat].provider_id);
  if (actor.controller === "SUGGESTED") return PLAYERS.SUGGESTED;
  if (isManualActor(actor)) return PLAYERS.MANUAL;
  const name = {tactics: "Tactics", daoheart: "Daoheart"}[actor.computer_player];
  return name && isGMView() ? `${name} · Level ${actor.computer_skill}` : PLAYERS.LOCAL_AUTO;
}

// Installed models for the setup "Who plays" menus. A failed fetch keeps the last list and retries (provider-list.js).
const providerList = createProviderList({fetchProviders: () => api("/api/tabletop/providers"), onChange: refreshSetupProviders});
let renderedProviderKey = null;
async function loadProviders() { await providerList.load(); }

// Keeps the open setup screen in step with the model list: menus gain the models when the list arrives, and the note
// "Model list unavailable, retrying…" shows only while no list has loaded yet.
function refreshSetupProviders(state) {
  app.providers = state.providers;
  const key = JSON.stringify(state.providers.map(p => p.id));
  if (key !== renderedProviderKey) {
    renderedProviderKey = key;
    document.querySelectorAll("#ttBuilder [data-setup-control]").forEach(select => refreshSetupControl(select, app.providers));
  }
  const note = document.querySelector("#ttBuilder .tt-providers-note");
  if (note) note.hidden = !state.unavailable;
}

// The fight's seats and whether a model is deciding right now. Cheap and read-only; it also wakes the server's
// runner for a model turn, so a model fighter keeps playing while this table is open.
async function loadSeats(pushed = null) {
  if (!app.matchId) return;
  const matchId = app.matchId, request = ++seatReadSequence;
  const isCurrent = () => app.matchId === matchId && request === seatReadSequence;
  try {
    const status = pushed || await api(`/api/tabletop/matches/${enc(matchId)}/seat-status`);
    if (isCurrent()) {
      app.seatStatus = status;
      if (status.paused || status.status === "ERROR") app.userPaused = true;
      else if (status.running) app.userPaused = false;
      // An idle read must not clear a local stop after an uncertain POST.
      // Only explicit Play, another confirmed run or a human turn resumes it.
      if (status.running) {
        app.playing = true;
        // A tab that discovers another tab's run must take over observing its end.
        scheduleSeatPoll();
      }
    }
  } catch { /* what was last known stays until the next read */ }
}

function modelTurnNow() {
  const p = presentation();
  return Boolean(p && !p.terminal && (modelOwner(app.seatStatus, actorById(p.current_actor_id)) || app.seatStatus?.status === "DECIDING"));
}

// While the server advances a fight with a model seat, refresh on a short timer so its moves (and the built-in AI's
// turns between them) appear without anyone pressing a button. Human menus can be suspended by server reactions,
// so they keep observing too. Busy moments (loading, an action, an open prompt) skip a tick, and a failed
// refresh tries again on the next tick.
function scheduleSeatPoll() {
  clearTimeout(app.seatPoll);
  app.seatPoll = null;
  if (fightStream.open) return;
  const p = presentation();
  if (!serverDriving(app.seatStatus, {terminal: Boolean(p?.terminal)})) return;
  app.seatPoll = setTimeout(async () => {
    try {
      if (!app.busy && !app.automaticRun) {
        await loadSeats();
        if (!app.seatStatus?.running) { app.playing = false; await refresh({observe: true}); }
      }
    } catch { /* the next tick tries again */ }
    finally { scheduleSeatPoll(); }
  }, 1500);
}

// A server-driven turn can stop on this player's own reaction (a model attacks your fighter, you chose Ask me). No
// click of this page owns that request, so open it here. Only an open dialog is de-duplicated: if answering fails,
// the next refresh shows the same outstanding prompt again for an explicit retry (nothing is resubmitted blindly).
// Model-owned prompts never reach the page.
function resumeServerPrompt(state) {
  const pending = state?.pending_action;
  if (!pending?.reaction || app.busy || !currentViewer().ready
      ) return;
  const key = JSON.stringify([pending.method, pending.request, pending.reaction.context]);
  if (app.promptInFlight === key) return;
  app.promptInFlight = key;
  Promise.resolve(resumePendingAction(pending)).catch(() => {}).finally(() => {
    if (app.promptInFlight === key) app.promptInFlight = null;
    scheduleSeatPoll();
  });
}

// The same Play/Pause buttons control both server-owned and browser-owned AI turns.
// Only update the server flag through the session-authorized write endpoint.
async function toggleAIPlayback() {
  if (app.playbackInFlight) return;
  if (!app.playing && !app.seatStatus?.running) {
    app.userPaused = false;
    return play();
  }
  app.playbackInFlight = true;
  const matchId = app.matchId;
  try {
    const status = await api(`/api/tabletop/matches/${enc(matchId)}/playback`, {body: {paused: true}});
    if (app.matchId !== matchId) return;
    app.seatStatus = status;
    app.userPaused = Boolean(status.paused);
    // The observer finishes at the committed Pause boundary.
    if (!app.automaticRun) { app.playing = false; await refresh(); }
  } catch (error) { toast(error.message, true); }
  finally { app.playbackInFlight = false; }
}

function openSeatPicker(actorId) {
  const dialog = $("#ttSeat");
  const actor = actorById(actorId);
  if (!dialog || !actor) return;
  dialog.querySelector("h2").textContent = `Who plays ${actor.display_name}?`;
  const seat = app.seatStatus?.seats?.[actorId];
  const current = seat?.provider_id;
  const providerById = id => (app.providers || []).find(p => p.id === id);
  $("#ttSeatProviders").innerHTML = pickerHtml(app.providers, current);
  // The style follows the picked model's suggestion; a saved override is kept only for that same model.
  const renderStyle = id => {
    $("#ttSeatStyle").innerHTML = styleHtml(providerById(id), id === current ? seat?.style : null);
  };
  renderStyle(dialog.querySelector("input[name=ttSeatProvider]:checked")?.value);
  $("#ttSeatProviders").onchange = event => {
    if (event.target?.name === "ttSeatProvider") renderStyle(event.target.value);
  };
  const apply = dialog.querySelector("[data-seat-apply]");
  apply.disabled = !app.providers.length;
  apply.onclick = async () => {
    const chosen = dialog.querySelector("input[name=ttSeatProvider]:checked")?.value;
    if (!chosen) return;
    const style = styleToSend(providerById(chosen), dialog.querySelector("input[name=ttSeatStyle]:checked")?.value);
    apply.disabled = true;
    try {
      await api(`/api/tabletop/matches/${enc(app.matchId)}/seat`, {body: {actor_id: actorId, control: "MODEL", provider_id: chosen, style}});
      app.playerChanged?.(actorId, MODEL_PREFIX + chosen);
      dialog.close();
      toast(`${actor.display_name} is now played by ${providerLabel(app.providers, chosen)}.`);
      await loadSeats();
      await refresh();
    } catch (error) { toast(error.message, true); apply.disabled = false; }
  };
  if (!dialog.open) dialog.showModal();
}

function renderActionBar() {
  const bar = $("#ttActionBar");
  const p = presentation();
  if (p && !currentViewer().ready) { bar.textContent = "Choose fighters to open your view."; return; }
  if (!p) { bar.innerHTML = `<div class="tt-ab-who"><strong>No fight open</strong><span class="tt-muted">Start one, or open a saved one.</span></div><div class="tt-ab-auto"><button class="tt-tool tt-primary" type="button" data-lobby>Fights</button></div>`; bar.querySelector("[data-lobby]").addEventListener("click", openLobby); return; }
  if (p.terminal) {
    const result = p.terminal_result || {};
    bar.innerHTML = `<div class="tt-ab-who"><strong>Fight over</strong><span class="tt-muted"></span></div><div class="tt-ab-auto"><button class="tt-tool" type="button" data-summary>Fight summary</button><button class="tt-tool tt-primary" type="button" data-lobby>New fight</button></div>`;
    bar.querySelector("[data-summary]").addEventListener("click", openFightSummary);
    // Shown once when a fight ends; the button reopens it.
    maybeOpenFightSummary();
    bar.querySelector(".tt-muted").textContent = `${result.reason || ""} ${result.winning_team_id ? `Winner: ${(p.teams || []).find(team => team.team_id === result.winning_team_id)?.display_name || "Winning team"}` : ""}`;
    const next = bar.querySelector("[data-lobby]");
    const dungeon = app.state.map?.dungeon;
    if (dungeon) {
      next.textContent = "Back to the dungeon";
      next.onclick = () => location.assign(`/tabletop/dungeons?run=${enc(dungeon.id)}`);
    } else next.addEventListener("click", openLobby);
    return;
  }
  const current = actorById(p.current_actor_id);
  const modelSeatOwner = modelOwner(app.seatStatus, current);
  const serverAI = serverDriving(app.seatStatus);
  const halted = app.seatStatus?.status === "ERROR" ? app.seatStatus.text : serverAI && app.seatStatus.paused ? "Paused" : "";
  const aiPlaying = serverAI ? !halted : app.playing;
  const mine = Boolean(app.menu) || isManualActor(current) && !automaticSlot(current) && playsHere(current);
  if (modelSeatOwner) {
    const seat = app.seatStatus.seats[modelSeatOwner];
    bar.innerHTML = `<div class="tt-ab-who"><strong></strong><span class="tt-muted"></span></div>
      <div class="tt-ab-auto"><button class="tt-tool tt-primary" type="button" data-play>${aiPlaying ? "Pause" : "Play AI turns"}</button></div>`;
    bar.querySelector("strong").textContent = current?.display_name || "—";
    bar.querySelector(".tt-muted").textContent = halted || (app.seatStatus.status === "DECIDING"
      ? `is deciding… (played by ${providerLabel(app.providers, seat.provider_id)})`
      : `is played by ${providerLabel(app.providers, seat.provider_id)}`);
    bar.querySelector("[data-play]").addEventListener("click", toggleAIPlayback);
    return;
  }
  if (!mine && isManualActor(current) && !automaticSlot(current)) {
    bar.replaceChildren(h("div", {class: "tt-ab-who"}, h("strong", null, current.display_name), h("span", {class: "tt-muted"}, "is choosing…")),
      h("div", {class: "tt-ab-auto"}, h("button", {type: "button", class: "tt-tool", onclick: () => openViewerPicker()}, "Choose fighters")));
    return;
  }
  if (!mine) {
    bar.innerHTML = `
      <div class="tt-ab-who"><strong></strong><span class="tt-muted">is acting, following their Dao</span></div>
      <div class="tt-ab-auto">
        <button class="tt-tool" type="button" data-step title="Run automatic turns until a player must choose (T)">Run turn</button>
        <button class="tt-tool tt-primary" type="button" data-play>${aiPlaying ? "Pause" : "Play AI turns"}</button>
        ${playsHere(current) ? `<button class="tt-tool" type="button" data-take title="Play this fighter yourself from now on">Take control</button>` : ""}
        <label class="tt-select-label">Speed <input type="range" min="0" max="1.5" step="0.1" data-speed title="Movement playback speed; AI decisions do not wait for animation"></label>
      </div>`;
    bar.querySelector("strong").textContent = current?.display_name || "—";
    bar.querySelector("[data-step]").disabled = aiPlaying || serverAI;
    bar.querySelector("[data-step]").addEventListener("click", () => autoStep());
    bar.querySelector("[data-play]").addEventListener("click", toggleAIPlayback);
    if (halted) bar.querySelector(".tt-muted").textContent = halted;
    const speed = bar.querySelector("[data-speed]");
    speed.value = String(1.5 - app.speed);
    speed.addEventListener("input", () => { app.speed = 1.5 - Number(speed.value); });
    bar.querySelector("[data-take]")?.addEventListener("click", () => setControl(p.current_actor_id, "MANUAL"));
    if (automaticSlot(current)) {
      bar.querySelector(".tt-muted").textContent = "is down; this turn passes automatically";
      bar.querySelector("[data-step]").title = "Advance this turn (T)";
      bar.querySelector("[data-play]").textContent = aiPlaying ? "Pause" : "Advance turns";
      if (halted) bar.querySelector(".tt-muted").textContent = halted;
      const take = bar.querySelector("[data-take]");
      if (take) take.disabled = true;
    }
    return;
  }
  // Setup is a transaction for all owners, not an action on the current turn.
  if (renderFightSetup(bar, app.state?.setup_owners, app.menu, actorById, useGroup, app.busy, app.state?.pending_action)) return;
  if (app.menu && ["DYING", "STABLE"].includes(current?.life_state)) {
    bar.innerHTML = `<div class="tt-ab-who"><strong></strong><span class="tt-muted"></span></div><button class="tt-tool tt-primary" type="button" data-end>End turn</button>`;
    bar.querySelector("strong").textContent = current.display_name;
    bar.querySelector(".tt-muted").textContent = current.life_state === "STABLE"
      ? "Unconscious and Stable: no actions, reactions, or movement; no death saving throws unless damaged."
      : "Unconscious and dying: no actions, reactions, or movement. The death saving throw is rolled at the start of this turn.";
    bar.querySelector("[data-end]").disabled = app.busy || Boolean(app.state?.pending_action);
    bar.querySelector("[data-end]").addEventListener("click", () => actOnce(app.menu.end_turn));
    return;
  }
  const actor = app.menu ? actorById(app.menu.actor_id) : current;
  const dock = dockFor(actor);
  if (!dock) { bar.replaceChildren(h("p", {class: "tt-dock tt-muted", role: "status"}, "Loading your choices…")); return; }
  if (bar.firstChild !== dock.node) {
    bar.replaceChildren(dock.node);
    if (phone.on) dock.view.turn.append(dock.controls); else $("#ttMoving").replaceChildren(dock.controls);
  }
  dock.note.textContent = pausedNote();
  dock.controls.inert = !app.menu;
  if (app.menu) dock.controls.replaceChildren(...dockControls(app.menu, actor));
  dock.view.update(liveOf(actor));
  phone.quick(dock.view);
}

const pausedNote = () => serverDriving(app.seatStatus) && app.seatStatus.paused ? "AI turns paused" : "";

// ------------------------------------------------------------------ your fighter's turn
// The turn and the abilities of the character sheet, with the controls only a map has. Drawn once for each fighter.
function dockFor(actor) {
  const id = actor.entity_id, sheet = loadedSheet(id);
  if (!sheet || app.docks.get(id)?.sheet === sheet) return sheet && app.docks.get(id);
  const press = async (row, node) => {
    if (row.id === "turn:end" && phone.asksFirst(node)) return;
    const known = view.known(row);
    if (known) { toast(known, true); return; }
    const targetId = phone.target;
    phone.pressed(row, node, id);
    if (!(await pressButton(row, id, targetId)).ok) return;
    view.sent(row);
    const now = actorById(id);
    if (now) view.update(liveOf(now));
  };
  // A setting of an attack goes to the fight at once here; the pop-out sheet keeps a queue of them.
  const presets = {value: (key, picked) => picked, edit: (key, buttonId) => void pressButton({id: buttonId, label: "This choice", combat: {source_definition_id: buttonId.slice(4)}}, id)};
  const view = createFight(sheet, {press, presets});
  view.turn.querySelector(".btn-accent").title = "Space";
  const dock = {sheet, view, press, note: h("span", {class: "tt-muted"}), controls: h("div", {class: "tt-moving"})};
  dock.node = h("div", {class: "tt-dock"}, view.quick, h("button", {type: "button", class: "btn tt-phone", "data-opens": "list", "aria-expanded": "false"}, "Abilities"),
    view.turn, dock.note, h("div", {class: "tt-dock-body"}, view.fight));
  app.docks.set(id, dock);
  return dock;
}

// Moving, height and carried items: what the map adds to the sheet. They stand on its edge.
function dockControls(menu, actor) {
  const button = (label, {on, over, tip, onclick, disabled}) => h("button", {type: "button", class: `btn${on ? " is-on" : ""}${over ? " is-over" : ""}`, "aria-pressed": on == null ? null : String(on), title: tip, disabled, onclick}, label);
  const level = moveHeight(), here = actor.position.z || 0, canJumpDown = menu.moves.some(row => row.can_jump_down);
  const controls = [button("Show moves", {on: app.showMoves, disabled: !menu.moves.length,
    tip: `${movementLeft(actor)} left. ${menu.movement_preview || "Blue squares are where you can move; click one or drag your token."}${menu.movement_explanation?.summary ? " Rest your pointer on your token or a square to see movement limits." : ""}`,
    onclick: () => { app.showMoves = !app.showMoves; renderHighlights(); renderActionBar(); }})];
  if (actor.on_roof || canJumpDown) {
    controls.push(movementControl(actor.fly_speed_ft > 0, app.moveMode || "native", canJumpDown, mode => {
      app.moveMode = mode;
      if (mode === "jump_down") app.moveHeight = here;
      app.showMoves = true;
      renderHighlights();
      renderActionBar();
    }));
  }
  const roofLevels = roofLevelsAt(board.map, actor);
  if (app.moveMode === "jump_down") {
    appendTip(controls.at(-1), `Jump down from ${heightFeet(actor)} ft. Choose a blue square at the roof edge or an open roof opening. Walk there, then fall to the first support below. Falling can cause damage and knock you prone.`);
  } else if (actor.fly_speed_ft || here || roofLevels.length || menu.moves.some(row => row.destination.z)) {
    const control = heightControl(menu.moves, level, actor.fly_speed_ft > 0, z => { app.moveHeight = z; renderHighlights(); renderActionBar(); }, actor, roofLevels);
    if (roofLevels.length) appendTip(control, "A solid roof blocks passage; use an open trapdoor or skylight to pass through it.");
    controls.push(control);
    const vertical = level !== here && selectedMoves().find(row => row.destination.x === actor.position.x && row.destination.y === actor.position.y);
    if (vertical) {
      const verb = movementVerb(vertical), way = verb === "Jump down" ? verb : `${verb} ${level > here ? "up" : "down"}`;
      controls.push(button(`${way} here to ${level * 5} ft`, {tip: `${way} in your current square to ${level * 5} ft above the battlefield floor. ${routeText(vertical)}`, onclick: () => moveTo(vertical)}));
    }
  }
  const load = (app.state.carrying || {})[menu.actor_id];
  if (load) {
    controls.push(button(load.over ? "Items, over capacity" : "Items", {on: Boolean(app.showItems), over: load.over,
      tip: load.over ? "Over capacity: Speed is at most 5 ft (from the start of your next turn). Drop something to lighten the load." : `What you carry, ${load.weight_lb} of ${load.capacity_lb} lb: drop things (free) or pick them back up.`,
      onclick: () => { app.showItems = !app.showItems; renderItemsPanel(); renderActionBar(); }}));
    controls.at(-1).classList.add("tt-dock-items");
  }
  return controls;
}

// Asks the server for the options of one ability of the open menu. Compact polls rebuild the menu's objects even at the
// same decision: the answer may cross such a refresh, but never a changed decision.
async function expandGroup(group) {
  const match = app.matchId, menu = app.menu, inspected = menuInspectionKey(app.state);
  const current = () => app.matchId === match && app.menu && inspected !== null && app.menu === app.state?.menu
    && menuInspectionKey(app.state) === inspected && !app.busy && !refuseCoveredView();
  const expanded = await expandSource(menu, group, path => api(`/api/tabletop/matches/${enc(match)}${path}`), current);
  if (!expanded || !current()) return null;
  const row = app.menu.actions.find(g => g.source_definition_id === group.source_definition_id);
  if (row && row !== expanded) {
    Object.assign(row, expanded);
    renderActionBar();
  }
  return row;
}

// ------------------------------------------------------------------ highlights, targeting and movement
function moveHeight() {
  const menu = app.menu;
  if (app.moveHeightDecision !== menu?.decision_id) {
    app.moveHeightDecision = menu?.decision_id;
    app.moveHeight = startHeightLevel(actorById(menu?.actor_id));
    app.moveMode = 'native';
  }
  return app.moveHeight || 0;
}

function selectedMoves() {
  const moves = movesAtHeight(app.menu?.moves || [], moveHeight());
  // Retain each native destination and its exact offered path. The deliberate
  // drop is quoted separately on click; it is not a second native candidate.
  return app.moveMode === 'jump_down'
    ? moves.filter(row => row.can_jump_down).map(row => ({...row, movement_mode: 'jump_down'})) : moves;
}

// `tokens`: false where the tokens on the map are already right (a redraw of them cuts the fog again).
function renderHighlights({tokens = true, asking = false} = {}) {
  const highlights = {};
  const menu = app.menu;
  if (app.targeting) {
    const targeting = app.targeting;
    highlights.areas = targeting.areas.map(option => option.area.center);
    highlights.moves = targeting.destinations.map(option => option.destination);
    const hovered = app.hoverCell && targeting.areas.find(option => option.area.center.x === app.hoverCell.x && option.area.center.y === app.hoverCell.y);
    if (hovered) {
      highlights.areaCells = hovered.area.affected_cells || [];
      highlights.aim = {centre: hovered.area.center, from: actorById(targeting.actorId)?.position};
    }
    highlights.targets = [...targeting.byTarget.keys()].map(id => {
      const target = actorById(id);
      if (target) return {...target.position, ...tokenGeometry(target)};
      const object = objectById(id);
      return object ? {x: object.x, y: object.y} : null;
    }).filter(Boolean);
    const actor = actorById(targeting.actorId);
    if (app.hoverTarget && actor) {
      const target = actorById(app.hoverTarget);
      const object = objectById(app.hoverTarget);
      const position = target?.position || (object && {x: object.x, y: object.y});
      // Only issued legal targets reach this preview. The engine checks height,
      // sight, effect paths and remembered-square policy; a 2D ray cannot override it.
      if (position) highlights.line = {from: actor.position, to: position, blocked: false};
    }
  } else if (app.mapPick) {
    highlights.moves = app.mapPick.cells;  // the squares the player may click to answer a place choice
    highlights.targets = app.mapPick.prompt.choice.options.filter(option => option.target_id).map(option => option.cell);
    // Restore native hover shading for deferred areas. Each legal altitude has
    // its own footprint captured at the pause; no client geometry or eager menu.
    const heights = app.hoverCell && app.mapPick.altitudes?.get(`${app.hoverCell.x},${app.hoverCell.y}`);
    const hovered = heights && (heights.find(option => (option.cell.z || 0) === moveHeight()) || heights[0]);
    highlights.areaCells = (hovered && app.mapPick.prompt.choice.map_pick?.areas?.[hovered.id])
      || (app.hoverCell && app.mapPick.options.has(`${app.hoverCell.x},${app.hoverCell.y}`) ? [app.hoverCell] : []);
    if (app.mapPick.selected?.size) highlights.areaCells = [...highlights.areaCells,
      ...app.mapPick.prompt.choice.options.filter(option => option.cell && app.mapPick.selected.has(option.id)).map(option => option.cell)];
  } else if (app.pendingMove) {
    highlights.pending = app.pendingMove;  // the move just clicked, while the fight works it out
  } else if (menu && app.showMoves) {
    highlights.moves = selectedMoves().map(move => move.destination);
    const hovered = app.hoverCell && selectedMoves().find(move => move.destination.x === app.hoverCell.x && move.destination.y === app.hoverCell.y);
    if (hovered) highlights.path = hovered.path;
  }
  if (app.state?.trial) {
    const {eyes, deed} = app.state.trial;
    highlights.approaches = Object.values(eyes).map(from => ({from, to: deed}));
    highlights.areas = [...(highlights.areas || []), deed];
  }
  board.setHighlights(highlights);
  if (asking && !phone.on) {
    const cells = [...highlights.moves, ...(highlights.areas || []), ...highlights.targets];
    const {left, right, top, bottom} = board.viewport.getBoundingClientRect();
    const start = board.cellAt(left, top + $("#ttHint").offsetHeight + 12, {continuous: true});
    const end = board.cellAt(right, bottom - 60, {continuous: true});
    if (cells.length && !cells.some(({x,y}) => x+.5 >= start.x && x+.5 < end.x && y+.5 >= start.y && y+.5 < end.y))
      board.glide(() => board.centerOn(cells[0].x, cells[0].y));
  }
  board.setMovementExplanation(app.targeting ? null : heightMovement(app.state?.menu?.movement_explanation,
    selectedMoves(), moveHeight()));
  if (tokens) renderTokens();
}

// skip ({label, onClick}) is an optional rider's own answer (Pass / Stay here). It sits after Cancel and never replaces it.
function hint(text, onCancel = () => cancelAbilityChoice(), label = "Cancel (Esc)", skip = null) {
  const node = $("#ttHint");
  // Words that end in "…" ask for nothing on the map.
  node.className = text?.endsWith("…") ? "tt-hint is-waiting" : "tt-hint";
  if (!text) { node.hidden = true; node.replaceChildren(); return; }
  node.hidden = false;
  const aim = app.targeting;
  if ((aim || app.mapPick) && !phone.on) {
    const ids = aim ? [...aim.byTarget.keys()] : app.mapPick.prompt.choice.options.filter(o => o.cell).map(o => o.target_id);
    const square = aim ? aim.areas.length || aim.destinations.length : ids.some(id => !id);
    const what = square ? "a square" : ids.every(objectById) ? "an object" : ids.some(objectById) ? "a creature or object" : "a creature";
    node.className = "tt-hint is-asking";
    node.dataset.reminder = `The game is waiting for you: choose a highlighted ${square ? "square" : "target"}${onCancel ? ", or Cancel" : ""}.`;
    node.dataset.question = `Your choice: pick ${what} on the map`;
    if (aim) text = [actorById(aim.actorId)?.display_name, text === aim.hintText ? aim.group.label : text, aim.group.cost_label || aim.group.economy].filter(Boolean).join(" · ");
  }
  node.innerHTML = `<span></span>${onCancel ? `<button type="button">${escapeHtml(label).replace(" (Esc)", "<kbd> (Esc)</kbd>")}</button>` : ""}`
    + (skip ? `<button type="button">${escapeHtml(skip.label)}</button>` : "");
  node.firstChild.textContent = text;
  if (onCancel) (skip ? node.children[1] : node.lastChild).addEventListener("click", () => onCancel());
  if (skip) node.lastChild.addEventListener("click", () => skip.onClick());
}

function remindChoice() {
  const node = $("#ttHint");
  if (!node.className.includes("is-asking")) return false;
  node.dataset.question = node.dataset.reminder;
  for (const animation of node.getAnimations()) if (animation.animationName === "tt-ask-pulse") { animation.currentTime = 0; animation.play(); }
  return false;
}
document.addEventListener("click", event => {
  if (!$("#ttHint").className.includes("is-asking") || !event.target.closest(".tt-side, #ttMoving") || event.target.closest(".tt-story")) return;
  event.preventDefault(); event.stopPropagation(); remindChoice();
}, true);

// Close the table's open choice and tell every window. Every way a choice ends -- answered, cancelled,
// replaced, or thrown away with the fight -- comes through here, so no window is ever left telling the
// player to press Cancel for a placement that is already gone.
function closeChoice() {
  if (!app.pendingChoice) return;
  app.pendingChoice = null;
  broadcastActors();  // the choice is closed; every view of the fighter should stop saying it is waiting
  renderActionBar();
}

// A refresh can replace the decision while the player is aiming. Never keep candidates from an
// older decision, another actor's turn, or a fight that ended. Re-reading the same legal decision
// preserves the player's choice; invalidation settles it and broadcasts its removal.
function invalidateTargeting() {
  const targeting = app.targeting;
  // An empty local picker cannot be answered. Retire it (and any orphaned
  // local notice) on the next poll; never discard a saved server question.
  const empty = targeting && !targeting.byTarget?.size && !targeting.areas?.length && !targeting.destinations?.length;
  const orphan = !targeting && !app.listPick && !app.mapPick && !app.state?.pending_action
    && ["target", "placement", "list"].includes(app.pendingChoice?.kind);
  if (empty || orphan) {
    cancelTargeting();
    toast("That choice has no legal targets or options. Choose an action again.", true);
    return;
  }
  if (!targeting) return;
  const menu = app.menu;
  const legal = new Set((menu?.actions || []).flatMap(group => group.options.map(option => option.candidate_id)));
  if (app.state?.presentation?.terminal || app.state?.pending_action || !menu
      || menu.actor_id !== targeting.actorId || menu.decision_id !== targeting.decisionId
      || app.state?.presentation?.current_actor_id !== targeting.actorId
      || menu.state_version !== targeting.stateVersion
      || targeting.group.options.some(option => !legal.has(option.candidate_id))) cancelTargeting();
}

function cancelTargeting(result = false) {
  app.lazyChoiceSerial = (app.lazyChoiceSerial || 0) + 1;
  app.listPick?.cancel();
  const targeting = app.targeting;
  app.targeting = null;
  app.hoverTarget = null;
  hint(null);
  renderHighlights();
  closeChoice();
  targeting?.resolve(result);
}

// Esc, Cancel and right-click. Until the chosen action is sent, cancelling abandons the attempt; nothing has been
// reserved, so the table is left as it was. Once the action is sent, or for a prompt the table already saved, the
// table holds it: Cancel cannot undo it. Only an optional rider can still be passed (its own Pass / Stay here
// button); a required choice keeps waiting for its answer. Tokens survive awaits so a late response cannot reopen a picker.
function abilityChoiceActive() {
  return Boolean(app.abilityChoice || app.targeting || app.mapPick || app.listPick
    || app.waitingReaction || app.state?.menu_pending);
}

// True once the table holds the action or a saved prompt, so Cancel can no longer abandon it.
function abilityReserved() {
  return Boolean(app.abilityChoice?.submitted || app.waitingReaction?.reserved);
}

// A square the server saved with a cancel_action (Cultivate Blossom placement) is undone on the server first,
// so the attempt is discarded there as well as on the table. Other square choices close locally.
function releaseMapPick() {
  const pick = app.mapPick;
  if (!pick) return;
  if (pick.prompt?.cancel_action) {
    if (pick.cancelling) return;
    pick.cancelling = true;
    api(`/api/tabletop/matches/${enc(app.matchId)}/placement/cancel`, {body: pick.prompt.cancel_action})
      .then(result => pick.close({cancelled: true, ...result}))
      .catch(error => { pick.cancelling = false; toast(error.message, true); });
    return;
  }
  pick.close({cancelled: true});
}

function cancelAbilityChoice() {
  // A covered table still receives key presses and the last menu on screen. Escape, right-click
  // and the Cancel button are player input, so while the view is covered they answer nothing:
  // a saved prompt stays open and the hidden choice is not discarded (the guard cancelMapPick
  // used to apply, before this path shared cancelAbilityChoice).
  if (!currentViewer().ready) return;
  // A saved prompt is already a table decision. Escape may answer an optional
  // reaction as Pass, but must not dismiss a required prompt locally.
  if (app.waitingReaction?.reserved) {
    app.declineReaction?.();
    return;
  }
  if (app.abilityChoice?.submitted) return;
  if (app.abilityChoice) {
    app.abilityChoice.cancelled = true;
    app.abilityChoice.stop?.();
    if (app.abilityChoice.working) {
      app.busy = false;
      document.body.classList.remove("is-working");
    }
  }
  if (typeof deferredMenuRead !== "undefined") deferredMenuRead?.stop();
  app.finishReaction?.({cancelled: true});
  releaseMapPick();
  app.closeReactionMenu?.();
  for (const [id, move] of app.movePositions || []) if (move.pause) app.movePositions.delete(id);
  cancelTargeting();
  renderActionBar();
}

// The table's one open choice in plain words, for a refusal and for the pop-out sheet. A player who
// is told only "it is not your turn" cannot tell a finished turn from an open prompt. "prompt" says
// what the player is being asked to pick, because it is a creature for some abilities and a square
// for others (item 13: describe the choice, not the mechanism).
function otherQuestion() {
  const waiting = waitingFor(app.state?.pending_action?.reaction);
  return waiting ? {kind: "question", waiting} : null;
}
function pendingChoiceText() {
  const choice = app.pendingChoice;
  if (choice?.kind === "map") {
    const pick = abilityReserved() ? "" : ", or press Cancel (Esc)";
    const skip = app.mapPick?.allow_decline ? ", or use its skip button" : "";
    return `The table is waiting for you to choose a square for ${choice.label}. Click a highlighted square on the table${pick || skip}.`;
  }
  if (choice?.prompt) return `The table is waiting for you to choose ${choice.prompt}. Press Cancel (Esc) on the table, then press the action again.`;
  if (!choice && otherQuestion()) return otherQuestion().waiting;
  if (choice || app.state?.pending_action) return "The table is waiting for an answer to a question it asked. Answer it on the table first.";
  return "";
}

// A choice whose options are places is answered by clicking a square on the main map, never from a list. This is the point-placement picker Darkness and the area placements already use:
// the legal squares light up, the click answers, Esc (or Cancel) keeps you where you are. The engine still owns
// the squares and the answer binding -- choice.map_pick only says how to ask.
// The squares a place choice can be answered on: the engine's own list, and only those that still match an option.
function mapPickCells(choice) {
  const spatial = (choice.options || []).filter(option => option.cell);
  const options = new Map(spatial.map(option => [`${option.cell.x},${option.cell.y}`, option]));
  const altitudes = new Map();
  for (const option of spatial) {
    const key = `${option.cell.x},${option.cell.y}`;
    if (!altitudes.has(key)) altitudes.set(key, []);
    altitudes.get(key).push(option);
  }
  // Offered option IDs are the answer authority. Display metadata must never
  // hide an offered square (including on an older stored prompt).
  const squares = spatial.map(option => option.cell);
  for (const rows of altitudes.values()) rows.sort((a, b) => (a.cell.z || 0) - (b.cell.z || 0));
  return {options, altitudes, cells: (squares || []).filter(cell => options.has(`${cell.x},${cell.y}`))};
}

// A place choice is always raised from inside a request the fight is still working out (act()/autoStep() hold
// body.is-working for the whole call), and that state switches the map and the hint off to clicks in
// tabletop.css. Arming the picker therefore has to say so on the body as well, or the squares it lit up and the
// way out of it cannot be clicked while the only moment they matter is on screen. It is a presentation state only:
// app.busy still refuses a second action, so nothing else about the working turn changes.
const MAP_PICK_BODY_CLASS = "is-map-pick";

function setMapPick(pick) {
  // The engine replays an uncommitted request after this answer. Keep its pause
  // snapshot visible until that replay commits, rather than redrawing the origin
  // as soon as the picker closes. This is display-only, never fight state.
  if (pick?.positions?.size) {
    app.movePositions ||= new Map();
    for (const [id, position] of pick.positions) {
      app.movePositions.set(id, {position, sequence: Infinity, pause: true,
        cursor: pick.cursors?.get(id)});
    }
  }
  app.mapPick = pick;
  document.body.classList.toggle(MAP_PICK_BODY_CLASS, Boolean(pick));
}

// A question answered on the map keeps the map in view: whose choice it is, what it costs and how to answer.
// What set it off and what it does open below (mapPickMore).
function mapPickContext(prompt) {
  const who = cleanRules(prompt.reactor || ""), doing = cleanRules(prompt.reaction || prompt.title || "Choose a space");
  const cost = cleanRules(costNow(prompt)), pick = prompt.choice?.map_pick || {};
  return [`${who && `${who}: `}${doing}${cost && `. Cost now: ${cost}`}`, cleanRules(pick.prompt || prompt.choice?.prompt || ""),
    cleanRules(pick.instruction || "") || "Choose a highlighted square on the map.",
    [...app.mapPick.altitudes.values()].some(rows => rows.length > 1) && "Then you choose the height."].filter(Boolean).join("\n");
}

function mapPickMore(prompt) {
  const said = [prompt.trigger || prompt.moment, prompt.summary].map(text => cleanRules(text || "")).filter(Boolean).join("\n");
  if (!said) return;
  const more = document.createElement("details");
  more.innerHTML = `<summary>What this does</summary><p>${paragraph(said)}</p>`;
  $("#ttHint").firstChild.after(more);
}

function mapPickChoice(prompt) {
  const choice = prompt.choice, pick = choice.map_pick || {}, {options, altitudes, cells} = mapPickCells(choice);
  const reserved = abilityReserved();
  return new Promise(resolve => {
    let settled = false;
    const declineHere = () => close("DECLINE");
    const close = answer => {
      if (settled) return;
      settled = true;
      if (app.declineReaction === declineHere) app.declineReaction = null;
      setMapPick(null);
      closeChoice();
      hint(null);
      renderHighlights();
      resolve(answer);
    };
    const snapshot = choice.space_map;
    const positions = new Map((snapshot?.tokens || []).map(token => [token.id, token.position]));
    if (snapshot?.chooser_id && snapshot.origin) positions.set(snapshot.chooser_id, snapshot.origin);
    const cursors = new Map((snapshot?.tokens || []).filter(token => token.movement_cursor)
      .map(token => [token.id, token.movement_cursor]));
    setMapPick({cells, options, altitudes, prompt, positions, cursors, close,
      selected: new Set(), allow_decline: Boolean(choice.allow_decline)});
    app.mapPick.choose = id => {
      if (app.mapPick?.close !== close || app.mapPick.cancelling) return;
      if (choice.maximum <= 1) return close({selection: 'USE', option_ids: [id]});
      const selected = app.mapPick.selected;
      if (selected.has(id)) selected.delete(id);
      else if (selected.size < choice.maximum) selected.add(id);
      else { toast(`Choose at most ${choice.maximum}. Unselect one first.`, true); return; }
      app.mapPick.update(); renderHighlights();
    };
    app.pendingChoice = {kind: "map", label: cleanRules(prompt.reaction || prompt.title || "Choose a space"),
      actor_id: snapshot?.chooser_id || prompt.context?.reactor_id || ""};
    broadcastActors();
    const skip = choice.allow_decline ? {label: pick.cancel_label || 'Skip this choice',
      onClick: () => close('DECLINE')} : null;
    app.declineReaction = skip ? declineHere : null;
    const text = mapPickContext(prompt);
    // Shown again after each selection: the hint names the count and lists the choices that are not squares.
    const update = () => {
      const count = choice.maximum > 1
        ? ' Choose ' + choice.minimum + '\u2013' + choice.maximum + '; ' + app.mapPick.selected.size + ' selected. Choose one again to unselect it.'
        : '';
      hint(text + count, reserved ? null : cancelAbilityChoice, 'Cancel ability (Esc)', skip);
      mapPickMore(prompt);
      for (const option of choice.options.filter(option => !option.cell)) {
        const button = document.createElement('button');
        button.type = 'button'; button.textContent = option.label || 'Use';
        button.addEventListener('click', () => {
          if (app.mapPick?.close === close) app.mapPick.choose(option.id);
        });
        $('#ttHint').appendChild(button);
      }
      if (choice.maximum > 1) {
        const done = document.createElement('button');
        done.type = 'button'; done.textContent = 'Confirm selection';
        done.disabled = app.mapPick.selected.size < choice.minimum;
        done.addEventListener('click', () => {
          if (done.disabled || app.mapPick?.close !== close || app.mapPick.cancelling) return;
          close({selection: 'USE', option_ids: [...app.mapPick.selected]});
        });
        $('#ttHint').appendChild(done);
      }
    };
    app.mapPick.update = update;
    update();
    renderHighlights({asking: true});
  });
}

function answerMapPick(cell, targetId = null) {
  const pick = app.mapPick;
  if (!pick || pick.cancelling) return false;
  const option = (targetId && pick.prompt.choice.options.find(row => row.target_id === targetId))
    || pick.options.get(`${cell.x},${cell.y}`);
  if (!option) return remindChoice();
  const heights = targetId && option.target_id ? [option] : pick.altitudes?.get(`${cell.x},${cell.y}`) || [option];
  const select = answer => {
    if (answer?.cancel_initial) return cancelMapPick();
    if (!answer || typeof answer === 'string' || pick.prompt.choice.maximum <= 1) return pick.close(answer);
    pick.choose(answer.option_ids[0]);
  };
  if (heights.length > 1 || heights.some(row => /Also hits:|You can include:/.test(row.label || ""))) {
    if (pick.choosingHeight) return false;
    pick.choosingHeight = true;
    showChoiceDialog({...pick.prompt, title: heights.length > 1 ? 'Choose the height for this square' : 'Confirm this square',
      choice: {...pick.prompt.choice, map_pick: null, space_map: null, minimum: 1, maximum: 1,
        options: heights.map(row => ({...row,
          label: row.label || (row.cell.z ? `${row.cell.z * 5} feet above ground` : 'At ground level')}))}})
      .then(answer => { pick.choosingHeight = false; select(answer); });
    return true;
  }
  select({selection: "USE", option_ids: [option.id]});
  return true;
}

// Esc and Cancel go through the ability's cancel rule; an optional square is skipped by its own button.
function cancelMapPick() {
  if (app.mapPick) cancelAbilityChoice();
}

// A fresh board selection takes priority; otherwise keep the last explicitly aimed-at target for combos.
function preferredTargets() {
  return app.selected.size ? [...app.selected] : (app.lastTarget ? [app.lastTarget] : []);
}

// Until somebody is chosen the map is covered, but a character sheet in another window still has its buttons.
// A press there would spend a turn nobody at this table can see, so it is refused here.
function refuseCoveredView() {
  if (currentViewer().ready) return false;
  toast("The fight is covered right now. Nothing was sent.", true);
  return true;
}

// Act on one candidate that needs no further choice. A placement may already be open -- the pop-out
// sheet can press a button while the table is still waiting for a cell -- and that choice is answered
// by acting, so it is closed and settled here instead of being left on screen telling the player to
// press Cancel for a placement that no longer exists.
function actOnce(candidateId) {
  // Refuse before the outstanding choice is cancelled: a covered press is not the player's
  // answer, so it must leave the question exactly as it found it.
  if (refuseCoveredView()) return Promise.resolve(false);
  if (app.targeting || app.pendingChoice) cancelTargeting();
  return act(candidateId);
}


// Choose among an action's legal options (targets, area centres, destinations).
async function useGroup(group, {preferTargets = [], previewed = false, composed = false} = {}) {
  // Local selections and queued settings may overlap a manual action, not an automatic run.
  if (!app.automaticRun) {
    if (group.options?.length === 1 && app.menu?.composition?.[group.options[0].candidate_id]
        && chooseLocalOption(group.options[0].candidate_id)) return Promise.resolve(true);
    if (app.busy && app.instantToggles?.pending && group.economy === 'NONE' && group.options?.length === 1)
      return act(group.options[0].candidate_id);
  }
  if (app.busy || app.automaticRun) { toast("Still working on your last action…"); return Promise.resolve(false); }
  // Native system actions (including movement-only standing) use their issued
  // candidates, not the catalog-only ability composition endpoint.
  if (!composed && app.optionDraft?.dirty && group.economy !== 'NONE'
      && !group.source_definition_id?.startsWith('system:')) return aimComposedAction(group, preferTargets);
  // Missing options are not an invitation to aim at an empty map. Expand
  // source headers even if an older menu omitted the explicit lazy flag.
  const needsExpansion = !composed && (group.lazy || (group.source_definition_id &&
    (!group.options?.length || (group.destination_choice && !group.placement_picker && !group.expanded_from_lazy))));
  if (needsExpansion && refuseCoveredView()) return false;
  if (needsExpansion && (app.targeting || app.listPick || app.pendingChoice)) cancelTargeting();
  const serial = app.lazyChoiceSerial = (app.lazyChoiceSerial || 0) + 1;
  if (needsExpansion) {
    const match = app.matchId, menu = app.menu;
    const loading = toast(`Loading ${group.label} choices…`, false, true);
    try {
      const query = new URLSearchParams({source: group.source_definition_id,
        decision_id: menu.decision_id, state_version: menu.state_version});
      const result = await api(`/api/tabletop/matches/${enc(match)}/action-options?${query}`);
      if (app.lazyChoiceSerial !== serial || app.matchId !== match || app.menu?.decision_id !== menu.decision_id
          || app.menu?.state_version !== menu.state_version || refuseCoveredView()) return false;
      const expanded = result.actions?.find(row => row.source_definition_id === group.source_definition_id);
      if (!Array.isArray(expanded?.options) || !expanded.options.length) {
        toast(result.message || 'No legal options right now. Choose another action.', true);
        return false;
      }
      Object.assign(group, {options_shown: undefined}, expanded, {lazy: false, expanded_from_lazy: true});
      const current = app.menu.actions?.find(row => row.source_definition_id === group.source_definition_id);
      if (current && current !== group) Object.assign(current, group);
    } catch (error) { toast(error.message, true); return false; } finally { loading?.remove(); }
  }
  const options = group.options;
  if (!Array.isArray(options) || !options.length) {
    cancelTargeting();
    toast("No legal options right now. Choose another action.", true);
    return false;
  }
  const previews = option => !previewed && Object.keys(option.roll_previews || {}).length;
  if (group.placement_picker && options.length > 1) return chooseFromList(group, options);
  // The resolving choice owns these landing squares. Submit one representative
  // candidate, then use its exact map choice; selected-token shortcuts must not
  // bind a default square or make the player choose the destination twice.
  if (group.destination_choice && options.length) return actOnce(options[0].candidate_id);
  // A single legal square is still a placement, not consent to cast there.
  // In particular, a filtered area may have only the caster's square left.
  // A lone creature with a roll preview is aimed at like any other: the hint gives the reasons, a click on it is the choice.
  if (options.length === 1 && !options[0].area?.center && !options[0].destination && !previews(options[0])) return actOnce(options[0].candidate_id);
  const preferred = preferTargets.length && options.find(option => !option.destination && option.target_ids.some(id => preferTargets.includes(id)));
  if (preferred) return previews(preferred)
    ? chooseFromList(group, [preferred]) : actOnce(preferred.candidate_id);
  const actorId = app.menu?.actor_id;
  // Only a choice entirely about the user belongs in a list. A choice between self and an ally needs both tokens.
  if (options.every(o => !o.area && !o.destination && o.target_ids.every(id => id === actorId))) return chooseFromList(group, options);
  const byTarget = new Map();
  for (const option of options) {
    for (const id of option.target_ids) {
      if (id === actorId && option.target_ids.length === 1 && option.destination && !option.area) continue;
      if (!byTarget.has(id)) byTarget.set(id, []);
      byTarget.get(id).push(option);
    }
  }
  const areas = options.filter(option => option.area && option.area.center);
  const destinations = options.filter(option => option.destination && !option.area);
  return new Promise(resolve => {
    // One open choice for the table, whichever window started it. A new choice replaces the open
    // one cleanly: the older prompt resolves as "not used" instead of hanging, so clicking an
    // action in the pop-out sheet can no longer strand a placement on the main window.
    const open = app.targeting;
    const places = destinations.map(({destination: at}) => `${at.x},${at.y}`), heights = new Set(places).size < places.length;
    const what = [byTarget.size && "a creature or object", (areas.length || destinations.length) && "a square"].filter(Boolean).join(" or ");
    app.targeting = {group, actorId, decisionId: app.menu?.decision_id, stateVersion: app.menu?.state_version,
                     byTarget, areas, destinations, resolve, hintText: `${group.label}: choose ${what}${heights ? ". Then you choose the height." : ""}${
                       options.length === 1 ? Object.values(options[0].roll_previews || {}).map(row => `. ${row.text}`).join("") : ""}`};
    app.pendingChoice = {kind: areas.length || destinations.length ? "placement" : "target", label: group.label, actor_id: actorId,
                         prompt: `${what} for ${group.label}`};
    if (open) open.resolve(false);
    hint(app.targeting.hintText);
    renderHighlights({asking: true});
    broadcastActors();  // the pop-out sheet shows what the table is waiting for
  });
}

function chooseFromList(group, options) {
  return new Promise(resolve => {
    let submitted = false;
    const cancelPick = () => {
      if (submitted) return;
      submitted = true;
      app.listPick = null;
      hint(null);
      closeChoice();
      resolve(false);
    };
    app.listPick = {cancel: cancelPick};
    app.pendingChoice = {kind: "list", label: group.label, actor_id: app.menu?.actor_id,
      prompt: `an option for ${group.label}`};
    broadcastActors();
    const node = $("#ttHint");
    node.hidden = false;
    node.innerHTML = `<span></span>`;
    node.firstChild.textContent = `${group.label}:`;
    const addOption = (option, before) => {
      const button = document.createElement("button");
      button.type = "button";
      const target = (options.length === 1 || option.label === group.label) && actorById(option.target_ids?.[0]); // whom, when nothing else differs
      button.textContent = target ? target.display_name : option.label || "Use";
      // The roll's Advantage or Disadvantage stands on the button; its hover lists every source.
      const previews = Object.values(option.roll_previews || {});
      const labeled = previews.filter(row => row.mode === "NORMAL" || row.mode === "ADVANTAGE" || row.mode === "DISADVANTAGE");
      if (labeled.length) {
        const modes = [...new Set(labeled.map(row => row.mode))];
        button.title = [...new Set(labeled.map(row => rollModeHover(row.mode, row.mode_sources)))].join("\n");
        for (const mode of modes) {
          const sources = labeled.filter(row => row.mode === mode).flatMap(row => row.mode_sources || []);
          button.appendChild(rollModeLabel(mode, sources));
        }
      }
      button.addEventListener("click", async () => {
        if (submitted) return;
        if (app.busy) { toast("Still working on your last action…"); return; }
        submitted = true;
        app.listPick = null;
        hint(null);
        closeChoice();
        resolve(await act(option.candidate_id));
      });
      node.insertBefore(button, before || null);
    };
    // The server ranks these best first (combat/menu_rank.py) and says how many to show at once.
    const shown = Math.min(group.options_shown ?? options.length, options.length);
    for (const option of options.slice(0, shown)) addOption(option);
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.textContent = "Cancel";
    cancel.addEventListener("click", cancelPick);
    if (shown < options.length) {
      const more = document.createElement("button");
      more.type = "button";
      more.textContent = `Show ${options.length - shown} more`;
      more.addEventListener("click", () => {
        for (const option of options.slice(shown)) addOption(option, more);
        more.remove();
      });
      node.appendChild(more);
    }
    node.appendChild(cancel);
  });
}

async function pickTarget(targetId) {
  if (app.busy) return;
  const targeting = app.targeting;
  const options = targeting.byTarget.get(targetId);
  if (!options) return;
  app.targeting = null;
  hint(null);
  closeChoice();  // the player answered: the sheet must stop saying the table is waiting for a target
  const result = options.length === 1 ? await act(options[0].candidate_id) : await chooseFromList(targeting.group, options);
  app.lastTarget = targetId;
  targeting.resolve(result);
}

// Several objects can share a square (object-arrange.js). Aiming at one of them asks which, in plain words, so a
// click near the crate never hits the barrel beside it by mistake; a lone object is picked at once.
function pickObjectInSquare(object, clickedId) {
  const targeting = app.targeting;
  const here = (app.state?.objects || []).filter(row => objectOn(row, object.x, object.y) && targeting.byTarget.has(row.id));
  if (here.length < 2) return pickTarget(here[0]?.id || object.id);
  if (clickedId) here.sort((a, b) => (b.id === clickedId) - (a.id === clickedId));
  const node = $("#ttHint");
  node.hidden = false;
  node.innerHTML = `<span></span>`;
  node.firstChild.textContent = `${targeting.group.label}: which object in this square?`;
  for (const row of here) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.objectChoice = row.id;
    button.textContent = `${row.name || "Object"} (${row.hp} of ${row.max_hp} hit points${row.blocks ? ", blocks the square" : ""})`;
    button.addEventListener("click", () => { if (app.targeting === targeting) pickTarget(row.id); });
    node.appendChild(button);
  }
  const back = document.createElement("button");
  back.type = "button";
  back.textContent = "Back";
  back.addEventListener("click", () => { if (app.targeting === targeting) hint(targeting.hintText); });
  node.appendChild(back);
}

// While a target is being chosen, decide what a pointer at `cell` is aimed at. A token covers the square
// under it, so a click on the token and a click on the square are the same aim and must answer the same way:
// an area centre first (the square belongs to the area even when a creature stands there), then a legal
// creature, then a legal object in the square, then a destination square. Both click handlers call this one
// function so the two answers cannot drift apart (Shatter Earth on a character's square).
function targetChoiceAt(cell) {
  const targeting = app.targeting;
  const here = place => place.x === cell.x && place.y === cell.y;
  const areas = targeting.areas.filter(option => here(option.area.center));
  const destinations = targeting.destinations.filter(option => here(option.destination));
  const occupant = actors().find(actor => actor.active && actor.position.x === cell.x && actor.position.y === cell.y);
  if (occupant && targeting.byTarget.has(occupant.entity_id) && !areas.length) return {targetId: occupant.entity_id};
  const object = !occupant && !areas.length && !destinations.length
    && (app.state?.objects || []).find(row => objectOn(row, cell.x, cell.y) && targeting.byTarget.has(row.id));
  if (object) return {object};
  const options = areas.length ? areas : destinations;
  const height = option => (option.area?.center || option.destination).z || 0;
  options.sort((a, b) => height(a) - height(b));
  return options.length ? {options, area: Boolean(areas.length)} : null;
}

// One square at several heights: which one is the player's to say.
function atHeight(option) {
  const {z} = option.area?.center || option.destination;
  const reached = (option.reaches || []).map(id => actorById(id)?.display_name).filter(Boolean);
  return {...option, label: (z ? `${z * 5} feet above ground` : "At ground level") + (reached.length ? `: reaches ${reached.join(", ")}` : "")};
}

// Commit the answer targetChoiceAt found. `clickedId` is the token the pointer landed on, when there was one,
// so an object sharing its square is picked before its neighbours.
function takeTargetChoice(choice, clickedId = null) {
  if (choice.targetId) {
    const object = objectById(choice.targetId);
    return object ? pickObjectInSquare(object, clickedId) : pickTarget(choice.targetId);
  }
  if (choice.object) return pickObjectInSquare(choice.object, clickedId);
  const targeting = app.targeting;
  app.targeting = null;
  hint(null);
  closeChoice();
  return targeting.resolve(choice.options.length === 1 ? act(choice.options[0].candidate_id)
    : chooseFromList(targeting.group, choice.options.map(atHeight)));
}

// A door says how it stands and offers what may be done with it. The menu lists only which door actions there are;
// the doors within reach are asked for here.
async function askDoor(object) {
  await Promise.all((app.menu?.actions || []).filter(group => group.lazy && group.source_definition_id.startsWith("system:door.")).map(expandGroup));
  const door = doorMenu(object, app.menu, app.state);
  const step = selectedMoves().some(row => row.destination.x === object.x && row.destination.y === object.y);
  if (!door.options.length && step) return onCellClick(object);
  const node = $("#ttHint");
  node.hidden = false;
  node.replaceChildren();
  const text = document.createElement('span');
  text.textContent = door.message;
  node.appendChild(text);
  const offer = (label, run) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.addEventListener('click', () => {
      if (app.busy || refuseCoveredView()) return;
      hint(null);
      void run();
    });
    node.appendChild(button);
  };
  if (step) offer("Step into the doorway", () => onCellClick(object));
  for (const option of door.options) offer(option.label, () => actOnce(option.candidate_id));
}

function onTokenClick(id, event) {
  if (!app.state) return;
  // Tokens cover squares too (including a Large chooser's own legal destination).
  // Board token events stop propagation, so answer using the pointer's grid cell here.
  if (app.mapPick) {
    const cell = board.cellAt(event.clientX, event.clientY);
    return cell ? answerMapPick(cell, id) : false;
  }
  if (app.busy) return;
  if (String(id).startsWith("item:")) return;  // a dropped weapon marker
  if (String(id).startsWith("object:") && !app.targeting) {
    if (refuseCoveredView()) return false;
    const object = objectById(id);
    return object?.interaction === "simple_door" ? askDoor(object) : onCellClick(board.cellAt(event.clientX, event.clientY));
  }
  if (app.targeting) {
    const targeting = app.targeting;
    const cell = board.cellAt(event.clientX, event.clientY);
    const choice = cell && targetChoiceAt(cell);
    // The token itself wins when it is a legal target and no area is aimed at its square; otherwise the
    // square decides, exactly as onCellClick does. Tokens cover the grid, so a click on a character's square
    // is often a click on its token.
    if (targeting.byTarget.has(id) && !choice?.area) {
      const object = objectById(id);
      if (object) return pickObjectInSquare(object, id);
      pickTarget(id);
    } else if (choice) takeTargetChoice(choice, id);
    else if (!phone.on) remindChoice();
    else toast("That token is not a legal target for this action.", true);
    return;
  }
  if (app.menu && app.showMoves && !event.shiftKey) {
    const cell = board.cellAt(event.clientX, event.clientY);
    const move = cell && selectedMoves().find(row => row.destination.x === cell.x && row.destination.y === cell.y);
    if (move) return moveTo(move);
  }
  app.pendingTurnSelection = null;
  if (event.shiftKey) { app.selected.has(id) ? app.selected.delete(id) : app.selected.add(id); }
  else { app.selected.clear(); app.selected.add(id); }
  app.picked = id;
  app.lastTarget = null;
  renderTokens();
  renderInspector();
  if (phone.on) phone.aim(id);
}

function selectActor(id) {
  if (!app.state || app.busy) return;
  app.pendingTurnSelection = null;
  app.selected.clear();
  app.selected.add(id);
  app.picked = id;
  app.lastTarget = null;
  renderTokens();
  renderInspector();
}


async function onCellClick(cell) {
  if (!cell) return;
  // A place choice is answered by clicking its square, and it is open while the fight is working on the last
  // action, so it is routed before the busy guard below. Any other click during that time is still ignored.
  if (app.mapPick) return answerMapPick(cell);
  if (app.busy || app.automaticRun) return;
  if (app.targeting) {
    // The square is answered by the same function a token covering it uses, so an area centre, a creature,
    // an object and a destination square resolve alike on occupied and empty squares.
    const choice = targetChoiceAt(cell);
    if (choice) takeTargetChoice(choice);
    else remindChoice();
    return;
  }
  const menu = app.menu;
  if (menu && app.showMoves) {
    const move = selectedMoves().find(row => row.destination.x === cell.x && row.destination.y === cell.y);
    if (move) return moveTo(move);
  }
}

// A move is shown the moment it is clicked -- its path and a pulsing outline where the token is going -- and the
// token itself only breathes, because the fight has not agreed to the move yet. It walks once, when the fight commits
// the move.
async function moveTo(move) {
  if (app.busy) return false;
  app.pendingMove = {actorId: app.menu?.actor_id, path: move.path || [], destination: move.destination};
  renderHighlights();
  try {
    return await act(move.candidate_id, app.moveMode === 'jump_down' ? {movement_mode: 'jump_down'} : null);
  } finally {
    app.pendingMove = null;
    renderHighlights();
  }
}

function onCellHover(cell) {
  const changed = (cell?.x !== app.hoverCell?.x) || (cell?.y !== app.hoverCell?.y);
  app.hoverCell = cell;
  if (app.targeting) {
    const actor = cell && actors().find(row => row.active && row.position.x === cell.x && row.position.y === cell.y);
    const object = cell && (app.state?.objects || []).find(row => row.hp !== 0 && objectOn(row, cell.x, cell.y));
    const id = actor?.entity_id || object?.id;
    app.hoverTarget = id && app.targeting.byTarget.has(id) ? id : null;
    const previews = (app.targeting.byTarget.get(app.hoverTarget) || [])
      .map(option => option.roll_previews?.[app.hoverTarget]?.text).filter(Boolean);
    hint(previews.length ? `${app.targeting.group.label}: ${[...new Set(previews)].join("; ")}` : app.targeting.hintText);
  }
  if (changed) renderHighlights({tokens: false});
}

// Drag your own token to a blue square to move.
function onTokenPointerDown(id, event) {
  if (app.busy || app.automaticRun || app.mapPick) return;
  const menu = app.menu;
  if (!menu || app.targeting || id !== menu.actor_id || event.button !== 0) return;
  app.dragMove = {id, startX: event.clientX, startY: event.clientY, moved: false};
  const move = moveEvent => {
    if (!app.dragMove) return;
    if (Math.hypot(moveEvent.clientX - app.dragMove.startX, moveEvent.clientY - app.dragMove.startY) > 6) app.dragMove.moved = true;
    if (app.dragMove.moved) onCellHover(board.cellAt(moveEvent.clientX, moveEvent.clientY));
  };
  const up = upEvent => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    const drag = app.dragMove;
    app.dragMove = null;
    if (drag?.moved) {
      const cell = board.cellAt(upEvent.clientX, upEvent.clientY);
      const target = cell && selectedMoves().find(row => row.destination.x === cell.x && row.destination.y === cell.y);
      if (target) moveTo(target);
      else if (cell) toast("You cannot move there this turn.", true);
    }
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
}

// ------------------------------------------------------------------ doing things
// Ask me reactions: a mode where manual reactions stop when a reaction can happen and hand priority over to the
// player, who then hits something to keep going. Nothing is committed until every prompt is answered; the same call
// is sent again with the answers so far.
// Nothing is said about the cost of an answer that costs nothing.
function costNow(prompt) {
  return prompt.cost === "none" ? "" : prompt.cost || "";
}

// What is asked and what it costs, then the answers (when the text lists them), then the full explanation.
function decisionText(prompt, answers = "") {
  return `<strong>${escapeHtml(prompt.reactor)}</strong>: <strong>${escapeHtml(prompt.reaction)}</strong>`
    + `<p>${paragraph(prompt.trigger || prompt.moment)}</p>`
    + (costNow(prompt) && `<p><strong>Cost now:</strong> ${paragraph(costNow(prompt))}</p>`) + answers
    + (prompt.summary ? `<p>${paragraph(prompt.summary)}</p>` : "") + rulesText(prompt);
}

function paragraph(text) {
  return escapeHtml(text || "").replace(/\n/g, "<br>");
}

function rulesText({summary, limits, table_note, rules}) {
  return (limits ? `<p><strong>Limits:</strong> ${paragraph(limits)}</p>` : "")
    + (table_note ? `<p><strong>At this table:</strong> ${paragraph(table_note)}</p>` : "")
    + (rules && rules !== summary ? `<details><summary>Full rules, targets and duration</summary><p>${paragraph(rules)}</p></details>` : "");
}

function spaceTokenCells(token) {
  // Legacy map payloads supplied only the anchor; newer pauses preserve footprints.
  return token.cells?.length ? token.cells : [token.position];
}

function spaceDescription(cell, map) {
  const dx = cell.x - map.origin.x, dy = cell.y - map.origin.y;
  const chooser = map.tokens.find(token => token.id === map.chooser_id);
  const ownSpace = chooser && spaceTokenCells(chooser).some(position => position.x === cell.x && position.y === cell.y);
  // Exact offsets distinguish equal-cost destinations, including moves that overlap
  // a large chooser's current footprint. Occupancy alone is not a destination.
  const large = chooser && spaceTokenCells(chooser).length > 1;
  const offset = (value, negative, positive) => value ? `${Math.abs(value)} square${Math.abs(value) === 1 ? "" : "s"} ${value < 0 ? negative : positive}` : "";
  const direction = [offset(dy, "north", "south"), offset(dx, "west", "east")].filter(Boolean).join(" and ");
  const where = direction
    ? `${direction} of ${large ? "your current top-left square" : "you"}${ownSpace ? ", currently part of your space" : ""}`
    : large ? "your current top-left square" : "your current square";
  const distanceTo = token => Math.min(...spaceTokenCells(token).map(position =>
    Math.max(Math.abs(position.x - cell.x), Math.abs(position.y - cell.y))));
  const occupants = map.tokens.filter(token => token.id !== map.chooser_id && distanceTo(token) === 0);
  const nearby = map.tokens.filter(token => token.id !== map.chooser_id
    && distanceTo(token) === 1);
  return where + (occupants.length ? `, occupied by ${occupants.map(token => token.name).join(", ")}`
    : nearby.length ? `, beside ${nearby.map(token => token.name).join(", ")}` : "");
}

function spaceOptionLabel(option, map) {
  const description = spaceDescription(option.cell, map);
  if (!option.label || option.label === option.id) return description;
  // Preserve a route's distance, costs and effects while replacing its coordinates.
  const coordinates = new RegExp(`(?<![\\d-])(?:cell:)?${option.cell.x}\\s*,\\s*${option.cell.y}(?!\\d)`, "g");
  const label = option.label.replace(coordinates, description);
  return label === option.label ? `${description}: ${label}` : label;
}

function spaceGrid(choice, many) {
  const map = choice.space_map;
  if (!map) return "";
  const chooser = map.tokens.find(token => token.id === map.chooser_id);
  const positions = [...(chooser ? spaceTokenCells(chooser) : [map.origin]), ...choice.options.map(option => option.cell)];
  const minX = Math.max(0, Math.min(...positions.map(cell => cell.x)) - 1);
  const minY = Math.max(0, Math.min(...positions.map(cell => cell.y)) - 1);
  const maxX = Math.min(map.width - 1, Math.max(...positions.map(cell => cell.x)) + 1);
  const maxY = Math.min(map.height - 1, Math.max(...positions.map(cell => cell.y)) + 1);
  const legal = new Map(choice.options.map(option => [`${option.cell.x},${option.cell.y}`, option]));
  const blocked = new Set(map.blocked.map(cell => `${cell.x},${cell.y}`));
  let squares = "";
  for (let y = minY; y <= maxY; y++) for (let x = minX; x <= maxX; x++) {
    const key = `${x},${y}`, option = legal.get(key);
    const tokens = map.tokens.filter(token => spaceTokenCells(token).some(cell => cell.x === x && cell.y === y));
    const face = tokens.map(token => token.name.split(/\s+/).filter(Boolean).slice(0, 2).map(word => word[0]).join("")).join(" / ");
    const label = (option ? spaceOptionLabel(option, map) : spaceDescription({x, y}, map)) + (blocked.has(key) ? ", wall" : "");
    const attributes = option ? `${many ? 'data-space-option' : 'data-option'}="${escapeHtml(option.id)}"${many ? ' aria-pressed="false"' : ''}` : "disabled";
    squares += `<button type="button" class="tt-space${option ? " is-legal" : ""}${blocked.has(key) ? " is-wall" : ""}${tokens.some(token => token.id === map.chooser_id) ? " is-chooser" : ""}" ${attributes} aria-label="${escapeHtml(label)}" title="${escapeHtml(label)}">${escapeHtml(face || (option ? "●" : ""))}</button>`;
  }
  return `<p class="tt-muted">North is up. Highlighted spaces are available. Your token has a gold outline. Each square is ${escapeHtml(map.square_size_ft || 5)} feet. Large creatures fill several squares; destinations are measured from their current top-left square.</p>`
    + `<div class="tt-space-scroll"><div class="tt-space-grid" role="group" aria-label="Choose a space on the map" style="grid-template-columns:repeat(${maxX - minX + 1},2.5rem)">${squares}</div></div>`
    + `<p class="tt-muted">Tokens: ${map.tokens.filter(token => spaceTokenCells(token).some(cell => cell.x >= minX && cell.x <= maxX && cell.y >= minY && cell.y <= maxY)).map(token => escapeHtml(token.name)).join(", ")}. You can also choose from the descriptions below.</p>`;
}

function askChoice(prompt) {
  // A choice riding the reaction transport (Exploit, Footwork...) is picked by name.
  // A choice is spatial only when the engine gave an option a square (its own cell or a square ID). Then the
  // map answers it, and a creature option in that choice is its token's square. A creature-only list, or a
  // text list, keeps its dialog. Older pending prompts may lack map_pick (or even cell). Decode only the
  // established transport shapes, never coordinates scraped from player text.
  const choice = prompt.choice;
  const explicitCell = option => option.cell || option.position || option.destination || option.area?.center;
  const idCell = option => {
    const match = /^(?:cell:)?(-?\d+),(-?\d+)(?:,(-?\d+))?$/.exec(option.id);
    return match ? {x: Number(match[1]), y: Number(match[2]), z: Number(match[3] || 0)} : null;
  };
  let options = (choice?.options || []).map(option => {
    const position = explicitCell(option) || idCell(option);
    return position ? {...option, cell: position} : option;
  });
  if (!options.some(option => option.cell)) return showChoiceDialog(prompt);
  options = options.map(option => {
    if (option.cell) return option;
    const actor = actorById(option.id);
    return actor?.position ? {...option, cell: actor.position, target_id: option.id} : option;
  });
  return mapPickChoice({...prompt, choice: {...choice, options}});
}

// Shared modal lifecycle for all reaction prompt renderers.
function wireReactionDialog(dialog, done, decline) {
  const cancelButton = dialog.querySelector("[data-cancel-ability]");
  const cancel = event => { event.preventDefault(); cancelAbilityChoice(); };
  const cancelOnMap = event => {
    if (!abilityChoiceActive() || abilityReserved()) return;
    event.preventDefault(); cancelAbilityChoice();
  };
  dialog.addEventListener("cancel", cancel);
  dialog.addEventListener("contextmenu", cancelOnMap);
  if (cancelButton) {
    cancelButton.hidden = abilityReserved();
    cancelButton.onclick = () => { if (!abilityReserved()) cancelAbilityChoice(); };
  }
  hint(null);  // the window asks now, and carries its own Cancel
  app.finishReaction = done;
  app.declineReaction = decline || null;
  return () => {
    dialog.removeEventListener("cancel", cancel);
    dialog.removeEventListener("contextmenu", cancelOnMap);
    if (cancelButton) { cancelButton.hidden = true; cancelButton.onclick = null; }
    if (app.finishReaction === done) app.finishReaction = null;
    if (app.declineReaction === decline) app.declineReaction = null;
  };
}

function howMany(choice) {
  return `Choose ${choice.minimum === choice.maximum ? choice.maximum : `${choice.minimum} to ${choice.maximum}`}.`;
}

function showChoiceDialog(prompt) {
  const dialog = $("#ttReaction"), choice = prompt.choice;
  const many = choice.maximum > 1;
  $("#ttReactionTitle").textContent = prompt.title || prompt.reaction;
  $("#ttReactionText").innerHTML = decisionText(prompt, (many ? `<p>${howMany(choice)}</p>` : "")
    + spaceGrid(choice, many)
    + `<div class="tt-choice-list" aria-label="${choice.space_map ? "Choose a space by description" : "Choices"}">${choice.options.map(option => {
      const label = choice.space_map ? spaceOptionLabel(option, choice.space_map) : option.label;
      const description = option.description && option.description !== option.label ? `<small>${escapeHtml(option.description)}</small>` : "";
      const text = `<span><b>${escapeHtml(label)}</b>${description}</span>`;
      return many
        ? `<label class="tt-tile"><input type="checkbox" value="${escapeHtml(option.id)}">${text}</label>`
        : `<button type="button" class="tt-tile" data-option="${escapeHtml(option.id)}">${text}</button>`;
    }).join("")}</div>`);
  const buttons = [...dialog.querySelectorAll("[data-answer]")];
  const hidden = buttons.map(button => button.hidden);
  return new Promise(resolve => {
    let settled = false, cleanup;
    const declineHere = () => { if (choice.allow_decline) done("DECLINE"); };
    const done = answer => {
      if (settled) return;
      settled = true;
      cleanup();
      dialog.close();
      buttons.forEach((button, index) => { button.hidden = hidden[index]; });
      resolve(answer);
    };
    cleanup = wireReactionDialog(dialog, done, choice.allow_decline ? declineHere : null);
    dialog.querySelectorAll("[data-option]").forEach(button => { button.onclick = () => done({selection: "USE", option_ids: [button.dataset.option]}); });
    if (many && choice.space_map) {
      const sync = () => dialog.querySelectorAll("[data-space-option]").forEach(button => {
        const input = [...dialog.querySelectorAll(".tt-choice-list input")].find(input => input.value === button.dataset.spaceOption);
        button.setAttribute("aria-pressed", String(!!input?.checked));
      });
      dialog.querySelectorAll(".tt-choice-list input").forEach(input => { input.onchange = sync; });
      dialog.querySelectorAll("[data-space-option]").forEach(button => { button.onclick = () => {
        const input = [...dialog.querySelectorAll(".tt-choice-list input")].find(input => input.value === button.dataset.spaceOption);
        input.checked = !input.checked; sync();
      }; });
    }
    for (const button of buttons) {
      if (button.dataset.answer === "USE") {
        button.hidden = !many;
        button.onclick = () => {
          const picked = [...dialog.querySelectorAll(".tt-choice-list input:checked")].map(input => input.value);
          if (picked.length < choice.minimum || picked.length > choice.maximum) { toast(howMany(choice), true); return; }
          done({selection: "USE", option_ids: picked});
        };
      } else {
        button.hidden = !choice.allow_decline;
        button.onclick = declineHere;
      }
    }
    if (!dialog.open) dialog.showModal();
  });
}

function askReactionInput(prompt) {
  app.restoreReactionButtons?.();
  $("#ttReaction").querySelectorAll("[data-answer]").forEach(button => { button.disabled = false; });
  if (prompt.alternatives) return askReactionMenu(prompt);
  if (prompt.choice) return askChoice(prompt);
  const dialog = $("#ttReaction");
  $("#ttReactionTitle").textContent = prompt.title || "Reaction";
  $("#ttReactionText").innerHTML = decisionText(prompt);
  return new Promise(resolve => {
    let cleanup;
    const done = answer => { cleanup?.(); dialog.close(); resolve(answer); };
    cleanup = wireReactionDialog(dialog, done, () => done("DECLINE"));
    dialog.querySelectorAll("[data-answer]").forEach(button => { button.onclick = () => done(button.dataset.answer); });
    if (!dialog.open) dialog.showModal();
  });
}

function reactionMenuAnswers(prompt, index, answer = "DECLINE") {
  const alternatives = prompt.alternatives || [prompt];
  const decisions = [];
  for (let i = 0; i < alternatives.length; i += 1) {
    decisions.push({...alternatives[i].context,
      ...(i === index ? (typeof answer === "string" ? {selection: answer} : answer) : {selection: "DECLINE"})});
    if (i === index) break;
  }
  return decisions;
}

// The answer for a map square picked from the reaction menu. A cancelled pick takes the menu's own cancel route
// (the same all-DECLINE answer as Skip), never a decision without a selection.
function reactionMenuMapAnswer(prompt, index, picked) {
  if (picked?.cancelled) return reactionMenuAnswers(prompt, -1);
  return reactionMenuAnswers(prompt, index, picked);
}

function reactionMenuRows(prompt) {
  const groups = [];
  prompt.alternatives.forEach((row, index) => {
    const source = row.context.reaction_source_id;
    const base = source.replace(/:mode:\d+$/, "");
    const key = `${row.context.reactor_id}:${row.context.checkpoint}:${base}:${row.useful_now !== false}`;
    let group = groups.find(value => value.key === key);
    if (!group) {
      group = {key, label: source === base ? row.reaction : row.reaction.split(" — ")[0], modes: []};
      groups.push(group);
    }
    group.modes.push({row, index});
  });
  // Preserve transport indexes even as the visible list and inline modes rank.
  for (const group of groups) {
    group.modes.sort((a, b) => Number(b.row.useful_now !== false) - Number(a.row.useful_now !== false)
      || (b.row.menu_priority || 0) - (a.row.menu_priority || 0));
    group.useful = group.modes.some(({row}) => row.useful_now !== false);
    group.priority = Math.max(...group.modes.map(({row}) => row.menu_priority || 0));
  }
  return groups.sort((a, b) => Number(b.useful) - Number(a.useful) || b.priority - a.priority);
}

function reactionMenuChoice(row, index) {
  const choice = row.choice;
  if (!choice) return "";
  if (choice.map_pick || choice.options.some(option => option.cell)) {
    return '<p>After pressing Use, choose the highlighted squares or creatures on the map.</p>';
  }
  const label = option => choice.space_map ? spaceOptionLabel(option, choice.space_map) : option.label;
  const options = choice.options.map(option => {
    const text = label(option) + (option.description && option.description !== option.label ? ` — ${option.description}` : "");
    return choice.maximum > 1
      ? `<label class="tt-tile"><input type="checkbox" value="${escapeHtml(option.id)}"><span>${escapeHtml(text)}</span></label>`
      : `<option value="${escapeHtml(option.id)}">${escapeHtml(text)}</option>`;
  }).join("");
  return `<div data-reaction-choice="${index}"><p>${howMany(choice)}</p>`
    + (choice.maximum > 1 ? options : `<select aria-label="${escapeHtml(row.reaction)} choice"><option value="">Choose one…</option>${options}</select>`)
    + `</div>`;
}

function askReactionMenu(prompt) {
  app.restoreReactionButtons?.();
  const dialog = $("#ttReaction"), groups = reactionMenuRows(prompt);
  $("#ttReactionTitle").textContent = "Choose your reaction";
  // Why you are asked stands once above the answers, and by an answer only where it differs.
  const why = row => `<p><strong>${escapeHtml(row.reactor)}</strong>: ${paragraph(row.trigger || row.moment)}</p>`, asked = why(prompt.alternatives[0]);
  const entry = (group, groupIndex) =>
      `<section class="tt-tile tt-reaction-entry" data-reaction-entry="${groupIndex}"><h3>${escapeHtml(group.label)}</h3>`
      + (group.modes.length > 1 ? `<label>Choose one mode <select data-reaction-mode="${groupIndex}" aria-label="${escapeHtml(group.label)} mode">${group.modes.map(({row, index}) =>
        `<option value="${index}">${escapeHtml(row.reaction.split(" — ").slice(1).join(" — "))}</option>`).join("")}</select></label>` : "")
      + group.modes.map(({row, index}, modeIndex) => `<div data-reaction-detail="${index}"${modeIndex ? " hidden" : ""}>`
        + (why(row) === asked ? "" : why(row)) + `<p>${paragraph(row.expected_effect || row.summary)}</p><p class="tt-muted">Cost: ${paragraph(row.cost)}</p>`
        + rulesText(row.expected_effect ? {...row, rules: row.rules || row.summary, summary: row.expected_effect} : row) + reactionMenuChoice(row, index) + `</div>`).join("")
      + `<button type="button" class="tt-tool tt-primary" data-reaction-use="${groupIndex}" aria-label="Use ${escapeHtml(group.label)}">Use</button></section>`;
  const relevant = groups.map((group, index) => group.useful ? entry(group, index) : "").join("");
  const other = groups.map((group, index) => !group.useful ? entry(group, index) : "").join("");
  $("#ttReactionText").innerHTML = asked
    + `<div class="tt-choice-list">${relevant || '<p>No reaction has a known useful effect now.</p>'}</div>`
    + (other ? `<details data-other-reactions><summary>Other reactions</summary><div class="tt-choice-list">${other}</div></details>` : "");
  const buttons = [...dialog.querySelectorAll("[data-answer]")];
  buttons.forEach(button => { button.disabled = false; });
  const previous = buttons.map(button => ({hidden: button.hidden, text: button.textContent, onclick: button.onclick}));
  app.restoreReactionButtons = () => {
    buttons.forEach((button, i) => {
      button.hidden = previous[i].hidden; button.textContent = previous[i].text;
      button.onclick = previous[i].onclick; button.disabled = false;
    });
    app.restoreReactionButtons = null;
  };
  app.closeReactionMenu = () => { dialog.close(); app.restoreReactionButtons?.(); app.closeReactionMenu = null; };
  return new Promise(resolve => {
    let settled = false;
    const done = answer => {
      if (settled) return;
      settled = true;
      buttons.forEach(button => { button.disabled = true; });
      // The loop updates this very card if more responses remain. Keep it open
      // while the request is in flight; its caller closes it on commit/error.
      if (!Array.isArray(answer) || answer.every(row => row.selection === "DECLINE")) app.closeReactionMenu();
      dialog.querySelectorAll("[data-reaction-use]").forEach(button => { button.disabled = true; });
      resolve(answer);
    };
    const decline = () => finish(reactionMenuAnswers(prompt, -1));
    let cleanup;
    const finish = answer => { cleanup?.(); done(answer); };
    cleanup = wireReactionDialog(dialog, finish, decline);
    const selectedIndex = groupIndex => {
      const select = dialog.querySelector(`[data-reaction-mode="${groupIndex}"]`);
      return select ? Number(select.value) : groups[groupIndex].modes[0].index;
    };
    dialog.querySelectorAll("[data-reaction-mode]").forEach(select => { select.onchange = () => {
      const group = groups[Number(select.dataset.reactionMode)];
      group.modes.forEach(({index}) => { dialog.querySelector(`[data-reaction-detail="${index}"]`).hidden = index !== Number(select.value); });
    }; });
    let choosingMap = false;
    dialog.querySelectorAll("[data-reaction-use]").forEach(button => { button.onclick = async () => {
      if (settled || choosingMap) return;
      const index = selectedIndex(Number(button.dataset.reactionUse)), row = prompt.alternatives[index];
      const answer = {selection: "USE"};
      if (row.choice) {
        if (row.choice.map_pick || row.choice.options.some(option => option.cell)) {
          choosingMap = true;
          dialog.close();
          const picked = await askChoice(row);
          choosingMap = false;
          // Cancelling the square follows the menu's cancel route, never a decision without a selection.
          finish(reactionMenuMapAnswer(prompt, index, picked));
          return;
        }
        const inputs = dialog.querySelector(`[data-reaction-choice="${index}"]`);
        answer.option_ids = row.choice.maximum > 1
          ? [...inputs.querySelectorAll("input")].filter(input => input.checked).map(input => input.value)
          : [inputs.querySelector("select").value].filter(Boolean);
        if (answer.option_ids.length < row.choice.minimum || answer.option_ids.length > row.choice.maximum) {
          toast(`${row.reaction}: ${howMany(row.choice)}`, true); return;
        }
      }
      finish(reactionMenuAnswers(prompt, index, answer));
    }; });
    buttons.forEach(button => {
      button.hidden = button.dataset.answer === "USE";
      if (!button.hidden) { button.textContent = "Skip"; button.onclick = decline; }
    });
    if (!dialog.open) dialog.showModal();
  });
}

function appendReactionAnswer(reactions, prompt, answer) {
  reactions.push(...(Array.isArray(answer) ? answer :
    [{...prompt.context, ...(typeof answer === "string" ? {selection: answer} : answer)}]));
}

async function askReaction(prompt, reserved = false, method) {
  const waiting = {prompt, matchId: app.matchId, reserved};
  // Preparation has no saved pending_action. Keep it while the decision it
  // previews is current; saved/submitted prompts instead follow the server's answer keys.
  const binding = !reserved && !app.abilityChoice?.submitted ? app.abilityChoice?.binding : null;
  waiting.changed = state => binding
    ? app.matchId !== waiting.matchId || Boolean(state?.pending_action) || Boolean(state?.presentation?.terminal)
      || !state?.menu || Object.keys(binding).some(key => state.menu[key] !== binding[key])
    : (method && method !== state?.pending_action?.method) || decisionChanged(prompt, state?.pending_action);
  const superseded = new Promise(resolve => {
    waiting.stop = state => resolve({superseded: true, state, preparation: Boolean(binding)});
  });
  app.waitingReaction = waiting;
  const close = () => {
    app.finishReaction?.("DECLINE");
    app.finishReaction = null;
    app.declineReaction = null;
    app.mapPick?.close?.("DECLINE");
    closeChoice();
  };
  try {
    for (;;) {
      const here = answersHere(prompt);
      // Choosing other fighters can move this question to or from this screen.
      const moved = new Promise(resolve => {
        waiting.viewChanged = () => { if (currentViewer().ready && answersHere(prompt) !== here) resolve(waiting); };
      });
      if (!here) hint(waitingFor(prompt), () => openViewerPicker(), "Choose fighters");
      const answer = await Promise.race([moved, superseded, ...(here ? [askReactionInput(prompt)] : [])]);
      if (!here) hint(null);
      if (answer !== waiting) return answer;
      close();
    }
  } finally {
    if (app.waitingReaction === waiting) app.waitingReaction = null;
    close();
  }
}

// The caller passes the choice it started with: a late continuation must never
// adopt a newer action's choice (or close its reaction dialog) through the global.
// reserved: the answers belong to a prompt the table already saved (auto-step, or a submitted choice).
async function withReactions(send, choice = app.abilityChoice, {reserved = false} = {}) {
  const cancelled = () => Boolean(choice?.cancelled);
  const reactions = [];
  try {
    for (let asked = 0; asked < 40; asked += 1) {
      // Preparation is read-only. Release its caller on Cancel even when the
      // transport never settles; the abandoned response cannot present choices.
      const result = await (choice?.cancellation
        ? Promise.race([send(reactions), choice.cancellation]) : send(reactions));
      if (cancelled()) return {status: "CANCELLED"};
      if (result.status !== "REACTION_REQUIRED") return result;
      await playEvents(result.events);
      if (cancelled()) return {status: "CANCELLED"};
      const answer = await askReaction(result.reaction, reserved || Boolean(choice?.submitted), result.state?.pending_action?.method);
      if (answer?.cancelled) return {status: "CANCELLED"};
      if (answer?.superseded) {
        // A remote change can invalidate a preview, but cannot commit this unsent action.
        if (answer.preparation) {
          await reconcileRemoteDecision(answer.state, true);
          return {status: "CANCELLED"};
        }
        return reconcileRemoteDecision(answer.state, false);
      }
      appendReactionAnswer(reactions, result.reaction, answer);
    }
    throw new Error("This action could not finish resolving choices. Reopen the fight to check its current turn before choosing another action. If it happens again, ask the GM for help.");
  } finally {
    if (app.abilityChoice === choice) app.closeReactionMenu?.();
  }
}

// A reload has no withReactions closure, so continue from the exact saved request and prompt.
async function resumePendingAction(pending, reserved = false, present = true) {
  if (!pending?.request || !pending?.reaction || (app.busy && !reserved)) return;
  if (!currentViewer().ready) return;
  app.busy = true;
  try {
    const reactions = [...(pending.reactions || [])];
    let prompt = pending.reaction;
    for (let asked = 0; asked < 40; asked += 1) {
      const answer = await askReaction(prompt, true, pending.method);
      if (answer?.cancelled) return {status: "CANCELLED"};
      if (answer?.superseded) {
        return await reconcileRemoteDecision(answer.state, present);
      }
      appendReactionAnswer(reactions, prompt, answer);
      const {movement_path, ...request} = pending.request;
      const endpoint = pending.method === "auto_step" ? "auto-step" : movement_path ? "movement-path/commit" : "act";
      if (movement_path) request.waypoints = movement_path;
      // The saved request binds the action, not this client's journal cursor.
      // Catch-up may have consumed events after the other client's saved after.
      const result = await api(`/api/tabletop/matches/${enc(app.matchId)}/${endpoint}`, {body: {...request, after: app.lastSequence, reactions}});
      if (result.status !== "REACTION_REQUIRED") {
        if (present) {
          if (result.state?.menu_pending) requestDeferredMenu(result.state);
          await playEvents(result.events, {finalizePause: true});
          render(result.state);
          gmNotice(result.events?.events || []);
        }
        return result;
      }
      await playEvents(result.events);
      prompt = result.reaction;
    }
    throw new Error("This action could not finish resolving choices. Reopen the fight to check its current turn before choosing another action.");
  } catch (error) {
    if (!await handleUnavailableFight(error)) {
      toast(error.message, true);
      if (error.status === 409) return await reconcileRemoteDecision(await readTableState(app.matchId), present);
      await refresh();
    }
  } finally {
    app.closeReactionMenu?.();
    if (!reserved) app.busy = false;
  }
}

// State reads do not consume the journal. Catch up before render advances its
// cursor, including when another client has reached a different pending choice.
// An act/autoStep caller presents the final result itself; a reload does it here.
async function reconcileRemoteDecision(state, present) {
  if (!state || !app.matchId) return {status: "CANCELLED", state: null, events: {events: []}};
  const events = await api(`/api/tabletop/matches/${enc(app.matchId)}/events?after=${app.lastSequence}`);
  if (state.pending_action) {
    await playEvents(events);
    render(state);
    gmNotice(events.events || []);
    return resumePendingAction(state.pending_action, true, present);
  }
  const result = {status: "COMMITTED", state, events};
  if (present) {
    await playEvents(events);
    render(state);
    gmNotice(events.events || []);
  }
  return result;
}

// The Items card on the corner of the map: what the fighter whose turn it is carries, Drop / Pick up, and weapons lying
// within reach (their own Pick up).
function renderItemsPanel() {
  let panel = document.getElementById("ttItems");
  const menu = app.menu, load = menu?.manual ? (app.state?.carrying || {})[menu.actor_id] : null;
  if (!app.showItems || !load) { panel?.remove(); return; }
  if (!panel) { panel = document.createElement("section"); panel.id = "ttItems"; panel.className = "tt-look tt-items"; $("#ttCorner").append(panel); }
  const weaponPickups = (menu.actions || []).filter(group => group.item === "weapon_pickup");
  const row = item => {
    const button = item.drop ? `<button type="button" class="tt-tool" data-act="${escapeHtml(item.drop)}">Drop</button>`
      : item.pickup ? `<button type="button" class="tt-tool tt-primary" data-act="${escapeHtml(item.pickup)}">Pick up</button>` : "";
    const state = item.worn ? "worn" : item.held ? "" : item.on_ground ? "on the ground" : "not carried";
    return `<li class="${item.on_ground ? "is-dropped" : ""}"${item.text ? ` tabindex="0" data-tip="${escapeHtml(item.text.replaceAll("**", ""))}"` : ""}><span>${escapeHtml(item.name)}${item.quantity > 1 ? ` ×${item.quantity}` : ""}`
      + `${state ? ` <em class="tt-muted">${state}</em>` : ""}</span><span class="tt-muted">${escapeHtml(item.weight_lb)} lb</span>${button}</li>`;
  };
  panel.innerHTML = `<div class="tt-items-head"><h2>Items</h2>`
    + `<span class="${load.over ? "tt-items-over" : "tt-muted"}">${escapeHtml(load.weight_lb)} / ${load.capacity_lb} lb`
    + `${load.over ? " · over capacity: Speed at most 5 ft" : ""}</span><button type="button" class="icon-btn" data-close aria-label="Close"></button></div>`
    + `<p class="tt-muted tt-items-note">Dropping is free. A dropped item lies at your feet until you pick it up (within 5 ft). Speed follows the load from the start of your next turn.</p>`
    + `<ul class="tt-items-list">${load.items.map(row).join("")}</ul>`
    + (weaponPickups.length ? `<h3 class="tt-items-sub">Within reach</h3><ul class="tt-items-list">${weaponPickups.map(group =>
      `<li><span>${escapeHtml(group.label)}</span><span></span><button type="button" class="tt-tool tt-primary" data-act="${escapeHtml(group.options[0].candidate_id)}">Pick up</button></li>`).join("")}</ul>` : "");
  panel.querySelector("[data-close]").append(icon("close"));
  panel.querySelector("[data-close]").addEventListener("click", () => { app.showItems = false; renderItemsPanel(); renderActionBar(); });
  panel.querySelectorAll("[data-act]").forEach(button => button.addEventListener("click", () => { button.disabled = true; void act(button.dataset.act); }));
}

function draftOptionRows(actorId) {
  const rows = (app.state?.shapes || {})[actorId] || [];
  return app.optionDraft?.matches(app.menu, app.matchId) ? app.optionDraft.project(rows) : rows;
}

function chooseLocalOption(candidateId) {
  if (!app.menu?.composition?.[candidateId]) return false;
  if (refuseCoveredView() || (app.busy && !app.instantToggles?.pending)) return true;
  if (!app.optionDraft?.matches(app.menu, app.matchId)) app.optionDraft = new OptionDraft(app.menu, app.matchId);
  app.optionDraft.choose(candidateId);
  app.composedAction = null;
  cancelTargeting();
  broadcastActors();
  renderActionBar();
  return true;
}

async function aimComposedAction(group, preferTargets) {
  if (refuseCoveredView()) return false;
  const draft = app.optionDraft;
  const revision = draft.revision;
  const request = draft.request(group.alias_of || group.source_definition_id, crypto.randomUUID());
  // This first preview is preparation too: own a cancellable token before the
  // transport starts, so a late response cannot reopen targeting or submit.
  const choice = {cancelled: false, working: true};
  if (app.abilityChoice) cancelAbilityChoice();
  choice.cancellation = new Promise(resolve => { choice.stop = () => resolve({status: "CANCELLED"}); });
  app.abilityChoice = choice;
  app.busy = true;
  refreshSequence++;
  document.body.classList.add("is-ability-choice", "is-working");
  hint("Preparing your ability options…", () => cancelAbilityChoice());
  let result;
  try {
    result = await Promise.race([
      api(`/api/tabletop/matches/${enc(app.matchId)}/composition/preview`, {body: request}), choice.cancellation,
    ]);
    if (choice.cancelled || app.abilityChoice !== choice || refuseCoveredView()
        || app.optionDraft !== draft || draft.revision !== revision
        || !draft.matches(app.menu, app.matchId)) return false;
  } catch (error) {
    if (!choice.cancelled) toast(error.message, true);
    return false;
  } finally {
    // Only this preparation may release its busy state and loading hint.
    // The target picker / act below will take ownership after a valid preview.
    if (app.abilityChoice === choice) {
      app.abilityChoice = null;
      app.busy = false;
      document.body.classList.remove("is-ability-choice", "is-working");
      hint(null);
    }
  }
  const groups = result.menu?.actions || [];
  if (!groups.length) { toast('This ability cannot be used with these choices right now. Change your options.', true); return false; }
  app.composedAction = {request, menu: result.menu};
  // All target variants remain reachable, using the existing local target/list chooser.
  const combined = {...group, ...groups[0], options: groups.flatMap(row => row.options),
    // The preview already issued the drafted candidates. Do not inherit the
    // base header's lazy flag and replace these with unmodified native ones.
    lazy: false, expanded_from_lazy: false,
    destination_choice: groups.every(row => row.destination_choice),
    placement_picker: groups.some(row => row.placement_picker), options_shown: undefined};
  return useGroup(combined, {preferTargets, composed: true});
}

async function act(candidateId, route = null, {instant = false, queued = false} = {}) {
  const composition = app.composedAction?.menu.actions.some(g => g.options.some(o => o.candidate_id === candidateId))
    ? app.composedAction : null;
  // Assisted confirmations and list/sheet buttons also arrive here directly.
  // A saved candidate cannot authorize ignoring a newer local configuration.
  if (!composition && !route && app.menu?.composition?.[candidateId]
      && chooseLocalOption(candidateId)) return true;
  if (!queued && !composition && app.instantToggles?.shouldQueue(app.state?.menu, candidateId, route))
    return app.instantToggles.run({app, candidateId, route,
      execute: (id, path, instant) => act(id, path, {instant, queued: true}), render, toast});
  if (!composition && !route && app.optionDraft?.dirty) {
    const group = app.menu?.actions.find(g => g.options.some(o => o.candidate_id === candidateId));
    if (group && group.economy !== 'NONE' && !group.source_definition_id?.startsWith('system:')) {
      const option = group.options.find(o => o.candidate_id === candidateId);
      return useGroup(group, {preferTargets: option.target_ids || []});
    }
  }
  const choice = {cancelled: false};
  // A newer press retires an unsent preparation only; a sent action is always applied.
  if (app.busy || app.abilityChoice?.submitted) { toast("Still working on your last action…"); return false; }
  if (app.abilityChoice) cancelAbilityChoice();
  choice.cancellation = new Promise(resolve => { choice.stop = () => resolve({status: "CANCELLED"}); });
  app.abilityChoice = choice;
  if (!instant) document.body.classList.add("is-ability-choice");
  if (!instant) hint("Preparing your ability…", () => cancelAbilityChoice());
  try {
  // Retain the exact player's target/options while refreshing a settings-only
  // version change. Never guess a different target if the fight also moved on.
  const oldMenu = app.state?.menu;
  const choiceMatchId = app.matchId;
  const oldGroup = oldMenu?.actions?.find(g => g.options?.some(o => o.candidate_id === candidateId));
  const oldOption = oldGroup?.options.find(o => o.candidate_id === candidateId);
  const oldMove = oldMenu?.moves?.find(o => o.candidate_id === candidateId);
  // Which actions carry the local settings into the next menu. The draft itself is read when the reply
  // applies: a modifier chosen while an instant toggle is in flight belongs to this same turn too.
  const keepsDraft = !composition && (oldGroup?.source_definition_id?.startsWith('system:')
    || oldGroup?.economy === 'NONE' || oldMove);
  const draftRound = app.state?.presentation?.round_number;
  // Typed No-action activations also return the next menu with their commit.
  // Selectors approved by composition were already handled locally above.
  const freeChoice = !composition && !route && !oldMove && oldGroup?.economy === "NONE";
  const versionBefore = oldMenu?.state_version;
  try { await Promise.race([synchronizePresets(), choice.cancellation]); }
  catch (error) { toast(error.message, true); return false; }
  if (choice.cancelled || app.abilityChoice !== choice || app.matchId !== choiceMatchId) return false;
  if (versionBefore !== app.state?.menu?.state_version) {
    if (composition) { toast("The fight changed. Choose your options again.", true); return false; }
    if (oldMenu?.actor_id !== app.state?.menu?.actor_id) {
      toast("The fight changed. Choose your action again.", true); return false;
    }
    if (candidateId === oldMenu?.end_turn) candidateId = app.state?.menu?.end_turn;
    else if (oldMove) {
      const move = app.state?.menu?.moves?.find(o => JSON.stringify(o.destination) === JSON.stringify(oldMove.destination));
      if (!move || (route && (!move.can_jump_down || JSON.stringify(move.path) !== JSON.stringify(oldMove.path)))) {
        toast("The fight changed. Choose where to move again.", true); return false;
      }
      candidateId = move.candidate_id;
    }
    else {
      const matches = app.state?.menu?.actions?.find(g => g.source_definition_id === oldGroup?.source_definition_id)?.options.filter(o =>
        ["target_ids", "option_ids", "destination", "label"].every(k => JSON.stringify(o[k]) === JSON.stringify(oldOption?.[k]))) || [];
      if (matches.length !== 1) { toast("The fight changed. Choose the attack and its target again.", true); return false; }
      candidateId = matches[0].candidate_id;
    }
  }
  if (app.busy) { toast("Still working on your last action…"); return false; }
  if (!app.state?.menu) return false;
  const menu = composition?.menu || app.state.menu;
  // The disposable composition menu has already advanced for its settings.
  // Invalidate against the original live decision, not that projected version;
  // keep the projected menu below for preparing and submitting the candidate.
  const liveDecision = composition?.request || menu;
  choice.binding = {actor_id: liveDecision.actor_id, decision_id: liveDecision.decision_id, state_version: liveDecision.state_version};
  app.busy = true;
  choice.working = true;
  refreshSequence++;
  if (!instant) document.body.classList.add("is-working");
  try {
    const actionMatchId = app.matchId;
    const base = `/api/tabletop/matches/${enc(actionMatchId)}`;
    let endpoint = 'act';
    let actionRequest = {candidate_id: candidateId, decision_id: menu.decision_id, state_version: menu.state_version};
    if (composition) actionRequest.composition = composition.request;
    if (!composition) actionRequest.menu_read = {...menuReadFor(actionMatchId), menu: freeChoice};
    const deferred = menu.moves?.find(row => row.candidate_id === candidateId && row.deferred_route);
    if (deferred) {
      // Like the Jump down quote, Cancel releases this preview at once; a late answer is ignored.
      const quote = await Promise.race([api(`${base}/movement-destination/preview`, {body: {
        decision_id: menu.decision_id, state_version: menu.state_version, actor_id: menu.actor_id,
        destination: deferred.destination, movement_mode: deferred.movement_mode,
      }}), choice.cancellation]);
      if (choice.cancelled || app.abilityChoice !== choice) return false;
      if (app.matchId !== actionMatchId || app.state?.menu?.decision_id !== menu.decision_id
          || app.state?.menu?.state_version !== menu.state_version) {
        toast('The fight changed. Choose where to move again.', true); return false;
      }
      if (!quote.candidate?.candidate_id) return false;
      deferred.path = quote.candidate.canonical_path;
      deferred.hazard_exposure = !!quote.candidate.metadata?.hazard_exposure;
      deferred.route_candidate_id = quote.candidate.candidate_id;
      endpoint = 'movement-path/commit';
      actionRequest = {...actionRequest, candidate_id: quote.candidate.candidate_id,
        actor_id: menu.actor_id, waypoints: deferred.path, movement_mode: deferred.movement_mode};
      if (app.pendingMove) app.pendingMove.path = deferred.path;
      renderHighlights();
    }
    if (route) {
      const move = menu.moves?.find(row => row.candidate_id === candidateId);
      if (route.movement_mode !== 'jump_down' || !move?.can_jump_down) {
        throw new Error('Choose an available Jump down route again.');
      }
      const quoteRequest = {decision_id: menu.decision_id, state_version: menu.state_version,
        actor_id: menu.actor_id, waypoints: move.path, movement_mode: 'jump_down'};
      const quote = await Promise.race([
        api(`${base}/movement-path/preview`, {body: quoteRequest}), choice.cancellation,
      ]);
      if (choice.cancelled) return false;
      // Quoting is read-only, but the active decision can change during the round trip.
      if (app.matchId !== actionMatchId || app.state?.menu?.decision_id !== menu.decision_id
          || app.state?.menu?.state_version !== menu.state_version) {
        toast('The fight changed. Choose where to jump down again.', true); return false;
      }
      if (!quote.candidate?.candidate_id) throw new Error('The fight could not confirm this Jump down route. Choose it again.');
      endpoint = 'movement-path/commit';
      actionRequest = {...quoteRequest, candidate_id: quote.candidate.candidate_id, menu_read: actionRequest.menu_read};
    }
    if (endpoint === 'act') {
      const group = menu.actions?.find(g => g.options.some(o => o.candidate_id === candidateId));
      const option = (group?.options || menu.moves)?.find(o => o.candidate_id === candidateId);
      actionRequest.source = group?.source_definition_id || (option ? 'system:combat.movement' : 'system:combat.turn');
      actionRequest.destination = option?.destination;
    }
    if (!instant) hint("Loading ability choices…", () => cancelAbilityChoice());
    const result = await withReactions(async reactions => {
      if (choice.cancelled) return {status: "CANCELLED"};
      // Drafted settings are saved with their action, so its choices are gathered before it is sent.
      if (composition && !choice.submitted) {
        const prepared = await api(`${base}/prepare`, {body: {
          ...actionRequest, after: app.lastSequence, reactions,
        }});
        if (choice.cancelled) return {status: "CANCELLED"};
        if (prepared.status !== "PREPARED" && !(prepared.reaction && !answersHere(prepared.reaction))) return prepared;
      }
      // The action is on its way: Cancel is no longer offered, and whatever the server answers is applied below.
      // A choice it asks for reserves nothing (gather), so the player can cancel there.
      const gather = endpoint === 'act' && !composition && !choice.saved;
      choice.submitted = true;
      if (!instant) hint("Applying your ability…", null);
      const submit = gather => api(`${base}/${endpoint}`, {body: {
        ...actionRequest, after: app.lastSequence, reactions, ...(gather ? {gather} : {}),
      }});
      const answer = await submit(gather);
      if (!gather || answer.status !== "REACTION_REQUIRED") return answer;
      if (answersHere(answer.reaction)) { choice.submitted = false; return answer; }
      // Another player answers this one: the table must hold the action for the question to reach their screen.
      choice.saved = true;
      return submit(false);
    }, choice);
    if (result.status === "CANCELLED") {
      // The final submission may have saved its standing choices before a reaction was declined. Retire that draft
      // rather than replaying toggles.
      if (composition) await refresh();
      else if (result.state) render(result.state);
      return false;
    }
    if (app.matchId !== actionMatchId) return false;
    if (instant && result.status !== 'COMMITTED') throw new Error(result.reason || result.message || 'The fight refused this ability.');
    refreshSequence++;
    const committed = result.status === "COMMITTED";
    // Keep the menu on screen while its events play; the busy flag blocks a second press meanwhile.
    if (!(freeChoice && committed && result.state?.menu)) {
      app.menu = null;
      app.state = {...app.state, menu: null};
      invalidateTargeting();
      renderActionBar();
    }
    // Start the next menu read now so it overlaps playback; the fetched
    // state applies after playback (see requestDeferredMenu).
    if (committed && result.state?.menu_pending) requestDeferredMenu(result.state);
    await playEvents(result.events, {finalizePause: true});
    if (app.matchId !== actionMatchId) return false;
    if (committed) {
      if (keepsDraft && app.optionDraft) app.pendingOptionDraft = {draft: app.optionDraft, matchId: actionMatchId, round: draftRound};
      render(result.state);
    } else await refresh();
    gmNotice(result.events?.events || []);
    return true;
  } catch (error) {
    if (choice.cancelled) return false;
    if (instant) throw error;
    if (!await handleUnavailableFight(error)) {
      toast(error.message, true);
      await refresh();
    }
    return false;
  } finally {
    if (app.abilityChoice === choice) {
      app.busy = false;
      document.body.classList.remove("is-working");
    }
  }
  } finally {
    if (app.abilityChoice === choice) {
      app.abilityChoice = null;
      document.body.classList.remove("is-ability-choice");
      if (!app.targeting && !app.mapPick && !app.listPick) hint(null);
    }
  }
}

// An ability the fight runs nothing for: a player's own use of
// one says so on screen, not only in the log.
function gmNotice(events) {
  const notice = riderNotice(events, GM_ONLY_EVENTS);
  if (notice) toast(notice);
}

async function autoStep() { return play(); }

async function play() {
  if (app.automaticRun || app.busy || !app.matchId || !app.state
      || app.state.pending_action || app.menu || presentation()?.terminal) return false;
  const current = actorById(presentation()?.current_actor_id);
  if (current?.active !== false && isManualActor(current)) return false;
  const matchId = app.matchId;
  const run = {matchId};
  app.automaticRun = run;
  app.playing = true;
  renderActionBar();
  try {
    const result = await automaticTurn({
      start: () => api(`/api/tabletop/matches/${enc(matchId)}/automatic-run`, {body: {}}),
      observe: () => fightStream.observeStatus(() => api(`/api/tabletop/matches/${enc(matchId)}/seat-status`)),
      wait: sleep,
      current: () => app.matchId === matchId && app.automaticRun === run,
      status: value => { app.seatStatus = value; app.userPaused = Boolean(value.paused); },
    });
    if (result?.status === "ERROR") {
      app.userPaused = true;
      toast(result.text, true);
    }
    return !!result && result.status !== "ERROR";
  } catch (error) {
    app.userPaused = true; // an uncertain command is never resubmitted
    if (!await handleUnavailableFight(error)) toast(error.message, true);
    return false;
  } finally {
    if (app.automaticRun === run) {
      app.automaticRun = null;
      app.playing = false;
      if (app.matchId === matchId) await refresh();
    }
  }
}

// In a fight with a fighter you play, AI turns run by themselves; Pause holds them until your next turn.
// An all-AI fight starts by itself when it is created; opening a saved one just shows it until Play.
function hasManualFighter() {
  return (presentation()?.actors || []).some(actor => actor.active !== false && isManualActor(actor));
}

// A screen plays only the fighters chosen on it; the Game Master, and a computer that has chosen nobody, plays them all.
function playsHere(actor) {
  return isGMView() || isOwnedActor(actor) || !phone.on && !currentViewer().ready;
}

function scheduleAutoPlay() {
  if (serverDriving(app.seatStatus)) return;  // the server honours this fight's persisted Pause
  if (app.menu) app.userPaused = false;
  setTimeout(() => {
    if (!serverDriving(app.seatStatus) && currentViewer().ready && !app.userPaused && !app.playing && !app.busy && app.matchId && app.state && !app.state.pending_action && !app.menu
        && !presentation()?.terminal && ((automaticSlot(actorById(presentation()?.current_actor_id))
          && isManualActor(actorById(presentation()?.current_actor_id)))
          || (!isManualActor(actorById(presentation()?.current_actor_id)) && (hasManualFighter() || app.newFight === app.matchId)))) play();
  }, 60);
}

// The ids of creatures in the browser's remembered squares, kept beside the memory (same match, viewer and fog).
function tokenIdsKey(matchId, fog) { return `tt-fog-token-ids:${matchId}:${viewerStore.viewId}:${fog}`; }
function rememberedTokenIds(matchId, fog) {
  try {
    const ids = JSON.parse(preferenceStorage?.getItem(tokenIdsKey(matchId, fog)) ?? "null");
    return Array.isArray(ids) ? ids.slice(0, 400).map(String) : null;
  } catch { return null; }
}

// The state an action's answer shows: the same fog audience and compact transport as readTableState.
function menuReadFor(matchId, fog = app.fog) {
  const read = {fog: true, compact: true};
  const binding = viewerStore.read(matchId);
  if (binding?.role === "player") {
    if (fog === "own") read.fog_view = "own";
    read.fog_actor_ids = [...(binding.actor_ids || [])];
  }
  return read;
}

async function readTableState(matchId, fog = app.fog, includeMenu = true) {
  // Always retain server perception, even for an explicit GM. A local change
  // back to a player can then mask the cached state immediately, before any await.
  const query = new URLSearchParams({fog: "true", include_menu: String(includeMenu)});
  // In the common own-view mode, the server only needs eyes owned by this
  // screen. It expands the bound fighters to their active summons and applies
  // the existing fallen-fighter ally fallback from the same fight state.
  const binding = viewerStore.read(matchId);
  if (binding?.role === "player") {
    // The binding is also the private information audience, independently of
    // which eyes the player chooses for the map geometry.
    if (fog === "own") query.set("fog_view", "own");
    for (const actorId of binding.actor_ids || []) query.append("fog_actor_ids", actorId);
  }
  // Creatures this browser remembers in the fight. The server answers only which of them are still in it, so
  // no other creature's id is ever published. Absent until the browser has recorded a snapshot (then nothing is purged).
  const remembered = rememberedTokenIds(matchId, fog);
  if (remembered) for (const id of remembered) query.append("remembered_ids", id);
  // Only this desktop renderer expands compact route grids; every other client keeps full moves.
  const path = compactStatePath(`/api/tabletop/matches/${enc(matchId)}/state?${query}`);
  try { return await api(path); }
  catch (error) {
    if (error.status !== 409 || error.code !== "COMBAT_CONTENT_NOT_READY") throw error;
    await sleep(250);
    return api(path);  // read only; never replay an action after a failed response
  }
}

// An unchanged table is not drawn again: that would cancel a target pick and keep the weather awake.
// Compare the whole public state so changes without an event (prompts, seats,
// sight or a suspended action) still get the normal render path.
function renderObservedState(state) {
  if (reconcileViewerIdentity() && app.state) renderTokens();
  // Compare against the state as received, not the movement-expanded copy render() stored.
  const drawn = app.receivedState?.shown === app.state ? app.receivedState : {received: app.state};
  if (app.state && JSON.stringify({...state, tokens: drawn.received.tokens}) === JSON.stringify(drawn.received)) {
    // A new portrait must not cancel a target pick or rebuild the action bar.
    if (JSON.stringify(state.tokens) !== JSON.stringify(drawn.received.tokens)) {
      app.state.tokens = drawn.received.tokens = state.tokens;
      renderTokens();
      renderInitiative();
      renderInspector();
      phone.update();
    }
    if (app.menu?.manual) {
      // Keep the player's rules, focus, scroll and target pick intact. Playback
      // is separate from combat state; only its existing status text can change.
      const dock = app.docks.get(app.menu.actor_id);
      if (dock) dock.note.textContent = pausedNote();
      return;
    }
    if (drawn.seats === JSON.stringify(app.seatStatus)) return scheduleAutoPlay();
  }
  render(state);
}

// The two read endpoints are independent. If a commit lands between them, fetch
// only the missing tail before rendering its state, and leave later events for
// the next poll. Usually their cursors agree: no extra read or delay is added.
async function eventsThroughState(events, state, matchId) {
  // A broken/older feed must never prevent displaying the authoritative snapshot.
  // Do not animate unsequenced rows repeatedly or invent their journal positions.
  if (!Number.isSafeInteger(events.last_sequence) || !Array.isArray(events.events)
      || events.events.some(row => !Number.isSafeInteger(row.event_sequence))) {
    return {events: [], dice: [], last_sequence: state.last_sequence};
  }
  if (state.last_sequence <= (events.last_sequence || 0)) return events;
  const tail = await api(`/api/tabletop/matches/${enc(matchId)}/events?after=${events.last_sequence || 0}`);
  if (!Number.isSafeInteger(tail.last_sequence) || !Array.isArray(tail.events)
      || tail.events.some(row => !Number.isSafeInteger(row.event_sequence))) {
    return {...events, last_sequence: state.last_sequence};
  }
  return {...events, events: [...(events.events || []), ...(tail.events || [])]
    .filter(row => row.event_sequence <= state.last_sequence),
    dice: [...(events.dice || []), ...(tail.dice || [])], last_sequence: state.last_sequence};
}

async function refresh({observe = false, choiceRead = null} = {}) {
  // Refresh advances an on-screen table; while loadMatch clears it, its own reads update it.
  if (!app.matchId || !app.state || app.loadingMatch || app.automaticRun) return;
  if (observe && app.optionDraft && !app.waitingReaction) return pollTable();
  // Do not supersede a slow on-demand menu read on every poll tick.
  if (observe && deferredMenuRead?.matchId === app.matchId) return deferredMenuRead.promise;
  const request = ++refreshSequence;
  const matchId = app.matchId, fog = app.fog;
  const isCurrent = () => !choiceRead?.cancelled && request === refreshSequence && app.matchId === matchId && app.fog === fog;
  try {
    const events = await api(`/api/tabletop/matches/${enc(matchId)}/events?after=${app.lastSequence}`);
    if (!isCurrent()) return;
    // Read the state after its event prefix, so a concurrent commit cannot make
    // that prefix newer than the snapshot we are about to display. Same two reads.
    const [state] = await Promise.all([readTableState(matchId, fog), loadSeats()]);
    if (!isCurrent()) return;
    const complete = await eventsThroughState(events, state, matchId);
    if (!isCurrent()) return;
    await playEvents(complete);
    if (!isCurrent()) return;
    if (app.waitingReaction?.changed(state)) {
      app.waitingReaction.stop(state);
    }
    if (observe) renderObservedState(state);
    else render(state);
    resumeServerPrompt(state);
  } catch (error) {
    if (isCurrent() && !await handleUnavailableFight(error, matchId)) toast(error.message, true);
  }
}

async function changeSide(actorId, team) {
  if (app.busy) { toast("Still working on your last action…"); return; }
  try {
    await api(`/api/tabletop/matches/${enc(app.matchId)}/side`, {body: {actor_id: actorId, team_id: team}});
    await refresh();
  } catch (error) { toast(error.message, true); }
}

async function setControl(actorId, mode) {
  if (app.busy) { toast("Still working on your last action…"); return; }
  const actor = actorById(actorId);
  if (!actor?.primary_combatant) return;
  try {
    if (isModelSeat(app.seatStatus, actorId)) {
      // Taking a fighter back from a model is a seat change, so the server stops driving it.
      await api(`/api/tabletop/matches/${enc(app.matchId)}/seat`, {body: {actor_id: actorId, control: ["MANUAL", "SUGGESTED"].includes(mode) ? "MANUAL" : "AI"}});
      await loadSeats();
      if (mode === "SUGGESTED") await api(`/api/combat/matches/${enc(app.matchId)}/controller-mode`, {body: {actor_id: actorId, controller_mode: mode}});
    } else {
      await api(`/api/combat/matches/${enc(app.matchId)}/controller-mode`, {body: {actor_id: actorId, controller_mode: mode}});
    }
    app.playerChanged?.(actorId, mode);
    toast(`${actorById(actorId)?.display_name} is now played by ${PLAYERS[mode]}.`);
    await refresh();
    // A fighter handed to Local AI on its current turn should not wait for Play
    // or another refresh cycle before the AI starts acting.
    if (mode === "LOCAL_AUTO" && presentation()?.current_actor_id === actorId) await autoStep();
  } catch (error) { toast(error.message, true); }
}

// The pop-out sheet was told "It is not Tabik Damu's turn to act."
// while the table was waiting for that same fighter to choose where to centre a Darkness. This
// window's cached state cannot tell a finished turn from an open prompt, a window that is simply
// behind, or a fight still loading, so name the real reason in plain words.
function refusalFor(actorId) {
  if (!app.matchId) return "No fight is open. Open a fight from Fights.";
  const name = actorById(actorId)?.display_name || "that character";
  if (app.pendingChoice || app.state?.pending_action) return pendingChoiceText();
  const current = presentation()?.current_actor_id;
  if (current && current !== actorId) {
    const whose = actorById(current)?.display_name;
    return whose ? `It is ${whose}'s turn to act, not ${name}'s. Wait until it is your turn.`
                 : `It is not ${name}'s turn to act.`;
  }
  if (!app.state) return "The table is still loading this fight. Try again in a moment.";
  return "The table has moved on since this window last updated. Press the action again.";
}

// Every press a player makes, on the table or on a sheet in another window, goes through here, so a refusal is said once,
// here, and no caller can forget it. Lower-level action flows may already report an error or be cancelled.
async function pressButton(button, actorId, targetId) {
  const result = await runButton(button, actorId, {targetId});
  if (!result.ok && !result.handled && result.message) toast(result.message, true);
  return result;
}

// Buttons from the action bar or the pop-out sheet; combos run their steps in order.
// `targetId`: the player chose this target, and saw how the roll would be made, before the ability.
async function runButton(button, actorId, {targetId = null, reread = false} = {}) {
  if (button.kind === "roll") { await localRoll(actorId, button.label, button.roll.expression); return {ok: true}; }
  try { await synchronizePresets(); }
  catch (error) { return {ok: false, message: error.message}; }
  const menu = app.menu;
  // While a toggle is in flight only another stored-setting toggle may queue behind it; every other
  // button (ability versions included) keeps the busy guard.
  const storedSetting = !button.shape && menu?.actions?.some(row =>
    row.source_definition_id === button.combat?.source_definition_id && row.stores_setting === true);
  if (app.busy && !(app.instantToggles?.pending && storedSetting)) return {ok: false, message: "Still working on your last action…"};
  const actor = actorById(actorId);
  if (actor && !isManualActor(actor)) {
    return {ok: false, message: `${actor.display_name} is played by the AI - take control with the You/AI switch.`};
  }
  if (!menu || menu.actor_id !== actorId) {
    // The table window and every pop-out sheet hold their own copy of the fight, so this one can be
    // simply behind. Re-read it once before refusing, so a stale window is not told its fighter
    // may not act. The retry is bounded, so a real refusal still names its real reason.
    if (!reread) { await refresh(); return runButton(button, actorId, {targetId, reread: true}); }
    return {ok: false, message: refusalFor(actorId)};
  }

  if (button.kind === "combo") {
    for (const step of button.steps || []) {
      if (step.roll) { await localRoll(actorId, step.label || button.label, step.roll); continue; }
      const sheet = await sheetFor(actorId);
      const inner = (sheet?.buttons || []).find(row => row.id === step.button);
      if (!inner) return {ok: false, message: `Unknown step ${step.button}`};
      const result = await runButton(inner, actorId, {targetId});
      if (!result.ok) return {...result, message: `${button.label} stopped at ${inner.label}: ${result.message}`};
    }
    return {ok: true, message: `${button.label} done`};
  }
  if (button.combat?.end_turn) {
    if (!menu.end_turn) return {ok: false, message: "Cannot end the turn now"};
    return await actOnce(menu.end_turn) ? {ok: true, message: "Turn ended"} : {ok: false, message: "Cannot end the turn now", handled: true};
  }
  if (button.shape && button.variant_of) {
    // Area talents are standing choices, not uses of the ability they shape.
    //
    // Only area TALENTS arrive here. An augment is a different payload -- combat/tabletop.py _augment_button gives it
    // "augment: true" and no "shape" -- so it never matches this guard and goes down the ordinary action path below,
    // where its own free toggle candidate is submitted. Reading the "augments" list here as well would be a second,
    // unreachable interpretation of the same press.
    const base = button.variant_of.replace(/^act:/, "");
    const entry = draftOptionRows(actorId).find(row => row.base === base);
    const option = entry?.options.find(row => JSON.stringify(row.talents) === JSON.stringify(button.shape.talents));
    if (!option || (!option.active && !option.candidate_id)) {
      return {ok: false, message: `Could not choose ${button.modifier?.name || button.label} now`};
    }
    if (!option.active && !chooseLocalOption(option.candidate_id) && !await act(option.candidate_id)) {
      return {ok: false, message: `Could not choose ${button.modifier?.name || button.label} now`, handled: true};
    }
    return {ok: true, message: `${button.modifier?.name || button.label} chosen`};
  }
  const source = button.combat?.source_definition_id;
  if (menu.composition?.[source] && chooseLocalOption(source)) return {ok: true, message: `${button.label} chosen`};
  const group = menu.actions.find(row => row.source_definition_id === source) || menu.actions.find(row => row.alias_of === source)
    || (app.optionDraft?.dirty && source ? {source_definition_id: source, label: button.label, options: []} : null);
  if (!group) return {ok: false, message: app.state?.unavailable_reasons?.[button.id] || "This has no legal use right now."};
  const done = await useGroup(group, targetId ? {preferTargets: [targetId], previewed: true} : {preferTargets: preferredTargets()});
  return done ? {ok: true, message: `${button.label} used`} : {ok: false, message: `${button.label} not used`, handled: true};
}

async function localRoll(actorId, label, expression) {
  if (!app.rollLocal) return;
  try {
    const result = app.rollLocal(expression);
    if (app.dice && app.diceOn) app.dice.roll(result.groups, {label, modifier: result.modifier, total: result.total, kind: "check", discarded: result.discarded});
    appendTableLine(`${actorById(actorId)?.display_name || "Table"} rolled ${label}: ${result.text || result.total}`);
  } catch (error) { toast(`Roll failed: ${error.message}`, true); }
}

// ------------------------------------------------------------------ events: feed, paths, dice, damage
function feedClass(row) {
  const type = row.event_type;
  if (type === "DAMAGE_COMMITTED") return "is-damage";
  if (/_ROLLED$/.test(type)) return "is-roll";
  if (type === "HEALING_APPLIED") return "is-heal";
  if (type === "GM_RIDER") return "is-gm";
  if (type === "MATCH_ENDED" || type === "VICTORY_DECLARED") return "is-end";
  return "";
}

// "All details" ticked: every row, one line each. Off: one entry per action (feed-presentation.js foldSummary).
function appendFeed(rows) {
  const feed = $("#ttFeed");
  if (!$("#ttFeedDetail").checked) return appendSummary(feed, rows);
  for (const row of rows) feed.appendChild(feedLine(row));
  settleFeed(rows.length);
}

// One recorded row as its detailed line: the "All details" log, and an entry's detail when it is opened.
function feedLine(row) {
  const item = document.createElement("li");
  if (row.event_type === "INTENT_ACCEPTED") {
    item.className = "is-step";
    item.textContent = row.summary;
    return item;
  }
  item.className = feedClass(row);
  item.dataset.type = row.event_type;
  const text = String(row.summary || "");
  if (text.length > 240) {  // long GM riders: first line, click for the rest
    item.textContent = `${text.slice(0, 220)}… (more)`;
    item.title = "Click to show the full text";
    item.style.cursor = "pointer";
    item.addEventListener("click", () => { item.textContent = text; item.style.cursor = ""; }, {once: true});
  } else item.textContent = text;
  if (row.hover) item.title = row.hover;
  if (/_ROLLED$/.test(row.event_type)) {
    // A visible Advantage/Disadvantage label whose hover
    // lists the reasons underneath, one line per source, cancellation explained.
    const payload = row.raw?.payload || {};
    const sources = Array.isArray(payload.mode_sources) ? payload.mode_sources : null;
    const mode = payload.mode || "NORMAL";
    item.title = sources ? rollModeHover(mode, sources) : text;
    if (sources) {
      if (mode !== "NORMAL") item.textContent = text.replace(/\s*—\s*with (Advantage|Disadvantage)( \(.+\))?$/, "");
      item.prepend(rollModeLabel(mode, sources), document.createTextNode(" "));
    }
  }
  return item;
}

// The default log is a glanceable summary, one entry per action. Rows of the action at the bottom
// of the log extend that entry, so an action that arrives in two fetches stays one entry.
function appendSummary(feed, rows) {
  let added = 0;
  let turn = feed.lastElementChild?.summaryEntry?.turn;
  for (const entry of foldSummary(feed.lastElementChild?.summaryEntry || null, mapObjectFeed(rows))) {
    if (entry.kind === "turn") turn = entry.rows[0].actor_id;
    entry.turn = turn;
    if (!entry.item) {
      entry.item = document.createElement("li");
      entry.item.addEventListener("click", () => { entry.open = !entry.open; renderSummaryEntry(entry); });
      feed.appendChild(entry.item);
      added += 1;
    }
    renderSummaryEntry(entry);
  }
  settleFeed(added);
}

// Hover lists the action's detailed lines; a click opens them under the entry, exactly as "All details" shows them.
function renderSummaryEntry(entry) {
  const item = entry.item;
  item.summaryEntry = entry;
  item.dataset.type = "SUMMARY";
  item.summaryParts = visibleParts(entry, audience => isGMView() || audience.some(isOwnedActor));
  const pieces = summaryPieces({...entry, parts: item.summaryParts});
  item.hidden = !pieces.length;
  if (entry.kind === "turn") {
    item.className = "is-step";
    item.textContent = entry.text;
    return;
  }
  const colours = entry.parts.map(part => part.row && !part.head ? feedClass(part.row) : "");
  item.className = ["is-summary", ["is-damage", "is-heal", "is-roll", "is-gm", "is-end"].find(name => colours.includes(name)) || "",
    entry.open ? "is-open" : ""].filter(Boolean).join(" ");
  item.title = entry.rows.map(row => row.hover || row.summary).join("\n");
  item.replaceChildren(...pieces.map(piece => {
    if (piece.strong) {
      const strong = document.createElement("strong");
      strong.textContent = piece.text;
      return strong;
    }
    if (!piece.row) return document.createTextNode(piece.text);
    const span = document.createElement("span");
    span.className = `tt-feed-part ${feedClass(piece.row)}`.trim();
    span.textContent = piece.text;
    const payload = piece.row.raw?.payload || {};
    if (/_ROLLED$/.test(piece.row.event_type) && Array.isArray(payload.mode_sources)) span.title = rollModeHover(payload.mode || "NORMAL", payload.mode_sources);
    return span;
  }));
  if (entry.open) {
    const lines = document.createElement("ol");
    lines.className = "tt-feed-lines";
    lines.addEventListener("click", event => event.stopPropagation());  // a long line's own "(more)" click
    for (const row of entry.rows) lines.appendChild(feedLine(row));
    item.appendChild(lines);
  }
}

function appendTableLine(text) {
  const item = document.createElement("li");
  item.className = "is-table";
  item.textContent = text;
  $("#ttFeed").appendChild(item);
  settleFeed(1);
}

// The story follows its newest entries, always from the top of one: a longer one is read downwards. Scrolling up stops that, and
// a small button brings the newest back.
function settleFeed(added) {
  const feed = $("#ttFeed");
  feed.querySelector(".is-newest")?.classList.remove("is-newest");
  phone.say(feed)?.classList.add("is-newest");
  // Keep what you are reading where it is: the first line
  // on screen stays at the same height while old lines are trimmed. (Subtracting the trimmed height doubled the
  // browser's own scroll anchoring once the log passed 600 lines.)
  const anchor = !feedFollow.on && [...feed.children].find(li => li.offsetTop + li.offsetHeight > feed.scrollTop);
  const offset = anchor ? anchor.offsetTop - feed.scrollTop : 0;
  while (feed.children.length > 600 && feed.firstChild !== anchor) feed.firstChild.remove();
  if (feedFollow.on) return showNewest();
  if (anchor) feed.scrollTop = anchor.offsetTop - offset;
  feedFollow.unseen += added;
  const jump = $("#ttFeedJump");
  jump.textContent = `${feedFollow.unseen} new ${feedFollow.unseen === 1 ? "entry" : "entries"}`;
  jump.hidden = false;
}

// As many of the last entries as fit; the room below them lets the first of these stand at the very top.
function showNewest() {
  const feed = $("#ttFeed"), last = feed.lastElementChild, room = feed.clientHeight;
  Object.assign(feedFollow, {on: true, unseen: 0});
  $("#ttFeedJump").hidden = true;
  if (!last || !room) return;
  const end = last.offsetTop + last.offsetHeight;
  let first = last;
  while (first.previousElementSibling && end - first.previousElementSibling.offsetTop <= room) first = first.previousElementSibling;
  feed.style.paddingBottom = `${Math.max(0, room - end + first.offsetTop)}px`;
  feed.scrollTop = feedFollow.top = first.offsetTop;
}
$("#ttFeed").addEventListener("scroll", event => {
  if (event.target.scrollTop < feedFollow.top - 24) feedFollow.on = false;
  else if (!feedFollow.on) showNewest();
}, {passive: true});
$("#ttFeedJump").addEventListener("click", showNewest);
// The other page of the same panel: what the computer's fighters you watch, or as the Game Master any of them, thought.
const thinkers = () => actors().filter(actor => (isGMView() || isOwnedActor(actor)) && (!isManualActor(actor) || modelOwner(app.seatStatus, actor)));
const updateThinking = createThinking({list: $("#ttThinking"), state: () => app.state, fighters: () => thinkers().map(actor => actor.entity_id),
  nameOf: id => actorById(id)?.display_name || "A fighter",
  read: (match, query) => api(`/api/tabletop/matches/${enc(match)}/seat-decisions?${query}`)});
function showThinking() {
  const some = thinkers().length > 0;
  $("#ttThinkingTab").hidden = !some;
  $("#ttThinkingOpen").hidden = !some;
  if (!some && $(".tt-story").dataset.page === "thinking") return openPage("story");
  void updateThinking();
}
function openPage(page) {
  $(".tt-story").dataset.page = page;
  for (const button of document.querySelectorAll(".filter[data-page]")) button.setAttribute("aria-pressed", String(button.dataset.page === page));
  void updateThinking(true);
}
for (const button of document.querySelectorAll(".filter[data-page]")) button.addEventListener("click", () => openPage(button.dataset.page));
// The buttons that open the panel say which page they mean; the panel is on screen once the click is over.
$("#ttSaid").addEventListener("click", () => openPage("story"));
$("#ttThinkingOpen").addEventListener("click", () => setTimeout(() => { openPage("thinking"); phone.frame(); }));
// The arrow shrinks the story to its newest entry and makes it big again, as does a click on that entry. Your own turns start with it
// small, for the room your choices need, the others' with it big; each keeps the size you give it.
const story = $(".tt-story");
for (const [turn, size] of [["yours", "small"], ["others", "big"]]) story.dataset[turn] = readPreference(`tt-story-${turn}`) || size;
story.addEventListener("click", event => {
  const turn = $("#ttActionBar .tt-dock") ? "yours" : "others", small = story.dataset[turn] === "small";
  if (phone.on || !small && !event.target.closest("#ttStorySize")) return;
  event.stopPropagation();
  writePreference(`tt-story-${turn}`, story.dataset[turn] = small ? "big" : "small");
  void updateThinking();
}, true);
new ResizeObserver(() => { if (feedFollow.on) showNewest(); }).observe($("#ttFeed"));

// All callers (actions, AI and refresh) share one playback queue. Overlapping event
// responses are filtered only when their turn begins, after the previous run finishes.
function playEvents(result, options = {}) {
  const matchId = app.matchId;
  const next = (app.eventPlayback || Promise.resolve()).then(() => {
    if (app.matchId === matchId) return playEventBatch(result, options);
  });
  app.eventPlayback = next.catch(() => {});
  return next;
}

async function playEventBatch(result, {finalizePause = false} = {}) {
  if (!result) return;
  const matchId = app.matchId;
  const events = (result.events || []).filter(row => row.event_sequence == null || row.event_sequence > app.lastSequence);
  appendFeed(events);
  const dice = new Map((result.dice || []).map(row => [row.roll_id, row]));
  const positions = new Map(actors().map(actor => [actor.entity_id, actor.position])), strike = board.strikes(events);
  // Every step plays at the one pace, also when several arrive together: each shows its walk and its first four rolls.
  let rolled = 0, step = null;
  for (const row of events) {
    if (app.matchId !== matchId) return;
    if (row.raw?.transaction_id !== step) { step = row.raw?.transaction_id; rolled = 0; }
    const payload = row.raw?.payload || {};
    strike(row);
    if (row.event_type === "MOVEMENT_COMMITTED" && Array.isArray(payload.path)) {
      // The fight has committed this move, so it is drawn once along the path it recorded: a steady walk, or a blink
      // for a teleport. Nothing moves before this, so there is no jump and no replay.
      // Hold the event's destination until an equally recent state arrives. Board
      // animation owns intermediate frames; selection/hover renders cannot rewind it.
      app.movePositions ||= new Map();
      const pause = app.movePositions.get(row.actor_id);
      // Keep the boundary across the entire replay prefix, not just its first
      // movement event. Event/index identity also distinguishes repeated squares
      // and altitude; never infer an occurrence from x/y.
      const cursor = pause?.pause && pause.cursor;
      if (pause?.pause && (!cursor || row.event_sequence < cursor.event_sequence
          || (row.event_sequence === cursor.event_sequence && cursor.path_index >= payload.path.length - 1))) {
        if (payload.destination) positions.set(row.actor_id, payload.destination);
        continue;
      }
      const path = cursor && row.event_sequence === cursor.event_sequence
        ? payload.path.slice(cursor.path_index) : payload.path;
      app.movePositions.set(row.actor_id, {position: payload.destination || payload.path.at(-1),
        sequence: row.event_sequence ?? result.last_sequence});
      // A page nobody is looking at takes the step in at once, so there is nothing to catch up on when it is shown again.
      if (!document.hidden) await board.animateMove(row.actor_id, path, {stepMs: Math.round(110 * (app.speed ?? 0.7) / 0.7), teleport: Boolean(payload.teleport)});
      if (payload.destination) positions.set(row.actor_id, payload.destination);
    } else if (row.roll_id && dice.has(row.roll_id) && app.dice && app.diceOn && !document.hidden && rolled < 4) {
      const roll = dice.get(row.roll_id);
      dice.delete(row.roll_id);
      rolled += 1;
      const natural = roll.natural;
      const meta = {label: roll.label, modifier: roll.modifier, total: roll.total, kind: roll.kind, discarded: roll.discarded,
                    critical: roll.kind === "attack" && natural === 20, fumble: roll.kind === "attack" && natural === 1,
                    mode: roll.mode || "NORMAL", mode_sources: roll.mode_sources || []};
      await app.dice.roll(roll.groups, meta);
      if (row.event_type === "ATTACK_ROLLED" && payload.provisional_hit === false) {
        const to = positions.get(row.target_ids?.[0]);
        if (to) board.floatText(to.x, to.y, "Miss", "miss");
      }
    } else if (row.event_type === "ATTACK_ROLLED" && payload.provisional_hit === false) {
      const to = positions.get(row.target_ids?.[0]);
      if (to) board.floatText(to.x, to.y, "Miss", "miss");
    }
    if (row.event_type === "DAMAGE_COMMITTED") {
      const to = positions.get(row.target_ids?.[0]);
      if (to) board.floatText(to.x, to.y, payload.hp_damage ? `−${payload.hp_damage}` : "0", payload.hp_damage ? "damage" : "miss");
    } else if (row.event_type === "HEALING_APPLIED") {
      const to = positions.get(row.target_ids?.[0] || row.actor_id);
      if (to) board.floatText(to.x, to.y, `+${payload.amount ?? payload.after - payload.before}`, "heal");
    }
  }
  if (app.matchId !== matchId) return;
  // Legacy snapshots have no reliable cursor. Hold their pause instead of
  // replaying a guessed prefix; the next committed state supplies the endpoint.
  for (const [id, move] of app.movePositions || []) {
    if (move.pause && (finalizePause || (events.some(row => row.event_type === "MOVEMENT_COMMITTED" && row.actor_id === id)
        && (!move.cursor || result.last_sequence >= move.cursor.event_sequence)))) {
      move.sequence = result.last_sequence ?? app.lastSequence;
    }
  }
  app.lastSequence = Math.max(app.lastSequence, result.last_sequence || 0);
  app.playedSequence = Math.max(app.playedSequence || 0, result.last_sequence || 0);
}

// ------------------------------------------------------------------ sheets over BroadcastChannel
const pendingPresets = new Map();
const presetWaiters = new Map();
const retiredPresetSheets = new Set();
let presetsDirty = false;
function retirePresetSheet(sheetId) {
  if (!sheetId) return;
  retiredPresetSheets.add(sheetId);
  if (pendingPresets.delete(sheetId)) presetsDirty = true;
  for (const waiter of presetWaiters.values()) {
    if (waiter.sheetId === sheetId) waiter({ok: true});
  }
}
function handlePresetMessage(message) {
  // Several live sheets may edit the same character. A hello is not evidence
  // that another window closed; only its explicit close retires that UUID.
  if (message.match_id !== app.matchId) return false;
  if (message.type === "sheet-closed") {
    retirePresetSheet(message.sheet_id);
    return true;
  }
  if (retiredPresetSheets.has(message.sheet_id)) {
    // A closed sheet's HTTP reply may arrive after the replacement opened.
    if (message.type === "settings-saved") presetsDirty = true;
    return message.type.startsWith("settings-");
  }
  if (message.type === "settings-pending") {
    pendingPresets.set(message.sheet_id, {actorId: message.actor_id, matchId: message.match_id}); return true;
  }
  if (message.type === "settings-saved") {
    if (message.ok) presetsDirty = true;
    if (!message.ok || message.unsaved) pendingPresets.set(message.sheet_id, {actorId: message.actor_id, matchId: message.match_id});
    else pendingPresets.delete(message.sheet_id);
    return true;
  }
  if (message.type === "settings-flushed") {
    presetWaiters.get(message.request_id)?.(message); return true;
  }
  return false;
}
async function synchronizePresets() {
  for (const [sheetId, {actorId, matchId}] of pendingPresets) {
    if (matchId !== app.matchId) continue;
    const requestId = crypto.randomUUID();
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => { presetWaiters.delete(requestId); reject(new Error("A sheet has unsaved presets. Reopen that sheet and save them before attacking.")); }, 10000);
      const waiter = msg => { clearTimeout(timer); presetWaiters.delete(requestId);
        if (msg.ok) { pendingPresets.delete(sheetId); resolve(); } else reject(new Error(msg.message || "A preset was not saved.")); };
      waiter.sheetId = sheetId;
      presetWaiters.set(requestId, waiter);
      app.channel?.postMessage({type: "settings-flush", actor_id: actorId, sheet_id: sheetId, request_id: requestId, match_id: app.matchId});
    });
  }
  if (presetsDirty) { await refresh(); presetsDirty = false; }
}

function openSheetFor(actorId) {
  const actor = actorById(actorId);
  if (!actor?.primary_combatant) return;
  const project = projectOf(actorId);
  if (!project) { toast("Only Factory characters have a full sheet."); return; }
  const url = `/tabletop/sheet?project=${enc(project)}`;
  const popup = window.open(url, `tt-sheet-${project}`, "popup=yes,width=1280,height=860");
  if (!popup) toast("Your browser blocked the pop-up; allow pop-ups for this page.", true);
}

// The menu's Characters button: the same pop-out sheet window, opened on the character list so a
// player can reach any saved sheet, in or out of a fight and even for a character not on the map.
function openCharacterList() {
  const popup = window.open("/tabletop/sheet?pick=1", "tt-sheet-characters", "popup=yes,width=1280,height=860");
  if (!popup) toast("Your browser blocked the pop-up; allow pop-ups for this page.", true);
}

function broadcastActors() {
  if (!app.channel || !app.state) return;
  for (const actor of actors()) app.channel.postMessage(liveOf(actor));
}

app.channel?.addEventListener("message", async event => {
  const message = event.data || {};
  if (handlePresetMessage(message)) return;
  if (message.type === "sheet-hello") {
    const actor = actorById(message.actor_id);
    if (actor) app.channel.postMessage(liveOf(actor));
  } else if (message.type === "button" && message.button) {
    const result = await pressButton(message.button, message.actor_id);
    app.channel.postMessage({type: "result", actor_id: message.actor_id, button_id: message.button_id, ok: result.ok, message: result.message});
  } else if (message.type === "roll" && actorById(message.actor_id)) {
    appendTableLine(`${actorById(message.actor_id).display_name} rolled ${message.label}: ${message.result?.total}`);
  }
});

// ------------------------------------------------------------------ the sheet in a window that stays on top (Document Picture-in-Picture)
// The fighter whose turn it is, else the selected one, when it has a sheet.
const sheetOnTop = () => [app.menu?.actor_id, ...[...app.selected].reverse()].find(id => id && projectOf(id));

async function openPip() {
  if (!currentViewer().ready) { openViewerPicker(); return; }
  const id = sheetOnTop();
  if (!id) { toast("Select a character on the map first.", true); return; }
  if (!("documentPictureInPicture" in window)) {
    toast("This browser cannot keep a window on top; opening the full sheet instead.");
    openSheetFor(id);
    return;
  }
  if (app.pip && !app.pip.closed) { app.pip.focus(); return; }
  app.pip = await window.documentPictureInPicture.requestWindow({width: 440, height: 660});
  app.pip.document.title = "Tianxia — on top";
  app.pip.document.body.style.margin = "0";
  app.pip.document.body.append(h("iframe", {title: "Character sheet", style: {border: "0", width: "100vw", height: "100vh", display: "block"}}));
  app.pip.addEventListener("pagehide", () => { app.pip = null; });
  renderPip();
}

function renderPip() {
  const frame = app.pip?.document.querySelector("iframe"), id = sheetOnTop();
  const url = id && `/tabletop/sheet?project=${enc(projectOf(id))}`;
  if (frame && url && frame.getAttribute("src") !== url) frame.setAttribute("src", url);
}

// ------------------------------------------------------------------ lobby: saved fights and the fight builder
// A saved fight keeps its own name; a save that can't be opened still gets a plain
// label instead of the internal logical ID (never show "match:..." to a player).
function savedFightLabel(row) {
  const name = row && typeof row.display_name === "string" ? row.display_name.trim() : "";
  return name && !name.startsWith("match:") ? name : "Saved fight";
}

// "played 5 min ago" / "played yesterday": the fight list's plain-words activity time (last_played_at, UTC ISO).
function playedAgo(iso, now = Date.now()) {
  const when = iso ? new Date(iso) : null;
  if (!when || Number.isNaN(when.getTime())) return "";
  const seconds = Math.max(0, Math.round((now - when.getTime()) / 1000));
  if (seconds < 60) return "played just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `played ${minutes} min ago`;
  const midnight = new Date(now);
  midnight.setHours(0, 0, 0, 0);
  if (when >= midnight) {
    const hours = Math.floor(minutes / 60);
    return `played ${hours} hour${hours === 1 ? "" : "s"} ago`;
  }
  const yesterday = new Date(midnight);
  yesterday.setDate(yesterday.getDate() - 1);
  if (when >= yesterday) return "played yesterday";
  const days = Math.max(2, Math.floor(seconds / 86400));
  if (days < 7) return `played ${days} days ago`;
  return `played on ${when.toLocaleDateString(undefined, {month: "short", day: "numeric"})}`;
}

async function openLobby() {
  const dialog = $("#ttLobby");
  if (!dialog.open) dialog.showModal();
  const saved = $("#ttSaved");
  saved.innerHTML = `<p class="tt-muted">Loading…</p>`;
  try {
    const rows = await api("/api/combat/matches");
    fighterPicker.rememberFights(rows);  // "Recent" in the fighter picker counts the fights each character played
    saved.replaceChildren();
    if (!rows.length) saved.innerHTML = `<p class="tt-muted">No fights yet.</p>`;
    for (const row of rows) {  // the API lists fights newest-played first
      const line = document.createElement("div");
      line.className = "tt-saved-row";
      const button = document.createElement("button");
      button.type = "button";
      button.className = "tt-tile";
      button.innerHTML = `<b></b><small></small>`;
      const label = savedFightLabel(row);
      button.firstChild.textContent = label;
      const status = row.unavailable_message || (row.status === "COMPLETE" || row.status === "COMPLETED"
        ? "finished" : "");
      button.lastChild.textContent = [status, playedAgo(row.last_played_at)].filter(Boolean).join(" · ");
      button.addEventListener("click", () => { dialog.close(); loadMatch(row.match_id); });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "tt-saved-delete";
      remove.textContent = "Delete";
      remove.setAttribute("aria-label", `Delete ${label}`);
      remove.addEventListener("click", async () => {
        if (remove.disabled) return;
        if (!confirm(`Delete the saved fight “${label}”? This cannot be undone.`)) return;
        remove.disabled = true;
        try {
          await api(`/api/tabletop/matches/${enc(row.match_id)}`, {method: "DELETE"});
          line.remove();
          if (app.matchId === row.match_id) location.href = "/tabletop";
        } catch (error) { toast(error.message, true); remove.disabled = false; }
      });
      line.append(button, remove);
      saved.appendChild(line);
    }
  } catch (error) { saved.textContent = error.message; }
  await buildFightBuilder();
}

let builderBuilt = false;
// Buffs cast before the fight: up to two lasting 10 minutes or longer, one with Concentration, paid from the starting CP. The AI's picks are
// checked to begin with.
import {PATH_POOLS} from "./newcomer-data.js?v=olddata1";
const POOL_NAMES = {...PATH_POOLS, martial_focus: "Martial Focus"};
function serializePrefight(entry) {
  const picks = entry.prefight ? [...entry.prefight] : [];
  for (const [id, values] of Object.entries(entry.setupChoices || {}))
    picks.push(`setup-choice:${id}:${values.join(",")}`);
  return picks;
}
function prefightCost(costs) {
  return (costs || []).map(([resource, amount]) => {
    const key = String(resource).split(".").pop();
    return `${amount} ${POOL_NAMES[key] || key.replace(/_/g, " ")}`;
  }).join(" + ") || "free";
}

async function loadPrefight(entry, host, saved = null) {
  host.replaceChildren();
  // Keep explicit saved choices (including "cast nothing") if restoration fails.
  entry.prefight = Array.isArray(saved) ? new Set(saved) : null;
  const pid = entry.who.value;
  const request = Symbol();
  entry.prefightRequest = request;
  entry.prefightLoading = Boolean(pid);
  updatePresetSaveButtons(entry.side);
  if (!pid) return true;
  host.textContent = "Loading casts before the fight…";
  let data;
  try { data = await api(`/api/combat/factory-prefight/${enc(pid)}`); } catch (error) {
    if (entry.prefightRequest === request && entry.who.value === pid) {
      host.textContent = `Could not restore casts before the fight: ${error.message}. ${Array.isArray(saved) ? "Saved choices have been kept." : "Choose the fighter again to retry."}`;
    }
    return false;
  } finally {
    if (entry.prefightRequest === request) {
      entry.prefightLoading = false;
      updatePresetSaveButtons(entry.side);
      entry.side?.changed?.();
    }
  }
  if (entry.prefightRequest !== request || entry.who.value !== pid) return false;
  const savedRows = Array.isArray(saved) ? saved : [];
  entry.setupChoices = {};
  let setupChanged = false;
  const setupIds = new Set((data.setup_choices || []).map(row => row.id));
  if (savedRows.some(value => typeof value === "string" && value.startsWith("setup-choice:") && !setupIds.has(value.split(":")[1]))) setupChanged = true;
  for (const declaration of data.setup_choices || []) {
    const prefix = `setup-choice:${declaration.id}:`;
    const savedChoice = savedRows.find(value => typeof value === "string" && value.startsWith(prefix));
    const raw = savedChoice ? savedChoice.slice(prefix.length) : null;
    const values = raw === null ? [] : (raw === "" ? [] : raw.split(",").map(value => value.trim() === "" ? NaN : Number(value)));
    entry.setupChoices[declaration.id] = Array.from({length: declaration.count}, (_, index) => {
      const value = values[index];
      return Number.isInteger(value) && value >= declaration.minimum && value <= declaration.maximum
        ? value : (declaration.default?.[index] ?? declaration.minimum);
    });
    if (Array.isArray(saved) && (!savedChoice || values.length !== declaration.count ||
        values.some((value, index) => value !== entry.setupChoices[declaration.id][index]))) setupChanged = true;
  }
  const setupNotice = "Saved setup choices were updated for this fighter. Missing or invalid values use the current defaults; extra choices were removed. Review them before starting the fight.";
  if (!(data.options || []).length && !(data.setup_choices || []).length) { host.textContent = setupChanged ? setupNotice : "No buffs to cast before the fight."; entry.prefight = new Set(); return true; }
  // A saved team setup brings its own picks (those the character still has); otherwise the AI's picks to begin with.
  const known = new Set(data.options.map(option => option.action_id));
  entry.prefight = new Set(Array.isArray(saved) ? savedRows.filter(id => known.has(id)).slice(0, data.max) : (data.picks || []));
  const box = document.createElement("details");
  box.open = true;
  const summary = document.createElement("summary");
  const holds = data.max_concentration || 1;  // Concentrations held at once, by CL
  const label = () => { summary.textContent = `Cast before the fight (${entry.prefight.size}/${data.max}, ${holds === 1 ? "one" : `up to ${holds}`} with Concentration)`; };
  label();
  box.appendChild(summary);
  if (setupChanged) {
    const notice = document.createElement("p");
    notice.textContent = setupNotice;
    box.appendChild(notice);
  }
  const byId = Object.fromEntries(data.options.map(option => [option.action_id, option]));
  const prefightRow = (option, heading) => {
    const {row, tick} = createPrefightRow(option, prefightCost(option.costs), document, heading);
    tick.checked = entry.prefight.has(option.action_id);
    tick.addEventListener("change", () => {
      if (tick.checked) {
        const chosen = [...entry.prefight].map(id => byId[id]).filter(Boolean);
        const why = chosen.length >= data.max ? `At most ${data.max} buffs before a fight.`
          : option.concentration && chosen.filter(row => row.concentration).length >= holds ? `At most ${holds === 1 ? "one" : holds} of them may use Concentration.` : "";
        if (why) { tick.checked = false; toast(why, true); return; }
        entry.prefight.add(option.action_id);
      } else entry.prefight.delete(option.action_id);
      label();
      list.refresh();
    });
    return row;
  };
  const list = renderPrefightList(document, data.options, id => entry.prefight.has(id), prefightRow);
  box.append(...list.nodes);
  for (const declaration of data.setup_choices || []) {
    const title = document.createElement("p");
    title.textContent = declaration.label;
    box.appendChild(title);
    if (declaration.help) {
      const help = document.createElement("p");
      help.textContent = declaration.help;
      box.appendChild(help);
    }
    for (let index = 0; index < declaration.count; index++) {
      const row = document.createElement("label");
      row.className = "tt-prefight-row";
      const text = document.createElement("span");
      text.textContent = `${declaration.item_label || declaration.label} ${index + 1}: `;
      const amount = document.createElement("select");
      for (let value = declaration.minimum; value <= declaration.maximum; value++) {
        const option = document.createElement("option");
        option.value = String(value);
        option.textContent = `${value} ${declaration.unit || ""}`.trim();
        amount.appendChild(option);
      }
      amount.value = String(entry.setupChoices[declaration.id][index]);
      amount.addEventListener("change", () => { entry.setupChoices[declaration.id][index] = Number(amount.value); });
      row.append(text, amount);
      box.appendChild(row);
    }
  }
  host.replaceChildren(box);
  return true;
}

async function buildFightBuilder() {
  if (builderBuilt) return;
  const host = $("#ttBuilder");
  let characters = [], maps = {maps: [], builtin: []}, bestiary = {kinds: [], made: []};
  try {
    [characters, maps, bestiary] = await Promise.all([api("/api/combat/factory-characters"), api("/api/tabletop/maps"), api("/api/combat/creatures")]);
  } catch (error) { host.textContent = error.message; return; }
  if (!app.providers?.length) await loadProviders();  // installed models join each fighter's "Who plays" list
  builderBuilt = true;
  host.replaceChildren();
  const providersNote = document.createElement("p");
  providersNote.className = "tt-muted tt-providers-note";
  providersNote.textContent = "Model list unavailable, retrying…";
  providersNote.hidden = !providerList.state.unavailable;
  host.appendChild(providersNote);
  characters.push(...bestiary.made);  // creatures made before: saved teams name them, the picker's list of characters leaves them out
  const teams = document.createElement("div");
  teams.className = "tt-teams";
  const sides = [];
  const teamBars = [];
  app.playerChanged = (actorId, mode) => {
    const row = characters.find(row => FACTORY + row.project_id === actorId);
    if (!row) return;
    row.who_plays = mode;
    for (const slot of sides.flatMap(side => side.slots)) {
      if (slot.who.value === row.project_id) slot.control.value = mode;
    }
  };
  // Once the line-up stands for a moment the server builds its fighters, so Start finds them ready.
  let lineupTimer = null;
  const lineupChanged = () => {
    clearTimeout(lineupTimer);
    lineupTimer = setTimeout(() => {
      const picked = sides.map(side => side.slots.map(slot => slot.who.value).filter(Boolean));
      if (!host.isConnected || !picked[0].length || !picked[1].length) return;
      api("/api/combat/factory-matches/prepare", {body: {project_ids: picked.flat()}}).catch(() => {});  // Start builds them itself
    }, 700);
  };
  const makeCreature = async (kind, {template, core, divine, cl}) => {
    const lineup = new Set(sides.flatMap(side => side.slots).map(slot => characters.find(row => row.project_id === slot.who.value)?.display_name));
    const words = template ? `${bestiary.bodies[template]} ${kind.display_name}` : kind.display_name;
    try {
      const row = await api("/api/combat/creatures", {body: {animal: kind.animal, adult: kind.adult, great: kind.great, template, core, divine, cl,
        name: divine ? creatureName(`${words} of ${bestiary.divinities[divine]}`, lineup) : core === "base" && !cl ? creatureName(words, lineup) : null}});
      if (!characters.some(known => known.project_id === row.project_id)) {
        characters.push(row);
        for (const slot of sides.flatMap(side => side.slots)) slot.who.append(new Option(row.display_name, row.project_id));
      }
      return row.project_id;
    } catch (error) { toast(error.message, true); return null; }
  };
  for (const [index, title] of ["Team 1", "Team 2", "Neutral"].entries()) {
    const optional = title === "Neutral";
    const box = document.createElement("div");
    box.className = "tt-team";
    box.style.setProperty("--team", `var(--team-${index})`);
    box.innerHTML = `<h4></h4><div class="tt-slots"></div><button type="button" class="tt-tool">+ Add fighter</button>
      <label class="tt-check tt-surprised" data-tip="These fighters roll Initiative with Disadvantage and start without Martial Focus."><input type="checkbox"> Taken by surprise</label>`;
    box.querySelector("h4").textContent = optional ? "Neutral: stands on the map and keeps out of the fight" : title;
    const side = {optional, slots: [], host: box.querySelector(".tt-slots"), changed: lineupChanged, surprised: box.querySelector(".tt-surprised input")};
    const addButton = box.querySelector("button");
    const updateAddButton = () => {
      const atLimit = !canAddFighter(side.slots.length);
      addButton.disabled = atLimit;
      addButton.title = atLimit ? `Up to ${MAX_FIGHTERS_PER_SIDE} fighters per side` : "";
      addButton.setAttribute("aria-label", atLimit ? `+ Add fighter (up to ${MAX_FIGHTERS_PER_SIDE} fighters per side)` : "+ Add fighter");
    };
    const addSlot = () => {
      if (!canAddFighter(side.slots.length)) return;
      const slot = document.createElement("div");
      slot.className = "tt-slot";
      // The slot's fighter is still this dropdown's value (saves, presets and Create read it); the fighter picker
      // (fighter-picker.js) sets it, and the face button shows the token and opens the picker.
      const who = document.createElement("select");
      who.replaceChildren(new Option("— choose —", ""), ...characters.map(row => new Option(row.display_name, row.project_id)));
      who.hidden = true;
      const face = document.createElement("button");
      face.type = "button";
      face.className = "tt-slot-face";
      const control = document.createElement("select");
      control.innerHTML = setupControlHtml(app.providers);
      control.dataset.setupControl = "";
      control.value = index === 0 ? "MANUAL" : "LOCAL_AUTO";
      control.setAttribute("aria-label", "Who plays this fighter: you, the AI or a model");
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "tt-tool";
      remove.textContent = "✕";
      remove.setAttribute("aria-label", "Remove fighter");
      const buffs = document.createElement("div");
      buffs.className = "tt-prefight";
      const entry = {who, control, slot, prefight: null, side};
      control.addEventListener("change", () => {
        const row = characters.find(row => row.project_id === who.value);
        if (row) savePlayer(row, control.value).catch(error => toast(error.message, true));
      });
      entry.showWho = () => fighterPicker.fillSlotFace(face, characters.find(row => row.project_id === who.value), title);
      entry.drop = () => { side.slots.splice(side.slots.indexOf(entry), 1); slot.remove(); updateAddButton(); };
      remove.addEventListener("click", () => { if (side.slots.length > 1 || optional) entry.drop(); else { who.value = ""; entry.showWho(); loadPrefight(entry, buffs); } updatePresetSaveButtons(side); side.changed(); });
      entry.buffs = buffs;
      who.addEventListener("change", () => { entry.showWho(); loadPrefight(entry, buffs); });
      face.addEventListener("click", () => choose(entry, false));
      entry.showWho();
      slot.append(who, face, remove, control, buffs);
      side.host.appendChild(slot);
      side.slots.push(entry);
      updateAddButton();
      return entry;
    };
    // Open the picker for a slot. From "+ Add fighter" the new slot goes again if nothing is picked; with "Keep open"
    // each further pick takes a new slot (up to the per-side limit).
    const choose = (entry, added) => {
      let target = entry;
      fighterPicker.open({
        characters: characters.filter(row => !row.creature), creatures: bestiary.kinds, divinities: bestiary.divinities, credit: bestiary.credit, makeCreature,
        formsOf: kind => api(`/api/combat/creatures/forms?animal=${kind.animal}&adult=${kind.adult}`), teamName: title, mode: splitSetupControl(entry.control.value).mode,
        taken: new Set(sides.flatMap(other => other.slots)
          .filter(other => other !== entry && other.who.value).map(other => other.who.value)),
        onPick: pick => {
          if (!target) target = addSlot();
          if (!target) return false;
          const prior = target.control.value;
          const row = characters.find(row => row.project_id === pick.pid);
          const changing = target.who.value && target.who.value !== pick.pid;
          let mode = pick.mode;
          if (!pick.override && row?.who_plays) mode = row.who_plays;
          else if (!pick.override && changing) mode = index === 0 ? "MANUAL" : "LOCAL_AUTO";
          else if (mode === "LOCAL_AUTO" && !changing && (prior.startsWith(MODEL_PREFIX) || prior.startsWith("LOCAL_"))) mode = prior;
          applyPick(target, {...pick, mode});
          if (!target.control.value) target.control.value = "LOCAL_AUTO";
          if (pick.override) target.control.dispatchEvent(new Event("change"));
          target = null;
          return canAddFighter(side.slots.length);
        },
        onCancel: () => { if (added && !entry.who.value && (side.slots.length > 1 || optional)) { entry.drop(); updatePresetSaveButtons(side); } },
      });
    };
    side.addSlot = addSlot;
    addButton.addEventListener("click", () => { const entry = addSlot(); if (entry) choose(entry, true); });
    if (!optional) addSlot();
    box.appendChild(singleTeamBar(side, characters, teamBars, title));
    teams.appendChild(box);
    sides.push(side);
  }
  const foot = document.createElement("div");
  foot.className = "tt-builder-foot";
  const labelled = (words, field) => {
    const label = document.createElement("label");
    label.append(words, field);
    return label;
  };
  const name = document.createElement("input");
  name.placeholder = "optional";
  const mapSelect = document.createElement("select");
  mapSelect.innerHTML = [...(maps.maps || []).map(row => `<option value="${escapeHtml(row.arena_id)}">${escapeHtml(row.display_name)} (${row.width_squares}×${row.height_squares})</option>`),
    ...(maps.builtin || []).map(row => `<option value="${escapeHtml(row.arena_id)}">${escapeHtml(row.display_name)} (built-in)</option>`)].join("");
  if (maps.default_arena_id) mapSelect.value = maps.default_arena_id;
  const skillSelect = document.createElement("select");
  skillSelect.innerHTML = '<option value="personal">Each fighter’s own effort</option>' + COMPUTER_SKILLS.map(([title], index) => `<option value="${index + 1}">${title}</option>`).join("");
  skillSelect.value = String(COMPUTER_SKILLS.length);  // a fight at the table is a test of strength unless one says otherwise
  const rules = document.createElement("details");
  rules.className = "tt-prefight";
  const summary = document.createElement("summary");
  const title = "Laws of the place and rules of the bout";
  summary.textContent = title;
  rules.append(summary);
  const ruleChecks = Object.entries(maps.fight_rules).map(([key, text]) => {
    const label = document.createElement("label");
    label.className = "tt-prefight-row";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = key;
    label.append(box, text);
    rules.append(label);
    return box;
  });
  const trial = ruleChecks.find(box => box.value === "tribulation");
  const deed = document.createElement("select"), direction = document.createElement("select");
  for (const [value, label] of [["victory", "Defeated or sealed a rival with my Dao"], ["rescue", "Saved someone with my Dao"], ["meditation", "Passed the ten-hour meditation check"]]) deed.append(new Option(label, value));
  for (const name of ["North", "East", "South", "West"]) direction.append(new Option(name));
  const trail = document.createElement("div");
  const major = document.createElement("select"), preparation = document.createElement("input"), dice = document.createElement("input");
  preparation.type = "number";
  preparation.value = "0";
  dice.placeholder = "1d4 1d6";
  major.onfocus = () => {
    const pid = sides[0].slots.find(slot => slot.who.value)?.who.value;
    if (pid && pid !== major.dataset.pid) {
      major.dataset.pid = pid;
      const names = characters.find(row => row.project_id === pid).aspects;
      major.replaceChildren(new Option("Strongest", ""), ...names.map(name => new Option(name)));
    }
  };
  major.append(new Option("Strongest", ""));
  trail.append(labelled("Completed deed", deed), labelled("First wave from", direction),
    labelled("Major Dao if tied", major), labelled("Enlightenment dice", dice), labelled("Preparation bonus", preparation));
  trail.hidden = direction.disabled = true;
  deed.onchange = () => { direction.disabled = deed.value === "victory"; };
  rules.append(trail);
  const clear = document.createElement("button");
  clear.type = "button";
  clear.className = "tt-tool";
  clear.textContent = "Clear rules";
  clear.hidden = true;
  rules.append(clear);
  const finishes = ruleChecks.filter(box => maps.bout_finishes?.includes(box.value));
  function updateRules(changed) {
    if (finishes.includes(changed) && changed.checked) {
      for (const box of finishes) box.checked = box === changed;
    }
    trail.hidden = !trial?.checked;
    const count = ruleChecks.filter(box => box.checked).length;
    summary.textContent = count ? title + " (" + count + ")" : title;
    clear.hidden = !count;
  }
  for (const box of ruleChecks) box.addEventListener("change", () => updateRules(box));
  clear.addEventListener("click", () => {
    for (const box of ruleChecks) box.checked = false;
    updateRules();
  });
  const lightSelect = document.createElement("select");
  lightSelect.append(...Object.entries(FIGHT_LIGHTS).map(([value, [title]]) => new Option(title, value)));
  const [arenaDescription, skillDescription, lightDescription] = [0, 1, 2].map(() => document.createElement("p"));
  arenaDescription.className = skillDescription.className = lightDescription.className = "tt-muted";
  const describe = () => {
    arenaDescription.textContent = [...(maps.maps || []), ...(maps.builtin || [])]
      .find(row => row.arena_id === mapSelect.value)?.description || "";
    skillDescription.textContent = skillSelect.value === "personal"
      ? "Every fighter has a level of its own, 1 to 5, and keeps it from fight to fight."
      : COMPUTER_SKILLS[skillSelect.value - 1][1];
    lightDescription.textContent = FIGHT_LIGHTS[lightSelect.value][1];
  };
  for (const select of [mapSelect, skillSelect, lightSelect]) select.addEventListener("change", describe);
  describe();
  const newMap = document.createElement("button");
  newMap.type = "button";
  newMap.className = "tt-tool";
  newMap.textContent = "New map…";
  const mapOf = saved => ({...saved, arena_id: `battlefield:map.${saved.map_id}`});
  newMap.addEventListener("click", () => openNewMap({
    kept: saved => {
      const row = mapOf(saved);
      maps.maps.unshift(row);
      mapSelect.prepend(new Option(`${row.display_name} (${row.width_squares}×${row.height_squares})`, row.arena_id));
    },
    edit: async doc => { const saved = await api("/api/tabletop/maps", {body: {map: doc}}); location.href = `/tabletop/maps?map=${enc(saved.map_id)}`; },
    fight: saved => { mapSelect.value = mapOf(saved).arena_id; describe(); },
  }).catch(error => toast(error.message, true)));
  const create = document.createElement("button");
  create.type = "button";
  create.className = "tt-tool tt-primary";
  create.textContent = "Create fight";
  // Retain the created fight across transport errors. Retrying finishes this
  // setup; it must never submit a second factory-create request.
  let pendingSetup = null;
  const openCreated = document.createElement("button");
  openCreated.type = "button";
  openCreated.className = "tt-tool";
  openCreated.textContent = "Open created fight";
  openCreated.hidden = true;
  const recoverSetup = async error => {
    let recovery = "";
    if (pendingSetup.modelSeats.length) {
      try {
        await api(`/api/tabletop/matches/${enc(pendingSetup.matchId)}/playback`, {body: {paused: true}});
        recovery = " Automatic turns are paused.";
      } catch { recovery = " Could not confirm that automatic turns are paused; open the fight to check Play/Pause."; }
    }
    openCreated.hidden = false;
    create.textContent = "Retry fight setup";
    if (!$("#ttLobby").open) openLobby();
    toast(`The fight already exists. Setup could not finish: ${error.message}${recovery} Retry fight setup or open the created fight; retry uses this same fight.`, true);
  };
  openCreated.addEventListener("click", async () => {
    if (!pendingSetup || create.disabled) return;
    create.disabled = openCreated.disabled = true;
    try {
      // Opening an unfinished setup must not start the browser's AI loop either.
      if (pendingSetup.modelSeats.length) app.userPaused = true;
      $("#ttLobby").close();
      if (!await loadMatch(pendingSetup.matchId)) throw Error("Could not open the created fight.");
    }
    catch (error) { await recoverSetup(error); }
    finally { create.disabled = openCreated.disabled = false; }
  });
  create.addEventListener("click", async () => {
    const picked = sides.map(side => side.slots.filter(slot => slot.who.value).map(slot => ({pid: slot.who.value, mode: slot.control.value})));
    if (!pendingSetup && (!picked[0].length || !picked[1].length && !trial?.checked)) return toast("Choose at least one fighter for each team.", true);
    const all = picked.flat().map(row => row.pid);
    if (!pendingSetup && new Set(all).size !== all.length) return toast("A character can only be in a fight once.", true);
    // Buffs cast before the fight: the checklist's picks; a fighter whose list did not load gets the AI's.
    const prefight = Object.fromEntries(sides.flatMap(side => side.slots.filter(slot => slot.who.value && slot.prefight)
      .map(slot => [FACTORY + slot.who.value, serializePrefight(slot)])));
    create.disabled = true;
    try {
      if (!pendingSetup) {
        const view = await api("/api/combat/factory-matches", {body: {
          project_ids: picked[0].map(row => row.pid), opponent_actor_ids: picked[1].map(row => FACTORY + row.pid), neutral_actor_ids: picked[2].map(row => FACTORY + row.pid),
          who_plays: Object.fromEntries(picked.flat().map(row => [row.pid, row.mode])), defer_seats: true,
          display_name: name.value.trim() || null, arena_id: mapSelect.value || null, light: lightSelect.value || null, prefight,
          ...(trial?.checked ? {trial: {deed: deed.value, direction: direction.selectedIndex,
            major: major.value, light_dice: dice.value.trim().split(/\s+/).filter(Boolean), preparation: Number(preparation.value)}} : {}),
          fight_rules: ruleChecks.filter(box => box.checked).map(box => box.value),
          surprised: picked.flatMap((team, index) => sides[index].surprised.checked ? team.map(row => FACTORY + row.pid) : []),
          computer_skill: skillSelect.value === "personal" ? {} : Object.fromEntries(all.map(pid => [FACTORY + pid, Number(skillSelect.value)])),
        }});
        const modelSeats = Object.entries(view.model_seats || {}).map(([actor_id, provider_id]) => ({
          actor_id, provider_id, name: characters.find(row => FACTORY + row.project_id === actor_id)?.display_name || "This fighter",
        }));
        pendingSetup = {matchId: view.match_id, modelSeats, resolved: new Set()};
      }
      const setup = pendingSetup;
      const matchUrl = `/api/tabletop/matches/${enc(setup.matchId)}`;
      // No model seat exists yet, so the runner is inert. Pause before the first seat
      // enables it; all seats must be installed before any fighter can take a turn.
      if (setup.modelSeats.length) await api(`${matchUrl}/playback`, {body: {paused: true}});
      for (const seat of setup.modelSeats) {
        if (setup.resolved.has(seat.actor_id)) continue;
        try {
          await api(`${matchUrl}/seat`, {body: {actor_id: seat.actor_id, control: "MODEL", provider_id: seat.provider_id}});
        } catch (error) {
          // A lost response may follow a committed write. Only persisted seat
          // status can tell us whether the selected model or the player owns it.
          let status;
          try { status = await api(`${matchUrl}/seat-status`); }
          catch { throw Error(`Could not confirm who plays ${seat.name}.`); }
          if (!status?.seats || typeof status.seats !== "object" || Array.isArray(status.seats)) throw Error(`Could not confirm who plays ${seat.name}.`);
          const saved = status.seats[seat.actor_id];
          if (saved?.control === "MODEL" && saved.provider_id === seat.provider_id) {
            toast(`${seat.name}'s selected model is seated; its response was interrupted.`);
          } else if (!saved || saved.control === "MANUAL") {
            toast(`${seat.name}'s model could not be seated: ${error.message} You now play ${seat.name}; choose who plays them on their fighter card.`, true);
          } else {
            throw Error(`Could not confirm the selected model or your control of ${seat.name}.`);
          }
        }
        setup.resolved.add(seat.actor_id);
      }
      if (setup.modelSeats.length) await api(`${matchUrl}/playback`, {body: {paused: false}});
      app.newFight = setup.matchId;  // starts by itself once somebody watches it (scheduleAutoPlay)
      $("#ttLobby").close();
      if (!await loadMatch(setup.matchId)) throw Error("Could not open the created fight.");
      openCreated.hidden = true;
      pendingSetup = null;
    } catch (error) {
      if (!pendingSetup) toast(error.message, true);
      else await recoverSetup(error);
    }
    finally { create.disabled = false; }
    create.textContent = pendingSetup ? "Retry fight setup" : "Create fight";
  });
  const answers = document.createElement("div");
  answers.className = "tt-answers";
  answers.append(openCreated, create);
  const mapPick = document.createElement("div");
  mapPick.className = "tt-map-pick";
  mapPick.append(labelled("Map", mapSelect), newMap);
  const described = (field, line) => {
    const box = document.createElement("div");
    box.append(field, line);
    return box;
  };
  foot.append(described(mapPick, arenaDescription), described(labelled("Light", lightSelect), lightDescription), described(labelled("How well the computer plays", skillSelect), skillDescription), labelled("Name of the fight", name), rules, answers);
  host.append(teams, presetBar(sides, name, mapSelect, lightSelect, skillSelect, characters, describe), foot);
}

// The hours a fight can be fought at: combat/lighting.py CHOICES.
const FIGHT_LIGHTS = {
  "": ["As the map is", "The hour and the lamps the map was made with."],
  day: ["Day", "Everybody outside is in plain sight."],
  dawn: ["Dawn", "Dim: anyone who hides or keeps still is harder to notice."],
  dusk: ["Dusk", "Dim: anyone who hides or keeps still is harder to notice."],
  moonlight: ["Night with a moon", "Dim outside, dark under a roof."],
  night: ["Dark night", "Without a lamp, a torch or eyes for the dark nobody sees who stands where."],
};

// Who plays, and how well: combat/computer_players.py. The levels count from 1.
const COMPUTER_SKILLS = [
  ["1 · Common", "Thinks of a move or two, often picks the wrong one and does not look after its friends."],
  ["2 · Trained", "Thinks of a few good moves and still misjudges many."],
  ["3 · Seasoned", "Thinks of most good moves and makes small mistakes."],
  ["4 · Master", "Sees every good move and has the whole fight in mind."],
  ["5 · Grandmaster", "Knows what its arts are really worth and who should strike first."],
];

// Both team and whole-setup saves share restoration state and member snapshots.
function updatePresetSaveButtons(side) {
  for (const button of side?.saveButtons || []) {
    button.disabled = button.presetSides.some(item => item.slots.some(entry => entry.prefightLoading));
  }
}

function savedTeamMembers(side) {
  return side.slots.filter(entry => entry.who.value)
    .map(entry => ({pid: entry.who.value, mode: entry.control.value, prefight: entry.prefight ? serializePrefight(entry) : null}));
}

async function fillSavedTeam(side, members, characters) {
  const known = new Set(characters.map(row => row.project_id));
  for (const entry of side.slots) entry.slot.remove();
  side.slots.length = 0;
  const present = members.filter(member => known.has(member.pid));
  const restores = [];
  for (const member of present.length || side.optional ? present : [null]) {
    const entry = side.addSlot();
    if (!member) continue;
    entry.who.value = member.pid;
    entry.control.value = member.mode;
    // A saved team may name a model that is no longer installed: that fighter falls back to the built-in AI.
    if (entry.control.value !== member.mode) entry.control.value = "LOCAL_AUTO";
    entry.showWho?.();
    entry.side = side;
    restores.push(loadPrefight(entry, entry.buffs, member.prefight));
  }
  updatePresetSaveButtons(side);
  const results = await Promise.all(restores);
  return {missing: members.length - present.length, failed: results.some(result => result === false)};
}

// Single teams use a separate file/API; either side can load any team without changing the other side or the map.
function singleTeamBar(side, characters, refreshers, sideName) {
  const bar = document.createElement("details");
  bar.className = "tt-presets";
  bar.innerHTML = `<summary>Saved teams</summary><div><select data-team><option value="">— saved teams —</option></select>
    <button type="button" class="tt-tool" data-team-load>Load</button>
    <button type="button" class="tt-tool" data-team-save>Save…</button>
    <button type="button" class="tt-tool" data-team-delete>Delete</button></div>`;
  const select = bar.querySelector("[data-team]");
  const saveButton = bar.querySelector("[data-team-save]");
  saveButton.presetSides = [side];
  (side.saveButtons ||= []).push(saveButton);
  updatePresetSaveButtons(side);
  select.setAttribute("aria-label", `${sideName} saved teams`);
  bar.querySelector("[data-team-save]").title = "Save this side's fighters, who controls them, and their casts before the fight.";
  bar.querySelector("[data-team-load]").title = `Replace the fighters on ${sideName} with a saved team. The other sides, map and fight name stay as they are.`;
  let savedTeams = [];
  const refresh = async (pick = select.value) => {
    try {
      savedTeams = (await api("/api/tabletop/saved-teams")).teams || [];
      select.replaceChildren(new Option("— saved teams —", ""), ...savedTeams.map(row => new Option(row.name, row.name)));
      select.value = pick;
    } catch (error) { toast(error.message, true); }
  };
  refreshers.push(refresh);
  bar.querySelector("[data-team-load]").addEventListener("click", async () => {
    const team = savedTeams.find(row => row.name === select.value);
    if (!team) return toast("Choose a saved team first.", true);
    const {missing, failed} = await fillSavedTeam(side, team.members, characters);
    if (failed) return toast(`Loaded fighters from “${team.name}” into ${sideName}, but could not restore casts before the fight. Saved cast choices have been kept.`, true);
    toast(missing ? `Loaded “${team.name}”; ${missing} fighter${missing === 1 ? " is" : "s are"} no longer available.` : `Loaded “${team.name}” into ${sideName}.`);
  });
  bar.querySelector("[data-team-save]").addEventListener("click", async () => {
    if (side.slots.some(entry => entry.prefightLoading)) return toast("Wait for casts before the fight to finish loading before saving this team.", true);
    const members = savedTeamMembers(side);
    if (!members.length) return toast("Choose at least one fighter on this side before saving.", true);
    const title = prompt("Name this team (fighters, controls and casts before the fight):", select.value || "");
    const name = (title || "").trim().replace(/\s+/g, " ").slice(0, 60);
    if (!name) return;
    let replace = false;
    if (savedTeams.some(row => row.name === name)) {
      if (!confirm(`Replace the saved team “${name}”?`)) return;
      replace = true;
    }
    try {
      const saved = await api("/api/tabletop/saved-teams", {body: {preset: {name, members, replace}}});
      await Promise.all(refreshers.map(fn => fn(fn === refresh ? saved.name : undefined)));
      toast(`Saved team “${saved.name}”.`);
    } catch (error) {
      // A concurrent save can introduce a collision; refresh before the next attempt, never silently replace it.
      await Promise.all(refreshers.map(fn => fn()));
      toast(error.code === "TEAM_NAME_EXISTS" ? "A team with that name was just saved. Save again to confirm replacing it." : error.message, true);
    }
  });
  bar.querySelector("[data-team-delete]").addEventListener("click", async () => {
    if (!select.value) return toast("Choose a saved team first.", true);
    if (!confirm(`Delete the saved team “${select.value}”?`)) return;
    try {
      await api(`/api/tabletop/saved-teams/${enc(select.value)}`, {method: "DELETE"});
      await Promise.all(refreshers.map(fn => fn()));
    } catch (error) { toast(error.message, true); }
  });
  refresh();
  return bar;
}

// Saved team setups: sides, who plays each fighter, their buffs before the
// fight, the map, its light and the fight name, kept by the Factory under its data folder.
function presetBar(sides, fightName, mapSelect, lightSelect, skillSelect, characters, describe) {
  const bar = document.createElement("details");
  bar.className = "tt-presets";
  bar.innerHTML = `<summary>Saved setups: all sides, map, light and name</summary><div><select data-preset aria-label="Saved setups"><option value="">— saved setups —</option></select>
    <button type="button" class="tt-tool" data-preset-load>Load</button>
    <button type="button" class="tt-tool" data-preset-save>Save…</button>
    <button type="button" class="tt-tool" data-preset-delete>Delete</button></div>`;
  const select = bar.querySelector("[data-preset]");
  const saveButton = bar.querySelector("[data-preset-save]");
  saveButton.presetSides = sides;
  for (const side of sides) (side.saveButtons ||= []).push(saveButton);
  for (const side of sides) updatePresetSaveButtons(side);
  let presets = [];
  const refresh = async (pick = "") => {
    try { presets = (await api("/api/tabletop/team-presets")).presets || []; } catch (error) { toast(error.message, true); return; }
    select.replaceChildren(new Option("— saved setups —", ""), ...presets.map(row => new Option(row.name, row.name)));
    select.value = pick;
  };
  bar.querySelector("[data-preset-load]").addEventListener("click", async () => {
    const preset = presets.find(row => row.name === select.value);
    if (!preset) return toast("Choose a saved setup first.", true);
    const restores = sides.map((side, index) => fillSavedTeam(side, preset.teams[index] || [], characters));
    if (preset.arena_id && [...mapSelect.options].some(option => option.value === preset.arena_id)) mapSelect.value = preset.arena_id;
    lightSelect.value = preset.light || "";
    skillSelect.value = preset.computer_skill || COMPUTER_SKILLS.length;
    describe();
    fightName.value = preset.fight_name || "";
    const results = await Promise.all(restores);
    const missing = results.reduce((sum, result) => sum + result.missing, 0);
    if (results.some(result => result.failed)) return toast(`Loaded fighters from “${preset.name}”, but could not restore casts before the fight. Saved cast choices have been kept.`, true);
    toast(missing ? `Loaded “${preset.name}”; ${missing} fighter${missing === 1 ? " is" : "s are"} no longer available.` : `Loaded “${preset.name}”.`);
  });
  bar.querySelector("[data-preset-save]").addEventListener("click", async () => {
    if (sides.some(side => side.slots.some(entry => entry.prefightLoading))) return toast("Wait for casts before the fight to finish loading before saving this setup.", true);
    const teams = sides.map(savedTeamMembers);
    if (!teams[0].length || !teams[1].length) return toast("Choose at least one fighter for each team before saving.", true);
    const title = prompt("Name this team setup:", select.value || fightName.value.trim() || "");
    if (!title || !title.trim()) return;
    if (presets.some(row => row.name === title.trim()) && !confirm(`Replace the saved setup “${title.trim()}”?`)) return;
    try {
      const saved = await api("/api/tabletop/team-presets", {body: {preset: {name: title, teams, arena_id: mapSelect.value || null, light: lightSelect.value || null, fight_name: fightName.value.trim() || null, computer_skill: skillSelect.value === "personal" ? "personal" : Number(skillSelect.value)}}});
      await refresh(saved.name);
      toast(`Saved “${saved.name}”.`);
    } catch (error) { toast(error.message, true); }
  });
  bar.querySelector("[data-preset-delete]").addEventListener("click", async () => {
    if (!select.value) return toast("Choose a saved setup first.", true);
    if (!confirm(`Delete the saved setup “${select.value}”?`)) return;
    try {
      await api(`/api/tabletop/team-presets/${enc(select.value)}`, {method: "DELETE"});
      await refresh();
    } catch (error) { toast(error.message, true); }
  });
  refresh();
  return bar;
}

// ------------------------------------------------------------------ top bar, keys, start
$("#ttTheme").addEventListener("change", event => setTheme(event.target.value));
// Fog preferences belong to the same tab/view and match as the fighter binding.
// The old origin-wide tt-fog value deliberately has no part in this choice.
function rememberFogView() {
  return app.matchId ? fogView(viewerStore.readFog(app.matchId)) : null;
}
// Show the chosen view and explain it on hover, in the same words as the Fog picker's options.
function setFogPicker() {
  const picker = $("#ttFog");
  if (!picker) return;
  picker.value = app.fog;
  picker.disabled = !app.matchId || !currentViewer().ready;
  const chosen = fogView(app.fog);
  if (chosen) picker.title = chosen.help;
}

$("#ttFog").addEventListener("change", async event => {
  const mode = event.target.value;
  if (!app.matchId) return;
  if (mode === NO_FOG_VIEW) { selectGMView(); return; }
  if (currentViewer().status !== "player" || !currentViewer().ready) {
    setFogPicker();
    openViewerPicker();
    return;
  }
  app.fog = fogView(mode) && fogOn(mode) ? mode : DEFAULT_FOG_VIEW;
  viewerStore.writeFog(app.matchId, app.fog);
  resetViewerPresentation();
  setFogPicker();
  if (app.state) { renderTokens(); renderInspector(); renderHighlights(); }
});
$("#ttViewerChange").addEventListener("click", openViewerPicker);
$("#ttViewerGateChoose").addEventListener("click", openViewerPicker);
$("#ttViewerApply").addEventListener("click", () => {
  const ids = [...$("#ttViewerChoices").querySelectorAll("input")].filter(input => input.checked).map(input => input.value);
  savePlayerView(ids);
});
$("#ttViewerGM").addEventListener("click", selectGMView);
$("#ttViewerAnother").addEventListener("click", () => {
  if (app.matchId) window.open(tabletopUrl(app.matchId, mintViewId()), "_blank", "popup=yes,noopener,width=1280,height=860");
});
$("#ttZoomIn").addEventListener("click", () => board.zoomBy(1.2));
$("#ttRoofs").addEventListener("click", event => {
  if (!isGMView()) return;
  const off = event.currentTarget.classList.toggle('is-off');
  event.currentTarget.setAttribute('aria-pressed', String(!off));
  if (app.state) renderTokens();
});
$("#ttZoomOut").addEventListener("click", () => board.zoomBy(1 / 1.2));
$("#ttFit").addEventListener("click", () => board.fit());
$("#ttCharacters").addEventListener("click", openCharacterList);
$("#ttMaps").addEventListener("click", () => window.open("/tabletop/maps", "tt-maps", "popup=yes,width=1280,height=860"));
$("#ttLobbyOpen").addEventListener("click", openLobby);
const pressed = (node, on) => node.setAttribute("aria-pressed", String(on));
$("#ttPanels").addEventListener("click", event => pressed(event.currentTarget, document.body.classList.toggle("panels-hidden")));
$("#ttFeedDetail").addEventListener("change", async () => {
  $("#ttFeed").replaceChildren();
  showNewest();
  if (app.matchId) appendFeed((await api(`/api/tabletop/matches/${enc(app.matchId)}/events?after=0`)).events);
});
$("#ttSoundToggle").addEventListener("click", event => {
  const on = toggleSound();
  pressed(event.currentTarget, on);
  writePreference("tt-sound", on ? "on" : "off");
});
$("#ttDiceToggle").addEventListener("click", event => {
  app.diceOn = !app.diceOn;
  pressed(event.currentTarget, app.diceOn);
  writePreference("tt-dice", app.diceOn ? "on" : "off");
});
$("#ttFullscreen").addEventListener("click", toggleFullscreen);
$("#ttNames").addEventListener("click", event => {
  const on = document.body.classList.toggle("show-names");
  pressed(event.currentTarget, on);
  writePreference("tt-names", on ? "on" : "off");
});
function syncRulesOverlay(on = readPreference("tt-rules-overlay") === "true") {
  pressed($("#ttRulesOverlay"), on);
}
$("#ttRulesOverlay").addEventListener("click", () => {
  const on = $("#ttRulesOverlay").getAttribute("aria-pressed") !== "true";
  board.setRulesOverlay(on); syncRulesOverlay(on);
});
syncRulesOverlay();
$("#ttPip").addEventListener("click", () => openPip().catch(error => toast(error.message, true)));

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen?.().catch(() => toast("Full screen is not allowed here.", true));
}

$("#ttViewport").addEventListener("contextmenu", event => {
  if (!abilityChoiceActive()) return;
  event.preventDefault();
  // A right press that turns into a ruler drag must not cancel the pick, and browsers disagree
  // about whether this event fires on the press or on the release. The ruler decides on release
  // (wireMapRuler's onPlainRightClick); here we only stay out of its way. The typeof guard keeps
  // cut-down harnesses that run this listener on its own (tests/tabletop_esc_cancel.test.mjs) working.
  if (typeof ruler === "object" && ruler.blocksCancel()) return;
  cancelAbilityChoice();
});

document.addEventListener("keydown", event => {
  // Cancellation works from a focused height/target select as well as the map.
  // Run before the shortcut guard, through the exact Cancel-button path.
  if (event.key === "Escape" && abilityChoiceActive()) {
    event.preventDefault?.();
    cancelAbilityChoice();
    return;
  }
  if (event.target.closest("input, select, textarea, dialog")) return;
  if (event.shiftKey && event.key.toLowerCase() === "r") { event.preventDefault(); $("#ttRulesOverlay").click(); }
  if (event.key === "f" || event.key === "F") toggleFullscreen();
  else if (event.key === "p" || event.key === "P") $("#ttPanels").click();
  // A covered view swallows these shortcuts instead of acting on a hidden turn. Space is left
  // unprevented on purpose so it still presses the focused button.
  else if ((event.key === " " || event.code === "Space") && app.menu?.end_turn && currentViewer().ready) { event.preventDefault(); actOnce(app.menu.end_turn); }
  else if ((event.key === "t" || event.key === "T") && app.state && !app.menu && !presentation()?.terminal && currentViewer().ready) autoStep();
  else if (event.key === "+" || event.key === "=") board.zoomBy(1.2);
  else if (event.key === "-") board.zoomBy(1 / 1.2);
});

// Keep a watching table in step with fights driven elsewhere (another tab, the sheet).
async function pollTable({readSeats = true} = {}) {
  if (app.loadingMatch) return;
  if (app.state?.menu_pending) { requestDeferredMenu(); return; }
  // Waiting for a player is idle work: another client may answer this very pause.
  // Read state only while a prompt is open; normal action/AI polling is unchanged.
  const waiting = app.waitingReaction;
  if (waiting && !app.polling && !document.hidden) {
    const request = refreshSequence, watchedState = app.state;
    const isCurrent = () => app.waitingReaction === waiting && app.matchId === waiting.matchId
      && refreshSequence === request && app.state === watchedState;
    app.polling = true;
    try {
      const [state] = await Promise.all([readTableState(waiting.matchId, app.fog), loadSeats()]);
      if (!isCurrent()) return;
      if (waiting.changed(state)) waiting.stop(state);
      else {
        // Built-in controller changes can update the roster without an event
        // or a different prompt. Keep ownership current while preserving the
        // exact answer promise and map-pick cursor. If a journal prefix did
        // advance, consume it before render can advance the display cursor.
        if (state.last_sequence > app.lastSequence) {
          const events = await api(`/api/tabletop/matches/${enc(waiting.matchId)}/events?after=${app.lastSequence}`);
          if (!isCurrent()) return;
          const complete = await eventsThroughState(events, state, waiting.matchId);
          if (!isCurrent()) return;
          // This branch read state first. A concurrent answer may have added
          // later events since then; leave them for the next poll/answer rather
          // than consuming a cursor beyond the snapshot we are about to show.
          const prefix = (complete.events || []).filter(row => row.event_sequence <= state.last_sequence);
          const rolls = new Set(prefix.map(row => row.roll_id).filter(Boolean));
          await playEvents({...complete, events: prefix,
            dice: (complete.dice || []).filter(roll => rolls.has(roll.roll_id)),
            last_sequence: state.last_sequence});
          if (!isCurrent()) return;
        }
        renderObservedState(state);
      }
    } catch (error) {
      if (app.waitingReaction === waiting) await handleUnavailableFight(error, waiting.matchId);
    }
    finally { app.polling = false; }
    return;
  }
  if (!app.matchId || app.busy || app.playing || app.seatStatus?.running || app.polling || document.hidden) return;
  const matchId = app.matchId, watchedState = app.state, fog = app.fog, request = refreshSequence;
  const isCurrent = () => !app.busy && !app.playing && app.matchId === matchId && app.state === watchedState
    && app.fog === fog && refreshSequence === request;
  app.polling = true;
  try {
    const [events] = await Promise.all([
      api(`/api/tabletop/matches/${enc(matchId)}/events?after=${app.lastSequence}`), readSeats ? loadSeats() : null,
    ]);
    if (!isCurrent()) return;
    // A local draft does not invalidate the fight. Poll only the lightweight
    // event/version receipt until something outside this chooser changes it.
    if (app.optionDraft?.matches(app.menu, matchId)
        && events.state_version === app.optionDraft.version && !(events.events || []).length) return;
    // Always reconcile the snapshot, including an empty/nonadvancing feed.
    // Visible prose and seat status are not reliable indicators of a new turn
    // or state_version. renderObservedState preserves an unchanged human menu.
    const state = await readTableState(matchId, fog);
    if (!isCurrent()) return;
    const complete = await eventsThroughState(events, state, matchId);
    if (!isCurrent()) return;
    await playEvents(complete);
    if (!isCurrent()) return;
    renderObservedState(state);
    resumeServerPrompt(state);
  } catch (error) { if (isCurrent()) await handleUnavailableFight(error, matchId); }
  finally { app.polling = false; }
}
// Each computer move is drawn as soon as it is saved, while the server works out the next one.
async function showAutomaticStep() {
  const matchId = app.matchId, fog = app.fog;
  const isCurrent = () => app.matchId === matchId && app.fog === fog;
  if (app.busy || !app.state || app.loadingMatch) return;
  const events = await api(`/api/tabletop/matches/${enc(matchId)}/events?after=${app.lastSequence}`);
  if (!isCurrent() || !(events.events || []).length) return;
  void drawAutomaticSteps();
  await playEvents(events);
}
// The table behind the steps being played, one read at a time: a step that lands during a read asks for one more.
// It is drawn in the playback queue, so never in the middle of a walk or a roll.
const stepDrawing = {wanted: false, reading: false};
async function drawAutomaticSteps() {
  stepDrawing.wanted = true;
  if (stepDrawing.reading) return;
  stepDrawing.reading = true;
  let matchId;
  try {
    while (stepDrawing.wanted) {
      stepDrawing.wanted = false;
      matchId = app.matchId;
      const fog = app.fog;
      const state = await readTableState(matchId, fog, false);
      const unplayed = await eventsThroughState({events: [], last_sequence: app.lastSequence}, state, matchId);
      if (app.matchId !== matchId) continue;
      await playEvents(unplayed);
      app.eventPlayback = app.eventPlayback.then(() => {
        if (app.matchId === matchId && app.fog === fog && state.last_sequence > app.state.last_sequence) render(state);
      });
      await app.eventPlayback;
    }
  } catch (error) { if (!await handleUnavailableFight(error, matchId)) toast(error.message, true); }
  finally { stepDrawing.reading = false; }
}
const fightStream = createFightStream({
  poll: pollTable,
  seatStatus: async status => {
    await loadSeats(status);
    if (!status.running && !app.automaticRun && app.playing) {
      app.playing = false;
      await refresh({observe: true});
    }
  },
  events: () => app.automaticRun || app.seatStatus?.running ? showAutomaticStep() : pollTable({readSeats: false}),
  // The read that follows a move usually carries the new menu already; only a table still without it asks again.
  changed: (_, kind) => kind === "menu-ready" && !app.state?.menu_pending ? null : refresh({observe: true}),
  onConnection: () => scheduleSeatPoll(),
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) return pollTable();
});

(async function start() {
  showStyle();
  appearance?.onChange(showStyle);
  // No legacy preference, roster shape or controller can silently create a view.
  app.fog = DEFAULT_FOG_VIEW;
  renderViewerIdentity();
  if (readPreference("tt-sound") === "on") pressed($("#ttSoundToggle"), toggleSound());
  app.diceOn = readPreference("tt-dice") !== "off";
  if (readPreference("tt-names") === "on") { document.body.classList.add("show-names"); pressed($("#ttNames"), true); }
  pressed($("#ttDiceToggle"), app.diceOn);
  const params = new URLSearchParams(location.search);
  const matchId = params.get("match");
  // A link made for one fighter chooses that fighter, unless this screen has chosen already.
  if (matchId && params.get("actor") && !viewerStore.read(matchId)) viewerStore.bindPlayer(matchId, [params.get("actor")]);
  if (matchId) await loadMatch(matchId);
  else {
    renderActionBar();
    const lobby = openLobby(), map = params.get("map");
    if (map) lobby.then(() => {   // the map editor sent someone here to fight on it
      const select = $(".tt-map-pick select");
      select.value = `battlefield:map.${map}`;
      select.dispatchEvent(new Event("change"));
    });
  }
  void loadDice();
  window.tabletop = {app, board, act, autoStep, loadMatch, runButton, useGroup};  // for smoke tests
})();
