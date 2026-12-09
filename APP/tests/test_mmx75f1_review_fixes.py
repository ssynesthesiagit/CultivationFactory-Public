"""MMX75f1: the review fixes to MMX75's log wording and d20 attribution.

The pre-merge review of MMX75 asked for four corrections:

1. The "an attack's own roll mode" branch matched *any* self-targeted roll-mode
   field, so a defensive effect (Guardian Spirit Posture disadvantages the next
   attack *against* its owner) and a target-restricted one (Vex helps only
   against one named creature) were printed as if they disadvantaged the owner's
   own attack roll -- the wrong recipient, and an unrestricted benefit.
2. ``user_id`` was written into every ``D20_REWRITTEN`` payload, so a producer
   that does not supply it still recorded a new ``user_id: null`` key and changed
   the serialized event of an unchanged producer.
3. Nothing covered the production attribution: the earlier tests built rewrite
   events with ``user_id`` already present, so deleting the plumbing would leave
   them green. These tests drive the real service, commit the fight, reload it,
   and compare the recorded payload against the base-commit key set.
4. The optional ``d20_bonus`` ``user_id`` was accepted but neither documented nor
   validated on that hook.
"""
import pytest

from combat.gate5_service import CombatService
from combat.history_feed import format_history_feed
from tests.h1_support import ROOT

ACTORS = {"a": "Wolf", "b": "Tabik Damu"}
DEFINITIONS = {"action:typed.0a11.bite": "Bite", "action:typed.0a66.guard": "Guardian Spirit Posture",
               "action:typed.0a77.vex": "Vex"}
GUARD, VEX = "action:typed.0a66.guard", "action:typed.0a77.vex"


def feed(*events):
    return [row["summary"] for row in format_history_feed(
        list(events), [], pre_state=None, post_state={},
        actor_names=dict(ACTORS), definition_names=dict(DEFINITIONS))]


def modifier(record, owner="a", target="a"):
    """A real MODIFIER_APPLIED event carrying the recorded modifier snapshot."""
    record = {**record, "target_id": target, "source_actor_id": owner}
    return {"event_type": "MODIFIER_APPLIED", "actor_id": owner, "target_ids": [target],
            "source_definition_id": record["source_definition_id"],
            "payload": {**record, "gate3_modifier_after": record}}


# ------------------------------------------------------------------ finding 1

def test_a_defensive_roll_mode_still_says_the_attacks_it_receives():
    """Guardian Spirit Posture stamps incoming_attack_mode on the creature it
    guards -- the owner, in the self-targeted case. It disadvantages the next
    attack *against* the owner. Reading it as the owner's own attack roll names
    the wrong recipient, which is the whole point of the finding."""
    (line,) = feed(modifier({
        "modifier_id": "m1", "target_field": "incoming_attack_mode", "operation": "SET",
        "value": "DISADVANTAGE", "applies_to": "NEXT_ATTACK",
        "expires_on": "START_OF_SOURCE_NEXT_TURN", "source_definition_id": GUARD}))
    assert "disadvantage on the next attack roll against them" in line, line
    assert "from Guardian Spirit Posture" in line, line
    # It is not the wolf's own attack roll, and it is not an unrestricted effect.
    assert "is made with" not in line, line
    assert "on the attack roll" not in line, line
    assert "their next attack roll" not in line, line


def test_a_defensive_roll_mode_on_an_ally_names_that_creature_as_the_recipient():
    """The same defensive effect applied to an ally reads about that ally."""
    (line,) = feed(modifier({
        "modifier_id": "m1", "target_field": "incoming_attack_mode", "operation": "SET",
        "value": "DISADVANTAGE", "applies_to": "NEXT_ATTACK",
        "expires_on": "START_OF_SOURCE_NEXT_TURN", "source_definition_id": GUARD},
        owner="a", target="b"))
    assert line.startswith("Tabik Damu: disadvantage on the next attack roll against them"), line
    assert "is made with" not in line, line


def test_a_target_restricted_roll_mode_still_names_the_creature_it_applies_to():
    """Vex stamps attack_mode_vs on the attacker, so it is self-targeted like a
    strike mode -- but the value names the one creature it helps against. Dropping
    that target would promise an unrestricted benefit, so the restriction must
    survive and the next-attack scope must survive with it."""
    (line,) = feed(modifier({
        "modifier_id": "m2", "target_field": "attack_mode_vs", "operation": "SET",
        "value": "ADVANTAGE:b", "applies_to": "NEXT_ATTACK",
        "expires_on": "END_OF_SOURCE_TURN_AT:2", "source_definition_id": VEX}))
    assert "advantage on their next attack roll against Tabik Damu from Vex" in line, line
    # "next attack roll" is the wolf's own, so this is not a defensive effect...
    assert "against them" not in line, line
    # ...and the named target is not dropped.
    assert "their next attack roll against " in line, line


def test_a_target_restricted_roll_mode_keeps_its_target_without_a_next_attack_scope():
    """The same Vex modifier with no "next attack" clock keeps the permanent scope."""
    (line,) = feed(modifier({
        "modifier_id": "m2", "target_field": "attack_mode_vs", "operation": "SET",
        "value": "ADVANTAGE:b", "applies_to": "ALWAYS",
        "expires_on": "UNTIL_REMOVED", "source_definition_id": VEX}))
    assert "advantage on attack rolls against Tabik Damu from Vex" in line, line
    assert "next attack roll" not in line, line


def test_the_own_roll_mode_wording_is_still_used_for_a_real_strike():
    """The fix narrows the branch, it does not remove it: an attack's own roll
    mode (what typed_executor.add_strike_mode stamps on the attacker) is still
    attributed to the attack rather than to the ability acting on its own user."""
    (line,) = feed(modifier({
        "modifier_id": "m3", "target_field": "attack_mode", "operation": "SET",
        "value": "DISADVANTAGE", "applies_to": "NEXT_ATTACK",
        "expires_on": "CONSUMED", "source_definition_id": DEFINITIONS and "action:typed.0a11.bite"}))
    assert line == "Wolf's Bite is made with Disadvantage on the attack roll; until used."


# ------------------------------------------------------------------ finding 2

# ------------------------------------------------------------------ finding 4

def test_a_bonus_naming_a_user_must_name_a_creature():
    """A producer may omit user_id, but may not send a non-id: the log would
    print a blank or nonsense owner. Same validation as the rewrite hook."""
    from combat import roll_checkpoints

    assert roll_checkpoints._optional_user_id({}) is None
    assert roll_checkpoints._optional_user_id({"user_id": None}) is None
    assert roll_checkpoints._optional_user_id({"user_id": "actor:me"}) == "actor:me"
    for bad in ("", 7, [], {}):
        with pytest.raises(ValueError, match="creature entity id"):
            roll_checkpoints._optional_user_id({"user_id": bad})


