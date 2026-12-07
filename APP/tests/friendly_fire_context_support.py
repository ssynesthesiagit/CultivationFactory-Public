"""Decision-context helper copied verbatim from the moved test_lock11_friendly_fire donor."""
from combat.gate4_context import build_decision_context
from combat.gate4_policy import PolicyLibrary
from tests import test_tabletop_hunt6 as H


def context(engine, rows):
    policy = PolicyLibrary(H.ROOT).fallback().model_copy(update={'action_priorities': {}})
    return build_decision_context(engine, policy).model_copy(update={'legal_candidates': tuple(rows)})
