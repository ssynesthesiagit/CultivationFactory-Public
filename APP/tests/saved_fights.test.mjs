// The list of saved fights (static/tabletop/saved-fights.js): the order the API sends, plain words, and what is checked is deleted.
import assert from "node:assert/strict";
import {test} from "node:test";

class El {
  constructor(tag) { Object.assign(this, {tag, kids: [], on: {}, dataset: {}}); }
  append(...kids) { this.kids.push(...kids); }
  replaceChildren(...kids) { this.kids = kids; }
  setAttribute(name, value) { this[name] = value; }
  addEventListener(kind, heard) { this.on[kind] = heard; }
  get textContent() { return this.kids.map(kid => kid.textContent ?? kid).join(""); }
  set textContent(text) { this.kids = [text]; }
  all(tag) { return this.kids.flatMap(kid => kid instanceof El ? [...kid.tag === tag ? [kid] : [], ...kid.all(tag)] : []); }
}
globalThis.document = {createElement: tag => new El(tag)};
globalThis.location = {hostname: "localhost"};
const {playedAgo, showSavedFights} = await import("../static/tabletop/saved-fights.js");

test("playedAgo gives plain words for minutes, hours, yesterday and older days", () => {
  const at = (day, hour, minute = 0) => new Date(2026, 9, day, hour, minute), now = at(19, 12).getTime(), ago = when => playedAgo(when.toISOString(), now);
  assert.deepEqual([at(19, 11, 55), at(19, 9), at(18, 20), at(15, 20)].map(ago), ["played 5 min ago", "played 3 hours ago", "played yesterday", "played 3 days ago"]);
  assert.equal(playedAgo(null), "");
});

const ROWS = [{match_id: "match:new", display_name: "Newest", status: "ACTIVE"}, {match_id: "match:old/one", display_name: "match:old/one", status: "UNSUPPORTED", unavailable_message: "It is too old."},
  {match_id: "match:done", display_name: "Oldest", status: "COMPLETE"}];

function shown(answer = () => {}) {
  const host = new El("div"), calls = [], opened = [], gone = [], failed = [];
  showSavedFights(host, ROWS, {api: async (url, {method}) => { calls.push(`${method} ${url}`); answer(url); }, open: id => opened.push(id), changed: ids => gone.push(ids), failed: error => failed.push(error.message)});
  const [all, ...boxes] = host.all("input"), [remove, ...fights] = host.all("button");
  const check = (box, on) => { box.checked = on; box.on.change(); };
  return {all, boxes, remove, fights, calls, opened, gone, failed, check};
}

test("every fight keeps the order of the API, its name and its state, and opens with one press", () => {
  const {fights, opened} = shown();
  assert.deepEqual(fights.map(fight => fight.textContent), ["Newest", "Saved fightIt is too old.", "Oldestfinished"]);
  fights[1].on.click();
  assert.deepEqual(opened, ["match:old/one"]);
});

test("what is checked is deleted after one question, and Select all checks everything", async () => {
  const {all, boxes, remove, calls, gone, check} = shown(), asked = [];
  globalThis.confirm = text => asked.push(text) > 1;
  assert.deepEqual([remove.disabled, remove.textContent], [true, "Delete"]);
  check(boxes[1], true);
  assert.deepEqual([all.checked, all.indeterminate, remove.disabled, remove.textContent], [false, true, false, "Delete 1"]);
  await remove.on.click();
  assert.deepEqual([asked, calls], [["Delete the saved fight “Saved fight”?"], []], "the answer was no");
  check(all, true);
  assert.deepEqual([boxes.every(box => box.checked), remove.textContent], [true, "Delete 3"]);
  await remove.on.click();
  assert.equal(asked[1], "Delete 3 saved fights?");
  assert.deepEqual(calls, ["match%3Anew", "match%3Aold%2Fone", "match%3Adone"].map(id => `DELETE /api/tabletop/matches/${id}`));
  assert.deepEqual(gone, [ROWS.map(row => row.match_id)]);
});

test("a fight that cannot be deleted right now says why, and the list hears what is gone", async () => {
  const {all, remove, gone, failed, check} = shown(url => { if (url.includes("old")) throw new Error("It is still being played."); });
  globalThis.confirm = () => true;
  check(all, true);
  await remove.on.click();
  assert.deepEqual([gone, failed], [[["match:new"]], ["It is still being played."]]);
});

test("a phone opens fights and is offered no deletion, which its relay does not pass on", () => {
  location.hostname = "192.168.1.5";
  const host = new El("div");
  showSavedFights(host, ROWS, {});
  location.hostname = "localhost";
  assert.deepEqual([host.all("input").length, host.all("button").length], [0, ROWS.length]);
});
