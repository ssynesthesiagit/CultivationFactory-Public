"""Printed conditions land through the general condition block (CONDTYPE1).

The Jester's Flustered and the Dreams sphere's Drowsy used to be typed as one-off
effect types (flustered, drowsy) that no live block ran. They are now ordinary
"condition" rows naming a condition declared once in
combat/rules/typed_conditions.json. This test reads the printed definition from
the pinned Bible, takes a retyped row (from the reviewed authority where that file
is public, else a synthetic row of the same shape), applies it through the table,
and checks the printed penalty and duration.

Public-safe and synthetic: it uses only the engine, the public Bible text and the
public parts of the reviewed authority.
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


def mechanic_rows(filename: str, mechanic_id: str) -> list[dict]:
    """Every effect row of one reviewed mechanic."""
    data = json.loads((AUTHORITY / filename).read_text(encoding="utf-8"))
    return data["mechanics"][mechanic_id]["effects"]


def run_saving_row(row: dict, save_bonus: int, seed: str):
    """Execute one save row at the table with its outcome decided, not the seed's dice.

    The target's Wisdom save bonus is set far below (or above) the DC, so the
    printed failure (or success) branch is the one that runs."""
    engine = Gate2Engine(ROOT, match_seed=seed)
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
    target.saving_throws["WIS"] = save_bonus
    engine.execute_intent(ActionIntent(
        intent_id="test:cond", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
        state_version=candidate.state_version, actor_id=candidate.actor_id,
        target_ids=candidate.target_ids, destination=candidate.destination))
    return engine, target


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


# The Dreams authority file that carries this row (riders_c5.json) is not in the public export, so the
# row is a synthetic fixture shaped exactly like the sealed one the authority holds: a general
# condition row with the printed Speed penalty in its data and the applier's next turn as its clock.
# The printed penalties themselves are still read from the Bible line and the shared condition
# rules from combat/rules/typed_conditions.json, below.
DROWSY_ROW = {
    "type": "condition",
    "condition": "drowsy",
    "applies_to": "target",
    "expires_on": "START_OF_SOURCE_NEXT_TURN",
    "condition_data": {
        "speed_delta": -10,
        "label": "Drowsy: Speed -10 feet, no Reactions, Disadvantage on its next Perception check or "
                 "Concentration save",
    },
    "evidence": "Become Drowsy until the start of your next turn",
}


def test_drowsy_row_lands_its_printed_penalties_and_ends_at_the_printed_time():
    printed = bible_line("19_dreams.md", "**Drowsy:**")
    assert "cannot take Reactions" in printed
    assert "Speed reduced by 10 feet" in printed
    # The printed line bolds the save's name ("**Concentration save**"), so compare the plain words.
    assert "Perception check or Concentration save" in printed.replace("**", "")
    assert "until the start of your next turn" in printed
    row = DROWSY_ROW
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


def test_dizzying_tumble_immunity_is_the_success_branch_and_names_only_that_ability():
    """A failed save gives Dizzy; a successful one gives immunity to Dizzying Tumble, not to Dizzy."""
    row = next(r for r in mechanic_rows("auto8-athletics.json", "TAL_ATHLETICS_DIZZYING_TUMBLE")
               if r.get("type") == "save")
    engine, target = run_saving_row(row, -100, "COND-TYPE-DIZZY-FAIL")
    assert held(target, "condition:typed.dizzy") is not None
    assert not typed_executor.condition_immune(engine, target, "dizzy")
    engine, target = run_saving_row(row, 100, "COND-TYPE-DIZZY-SAVED")
    assert held(target, "condition:typed.dizzy") is None
    immunity = held(target, "condition:typed.resist_ability")
    assert immunity is not None and immunity.data["mode"] == "immune"
    # Printed "immune to your Dizzying Tumble", not to the Dizzy condition: another source still Dizzies it.
    assert not typed_executor.condition_immune(engine, target, "dizzy")
