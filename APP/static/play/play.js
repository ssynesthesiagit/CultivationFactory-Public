import {api} from '../tabletop/api.js?v=menuspeed6f3';
import {createBoard, CELL} from '../tabletop/board.js';
import {createViewerStore, mintViewId, isValidViewId} from '../tabletop/viewer-identity.js';
import {createFogMemoryStore, indexedMemoryBackend} from '../tabletop/fog_memory_store.js';
import {armTips} from '../tabletop/dom.js?v=onesheet4';
import {createPlay} from './play-client.js?v=onesheet4';
import {installTouch} from './play-touch.js?v=onesheet4';

armTips();
const params = new URLSearchParams(location.search);
const storage = name => { try {return window[name];} catch {return null;} };
let viewId=params.get('view');
if (!isValidViewId(viewId)) {
  try {viewId=storage('sessionStorage')?.getItem('play-view-id');} catch { /* Private browsing. */ }
  if (!isValidViewId(viewId)) viewId=mintViewId();
}
try {storage('sessionStorage')?.setItem('play-view-id',viewId);} catch { /* In-memory identity remains valid. */ }
params.set('view',viewId);
history.replaceState(null,'',`/play?${params}`);
let client;
const map=document.getElementById('map');
// The panels under the map change its height: what is in the middle of the view stays there.
let middle={x:0,y:0};
new ResizeObserver(()=>board.centerOn(middle.x,middle.y)).observe(map);
const board=createBoard(map,{onView:v=>{middle={x:(map.clientWidth/2-v.x)/(CELL*v.zoom)-.5,y:(map.clientHeight/2-v.y)/(CELL*v.zoom)-.5};},
  onCellClick:cell=>client?.tap(cell),onTokenClick:id=>{
  const actor=client?.state?.presentation?.actors.find(a=>a.entity_id===id);
  const object=client?.state?.objects?.find(o=>o.id===id);
  client?.tap(actor?.position || object,id);
},onFloorReady:()=>client?.render()});
const memoryStore=createFogMemoryStore({storage:storage('localStorage'),backend:indexedMemoryBackend(globalThis.indexedDB),
  onReady:()=>client?.render(),onError:()=>{document.getElementById('status').textContent='Map memory could not be saved. Your current sight still works.';}});
client=createPlay({doc:document,request:api,board,memoryStore,viewerStore:createViewerStore({viewId,storage:storage('sessionStorage')}),
  controlStore:{
    read:key=>{try {return storage('sessionStorage')?.getItem(`play-control:${viewId}:${key}`);} catch {return null;}},
    write:(key,mode)=>{try {storage('sessionStorage')?.setItem(`play-control:${viewId}:${key}`,mode);} catch { /* In-memory choice remains valid. */ }},
  },
  onMatchChange:id=>{params.set('match',id);params.delete('actor');history.replaceState(null,'',`/play?${params}`);}});
installTouch(map,board,(cell,screen)=>client.tap(cell,null,screen));
map.addEventListener('wheel',()=>requestAnimationFrame(()=>map.style.setProperty('--play-zoom',board.view.zoom)),{passive:true});
const id=params.get('match'), actor=new URLSearchParams(location.search).get('actor');
try {
  if (id) {
    await client.load(id);
    if (actor) await client.bind(actor);
    else if (!document.getElementById('mapCover').hidden) await client.lobby();
  } else await client.lobby();
} catch (error) { document.getElementById('status').textContent=error.message; }
// One read in flight. Hidden tabs pause; no background AI loop or model requests.
let timer;
function schedule() {
  clearTimeout(timer);
  timer=setTimeout(async()=>{
    if (!document.hidden) await client.refresh();
    schedule();
  },1800);
}
document.addEventListener('visibilitychange',()=>{if (!document.hidden) {client.refresh();schedule();}});
window.addEventListener('pagehide',()=>clearTimeout(timer));
schedule();
