// node --test APP/tests/fighter_picker.test.mjs  (run by tests/test_fighter_picker.py)
// The fighter picker in Fights > New fight (OPUSUI2, owner 2026-10-04): search, filters, sorting, recency, and a pick
// that creates exactly the fight the old "— choose —" dropdown created.
import test from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import vm from "node:vm";
import {canAddFighter, MAX_FIGHTERS_PER_SIDE} from "../static/tabletop/limits.js";
import {setupControlHtml, splitSetupControl, MODEL_PREFIX} from "../static/tabletop/seats.js";
import {
  applyPick, cardLabel, creatureName, describe, filterCharacters, initialsOf, matchesQuery, pathOptions, recencyIndex, recentlyUsed,
  sortCharacters,
} from "../static/tabletop/fighter-picker.js";

const ROWS = [
  {project_id: "a", display_name: "Lin Qiao", cultivation_level: 5, path: "Qi Cultivation", subpath: "Cinder Heart Cultivator",
    aspects: ["Fire", "Scoundrel"], edited_at: "2026-09-01T10:00:00Z"},
  {project_id: "b", display_name: "Bai Yún", cultivation_level: 9, path: "Body Cultivation", subpath: null,
    aspects: ["Iron Fist"], edited_at: "2026-10-02T08:00:00Z"},
  {project_id: "c", display_name: "Chen Lan", cultivation_level: 3, path: "Qi Cultivation", subpath: "Storm Caller",
    aspects: ["Lightning"], edited_at: null},
  {project_id: "d", display_name: "Ash Wei", cultivation_level: null, path: null, aspects: []},
];
test('every Path is searchable and filterable, with legacy rows unchanged', () => {
  const multi = {...ROWS[0], paths: ['Qi Cultivation', 'Body Refining', 'Soul Cultivation']};
  const rows = [multi, ROWS[1], ROWS[3]];
  assert.deepEqual(pathOptions(rows), ['Body Cultivation', 'Body Refining', 'Qi Cultivation', 'Soul Cultivation']);
  assert.deepEqual(filterCharacters(rows, {path: 'Body Refining'}), [multi]);
  assert.deepEqual(filterCharacters(rows, {path: 'Soul Cultivation'}), [multi]);
  assert.deepEqual(filterCharacters(rows, {path: 'Body Cultivation'}), [ROWS[1]]);
  assert.ok(matchesQuery(multi, 'soul'));
  assert.equal(describe(multi), describe(ROWS[0]));
});
const FIGHTS = [
  {match_id: "m1", created_at: "2026-09-20T12:00:00Z", updated_at: "2026-09-21T12:00:00Z",
    participant_control_modes: {"actor:factory.c": "MANUAL", "actor:factory.a": "LOCAL_AUTO", "actor:other.x": "MANUAL"}},
  {match_id: "m2", created_at: "2026-10-03T09:00:00Z", participant_control_modes: {"actor:factory.c": "LOCAL_AUTO"}},
  {match_id: "m3", participant_control_modes: {"actor:factory.d": "MANUAL"}},  // no dates: ignored
];
const ids = rows => rows.map(row => row.project_id);

test("search matches name, Path, Subpath and Aspect; every word must match; accents and case are ignored", () => {
  assert.deepEqual(ids(filterCharacters(ROWS, {query: "lin"})), ["a"]);
  assert.deepEqual(ids(filterCharacters(ROWS, {query: "body"})), ["b"]);
  assert.deepEqual(ids(filterCharacters(ROWS, {query: "storm"})), ["c"]);
  assert.deepEqual(ids(filterCharacters(ROWS, {query: "iron fist"})), ["b"]);
  assert.deepEqual(ids(filterCharacters(ROWS, {query: "yun"})), ["b"]);  // "Yún"
  assert.deepEqual(ids(filterCharacters(ROWS, {query: "QI fire"})), ["a"]);
  assert.deepEqual(ids(filterCharacters(ROWS, {query: "qi water"})), []);
  assert.deepEqual(ids(filterCharacters(ROWS, {query: "   "})), ["a", "b", "c", "d"]);
  assert.equal(matchesQuery(ROWS[3], "ash"), true);
});

test("Path and CL filters; a character without a CL is left out once a CL bound is set", () => {
  assert.deepEqual(pathOptions(ROWS), ["Body Cultivation", "Qi Cultivation"]);
  assert.deepEqual(ids(filterCharacters(ROWS, {path: "Qi Cultivation"})), ["a", "c"]);
  assert.deepEqual(ids(filterCharacters(ROWS, {clMin: "4"})), ["a", "b"]);
  assert.deepEqual(ids(filterCharacters(ROWS, {clMax: 5})), ["a", "c"]);
  assert.deepEqual(ids(filterCharacters(ROWS, {clMin: 4, clMax: 6, path: "Qi Cultivation", query: "cinder"})), ["a"]);
  assert.deepEqual(ids(filterCharacters(ROWS, {clMin: "", clMax: ""})), ["a", "b", "c", "d"]);
});

test("recency: the latest of the character's own edit and the fights it played; Recent sorts newest first", () => {
  const recency = recencyIndex(ROWS, FIGHTS);
  assert.deepEqual(recency.a, {played: "2026-09-21T12:00:00Z", recent: "2026-09-21T12:00:00Z"});
  assert.deepEqual(recency.b, {played: null, recent: "2026-10-02T08:00:00Z"});
  assert.deepEqual(recency.c, {played: "2026-10-03T09:00:00Z", recent: "2026-10-03T09:00:00Z"});
  assert.deepEqual(recency.d, {played: null, recent: null});
  assert.deepEqual(ids(sortCharacters(ROWS, "recent", recency)), ["c", "b", "a", "d"]);
  assert.deepEqual(ids(sortCharacters(ROWS, "name", recency)), ["d", "b", "c", "a"]);
  assert.deepEqual(ids(sortCharacters(ROWS, "cl", recency)), ["b", "a", "c", "d"]);
  // With no dates at all, Recent falls back to the name order (stable, never random).
  assert.deepEqual(ids(sortCharacters(ROWS, "recent", recencyIndex(ROWS.map(row => ({...row, edited_at: null})), []))),
    ["d", "b", "c", "a"]);
  assert.deepEqual(ids(recentlyUsed(ROWS, recency)), ["c", "a"]);
  assert.deepEqual(ids(recentlyUsed(ROWS, recency, 1)), ["c"]);
  assert.deepEqual(ids(ROWS), ["a", "b", "c", "d"], "sorting does not reorder the caller's list");
});

test("card words read plainly", () => {
  assert.equal(describe(ROWS[0]), "CL 5 · Qi Cultivation · Cinder Heart Cultivator");
  assert.equal(describe(ROWS[3]), "");
  assert.equal(initialsOf("Lin Qiao"), "LQ");
  assert.equal(initialsOf("Ash"), "A");
  assert.equal(initialsOf(""), "?");
  assert.equal(cardLabel(ROWS[0], "Team 2"),
    "Add Lin Qiao, CL 5 · Qi Cultivation · Cinder Heart Cultivator; Aspects: Fire, Scoundrel to Team 2");
  assert.match(cardLabel(ROWS[1], "Team 1", true), /Already in this fight\.$/);
  assert.doesNotMatch(cardLabel(ROWS[0], "Team 1"), /project|actor:|tianxia\./);
});

// ---------------------------------------------------------------- the real builder, old dropdown vs picker
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.handlers = {}; this.value = ""; this.attributes = {}; this.dataset = {}; this.style = {setProperty() {}}; }
  set innerHTML(value) {
    this.markup = value;
    this.children = [];
    if (value.startsWith("<h4>")) {
      const slots = new Element("div"); slots.className = "tt-slots";
      const surprised = new Element("input"); surprised.className = "tt-surprised input";
      this.append(new Element("h4"), slots, new Element("button"), surprised);
    }
  }
  append(...elements) { elements.forEach(element => this.appendChild(element)); }
  appendChild(element) { if (typeof element === "object") { element.parent = this; this.children.push(element); } }
  replaceChildren(...elements) { this.children = []; this.append(...elements); }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener(name, handler) { this.handlers[name] = handler; }
  dispatchEvent(event) { this.handlers[event.type]?.(event); }
  click() { if (!this.disabled) return this.handlers.click?.(); }
  remove() { this.parent.children.splice(this.parent.children.indexOf(this), 1); }
  close() {}
  querySelector(selector) {
    return this.children.find(element => selector.startsWith(".") ? element.className === selector.slice(1) : element.tag === selector);
  }
}

class Option extends Element { constructor(text, value) { super("option"); this.textContent = text; this.value = value; } }
const WOLF = {kind: "animal:Wolf", animal: "Wolf", adult: false, display_name: "Wolf", path: "Animal", paths: ["Animal"], cultivation_level: 1, line: "CR 1/4 · Animal · Medium · 11 HP"};

async function builder() {
  const source = await readFile(new URL("../static/tabletop/tabletop.js", import.meta.url), "utf8");
  const host = new Element("div");
  const sides = [], posts = [], loads = [], made = [], picker = {opened: [], faces: []};
  const context = vm.createContext({
    builderBuilt: false, canAddFighter, MAX_FIGHTERS_PER_SIDE, applyPick, creatureName, FACTORY: "actor:factory.", Event, Option, enc: encodeURIComponent,
    app: {providers: []}, loadProviders: async () => {}, setupControlHtml, splitSetupControl, MODEL_PREFIX,
    // The builder reads the model list's retry state (provider-list.js, SEATLIST1) for its "retrying" note.
    providerList: {state: {unavailable: false}},
    document: {createElement: tag => new Element(tag)}, $: selector => (selector === "#ttBuilder" ? host : new Element("dialog")),
    api: async (path, options) => {
      if (path.endsWith("factory-characters")) return [...ROWS];
      if (path === "/api/combat/creatures") {
        if (!options) return {kinds: [WOLF], bodies: {ancient: "Ancient"}, divinities: {fire: "Fire"}, made: []};
        made.push(JSON.parse(JSON.stringify(options.body)));
        return {project_id: `beast-${made.length}`, display_name: options.body.name, creature: true};
      }
      if (path.endsWith("/maps")) return {maps: [], fight_rules: {}, builtin: [{arena_id: "arena", display_name: "Field"}]};
      posts.push(JSON.parse(JSON.stringify(options.body)));
      return {match_id: "new"};
    },
    setTimeout: () => 0, clearTimeout: () => {},
    escapeHtml: value => value, updatePresetSaveButtons: () => {}, toast: message => { throw new Error(message); },
    loadPrefight: entry => loads.push(entry.who.value), serializePrefight: () => [], loadMatch: async () => true,
    singleTeamBar: side => { sides.push(side); return new Element("div"); },
    presetBar: (_sides, _name, _map, _light, skill) => { picker.skill = skill; return new Element("div"); },
    fighterPicker: {open: options => picker.opened.push(options), fillSlotFace: (button, row) => picker.faces.push([button, row?.project_id])},
  });
  const code = source.slice(source.indexOf("async function buildFightBuilder()"), source.indexOf("// Both team and whole-setup saves"));
  vm.runInContext(code, context);
  await vm.runInContext("buildFightBuilder()", context);
  const create = host.children.at(-1).children.flatMap(element => element.children).find(element => element.textContent === "Create fight");
  return {sides, posts, loads, made, picker, create};
}
const faceOf = entry => entry.slot.children.find(element => element.className === "tt-slot-face");
const removeOf = entry => entry.slot.children.find(element => element.attributes["aria-label"] === "Remove fighter");

test("each of the five computer levels reaches both teams and a neutral fighter as a number", async () => {
  for (let level = 1; level <= 5; level++) {
    const {sides, posts, picker, create} = await builder();
    assert.match(picker.skill.markup, new RegExp('value="' + level + '">' + level + ' · '));
    picker.skill.value = String(level);
    picker.skill.handlers.change();
    assert.equal(sides.length, 3);
    assert.equal(sides[2].slots.length, 0);
    sides[2].addSlot();
    for (const [i, side] of sides.entries()) {
      side.slots[0].who.value = ["a", "b", "c"][i];
      side.slots[0].who.handlers.change({type: "change"});
    }
    await create.click();
    assert.deepEqual(posts.at(-1).neutral_actor_ids, ["actor:factory.c"]);
    assert.deepEqual(posts.at(-1).computer_skill, {"actor:factory.a": level, "actor:factory.b": level, "actor:factory.c": level});
  }
});

test("a pick from the picker creates the same fight as the old dropdown", async () => {
  // Old way: choose in each slot's dropdown (its change event) and set You/AI in the control dropdown.
  const old = await builder();
  old.sides[0].slots[0].who.value = "a"; old.sides[0].slots[0].who.handlers.change({type: "change"});
  old.sides[0].slots[0].control.value = "LOCAL_AUTO";
  old.sides[0].addSlot();
  old.sides[0].slots[1].who.value = "c"; old.sides[0].slots[1].who.handlers.change({type: "change"});
  old.sides[1].slots[0].who.value = "b"; old.sides[1].slots[0].who.handlers.change({type: "change"});
  old.sides[1].surprised.checked = true;
  await old.create.click();
  assert.deepEqual(old.posts.at(-1).surprised, ["actor:factory.b"], "a side taken by surprise names its fighters");
  assert.equal(old.picker.skill.value, "5");
  assert.deepEqual(old.posts.at(-1).computer_skill, {"actor:factory.a": 5, "actor:factory.b": 5, "actor:factory.c": 5}, "the computer plays its best unless one says otherwise");
  assert.deepEqual(old.posts.at(-1).computer_players, {"actor:factory.a": "mixed", "actor:factory.b": "mixed"});

  // New way: click the slot face / "+ Add fighter", then a card in the picker.
  const now = await builder();
  const [left, right] = now.sides;
  assert.equal(left.slots[0].who.hidden, true, "the dropdown stays as the slot's value but is hidden");
  faceOf(left.slots[0]).click();
  let opened = now.picker.opened.at(-1);
  assert.equal(opened.teamName, "Team 1");
  assert.equal(opened.mode, "MANUAL", "Team 1 defaults to You, as before");
  assert.deepEqual([...opened.taken], []);
  assert.equal(opened.onPick({pid: "a", mode: "LOCAL_AUTO"}), true);
  assert.equal(left.slots.length, 1, "the slot clicked is filled, not a new one");
  left.host.parent.querySelector("button").click();  // + Add fighter
  assert.equal(left.slots.length, 2);
  opened = now.picker.opened.at(-1);
  assert.deepEqual([...opened.taken], ["a"]);
  opened.onPick({pid: "c", mode: "MANUAL"});
  right.surprised.checked = true;
  faceOf(right.slots[0]).click();
  opened = now.picker.opened.at(-1);
  assert.equal(opened.mode, "LOCAL_AUTO", "Team 2 defaults to AI, as before");
  assert.deepEqual([...opened.taken].sort(), ["a", "c"], "fighters already on either side are marked");
  opened.onPick({pid: "b", mode: "LOCAL_AUTO"});
  assert.deepEqual(now.picker.faces.at(-1)[1], "b", "the slot face shows the picked character");
  await now.create.click();

  assert.equal(old.posts.length, 1);
  assert.deepEqual([...now.loads], [...old.loads], "each pick loads the fighter's casts before the fight, as the dropdown did");
  assert.deepEqual([...now.loads], ["a", "c", "b"]);
  assert.deepEqual(now.posts, old.posts);
  assert.deepEqual(now.posts[0].project_ids, ["a", "c"]);
  assert.deepEqual(now.posts[0].opponent_actor_ids, ["actor:factory.b"]);
  assert.deepEqual(now.posts[0].control_modes, {"actor:factory.a": "LOCAL_AUTO", "actor:factory.c": "MANUAL", "actor:factory.b": "LOCAL_AUTO"});
});

test("+ Add fighter: closing the picker without a pick takes the new slot away; Keep open adds a slot per pick", async () => {
  const {sides, picker} = await builder();
  const [left] = sides;
  const add = left.host.parent.querySelector("button");
  add.click();
  assert.equal(left.slots.length, 2);
  picker.opened.at(-1).onCancel();
  assert.equal(left.slots.length, 1, "a cancelled add leaves no empty slot behind");
  faceOf(left.slots[0]).click();
  picker.opened.at(-1).onCancel();
  assert.equal(left.slots.length, 1, "the team's own slot is never removed by a cancel");
  add.click();
  const opened = picker.opened.at(-1);
  opened.onPick({pid: "a", mode: "MANUAL"});
  opened.onPick({pid: "b", mode: "LOCAL_AUTO"});  // with "Keep open", each further pick takes a new slot
  assert.deepEqual([...left.slots].map(entry => entry.who.value), ["", "a", "b"]);
  assert.deepEqual([...left.slots].map(entry => entry.control.value), ["MANUAL", "MANUAL", "LOCAL_AUTO"]);
  // Up to the per-side limit: the picker is told when no more fit.
  while (left.slots.length < MAX_FIGHTERS_PER_SIDE - 1) assert.equal(opened.onPick({pid: `x${left.slots.length}`, mode: "MANUAL"}), true);
  assert.equal(opened.onPick({pid: "last", mode: "MANUAL"}), false);
  assert.equal(left.slots.length, MAX_FIGHTERS_PER_SIDE);
  assert.equal(opened.onPick({pid: "one more", mode: "MANUAL"}), false);
  assert.equal(left.slots.length, MAX_FIGHTERS_PER_SIDE);
  // The remove button still takes a fighter off.
  removeOf(left.slots[1]).click();
  assert.equal(left.slots.length, MAX_FIGHTERS_PER_SIDE - 1);
});

test("a creature is made on the server when it is picked, and fights like any other fighter", async () => {
  assert.equal(describe(WOLF), "CR 1/4 · Animal · Medium · 11 HP");
  const {sides, posts, made, picker, create} = await builder();
  const [left, right] = sides;
  applyPick(left.slots[0], {pid: "a", mode: "MANUAL"});
  faceOf(right.slots[0]).click();
  const opened = picker.opened.at(-1);
  assert.deepEqual([...opened.creatures], [WOLF]);
  opened.onPick({pid: await opened.makeCreature(WOLF, {core: "base", cl: 0}), mode: "LOCAL_AUTO"});
  right.host.parent.querySelector("button").click();
  const second = picker.opened.at(-1);
  second.onPick({pid: await second.makeCreature(WOLF, {core: "base", cl: 0}), mode: "LOCAL_AUTO"});
  await second.makeCreature(WOLF, {core: "tennin", cl: 7});
  await second.makeCreature(WOLF, {core: "base", divine: "fire", cl: 0});
  await second.makeCreature(WOLF, {template: "ancient", core: "base", cl: 0});
  assert.deepEqual(made.map(({name, core, cl}) => [name, core, cl]), [["Wolf", "base", 0], ["Wolf 2", "base", 0], [null, "tennin", 7], ["Wolf of Fire", "base", 0], ["Ancient Wolf", "base", 0]],
    "a second one is told apart, a Divine beast is named for its Aspect; one with a Core or a Path of its own gets its name from the server");
  await create.click();
  assert.deepEqual(posts[0].opponent_actor_ids, ["actor:factory.beast-1", "actor:factory.beast-2"]);
  assert.ok(!picker.opened.at(-1).characters.some(row => row.creature), "creatures are not among the characters");
});

test("Mixed, Tactics and Daoheart use local seats and keep explicit choices on a repeat pick", async () => {
  const {sides, posts, picker, create} = await builder();
  sides[2].addSlot();
  for (const [i, mode] of ["LOCAL_DAOHEART", "LOCAL_TACTICS", "LOCAL_AUTO"].entries()) {
    const entry = sides[i].slots[0];
    entry.control.value = mode;
    faceOf(entry).click();
    const opened = picker.opened.at(-1);
    assert.equal(opened.mode, "LOCAL_AUTO");
    opened.onPick({pid: ["a", "b", "c"][i], mode: "LOCAL_AUTO"});
    assert.equal(entry.control.value, mode);
  }
  picker.skill.value = "personal";  // each keeps the effort the server gave it
  await create.click();
  assert.deepEqual(posts[0].computer_players, {"actor:factory.a": "daoheart", "actor:factory.b": "tactics", "actor:factory.c": "mixed"});
  assert.deepEqual(posts[0].control_modes, {"actor:factory.a": "LOCAL_AUTO", "actor:factory.b": "LOCAL_AUTO", "actor:factory.c": "LOCAL_AUTO"});
  assert.deepEqual(posts[0].computer_skill, {});
});
