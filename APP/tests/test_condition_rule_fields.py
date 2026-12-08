"""Rule fields on a named condition, read by the general condition readers (CONDRULE1).

The printed texts come from the pinned Bible; each constant below names its line. The conditions in the tests are
synthetic (an ActorState with one ConditionInstance), so the file is public-safe and needs no owner data.
"""

from pathlib import Path

import pytest

from combat import typed_executor as te
from combat.ext import forged_exhaustion
from combat.gate2_runtime_models import ActorState, ConditionInstance, Position
from combat.typed_amounts import amount_value

BIBLE = Path(__file__).resolve().parents[1] / "authority/bible/02_aspects_of_the_dao/49_the_piercing_needle.md"
TO_THE_HILT = "For **`½ PB` rounds** (rounded up), the target **loses Resistance"  # 49_the_piercing_needle.md:57
SHADOW_STRIKE = "1 temporary level of Exhaustion** for **`½ PB` rounds"  # :110
SOUL_STRIKE = "suffers **`−2` to all saving throws** for **`PB` rounds"  # :111


def _actor(**kwargs):
    values = dict(entity_id="a", display_name="A", team_id="t", primary_combatant=True, armor_class=10,
                  maximum_hp=10, current_hp=10, position=Position(x=0, y=0), speed_ft=30,
                  movement_remaining_ft=30, initiative_bonus=0, dexterity_score=10, proficiency_bonus=2,
                  saving_throws={}, resources={}, resource_maximums={})
    values.update(kwargs)
    return ActorState(**values)


def _with_rule(actor, rule, *, instance="c", data=None, source="b", condition="condition:typed.synthetic"):
    actor.conditions[instance] = ConditionInstance(
        instance_id=instance, condition_id=condition, source_definition_id="s",
        source_actor_id=source, target_id=actor.entity_id, applied_sequence=1, data={**(data or {}), "rule": rule})
    return actor


@pytest.mark.skipif(not BIBLE.exists(), reason="the pinned Bible is not part of the public export")
def test_the_bible_lines_still_print_what_these_tests_type():
    text = BIBLE.read_text(encoding="utf-8")
    assert TO_THE_HILT in text
    assert SHADOW_STRIKE in text
    assert SOUL_STRIKE in text


def test_an_attack_and_check_penalty_lower_the_bearers_rolls():
    actor = _with_rule(_actor(), {"attack_penalty": -2, "check_penalty": -2})
    assert te.condition_attack_penalty(actor) == -2
    assert te.condition_check_penalty(actor) == -2


def test_a_save_penalty_lowers_the_bearers_saves():
    actor = _with_rule(_actor(), {"save_penalty": -2})
    assert te.condition_save_penalty(actor) == -2


def test_two_sources_of_one_condition_do_not_stack_its_rule():
    # Two Fencers' Shadow Strikes are still one Shadow Strike: Bible 49:110, "max 1 stack from this talent".
    actor = _with_rule(_actor(), {"exhaustion_level": 1}, instance="c1", source="b1")
    _with_rule(actor, {"exhaustion_level": 1}, instance="c2", source="b2")
    assert te.condition_exhaustion_level(actor) == 1
    # A different condition's rule still adds: the cap is per condition, not on the reader.
    _with_rule(actor, {"exhaustion_level": 1}, instance="c3", source="b3", condition="condition:typed.other")
    assert te.condition_exhaustion_level(actor) == 2


def test_exhaustion_as_a_condition_applies_its_level():
    actor = _with_rule(_actor(), {"exhaustion_level": 1, "speed_delta": -5})
    assert te.condition_exhaustion_level(actor) == 1
    assert forged_exhaustion._exhaustion_check_penalty(None, actor) == -2
    assert forged_exhaustion._exhaustion_attack_penalty(None, actor) == -2


def test_a_pb_rounds_duration_lasts_pb_rounds_through_the_resolver():
    numbers = {"pb": 5, "cl": 9, "key_mod": 3}
    assert amount_value("pb", numbers) == 5
    assert amount_value({"base": "pb", "divisor": 2, "round": "up"}, numbers) == 3  # ½ PB, rounded up
    assert amount_value("half_pb_up", numbers) == 3
    assert amount_value("twice_pb", {"pb": 3}) == 6
    assert amount_value("pb_key", numbers) == 8
    assert amount_value("key_mod", numbers) == 3
    assert amount_value({"base": "pb", "divisor": 2}, numbers) == 2  # ½ PB, the game's default round down
    assert te.duration_round_count("rounds", {"base": "pb", "divisor": 2, "round": "up"}, numbers) == 3
    assert te.duration_round_count("rounds", "pb", numbers) == 5
    assert te.duration_round_count("minutes", "pb", numbers) == 50


def test_a_condition_with_no_new_fields_behaves_exactly_as_today():
    actor = _with_rule(_actor(), {})
    assert te.condition_attack_penalty(actor) == 0
    assert te.condition_check_penalty(actor) == 0
    assert te.condition_save_penalty(actor) == 0
    assert te.condition_exhaustion_level(actor) == 0
    assert te.duration_round_count("rounds", 2) == 2
    assert te.duration_round_count("minutes", 1) == 10
