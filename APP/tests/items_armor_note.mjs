// Execute the actual Items renderer with a tiny DOM adapter; no browser needed.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { initItems, renderItems } from '../static/tabletop/items.js';
const sheet = JSON.parse(readFileSync(0, 'utf8'));
const root = { addEventListener() {}, replaceChildren(...children) { this.children = children; } };
const h = (tag, attrs, ...children) => ({tag, attrs, children});
globalThis.document = {createElement: () => ({append() {}}), createTextNode: text => text};  // each item's own words
initItems({h, $: () => root, sheet: () => sheet});
renderItems();
assert.ok(JSON.stringify(root.children).includes(sheet.equipment.armor_note));
assert.ok(sheet.equipment.items.some(item => !item.worn && item.kind === 'armor'));
console.log('Items renderer: carried-armour note visible');
