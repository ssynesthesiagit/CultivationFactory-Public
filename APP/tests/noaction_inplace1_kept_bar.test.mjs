// A setting that takes no action: an ordinary one returns the next menu with its commit; one that rides an attack stays a
// local draft until the attack is sent.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {OptionDraft} from '../static/tabletop/option-composition.js';

const source = readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');

function activationHarness({modifier = false} = {}) {
  const requests = [], renders = [];
  const setting = {source_definition_id:'setting:point', label:'Touch the Point: Numb Leg',
    economy:'NONE', options:[{candidate_id:'point', target_ids:['me']}]};
  const attack = {source_definition_id:'attack:sword', label:'Sword', economy:'ACTION',
    options:[{candidate_id:'base-hit', target_ids:['foe']}]};
  const menu = {actor_id:'me', decision_id:'d1', state_version:1, manual:true,
    actions:[setting, attack], moves:[], composition:modifier ? {
      point:{key:['point'], mode:'select', source:setting.source_definition_id, attacks:'melee'},
    } : {}};
  const app = {menu, state:{menu, presentation:{round_number:1}}, matchId:'fight', lastSequence:0};
  const context = {app, OptionDraft, refreshSequence:0, crypto:{randomUUID:()=> 'draft-1'},
    document:{body:{classList:{add(){},remove(){}}}}, enc:encodeURIComponent,
    refuseCoveredView:()=>false, synchronizePresets:async()=>{}, hint(){}, cancelTargeting(){},
    broadcastActors(){}, invalidateTargeting(){}, gmNotice(){},
    playEvents:async()=>{}, menuReadFor:()=>({compact:true,fog:true}),
    toast(message){throw Error(message);}, refresh(){throw Error('Unexpected full state/menu refetch');},
    renderActionBar(){renders.push('bar');},
    render(state) { renders.push('all'); app.menu=state.menu; app.state=state; },
    withReactions:callback=>callback([]),
    async api(path, {body}={}) {
      requests.push({path,body});
      if (path.endsWith('/composition/preview')) return {menu:{
        ...menu,decision_id:'projected',state_version:2,actions:[
          {...attack,options:[{candidate_id:'composed-hit',target_ids:['foe']}]},
        ]}};
      if (path.endsWith('/prepare')) return {status:'PREPARED'};
      if (path.endsWith('/act')) return {status:'COMMITTED', events:{events:[]},
        state:{menu:{...menu,decision_id:'d3',state_version:3}}};
      throw Error('Unexpected menu read: '+path);
    },
  };
  for (const [start,end] of [
    ['function chooseLocalOption(', '\nasync function aimComposedAction'],
    ['async function useGroup(', '\nfunction chooseFromList'],
    ['async function aimComposedAction(', '\nasync function act('],
    ['async function act(', '\n// An ability the fight runs nothing for'],
  ]) {
    const offset=source.indexOf(start);
    assert.ok(offset>=0);
    vm.runInNewContext(source.slice(offset,source.indexOf(end,offset)),context);
  }
  context.actOnce=id=>context.act(id);
  return {context,app,requests,renders,setting,attack};
}

test('No-action activation returns its menu with the commit', async () => {
  const {context,requests,renders,setting}=activationHarness();
  assert.equal(await context.useGroup(setting),true);
  assert.deepEqual(requests.map(r=>r.path.split('/').pop()),['act'],
    'No second GET of state, decision, menu or ranking');
  assert.deepEqual(JSON.parse(JSON.stringify(requests[0].body.menu_read)),{compact:true,fog:true,menu:true});
  assert.deepEqual(renders,['all']);
});

test('a No-action hit preference drafts locally and rides the attack composition', async () => {
  const {context,app,requests,renders,setting,attack}=activationHarness({modifier:true});
  assert.equal(await context.useGroup(setting),true);
  assert.deepEqual(requests,[]);
  assert.deepEqual(renders,['bar'],'only the bar shows the draft');
  assert.equal(app.menu.state_version,1);
  assert.equal(await context.useGroup(attack),true);
  assert.deepEqual(requests.map(r=>r.path.split('/').pop()),['preview','prepare','act']);
  assert.deepEqual([...requests[0].body.sources],['setting:point']);
  assert.equal(requests[0].body.source_definition_id,'attack:sword');
  assert.deepEqual(requests[2].body.composition,requests[0].body);
  assert.equal(requests[2].body.candidate_id,'composed-hit');
});
