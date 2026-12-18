// No browser: real sheet-service payload through the shipped library DOM builder.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
import {test} from "node:test";
import {readStdinPayload} from "./node_stdin.mjs";

const root = new URL("../static/tabletop/", import.meta.url);
const load = async name => import(new URL(name, root));
const {actionCardModel, renderTipCard, cleanRules, ruleSummary} = await load("rules.js");
const {layoutText} = await load("presentation.js");
// Expected clocks are derived from the rendered hover text itself, not from a printed
// line shape: records print their clocks in more than one grammar now.
const clockOf = (items, label) => items.find(item => item.startsWith(`${label}: `));
const rawEntry = (await readStdinPayload()).trim();
const entry = rawEntry ? JSON.parse(rawEntry) : {id: "", name: "no provided entry"};

function h(tag, attrs, ...kids) {
  return {tag, attrs, kids: kids.flat(Infinity).filter(k => k != null && k !== false)};
}
const source = readFileSync(new URL("sheet.js", root), "utf8");
const context = vm.createContext({h, actionCardModel, renderTipCard, cleanRules, ruleSummary, layoutText,
  document: {createElement: tag => h(tag, {})},
  state: {libOpen: new Set([entry.id]), libPick: new Map(), byId: new Map()},
  LIB_STATUS: {info: {cls: "", title: "", label: "Rules"}}});
vm.runInContext(source.slice(source.indexOf("function inlineMd("), source.indexOf("function renderLibrary()")), context);

test(`expanded library distinguishes both printed clocks: ${entry.name}`, {skip: !rawEntry}, () => {
  assert.ok(entry.id, "Supplied library entry must include an id");
  const hoverItems = layoutText(entry.hover).split(/\n| · /).map(line => line.replace(/^- /, ""));
  const casting = clockOf(hoverItems, "Time");
  const duration = clockOf(hoverItems, "Duration");
  assert.ok(casting && duration, "hover prints both clocks");

  function assertClocks(items) {
    assert.deepEqual(items.filter(item => item.startsWith("Time:")), [casting]);
    assert.deepEqual(items.filter(item => item.startsWith("Duration:")), [duration]);
  }
  // The plain hover and its card-only fallback must each show both clocks.
  for (const hover of [entry.hover, {...entry.hover, text: ""}]) {
    const items = layoutText(hover).split(/\n| · /).map(line => line.replace(/^- /, ""));
    assertClocks(items);
  }

  const article = context.libCard(entry, "");
  const card = article.kids.find(child => child.innerHTML);
  assert.ok(card, "The expanded library entry must render its player card");
  // Only the visible overview counts. The collapsed Rules also contains both source lines.
  const overview = card.innerHTML.split("<details>")[0];
  const bullets = Array.from(overview.matchAll(/<li>(.*?)<\/li>/g), match => match[1]);
  const facts = overview.match(/<p class="card-facts">(.*?)<\/p>/)[1].split(" · ");
  assertClocks([...bullets, ...facts]);
});
