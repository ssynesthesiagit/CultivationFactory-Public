// Reads the character sheet's Abilities tab without a browser: the shipped functions, no formatter of its own.
import fs from "node:fs";
import {abilityCard, abilityLine} from "../static/tabletop/sheet-abilities.js";
import {renderReadableRules} from "../static/tabletop/rules.js";
class Node {
  constructor(tag, attrs, children) { this.tag = tag; this.attrs = attrs || {}; this.children = children.flat(Infinity).filter(v => v !== null && v !== undefined); }
  append(...nodes) { this.children.push(...nodes); }
  prepend(node) { this.children.unshift(node); }
  setAttribute(key, value) { this.attrs[key] = value; }
  set innerHTML(html) { this.children = [String(html).replace(/<[^>]*>/g, ' ').replace(/&(?:amp|lt|gt|quot|#x27|#39);/g, entity => ({'&amp;':'&', '&lt;':'<', '&gt;':'>', '&quot;':'"', '&#x27;':"'", '&#39;':"'"})[entity])]; }
  set textContent(text) { this.children = [String(text)]; }
  get textContent() { return this.children.map(v => v instanceof Node ? v.textContent : String(v)).join(" "); }
}
const h = (tag, attrs, ...children) => new Node(tag, attrs, children);
const document = {createElement: tag => h(tag), createTextNode: String};
const library = JSON.parse(fs.readFileSync(0, "utf8"));
function render(row) {
  row.summary = abilityLine(row);
  row.text = abilityCard(document, row).textContent;
}
for (const group of library.groups || []) {
  for (const row of group.entries || []) render(row);
  for (const aspect of group.aspects || []) {
    aspect.text = renderReadableRules(document, aspect.text).textContent;
    for (const row of aspect.entries || []) render(row);
  }
}
process.stdout.write(JSON.stringify(library));
