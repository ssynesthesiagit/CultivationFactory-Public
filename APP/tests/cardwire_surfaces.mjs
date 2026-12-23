import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {actionCardModel, actionHoverText, renderTipCard, rulesTextFor} from '../static/tabletop/rules.js';
import {liveActor} from '../static/tabletop/live-state.js';
import {tipCard, tipText} from '../static/tabletop/sheet-tips.js';

const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const hover = payload.hover || payload;
const row = {label: 'Sample', hover, variant_of: 'base'};
const display = hover.player_card;
assert.equal(rulesTextFor({library: {groups: []}}, row), hover.text || display.text);
assert.equal(actionHoverText(row), hover.text || display.text);
const document = {createElement: () => ({innerHTML: '', prepend(node) { this.context = node.textContent; }})};
const rendered = renderTipCard(document, actionCardModel(row));
assert.equal(rendered.innerHTML, [display, ...(hover.related_cards || [])].map(card => card.html).join("\n"));
if (hover.context) assert.equal(rendered.context, `This use: ${hover.context}`);
if (process.argv[2] === "live") {
  assert.ok(rendered.context.includes("Once per round"));
  const model = actionCardModel({...row, detail: {range: "30 feet"}});
  assert.ok(model.context.includes("Once per round") && model.context.includes("Range: 30 feet"));
}
if (process.argv[2] === 'status') {
  const actor = {entity_id: "mei", hit_points: {current: 10, maximum: 10}, conditions: [
    {condition_id: "condition:typed.mark.sample.mei", display_name: "Sample mark", detail: payload.detail, hover}]};
  const [condition] = liveActor(actor, {state: {presentation: {actors: []}}, matchId: "fight", manual: true}).conditions;
  assert.ok(tipText({condition}).includes(payload.detail));
  const card = tipCard({condition}, document);
  assert.equal(card.innerHTML, display.html);
  assert.equal(card.context, `This use: ${hover.context}`);
  assert.ok(hover.context.includes("Applied by Mei") && hover.context.includes("Lasts until removed."));
  assert.ok(hover.context.includes("The next hit consumes this mark.") && hover.context.includes("Used by: Spend Sample."));
}
if (process.argv[2] === 'builder') {
  const source = fs.readFileSync('static/app.js', 'utf8');
  const declaration = source.match(/function recordCard\(display\) \{[\s\S]*?\n\}/)[0];
  const context = vm.createContext({document});
  vm.runInContext(declaration, context);
  assert.equal(context.recordCard(display).innerHTML, display.html);
}
