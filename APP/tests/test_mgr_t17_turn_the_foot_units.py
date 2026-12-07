"""MGR-T17 Turn the Foot Opportunity-Attack choice: data-free regression checks.

Most of these run on the public route, with no typed authority and no fight. The Prone distance and Speed rows at the end
run through a real Flowing Response fight (the same helper as test_mgr_t17_turn_the_foot.py). They pin:

* the one seam that says an attack is an Opportunity Attack while it is rolled is the documented accessor
  combat/typed_reactions.current_opportunity_attacker, and the plug-in does not read the private provenance marker;
* the condition the Opportunity-Attack choice creates has a tooltip that says what it does.
"""

from types import SimpleNamespace

import pytest

from combat import typed_executor, typed_reactions
from combat.ext import generated_status_text
from combat.ext import opportunity_attack_mode as plugin
from tests.h1_support import FOE as H1_FOE
from tests.test_auto_wenxue import ME, _bundle
from tests.test_auto_wenxue import _engine as _wenxue_engine
from tests.test_auto21_weapons import FOE, conditions, reload
from tests.test_mgr_t17_turn_the_foot import (OA_CONDITION, PRONE, SLOW, _turn_the_foot,
                                             synthetic_response_authority)  # noqa: F401 -- pytest fixture

ACTOR = "entity:striker"


def _engine(**attrs):
    return SimpleNamespace(**attrs)


def test_accessor_reads_the_rolling_attack_marker_only():
    # The attack-completion provenance names the same creature, but it is not the rolling-attack marker.
    provenance_only = _engine(_opportunity_attack_provenance=(ACTOR, "entity:foe", "movement", "src"))
    assert typed_reactions.current_opportunity_attacker(provenance_only) is None
    assert plugin._in_opportunity_attack_window(provenance_only, ACTOR) is False

    rolling = _engine(_typed_oa_attacker=ACTOR)
    assert typed_reactions.current_opportunity_attacker(rolling) == ACTOR
    assert plugin._in_opportunity_attack_window(rolling, ACTOR) is True
    assert plugin._in_opportunity_attack_window(rolling, "entity:other") is False


def test_plugin_window_is_false_without_an_actor():
    assert plugin._in_opportunity_attack_window(_engine(_typed_oa_attacker=None), None) is False


def test_tooltip_says_what_the_opportunity_attack_condition_does():
    row = {"condition_id": "condition:typed.opportunity_attack_mode", "source_definition_id": None}
    data = {"rule": {"opportunity_attack_mode": {"mode": "DISADVANTAGE", "next": True}}}
    engine = _engine(action_catalog={}, state=SimpleNamespace(actors={}))
    reading = generated_status_text.describe(engine, None, row, data)
    assert reading is not None, "the Opportunity-Attack condition has no tooltip"
    assert reading["text"].startswith("Disadvantage on its next Opportunity Attack"), reading["text"]
    assert "uses this up when it is rolled" in reading["text"]

    every = {"rule": {"opportunity_attack_mode": {"mode": "ADVANTAGE", "next": False}}}
    assert generated_status_text.describe(engine, None, row, every)["text"].startswith("Advantage on each Opportunity Attack")


# Review F2R1: the Opportunity-Attack branch of block_advantage must not take other "opportunity attack" wording.
OA_CONDITION = "condition:typed.opportunity_attack_mode"


def _block(engine, actor_id, target_id, effect):
    """Run typed_executor.block_advantage for one printed row, as the executor does for a failed save's effect."""
    action = next(iter(engine.action_catalog.values()))
    actor, target = engine.state.actors[actor_id], engine.state.actors[target_id]
    ctx = typed_executor.Context(engine, actor, action, None, {"numbers": {"pb": 4, "save_dc": 15}}, [target], target, {})
    typed_executor.block_advantage(ctx, effect)


def _oa_conditions(actor):
    return [held for held in actor.conditions.values() if held.condition_id == OA_CONDITION]


def test_opportunity_attacks_made_against_you_do_not_give_you_the_oa_condition():
    # "opportunity attacks against you have Disadvantage" (Monkey Style, Shi, Life rows): the holder is attacked, so the
    # condition must not appear on the holder as "its next Opportunity Attack it makes".
    engine = _wenxue_engine(_bundle())
    me = engine.state.actors[ME]
    _block(engine, ME, ME, {"roll_target": None, "type": "disadvantage", "applies_to": "self", "expires_on": "UNTIL_REMOVED",
                            "on": "opportunity attacks against you"})
    assert _oa_conditions(me) == [], "an Opportunity Attack made against the holder got the holder's own OA choice"
    assert _oa_conditions(engine.state.actors[H1_FOE]) == []


def test_the_turn_the_foot_wording_still_gives_the_creature_the_oa_condition():
    engine = _wenxue_engine(_bundle())
    me = engine.state.actors[ME]
    _block(engine, H1_FOE, ME, {"roll_target": {'kind': 'opportunity_attack', 'next': True}, "type": "disadvantage", "applies_to": "target", "on": "the next Opportunity Attack it makes",
                            "expires_on": "START_OF_TARGET_NEXT_TURN"})
    assert [held.data["rule"]["opportunity_attack_mode"] for held in _oa_conditions(me)] == [{"mode": "DISADVANTAGE", "next": True}]


# Printed Prone clause: "if it moved at least 10 feet immediately before triggering Flowing Response".
# Replaces the old branch_effects unit check (deleted with combat/ext/bodyb_choices.py): the same rule now runs
# through a real Flowing Response success and a real failed save. Squares are 5 ft, so the fixtures are 0, 5, 10, 15 ft.
@pytest.mark.parametrize("squares,prone", [(0, False), (1, False), (2, True), (3, True)])
def test_turn_the_foot_prone_needs_ten_feet_of_movement(tmp_path, monkeypatch, squares, prone):
    _, _, mid, _ = _turn_the_foot(tmp_path, monkeypatch, PRONE, squares=squares)
    held = conditions(tmp_path, mid, FOE)
    assert ("condition:typed.prone" in held) is prone, f"{squares * 5} feet moved"
    assert OA_CONDITION not in held


def test_turn_the_foot_speed_choice_does_not_depend_on_movement(tmp_path, monkeypatch):
    _, _, mid, speed_before = _turn_the_foot(tmp_path, monkeypatch, SLOW, squares=0)
    engine = reload(tmp_path, mid)
    assert engine._effective_speed(engine.state.actors[FOE]) == speed_before - 10, "the Speed choice needs no movement"
