// Lead-only visual check. Run MULTIPATH_BROWSER=1 node --test tests/sol197.browser.test.mjs
// Screenshots go to SOL197_SCREENSHOTS (a temp folder, deleted afterwards, when it is unset).
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import {tmpdir} from "node:os";
import {fileURLToPath} from "node:url";
import {launch} from "./playwright.mjs";

test("two-Path summary fits the Character Sheets list and the popout header",
  {skip: process.env.MULTIPATH_BROWSER !== "1"}, async t => {
  const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../static");
  const read = file => fs.readFileSync(path.join(root, file), "utf8");
  const out = process.env.SOL197_SCREENSHOTS || fs.mkdtempSync(path.join(tmpdir(), "sol197-"));
  if (!process.env.SOL197_SCREENSHOTS) t.after(() => fs.rmSync(out, {recursive: true, force: true}));
  fs.mkdirSync(out, {recursive: true});
  const summary = "Spirit Awakening (Soulstring Dancer) + Body Refining (Göruden)";
  const row = {project_id: "sol197", name: "Two Paths", path: "Spirit Awakening", current_cl: 10,
    path_summary: summary, workflow: {}, lifecycle: {persistence_state: "completed"}};
  // Synthetic stand-in, not the scratch GM-sheet fixture: that fixture is
  // deliberately outside the public export (its path carries no
  // catalog-derived clearance), and nothing here asserts on its contents.
  // renderOwnerSheet takes the two-Path summary from the payload and reads
  // every snapshot field optionally (sheet_view_model.js falls back to {}),
  // so this renders the same header with numbers invented for this check.
  const snapshot = {
    identity: {display_name: "Two Paths", cultivation_level: 10, realm: "Mortal",
      species: "Human", key_ability: "INT", proficiency_bonus: 2},
    ability_scores_and_statistics: {
      abilities: [
        {ability: "STR", score: 12, modifier: 1}, {ability: "DEX", score: 14, modifier: 2},
        {ability: "CON", score: 13, modifier: 1}, {ability: "INT", score: 15, modifier: 2},
        {ability: "WIS", score: 10, modifier: 0}, {ability: "CHA", score: 11, modifier: 0}],
      armor_class: {value: 12}, hit_points: {maximum: 10, build_state_current: 10},
      initiative: {bonus: 2}, speed: {walking_ft: 30}, skills: [],
      technique_attack_bonus: 4, technique_save_dc: 12},
    path_and_subpath: {paths: [{display_name: "Spirit Awakening", effective_cl: 10}], subpaths: []},
    spheres_and_talents: {sphere_record_ids: [], learned_talent_record_ids: [],
      cultivation_insight_record_ids: [], automatic_sphere_component_record_ids: []},
    selected_record_sections: {}, owner_facing_action_feature_index: [],
    advancement_history: {levels: [{cl: 10, realm: "Mortal", pb: 4}]},
  };
  const browser = await launch({headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 1126, height: 900}});
    // Isolated static rendering: no live service or character writes, no API calls.
    await page.route("**/*", route => route.abort());
    await page.setContent(read("index.html").replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, "").replace(/<link\b[^>]*>/gi, ""));
    await page.addStyleTag({content: read("themes.css") + read("styles.css")});
    await page.evaluate(() => {
      window.fetch = async () => { throw Error("SOL197 visual fixture: network disabled"); };
      window.setInterval = () => 0;
      window.setTimeout = () => 0;
    });
    for (const file of ["sphere_talent_logic.js", "sheet_view_model.js", "complete_request_save.js", "app.js"])
      await page.addScriptTag({content: read(file)});
    await page.evaluate(({row, summary, snapshot}) => {
      gmRenderCharacterLibraryRows([row, {...row, project_id: "single", name: "One Path", path_summary: null}]);
      renderOwnerSheet({project_id: row.project_id, name: row.name, identity: {name: row.name, current_cl: 10},
        path_summary: summary, owner_character_sheet: snapshot, sections: {}, readiness: {}, gm_export: {available: false}});
      // Make the actual Character Sheets panel visible without invoking app/API navigation.
      const list = document.getElementById("characterCardList");
      for (let p = list; p; p = p.parentElement) { p.hidden = false; p.style.display = "block"; }
      document.querySelectorAll("body > *").forEach(el => {
        if (!el.contains(list) && el.tagName !== "STYLE") el.style.display = "none";
      });
      list.style.width = "170px";
    }, {row, summary, snapshot});
    const detail = page.locator('.character-library-card[data-character-project-id="sol197"] .character-card-detail');
    assert.ok((await detail.innerText()).includes(summary));
    assert.ok(await detail.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    assert.ok(await detail.evaluate(el => el.getBoundingClientRect().height > parseFloat(getComputedStyle(el).lineHeight) * 1.5));
    await page.screenshot({path: path.join(out, "character-sheets-list.png"), fullPage: true});
    const header = page.locator(".gm-path-summary");
    assert.equal(await header.innerText(), summary);
    assert.ok(await header.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    await page.locator("#ownerCharacterSheet").screenshot({path: path.join(out, "multipath-sheet-header.png")});
    // Also exercise the pop-out's actual header function and CSS, without its live channels.
    await page.setContent(read("tabletop/sheet.html").replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, "").replace(/<link\b[^>]*>/gi, ""));
    await page.addStyleTag({content: read("themes.css") + read("tabletop/sheet.css")});
    const sheetSource = read("tabletop/sheet.js");
    const headerSource = sheetSource.slice(sheetSource.indexOf("function renderHeader()"), sheetSource.indexOf("// 2024 Carrying Capacity"));
    await page.addScriptTag({content: `const state = {sheet: {}, summary: ${JSON.stringify({name: "Two Paths", cultivation_level: 10, path_summary: summary})}};
      const $ = id => document.getElementById(id); const initials = () => 'TP'; const showToken = () => {};
      ${headerSource}\nrenderHeader();`});
    assert.equal(await page.locator("#char-sub").innerText(), `CL 10 · ${summary}`);
    assert.ok(await page.locator("#char-sub").evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    await page.screenshot({path: path.join(out, "multipath-popout-header.png"), fullPage: true});
    console.log(`PASS: 1126px Character Sheets list, 170px cards and multi-Path header; screenshots ${out}`);
  } finally {
    await browser.close();
  }
});
