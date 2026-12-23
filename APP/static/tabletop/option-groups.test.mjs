import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
import {retainMenuInspection} from "./assisted-menu.js";
import {expandMovementGrid} from "./movement-grid.js";

// An unchanged poll must not redraw the action bar.
// render() kept the received menu by reference. Opening a lazy group writes into that same row (useGroup,
// expandSource, retainMenuInspection), so the next identical poll must still match. This runs
// the real render and renderObservedState from tabletop.js.
const barScrollSource = readFileSync(new URL("./tabletop.js", import.meta.url), "utf8");
function barScrollFunction(name) {
  const start = barScrollSource.search(new RegExp(`(?:async )?function ${name}\\(`));
  assert.notEqual(start, -1, `${name} must exist in tabletop.js`);
  return barScrollSource.slice(start, barScrollSource.indexOf("\n}", start) + 2);
}
function barScrollPoll(sequence) {
  return {
    last_sequence: sequence,
    presentation: {match_id: "m1", display_name: "Fight", current_actor_id: "hero", round_number: 1, zones: [],
      actors: [{entity_id: "hero", display_name: "Hero", active: true, team: 0, position: {x: 1, y: 1, z: 0}}]},
    menu: {manual: true, actor_id: "hero", decision_id: "d1", state_version: 3, control_mode: "manual", turn_mode: "manual",
      actions: [{source_definition_id: "door", label: "Open Door", lazy: true},
        {source_definition_id: "dash", label: "Dash", lazy: false, options: [{id: "dash"}]}],
      moves: []},
  };
}
function barScrollHarness(app) {
  const counts = {actionBar: 0};
  const classList = {contains: () => false, add() {}, remove() {}, toggle() {}};
  const ctx = vm.createContext({
    app, retainMenuInspection, expandMovementGrid, JSON, Object, Array, String, Boolean, Map, Set, Uint8Array,
    $: () => ({textContent: "", innerHTML: "", classList, querySelector: () => null}),
    requestAnimationFrame() {},
    board: {setRoofView() {}, setMap() {}, fit() {}, setRemembered() {}},
    modelOwner: () => false, playsHere: () => true, phone: {update() {}}, isManualActor: () => true, isGMView: () => false, teamIndex: () => 0, serverDriving: () => false, pausedNote: () => "",
    actorById: id => (app.state?.presentation?.actors || []).find(actor => actor.entity_id === id) || null,
    mapFromState: () => ({width: 2, height: 2, walls: [], objects: [], trees: [], decor: [], background: {url: ""},
      cells: {blocked: [0, 0, 0, 0], sight: [0, 0, 0, 0]}, centerlineCells: [], floors: []}),
    wallSightCells: () => [], opacityGrid: () => [], rememberFog: () => [],
    reconcileViewerIdentity: () => false, reconcileOptionDraft() {}, invalidateTargeting() {},
    renderZones() {}, renderTokens() {}, renderInitiative() {}, renderRoster() {}, renderInspector() {},
    renderItemsPanel() {}, scheduleAutoPlay() {}, renderHighlights() {}, broadcastActors() {},
    renderPip() {}, scheduleSeatPoll() {}, requestDeferredMenu() {},
    maybeOpenFightSummary() {}, // render() calls it after a fight ends; this fight is open, so it does nothing
    renderActionBar() { counts.actionBar++; }, showThinking() {},
  });
  vm.runInContext([barScrollFunction("menuHere"), barScrollFunction("render"), barScrollFunction("renderObservedState")].join("\n"), ctx);
  return {ctx, counts};
}

test("an unchanged poll does not rebuild the action bar after a lazy group was opened", () => {
  const app = {matchId: "m1", state: null, menu: null, receivedState: null, selected: new Set(), fog: "all",
    movePositions: new Map(), docks: new Map(), lastSequence: 0, seatStatus: null};
  const {ctx, counts} = barScrollHarness(app);
  ctx.render(barScrollPoll(5));
  assert.equal(counts.actionBar, 1, "the first render draws the bar once");
  // The player opens Open Door: useGroup writes the expanded group into the live row in place.
  Object.assign(app.menu.actions[0], {lazy: false, expanded_from_lazy: true, options: [{id: "door.open"}]});
  counts.actionBar = 0;
  ctx.renderObservedState(barScrollPoll(5));
  ctx.renderObservedState(barScrollPoll(5));
  assert.equal(counts.actionBar, 0, "an unchanged poll must not rebuild the bar");
  ctx.renderObservedState(barScrollPoll(6));
  assert.equal(counts.actionBar, 1, "a real change still redraws the bar");
  assert.equal(app.menu.actions[0].options.length, 1, "the opened group stays open across a real change");
});
