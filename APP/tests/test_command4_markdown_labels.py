"""A card's display text cannot set or change its Command 4 classification."""
from factory_authoring.command4_provider import _candidate_action_type


def test_display_label_cannot_override_or_supply_the_sealed_classification():
    candidate = {"full_description": "**Action Type:** Action"}
    assert _candidate_action_type(candidate) is None
    assert _candidate_action_type({**candidate, "action_type": "reaction"}) == "reaction"
