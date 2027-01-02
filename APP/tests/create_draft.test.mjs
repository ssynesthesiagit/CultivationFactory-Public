// The new character page's own rules about a draft (static/create/draft.js). Run: node --test APP/tests/create_draft.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import {agreed, taking, withKept} from "../static/create/draft.js";

// A wrong place wastes a level: an art of level 1 in the place of level 5 leaves no room for one that opens at 5.
test("an art goes into the lowest free place it fits, extras last, and a second tap lets it go", () => {
  const slots = [{slot: "extra", needs: 5, level: 1, optional: true}, {slot: "one", needs: 1, level: 1}, {slot: "sword", needs: 1, level: 1, group: "Sword"}, {slot: "five", needs: 1, level: 5}];
  assert.deepEqual(taking(slots, {}, {id: "a", group: "Sword"}), {sword: ["a"]});
  assert.deepEqual(taking(slots, {}, {id: "b", group: "Fire"}), {one: ["b"]});
  assert.deepEqual(taking(slots, {}, {id: "c", cl: 5}), {five: ["c"]});
  assert.deepEqual(taking(slots, {one: ["b"], five: ["c"]}, {id: "d"}), {extra: ["d"]});
  const full = {one: ["b"], five: ["c"], extra: ["d", "e", "f", "g"]};
  assert.deepEqual(taking(slots, full, {id: "h"}), {extra: [...full.extra, "h"]});
  assert.equal(taking(slots, {...full, extra: [...full.extra, "h"]}, {id: "i"}, new Map()), null);
  assert.equal(taking(slots, {five: ["c"]}, {id: "d", cl: 5}, new Map()), null);
  assert.deepEqual(taking(slots, {extra: ["d", "e"]}, {id: "d"}), {extra: ["e"]});
  assert.deepEqual(taking([{slot: "path", needs: 1}], {path: ["body"]}, {id: "qi"}), {path: ["qi"]});
  const rise = [{slot: "rise:4", needs: 1}];
  assert.deepEqual(taking(rise, {"rise:4": ["STR:1"]}, {id: "DEX:1"}), {"rise:4": ["STR:1", "DEX:1"]});
  assert.deepEqual(taking(rise, {"rise:4": ["STR:1", "DEX:1"]}, {id: "WIS:2"}), {"rise:4": ["WIS:2"]});
});

// A player with one place left at level 9 could not take an art that opens at 12, though arts on 12 would have fitted 9.
test("where the places an art fits are full, arts already taken move down to make room", () => {
  const slots = [{slot: "nine", needs: 2, level: 9, optional: true}, {slot: "eleven", needs: 1, level: 11, optional: true}, {slot: "twelve", needs: 2, level: 12, optional: true}];
  const known = new Map([{id: "late", cl: 12}, {id: "mid", cl: 10}, {id: "early", cl: 3}].map(one => [one.id, one]));
  assert.deepEqual(taking(slots, {nine: ["a"], eleven: ["late11"], twelve: ["late", "early"]}, {id: "new", cl: 12}, known), {twelve: ["late", "new"], nine: ["a", "early"]});
  assert.deepEqual(taking(slots, {nine: ["a"], eleven: ["early"], twelve: ["late", "mid"]}, {id: "new", cl: 12}, known), {twelve: ["late", "new"], eleven: ["mid"], nine: ["a", "early"]});
  assert.equal(taking(slots, {nine: ["a"], eleven: ["mid"], twelve: ["late", "an Aspect"]}, {id: "new", cl: 12}, known), null);
});

// The answer of the AI can arrive after the player took something by hand.
test("the AI and the dice change nothing the player chose since they were asked, and fill up what was kept", () => {
  const asked = {name: "", title: "", kept: ["skills"], choices: {skills: ["Insight"], weapon: ["bow"]}, story: {looks: "", past: ""}};
  const draft = {...asked, name: "Shen", kept: ["skills", "path", "name", "looks"], choices: {...asked.choices, path: ["body"]}, story: {looks: "Grey silk", past: ""}};
  const made = withKept(asked, draft, {name: "Gun", title: "the Reed", choices: {skills: ["Insight", "Nature"], path: ["qi"], weapon: ["sword"], kit: ["a"]}, story: {looks: "Red", past: "A shrine"}});
  assert.deepEqual(made.choices, {skills: ["Insight", "Nature"], path: ["body"], weapon: ["sword"], kit: ["a"]});
  assert.deepEqual([made.name, made.title, made.story], ["Shen", "the Reed", {looks: "Grey silk", past: "A shrine"}]);
});

// A dropped pick that stayed in the draft would block its place for good, and stay "kept" with nothing in it.
test("what no longer fits leaves the draft, and what the rules chose by themselves comes in unkept", () => {
  const draft = {kept: ["talent:1", "training:1", "name"], choices: {"talent:1": ["old"], "training:1": ["old2", "good"]}, designs: {motif: "salt", forged: [{name: "Lost"}, {name: "Kept"}]}};
  const look = {dropped: [{slot: "talent:1", id: "old"}, {slot: "training:1", id: "old2"}, {slot: "forged", id: "Lost"}], chapters: [{slots: [{slot: "scores", picked: ["STR:15"]}, {slot: "talent:1", picked: []}]}]};
  assert.deepEqual(agreed(draft, look), {kept: ["training:1", "name"], choices: {"training:1": ["good"], scores: ["STR:15"]}, designs: {motif: "salt", forged: [{name: "Kept"}]}});
});
