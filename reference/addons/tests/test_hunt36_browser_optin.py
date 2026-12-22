"""The produced Hidden Strike reaction dialog, rendered by the shipped table itself.

No browser and no network: tests/reaction_dialog_support.answer_dialog imports the complete
static/tabletop/tabletop.js entry point (the module that owns askReaction), hands it the fight's saved
pending_action exactly as a reopened fight does, and answers through the real #ttReaction controls. Before this, the
test cut tabletop.js between two source markers and eval'd the slice in a bare page, so the dialog text was whatever
the cut happened to include.
"""
from tests.hunt36_support import setup_hidden, weapon
from tests.reaction_dialog_support import answer_dialog, replies

RIDERS = ("Silent Withdrawal", "Sever Awareness", "Vanishing Posture", "Misleading Impact", "Smoke Mark")


def test_hidden_strike_all_riders_in_production_dialog(tmp_path):
    combat, table, mid = setup_hidden(tmp_path, smoke=True)
    state = table.state(mid)
    candidate = weapon(combat, mid)
    menu = state["menu"]
    result = table.act(mid, candidate.candidate_id, menu["decision_id"], menu["state_version"], state["last_sequence"], [])
    assert result["status"] == "REACTION_REQUIRED"

    shown = answer_dialog(result["reaction"], "smoke", tmp_path)
    assert shown["title"] == "Hidden Strike"
    text = shown["text"]
    assert "Hidden Strike" in text and "Visiting Fighter" in text and "no resource cost" in text
    # Every rider is named in the dialog the player reads, and every one of them can be chosen.
    assert shown["options"] == ["withdraw", "sever", "vanish", "mislead", "smoke"]
    for label in RIDERS:
        assert label in text
    # This rider cannot be declined, so the dialog offers no Pass.
    assert shown["answers"] == []
    assert replies(shown) == [("USE", ["smoke"])]
