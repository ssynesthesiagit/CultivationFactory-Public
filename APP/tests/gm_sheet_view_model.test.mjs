// Focused tests for the GM-style Character Sheet view model.
// Run: node --test APP/tests/gm_sheet_view_model.test.mjs
//
// Synthetic GM-sheet fixture with catalog-derived records.
import test from "node:test";
import assert from "node:assert/strict";
import {createRequire} from "node:module";
import path from "node:path";
import {fileURLToPath} from "node:url";

const require = createRequire(import.meta.url);
const here = path.dirname(fileURLToPath(import.meta.url));
const vm = require(path.join(here, "..", "static", "sheet_view_model.js"));
// Inline synthetic snapshot (PUBFIX2): only the fields buildSheetViewModel
// reads for the assertions below. No owner scratch fixture bytes.
const scratch = {
  identity: {
    display_name: "Wayfinder",
    title: null,
    concept: "A curious apprentice who studies old maps.",
    cultivation_level: 1,
    realm: "Mortal",
    path: "Qi Cultivation",
    species: "Human",
    key_ability: "INT",
    proficiency_bonus: 2,
  },
  ability_scores_and_statistics: {
    abilities: [
      {ability: "STR", score: 15, modifier: 2},
      {ability: "DEX", score: 14, modifier: 2},
      {ability: "CON", score: 13, modifier: 1},
      {ability: "INT", score: 12, modifier: 1},
      {ability: "WIS", score: 10, modifier: 0},
      {ability: "CHA", score: 10, modifier: 0},
    ],
    armor_class: {value: 12, base_value: 12},
    hit_points: {maximum: 9, build_state_current: 9},
    initiative: {bonus: 2, ability: "DEX"},
    speed: {walking_ft: 30},
    primary_resource: {name: "Qi", maximum: 2, build_state_current: 2},
    technique_attack_bonus: 3,
    technique_save_dc: 11,
    skills: [],
  },
  aspects_and_talents: {
    aspect_record_ids: ["aspect.synthetic-a", "aspect.synthetic-b"],
    learned_talent_record_ids: ["talent.synthetic-a", "talent.synthetic-b"],
    cultivation_insight_record_ids: [],
    automatic_aspect_component_record_ids: [
      "component.synthetic-1", "component.synthetic-2", "component.synthetic-3",
      "component.synthetic-4", "component.synthetic-5", "component.synthetic-6",
    ],
  },
  selected_record_sections: {
    talents: [
      {record_id: "talent.synthetic-a", display_name: "Synthetic Talent A", section: "talents", subsection: "Talent", one_line_description: "A synthetic talent.", full_description: "A synthetic talent."},
      {record_id: "talent.synthetic-b", display_name: "Synthetic Talent B", section: "talents", subsection: "Talent", one_line_description: "Another synthetic talent.", full_description: "Another synthetic talent."},
    ],
    background_talent: [
      {record_id: "background-talent.synthetic", display_name: "Synthetic Background Talent", section: "background_talent", subsection: "Background Talent", one_line_description: "A synthetic background talent.", full_description: "A synthetic background talent."},
    ],
    path_features: [
      {record_id: "path-feature.synthetic", display_name: "Synthetic Path Feature", section: "path_features", subsection: "Path Feature", one_line_description: "A synthetic path feature.", full_description: "A synthetic path feature."},
    ],
    aspects: [
      {record_id: "aspect.synthetic-a", display_name: "Beastmastery", section: "aspects", subsection: "Aspect", one_line_description: "Beastmastery", full_description: "Beastmastery"},
      {record_id: "aspect.synthetic-b", display_name: "Scoundrel", section: "aspects", subsection: "Aspect", one_line_description: "Scoundrel", full_description: "Scoundrel"},
    ],
    aspect_automatic_components: [
      {record_id: "component.synthetic-1", display_name: "Synthetic Component", section: "aspect_automatic_components", subsection: "Automatic Components", timing_or_category: "Automatic Aspect Component", one_line_description: "A synthetic component.", full_description: "A synthetic component."},
    ],
  },
  method: {display_name: "Outer Court Twin-Current Primer", record_id: "method.synthetic"},
  foundation: {display_name: "Empty Bowl Soul Anchor", record_id: "foundation.synthetic"},
};
const libraryRows = require(path.join(here, "fixtures", "gm_sheet", "scratch_library_rows.fixture.json"));
const notesGearShapes = require(path.join(here, "fixtures", "gm_sheet", "notes_gear_shapes.fixture.json"));

const SCRATCH_PROJECT_ID = "00000000-0000-4000-8000-000000000002";

function sheetPayloadFromFixture() {
  // Mirror GET /api/characters/{id}/sheet fields the renderer consumes.
  return {
    schema_version: "TianxiaFoundry.OwnerCharacterSheetServiceResponse.v2",
    project_id: SCRATCH_PROJECT_ID,
    name: scratch.identity.display_name,
    build_status: "CHARACTER_SHEET_READY",
    plain_summary: "Character Sheet Ready. GM tactical authoring is the next step; GM export remains unavailable.",
    identity: {
      name: scratch.identity.display_name,
      title: scratch.identity.title,
      concept: scratch.identity.concept,
      current_cl: scratch.identity.cultivation_level,
      current_realm: scratch.identity.realm,
      path: scratch.identity.path,
      species: scratch.identity.species,
      key_ability: scratch.identity.key_ability,
    },
    workflow: {active_run: null, latest_run: null},
    sections: {},
    owner_character_sheet: scratch,
  };
}

test("final-name precedence falls back to the resolved workflow name", () => {
  const resolved = vm.resolveOwnerFinalName({
    characterListName: "",
    resolvedWorkflowName: "Wayfinder",
    libraryName: "AI-proposed character",
  });
  assert.equal(resolved, "Wayfinder");
});

test("every-placeholder inputs resolve to empty instead of an invented name", () => {
  const resolved = vm.resolveOwnerFinalName({
    characterListName: undefined,
    resolvedWorkflowName: null,
    libraryName: "AI-proposed character",
  });
  assert.equal(resolved, "");
});

test("at-a-glance tiles carry the compiled play values and nothing invented", () => {
  const model = vm.buildSheetViewModel(sheetPayloadFromFixture());
  const byId = Object.fromEntries(model.tiles.map(tile => [tile.id, tile.value]));
  assert.deepEqual(byId, {
    ac: "12",
    hp: "9/9",
    initiative: "+2",
    speed: "30 ft",
    pb: "+2",
    resource: "2/2",
    technique_attack: "+3",
    save_dc: "11",
  });
  assert.deepEqual(model.abilityChips, [
    {ability: "STR", score: 15, modifier: "+2"},
    {ability: "DEX", score: 14, modifier: "+2"},
    {ability: "CON", score: 13, modifier: "+1"},
    {ability: "INT", score: 12, modifier: "+1"},
    {ability: "WIS", score: 10, modifier: "+0"},
    {ability: "CHA", score: 10, modifier: "+0"},
  ]);
});

test("Factory Armor Class uses the combat compiler display value and explains its equipment bonuses", () => {
  const payload = sheetPayloadFromFixture();
  payload.display_owner_character_sheet = structuredClone(payload.owner_character_sheet);
  payload.display_owner_character_sheet.ability_scores_and_statistics.combat_armor_class = {
    value: 15,
    tooltip: "Combat Armor Class includes the armor your character wears, its refinement, and any qualifying paired-weapon bonus.",
  };
  const model = vm.buildSheetViewModel(payload);
  const ac = model.tiles.find(tile => tile.id === "ac");
  assert.equal(ac.value, "15");
  assert.match(ac.tooltip, /armor your character wears/);
});

test("Factory Armor Class prefers compiled value in the populated API section", () => {
  const payload = sheetPayloadFromFixture();
  payload.sections = {abilities_statistics: {status: "ready", data: {
    armor_class: {value: 12},
    combat_armor_class: {value: 15, tooltip: "Compiled combat AC includes worn armor and qualifying bonuses."},
  }}};
  const model = vm.buildSheetViewModel(payload);
  const ac = model.tiles.find(tile => tile.id === "ac");
  assert.equal(ac.value, "15");
  assert.match(ac.tooltip, /Compiled combat AC/);
});

test("unavailable compiled AC is explicit instead of falling back to sealed AC", () => {
  const payload = sheetPayloadFromFixture();
  payload.sections = {abilities_statistics: {status: "ready", data: {
    armor_class: {value: 12}, combat_armor_class: {value: null, tooltip: "AC from combat unavailable."},
  }}};
  const model = vm.buildSheetViewModel(payload);
  const ac = model.tiles.find(tile => tile.id === "ac");
  assert.equal(ac.value, "Unavailable");
  assert.equal(ac.tooltip, "AC from combat unavailable.");
});
