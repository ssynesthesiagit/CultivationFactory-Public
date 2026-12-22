import test from 'node:test';
import assert from 'node:assert/strict';
import {wallPieces, openingRotation, openingOffset, rotateObject} from '../static/tabletop/wall-openings.js';
import {rasterizeWalls, mapCenterlines} from '../static/tabletop/vision.js';
import {objectArt} from '../static/tabletop/object-art.js';
import {tableObjectTokens} from '../static/tabletop/object-presentation.js';

for (const axis of ['h','v']) test(`one-square ${axis} opening, flush ends and thin-occluder parity`,()=>{
  const wall={shape:'line',points:axis==='h'?[[1,4],[7,4]]:[[4,1],[4,7]],blocks:'sight_and_movement',occluder:'centerline'};
  const o={kind:'door',x:4,y:4,mount_axis:axis,mount_line:400};
  assert.equal(openingRotation(o),axis==='h'?0:90);
  assert.deepEqual(wallPieces(wall,[o]).map(w=>w.points),axis==='h'?[[[1,4],[4,4]],[[5,4],[7,4]]]:[[[4,1],[4,4]],[[4,5],[4,7]]]);
  assert.ok(wallPieces(wall,[o]).every(w=>w.door_join));
  assert.ok(!rasterizeWalls([wall],8,8,[o]).blocked.some(([x,y])=>x===4&&y===4));
  const thin=mapCenterlines({width_squares:8,height_squares:8,walls:[wall],objects:[o]});
  assert.ok(!thin.some(([x,y])=>x===4&&y===4));
  assert.deepEqual(openingOffset(o),axis==='h'?{offsetY:-.5}:{offsetX:-.5});
  rotateObject(o); rotateObject(o,-90); assert.equal(o.rotation,axis==='h'?0:90);
  for(let i=0;i<4;i++) rotateObject(o);
  assert.equal(o.rotation,axis==='h'?0:90);
  const token=tableObjectTokens([o],new Set(),[],null,8)[0];
  assert.equal(token.rotation,o.rotation);
  o.rotation=0;
  assert.equal(tableObjectTokens([o],new Set(),[],null,8)[0].rotation,0,'manual orientation overrides auto-orientation');
});
test('legacy walls and unrelated placements are unchanged',()=>{
  const wall={shape:'line',points:[[0,3],[3,3],[3,6]]};
  assert.deepEqual(wallPieces(wall,[{kind:'door',x:2,y:3}]),[wall]);
  assert.deepEqual(rasterizeWalls([wall],8,8),rasterizeWalls([wall],8,8,[{kind:'door',x:2,y:3}]));
});
test('all drawn objects honor rotation and openings show a swung leaf',()=>{
  // The bell is the one exception: it is drawn from a little to the south (SOL196) so it always hangs upright.
  for(const kind of ['cart','chest','barrel','statue','door','gate','window'])
    assert.match(objectArt(kind,{rotation:90}),/rotate\(90 32 32\)/);
  assert.doesNotMatch(objectArt('bell',{rotation:90}),/rotate\(90 32 32\)/);
  for(const kind of ['door','gate','window']) {
    assert.notEqual(objectArt(kind),objectArt(kind,{open:true}));
    assert.match(objectArt(kind,{open:true}),/tt-art-arc/);
  }
});
