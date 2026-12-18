"""Typed numbers in the built authority reach every consumer.

The typed record (built from the Bible text or a reviewed final) is the one
source for: the hover text (rules_text.json), the Factory table's hit_ac
block (combat/rules/feature_blocks.json reads "typed" numbers,
combat/typed_numbers.py), a real fight, and the portable runtime's Qi Armor
parameters.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from tests.h1_support import sheet

ROOT = Path(__file__).resolve().parents[1]
AUTHORITY = ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
RULES_TEXT = ROOT / "authority/typed_mechanics/rules_text.json"
FEATURE_BLOCKS = ROOT / "combat/rules/feature_blocks.json"
QI_ARMOR = "tianxia.path.qi_cultivation.feature.qi_armor"
INK_LASH = "INK_BASE_INK_LASH"
DEFENDER, ATTACKER = "actor:factory.qa5-defender", "actor:factory.qa5-attacker"
QI = "resource:core.qi"
MELD = "TAL_DARK_MELD"


@pytest.fixture(scope="module")
def authority() -> dict:
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))


def _reaction_row(bundle: dict) -> dict:
    return next(row for row in bundle["typed_reactions"] if row.get("feature_id") == QI_ARMOR and row.get("block") == "hit_ac")


# ------------------------------------------------------------------------------------------------ the typed number, end to end
def test_hover_text_shows_the_number():
    text = json.loads(RULES_TEXT.read_text(encoding="utf-8"))[QI_ARMOR]
    # Bible: Cultivator's Handbook, Qi Armor -- the Bible's own print carries the
    # number. Assert the transform-invariant payload (the AC number and
    # the cost numbers), read from the record the game shows, not a copied sentence.
    shown_ac = re.search(r"\+(\d+) AC", text)
    assert shown_ac and shown_ac.group(1) == "5"
    assert "+3 AC" not in text and "2 Qi" in text and "CL 10" in text


def test_the_typed_record_carries_the_number(authority):
    record = authority["mechanics"][QI_ARMOR]
    [effect] = [effect for effect in record["effects"] if effect["type"] == "ac_bonus"]
    assert effect["flat"] == 5 and effect["evidence"].startswith("Gain +5 AC") and effect["applies_to"] == "self"
    assert effect["duration"] == "until_start_of_next_turn" and record["activation"]["economy"] == "reaction"
    assert record["cost"] == [[{"resource": "qi", "amount": 2, "amount_formula": None}]]  # cost unchanged


def test_meld_retypes_to_action_and_strikes_rapid_meld(authority):
    texts = json.loads(RULES_TEXT.read_text(encoding="utf-8"))
    text = texts[MELD]
    action_line = next((line for line in text.splitlines() if line.startswith("Action Type:")), "")
    assert re.search(r"Action Type:\s*Action\b", action_line), action_line
    assert all(old not in text for old in ("Ritual Procedure", "10 minutes", "Rapid Meld"))
    assert authority["mechanics"][MELD]["activation"]["economy"] == "action"
    assert authority["mechanics"][MELD]["cost"] == []


@pytest.mark.parametrize("cl, cost", [(5, 2), (9, 2), (10, 1), (17, 1)])
def test_the_compiled_bundle_reaction_row_uses_the_number(cl, cost):
    bundle = compile_character(sheet([QI_ARMOR], cl=cl), actor_id=DEFENDER)
    row = _reaction_row(bundle)
    assert (row["ac"], row["cost"], row["resource_id"], row["ranged_only"]) == (5, cost, QI, True)
    assert row["name"] == "Qi Armor"


def _duel(defender_ac: int) -> Gate4ControllerEngine:
    defender = sheet([QI_ARMOR], cl=5)
    defender["ability_scores_and_statistics"]["armor_class"]["base_value"] = defender_ac
    engine = Gate4ControllerEngine(
        ROOT, match_seed="QA5-QI-ARMOR",
        typed_bundles=(compile_character(sheet([INK_LASH], cl=5), actor_id=ATTACKER), compile_character(defender, actor_id=DEFENDER)),
        roster_setup={"primary_actor_ids": [ATTACKER, DEFENDER], "team_by_actor": {ATTACKER: "team:a", DEFENDER: "team:b"},
                      "starting_positions": {ATTACKER: {"x": 2, "y": 6}, DEFENDER: {"x": 8, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ATTACKER)
    engine.state.current_actor_id = ATTACKER
    engine._system_start_turn()
    return engine


def _ink_lash(engine: Gate4ControllerEngine) -> dict:
    """The attacker's Ink Lash at the Qi Armor owner; the attack roll's event payload."""
    candidate = next(c for c in engine.legal_candidates() if c.display_name.startswith("Ink Lash") and DEFENDER in c.target_ids)
    start = len(engine.events)
    engine.execute_intent(ActionIntent(intent_id="qa5", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ATTACKER, target_ids=candidate.target_ids,
                                       destination=candidate.destination))
    return next(e for e in engine.events[start:] if e.event_type == "ATTACK_ROLLED" and e.target_ids == (DEFENDER,))


def test_a_ranged_hit_that_plus_3_would_not_stop_is_stopped_by_plus_5_before_damage():
    probe = _duel(defender_ac=10)
    rolled = _ink_lash(probe).payload
    assert 1 < rolled["natural_result"] < 20, "seed must give an ordinary roll"
    # The same roll against an AC 4 below it: a hit that +3 AC does not turn aside and +5 AC does.
    engine = _duel(defender_ac=10 + rolled["total"] - 4 - rolled["target_ac"])
    defender = engine.state.actors[DEFENDER]
    hp, qi = defender.current_hp, defender.resources[QI]
    start = len(engine.events)
    attack = _ink_lash(engine).payload
    assert attack["total"] == rolled["total"] and attack["target_ac"] == rolled["total"] - 4 and attack["provisional_hit"]
    resolved = next(e for e in engine.events[start:] if e.event_type == "REACTION_RESOLVED" and e.source_definition_id == QI_ARMOR)
    assert resolved.payload["ac_bonus"] == 5 and resolved.payload["new_ac"] == attack["target_ac"] + 5
    assert resolved.payload["hit_after_recheck"] is False
    assert defender.current_hp == hp and defender.resources[QI] == qi - 2 and not defender.reaction_available
    assert not any(e.event_type == "DAMAGE_COMMITTED" and DEFENDER in e.target_ids for e in engine.events[start:])
    assert engine._ac_modifier(defender) == 5  # until the start of its next turn


# ------------------------------------------------------------------------------------------------ guards
def test_every_typed_block_number_resolves_against_the_built_authority(authority):
    from combat.typed_numbers import typed_number
    from combat.typed_reactions import rules

    typed = [(key, field, spec) for key, spec in rules()["features"].items() if isinstance(spec, dict)
             for field, value in spec.items() if value == "typed"]
    assert (QI_ARMOR, "ac", rules()["features"][QI_ARMOR]) in typed
    for key, field, spec in typed:
        assert typed_number(authority["mechanics"].get(key), field, resource=str(spec.get("resource") or "")) is not None, (key, field)


def test_a_hand_kept_cl_price_agrees_with_the_printed_text():
    """cost_from_cl stays data in feature_blocks.json (the engine never reads a price from display text):
    it must say what the Bible prints on the Cost field, "(drops to 1 Qi at CL 10)"."""
    from combat.typed_reactions import rules

    texts = json.loads(RULES_TEXT.read_text(encoding="utf-8"))
    kept = {key: spec["cost_from_cl"] for key, spec in rules()["features"].items() if isinstance(spec, dict) and spec.get("cost_from_cl")}
    assert QI_ARMOR in kept
    for key, (cl, amount) in kept.items():
        # The printed Cost line's numbers (the dropped-to amount at its CL),
        # read from the record itself rather than a copied sentence.
        cost_line = next((line for line in texts[key].splitlines() if "Cost:" in line), "")
        assert re.search(rf"\b{int(amount)} \w+ at CL {int(cl)}\b", cost_line), (key, cl, amount, cost_line)


def test_the_portable_runtime_reads_qi_armor_from_the_typed_record(authority):
    from combat.character_runtime_adapter import CharacterCombatRuntimeAdapter

    assert CharacterCombatRuntimeAdapter._qi_armor_numbers(None) == {"cost": 2, "ac_bonus": 5}
    source = (ROOT / "combat/character_runtime_adapter.py").read_text(encoding="utf-8")
    assert '"ac_bonus": 3' not in source and "armor_bonus = " in source  # no second hand-typed copy


