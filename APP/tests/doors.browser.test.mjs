// Lead-only: run_doors_browser.py serves disposable HTTP data and runs this file.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdir, mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {launch} from './playwright.mjs';

test('editor door placement and table passage in a real browser',
  {skip: process.env.DOORS_BROWSER !== '1'}, async t => {
  const [base, shotsArg] = process.argv.slice(2);
  const shots = shotsArg || await mkdtemp(join(tmpdir(), 'doors-'));
  if (!shotsArg) t.after(() => rm(shots, {recursive: true, force: true}));
  await mkdir(shots, {recursive: true});
  const browser = await launch({headless: true});
  try {
  const page=await browser.newPage({viewport:{width:1440,height:1000},deviceScaleFactor:2});
  const errors=[]; page.on('pageerror',e=>errors.push(String(e)));
  await page.goto(base+'/tabletop/maps');
  await page.waitForFunction(()=>window.mapEditor?.editor?.doc);
  await page.locator('#meName').fill('SOL195 browser'); await page.locator('#meName').dispatchEvent('change');
  await page.locator('[data-tool="line"]').click();
  const point=async(x,y)=>page.evaluate(([x,y])=>{
    const {editor,board}=window.mapEditor, r=board.element.getBoundingClientRect();
    return {x:r.left+x*r.width/editor.doc.width_squares,y:r.top+y*r.height/editor.doc.height_squares};
  },[x,y]);
  const a=await point(3,4), b=await point(9,4);
  await page.mouse.move(a.x,a.y); await page.mouse.down(); await page.mouse.move(b.x,b.y,{steps:12}); await page.mouse.up();
  await page.locator('[data-tool="object"]').click();
  await page.locator('#meObjectKind').selectOption('door');
  const d=await point(6.5,4.3); await page.mouse.click(d.x,d.y);
  await page.waitForFunction(()=>window.mapEditor.editor.doc.objects.some(o=>o.mount_axis==='h'));
  await page.locator('#meObjectRotate').click(); await page.keyboard.press('q');
  assert.equal(await page.evaluate(()=>window.mapEditor.editor.doc.objects[0].rotation),0);
  assert.equal(await page.locator('.tt-wall-door-join').count(),2);
  // Put a player next to the aperture so the real table can exercise passage.
  await page.evaluate(()=>{
    window.mapEditor.editor.doc.starts={team1:[[6,3]],team2:[[10,7]]};
    window.mapEditor.editor.dirty=true;
  });
  await page.locator('#meSave').click();
  await page.waitForFunction(()=>window.mapEditor.editor.doc.map_id&&!window.mapEditor.editor.dirty);
  await page.screenshot({path:shots+'/editor-closed.png',fullPage:true});
  const doc=await page.evaluate(()=>window.mapEditor.editor.doc);
  const token=(await (await page.request.get(base+'/api/session')).json()).token;
  const createMatch=()=>page.request.post(base+'/api/combat/factory-matches',{headers:{'X-Foundry-Token':token},data:{
    project_ids:['00000171-0000-4000-8000-000000000001'],opponent_actor_ids:['actor:factory.00000171-0000-4000-8000-000000000002'],
    control_modes:{'actor:factory.00000171-0000-4000-8000-000000000001':'MANUAL','actor:factory.00000171-0000-4000-8000-000000000002':'MANUAL'},
    // Like Create Fight in the app, omit the seed to create a NEW fight. Reusing
    // seed + roster addresses the same immutable fight, even after editing a map.
    arena_id:'battlefield:map.'+doc.map_id,display_name:'Door wall browser',
    prefight:{'00000171-0000-4000-8000-000000000001':[],'00000171-0000-4000-8000-000000000002':[]}}});
  const result=await createMatch();
  assert.ok(result.ok(),await result.text());
  const mid=(await result.json()).match_id;
  const owner='actor:factory.00000171-0000-4000-8000-000000000001';
  const ownerTurn=async()=>{
    await page.waitForFunction(()=>window.tabletop?.app.menu?.end_turn);
    if (await page.evaluate(()=>window.tabletop.app.menu.actor_id)!==owner) {
      await page.evaluate(async()=>{
        const {app,act}=window.tabletop; await act(app.menu.end_turn);
      });
    }
    await page.waitForFunction(owner=>window.tabletop.app.menu?.actor_id===owner,owner);
  };
  const passage=async()=>page.evaluate(async()=>{
    const {app}=window.tabletop, field=app.state.presentation.battlefield;
    const {lineOfSight}=await import('/static/tabletop/vision.js?v=rel6-2');
    return {visible:lineOfSight(field.width_squares,app.opaque,6,3,6,5),
      move:app.menu.moves.some(m=>m.destination.x===6&&m.destination.y===4)};
  });
  const joinCrop=async(name)=>{
    const boxes=await page.locator('.tt-wall-door-join').evaluateAll(nodes=>nodes.map(n=>{
      const r=n.getBoundingClientRect(); return {x:r.x,y:r.y,right:r.right,bottom:r.bottom};
    }));
    assert.equal(boxes.length,2);
    const x=Math.max(0,Math.min(...boxes.map(b=>b.x))-60), y=Math.max(0,Math.min(...boxes.map(b=>b.y))-60);
    await page.screenshot({path:shots+'/'+name,clip:{x,y,
      width:Math.min(1440,Math.max(...boxes.map(b=>b.right))+60)-x,
      height:Math.min(1000,Math.max(...boxes.map(b=>b.bottom))+60)-y}});
  };
  await page.goto(base+'/tabletop?match='+mid);
  await page.waitForSelector('.tt-token.is-object');
  assert.equal(await page.locator('.tt-wall-door-join').count(),2);
  await ownerTurn();
  assert.equal((await passage()).move,false);
  await page.screenshot({path:shots+'/table-closed.png',fullPage:true});
  await joinCrop('door-join-closed-2x.png');
  await page.goto(base+'/tabletop/maps?map='+doc.map_id);
  await page.waitForFunction(()=>window.mapEditor?.editor.doc.objects.length===1);
  await page.locator('[data-tool="object"]').click();
  await page.locator('.tt-token.is-object').click();
  await page.locator('#meObjectOpen').check();
  await page.screenshot({path:shots+'/editor-open.png',fullPage:true});
  await page.locator('#meSave').click();
  await page.waitForFunction(()=>!window.mapEditor.editor.dirty);
  const opened=await createMatch(); assert.ok(opened.ok(),await opened.text());
  const openId=(await opened.json()).match_id;
  assert.notEqual(openId,mid);
  await page.goto(base+'/tabletop?match='+openId);
  await page.waitForSelector('.tt-object-art .tt-art-arc');
  await ownerTurn();
  assert.deepEqual(await passage(),{visible:true,move:true});
  await page.screenshot({path:shots+'/table-open.png',fullPage:true});
  await joinCrop('door-join-open-2x.png');
  await page.evaluate(async()=>{
    const {app,act}=window.tabletop;
    await act(app.menu.moves.find(m=>m.destination.x===6&&m.destination.y===4).candidate_id);
  });
  await page.waitForFunction(owner=>window.tabletop.app.state.presentation.actors.some(a=>
    a.entity_id===owner&&a.position.x===6&&a.position.y===4),owner);
  await page.evaluate(async()=>{
    const {app,act}=window.tabletop;
    const move=app.menu.moves.find(m=>m.destination.x===6&&m.destination.y===5);
    if (!move) throw new Error('The square beyond the open door must be walkable');
    await act(move.candidate_id);
  });
  await page.waitForFunction(owner=>window.tabletop.app.state.presentation.actors.some(a=>
    a.entity_id===owner&&a.position.x===6&&a.position.y===5),owner);
  assert.deepEqual(errors,[]);
  console.log('PASS editor placement, independent fights, closed/open movement, open sight, table screenshots and 2x join crops');
  } finally {
    await browser.close();
  }
});
