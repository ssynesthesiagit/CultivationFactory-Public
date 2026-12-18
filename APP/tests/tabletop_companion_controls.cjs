// Companion IDs can share the Factory prefix but are not primary character routes.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../static/tabletop/tabletop.js'), 'utf8');
function body(name) {
  const match = new RegExp(`(?:async )?function ${name}\\(`).exec(source);
  const start = match?.index ?? -1;
  assert.ok(start >= 0, name);
  return source.slice(start, source.indexOf('\n}', start) + 2);
}
const companion = {entity_id: 'actor:factory.summon.match.guard', primary_combatant: false,
  display_name: 'Bone Guard', hit_points: {current: 40, maximum: 40}, defenses: [], resources: [], conditions: [],
  turn_state: {}, speed_ft: 30, movement_remaining_ft: 30, position: {x: 1, y: 1}};
const owner = {...companion, entity_id: 'actor:factory.owner', primary_combatant: true, display_name: 'Owner'};
const actorRows = [companion, owner];
const calls = [];
const host = {innerHTML: '', querySelector() { return {textContent: '', addEventListener() {}, setAttribute() {}, classList: {toggle() {}}}; },
  querySelectorAll() { return []; }};
const context = vm.createContext({
  app: {selected: new Set([companion.entity_id]), busy: false, matchId: 'fight'},
  $: () => host, actorById: id => actorRows.find(actor => actor.entity_id === id),
  projectOf: id => id.startsWith('actor:factory.') ? id.slice('actor:factory.'.length) : null,
  presentation: () => ({terminal: false}), teamIndex: () => 0, TEAM_COLORS: ['#fff'], initials: () => 'BG',
  pct: () => 100, escapeHtml: String, resourceText: () => '', shownCondition: () => true,
  conditionTone: () => 'neutral', conditionText: () => '', isManualActor: () => true,
  board: {centerOn() {}}, toast() {}, document: {body: {dataset: {theme: 'jade'}}},
  window: {open: (...args) => calls.push(['open', ...args]), confirm: () => true},
  enc: encodeURIComponent, api: async (...args) => calls.push(['api', ...args]), refresh: async () => {},
});
(async () => {
  vm.runInContext([body('renderInspector'), body('setControl'), body('openSheetFor')].join('\n'), context);
  context.renderInspector();
  assert.ok(!host.innerHTML.includes('Played by'), 'companion does not expose rejected control buttons');
  assert.ok(!host.innerHTML.includes('Open full sheet'), 'companion does not expose a nonexistent sheet route');
  await context.setControl(companion.entity_id, 'LOCAL_AUTO');
  context.openSheetFor(companion.entity_id);
  assert.equal(calls.length, 0, 'direct companion control and sheet calls are inert');
  context.app.selected = new Set([owner.entity_id]);
  context.renderInspector();
  assert.ok(host.innerHTML.includes('Played by'), 'primary character retains control buttons');
  assert.ok(host.innerHTML.includes('Open full sheet'), 'primary character retains its full sheet');
  console.log('companion sheet and control buttons: PASS');
})().catch(error => { console.error(error); process.exitCode = 1; });
