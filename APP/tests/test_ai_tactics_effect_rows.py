"""Regression: a self follow-up must never reweight a protected search receipt.

A move-then-self-action follow-up used to outscore the protected
``search_unknown_opponent`` receipt, so the planner's chosen first action was
silently replaced. The surviving test is the one main added after this file
was cut as judged-dead (SDCUT2RB3 merge).
"""
from types import SimpleNamespace as NS

from combat.ai_tactics import TurnPlan
from combat.gate4_models import CandidateScore, ComponentScore


def test_self_followup_never_reweights_protected_search_receipt():
    plan = NS(enabled=True, has_strike=False, actor=NS(entity_id="me"),
              actions={"self": {"guard": True}}, context=NS(policy=NS(role=())))
    candidates = {
        "action": NS(kind="ACTION", destination=None, source_definition_id="self",
                     metadata={}, target_ids=("me",)),
        "move": NS(kind="MOVE", destination=(1, 0), source_definition_id="move",
                   metadata={}, target_ids=()),
    }
    scores = [
        CandidateScore(candidate_id="action", option_ids=(), total=100,
                       components=(ComponentScore(component="target", value=100, explanation="test"),)),
        CandidateScore(candidate_id="move", option_ids=(), total=10000,
                       components=(ComponentScore(component="search_unknown_opponent", value=10000, explanation="test"),)),
    ]
    result = TurnPlan.with_self_followups(plan, scores, candidates)
    assert result[1].total == 10000
    assert all(p.component != "move_then_self_action" for p in result[1].components)
