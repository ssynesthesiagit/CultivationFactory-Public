"""The production Severing Palm reaction dialog, rendered by the shipped table itself.

No browser and no network: tests/reaction_dialog_support.answer_dialog imports the complete
static/tabletop/tabletop.js entry point (the module that owns askReaction), hands it the fight's saved
pending_action exactly as a reopened fight does, and answers through the real #ttReaction controls. Before this, the
test cut tabletop.js between two source markers and eval'd the slice in a bare page, so the dialog text was whatever
the cut happened to include.
"""
from tests.hunt12_support import FOE, candidate, fight, hit_dice, send
from tests.reaction_dialog_support import answer_dialog, replies
PALM = "tianxia.subpath.body.kensei.feature.severing_palm"
IRON = "TAL_IRON_FIST_IRON_FIST_TRAINING"


def test_actual_palm_choice_dialog(tmp_path, monkeypatch):
    combat, table, mid = fight(tmp_path, [PALM, IRON])
    hit_dice(monkeypatch)
    strike = candidate(combat, mid, lambda c: ".natural.iron_fist" in c.source_definition_id and "#" not in c.source_definition_id and tuple(c.target_ids) == (FOE,))
    result = send(combat, table, mid, strike)
    assert result["status"] == "REACTION_REQUIRED"
    prompt = result["reaction"]

    picked = answer_dialog(prompt, "breath", tmp_path)
    assert picked["title"] == "Severing Palm"
    text = picked["text"]
    assert "Severing Palm" in text and "4 Stamina" in text and "Unarmed Strike" in text
    # Every legal severing effect is offered, and this choice can also be passed.
    assert picked["options"] == ["arm", "leg", "breath", "flow", "guard"]
    assert picked["answers"] == ["DECLINE"]
    assert replies(picked) == [("USE", ["breath"])]

    passed = answer_dialog(prompt, None, tmp_path)
    assert replies(passed) == [("DECLINE", None)]
