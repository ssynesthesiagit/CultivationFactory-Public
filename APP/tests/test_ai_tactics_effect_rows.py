"""Regression: the Tricky planner must read real effect rows whose nested keys hold plain settings.

The reviewed Battlefield Beheading Line data stores `on_success: "suppress"` on an end_effect row. The planner's
effect walker used to call `.get` on that string, so every turn for a creature holding the talent failed to build
its menu (the empty-menu symptom behind the h52 and auto2 turn-start failures).
"""
from types import SimpleNamespace as NS

from combat.ai_tactics import TurnPlan, _effects
from combat.gate4_models import CandidateScore, ComponentScore


def test_effect_walk_skips_plain_setting_values_and_keeps_nested_rows():
    rows = [{"type": "end_effect", "on_success": "suppress", "select": "beneficial"},
            {"type": "save", "on_fail": [{"type": "damage"}], "on_success": [{"type": "half_damage"}]}]
    assert [row["type"] for row in _effects(rows)] == ["end_effect", "save", "damage", "half_damage"]


def test_effect_walk_handles_a_missing_or_empty_nested_key():
    assert [row["type"] for row in _effects([{"type": "attack", "on_hit": None}])] == ["attack"]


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
