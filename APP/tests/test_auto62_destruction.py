"""Returning Calamity reaction receipts (typed data, engine-handled).

Gone with STRIPALL (reference/addons/combat/ext/destruction_blast.py and
destruction_shapes.py compiled the Calamity Form shape actions, the Blast
Type and Deepen the Calamity sticky choices, the bound tether Pulse, the
Multi-Ray variant and the Break the Guard options; no handler for those
choices remains in APP/combat): the final-paid-save, deepen-payment,
multi-ray, tether-pulse binding, blast-rider-after-immunity,
hammer-collision, native-dice-progression and Break-the-Guard tests that
drove those actions. Their ids are listed under Accepted debt (STRIPALL)
in the SIGFIX1 lane report.
"""
import pytest
from tests.auto_worker1_support import LEFT, RIGHT, fight, act, reload, action_sender, settle, turn
P = 'tianxia.talent.destruction.blast_shapes#'
POOL = 'resource:core.qi'


def picker(p):
    if p['context']['reaction_source_id'] == 'choice:needle.destruction_self':
        return ['exclude']
    return [o['id'] for o in (p.get('choice') or {}).get('options', [])][:1]


def returning(send, use):
    answers, prompts = [],[]
    for _ in range(12):
        result = send(answers)
        if result['status'] == 'COMMITTED':return result,prompts
        assert result['status'] == 'REACTION_REQUIRED'
        p = result['reaction'];prompts.append(p)
        ids = picker(p)
        answers.append({**p['context'],'selection':'USE' if use else 'DECLINE','option_ids':ids})
    raise AssertionError('too many choices')


@pytest.mark.parametrize('case', ['use','decline','far','unowned','legacy','broke'])
@pytest.mark.parametrize('ai', [False,True])
def test_returning_calamity_actual_damage_trigger_cost_range_and_choice(tmp_path,case,ai):
    def legacy(b):
        if case == 'legacy':
            for row in b['typed_reactions']:
                if row.get('feature_id') == P+'returning_calamity':row.update(costs=[],range_ft=None)
    c,t,m = fight(tmp_path, [] if case == 'unowned' else [P+'returning_calamity'], bundle_edit=legacy,
                  positions={LEFT:{'x':1,'y':1},RIGHT:{'x':8,'y':1}} if case=='far' else {LEFT:{'x':3,'y':6},RIGHT:{'x':4,'y':6}},
                  cause=[{'type':'damage','applies_to':'target','flat':1,'damage_types':['force']}],
                  prepare_target='SELF',prepare=[{'type':'rider','text':'Synthetic resource exhaustion'}] if case=='broke' else [],
                  prepare_costs=[(POOL,100)] if case=='broke' else [])
    if case == 'broke':settle(lambda a: act(t,m,'Prepare',a))
    turn(t,m,RIGHT)
    _,prompts = returning(action_sender(c,t,m,'Cause',ai=ai,target_id=LEFT),case!='decline')
    e = reload(c,m)
    fired = case in {'use','legacy'}
    assert bool([v for v in e.events if v.event_type=='DAMAGE_COMMITTED' and v.source_definition_id==P+'returning_calamity']) == fired
    assert e.state.actors[LEFT].resources[POOL] == (0 if case=='broke' else 99 if case=='use' else 100)
    assert e.state.actors[LEFT].reaction_available == (not fired)
    assert e.state.actors[LEFT].current_hp == 999
    assert bool(prompts) == (case in {'use','decline','legacy'})
    if case in {'use','decline'}:assert 'Returning Calamity' in str(prompts) and 'Visitor' in str(prompts)
