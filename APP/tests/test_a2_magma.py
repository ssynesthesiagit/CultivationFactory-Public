"""Printed Magma through table/session execution and fresh service reload."""
import pytest
from combat import zones
from combat.needle import cell_id
from combat.gate2_runtime_models import Position
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.auto_worker1_support import LEFT, RIGHT, fight, act, settle, cell_send, turn
from tests.h1_support import ROOT
MAGMA='tianxia.aspect.magma'
SLAG='tianxia.talent.magma.slag_grasp_1_cp_on_magma_hit_or_action_60_ft_for_1_cp_against_a_grounded_foe'
GROUND='tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp'
FLOW='tianxia.talent.magma.volcanic_control_siege_arts#lava_flow'
RIVER='tianxia.talent.magma.core_volcanic_cataclysms#blackglass_river'


def cold(c,m):
    expected=c._load_session(m).engine.state.model_dump(mode='json')
    c=CombatService(ROOT,c.userdata_root)
    session=c._load_session(m)
    assert session.engine.state.model_dump(mode='json')==expected
    assert session.verify()['status']=='PASS'
    assert session.mechanical.replay()['status']=='PASS'
    assert not any(v.event_type=='GM_RIDER' and any(key in v.source_definition_id for key in [SLAG,GROUND,FLOW]) for v in session.engine.events)
    return c,TabletopService(c,c.userdata_root),session.engine


def events(e,kind):
    return [v for v in e.events if v.event_type==kind]


def choice(ability):
    return lambda p: [ability] if p['context']['reaction_source_id']=='choice:needle.save_choice' else [p['choice']['options'][0]['id']]


def move_line(c, t, m, name, xy, area=None):
    def pick(p):
        source=p['context']['reaction_source_id']
        if source=='choice:needle.surface_destination':
            wanted=cell_id(Position(x=xy[0],y=xy[1]))
            assert wanted in [v['id'] for v in p['choice']['options']]
            return [wanted]
        if source=='choice:needle.surface_area' and area is not None:
            assert p['context']['reactor_id']==LEFT
            return [area]
        return [p['choice']['options'][0]['id']]
    return settle(lambda a:act(t,m,name+': move the line',a),pick)


@pytest.mark.parametrize('ability',['STR','DEX'])
@pytest.mark.parametrize('success',[False,True])
def test_slag_target_choice_outcomes_and_printed_expiry(tmp_path,ability,success):
    c,t,m=fight(tmp_path,[SLAG],aspects=[MAGMA],left_save_dc=-100 if success else 100)
    _,prompts=settle(lambda a:act(t,m,'Slag Grasp',a,target_id=RIGHT),choice(ability))
    assert any(p['context']['reactor_id']==RIGHT for p in prompts if p['context']['reaction_source_id']=='choice:needle.save_choice')
    c,t,e=cold(c,m)
    assert events(e,'SAVE_ROLLED')[-1].payload['reason'].endswith(':'+ability)
    owner,target=e.state.actors[LEFT],e.state.actors[RIGHT]
    assert owner.resources['resource:core.qi']==98 and not owner.action_available
    if success:
        assert target.current_hp==1000 and e._effective_speed(target)==20
    else:
        assert target.current_hp<1000
        assert events(e,'DAMAGE_ROLLED')[-1].payload['expression']=='1d8+2'
        assert any(x.condition_id=='condition:typed.restrained' for x in target.conditions.values())
    turn(t,m,RIGHT)
    c,t,e=cold(c,m)
    if success:
        assert e._effective_speed(e.state.actors[RIGHT])==20
    else:
        assert any(x.condition_id=='condition:typed.restrained' for x in e.state.actors[RIGHT].conditions.values())
        assert any(g['label']=='Break free' for g in t.state(m)['menu']['actions'])
    turn(t,m,LEFT)
    c,t,e=cold(c,m)
    assert not any(x.condition_id=='condition:typed.restrained' for x in e.state.actors[RIGHT].conditions.values())
    assert e._effective_speed(e.state.actors[RIGHT])==30


@pytest.mark.parametrize('cl,count',[(1,2),(5,3),(11,5),(17,7)])
@pytest.mark.parametrize('success',[False,True])
def test_ground_scaling_save_and_one_trigger_per_actual_turn(tmp_path,cl,count,success):
    c,t,m=fight(tmp_path,[GROUND],aspects=[MAGMA],cl=cl,left_save_dc=-100 if success else 100)
    settle(cell_send(t,m,'Molten Ground',(4,6)))
    c,t,e=cold(c,m)
    assert not events(e,'DAMAGE_ROLLED')
    assert e.state.actors[LEFT].resources['resource:core.qi']==97
    z,=zones.typed_zones(e)
    assert z.concentration_link and (4,6) in zones.difficult_cells(e,e.state.actors[RIGHT])
    turn(t,m,RIGHT)
    c,t,e=cold(c,m)
    assert len(events(e,'SAVE_ROLLED'))==1
    roll=events(e,'DAMAGE_ROLLED')[-1]
    assert roll.payload['expression']==f'{count}d6+0'
    assert e.state.actors[RIGHT].current_hp==1000-(roll.payload['total']//2 if success else roll.payload['total'])
    assert (4,6) in zones.difficult_cells(e,e.state.actors[RIGHT])
    state=t.state(m)
    cid=next(v.candidate_id for v in c._load_session(m).engine.legal_candidates()
             if v.kind.value=='MOVE' and v.destination and (v.destination.x,v.destination.y)==(5,6))
    settle(lambda a:t.act(m,cid,state['menu']['decision_id'],state['menu']['state_version'],state['last_sequence'],a))
    c,t,e=cold(c,m)
    assert len(events(e,'SAVE_ROLLED'))==1
    assert e.state.actors[RIGHT].movement_remaining_ft==20


def clear_arena(arena):
    arena['terrain_regions']=[]
