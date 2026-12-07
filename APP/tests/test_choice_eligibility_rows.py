"""CHOICEELIG1: Forward Cut's saber requirement is the table's own gate, not a Game Master line.

Forward Cut's typed record carried the rider "The GM confirms that the saber is equipped and qualifying.",
which the executor posts as a GM_RIDER log line on every use (combat/typed_executor.py: one GM call per use
carries every untyped line). The table already checks the saber itself: the record's attach_saber_weapon row
makes combat/ext/weapon_required.py withhold the talent while the fighter has no usable saber-profile weapon
(tests/test_mgr14_saber_method.py::test_sabers_talent_is_not_offered_without_a_qualifying_saber proves that
boundary). The reviewed record now keeps that fact as a note, so a real use asks the Game Master nothing.
"""

from tests.test_mgr14_saber_method import DAO, _bundle, _cast, _damage_rolls, _engine

FORWARD_CUT = "tianxia.talent.sabers.forward_cut"


def test_forward_cut_with_a_carried_dao_posts_no_gm_line():
    bundle = _bundle([DAO], talents=[FORWARD_CUT])
    action = next(row for row in bundle["action_catalog"] if row["display_name"] == "Forward Cut")
    assert action["parameters"]["typed"]["riders"] == [], action["parameters"]["typed"]["riders"]

    engine = _engine(bundle)
    first = len(engine.events)
    candidate = _cast(engine, "Forward Cut")
    assert _damage_rolls(engine), "the saber attack must resolve on the real table"
    gm = [event.payload.get("rider") for event in engine.events[first:]
          if event.event_type == "GM_RIDER" and event.source_definition_id == candidate.source_definition_id]
    assert gm == [], gm
