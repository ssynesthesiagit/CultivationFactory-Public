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












def test_sabers_talent_delivers_its_weapon_damage_with_the_row_owned():
    """Table level: Forward Cut ("Make one saber attack ... normal weapon damage") delivers the carried dao's dice."""
    bundle = _bundle([DAO], talents=["tianxia.talent.sabers.forward_cut"])
    forward_cut = next(a for a in bundle["action_catalog"] if a["display_name"] == "Forward Cut")
    assert forward_cut["parameters"]["typed"].get("weapon") and forward_cut["parameters"]["typed"].get("delivered_by")
    engine = _engine(bundle)
    _cast(engine, "Forward Cut")
    rolls = _damage_rolls(engine)
    assert rolls and any("d10" in roll for roll in rolls), rolls  # the carried dao's versatile 1d10 weapon damage reached the table


def test_sabers_talent_is_not_offered_without_a_qualifying_saber():
    """Boundary: only a spear carried -> combat/ext/weapon_required.py withholds the talent (it strikes with a
    saber-profile weapon; "is not offered while the fighter has no such weapon"), so no saber weapon damage can fire."""
    engine = _engine(_bundle([QIANG], talents=["tianxia.talent.sabers.forward_cut"]))
    names = [c.display_name for c in engine.legal_candidates()]
    assert "Forward Cut" not in names, names


def test_one_selectable_expression_is_sealed_per_qualifying_saber():
    """"You may use Sabers talents with qualifying saber-profile weapons" (plural): Circle-Cleaving Saber seals one
    player-selectable expression per qualifying carried saber, and withholds the talent when none is carried."""
    # combat/starting_loadout.py draws only the ranked primary unless the sheet asks for both, so the
    # two-saber choice is declared here: this test is about the sealed expressions, not the loadout.
    sealed = _bundle([DAO, DUAN], talents=["tianxia.talent.sabers.circle_cleaving_saber"], wielded=True)
    actions = sealed["action_catalog"]
    base, = [a for a in actions if a["display_name"] == "Circle-Cleaving Saber"]
    alternate, = [a for a in actions
                  if a["source_definition_id"] == base["source_definition_id"] + ".saber_2"]
    dao, = [a for a in actions if a["source_definition_id"].endswith(".weapon.dao")]
    duan, = [a for a in actions if a["source_definition_id"].endswith(".weapon.duan_dao")]
    assert alternate["display_name"] == f"Circle-Cleaving Saber (with {duan['display_name']})"
    for expression, weapon in ((base, dao), (alternate, duan)):
        assert expression["parameters"]["range_from_action"] == weapon["source_definition_id"]
        assert expression["parameters"]["typed"]["saber_weapon_source"] == weapon["source_definition_id"]
        assert expression["parameters"]["typed"]["weapon_source_id"] == weapon["source_definition_id"]

    # Test each weapon with the other stowed: the dao's compiled versatile
    # expression may need the second hand to attack, even though it rests in one.
    # Carrying both weapons does not imply both expressions are simultaneously usable.
    expression_ids = {base["source_definition_id"], alternate["source_definition_id"]}
    for stowed, remaining in ((dao, alternate), (duan, base)):
        engine = _engine(sealed)
        remaining_weapon = duan if remaining is alternate else dao
        for index, weapon in enumerate((stowed, remaining_weapon)):
            stow, = [a for a in engine.action_catalog.values()
                     if a.owner_id == ME
                     and a.parameters.get("equipment_grip", {}).get("weapon") == weapon["source_definition_id"]
                     and a.parameters["equipment_grip"]["held"] == 0]
            candidate = next(c for c in engine.legal_candidates()
                             if c.source_definition_id == stow.source_definition_id)
            engine.execute_intent(ActionIntent(intent_id=f"stow-saber-{index}", decision_id=candidate.decision_id,
                candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                actor_id=ME, target_ids=candidate.target_ids))
            offered = {c.source_definition_id for c in engine.legal_candidates()}
            expected = {remaining["source_definition_id"]} if index == 0 else set()
            assert expression_ids & offered == expected, (expected, expression_ids & offered)
    none = _bundle([QIANG], talents=["tianxia.talent.sabers.circle_cleaving_saber"])
    flagged = [a for a in none["action_catalog"] if (a["parameters"] or {}).get("sabers_requires_weapon")]
    assert flagged, "no qualifying saber -> the talent has no physical expression"
    engine = _engine(none)
    assert not any(c.display_name.startswith("Circle-Cleaving Saber") for c in engine.legal_candidates())


