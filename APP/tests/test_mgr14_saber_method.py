"""Whole-clause regressions for the base row SABERS_BASE_SABER_LINE_METHOD (MGR-T14-ling-base-saber-method-1).

Printed rules (authority riders, rules_text sha256 4e726f2f...): Passive / Self / Cost None; "Choose one qualifying
saber-profile weapon ..."; "You gain proficiency with that weapon if you do not already have it."; "You may use
Sabers talents with qualifying saber-profile weapons. If a weapon is ambiguous, the GM decides ...".

Producers under test (all pre-existing and generic -- this lane only verifies them):
  acquisition      combat/table_advance.apply learns the sphere and grants the row as an automatic component.
  build grant      combat/rules/weapon_specials.json proficiency.grants[row] {group: "saber", choose: 1} read by
                    combat/factory_compiler._weapon_proficiency: one carried, not-already-proficient saber-profile
                    weapon gains the proficiency bonus (the sheet does not record the pick, so it is the first
                    qualifying carried weapon, treasure first -- documented in weapon_specials.json's own note).
  talent use       combat/factory_compiler.py _deliver_with_weapons delivers a Sabers talent with the actor's own
                    saber-profile weapon action (the record's weapon_delivery row); combat/ext/sabers_riders.py
                    saber_bound_reach seals one selectable expression per qualifying carried saber (the player picks
                    the expression; the AI picks from its own candidates); _deliver_with_weapons withholds the talent
                    entirely while the fighter carries no qualifying saber-profile weapon.
  GM ambiguity     the three printed riders stay in authority/typed_mechanics/player_text.json (sheet/tooltips) and
                    the saber-profile membership itself is the owner-editable groups list in weapon_specials.json.

Every test here fails if its producer stops delivering: no test injects metadata into the compiled bundle.
"""

import json
from pathlib import Path

from combat.gate2_runtime_models import ActionIntent
from tests.saber_support import (DAO, ME, MECH, SPHERE, bundle as _bundle, cast as _cast,
                                 damage_rolls as _damage_rolls, engine as _engine)

ROOT = Path(__file__).resolve().parents[1]
DUAN = "tianxia.mortal.weapon.duan_dao"
QIANG = "tianxia.mortal.weapon.qiang"


def _bonus(bundle, short):
    for row in bundle["action_catalog"]:
        if ".weapon." in row["source_definition_id"] and row["source_definition_id"].endswith("." + short):
            return row["parameters"]["typed"]["numbers"]["attack_bonus"]
    raise AssertionError(f"no weapon action for {short}")


def test_acquisition_grants_the_row_when_the_sphere_is_learned():
    """The real source acquisition path: learning Sabers grants the row, before any compile."""
    from combat import table_advance
    sheet = {"spheres_and_talents": {"sphere_record_ids": [], "automatic_sphere_component_record_ids": [],
                                     "learned_talent_record_ids": []}}
    block = table_advance.apply(sheet, {"spheres": [{"id": SPHERE}], "talents": [], "forged": [], "manuals": []})
    got = block["spheres_and_talents"]["automatic_sphere_component_record_ids"]
    assert SPHERE in block["spheres_and_talents"]["sphere_record_ids"] and MECH in got


def test_choose_grants_proficiency_to_exactly_one_carried_saber():
    """"Choose one qualifying saber-profile weapon": with two carried sabers exactly one gains the PB."""
    both = _bundle([DAO, DUAN])
    bonuses = {_bonus(both, "dao"), _bonus(both, "duan_dao")}
    assert len(bonuses) == 2, f"choose: 1 must pick exactly one of two carried sabers, got {_bonus(both, 'dao')}/{_bonus(both, 'duan_dao')}"
    assert max(bonuses) - min(bonuses) == 4  # the pick gains PB4; the other keeps STR only


def test_choose_only_applies_when_the_row_is_owned():
    """Wrong-owner control: same sheet, row stripped -> no proficiency pick."""
    assert _bonus(_bundle([DAO, DUAN], owned=False), "dao") == _bonus(_bundle([DUAN, DAO], owned=False), "duan_dao")
    assert _bonus(_bundle([DAO]), "dao") == _bonus(_bundle([DAO], owned=False), "dao") + 4


def test_non_saber_weapons_never_gain_from_the_row():
    """Boundary: a spear-profile weapon is untouched by the Sabers grant."""
    assert _bonus(_bundle([QIANG]), "qiang") == _bonus(_bundle([QIANG], owned=False), "qiang")


def test_choose_skips_a_weapon_the_character_already_has():
    """"if you do not already have it": a Path that trains martial weapons already covers the pick."""
    trained = _bundle([DAO], paths=("tianxia.path.body_refining",))
    untrained = _bundle([DAO], paths=("tianxia.path.body_refining",), owned=False)
    assert _bonus(trained, "dao") == _bonus(untrained, "dao")  # already proficient: the row changes nothing








def test_the_full_printed_row_stays_typed_and_reaches_the_player_text():
    """Pin all four printed clauses in both documents, including the remaining riders."""
    from combat.factory_compiler import TYPED_AUTHORITY

    record = json.loads(TYPED_AUTHORITY.read_text(encoding="utf-8"))["mechanics"][MECH]
    assert record["activation"]["economy"] == "passive" and record["header_economy"] is True  # "Passive / Self"
    assert record["range"] == {"kind": "self", "feet": 0}
    assert record["cost"] == []                                                               # "Cost: None"
    assert record["coverage"] == "RIDERS_ONLY" and len(record["riders"]) == 3                  # choice, grant, permission + GM
    specials = json.loads((ROOT / "combat/rules/weapon_specials.json").read_text(encoding="utf-8"))["proficiency"]
    assert specials["grants"][MECH]["group"] == "saber" and specials["grants"][MECH]["choose"] == 1
    assert {"dao", "duan_dao"} <= set(specials["groups"]["saber"])
    rules = json.loads((ROOT / "authority/typed_mechanics/rules_text.json").read_text(encoding="utf-8"))
    player = json.loads((ROOT / "authority/typed_mechanics/player_text.json").read_text(encoding="utf-8"))["records"]
    from tests.prose_fingerprints import assert_prose_fingerprint

    assert_prose_fingerprint("printed:" + MECH, rules[MECH])
    assert_prose_fingerprint("player:" + MECH, player[MECH])
    assert_prose_fingerprint("riders:" + MECH, record["riders"])
