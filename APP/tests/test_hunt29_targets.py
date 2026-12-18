"""Hunt 29 regressions through persisted manual/AI tables; no browsers or live data."""
import pytest

from tests.hunt28_support import ALLY, FOE, OWNER, act, fixture, options, reload, send
from tests.placement_support import square_candidate


def named(table, mid, prefix):
    return [o for g in table.state(mid)['menu']['actions'] if g['label'].startswith(prefix) for o in g['options']]


@pytest.mark.parametrize('auto', [False, True])
@pytest.mark.parametrize('talent,label', [
    ('tianxia.talent.smoke.soot_marked_witness_smoke_response_bonus_action_120_ft', 'Soot-Marked Witness'),
    ('tianxia.talent.beauty.court_of_one_lotus_gaze_pacification#court_of_one', 'Court of One'),
])
def test_unpaid_or_unmarked_actions_are_not_offered(tmp_path, auto, talent, label):
    combat, table, mid = fixture(tmp_path, [talent], cp=0 if 'GRAVITY' in talent else 30)
    assert not named(table, mid, label)
    assert send(combat, table, mid, options(table, mid, 'Dodge')[0]['candidate_id'], auto)['status'] == 'COMMITTED'
    engine = reload(combat, mid)
    assert not any(e.event_type == 'RESOURCE_SPENT' for e in engine.events)


def mark_smoke(table, mid, target):
    veil = square_candidate(table, mid, 'Smoke Veil', (4, 6), contains=True)  # square picker (0b7a87b01)
    assert act(table, mid, veil)['status'] == 'COMMITTED'
    trace = next(o for o in options(table, mid, 'Place Smoke Trace') if o['target_ids'] == [target])
    assert act(table, mid, trace['candidate_id'])['status'] == 'COMMITTED'




@pytest.mark.parametrize('auto', [False, True])
def test_witness_preserves_marked_ally_targeting(tmp_path, auto):
    combat, table, mid = fixture(tmp_path, ['tianxia.talent.smoke.soot_marked_witness_smoke_response_bonus_action_120_ft'], setup_mark=(OWNER, 'Smoke Trace'), free_setup_mark=True)
    cid = next(o['candidate_id'] for o in options(table, mid, 'Prepare prerequisite mark') if o['target_ids'] == [ALLY])
    assert act(table, mid, cid)['status'] == 'COMMITTED'
    reload(combat, mid)
    choices = options(table, mid, 'Soot-Marked Witness')
    assert {tuple(o['target_ids']) for o in choices} == {(ALLY,)}
    assert send(combat, table, mid, choices[0]['candidate_id'], auto)['status'] == 'COMMITTED'
    from combat.typed_executor import bears_mark
    assert not bears_mark(reload(combat, mid).state.actors[ALLY], OWNER, 'Smoke Trace')
