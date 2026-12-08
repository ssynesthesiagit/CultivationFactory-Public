"""CHOICEELIG1: Forward Cut's saber requirement is the table's own gate, not a Game Master line.

Forward Cut's typed record carried the rider "The GM confirms that the saber is equipped and qualifying.",
which the executor posts as a GM_RIDER log line on every use (combat/typed_executor.py: one GM call per use
carries every untyped line). The table already checks the saber itself: the record's weapon_delivery row
(melee, saber family) makes combat/factory_compiler.py's _deliver_with_weapons withhold the talent while the
fighter has no saber-profile weapon, and bind the carried weapon's own damage at compile time. The reviewed
record now keeps that fact as a note, so a real use asks the Game Master nothing.

The saber family is the owner-editable groups list in combat/rules/weapon_specials.json (the same membership
proficiency uses), not a word in the weapon's name: the Zhan Ma Dao is a greatsword in the sword group.
"""

from tests.saber_support import DAO, bundle as _bundle, cast as _cast, damage_rolls as _damage_rolls, engine as _engine

FORWARD_CUT = "tianxia.talent.sabers.forward_cut"
ZHAN_MA_DAO = "tianxia.mortal.weapon.zhan_ma_dao"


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


def test_forward_cut_is_offered_for_a_saber_group_weapon_only():
    """A dao is in the saber group; a Zhan Ma Dao (greatsword) is in the sword group, so it is no saber."""
    dao = [c.display_name for c in _engine(_bundle([DAO], talents=[FORWARD_CUT])).legal_candidates()]
    assert "Forward Cut" in dao, dao
    greatsword = [c.display_name for c in _engine(_bundle([ZHAN_MA_DAO], talents=[FORWARD_CUT])).legal_candidates()]
    assert "Forward Cut" not in greatsword, greatsword
