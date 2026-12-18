"""Riders must distinguish wired Foundation improvements from manual clauses."""
import json
from pathlib import Path

import pytest

from combat import typed_executor
from combat.factory_compiler import TYPED_AUTHORITY
from combat.typed_executor import level as _exhaustion_level
from combat.typed_reactions import rules
from tests import auto_worker1_support as aw1
from tests.thrum_grave_support import (ALLY, FOE, ME, MIND_SPIKE, TG_ALL, fight as thrum_fight, fixed_d20, heal, held,
                                      mark_resonance, use)

ROOT = Path(__file__).parents[1]
BLOOD = "foundation.true_blackblood_physique_v0_2C."
REED = "foundation.weak_reed_tendons_v0_2B."
BONE = "foundation.sword_bones_v0_2B."
CRANE = "foundation.white_crane_cloud_step_v0_2B."


def test_generated_authority_matches_wired_foundation_improvements():
    authority = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
    mechanics = authority["mechanics"]
    rows = json.loads((ROOT / "combat/rules/feature_blocks.d/a2_foundations4.json").read_text())["features"]
    resources = json.loads((ROOT / "combat/rules/feature_blocks.d/sys_resources-states.json").read_text())["features"]
    providers = rules()["features"]

    # These removed Refined riders are backed by specific consumer rows.
    for base, expression in {
        BLOOD + "blackblood_return": BLOOD + "refined_hidden_vitality_return",
        BLOOD + "blackblood_guard": BLOOD + "refined_clotted_iron_blood",
    }.items():
        assert rows[base]["refined_expression"] == expression
        assert all("Refined" not in r for r in mechanics[base]["riders"])
    reed = providers[REED + "refined_verdant_sinews"]
    assert reed["block"] == "foundation_conversion_bonus"
    assert reed["selected"] and "reed_guard" in reed["conversions"] and reed["extra_pb"] == 1
    assert all("Refined" not in r for r in mechanics[REED + "bend_without_breaking_guard"]["riders"])

    wings = resources[CRANE + "refined_wings_remember_ground"]
    assert (wings["block"], wings["kind"]) == ("foundation_spend", "wings_remember_ground")
    assert any(e["type"] == "temp_hp" for e in mechanics[CRANE + "light_body_recovery"]["effects"])
    assert not mechanics[CRANE + "light_body_recovery"]["riders"]

    # Automated improvements must not remain as manual instructions; genuinely
    # unwired improvements retain their riders.
    assert rows[REED + "reed_sway_frame"]["rules"] == [{"kind": "speed_bonus", "ft": 5}]
    for base in (BLOOD + "blackblood_return", BLOOD + "blackblood_guard",
                 REED + "bend_without_breaking_guard"):
        assert not any("Perfected" in rider for rider in mechanics[base]["riders"])
    assert BLOOD + "perfected_self_owned_impurity" in providers
    assert REED + "perfected_unbroken_reed" in providers
    # The Integrated clause's second 5 feet is not applied by the fight, so its
    # rider must name the clause, the amount, and who adds it. A rider that
    # claimed the fight applies it would be a false instruction.
    sway_riders = mechanics[REED + "reed_sway_frame"]["riders"]
    assert any("Integrated" in rider and "another 5 feet" in rider
               and "person running the game" in rider for rider in sway_riders), sway_riders
    blood_riders = mechanics[BLOOD + "blackblood_refusal"]["riders"]
    assert any("selected Refined Venom-Dark Marrow is already added" in r for r in blood_riders)
    reed_riders = mechanics[REED + "reed_recovery"]["riders"]
    assert any("Refined: River-Reed Flexibility" in r and "person running the game adds another Proficiency Bonus by hand" in r for r in reed_riders)
    for riders in (blood_riders, reed_riders):
        assert all("Perfected" not in rider for rider in riders)


# ---------------------------------------------------------------- retyped rider blocks (RIDERTYPE1A/1B)
# One row per rider kind the general typed blocks carry (Bible rider text retyped for Thrum of the Grave and
# Gentle Knife, plus RIDERTYPE1B's Darklands Cry, Hammer Rebuke and Fourfold Formation). Each row names one
# ability id that carries the rider, the action that applies it, the effect to observe and its expected value.
# Uses the Thrum of the Grave fight fixture (tests/thrum_grave_support.py) and, for the 1B rows, the persisted
# table fixture (tests/auto_worker1_support.py); no browser, no live server. Every observe also takes the
# row's own tmp_path directory, which only the persisted-table rows use.
# The rows read compiled rider rows from the private typed authority (reviewed_final.d/riders_c8.json) and
# assert the printed Bible wording, which the public mirror scrambles. They live in
# tests/test_rw191_generated_riders.py, the private file for printed rules text.
GENTLE_KNIFE = "tianxia.tradition.spirit.mercy_flayer.feature.gentle_knife"
EARTH_BEATS_ONCE = "tianxia.tradition.spirit.thrum_of_the_grave.feature.the_earth_beats_once"
EDICT_OF_PERFECT_WITNESS = "tianxia.tradition.spirit.choir_of_the_unopened_eye.feature.edict_of_perfect_witness"
PRIVATE_AUTHORITY = ROOT / "authority/typed_mechanics/reviewed_final.d"


def _take_the_edge(ability, action, tmp_path=None):
    engine = thrum_fight([ability], ally_ids=[MIND_SPIKE], foe_at=(5, 6))
    me, ally = engine.state.actors[ME], engine.state.actors[ALLY]
    hp_before = me.current_hp
    use(engine, action, target=ALLY)
    return me, ally, hp_before


def _take_the_edge_temp_hp(ability, action, tmp_path=None):
    # Bible (03_spirit_awakening_traditions.md:2586): Temporary Hit Points equal to Proficiency Bonus + Wisdom modifier.
    _, ally, _ = _take_the_edge(ability, action, tmp_path)
    return ally.temporary_hp


def _take_the_edge_save_advantage(ability, action, tmp_path=None):
    # Bible (:2586): Advantage on the next save against Frightened (Spiritual Pressure is NEEDS-SYSTEM: no key yet).
    me, ally, _ = _take_the_edge(ability, action, tmp_path)
    edge = held(ally, "condition:typed.save_against")
    assert len(edge) == 1
    # The printed window is the user's next turn ("your"), not the target's: END_OF_SOURCE_TURN_AT.
    assert edge[0].expires_on == f"END_OF_SOURCE_TURN_AT:{me.turns_started + 1}"
    rule = edge[0].data["rule"]["save_against"]
    return rule["against"], rule["next"]


def _take_the_edge_self_damage(ability, action, tmp_path=None):
    # Bible (:2592): Psychic damage equal to Proficiency Bonus, taken after the chosen result resolves.
    me, _, hp_before = _take_the_edge(ability, action, tmp_path)
    return hp_before - me.current_hp


def _earth_beats(ability, action, dc, d20):
    assert ability in TG_ALL
    engine = thrum_fight(TG_ALL, dc=dc, foe_at=(5, 6))
    foe = engine.state.actors[FOE]
    # 200 HP survives 12d10 so the save's follow-up rules stay observable.
    foe.maximum_hp = 500
    foe.current_hp = 200
    mark_resonance(engine, FOE)  # the printed requirement (Bloodied or Resonance Marked)
    fixed_d20(engine, d20)
    use(engine, action, target=FOE)
    return engine, foe


def _earth_beats_prone(ability, action, tmp_path=None):
    # Bible: Failed Save: ... and is knocked Prone.
    _, foe = _earth_beats(ability, action, 40, 2)  # a save DC no d20 can meet
    assert foe.current_hp < 200
    return bool(held(foe, "condition:typed.prone"))


def _earth_beats_healing_lock(ability, action, tmp_path=None):
    # Bible: Failed Save blocks Hit Point regain through the target's next turn.
    engine, foe = _earth_beats(ability, action, 40, 2)
    hurt = foe.current_hp
    heal(engine, FOE, 20)
    return foe.current_hp - hurt


def _earth_beats_halving(ability, action, tmp_path=None):
    # Bible: Successful Save halves the damage and the next healing, and does not knock Prone.
    engine, foe = _earth_beats(ability, action, -40, 20)  # a save DC every d20 beats
    assert foe.current_hp < 200
    assert not held(foe, "condition:typed.prone")
    hurt = foe.current_hp
    heal(engine, FOE, 20)
    return foe.current_hp - hurt


def _edict_perfect_witness(ability, action, tmp_path=None):
    # Bible (03_spirit_awakening_traditions.md:2509, CL18 Edict of Perfect Witness): "For up to 1 minute,
    # subject to repeated saves, the target is under Perfect Witness." The printed requirement (Witness Note
    # and Resonance Mark) is met directly, as _earth_beats meets its Resonance Mark requirement.
    engine = thrum_fight([ability], dc=40, foe_at=(5, 6))  # a save DC no d20 can meet
    foe = engine.state.actors[FOE]
    engine._apply_condition(foe, typed_executor.mark_condition_id("Witness Note", ME), "test", ME,
                            expires_on="UNTIL_REMOVED")
    mark_resonance(engine, FOE)
    use(engine, action, target=FOE)
    witness = held(foe, "condition:typed.perfect_witness")
    assert len(witness) == 1
    repeat = witness[0].data["repeat_save"]
    return (True, repeat["ability"], repeat["when"])


DARKLANDS_CRY = "tianxia.talent.warleader.core_shouts_morale_miracles#darklands_cry"
HAMMER_REBUKE = "tianxia.talent.blacksmith.hammer_rebuke_flaw_quench"
FOURFOLD = "tianxia.subpath.qi.banner_cultivator.feature.fourfold_formation"
# The reviewed Officer's Command option order: Best fit, Reposition, Seize the Opening, Brace, Rise,
# Remember Courage, Shift the Standard.
_ORDER_INDEX = {name: index for index, name in enumerate(
    ("Best fit", "Reposition", "Seize the Opening", "Brace", "Rise", "Remember Courage", "Shift the Standard"))}


def _hammer_rebuke_save(ability):
    mechanics = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]
    return next(effect for effect in mechanics[ability]["effects"] if effect["type"] == "save")


def _darklands_exhaustion_level(ability, action, tmp_path):
    # Bible (78_warleader.md:93): on a failed Constitution save, 1 level of Exhaustion. Four prepared
    # levels give the target -8 on saves, so its save fails whatever the d20 shows.
    four_levels = {"type": "exhaustion", "amount": 4, "applies_to": "target"}
    c, t, m = aw1.fight(tmp_path, [ability], prepare=[four_levels], prepare_target="ANY_CREATURE",
                        right_score=1)
    aw1.settle(lambda answers: aw1.act(t, m, "Prepare", answers, target_id=aw1.RIGHT))
    assert _exhaustion_level(aw1.reload(c, m).state.actors[aw1.RIGHT]) == 4
    aw1.settle(lambda answers: aw1.act(t, m, action, answers))
    return _exhaustion_level(aw1.reload(c, m).state.actors[aw1.RIGHT])


def _hammer_rebuke_success_no_oa(ability, action, tmp_path):
    # Bible (10_blacksmith.md:65) prints the no-opportunity-attack result on a failed save only.
    # A save DC of 1 and a +5 Constitution save make the save succeed every time.
    c, t, m = aw1.fight(tmp_path, prepare=[_hammer_rebuke_save(ability)], prepare_target="HOSTILE_ENTITY",
                        left_save_dc=1, right_score=20)
    aw1.settle(lambda answers: aw1.act(t, m, "Prepare", answers, target_id=aw1.RIGHT))
    target = aw1.reload(c, m).state.actors[aw1.RIGHT]
    return any(condition.condition_id.endswith(".no_opportunity_attacks")
               for condition in target.conditions.values())


def _fourfold_brace_save_advantage(ability, action, tmp_path):
    # Bible (02_qi_cultivation_subpaths.md:2327): Brace gives Advantage on the ally's next saving throw.
    c, t, m = aw1.fight(tmp_path, [ability], ally={}, reaction_ask=False,
                        reaction_options={ability: _ORDER_INDEX[action]})
    aw1.turn(t, m, aw1.ALLY)
    ally = aw1.reload(c, m).state.actors[aw1.ALLY]
    row = next(condition for condition in ally.conditions.values()
               if condition.condition_id.endswith(".save_against"))
    return row.data["rule"]["save_against"]["mode"]


def _fourfold_rise_prone(ability, action, tmp_path):
    # Bible (02_qi_cultivation_subpaths.md:2328): Rise stands a Prone ally up.
    prone = {"type": "condition", "condition": "prone", "applies_to": "target"}
    c, t, m = aw1.fight(tmp_path, [ability], ally={}, prepare=[prone], prepare_target="ANY_CREATURE",
                        reaction_ask=False, reaction_options={ability: _ORDER_INDEX[action]})
    aw1.settle(lambda answers: aw1.act(t, m, "Prepare", answers, target_id=aw1.ALLY))
    assert any(condition.condition_id.endswith(".prone")
               for condition in aw1.reload(c, m).state.actors[aw1.ALLY].conditions.values())
    aw1.turn(t, m, aw1.ALLY)
    return any(condition.condition_id.endswith(".prone")
               for condition in aw1.reload(c, m).state.actors[aw1.ALLY].conditions.values())


RETYPED_RIDERS = [
    ("temporary Hit Points", GENTLE_KNIFE, "Gentle Knife: Take the Edge", _take_the_edge_temp_hp, 10),  # PB 6 + WIS 4
    ("save Advantage", GENTLE_KNIFE, "Gentle Knife: Take the Edge", _take_the_edge_save_advantage, (["frightened"], True)),
    ("self damage", GENTLE_KNIFE, "Gentle Knife: Take the Edge", _take_the_edge_self_damage, 6),  # Proficiency Bonus
    ("Prone on a failed save", EARTH_BEATS_ONCE, "The Earth Beats Once: Necrotic", _earth_beats_prone, True),
    ("healing lock", EARTH_BEATS_ONCE, "The Earth Beats Once: Necrotic", _earth_beats_healing_lock, 0),
    ("halving", EARTH_BEATS_ONCE, "The Earth Beats Once: Psychic", _earth_beats_halving, 10),  # 20 halved
    ("Perfect Witness condition and repeated saves (RIDERRET11 CL18)", EDICT_OF_PERFECT_WITNESS,
     "Edict of Perfect Witness", _edict_perfect_witness, (True, "CHA", "end")),
    ("exhaustion level", DARKLANDS_CRY, "Darklands Cry", _darklands_exhaustion_level, 5),  # 4 prepared levels + 1
    ("opportunity-attack denial on a successful save", HAMMER_REBUKE, "Hammer Rebuke", _hammer_rebuke_success_no_oa, False),
    ("order grants save Advantage", FOURFOLD, "Brace", _fourfold_brace_save_advantage, "ADVANTAGE"),
    ("order grants standing up", FOURFOLD, "Rise", _fourfold_rise_prone, False),
]


@pytest.mark.skipif(not PRIVATE_AUTHORITY.exists(), reason="the public mirror ships no reviewed_final.d")
def test_retyped_rider_blocks_do_what_the_bible_prints(tmp_path):
    for index, (rider, ability, action, observe, expected) in enumerate(RETYPED_RIDERS):
        case = tmp_path / f"row-{index}"
        case.mkdir()
        assert observe(ability, action, case) == expected, rider
