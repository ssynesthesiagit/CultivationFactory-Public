"""Hunt 29 regressions through persisted manual/AI tables; no browsers or live data."""
import pytest

from tests.hunt28_support import fixture, options, reload, send


def named(table, mid, prefix):
    return [o for g in table.state(mid)['menu']['actions'] if g['label'].startswith(prefix) for o in g['options']]


@pytest.mark.parametrize('talent,label', [
    ('tianxia.talent.smoke.soot_marked_witness_smoke_response_bonus_action_120_ft', 'Soot-Marked Witness'),
    ('tianxia.talent.beauty.court_of_one_lotus_gaze_pacification#court_of_one', 'Court of One'),
])
def test_unpaid_or_unmarked_actions_are_not_offered(tmp_path, talent, label):
    combat, table, mid = fixture(tmp_path, [talent], cp=0 if 'GRAVITY' in talent else 30)
    assert not named(table, mid, label)
    assert send(combat, table, mid, options(table, mid, 'Dodge')[0]['candidate_id'], False)['status'] == 'COMMITTED'
    engine = reload(combat, mid)
    assert not any(e.event_type == 'RESOURCE_SPENT' for e in engine.events)
