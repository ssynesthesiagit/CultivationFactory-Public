// Lead only, outside the sandbox. Supply a disposable MANUAL fight URL whose
// current creature is adjacent to an unlocked, unstuck simple door.
import test from 'node:test';
import assert from 'node:assert/strict';
import {launch} from '../../tests/playwright.mjs';

test('clicking a door offers its interaction and commits the visible state',
  {skip: process.env.DOORACT_BROWSER !== '1'}, async () => {
    assert.ok(process.env.DOORACT_TABLE_URL, 'Set DOORACT_TABLE_URL to a disposable manual fight.');
    const browser = await launch();
    try {
      const page = await browser.newPage();
      await page.goto(process.env.DOORACT_TABLE_URL);
      await page.waitForFunction(() => window.tabletop?.app.state);
      if (await page.locator('#ttViewerGateChoose').isVisible()) {
        await page.locator('#ttViewerGateChoose').click();
        await page.locator('#ttViewerGM').click();
      }
      await page.waitForFunction(() => window.tabletop?.app.menu?.manual);
      const picked = await page.evaluate(() => {
        const {app} = window.tabletop;
        const group = app.menu.actions.find(g => g.source_definition_id.startsWith('system:door.'));
        const id = group?.options[0]?.target_ids[0];
        const object = app.state.objects.find(o => o.id === id);
        return object && {object, label: `${object.open ? 'Close' : 'Open'} ${object.name} (${group.economy === 'NONE' ? 'free interaction' : 'Utilize action'})`};
      });
      assert.ok(picked, 'The prepared fight must offer a legal door interaction.');
      const object = picked.object;
      await page.getByLabel(`${object.name}, ${object.hp} of ${object.max_hp} hit points`, {exact: true}).click();
      const button = page.locator('#ttHint').getByRole('button', {name: picked.label, exact: true});
      assert.equal(await button.count(), 1);
      await button.click();
      await page.waitForFunction(({id, open}) => window.tabletop.app.state.objects.find(o => o.id === id)?.open !== open,
        {id: object.id, open: object.open});
    } finally {
      await browser.close();
    }
  });
