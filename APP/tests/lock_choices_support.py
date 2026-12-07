"""Shared choice helpers copied verbatim from the moved test_lock_choices donor.

Used by the kept lock files that build an END_TURN intent. The donor's
install() patched the deleted hook registry and is deliberately not copied.
"""
from combat.gate2_runtime_models import ActionIntent
from tests.tabik_harness_support import ME


def intent(e, answers=()):
    c = next(c for c in e.legal_candidates() if c.kind == "END_TURN")
    return ActionIntent(intent_id="test:choices", decision_id=c.decision_id, candidate_id=c.candidate_id,
                        state_version=c.state_version, actor_id=ME, reaction_decisions=answers)
