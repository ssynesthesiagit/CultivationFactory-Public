// Run the actual table condition renderer with service-produced text; no browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const data = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const source = fs.readFileSync(path.join(__dirname, '../static/tabletop/tabletop.js'), 'utf8');
const start = source.indexOf('function conditionText(');
assert.ok(start >= 0);
const names = ['conditionText', 'conditionTextBody', 'conditionTone'];
const body = names.map(name => {
  const at = source.indexOf(`function ${name}(`);
  assert.ok(at >= 0, name);
  return source.slice(at, source.indexOf('\n}', at) + 2);
}).join('\n');
const tones = source.match(/const TONE_MEANING = .*;/)[0];
const ctx = vm.createContext({conditionInfo: {rows: data.conditions}});
vm.runInContext(tones, ctx);
vm.runInContext(body, ctx);
assert.equal(ctx.conditionTextBody(data.row), data.row.detail);
assert.match(ctx.conditionText(data.row), /Pill colour: red: this works against it/);
assert.match(ctx.conditionText(data.row), /can't willingly take a step closer/);
assert.ok(!ctx.conditionText(data.row).includes('(GM)'));
assert.ok(!ctx.conditionText({condition_id: 'condition:typed.frightened'}).includes('(GM)'));
const burning = ctx.conditionText({condition_id: 'condition:typed.burning'});
assert.ok(!burning.includes('(GM)'));
assert.match(burning, /Fire damage at the start of each of its turns/);
assert.match(burning, /for the effect's duration/);
assert.match(burning, /It or an adjacent creature can use an Action to extinguish one Burn\./);
// fix/h43-cond 66ef9c80, approved in QUEUE: Poisoned checks are automated.
assert.match(ctx.conditionText({condition_id: 'condition:typed.poisoned'}), /attack rolls and all ability checks have Disadvantage/);
assert.ok(!ctx.conditionText({condition_id: 'condition:typed.poisoned'}).includes('The table does not enforce'));
console.log('condition renderer detailed and fallback readings: PASS');
