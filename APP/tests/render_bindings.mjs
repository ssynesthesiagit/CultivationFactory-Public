// The table's render() helpers that the Node harnesses do not exercise, as no-ops, and an empty condition list. A harness spreads
// renderBindings first, then its own keys: an override (a spy, a value, or a forbidden stub) always wins.
// Some harnesses compile real declarations that shadow these parameters; explicit overrides also win.
const noop = () => {};

// Extracted table functions use the polling path when the test stubs transport.
export const disconnectedFightStream = Object.freeze({
  open: false, stop: noop, watch: noop, observeStatus: observe => observe(),
});

export const renderBindings = Object.freeze({
  fightStream: disconnectedFightStream,
  conditionInfo: Object.freeze({rows: {}}),
  reconcileViewerIdentity: noop,
  maybeOpenFightSummary: noop,
  reconcileOptionDraft: noop,
  invalidateTargeting: noop,
  renderTokens: noop,
  renderZones: noop,
  renderInitiative: noop,
  renderInspector: noop, holds: () => false, reactions: {update() {}, wipe() {}},
  renderActionBar: noop,
  renderItemsPanel: noop,
  scheduleAutoPlay: noop,
  renderHighlights: noop,
  broadcastActors: noop,
  renderPip: noop,
  scheduleSeatPoll: noop,
  requestDeferredMenu: noop,
  phone: Object.freeze({on: false, update: noop}),  // a computer
  showThinking: noop,
  playsHere: () => true,
  playedBy: () => 'you',
  showNewest: noop,
  sheetFor: noop,
});
