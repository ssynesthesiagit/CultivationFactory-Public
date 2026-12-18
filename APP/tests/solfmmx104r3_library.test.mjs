// No browser: exercise the shipped library DOM builder with complete owner rules.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
import {test} from "node:test";
import {installDOM} from "./objects_dom_stub.mjs";

const root = new URL("../static/tabletop/", import.meta.url);
const load = async name => import(new URL(name, root));
const {renderRules, cleanRules, ruleSummary, renderTipCard, actionCardModel} = await load("rules.js");
const {layoutText} = await load("presentation.js");
const printed = JSON.parse(readFileSync(new URL("../authority/typed_mechanics/rules_text.json", import.meta.url), "utf8"));
const ids = ["tianxia.path.body_refining.feature.core_tempering_expression", "TAL_UNMAKING_BLACK_TRACE"];
// Standalone client expectations are independent of server formatting. The
// Python service regression also pipes its real response through this renderer.
const entries = process.argv.includes("--service") ? JSON.parse(readFileSync(0, "utf8")) :
  ids.map(id => ({id, name: id === ids[0] ? "Core Tempering Expression" : "Black Trace",
    text: printed[id], hover: {text: printed[id]}, status: "info"}));
const document = installDOM("<body></body>");
function h(tag, attrs, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value != null && value !== false) node.setAttribute(key, value);
  }
  node.append(...kids.flat(Infinity).filter(k => k != null && k !== false));
  return node;
}
// The shared stub stores each node's own text separately from its descendants.
const textOf = node => node.textContent + (node.childNodes || []).map(textOf).join("");
const find = (node, selector) => node.querySelectorAll(selector);
const source = readFileSync(new URL("sheet.js", root), "utf8");
const context = vm.createContext({document, h, renderRules, cleanRules, ruleSummary, layoutText, renderTipCard, actionCardModel,
  state: {libOpen: new Set(ids), byId: new Map(), libPick: new Map()}, LIB_STATUS: {info: {cls: "", title: "", label: "Rules"}}});
vm.runInContext(source.slice(source.indexOf("function inlineMd("), source.indexOf("function renderLibrary()")), context);

for (const entry of entries) test(`library retains sections and associated rules: ${entry.name}`, () => {
  const node = context.libCard(entry, "");
  if (process.argv.includes("--service")) {
    const card = entry.hover.player_card;
    assert.ok(card);
    assert.equal(layoutText(entry.hover), card.text);
    const rendered = node.querySelector(".player-card");
    assert.ok(rendered);
    const html = rendered.parentNode.innerHTML;
    assert.equal(html, card.html);
    // The shared DOM keeps innerHTML but does not parse its text nodes.
    // Compare the visible overview, excluding the title and collapsed Rules.
    const overview = html.split("</h3>")[1].split("<details>")[0]
      .replace(/<\/(?:p|h4|li)>/g, " ").replace(/<[^>]*>/g, "")
      .replace(/&(?:amp|lt|gt|quot|#x27|#39);/g, entity =>
        ({"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#x27;": "'", "&#39;": "'"})[entity]);
    const normalize = text => text.replace(/^\s*-\s+/gm, "").replace(/\s+/g, " ").trim();
    assert.equal(normalize(overview), normalize(card.text));
    return;
  }
  const ruleNode = node.querySelector(".lib-text");
  assert.ok(ruleNode);
  const headings = find(ruleNode, ".lib-h").map(textOf);
  const expectedHeadings = printed[entry.id].split("\n").filter(l => /^#+ /.test(l)).map(l => l.replace(/^#+ /, ""));
  assert.deepEqual(headings, expectedHeadings);
  assert.equal(layoutText(entry.hover), printed[entry.id].trim());
  // Structure derived from the printed text itself: every bullet line renders as one
  // list item, consecutive bullets share one list, each bullet's bold title survives
  // into its item, and each printed table renders with its headers.
  const sourceLines = cleanRules(printed[entry.id]).split("\n");
  const bulletLines = sourceLines.filter(l => /^\s*(?:[-*•]|\d+\.)\s+/.test(l));
  let bulletRuns = 0, inRun = false;
  for (const line of sourceLines) {
    const bullet = /^\s*(?:[-*•]|\d+\.)\s+/.test(line);
    if (bullet && !inRun) bulletRuns++;
    inRun = bullet;
  }
  assert.equal(find(ruleNode, "li").length, bulletLines.length, "one list item per printed bullet");
  assert.equal(find(ruleNode, "ul").length, bulletRuns, "one list per consecutive bullet run");
  const renderedItems = find(ruleNode, "li").map(textOf);
  for (const line of bulletLines) {
    const title = line.match(/^\s*(?:[-*•]|\d+\.)\s+\*\*(.+?)\*\*:?/);
    if (!title) continue;
    const words = title[1].replace(/[*`]/g, "").replace(/:\s*$/, "").trim();
    assert.ok(renderedItems.some(item => item.includes(words)), `bullet title ${words} missing from render`);
  }
  const sourceTables = [];
  for (let i = 0; i + 1 < sourceLines.length; i++) {
    if (/^\s*\|.*\|\s*$/.test(sourceLines[i]) && /^\s*\|[\s:|-]+\|\s*$/.test(sourceLines[i + 1])) {
      sourceTables.push(sourceLines[i].trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim().replace(/\*\*/g, "")));
    }
  }
  const tables = find(ruleNode, "table");
  assert.equal(tables.length, sourceTables.length, "one rendered table per printed table");
  tables.forEach((table, i) => assert.deepEqual(find(table, "th").map(textOf), sourceTables[i]));
});
