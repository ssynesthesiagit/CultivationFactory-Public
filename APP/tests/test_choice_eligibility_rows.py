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

from functools import lru_cache
import json
from pathlib import Path

from tests.saber_support import DAO, bundle as _bundle, cast as _cast, damage_rolls as _damage_rolls, engine as _engine

APP = Path(__file__).resolve().parents[1]
AUTHORITY = APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
BIBLE = APP / "authority" / "bible"

FORWARD_CUT = "tianxia.talent.sabers.forward_cut"
ZHAN_MA_DAO = "tianxia.mortal.weapon.zhan_ma_dao"


@lru_cache(maxsize=1)
def _mechanics():
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


def _bible(relative):
    return (BIBLE / relative).read_text(encoding="utf-8")


def _rows(value):
    """Every effect dict under an effect tree, at any depth."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _rows(child)
    elif isinstance(value, list):
        for child in value:
            yield from _rows(child)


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


# ------------------------------------------------------ printed choices that used to be one-off effect types
# Dragon's Breath (Bible, body refining CL6): "Choose Lightning or Thunder damage." The general damage
# declaration (combat/ext/damage_declaration.py) carries that choice; the old `ryujin_choose_damage` marker
# had no live handler.
# Hammer Rebuke (Bible, Blacksmith): a failed Strength save makes the attacker "take 1d8 + key mod
# Bludgeoning/Fire, cannot make Opportunity Attacks, and loses 10 ft Speed until your next turn". That is
# every printed consequence, not a choice among them: the old `hammer_rebuke_choice` offered one and
# dropped the other two.


def test_dragons_breath_damage_type_is_declared_once_for_the_printed_pair():
    bible = _bible("03_paths_and_subpaths/01_body_refining_subpaths.md")
    assert "Choose Lightning or Thunder damage." in bible

    effects = _mechanics()["tianxia.subpath.body.ryujin.feature.dragon_s_breath"]["effects"]
    declaration = effects[0]
    assert declaration["type"] == "declare_damage_type"
    assert set(declaration["damage_types"]) == {"lightning", "thunder"}
    assert not [row for row in _rows(effects) if row.get("type") == "ryujin_choose_damage"]
    # Every printed damage row names the same pair, so the declaration can never name a type the damage lacks.
    damages = [row for row in _rows(effects) if row.get("type") in ("damage", "half_damage")]
    assert damages
    for row in damages:
        assert set(row["damage_types"]) == set(declaration["damage_types"])


def test_hammer_rebuke_failed_save_applies_each_printed_consequence_once():
    bible = _bible("02_aspects_of_the_dao/10_blacksmith.md")
    assert "cannot make Opportunity Attacks" in bible
    assert "loses **10 ft Speed**" in bible

    save = _mechanics()["tianxia.talent.blacksmith.hammer_rebuke"]["effects"][0]
    assert save["type"] == "save"
    failed = save["on_fail"]
    assert [row["type"] for row in failed] == ["damage", "condition", "speed"]
    assert not [row for row in _rows(failed) if row.get("type") == "hammer_rebuke_choice"]
    # One row per printed consequence: none applied twice.
    assert [row["type"] for row in failed].count("damage") == 1
    assert failed[1]["condition"] == "no_opportunity_attacks"
    assert failed[2]["amount"] == -10


# Stomping Step (Body Refining path feature, CL1): the printed bonus action offers a choice between
# two ordinary actions. Its old single effect type is in no dispatch table, so a use fell through to
# the Game Master although the record was labelled FULL. The two choices are now ordinary options:
# the compiler builds one action per option (combat/factory_compiler.py), Dash as a movement row over
# the actor's Speed and Disengage as a zero-distance movement row that marks the actor disengaged
# (combat/typed_executor.py block_movement), sharing the one bonus-action economy.

STOMPING_STEP = "tianxia.path.body_refining.feature.stomping_step"


def test_stomping_step_is_typed_as_dash_and_disengage_options():
    mechanic = _mechanics()[STOMPING_STEP]
    assert mechanic["activation"]["economy"] == "bonus_action"
    assert mechanic["effects"] == []
    assert mechanic["riders"] == []
    assert not [row for row in _rows(mechanic) if row.get("type") == "dash_or_disengage"]

    options = {option["label"]: option["effects"] for option in mechanic["options"]}
    assert set(options) == {"Dash", "Disengage"}

    dash = options["Dash"]
    assert len(dash) == 1
    assert dash[0]["type"] == "movement"
    assert dash[0]["applies_to"] == "self"
    assert dash[0]["distance_ft"] == "speed"

    disengage = options["Disengage"]
    assert len(disengage) == 1
    assert disengage[0]["type"] == "movement"
    assert disengage[0]["applies_to"] == "self"
    assert disengage[0]["distance_ft"] == 0
    assert disengage[0]["no_opportunity_attacks"] is True
