// Lead-only visual check against the existing scratch match. Default is inert.
// Routes this checkout's assets into the scratch page; no service restart,
// match action, model call, or copied dataset is needed.
'use strict';
async function main() {
  if (process.env.LOSLINES_BROWSER !== '1') {
    console.log('SKIP: lead sets LOSLINES_BROWSER=1 outside the sandbox.'); return;
  }
  const fs=require('node:fs'),path=require('node:path');
  const {launch}=await import('./playwright.mjs');
  const match='match:98e50a2bf48cba25d312463f', view='loslines-review';
  const manifest=JSON.parse(fs.readFileSync('/var/tmp/auto-audit/combatshot2/matches.json','utf8'));
  const human=manifest.matches.find(row=>row.match_id===match)?.human_actor_id;
  if (!human) throw new Error('Scratch manifest lacks the requested match/manual fighter');
  const out=process.env.LOSLINES_SHOTS || '/var/tmp/auto-audit/fix/LOSLINES-shots';
  // LOSLINES2 needs the updated server geometry too. A state exported from the
  // isolated scratch-copy regression lets the lead review without restarting
  // the old scratch server or sending any fight mutation.
  const statePath=process.env.LOSLINES_STATE;
  const fixture=statePath && JSON.parse(fs.readFileSync(statePath,'utf8'));
  if(fixture && !fixture.fog_geometry?.lines?.some(r=>r.name==='Talisman Wall'))
    throw new Error('LOSLINES_STATE lacks the new Talisman Wall line geometry');
  fs.mkdirSync(out,{recursive:true});
  for (const name of ['table.png','wall-hover.png']) if (fs.existsSync(path.join(out,name)))
    throw new Error(`Preserve ${path.join(out,name)} before capturing again`);
  const browser=await launch({headless:true});
  try {
    const context=await browser.newContext({viewport:{width:1920,height:1200},deviceScaleFactor:1,reducedMotion:'reduce'});
    await context.addInitScript(({match,view,human})=>{
      sessionStorage.setItem(`tt-viewer:v1:${JSON.stringify([view,match,'binding'])}`,
        JSON.stringify({version:1,role:'player',actor_ids:[human]}));
      sessionStorage.setItem(`tt-viewer:v1:${JSON.stringify([view,match,'fog'])}`,
        JSON.stringify({actor_ids:[human],mode:'own'}));
    },{match,view,human});
    const page=await context.newPage(), errors=[];
    page.on('pageerror',e=>errors.push(String(e)));
    await page.route('**/*',async route=>{
      const request=route.request(), url=new URL(request.url());
      if (!['GET','HEAD'].includes(request.method())) return route.abort();
      if(fixture && url.pathname===`/api/tabletop/matches/${encodeURIComponent(match)}/state`) {
        const response=await route.fetch(),state=await response.json();
        if(fixture.source_state_version!=null && state.menu?.state_version!==fixture.source_state_version)
          throw new Error('Scratch server advanced after the LOSLINES_STATE export; refresh the isolated export');
        return route.fulfill({json:{...state,fog_geometry:fixture.fog_geometry,fog_perception:fixture.fog_perception}});
      }
      const prefix='/static/tabletop/';
      if (url.pathname.startsWith(prefix)) {
        const name=url.pathname.slice(prefix.length);
        if (!name.includes('..') && /^[\w./-]+\.(js|css|html)$/.test(name)) {
          const file=path.join(__dirname,'../static/tabletop',name);
          if (fs.existsSync(file)) return route.fulfill({path:file});
        }
      }
      if (url.pathname==='/tabletop') return route.fulfill({path:path.join(__dirname,'../static/tabletop/tabletop.html'),contentType:'text/html'});
      return route.continue();
    });
    await page.goto(`http://127.0.0.1:8797/tabletop?match=${encodeURIComponent(match)}&view=${view}`,{waitUntil:'networkidle'});
    await page.waitForFunction(()=>!document.body.classList.contains('is-viewer-pending'));
    await page.locator('#ttFit').click();
    await page.waitForTimeout(400);
    if (await page.locator('#ttFog').inputValue()!=='own') throw new Error('Expected My character view');
    await page.locator('.tt-sight-wall-art').first().waitFor({state:'attached'});
    await page.screenshot({path:path.join(out,'table.png'),fullPage:true});
    const box=await page.locator('.tt-board').boundingBox();
    const cells=await page.locator('.tt-grid').evaluate(n=>({w:n.viewBox.baseVal.width,h:n.viewBox.baseVal.height}));
    await page.mouse.move(box.x+29.5*box.width/cells.w,box.y+15.5*box.height/cells.h);
    await page.waitForTimeout(1200);
    const card=page.locator('.tt-hovercard');
    const text=await card.innerText();
    for (const phrase of ['Talisman Wall','Jia Fengshan','sight']) if (!text.includes(phrase)) throw new Error(`Missing wall hover: ${phrase}`);
    await page.screenshot({path:path.join(out,'wall-hover.png'),fullPage:true});
    if (errors.length) throw new Error(errors.join('\n'));
    console.log(`PASS: ${out}/table.png and wall-hover.png; own view, read-only requests, checkout assets.`);
  } finally {await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
