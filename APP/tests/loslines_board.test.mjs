import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {installDOM} from './objects_dom_stub.mjs';
import {createBoard, CELL} from '../static/tabletop/board.js';
import {sightBlockerLines, blockerCells} from '../static/tabletop/los-lines.js';
import {recordSeen, emptyMemory, ghostCells} from '../static/tabletop/fog_memory.js';

const wall = {zone_id:'wall',owner_id:'jia',source_definition_id:'talisman',affected_cells:[[3,1],[3,2],[3,3]],
  duration_rounds:10,created_round:1,trigger_profile:{kind:'TYPED',name:'Talisman Wall',color:'#7fb3d5',
    visual:{material:'glyphs',wall:true},wall:{blocks_movement:true}}};
const makeMap = () => ({width:8,height:6,background:{url:null,opacity:1,style:'flagstone',seed:1},display:{},
  walls:[],trees:[],objects:[],cells:{blocked:[],sight:[],cover:[],hazard:[],difficult:[]}});
function setup(map=makeMap()) {
  const doc=installDOM('<html><body><div id="v"></div></body></html>');
  const viewport=doc.getElementById('v'), board=createBoard(viewport);
  board.setMap(map); board.fit();
  board.setZones([wall],{round:3,teamOf:()=>({owner:'Jia Fengshan',color:'#d54a48'})});
  return {doc,board,viewport};
}
const cases = [
  ['wall',{walls:[{shape:'line',points:[[2,1],[2,4]]}]}],
  ['wall',{walls:[{shape:'rect',points:[[2,1],[3,4]]}]}],
  ['wall',{walls:[{shape:'circle',points:[[3,3],[4,3]]}]}],
  ['zone',{dynamicCells:[[2,1],[2,2],[2,3]]}],
  ['door',{}, {volumes:[],}, {sources:[{cells:[[2,2]],kind:'BLOCKED',tag:'door',name:'Wooden door',bottom_ft:0,top_ft:10,
    segments:[[[4,5],[6,5]],[[4,4],[4,6]],[[6,4],[6,6]]]}]}],
  ['object',{objects:[{x:2,y:2,hp:10,blocks:true}]}],
  ['blocked',{blockedCells:[[2,1],[2,2],[2,3]]}],
  ['tree',{trees:[{x:2,y:2}]}],
  ['centerline',{trees:[{x:2,y:2}],centerlineCells:[[2,2]]}],
  ['terrain',{}, {volumes:[{x:2,y:2,mode:'cell',bottom_ft:0,top_ft:20}]}],
  ['roof',{}, {roofs:[{x:2,y:2,top_ft:20}]}],
];
for (const [kind,geometry,heights,sources] of cases) test(`${kind}: its squares carry a name that says what blocks sight`,()=>{
  const lines=sightBlockerLines(sources || geometry,[],heights);
  assert.ok(lines.length,kind);
  assert.ok(lines.every(l=>l.kind===kind));
  const entries=[...blockerCells(lines,8,6).values()].flat();
  assert.ok(entries.length && entries.every(entry=>entry.name));
});
test('opened cells and dead/nonblocking objects do not acquire barrier lines',()=>{
  const opened={...wall,trigger_profile:{...wall.trigger_profile,openings:[{cell:[3,2]}]}};
  assert.equal(sightBlockerLines({},[opened]).length,2,'no bridge across opening');
  assert.equal(sightBlockerLines({objects:[{x:2,y:2,hp:0,blocks:true},{x:3,y:2,hp:1,blocks:false}]}).length,0);
});
test('an ability wall is named once, not again as a blocked square',()=>{
  const lines=sightBlockerLines({blockedCells:wall.affected_cells,dynamicCells:wall.affected_cells},[wall]);
  assert.equal(lines.length,1);
  assert.equal(lines[0].kind,'zone');
});
async function hover(s,x,y) {
  const callbacks=[],before=globalThis.setTimeout;
  globalThis.setTimeout=fn=>{callbacks.push(fn);return callbacks.length;};
  try {
    const v=s.board.view,event={clientX:v.x+(x+.5)*CELL*v.zoom,clientY:v.y+(y+.5)*CELL*v.zoom,buttons:0,target:s.viewport};
    await s.doc.dispatch('pointermove',event);await s.viewport.dispatch('pointermove',event);
    callbacks.forEach(fn=>fn());
  } finally {globalThis.setTimeout=before;}
  const card=s.doc.querySelector('.tt-hovercard');
  return card.hidden?'':card.querySelectorAll('.tt-zone-tip-item').map(n=>n.children.map(c=>c.textContent).join(' ')).join('\n');
}
test('wall hover names creator, sight blocking and remaining duration; hidden squares disclose no wall or token',async()=>{
  const s=setup(), seen=new Uint8Array(48);seen[19]=1;
  s.board.setTokens([{id:'hidden-enemy',name:'Secret enemy',x:3,y:1,hp:10,maxHp:10,hidden:true}]);
  s.board.setFog(seen,null,{squareFog:true});
  const text=await hover(s,3,2);
  for(const phrase of ['Talisman Wall','Jia Fengshan','blocks movement and sight','8 rounds left']) assert.ok(text.includes(phrase),phrase);
  const hidden=await hover(s,3,1);
  assert.doesNotMatch(hidden,/Talisman Wall|Jia Fengshan|Secret enemy/);
  const token=s.doc.querySelector('.tt-token');
  assert.ok(!token || token.classList.contains('is-hidden'),'hidden token stays absent');
  const css=readFileSync(new URL('../static/tabletop/tabletop.css',import.meta.url),'utf8');
  assert.match(css,/\.tt-token\.is-hidden\s*\{[^}]*display:\s*none/,'hidden token CSS still hides it');
});
test('null height geometry refreshes the board (fallback) without exposing hidden tokens',()=>{
  const s=setup();
  s.board.setTokens([{id:'hidden-enemy',name:'Secret enemy',x:3,y:1,hp:10,maxHp:10,hidden:true}]);
  const seen=new Uint8Array(48);seen[19]=1;
  const geometry={};
  assert.doesNotThrow(()=>s.board.setFog(seen,null,{squareFog:true,blockerGeometry:geometry,blockerHeights:null}));
  assert.ok(s.board.blockersAt(3,2).length);
  const token=s.doc.querySelector('.tt-token');
  assert.ok(!token || token.classList.contains('is-hidden'));
});
test('the bound segments are used exactly; named memory never reads an unseen replacement',async()=>{
  const s=setup();s.board.setZones([]);
  const row={cells:[[3,1],[3,2],[3,3]],kind:'BLOCKED',name:'Maple stone wall',bottom_ft:0,top_ft:20,
    segments:[[[7,2],[7,8]],[[6,2],[8,2]],[[6,8],[8,8]]]};
  const lines=sightBlockerLines({sources:[row]},[],{});
  assert.deepEqual(lines.map(l=>[l.a,l.b]),row.segments.map(seg=>seg.map(p=>p.map(n=>n/2))));
  const seen=new Uint8Array(48);seen[19]=1;
  s.board.setFog(seen,null,{squareFog:true,blockerGeometry:{sources:[row]}});
  assert.match(await hover(s,3,2),/Maple stone wall.*blocks sight/s);
  const saved=JSON.parse(JSON.stringify(recordSeen(emptyMemory(),seen,i=>({blockers:s.board.blockersAt(i%8,Math.floor(i/8))}))));
  s.board.setFog(new Uint8Array(48),null,{squareFog:true,blockerGeometry:{sources:[{...row,name:'Secret new wall'}]}});
  s.board.setRemembered({cells:saved.cells,ghosts:[19],changed:[],width:8});
  const text=await hover(s,3,2);
  assert.match(text,/Maple stone wall.*current state is unknown/s);
  assert.doesNotMatch(text,/Secret new wall/);
});

test('remembered creature and wall descriptions coexist without reading hidden live state',async()=>{
  const s=setup();
  s.board.setZones([]);
  s.board.setTokens([{id:'stranger',name:'Secret true name',x:3,y:2,hidden:true}]);
  s.board.setFog(new Uint8Array(48),null,{squareFog:true});
  const remember = name => s.board.setRemembered({cells:{19:{
    tokens:[{id:'stranger',name,label:'ST'}],
    blockers:[{name:'Maple stone wall'}],
  }},ghosts:[19],changed:[],width:8});
  const words = node => [node.textContent,...node.children.map(words)].join(' ');
  for (const name of ['Sun Taitian','A masked traveler']) {
    remember(name);
    await hover(s,3,2);
    const text=words(s.doc.querySelector('.tt-hovercard'));
    assert.ok(text.includes(`${name} was here when you last saw this square. They may have moved.`));
    assert.match(text,/Maple stone wall.*current state is unknown/s);
    assert.doesNotMatch(text,/Secret true name/);
    if (name !== 'Sun Taitian') assert.doesNotMatch(text,/Sun Taitian/);
  }
});

test('every board.* call in tabletop.js exists, and hovering a sight blocker square raises no error',async()=>{
  const s=setup(), seen=new Uint8Array(48);seen[19]=1;
  const source=readFileSync(new URL('../static/tabletop/tabletop.js',import.meta.url),'utf8');
  const used=new Set([...source.matchAll(/\bboard\.([A-Za-z_]\w*)/g)].map(m=>m[1]).filter(n=>n!=='js'));
  assert.ok(used.has('blockersAt'));
  const missing=[...used].filter(name=>!(name in s.board));
  assert.deepEqual(missing,[],'board.* calls with no board export');
  assert.equal(typeof s.board.blockersAt,'function');
  const geometry={sources:[{cells:[[3,1],[3,2],[3,3]],kind:'BLOCKED',name:'Talisman Wall',
    bottom_ft:0,top_ft:null,segments:[[[7,2],[7,8]],[[6,2],[8,2]],[[6,8],[8,8]]]}]};
  assert.doesNotThrow(()=>s.board.setFog(seen,null,{squareFog:true,blockerGeometry:geometry,blockerHeights:null}));
  assert.ok(s.board.blockersAt(3,2).length,'the wall square is a known blocker');
  assert.deepEqual(s.board.blockersAt(0,0),[]);
  await assert.doesNotReject(hover(s,3,2));
  await assert.doesNotReject(hover(s,0,0));
});
