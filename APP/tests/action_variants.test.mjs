import test from 'node:test';
import assert from 'node:assert/strict';
import {actionCardModel, actionHoverText} from '../static/tabletop/rules.js';

const base = 'action:test.darkvision';
const rows = [[], ['Persistent — no Concentration'], ['Stronger — 120-foot Darkvision'], ['Persistent — no Concentration', 'Stronger — 120-foot Darkvision']].map((labels, i) => ({
  source_definition_id: base + '.' + i, label: 'opaque unrelated label ' + i, options: [{candidate_id: 'candidate-' + i}],
  cost_label: [0, 2, 2, 4][i] + ' Qi',
  variant: {base_key: base, base_label: 'Meld: Darkvision', choices: labels.map((label, n) => ({axis: ['duration', 'strength'][n], key: String(n), label, costs: [['resource:core.qi', 2]]}))},
}));

test('tooltips name the ability and actual choices, not legacy CP suffixes', () => {
  const row = {...rows[3], label: 'Meld: Darkvision (Persistent) (2 CP)', detail: {cost: '4 Qi'}, economy: 'ACTION'};
  const model = actionCardModel(row, {rules: 'Touch one creature. Lasts up to 1 hour.'});
  assert.match(model.title, /Meld: Darkvision.*Persistent.*Stronger/);
  assert.ok(!model.title.includes('(2 CP)'));
  const hover = actionHoverText(row, {rules: 'Touch one creature. Lasts up to 1 hour.'});
  assert.match(hover, /4 Qi/);
  assert.ok(!hover.includes('(2 CP)'));
});
