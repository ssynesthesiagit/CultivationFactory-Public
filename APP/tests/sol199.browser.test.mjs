// Lead runs outside sandbox: SHEETBARS_BROWSER=1 node --test tests/sol199.browser.test.mjs
// Screenshots go to SOL199_SCREENSHOTS (a temp folder, deleted afterwards, when it is unset).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {tmpdir} from 'node:os';
import source from './sheetbars_source.cjs';
import {launch} from './playwright.mjs';

test('sheet resource rows fit at every width from 1024 to 1920',
  {skip: process.env.SHEETBARS_BROWSER !== '1'}, async t => {
  const read = file => fs.readFileSync(new URL(`../static/${file}`, import.meta.url), 'utf8');
  const out = process.env.SOL199_SCREENSHOTS || fs.mkdtempSync(path.join(tmpdir(), 'sol199-'));
  if (!process.env.SOL199_SCREENSHOTS) t.after(() => fs.rmSync(out, {recursive: true, force: true}));
  fs.mkdirSync(out, {recursive: true});
  const browser = await launch({headless: true});
  try {
    const page = await browser.newPage();
    await page.route('**/*', route => route.abort());
    await page.setContent(read('tabletop/sheet.html').replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '').replace(/<link\b[^>]*>/gi, ''));
    await page.addStyleTag({content: read('themes.css') + read('tabletop/sheet.css')});
    await page.addScriptTag({content: source});
    // Include the upper endpoint, review widths, and both sides of the layout breakpoint.
    const widths = new Set([1920, 1220, 1280, 1238, 1239, 1240, 1241]);
    for (let width = 1024; width <= 1920; width += 20) widths.add(width);
    for (const width of [...widths].sort((a, b) => a - b)) {
      await page.setViewportSize({width, height: 900});
      for (const [name, pools, hp, temp] of [
        ['owner-values', [['Resonance', 34], ['Stamina', 16]], 99, 0],
        ['qi-three-digit', [['Qi', 999]], 999, 999],
        ['long-names', [['An exceptionally long cultivation resource name', 999], ['Stamina', 9]], 9, 9],
      ]) {
        await page.evaluate(({pools, hp, temp}) => {
          state.summary = {abilities: ['STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA'].map(ability => ({ability, score: 10, modifier: 0})),
            proficiency_bonus: 4, speed_ft: 30, initiative: 2, armor_class: 16,
            hit_points: {maximum: hp}, resources: pools.map(([name, maximum]) => ({name, maximum}))};
          renderStats();
          renderDefenses();
          document.getElementById('hp-temp').textContent = temp || '—';
        }, {pools, hp, temp});
        const errors = await page.evaluate(() => {
          const errors = [];
          const rect = el => el.getBoundingClientRect();
          const inside = (el, parent) => {
            const a = rect(el), b = rect(parent);
            if (a.left < b.left - 1 || a.right > b.right + 1 || el.scrollWidth > el.clientWidth + 1)
              errors.push(`Overflow: ${el.id || el.className}`);
          };
          for (const row of document.querySelectorAll('#defenses .res-row')) {
            const [name, values] = row.children;
            inside(row, document.getElementById('defenses'));
            if (rect(values).right > rect(row).right + 1) errors.push('Resource value leaves its row');
            const range = document.createRange(); range.selectNodeContents(values);
            if (range.getClientRects().length !== 1) errors.push('Resource maximum wrapped');
          }
          if (document.querySelectorAll('.res-pool').length) errors.push('Top pool panel is still rendered');
          for (const el of document.querySelectorAll('.hp-grid .hp-num')) inside(el, el.parentElement);
          inside(document.querySelector('.hp-grid'), document.getElementById('hp-box'));
          for (const card of document.querySelectorAll('.stats .stat')) inside(card, document.querySelector('.stats'));
          if (document.documentElement.scrollWidth > innerWidth + 1) errors.push('Page horizontally overflows');
          return errors;
        });
        assert.deepEqual(errors, [], `${width}px ${name}: ${errors.join('; ')}`);
        if ([1024, 1220, 1280].includes(width)) {
          await page.locator('.stats').screenshot({path: path.join(out, `${width}-${name}.png`)});
        }
      }
    }
    console.log(`PASS: ${widths.size} widths (1024..1920, 20px steps plus boundaries), three fixtures each; screenshots at 1024/1220/1280: ${out}`);
  } finally {
    await browser.close();
  }
});
