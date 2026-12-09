"""Granted-movement intent helper shared by kept tests.

Moved verbatim from the granted-paths donor test (test_lock9_granted_paths,
moved to reference/addons/tests/ in REFHELPB2) for tests/test_solfsol115_review.py.
Imports nothing under reference/.
"""
from combat.gate2_runtime_models import ActionIntent


def request(engine):
    c = next(iter(engine.legal_candidates()))
    return ActionIntent(intent_id="grant-proof", decision_id=c.decision_id, candidate_id=c.candidate_id,
                        state_version=c.state_version, actor_id=c.actor_id, target_ids=c.target_ids, destination=c.destination)
