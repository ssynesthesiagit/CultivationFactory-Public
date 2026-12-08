"""Printed conditions land through the general condition block (CONDTYPE1).

The Jester's Flustered and the Dreams sphere's Drowsy used to be typed as one-off
effect types (flustered, drowsy) that no live block ran. They are now ordinary
"condition" rows naming a condition declared once in
combat/rules/typed_conditions.json. This test reads the printed definition from
the pinned Bible, takes the retyped row from the reviewed authority, applies it
through the table, and checks the printed penalty and duration.

Public-safe and synthetic: it uses only the engine and the public Bible text.
"""

import json
from pathlib import Path

from combat import typed_executor
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, EconomyKind

ROOT = Path(__file__).resolve().parents[1]
BIBLE = ROOT / "authority" / "bible" / "02_aspects_of_the_dao"
AUTHORITY = ROOT / "authority" / "typed_mechanics" / "reviewed_final.d"


def bible_line(filename: str, needle: str) -> str:
    """The one printed line of a condition's own definition."""
    lines = [line for line in (BIBLE / filename).read_text(encoding="utf-8").splitlines()
             if needle in line]
    assert len(lines) == 1, (needle, lines)
    return lines[0]


def retyped_row(filename: str, condition: str) -> dict:
    """The first general condition row for a named condition in the reviewed authority."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "condition" and node.get("condition") == condition:
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads((AUTHORITY / filename).read_text(encoding="utf-8")))
    assert found, f"no general condition row for {condition} in {filename}"
    return found[0]


def held(target, condition_id: str):
    return next((c for c in target.conditions.values() if c.condition_id == condition_id), None)


def run(typed: dict, seed: str):
    """Execute one typed action against its target; return (engine, source id, target)."""
    engine = Gate2Engine(ROOT, match_seed=seed)
    actor = engine.state.actors[engine.state.current_actor_id]
    action = ActionDefinition(source_definition_id="action:typed.test", display_name="Typed test",
                              owner_id=actor.entity_id, economy=EconomyKind.ACTION, resolution_kind="TYPED",
                              target_kind="HOSTILE_ENTITY", range_ft=500, parameters={"typed": typed})
    engine.action_catalog[action.source_definition_id] = action
    actor.action_ids = (*actor.action_ids, action.source_definition_id)
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    target = engine.state.actors[candidate.target_ids[0]]
    intent = ActionIntent(intent_id="test:cond", decision_id=candidate.decision_id,
                          candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                          actor_id=candidate.actor_id, target_ids=candidate.target_ids,
                          destination=candidate.destination)
    engine.execute_intent(intent)
    return engine, actor.entity_id, target


def test_flustered_row_lands_no_reactions_and_ends_at_the_printed_time():
    printed = bible_line("41_jester.md", "**Flustered:**")
    assert "cannot take Reactions" in printed
    assert "until the start of your next turn" in printed
    row = retyped_row("review_sw-jester.json", "flustered")
    engine, source_id, target = run({"effects": [row], "numbers": {"pb": 4}, "duration": {"kind": "instant"}},
                                    "COND-TYPE-FLUSTERED")
    condition = held(target, "condition:typed.flustered")
    assert condition is not None
    # The printed time is the applier's next turn, not the affected creature's.
    assert condition.expires_on == "START_OF_SOURCE_NEXT_TURN"
    assert any(rule.get("no_reactions") for rule in typed_executor.condition_rules(target))
    assert target.reaction_available is False
    engine._expire_for_checkpoint("START_OF_TURN", source_id)
    assert held(target, "condition:typed.flustered") is None


def test_drowsy_row_lands_its_printed_penalties_and_ends_at_the_printed_time():
    printed = bible_line("19_dreams.md", "**Drowsy:**")
    assert "cannot take Reactions" in printed
    assert "Speed reduced by 10 feet" in printed
    assert "Perception check or Concentration save" in printed
    assert "until the start of your next turn" in printed
    row = retyped_row("riders_c5.json", "drowsy")
    engine = Gate2Engine(ROOT, match_seed="COND-TYPE-DROWSY")
    actor = engine.state.actors[engine.state.current_actor_id]
    action = ActionDefinition(source_definition_id="action:typed.test", display_name="Typed test",
                              owner_id=actor.entity_id, economy=EconomyKind.ACTION, resolution_kind="TYPED",
                              target_kind="HOSTILE_ENTITY", range_ft=500,
                              parameters={"typed": {"effects": [row], "numbers": {"pb": 4},
                                                    "duration": {"kind": "instant"}}})
    engine.action_catalog[action.source_definition_id] = action
    actor.action_ids = (*actor.action_ids, action.source_definition_id)
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    target = engine.state.actors[candidate.target_ids[0]]
    speed_before = engine._effective_speed(target)
    engine.execute_intent(ActionIntent(
        intent_id="test:cond", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
        state_version=candidate.state_version, actor_id=candidate.actor_id,
        target_ids=candidate.target_ids, destination=candidate.destination))
    condition = held(target, "condition:typed.drowsy")
    assert condition is not None
    assert condition.expires_on == "START_OF_SOURCE_NEXT_TURN"
    rules = typed_executor.condition_rules(target)
    assert any(rule.get("no_reactions") for rule in rules)
    assert any((rule.get("check_mode") or {}).get("Perception") == "DISADVANTAGE" for rule in rules)
    assert any(rule.get("concentration_mode") == "DISADVANTAGE" for rule in rules)
    assert target.reaction_available is False
    assert engine._effective_speed(target) == speed_before - 10
    engine._expire_for_checkpoint("START_OF_TURN", actor.entity_id)
    assert held(target, "condition:typed.drowsy") is None
