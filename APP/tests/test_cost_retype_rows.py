"""A printed cost named as a mark is paid by the shared spend_mark block.

The Bible's Karma and Blood prices name a mark the user holds on a target, not a
one-off cost type: a counted mark keeps what is left ("Maintain up to PB combined
Imprints"), while an ordinary mark is removed whole. A "must hold" target gate
admits the marked target and leaves the mark where it is.

Synthetic fixtures only: no printed rules text is copied here.
"""
from pathlib import Path

from combat import typed_executor
from combat.ext import stacking_marks
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, EconomyKind

ROOT = Path(__file__).resolve().parents[1]
ACTION = "action:typed.cost_retype"
AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"


def _authority():
    import json

    return json.loads(AUTHORITY.read_bytes())["mechanics"]


def _engine(seed: str):
    engine = Gate2Engine(ROOT, match_seed=seed)
    return engine, engine.state.actors[engine.state.current_actor_id]


def _add(engine, actor, typed: dict, parameters: dict | None = None):
    action = ActionDefinition(source_definition_id=ACTION, display_name="Cost retype", owner_id=actor.entity_id,
                              economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
                              range_ft=500, parameters={"typed": typed, **(parameters or {})})
    engine.action_catalog[ACTION] = action
    actor.action_ids = (*actor.action_ids, ACTION)
    return action


def _target(engine, action):
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == action.source_definition_id)
    return engine.state.actors[candidate.target_ids[0]]


def _ctx(engine, actor, action, typed, target):
    return typed_executor.Context(engine, actor, action, None, typed, [target], target)


def _mark(engine, actor, action, target, effect):
    typed_executor.block_mark(_ctx(engine, actor, action, {"effects": [effect]}, target), effect)


def _spend(engine, actor, action, target, effect):
    typed_executor.block_spend_mark(_ctx(engine, actor, action, {"effects": [effect]}, target), effect)


def test_a_counted_mark_pays_its_cost_and_keeps_the_rest():
    engine, actor = _engine("COST-RETYPE-COUNT")
    action = _add(engine, actor, {"effects": [{"type": "mark", "mark": "Debt Imprint", "applies_to": "target",
                                              "stacking": "PB"}], "numbers": {"pb": 4}})
    target = _target(engine, action)
    place = {"type": "mark", "mark": "Debt Imprint", "applies_to": "target", "stacking": "PB"}
    for _ in range(3):
        _mark(engine, actor, action, target, place)
    assert stacking_marks.count(engine, actor, target, "Debt Imprint") == 3
    _spend(engine, actor, action, target, {"type": "spend_mark", "mark": "Debt Imprint", "applies_to": "target", "count": 2})
    assert stacking_marks.count(engine, actor, target, "Debt Imprint") == 1


def test_a_counted_mark_with_too_few_stacks_is_not_offered():
    engine, actor = _engine("COST-RETYPE-ADMIT")
    place_action = _add(engine, actor, {"effects": [{"type": "mark", "mark": "Debt Imprint", "applies_to": "target",
                                                    "stacking": "PB"}], "numbers": {"pb": 4}})
    target = _target(engine, place_action)
    place = {"type": "mark", "mark": "Debt Imprint", "applies_to": "target", "stacking": "PB"}
    _mark(engine, actor, place_action, target, place)
    _add(engine, actor, {"effects": [{"type": "spend_mark", "mark": "Debt Imprint", "applies_to": "target", "count": 2}],
                         "numbers": {"pb": 4}})
    assert not any(c.source_definition_id == ACTION for c in engine.legal_candidates())
    _mark(engine, actor, place_action, target, place)
    _mark(engine, actor, place_action, target, place)
    assert any(c.source_definition_id == ACTION for c in engine.legal_candidates())


def test_an_ordinary_mark_is_still_removed_whole():
    engine, actor = _engine("COST-RETYPE-PLAIN")
    action = _add(engine, actor, {"effects": [{"type": "mark", "mark": "Faultline Mark", "applies_to": "target"}]})
    target = _target(engine, action)
    _mark(engine, actor, action, target, {"type": "mark", "mark": "Faultline Mark", "applies_to": "target"})
    condition_id = typed_executor.mark_condition_id("Faultline Mark", actor.entity_id)
    assert any(c.condition_id == condition_id for c in target.conditions.values())
    _spend(engine, actor, action, target, {"type": "spend_mark", "mark": "Faultline Mark", "applies_to": "target"})
    assert not any(c.condition_id == condition_id for c in target.conditions.values())


def test_a_blood_thread_gate_admits_only_a_threaded_target_and_leaves_the_thread():
    authority = _authority()
    assert authority["BLOOD_BASE_COAGULATE"]["target"]["requires_mark"] == "Blood Thread"
    assert all(option.get("target_requires_mark") == "Blood Thread"
               for option in authority["BLOOD_BASE_COAGULATE"].get("options") or [])
    for key in ("tianxia.talent.blood.blood_puppet", "tianxia.talent.blood.heart_seizing_grip"):
        assert authority[key]["target"]["requires_mark"] == "Blood Thread"

    engine, actor = _engine("COST-RETYPE-THREAD")
    thread = {"type": "mark", "mark": "Blood Thread", "applies_to": "target"}
    place_action = _add(engine, actor, {"effects": [thread]})
    target = _target(engine, place_action)
    typed = {"effects": [{"type": "temp_hp", "applies_to": "target", "flat": 1}]}
    action = _add(engine, actor, typed, {"target_requires_condition":
                                        typed_executor.mark_condition_id("Blood Thread", actor.entity_id)})
    assert not any(c.source_definition_id == ACTION for c in engine.legal_candidates())
    _mark(engine, actor, place_action, target, thread)
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == ACTION)
    engine.execute_intent(ActionIntent(intent_id="test:thread", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                       actor_id=candidate.actor_id, target_ids=candidate.target_ids,
                                       destination=candidate.destination))
    condition_id = typed_executor.mark_condition_id("Blood Thread", actor.entity_id)
    assert any(c.condition_id == condition_id for c in target.conditions.values())
