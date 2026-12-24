"""Table-level regression: a computer turn for a creature holding Battlefield Beheading Line.

The reviewed talent stores ``on_success: "suppress"`` on an end_effect row; the computer player used to
call ``.get`` on that string while building its own creature profile, so the menu could not be built.
"""
from tests.ai_tiers_native_support import OWNER, fight


def test_a_computer_turn_survives_the_plain_nested_setting(tmp_path):
    combat, mid, _ = fight(tmp_path, ["tianxia.talent.sabers.sovereign_saber_arts#battlefield_beheading_line"])
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode="LOCAL_AUTO")
    context = combat.ai_decision_context(combat._load_session(mid))
    assert any(c.source_definition_id.endswith("battlefield_beheading_line")
               for c in context.legal_candidates), "the talent was not offered to its owner"
    assert combat.local_step(mid)["status"] == "COMMITTED"
