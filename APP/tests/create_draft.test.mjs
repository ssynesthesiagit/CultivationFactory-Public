// The new character page's own rules about a draft (static/create/draft.js). Run: node --test APP/tests/create_draft.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import {agreed, taking, withKept} from "../static/create/draft.js";

// A wrong place wastes a level: an art of level 1 in the place of level 5 leaves no room for one that opens at 5.
test("an art goes into the lowest free place it fits, extras last, and a second tap lets it go", () => {
  const slots = [{slot: "extra", needs: 5, level: 1, optional: true}, {slot: "one", needs: 1, level: 1}, {slot: "sword", needs: 1, level: 1, group: "Sword"}, {slot: "five", needs: 1, level: 5}];
  assert.deepEqual(taking(slots, {}, {id: "a", group: "Sword"}), {slot: "sword", picks: ["a"]});
  assert.deepEqual(taking(slots, {}, {id: "b", group: "Fire"}), {slot: "one", picks: ["b"]});
  assert.deepEqual(taking(slots, {}, {id: "c", cl: 5}), {slot: "five", picks: ["c"]});
  assert.deepEqual(taking(slots, {one: ["b"], five: ["c"]}, {id: "d"}), {slot: "extra", picks: ["d"]});
  const full = {one: ["b"], five: ["c"], extra: ["d", "e", "f", "g"]};
  assert.deepEqual(taking(slots, full, {id: "h"}), {slot: "extra", picks: [...full.extra, "h"]});
  assert.equal(taking(slots, {...full, extra: [...full.extra, "h"]}, {id: "i"}), null);
  assert.equal(taking(slots, {five: ["c"]}, {id: "d", cl: 5}), null);
  assert.deepEqual(taking(slots, {extra: ["d", "e"]}, {id: "d"}), {slot: "extra", picks: ["e"]});
  assert.deepEqual(taking([{slot: "path", needs: 1}], {path: ["body"]}, {id: "qi"}), {slot: "path", picks: ["qi"]});
  const rise = [{slot: "rise:4", needs: 1}];
  assert.deepEqual(taking(rise, {"rise:4": ["STR:1"]}, {id: "DEX:1"}).picks, ["STR:1", "DEX:1"]);
  assert.deepEqual(taking(rise, {"rise:4": ["STR:1", "DEX:1"]}, {id: "WIS:2"}).picks, ["WIS:2"]);
});

// The answer of the AI can arrive after the player took something by hand.
test("the AI and the dice change nothing the player chose since they were asked, and fill up what was kept", () => {
  const asked = {name: "", title: "", kept: ["skills"], choices: {skills: ["Insight"], weapon: ["bow"]}, story: {looks: "", past: ""}};
  const draft = {...asked, name: "Shen", kept: ["skills", "path", "name", "looks"], choices: {...asked.choices, path: ["body"]}, story: {looks: "Grey silk", past: ""}};
  const made = withKept(asked, draft, {name: "Gu", title: "the Reed", choices: {skills: ["Insight", "Nature"], path: ["qi"], weapon: ["sword"], kit: ["a"]}, story: {looks: "Red", past: "A shrine"}});
  assert.deepEqual(made.choices, {skills: ["Insight", "Nature"], path: ["body"], weapon: ["sword"], kit: ["a"]});
  assert.deepEqual([made.name, made.title, made.story], ["Shen", "the Reed", {looks: "Grey silk", past: "A shrine"}]);
});

// A dropped pick that stayed in the draft would block its place for good, and stay "kept" with nothing in it.
test("what no longer fits leaves the draft, and what the rules chose by themselves comes in unkept", () => {
  const draft = {kept: ["talent:1", "training:1", "name"], choices: {"talent:1": ["old"], "training:1": ["old2", "good"]}, designs: {motif: "salt", forged: [{name: "Lost"}, {name: "Kept"}]}};
  const look = {dropped: [{slot: "talent:1", id: "old"}, {slot: "training:1", id: "old2"}, {slot: "forged", id: "Lost"}], chapters: [{slots: [{slot: "scores", picked: ["STR:15"]}, {slot: "talent:1", picked: []}]}]};
  assert.deepEqual(agreed(draft, look), {kept: ["training:1", "name"], choices: {"training:1": ["good"], scores: ["STR:15"]}, designs: {motif: "salt", forged: [{name: "Kept"}]}});
});
