// Real board + real shared module, with persisted table diagnostics and deterministic DOM/time.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const movement = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
(async () => {
  const {runMovementHover} = await import('./movement_tooltip_hover.mjs');
  const {heightMovement} = await import('../static/tabletop/flight-ui.js');
  await runMovementHover(movement);
  // Retain the production page's state/aiming wiring check.
  const page = fs.readFileSync(path.join(__dirname, '../static/tabletop/tabletop.js'), 'utf8');
  const start = page.indexOf('function renderHighlights(');
  const source = page.slice(start, page.indexOf('\n}', start) + 2);
  let passed;
  const ctx = vm.createContext({app: {state: {menu: {movement_explanation: movement}}},
    board: {setHighlights() {}, setMovementExplanation(value) {passed = value;}},
    renderTokens() {}, actorById: () => null, heightMovement, selectedMoves: () => [], moveHeight: () => 0});
  vm.runInContext(source, ctx);
  // The page now adapts destination cards to the selected height before rendering.
  ctx.renderHighlights(); assert.deepEqual(passed, heightMovement(movement, [], 0));
  ctx.app.targeting = {areas: [], destinations: [], byTarget: new Map()};
  ctx.renderHighlights(); assert.equal(passed, null);
  console.log('movement square/token renderer and rest-delay dismissal: PASS');
})().catch(error => { console.error(error); process.exitCode = 1; });
