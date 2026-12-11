"""Placement-menu fixtures shared by the menuspeed3 review tests.

Re-homed verbatim from the menuspeed3 placement donor test (moved to
reference/addons/tests/ in REFHELPB2) for tests/test_menuspeed3_review.py
and tests/test_menuspeed3i_review.py. Imports nothing under reference/.
"""
from tests.worker2_support import fixture


def setup(tmp_path, *, modes=None):
    return fixture(tmp_path, ['TAL_AIR_COURT_OF_THE_FOUR_WINDS'], modes=modes)


def root_for(combat, mid):
    return next(c for c in combat._legal_candidates(combat._load_session(mid))
                if c.metadata.get('placement_picker') and 'Gather Current: Press' in c.display_name)
