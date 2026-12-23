"""Body subpaths: accepted service/table actions, cold reload and replay."""
import pytest
from combat import flight
from combat.gate2_runtime_models import ActionIntent
from tests.cw2_service_support import add_action, seal
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, reload, turn

Y='tianxia.subpath.body.yamabushi.feature.'
G='tianxia.subpath.body.goruden.feature.'
E='tianxia.subpath.body.white_elephant_sovereign_body.feature.'
D='tianxia.subpath.body.heaven_thunder_drum_body.feature.'


def prepare(bundles):
    for b,i in zip(bundles,(100,0,-100)):
        b['actor_template']['initiative_bonus']=i
        b['actor_template']['maximum_hp']=1000
        seal(b)


def press(combat, table, mid, label, target=None):
    c=candidate(combat,mid,label,target=target)
    settle(table,mid,c.candidate_id)


















def submit_statue(combat,mid):
    session=combat._load_session(mid);c=candidate(combat,mid,'Move statue',target=OWNER)
    session.submit_intent(ActionIntent(intent_id='body2:'+str(c.state_version),decision_id=c.decision_id,
        candidate_id=c.candidate_id,state_version=c.state_version,actor_id=c.actor_id,target_ids=c.target_ids,
        destination=c.destination,option_ids=c.option_ids),primary_decision_record=None,reaction_provider=None)

@pytest.mark.parametrize('feature,label,king',[
    (E+'mountain_walking_sovereign','Mountain-Walking Sovereign',False),  # prints "lasting until changed"
    (E+'world_bearing_elephant_king','World-Bearing Elephant King',True),  # prints 1 minute and no other end
])
def test_elephant_growth_outlasts_unconsciousness(tmp_path,feature,label,king):
    def setup(bs):
        prepare(bs)
        add_action(bs[2],'Knock unconscious',[{'type':'condition','condition':'unconscious','applies_to':'target'}])
    combat,table,mid=fixture(tmp_path,[],cl=18,primary='Stamina',owner_path='Body Refining',
        owner_features=[feature],bundle_transform=setup,positions={
            OWNER:{'x':3,'y':6},ALLY:{'x':14,'y':6},FOE:{'x':8,'y':6}})
    press(combat,table,mid,label)
    turn(table,mid,FOE);press(combat,table,mid,'Knock unconscious',OWNER)
    e=reload(tmp_path,mid);actor=e.state.actors[OWNER]
    assert actor.transformed_size_category is not None
    assert any(c.condition_id.endswith(('.world_bearing_elephant_king','.mountain_walking_large')) for c in actor.conditions.values())
    assert any(m.target_field=='damage_resistance' for m in actor.modifiers.values())==king
    assert any(z.active and z.owner_id==OWNER for z in e.state.zones.values())==king







def chosen_route(table,mid,path,*,actor=OWNER):
    menu=table.state(mid)['menu']
    quote=table.preview_move_path(mid,menu['decision_id'],menu['state_version'],actor,path)
    replies=[]
    for _ in range(20):
        result=table.commit_move_path(mid,quote['candidate']['candidate_id'],menu['decision_id'],
            menu['state_version'],actor,path,reactions=replies)
        if result['status']=='COMMITTED':return
        assert result['status']=='REACTION_REQUIRED',result
        replies.append({**result['reaction']['context'],'selection':'DECLINE','option_ids':[]})
    raise AssertionError('Route did not settle')
