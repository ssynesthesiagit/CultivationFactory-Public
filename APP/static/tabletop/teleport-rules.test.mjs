import test from 'node:test';
import assert from 'node:assert/strict';
import {rulesTextFor, actionSummary} from './rules.js';
import {readFileSync} from 'node:fs';

test('a selected creature cannot bypass the resolving teleport map picker', async () => {
  const source = readFileSync(new URL('./tabletop.js', import.meta.url), 'utf8');
  const start = source.indexOf('async function useGroup(');
  const end = source.indexOf('\nfunction chooseFromList(', start);
  const code = source.slice(start, end);
  const calls = [];
  const use = new Function('app', 'actOnce', 'toast',
    `${code}\nreturn useGroup;`)({busy: false, menu: {actor_id: 'owner'}},
      id => {calls.push(id); return Promise.resolve(true);}, () => {});
  assert.equal(await use({destination_choice: true, options: [
    {candidate_id: 'first', target_ids: ['owner'], destination: {x: 1, y: 1}},
    {candidate_id: 'shortcut', target_ids: ['owner'], destination: {x: 2, y: 2}},
  ]}, {preferTargets: ['owner']}), true);
  assert.deepEqual(calls, ['first']);
});

test('structured teleport hover does not repeat the printed rules', () => {
  const effect = 'Teleport to an unoccupied space you can see within range.';
  const sheet = {library: {groups: [{entries: [{name: 'Empty Step',
    text: `### Empty Step\nAction Type: Bonus Action\nRange: 20 feet\nCost: 1 CP or 1 Stamina\n${effect}`}]}]}};
  const own = `Empty Step\nAction Type: Bonus Action\nRange: 20 feet\nCost: 1 Stamina\n${effect}\nThis version costs 1 Stamina in total.`;
  const result = rulesTextFor(sheet, {label: 'Empty Step', description: own});
  assert.equal(result, own);
  assert.equal(result.split(effect).length - 1, 1);
  const row = {economy: 'BONUS_ACTION', detail: {cost: '1 Stamina'}, description: effect};
  assert.equal(actionSummary(row, {includeRule: false}), 'Bonus action · Cost: 1 Stamina');
  assert.match(actionSummary(row), /Teleport to/);
});

test('a row with its own record keeps it; library text fills only an absent row', () => {
  const sheet = {library: {groups: [{entries: [{name: 'Step', text: 'Both ends must be in Darkness.'}]}]}};
  assert.equal(rulesTextFor(sheet, {label: 'Step', description: 'This version costs 1 Qi.'}), 'This version costs 1 Qi.');
  assert.equal(rulesTextFor(sheet, {label: 'Step', description: ''}), 'Both ends must be in Darkness.');
});
