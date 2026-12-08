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


def _numbers(action):
    """The numbers a row resolves its formulas against. Context.numbers reads typed["numbers"], which at
    activation is the compiled action's own -- so the fixture's row is resolved from the action under test
    and not from the actor carrying it (review 2026-12-08: a {"pb": 4} row was resolved at the actor's PB)."""
    return dict(((getattr(action, "parameters", None) or {}).get("typed") or {}).get("numbers") or {})


def _ctx(engine, actor, action, typed, target):
    return typed_executor.Context(engine, actor, action, None, {**typed, "numbers": _numbers(action)}, [target], target)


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


def test_a_counted_mark_stops_at_the_cap_its_own_row_declares():
    """The cap is the placing row's number, not the actor's: the fixture declares PB 4 and places 5."""
    engine, actor = _engine("COST-RETYPE-CAP")
    action = _add(engine, actor, {"effects": [{"type": "mark", "mark": "Debt Imprint", "applies_to": "target",
                                              "stacking": "PB"}], "numbers": {"pb": 4}})
    target = _target(engine, action)
    place = {"type": "mark", "mark": "Debt Imprint", "applies_to": "target", "stacking": "PB"}
    for _ in range(5):
        _mark(engine, actor, action, target, place)
    assert stacking_marks.count(engine, actor, target, "Debt Imprint") == 4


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


def test_a_debt_spend_still_reads_as_hostile():
    """A Debt Imprint spend is what the ability does to the target, so it keeps "harmful": combat/effect_harm
    reads that flag first (row.get('harmful')), and without it the row classifies as unclassified and a
    spend-only ability stops being offered at a foe (review 2026-12-08: the retype dropped the flag)."""
    from combat.effect_harm import classify_effect

    authority = _authority()
    debts = []
    for key in ("TAL_KARMA_INVOKE_THE_LEDGER", "TAL_KARMA_SETTLE_MINOR_ACCOUNT",
                "tianxia.talent.karma.chain_of_consequence", "tianxia.talent.karma.debt_written_on_bone"):
        row_sets = [option.get("effects") or [] for option in authority[key].get("options") or []] or [authority[key].get("effects") or []]
        debts += [row for rows in row_sets for row in rows
                  if row.get("type") == "spend_mark" and row.get("mark") == "Debt Imprint"]
    assert len(debts) == 5
    assert all(classify_effect(row, source_id="tianxia.talent.karma") is True for row in debts)


def test_a_blood_thread_gate_admits_only_a_threaded_target_and_leaves_the_thread():
    authority = _authority()
    # The gate is the ability's own target, which the compiler reads once (factory_compiler._target_mark): a
    # per-option copy is a key nothing reads, so the row carries it only at the top (review 2026-12-08).
    assert authority["BLOOD_BASE_COAGULATE"]["target"]["requires_mark"] == "Blood Thread"
    assert not any("target_requires_mark" in option for option in authority["BLOOD_BASE_COAGULATE"].get("options") or [])
    for key in ("tianxia.talent.blood.blood_puppet", "tianxia.talent.blood.heart_seizing_grip"):
        assert authority[key]["target"]["requires_mark"] == "Blood Thread"
    # The thread is a requirement, not a price: the fixture's spend never removes it, and the "Bloodied"
    # half of Blood Puppet's printed target has no engine gate, so it stays a printed rider.
    assert any("Bloodied" in rider for rider in authority["tianxia.talent.blood.blood_puppet"]["riders"])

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


def test_a_shared_pool_caps_debt_and_grace_together():
    """Debt and Grace Imprints share one PB pool per owner (42_karma.md:21, a combined number): with PB 2 and two
    Debt Imprints held, a Grace Imprint placement is absorbed and the Debt count is unchanged. Synthetic fixture."""
    engine, actor = _engine("COST-RETYPE-POOL")
    shared = {"cap": "PB", "shared": "Karmic Imprint"}
    action = _add(engine, actor, {"effects": [{"type": "mark", "mark": "Debt Imprint", "applies_to": "target",
                                              "stacking": shared}], "numbers": {"pb": 2}})
    target = _target(engine, action)
    debt = {"type": "mark", "mark": "Debt Imprint", "applies_to": "target", "stacking": shared}
    grace = {"type": "mark", "mark": "Grace Imprint", "applies_to": "target", "stacking": shared}
    for _ in range(2):
        _mark(engine, actor, action, target, debt)
    _mark(engine, actor, action, target, grace)
    assert stacking_marks.count(engine, actor, target, "Debt Imprint") == 2
    assert stacking_marks.count(engine, actor, target, "Grace Imprint") == 0


def test_record_the_deed_is_a_once_per_round_reaction_that_places_a_debt_on_the_attacker():
    """Record the Deed is one reaction row: once per round, 60 ft, a Debt Imprint placed on the creature that acted
    (applies_to attacker), under the shared PB combined cap. Grace is a printed clause in its riders, not a sealed
    effect. Reads the sealed authority."""
    row = _authority()["TAL_KARMA_RECORD_THE_DEED"]
    assert row["activation"]["economy"] == "reaction"
    assert row["use_limit"] == "once_per_round"
    assert row["activation"]["trigger_reading"]["range_ft"] == 60
    [place] = row["effects"]
    assert place["type"] == "mark" and place["mark"] == "Debt Imprint"
    assert place["applies_to"] == "attacker"
    assert place["stacking"] == {"cap": "PB", "shared": "Karmic Imprint"}


def test_a_dose_mark_stops_at_pb():
    """Dose Marks are placed up to PB per target (50_poison.md:20). With PB 2 the third placement leaves the count at 2.
    Synthetic fixture: the mark name and PB number are the printed shape, not copied text."""
    engine, actor = _engine("COST-RETYPE-DOSE")
    action = _add(engine, actor, {"effects": [{"type": "mark", "mark": "Dose Mark", "applies_to": "target",
                                              "stacking": "PB"}], "numbers": {"pb": 2}})
    target = _target(engine, action)
    place = {"type": "mark", "mark": "Dose Mark", "applies_to": "target", "stacking": "PB"}
    for _ in range(3):
        _mark(engine, actor, action, target, place)
    assert stacking_marks.count(engine, actor, target, "Dose Mark") == 2
