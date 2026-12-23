"""Sovereign Yin Incarnation is paid for at the table."""
from __future__ import annotations

from tests.worker2_support import OWNER, candidate, fixture, settle


def test_the_printed_cp_cost_is_still_paid_by_the_table(tmp_path):
    """Sovereign Yin Incarnation costs 12 CP; the table charges exactly that with no
    reminder line to back it up, so removing the line changed no gameplay."""
    combat, table, mid = fixture(tmp_path, ['tianxia.talent.yin.sovereign_yin_incarnation_sovereign_form'], cl=15, seed='YIN-AUTO137')
    before = combat._load_session(mid).engine.state.actors[OWNER].resources['resource:core.qi']
    settle(table, mid, candidate(combat, mid, 'Sovereign Yin Incarnation', target=None).candidate_id)
    after = combat._load_session(mid).engine.state.actors[OWNER].resources['resource:core.qi']
    assert (before, before - after) == (100, 12)
