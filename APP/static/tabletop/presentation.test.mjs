// Node-only client regressions: no browser or GUI is launched.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {rulesTextFor, uniqueRuleBlocks} from './rules.js';
const read = name => readFileSync(new URL(name, import.meta.url), 'utf8');
const {layoutText} = await import(`data:text/javascript,${encodeURIComponent(read('./presentation.js'))}`);
const table = read('./tabletop.js'), sheet = read('./sheet.js');
const between = (source, start, end) => source.slice(source.indexOf(start), source.indexOf(end, source.indexOf(start)));
const cleanRules = text => String(text || '');

test('pop-out sheet description and library index consume the shared layout', () => {
  const state = {};
  const plainRules = cleanRules, norm = x => String(x).toLowerCase();
  const funcs = new Function('layoutText', 'state', 'plainRules', 'norm', 'uniqueRuleBlocks', 'rulesTextFor', `${between(sheet, 'function indexLibraryText(', '\nfunction plainRules(')}\n${between(sheet, 'function describe(', '\n// Not a GM process:')}; return {indexLibraryText, describe};`)(layoutText, state, plainRules, norm, uniqueRuleBlocks, rulesTextFor);
  const hover = {text: 'Path technique\nEffect: Protect an ally.\nOnce per turn: available again next turn.'};
  funcs.indexLibraryText({groups: [{entries: [{name: 'Path technique', button_id: 'path', text: 'old flat text', hover}]}]});
  assert.equal(state.textByButton.get('path'), hover.text);
  assert.equal(funcs.describe({id: 'path', label: 'Path technique', description: 'old flat text', hover}), hover.text);
  // The library renders the shared card, with the same complete hover/text fallback.
  assert.match(sheet, /renderTipCard\(document, actionCardModel\(\{label: item\.name, hover: item\.hover\},\s*\{rules: layoutText\(item\.hover\) \|\| item\.text \|\| item\.summary\}\)\)/);
});
