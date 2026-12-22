"""Hunt 29 regressions through persisted manual/AI tables; no browsers or live data."""
import pytest

from tests.hunt28_support import ALLY, FOE, OWNER, act, fixture, options, owner_turn, reload, send
from tests.placement_support import square_candidate


def named(table, mid, prefix):
    return [o for g in table.state(mid)['menu']['actions'] if g['label'].startswith(prefix) for o in g['options']]




def mark_smoke(table, mid, target):
    veil = square_candidate(table, mid, 'Smoke Veil', (4, 6), contains=True)  # square picker (0b7a87b01)
    assert act(table, mid, veil)['status'] == 'COMMITTED'
    trace = next(o for o in options(table, mid, 'Place Smoke Trace') if o['target_ids'] == [target])
    assert act(table, mid, trace['candidate_id'])['status'] == 'COMMITTED'


@pytest.mark.parametrize('auto', [False, True])
@pytest.mark.parametrize('marker', [OWNER, ALLY])
def test_witness_only_spends_its_targets_caster_owned_trace(tmp_path, auto, marker):
    combat, table, mid = fixture(tmp_path, ['TAL_SMOKE_SOOT_MARKED_WITNESS'],
                                 ally_talents=['TAL_SMOKE_SOOT_MARKED_WITNESS'])
    while table.state(mid)['menu']['actor_id'] != marker:
        assert act(table, mid, table.state(mid)['menu']['end_turn'])['status'] == 'COMMITTED'
    mark_smoke(table, mid, FOE)
    reload(combat, mid)
    if marker != OWNER:
        owner_turn(table, mid)
    choices = options(table, mid, 'Soot-Marked Witness')
    if marker != OWNER:
        assert not choices
        assert send(combat, table, mid, options(table, mid, 'Dodge')[0]['candidate_id'], auto)['status'] == 'COMMITTED'
    else:
        assert {tuple(o['target_ids']) for o in choices} == {(FOE,)}
        assert send(combat, table, mid, choices[0]['candidate_id'], auto)['status'] == 'COMMITTED'
    from combat.typed_executor import bears_mark
    assert bears_mark(reload(combat, mid).state.actors[FOE], marker, 'Smoke Trace') == (marker != OWNER)




