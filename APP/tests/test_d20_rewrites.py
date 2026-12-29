"""Abilities that change a d20 after it is rolled (combat/d20_rewrite.py): each printed option is one row of data, and every kind
of row is used once here on a real character, from the bad roll to the roll that counts."""

import json
from pathlib import Path

import pytest

from tests.h1_support import ALLY, FOE, ME, amount, attack, duel, force_save, give, held, rewrites, script

RULES = {feature: spec["rules"] for feature, spec in json.loads(
    (Path(__file__).parents[1] / "combat/rules/feature_blocks.d/d20_rewrite.json").read_text(encoding="utf-8"))["features"].items()}
BODY, QI, SPIRIT = "tianxia.subpath.body.", "tianxia.subpath.qi.", "tianxia.tradition.spirit."
# every save bonus is +2; the DC is 16. (ability, who rolls, ability of the save, what a failure imposes, pools, dice, die that counts, total)
SAVES = [
    ("tianxia.path.body_refining.feature.indomitable_body", ME, "WIS", None, {"stamina": 3}, [3, 18], 18, 20),  # roll again
    (QI + "bloodline_cultivator.feature.ancestral_memory_unsealed", ME, "WIS", None, {"ancestral_resonance": 2}, [3, 11], 11, 17),  # and add PB
    ("insight.hard-meridian-breathing", ME, "STR", "prone", {"qi": 1}, [3, 18], 18, 20),  # only against what it names
    (QI + "samsara_wheel_cultivator.feature.wheel_turns_once", ME, "DEX", None, {"qi": 3}, [3, 18], 18, 20),
    (SPIRIT + "candlemaker.feature.candle_against_the_dark", ALLY, "WIS", None, {"resonance": 2}, [3, 18], 18, 20),  # an ally's roll
    ("insight.imperial-officer-s-circulation", ALLY, "WIS", None, {"qi": 2}, [11], 11, 17),  # PB after the roll
    ("insight.legacy-will-manifestation", ME, "CHA", None, {}, [3], 3, 16),  # succeed instead
    ("tianxia.talent.fate.fortune_reversal_steal_the_auspicious_hour_reactions", ALLY, "DEX", None, {"qi": 6}, [1], 20, 22),
    (SPIRIT + "fate_reader.feature.sever_one_thread", FOE, "DEX", None, {"resonance": 10}, [19, 2, 5], 5, None),  # a foe's, after its save
]


@pytest.mark.parametrize(("ability", "roller", "save", "condition", "pools", "dice", "die", "total"), SAVES)
def test_a_bad_save_is_changed_once_and_paid_for(ability, roller, save, condition, pools, dice, die, total):
    primary = next((name.title() for name in pools if name in ("stamina", "resonance")), "Qi")
    engine = duel(ability, ally_mids=[], cl=18, primary=primary)
    for name in (ME, ALLY):
        engine.state.actors[name].current_hp = 40
    give(engine, ME, **pools)
    script(engine, dice)
    result = force_save(engine, roller, save, typed=condition is not None, condition=condition)
    (event,) = rewrites(engine)
    after = event.payload["result"]
    assert after["natural_result"] == die and (total is None or after["total"] == total)
    assert all(amount(engine, ME, pool) == 0 for pool in pools)
    assert engine.state.actors[ME].reaction_available is not bool(RULES[ability][0].get("reaction"))
    assert condition is None or (result.payload["success"] and not held(engine.state.actors[roller], "condition:prone"))


def test_a_hit_is_rolled_again_with_disadvantage_and_the_owner_moves_away():
    engine = duel(BODY + "drunken_fist.feature.empty_cup", primary="Stamina", cl=14)
    give(engine, ME, stamina=2)
    script(engine, [19, 18, 2])
    assert attack(engine, FOE, ME, bonus=1) is False
    assert rewrites(engine)[0].payload["result"]["natural_result"] == 2 and amount(engine, ME, "stamina") == 0
    assert any(event.event_type == "MOVEMENT_GRANTED" and event.actor_id == ME for event in engine.events)


def test_an_ability_leaves_the_rolls_it_does_not_name_alone():
    engine = duel("insight.hard-meridian-breathing")
    script(engine, [3])
    force_save(engine, ME, "STR")
    engine.state.actors[ME].reaction_available = False
    assert not rewrites(engine) and amount(engine, ME, "qi") == 30


def test_a_fighter_exiled_from_the_field_is_not_asked_for_a_reaction_to_its_own_roll():
    """Regression: it was asked, refused by the rules, and the whole fight stopped."""
    engine = duel(QI + "samsara_wheel_cultivator.feature.wheel_turns_once")
    give(engine, ME, qi=0)
    script(engine, [2, 3])
    force_save(engine, ME, "CHA", typed=True, on_fail=[{"type": "spatial_absence", "applies_to": "target", "expires_on": "END_OF_SOURCE_NEXT_TURN"}])
    give(engine, ME, qi=3)
    force_save(engine, ME, "DEX")
    assert held(engine.state.actors[ME], "condition:typed.spatial_absence") and not rewrites(engine) and amount(engine, ME, "qi") == 3


@pytest.mark.parametrize("resistance", [1, 20])
def test_a_reflected_save_marks_the_foe_without_hurting_the_ally_or_using_the_new_mark(resistance):
    from combat.typed_reactions import bears_mark

    engine = duel(SPIRIT + "mirror_speaker.feature.inverted_glance", ally_mids=[], primary="Resonance")
    give(engine, ME, resonance=3)
    script(engine, [12, resistance, 19])
    assert force_save(engine, ALLY, "WIS", typed=True).payload["success"]
    assert bears_mark(engine.state.actors[FOE], ME, "Reflection Trace")
    assert not any(event.event_type == "DAMAGE_COMMITTED" for event in engine.events)
