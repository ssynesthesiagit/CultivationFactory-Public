// CHARLIST1: the table's top bar has a Characters button that opens the pop-out sheet window on the
// character list (?pick=1), so any saved character's sheet is reachable in and out of a fight.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const tabletopHtml = fs.readFileSync(new URL("../static/tabletop/tabletop.html", import.meta.url), "utf8");
const tabletopSource = fs.readFileSync(new URL("../static/tabletop/tabletop.js", import.meta.url), "utf8");
const sheetSource = fs.readFileSync(new URL("../static/tabletop/sheet.js", import.meta.url), "utf8");

function between(source, startMarker, endMarker) {
  const start = source.indexOf(startMarker);
  assert.ok(start >= 0, `missing ${startMarker}`);
  const end = source.indexOf(endMarker, start);
  assert.ok(end > start, `missing ${endMarker} after ${startMarker}`);
  return source.slice(start, end);
}

function fnSource(source, startMarker) {
  return between(source, startMarker, "\n}\n") + "\n}\n";
}

test("the top bar has an always-enabled Characters button beside Fights", () => {
  const button = tabletopHtml.match(/<button\b[^>]*id="ttCharacters"[^>]*>/);
  assert.ok(button, "tabletop.html has a button with id ttCharacters");
  const tag = button[0];
  assert.match(tag, /class="tt-tool"/);
  assert.match(tag, /type="button"/);
  assert.ok(tag.includes('title="Open a character sheet — pick any saved character"'), tag);
  assert.doesNotMatch(tag, /\bdisabled\b/);
  // Focusable keyboard control, no global hotkey was added.
  const tools = between(tabletopHtml, '<div class="tt-top-tools">', '<select id="ttTheme"');
  assert.ok(tools.includes('id="ttCharacters"'));
  assert.ok(tools.indexOf('id="ttCharacters"') < tools.indexOf('id="ttLobbyOpen"'));
  assert.equal(tools.match(/id="ttCharacters"/g).length, 1);
  // Nothing disables it later (it works in and out of a fight, player and Game Master views).
  assert.doesNotMatch(tabletopSource, /\$\("#ttCharacters"\)[^\n]*\.disabled/);
  assert.match(tabletopSource, /\$\("#ttCharacters"\)\.addEventListener\("click", openCharacterList\)/);
});

function openCharacterList(windowOpen) {
  const toasts = [];
  const src = fnSource(tabletopSource, "function openCharacterList(");
  const ctx = {window: {open: windowOpen}, toast: (message, bad) => toasts.push({message, bad}), console};
  vm.createContext(ctx);
  vm.runInContext(`${src}\n;openCharacterList`, ctx)();
  return toasts;
}

test("the button opens the pop-out sheet window on the character list", () => {
  const calls = [];
  const toasts = openCharacterList((...args) => { calls.push(args); return {}; });
  assert.deepEqual(calls, [["/tabletop/sheet?pick=1", "tt-sheet-characters", "popup=yes,width=1280,height=860"]]);
  assert.deepEqual(toasts, []);
  // Same window size as a character's own sheet.
  const sheetWindow = fnSource(tabletopSource, "function openSheetFor(");
  const size = /"(popup=yes,width=\d+,height=\d+)"/.exec(sheetWindow)?.[1];
  assert.equal(calls[0][2], size);
});

test("a blocked pop-up tells the player what to do", () => {
  const toasts = openCharacterList(() => null);
  assert.equal(toasts.length, 1);
  assert.equal(toasts[0].message, "Your browser blocked the pop-up; allow pop-ups for this page.");
  assert.equal(toasts[0].bad, true);
});

test("the sheet page shows the character list for ?pick=1 and when no character is named", () => {
  const main = between(sheetSource, "async function main()", "\nmain()");
  assert.match(main, /params\.get\("pick"\) === "1" \|\| !projectId\) return \(await import\("\.\/sheet-list\.js/);
});
