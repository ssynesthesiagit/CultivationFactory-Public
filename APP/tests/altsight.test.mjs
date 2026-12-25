import test from 'node:test';
import assert from 'node:assert/strict';
import {createTableHarness, actor, tableState} from './viewer_identity_harness.mjs';
import {makeRecorder} from './mask_recorder.mjs';
import {fogPointVisible, paintFogMask} from '../static/tabletop/fog_polygon.js';
import {altitudeVisibilityPolygons} from '../static/tabletop/fog-altitude.js';

test('the painted fog shows what a viewer above the scenery sees, square by square',()=>{
  const cells=(rows,row)=>rows.map(([x,y])=>({x,y,bottom_ft:0,...row}));
  const volumes=[
    ...cells([[8,2],[8,3],[8,4]],{top_ft:15,solid:true}),{x:11,y:3,bottom_ft:0,top_ft:15}, // their shadows overlap
    ...cells([[4,6],[5,6]],{top_ft:10,walk_through:true}),
    {x:4,y:4,mode:'centerline',bottom_ft:0,top_ft:25}];
  const geometry={volumes,roofs:cells([[12,8],[13,8]],{top_ft:10}),limits:{eye:[[2,8,0]]}};
  const viewer=(entity_id,x,y,altitude_ft)=>({entity_id,altitude_ft,position:{x,y}});
  for(const viewers of [[viewer('eye',1.5,3.5,8)],[viewer('eye',4.5,6.5,5)],[viewer('eye',1.5,3.5,20)],
    [viewer('eye',1.5,1.5,40),viewer('ally',13.5,8.5,40)]]) {
    const sight=altitudeVisibilityPolygons(viewers,geometry,14,10), picture=makeRecorder();
    paintFogMask(picture.context,14,10,[],{polygons:sight},1);
    for(let y=0;y<10;y++) for(let x=0;x<14;x++) if(x!==4 || y!==4) // a tree's own square is part shadow, part ground
      assert.equal(picture.at(x+.5,y+.5),fogPointVisible(x+.5,y+.5,14,10,[],sight),
        `square ${x},${y} from ${viewers.map(v=>v.altitude_ft)} ft`);
  }
});

test('production fog ascent over a 10 ft wall keeps only its finite ground shadow', () => {
  const viewer=actor('eye',{x:1,y:3,z:0},{altitude_ft:0});
  const state=tableState([viewer],{map:{width_squares:12,height_squares:8,
    walls:[{shape:'rect',points:[[4,0],[5,8]],filled:true,blocks:'sight_and_movement',height_ft:10}],trees:[]}});
  state.fog_geometry={volumes:Array.from({length:8},(_,y)=>
    ({x:4,y,mode:'cell',bottom_ft:0,top_ft:10,solid:true})),roofs:[]};
  const h=createTableHarness({boundIds:['eye'],roster:[viewer],state});
  h.location.search='?match=match';
  const floor=()=>h.fogGeometry(new Uint8Array(96)).polygons
    .filter(p=>p.surface_ft===0 || p.surface_ft==null).map(({covered,...p})=>p);
  const visible=(x,polygons)=>fogPointVisible(x,3.5,12,8,[],polygons);
  assert.equal(visible(8.5,floor()),false,'ground eye cannot see behind the wall');
  viewer.position.z=8;
  viewer.altitude_ft=40;
  const high=floor();
  // Far wall face is d=3.5 cells from the eye. Its shadow ends at
  // x=1.5 + 3.5 * 40/(40-10) = 6 1/6, not the map edge.
  assert.equal(visible(5.5,high),false,'near ground remains hidden');
  assert.equal(visible(6.5,high),true,'far ground clears the wall top');
  assert.equal(visible(8.5,high),true);
});
