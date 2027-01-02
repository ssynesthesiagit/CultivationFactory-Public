"""Compiler rider policy: supported semantics, conservative bounds and isolation."""
from copy import deepcopy

import pytest

from combat.rider_value import estimate_rider_utility


FOE = "HOSTILE_ENTITY"
NUMBERS = {"pb": 4, "key_mod": 3, "cl": 2}


def value(*effects, target_kind=FOE, economy="action", numbers=None, **typed):
    return estimate_rider_utility({"effects": list(effects), "numbers": NUMBERS if numbers is None else numbers, **typed},
                                  target_kind=target_kind, economy=economy)


@pytest.mark.parametrize("effect,target,expected", [
    ({"type": "condition", "condition": "incapacitated"}, FOE, 8),
    ({"type": "condition", "condition": "grappled"}, FOE, 4),
    ({"type": "condition", "condition": "prone"}, FOE, 3),
    ({"type": "condition", "condition": "reaction_denied"}, FOE, 3),
    ({"type": "condition", "condition": "invisible", "applies_to": "self"}, "SELF", 3),
    ({"type": "condition", "condition": "incapacitated", "applies_to": "self"}, FOE, 0),
    ({"type": "condition", "condition": "incapacitated", "applies_to": "ally"}, FOE, 0),
    ({"type": "condition", "condition": "invisible", "applies_to": "target"}, FOE, 0),
    ({"type": "condition", "condition": "invisible", "applies_to": "ally"}, FOE, 0),
    ({"type": "condition", "condition": "invisible", "applies_to": "ally"}, "ALLY_OR_SELF", 3),
    ({"type": "condition", "condition": "invisible", "applies_to": "target"}, "SELF", 0),
    ({"type": "condition", "condition": "petrified", "applies_to": "self"}, "SELF", 0),
    ({"type": "condition", "condition": "battered"}, FOE, 0),
    ({"type": "condition", "condition": "not_a_supported_condition"}, FOE, 0),
    ({"type": "condition", "condition": "active_ability", "evidence": "You have a powerful advantage"}, "SELF", 0),
    ({"type": "condition", "condition": "incapacitated", "applies_to": "creatures_in_area"}, FOE, 0),
    ({"type": "condition", "condition": "incapacitated"}, "ANY_ENTITY", 0),
])
def test_conditions_follow_executable_rules_and_recipient_polarity(effect, target, expected):
    assert value(effect, target_kind=target) == expected


def test_condition_data_override_is_respected_without_mutation():
    effect = {"type": "condition", "condition": "incapacitated",
              "condition_data": {"rule": {"no_actions": False, "no_reactions": False}}}
    before = deepcopy(effect)
    assert value(effect) == 0
    assert effect == before
    assert value({"type": "condition", "condition": "incapacitated", "condition_data": {"suppressed": True}}) == 0


@pytest.mark.parametrize("effect,target,expected", [
    ({"roll_target": {'kind': 'attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "advantage", "on": "your next attack roll", "applies_to": "self"}, FOE, 2),
    ({"roll_target": {'kind': 'attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "disadvantage", "on": "its next attack roll", "applies_to": "target"}, FOE, 2),
    ({"roll_target": {'kind': 'incoming_attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "advantage", "on": "attack rolls against it", "applies_to": "target"}, FOE, 2),
    ({"roll_target": {'kind': 'incoming_attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "disadvantage", "on": "attack rolls against you", "applies_to": "self"}, "SELF", 2),
    ({"roll_target": {'kind': 'attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "advantage", "on": "its next attack roll", "applies_to": "target"}, FOE, 0),
    ({"roll_target": {'kind': 'incoming_attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "disadvantage", "on": "attack rolls against it", "applies_to": "target"}, FOE, 0),
    ({"roll_target": {'kind': 'attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "disadvantage", "on": "its next attack roll", "applies_to": "ally"}, "ALLY_OR_SELF", 0),
    ({"roll_target": {'kind': 'save', 'next': True, 'against': [], 'abilities': ['DEX'], 'preview': {'kind': 'save', 'group': 'the next dexterity saving throw'}, 'inside': {'saves': ['DEX']}}, "type": "advantage", "on": "the next Dexterity saving throw", "applies_to": "self"}, "SELF", 2),
    ({"roll_target": None, "type": "advantage", "on": "saving throws", "applies_to": "self"}, "SELF", 0),
    ({"roll_target": {'kind': 'concentration', 'next': False, 'preview': {'kind': 'save', 'group': 'concentration saving throws'}}, "type": "disadvantage", "on": "Concentration saving throws", "applies_to": "target"}, FOE, 2),
    ({"roll_target": {'kind': 'check', 'checks': ['STR'], 'preview': {'kind': 'check', 'group': 'strength checks'}}, "type": "advantage", "on": "Strength checks", "applies_to": "self"}, "SELF", 1),
    ({"roll_target": None, "type": "advantage", "on": "winning the fight", "applies_to": "self"}, "SELF", 0),
])
def test_roll_modes_use_structured_selector_not_display_text(effect, target, expected):
    assert value(effect, target_kind=target) == expected
    assert value({**effect, "on": "unrelated display text"}, target_kind=target) == expected


def test_opposing_modes_for_same_recipient_and_roll_cancel():
    advantage = {"roll_target": {'kind': 'attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "advantage", "on": "your next attack roll", "applies_to": "self"}
    disadvantage = {"roll_target": {'kind': 'attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "disadvantage", "on": "attack rolls", "applies_to": "self"}
    assert value(advantage, disadvantage) == value(disadvantage, advantage) == 0
    assert value(advantage, {**disadvantage, "deferred": True}) == 2
    assert value(advantage, {**disadvantage, "applies_to": "target"}) == 2


@pytest.mark.parametrize("effect,expected", [
    ({"type": "next_damage_taken_bonus", "formula": "pb", "applies_to": "target"}, 2),
    ({"type": "next_damage_taken_bonus", "amount": 1, "formula": "key_ability_modifier", "applies_to": "target"}, 2),
    ({"type": "save_bonus", "flat": 2, "abilities": ["DEX"], "applies_to": "self"}, 2),
    ({"type": "save_bonus", "amount": 1, "against": ["frightened"], "applies_to": "self"}, 1),
    ({"type": "save_bonus", "formula": "pb", "applies_to": "self"}, 0),
    ({"type": "save_bonus", "flat": 2, "applies_to": "target"}, 0),
    ({"roll_target": None, "type": "attack_modifier", "flat": 100, "applies_to": "self"}, 0),
    ({"type": "next_hit", "flat": 100, "applies_to": "self"}, 0),
])
def test_supported_future_bonuses_do_not_invent_generic_bonus_handlers(effect, expected):
    assert value(effect) == expected


@pytest.mark.parametrize("effect,expected", [
    ({"type": "forced_movement", "distance_ft": 10}, 2),
    ({"type": "forced_movement", "distance_ft": 10000}, 4),
    ({"type": "forced_movement", "distance_ft": 10, "applies_to": "self"}, 0),
    ({"type": "movement", "distance_ft": 20, "applies_to": "self"}, 2),
    ({"type": "movement", "distance_ft": "half_speed", "applies_to": "self"}, 1),
    ({"type": "movement", "distance_ft": 0, "no_opportunity_attacks": True}, 1),
    ({"type": "movement", "distance_ft": 0}, 0),
    ({"type": "movement", "distance_ft": -5}, 0),
    ({"type": "speed", "flat": -10, "applies_to": "target"}, 2),
    ({"type": "speed", "flat": 10, "applies_to": "self"}, 2),
    ({"type": "speed", "flat": -10, "applies_to": "self"}, 0),
    ({"type": "speed", "flat": 10, "applies_to": "target"}, 0),
    ({"type": "speed", "halved": True, "applies_to": "target"}, 4),
    ({"type": "speed", "becomes": 0, "applies_to": "target"}, 4),
    ({"type": "speed", "becomes": 10, "applies_to": "target"}, 0),
    ({"type": "teleport", "distance_ft": 60, "applies_to": "self"}, 0),
    ({"type": "movement", "mode": "teleport", "distance_ft": 60}, 0),
])
def test_movement_is_a_bounded_opportunity_without_assuming_a_tactical_destination(effect, expected):
    assert value(effect) == expected


@pytest.mark.parametrize("amount", [
    {"flat": 1}, {"flat": 10000}, {"flat": -2},
    {"formula": "pb"}, {"formula": "half_pb"},
    {"formula": "key_ability_modifier"}, {"formula": "cl"},
    {"formula": "half_trigger_damage"}, {"formula": "text:some undefined amount"},
    {"dice": {"count": 1, "sides": 4}},
    {"dice": {"count_formula": "pb", "sides": 4}},
    {"dice_by_cl": [[1, 4, 1, 4], [5, 10, 2, 4]]},
])
def test_resource_recovery_earns_nothing_because_capacity_is_not_projected(amount):
    """Refilling a pool that is already full recovers nothing. This hint is compiled
    without the caster's remaining supply, and the controller adds it unchecked, so a
    published refill would outrank a useful alternative while wasting its action. The
    family returns with the state-aware projection in the next lock round."""
    gain = {"type": "gain_resource", "resource_id": "resource:core.qi", "applies_to": "self", **amount}
    assert value(gain) == 0
    assert value({"type": "save", "ability": "CON", "on_fail": [gain]}) == 0
    assert value({"type": "attack", "on_hit": [gain]}) == 0
    assert value(gain, {"type": "condition", "condition": "incapacitated", "applies_to": "target"}) == 8


def test_reaction_setup_discount_is_only_option_value():
    effect = {"type": "prepare_attack"}
    assert value(effect, economy="action") == 1
    assert value(effect, economy="bonus_action") == 2
    assert value(effect, {"type": "attack", "deferred": True,
                          "on_hit": [{"type": "damage", "dice": {"count": 100, "sides": 100}}]}, economy="action") == 1
    assert value({"type": "reaction_setup", "effects": [{"type": "condition", "condition": "incapacitated"}]}) == 0


def test_exclusive_save_branches_are_averaged_not_added():
    condition = {"type": "condition", "condition": "incapacitated"}
    push = {"type": "forced_movement", "distance_ft": 10, "applies_to": "target"}
    assert value({"type": "save", "ability": "CON", "on_fail": [condition]}) == 4
    assert value({"type": "save", "ability": "CON", "on_fail": [condition], "on_success": [condition]}) == 8
    assert value({"type": "save", "ability": "CON", "on_fail": [condition], "on_success": [push]}) == 5


def test_nested_attack_save_admission_and_parent_recipient_are_preserved():
    condition = {"type": "condition", "condition": "incapacitated"}
    save = {"type": "save", "ability": "CON", "on_fail": [condition]}
    assert value({"type": "attack", "on_hit": [save]}) == 2
    assert value({**save, "ability": "STR_OR_DEX"}) == 4
    assert value({**save, "applies_to": "self"}) == 0
    assert value({"type": "if_marked", "mark": "arbitrary typed mark", "effects": [condition]}) == 4
    assert value({"type": "if_marked", "mark": "arbitrary typed mark", "applies_to": "self", "effects": [condition]}) == 0
    assert value({"type": "if_marked", "effects": [condition]}) == 0


def test_known_empty_enemy_scopes_do_not_create_future_opportunities():
    condition = {"type": "condition", "condition": "incapacitated", "applies_to": "enemies_in_area"}
    assert value(condition, target_kind="ALLY_OR_SELF") == 0
    assert value(condition, target_kind="SELF") == 0
    assert value(condition, target_kind="SELF", area={"size_ft": 10, "shape": "sphere"}) == 8
    mark = {"type": "next_damage_taken_bonus", "formula": "pb", "applies_to": "target"}
    assert value({"type": "attack", "on_hit": [mark]}, target_kind="SELF") == 0
    assert value({"type": "save", "ability": "CON", "on_fail": [mark]}, target_kind="SELF") == 0
    assert value({"type": "save", "ability": "CON", "applies_to": "self", "on_fail": [mark]}, target_kind="SELF") == 0
    # An explicitly self-targeted save is admitted, and its supported benefit is worth
    # 2 points of opportunity value, halved again by the branch it sits in.
    bonus = {"type": "save_bonus", "flat": 2, "applies_to": "self"}
    assert value({"type": "save", "ability": "CON", "applies_to": "self", "on_fail": [bonus]},
                 target_kind="SELF") == 1
    assert value({"type": "save", "ability": "CON", "on_fail": [bonus]}, target_kind="SELF") == 0


def test_known_level_limits_and_unresolved_menu_alternatives_do_not_leak():
    condition = {"type": "condition", "condition": "incapacitated"}
    assert value({**condition, "min_cl": 3}) == 0
    assert value({**condition, "max_cl": 1}) == 0
    assert value({**condition, "min_cl": 2, "max_cl": 2}) == 8
    push = {"type": "forced_movement", "distance_ft": 20, "applies_to": "target"}
    assert value({"type": "menu", "id": "choices", "count": 1, "options": ["A", "B"]},
                 {**condition, "menu": "choices", "option": "A"},
                 {**push, "menu": "choices", "option": "B"}) == 0


def test_repeat_counts_and_duplicate_effects_never_multiply_value():
    condition = {"type": "condition", "condition": "incapacitated"}
    assert value(condition) == value(condition, deepcopy(condition), {**condition, "source_modifier": "different", "evidence": "different"}) == 8
    one = {"type": "attack", "count": 1, "on_hit": [condition]}
    many = {**one, "count": 10000, "count_by_cl": [[1, 20, 10000]]}
    assert value(one) == value(many) == 4


def test_a_weakness_that_lasts_a_minute_is_worth_more_than_one_for_a_turn():
    """Silenced, a state, an ongoing effect, a mark or a lower AC: each counts, twice when it stays and halfway with a save each turn."""
    turn, minute, saved = {"duration": "until_end_of_its_next_turn"}, {"duration": "one_minute"}, {"duration": "one_minute", "repeat_save": {"ability": "CON", "when": "end"}}
    aimed = {"applies_to": "target"}
    for row, points in (({"type": "condition", "condition": "silenced"}, 3), ({"type": "state", "name": "Dry", "rule": {"healing_denied": True}}, 3),
                        ({"type": "ongoing", "condition": "rot", "rule": {"no_cp_regain": True}}, 2), ({"type": "mark", "mark": "Seed"}, 2),
                        ({"type": "ac_bonus", "flat": -2}, 2), ({"type": "healing_reduction", "amount": "half"}, 2)):
        assert [value({**row, **aimed, **clock}) for clock in (turn, saved, minute)] == [points, int(points * 1.5), 2 * points], row
    assert value({"type": "ac_bonus", "flat": 2, **aimed, **minute}) == 0
    assert value({"type": "choose_effects", "options": [{"label": "a", "effects": [{"type": "condition", "condition": "silenced", **aimed}]}, {"label": "b", "effects": []}]}) == 3


def test_unknown_manual_and_deferred_containers_do_not_leak_child_value():
    condition = {"type": "condition", "condition": "incapacitated"}
    for kind in ("unknown", "rider", "on_success", "zone", "attack_modifier_setting"):
        assert value({"type": kind, "effects": [condition], "on_hit": [condition], "on_fail": [condition]}) == 0
    assert value({"type": "save", "deferred": True, "on_fail": [condition]}) == 0
    assert value({"type": "gain_resource", "resource_id": "resource:core.qi", "flat": 99, "deferred": True}) == 0


def test_immediate_support_and_deferred_extra_damage_are_not_rider_credit():
    for kind in ("damage", "extra_damage", "destructive_blast_damage", "healing", "temp_hp"):
        for deferred in (True, False):
            assert value({"type": kind, "deferred": deferred, "flat": 100,
                          "formula": "pb", "dice": {"count": 50, "sides": 100},
                          "evidence": "Add this bonus when you hit with an attack"}) == 0
