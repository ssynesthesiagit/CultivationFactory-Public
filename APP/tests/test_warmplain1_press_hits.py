"""A stale derived put never evicts a newer state's entry (WARMPLAIN1 remnant).

The warm worker no longer builds the press's plain ``candidates`` key: a
normal click validates its one row through ``_candidate_for_click`` and a
cold click regenerates just that row (SINGLEINTENT1). What remains is the
derived store's no-eviction rule the lazy warm build relies on: a put for
an older state must not evict the newer state's entry.
"""


def test_older_state_put_does_not_evict_newer_state(tmp_path):
    from combat.gate5_service import CombatService
    from tests.h1_support import ROOT

    combat = CombatService(ROOT, tmp_path)
    older = ('match:warmplain1', (('older-journal',), (), (), ()))
    newer = ('match:warmplain1', (('newer-journal',), (), (), ()))
    combat._derived_put(newer, 'candidates', 'newer-state')
    combat._derived_put(older, 'candidates', 'older-state')
    assert combat._derived_get(newer, 'candidates') == 'newer-state'
    assert combat._derived_get(older, 'candidates') == 'older-state'
