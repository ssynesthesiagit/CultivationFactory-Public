"""Space disappearance through saved CombatService table transactions/replay.

Anchored Soul's spatial-save Advantage is typed data
(``insight.anchored-soul`` path_passive save_advantage in
typed_mechanics/abilities, read by path_numbers.save_mode and
the general save paths), so its positive table tests below stay: the
multi-save scoping test and the Exile initial+repeat test prove it. Its
optional immediate return was implemented only by the stripped
combat/ext/space_anchored_soul.py add-on (STRIPALL 2026-12-07, now in
reference/addons/); the return table tests were cut with that add-on and stay
accepted debt until a typed-data lane reimplements them in the engine. The
negative tests below also stay: an ordinary save, a willing transport and an
unrelated repeat save still get no Advantage, no prompt and no spent allowance.
"""
from tests.table_act_support import menu_aim
import pytest
from tests.test_hunt32_edge import OWNER, FOE, act, match, reload
from combat.typed_executor import absent, ABSENT, RETURN
from tests.h1_support import ROOT, script

PRISON = 'tianxia.talent.space.core_dimensional_arts#fold_prison'
EXILE = 'tianxia.talent.space.sovereign_dimensional_arts#exile_beyond_the_horizon'
ALLY = 'actor:factory.h32-ally'


def _advance(table, mid):
    assert act(table, mid)['status'] == 'COMMITTED'


@pytest.mark.parametrize('mid,label', [(PRISON, 'Fold Prison'), (EXILE, 'Exile Beyond the Horizon')])
def test_absence_failure_removes_body_and_outside_effects_after_reload(tmp_path, mid, label):
    combat, table, fight = match(tmp_path, [mid], allies=True, positions={OWNER:{"x":3,"y":6},ALLY:{"x":3,"y":7},FOE:{"x":4,"y":6}}, setup_actions=[{
        'name':'Outside damage', 'target':'ANY_CREATURE',
        'effects':[{'type':'damage','applies_to':'target','flat':7,'damage_types':['force']}]}])
    before = reload(combat, tmp_path, fight)
    home = before.state.actors[FOE].position
    hp = before.state.actors[FOE].current_hp
    assert act(table, fight, label, FOE)['status'] == 'COMMITTED'
    engine = reload(combat, tmp_path, fight)
    target = engine.state.actors[FOE]
    assert absent(target)
    absence=next(c for c in target.conditions.values() if c.condition_id==ABSENT)
    returned=next(c for c in target.conditions.values() if c.condition_id==RETURN)
    assert label in absence.data['label'] and ('turn' in absence.data['label'].lower() or 'minute' in absence.data['label'].lower())
    assert label in returned.data['label'] and ('turn' in returned.data['label'].lower() or 'minute' in returned.data['label'].lower())
    assert target.active and target.current_hp == hp
    assert (home.x, home.y) not in engine._occupied_cells_except(OWNER)
    from combat.target_knowledge import knowledge
    from combat import senses
    assert knowledge(engine, engine.state.actors[OWNER], target) is None
    assert knowledge(engine, target, engine.state.actors[OWNER]) is None
    assert not senses.perceives(engine, target, engine.state.actors[OWNER])
    # No native or typed hostile/friendly targeting of the absent body.
    assert not any(FOE in c.target_ids for c in engine.legal_candidates())
    _advance(table, fight)  # ally; can still attack the caster's original enemy side
    engine = reload(combat, tmp_path, fight)
    assert not any(FOE in c.target_ids for c in engine.legal_candidates())
    _advance(table, fight)  # absent foe's actual initiative slot still occurs
    engine = reload(combat, tmp_path, fight)
    assert engine.state.current_actor_id == FOE
    assert not any(c.kind == 'MOVE' or (c.kind in {'ACTION','BONUS_ACTION'} and c.target_ids != (FOE,)) for c in engine.legal_candidates())
    assert not any(e.event_type == 'GM_RIDER' and ('fold_prison' in str(e.source_definition_id) or 'exile_beyond' in str(e.source_definition_id)) for e in engine.events)


@pytest.mark.parametrize('mid,label', [(PRISON, 'Fold Prison')])
def test_success_leaves_the_target_in_place(tmp_path, mid, label):
    combat, table, fight = match(tmp_path, [mid], setup_actions=[{
        'name':'Successful Charisma save', 'target':'ANY_CREATURE',
        'effects':[{'type':'save_bonus','amount':100,'abilities':['CHA'], 'applies_to':'target','expires_on':'UNTIL_REMOVED'}]}])
    assert act(table, fight, 'Successful Charisma save', FOE)['status'] == 'COMMITTED'
    assert act(table, fight, label, FOE)['status'] == 'COMMITTED'
    assert not absent(reload(combat, tmp_path, fight).state.actors[FOE])
    _advance(table, fight)
    engine=reload(combat, tmp_path, fight)
    assert not absent(engine.state.actors[FOE])
    assert any(c.kind == 'ACTION' for c in engine.legal_candidates())


@pytest.mark.parametrize('mid,label,z', [(PRISON, 'Fold Prison', 0), (EXILE, 'Exile Beyond the Horizon', 2)])
def test_concentration_loss_returns_and_occupied_origin_uses_nearest_open(tmp_path, mid, label, z):
    combat, table, fight = match(tmp_path, [mid], allies=True, positions={OWNER:{"x":3,"y":6,"z":z},ALLY:{"x":3,"y":7,"z":z},FOE:{"x":4,"y":6,"z":z}}, setup_actions=[{
        'name':'Break concentration', 'effects':[{'type':'damage','applies_to':'self','flat':50,'damage_types':['force']}]}])
    assert act(table, fight, label, FOE)['status'] == 'COMMITTED'
    engine=reload(combat,tmp_path,fight)
    home=engine.state.actors[FOE].position
    _advance(table,fight)
    state=table.state(fight);menu=state['menu']
    move=next(m for m in menu['moves'] if m['destination'].get('x')==home.x
              and m['destination'].get('y')==home.y and m['destination'].get('z',0)==home.z)
    assert table.act(fight,move['candidate_id'],menu['decision_id'],menu['state_version'],state['last_sequence'], source='system:combat.movement', destination=move['destination'])['status']=='COMMITTED'
    reload(combat,tmp_path,fight)
    _advance(table,fight)
    _advance(table,fight)
    assert act(table,fight,'Break concentration')['status']=='COMMITTED'
    engine=reload(combat,tmp_path,fight)
    target=engine.state.actors[FOE]
    assert not absent(target)
    assert engine.state.actors[OWNER].concentration is None
    assert target.position != home
    assert engine.grid.distance_ft(home,target.position)==5
    assert engine.state.actors[ALLY].position==home




@pytest.mark.parametrize('mid,label',[(PRISON,'Fold Prison'),(EXILE,'Exile Beyond the Horizon')])
def test_ai_harms_enemy_with_ally_and_enemy_in_range(tmp_path,mid,label):
    combat,table,fight=match(tmp_path,[mid],mode='LOCAL_AUTO',allies=True,ally_mode='LOCAL_AUTO', positions={OWNER:{'x':3,'y':6},ALLY:{'x':3,'y':7},FOE:{'x':4,'y':6}})
    from combat.gate4_controller import LocalDeterministicController
    from combat.gate4_policy import PolicyLibrary
    from combat.gate4_context import build_decision_context
    table.state(fight)
    session=combat._load_session(fight)
    action=next(a for a in session.engine.action_catalog.values()
                if a.owner_id==OWNER and a.parameters.get('typed',{}).get('source')==mid)
    policy,_=PolicyLibrary(ROOT).for_actor(OWNER)
    # Left with this technique only, it still chooses among all its recipients.
    context=build_decision_context(session.engine,policy,for_ai=True)
    context=context.model_copy(update={'legal_candidates':tuple(c for c in context.legal_candidates if c.source_definition_id==action.source_definition_id)})
    choice=LocalDeterministicController().choose_primary_action(context)
    selected=next(c for c in context.legal_candidates if c.candidate_id==choice.intent.candidate_id)
    assert selected.target_ids==(FOE,)
    session.submit_intent(choice.intent,primary_decision_record=choice.record,reaction_provider=None)
    engine=reload(combat,tmp_path,fight)
    assert absent(engine.state.actors[FOE])
    assert not absent(engine.state.actors[ALLY])
    assert not absent(engine.state.actors[OWNER])

ANCHOR='insight.anchored-soul'
DISPLACE='tianxia.talent.space.blink_guard_close_gate_spatial_displacement#spatial_displacement'


def _admit_anchor(monkeypatch):
    # Public exports scramble source prose, so insight admission by source
    # verification fails there; admit Anchored Soul synthetically while
    # leaving the shipped typed mechanic and its effects untouched.
    # Admission's source-verification behavior is covered separately in
    # test_insights_are_chosen.
    from factory_authoring import insight_sources
    from tests.h1_support import mechanics
    source = mechanics()[ANCHOR]['source']
    monkeypatch.setattr(insight_sources, 'current_insight_sources', lambda app: {
        ANCHOR: {'source': source, 'insight_selectable': True},
    })


def _answered_action(table,fight,label,target,*,returning=True):
    state=table.state(fight);menu=state['menu']
    group=next(g for g in menu['actions'] if g['label']==label)
    option=next(o for o in group['options'] if target in o.get('target_ids',[]))
    args=(option['candidate_id'],menu['decision_id'],menu['state_version'],state['last_sequence'])
    answers=[];prompts=[]
    result=table.act(fight,*args,answers, **menu_aim(menu, args[0]))
    while result['status']=='REACTION_REQUIRED':
        prompt=result['reaction'];prompts.append(prompt)
        assert len(prompts)<8, result
        anchor='anchored_soul' in str(prompt['context'])
        answer={**prompt['context'],'selection':'USE' if not anchor or returning else 'DECLINE'}
        if answer['selection']=='USE' and prompt.get('choice'):
            answer['option_ids']=[prompt['choice']['options'][0]['id']]
        answers.append(answer)
        result=table.act(fight,*args,answers, **menu_aim(menu, args[0]))
    assert result['status']=='COMMITTED'
    return prompts


def test_anchored_soul_advantage_is_scoped_to_the_spatial_save_in_a_multi_save_action(tmp_path, monkeypatch):
    _admit_anchor(monkeypatch)
    saves=[
        {'type':'save','ability':'cha','on_fail':[{'type':'spatial_absence','applies_to':'target','expires_on':'END_OF_SOURCE_NEXT_TURN'}]},
        {'type':'save','ability':'wis','on_fail':[{'type':'condition','condition':'frightened','applies_to':'target'}]},
    ]
    combat,table,fight=match(tmp_path,[DISPLACE],foe_mids=[ANCHOR],setup_actions=[{
        'name':'Two differently scoped saves','target':'ANY_CREATURE','effects':saves,
        'typed':{'numbers':{'save_dc':1}}}])
    assert act(table,fight,'Two differently scoped saves',FOE)['status']=='COMMITTED'
    engine=reload(combat,tmp_path,fight)
    rolls=[e for e in engine.events if e.event_type=='SAVE_ROLLED' and 'setup' in str(e.source_definition_id)]
    assert [r.payload['mode'] for r in rolls]==['ADVANTAGE','NORMAL']


def test_anchored_soul_does_not_grant_advantage_to_ordinary_save(tmp_path):
    combat,table,fight=match(tmp_path,['tianxia.talent.space.core_dimensional_arts#spatial_severance'],foe_mids=[ANCHOR])
    assert act(table,fight,'Spatial Severance',FOE)['status']=='COMMITTED'
    engine=reload(combat,tmp_path,fight)
    rolls=[e for e in engine.events if e.event_type=='SAVE_ROLLED' and 'spatial_severance' in str(e.source_definition_id)]
    assert rolls and rolls[-1].payload['mode']=='NORMAL'


def test_explicit_willing_transport_does_not_prompt_or_spend_anchored_soul(tmp_path):
    combat,table,fight=match(tmp_path,[DISPLACE],foe_mids=[ANCHOR],setup_actions=[{
        'name':'Willing teleport','target':'ANY_CREATURE','effects':[{'type':'teleport','applies_to':'target',
            'distance_ft':20,'unwilling':False}]}])
    prompts=_answered_action(table,fight,'Willing teleport',FOE)
    engine=reload(combat,tmp_path,fight)
    assert not any('anchored_soul' in str(p.get('context')) for p in prompts)
    assert not any(c.condition_id=='condition:typed.anchored_soul_used' for c in engine.state.actors[FOE].conditions.values())


def test_anchored_soul_exile_initial_and_repeat_advantage_after_reload(tmp_path, monkeypatch):
    _admit_anchor(monkeypatch)
    combat,table,fight=match(tmp_path,[EXILE],foe_mids=[ANCHOR])
    assert act(table,fight,'Exile Beyond the Horizon',FOE)['status']=='COMMITTED'
    engine=reload(combat,tmp_path,fight)
    assert absent(engine.state.actors[FOE])
    rolls=[e for e in engine.events if e.event_type=='SAVE_ROLLED' and 'exile_beyond' in str(e.source_definition_id)]
    assert len(rolls)==1 and rolls[0].payload['mode']=='ADVANTAGE'
    _advance(table,fight)
    reload(combat,tmp_path,fight)
    _advance(table,fight)
    engine=reload(combat,tmp_path,fight)
    rolls=[e for e in engine.events if e.event_type=='SAVE_ROLLED' and 'exile_beyond' in str(e.source_definition_id)]
    assert len(rolls)==2 and rolls[1].payload['mode']=='ADVANTAGE'


def test_anchored_soul_unrelated_repeat_save_remains_normal(tmp_path):
    combat,table,fight=match(tmp_path,[EXILE],foe_mids=[ANCHOR],setup_actions=[{
        'name':'Ordinary repeated fear','target':'ANY_CREATURE',
        'typed':{'numbers':{'save_dc':40}},'effects':[{'type':'save','ability':'wis',
            'on_fail':[{'type':'condition','condition':'frightened','applies_to':'target',
                        'expires_on':'UNTIL_REMOVED','repeat_save':{'ability':'WIS','when':'end'}}]}]}])
    assert act(table,fight,'Ordinary repeated fear',FOE)['status']=='COMMITTED'
    reload(combat,tmp_path,fight)
    _advance(table,fight)
    _advance(table,fight)
    engine=reload(combat,tmp_path,fight)
    rolls=[e for e in engine.events if e.event_type=='SAVE_ROLLED' and 'setup' in str(e.source_definition_id)]
    assert len(rolls)==2 and [r.payload['mode'] for r in rolls]==['NORMAL','NORMAL']


def test_exile_labels_include_one_minute_cap_repeat_and_concentration(tmp_path):
    combat,table,fight=match(tmp_path,[EXILE])
    assert act(table,fight,'Exile Beyond the Horizon',FOE)['status']=='COMMITTED'
    engine=reload(combat,tmp_path,fight)
    for condition in engine.state.actors[FOE].conditions.values():
        if condition.condition_id in (ABSENT,RETURN):
            label=condition.data['label']
            assert 'Exile Beyond the Horizon' in label
            assert 'up to 1 minute' in label
            assert 'CHA save repeated at the end of each of your turns' in label
            assert "caster's concentration ends" in label


def test_a_state_remembers_where_its_bearer_stood_and_takes_it_back():
    from tests.foundation_fight import FOE, Fight, turns
    f = Fight(["TAL_SPACE_FOLD_STEP", "tianxia.talent.space.blink_guard_close_gate_spatial_displacement#spatial_displacement"], qi=5)
    f.foe.current_hp = f.foe.maximum_hp = 300
    spot = f.foe.position
    script(f.e, [1])
    f.me_uses(next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Spatial Displacement")), FOE)
    f.foe.position = spot.model_copy(update={"x": spot.x + 6})  # 30 feet off: it may stay
    turns(f)
    assert f.foe.position != spot and any("creased" in c.condition_id for c in f.foe.conditions.values())
    f.foe.position = spot.model_copy(update={"x": spot.x + 7})
    turns(f)
    assert f.foe.position == spot and not any("creased" in c.condition_id for c in f.foe.conditions.values())
