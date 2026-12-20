from __future__ import annotations

import json
from pathlib import Path

import pytest

from combat.diagnostics import CombatGate1Error
from combat.gate2_runtime_models import ReactionDecision
from combat.gate3_reducer import canonical_state_sha256
from combat.gate3_storage import Gate3InjectedCrash
from combat.gate4_adapters import ManualControllerAdapter
from combat.gate4_context import build_decision_context, reject_future_roll_access
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate4_persistence import Gate4Persistence
from combat.gate4_policy import PolicyLibrary
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
FOE2 = "actor:factory.foe_other"


def foe_roster():
    return {
        "primary_actor_ids": [FOE, FOE2],
        "team_by_actor": {FOE: "team:a", FOE2: "team:b"},
        "starting_positions": {FOE: {"x": 3, "y": 6}, FOE2: {"x": 4, "y": 6}},
    }


def engine(seed="GATE4-TEST"):
    return Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=(foe_bundle(), foe_bundle(FOE2)), roster_setup=foe_roster())


def choose(e, actor_id):
    e.state.current_actor_id = actor_id
    policy, _ = PolicyLibrary(ROOT).for_actor(actor_id)
    context = build_decision_context(e, policy)
    return LocalDeterministicController().choose_primary_action(context), context


def selected_source(context, choice):
    return next(c.source_definition_id for c in context.legal_candidates if c.candidate_id == choice.intent.candidate_id)


def test_context_is_serializable_immutable_and_hides_future_rolls():
    e = engine()
    policy, _ = PolicyLibrary(ROOT).for_actor(e.state.current_actor_id)
    context = build_decision_context(e, policy)
    payload = context.model_dump(mode="json", by_alias=True)
    encoded = json.dumps(payload, sort_keys=True)
    def all_keys(value):
        if isinstance(value, dict):
            for key, item in value.items():
                yield key
                yield from all_keys(item)
        elif isinstance(value, list):
            for item in value:
                yield from all_keys(item)
    keys = set(all_keys(payload))
    assert "match_seed" not in keys
    assert "roll_counter" not in keys
    assert "roller" not in keys
    before = canonical_state_sha256(e.state)
    first = LocalDeterministicController().choose_primary_action(context)
    second = LocalDeterministicController().choose_primary_action(context)
    assert first == second
    assert canonical_state_sha256(e.state) == before
    with pytest.raises(CombatGate1Error) as exc:
        reject_future_roll_access()
    assert exc.value.diagnostic.code == "CONTROLLER_FUTURE_ROLL_ACCESS_REJECTED"


def test_embedded_script_reaction_remains_compatibility_authority():
    e = engine("GATE4-EMBEDDED")
    calls = []
    e.set_reaction_provider(lambda req: (calls.append(req), None)[1])
    # Directly ask the seam with an embedded exact decision.
    decision = ReactionDecision(checkpoint="DAMAGE_APPLICATION", reactor_id=FOE, reaction_source_id="reaction:core.stamina_guard", selection="DECLINE")
    from combat.gate2_runtime_models import ActionIntent
    intent = ActionIntent(intent_id="i",decision_id="d",candidate_id="c",state_version=0,actor_id=FOE,reaction_decisions=(decision,))
    assert e._reaction_decision(intent,"DAMAGE_APPLICATION",FOE,"reaction:core.stamina_guard") == decision
    assert calls == []


class CrashAfterPrepare:
    def __call__(self, stage, context):
        if stage == "after_prepare_flush":
            raise Gate3InjectedCrash(stage)


@pytest.mark.parametrize("seat", ["ai", "player"])
def test_incomplete_prepare_recovery_reproduces_local_choice(tmp_path, seat):
    """Interrupted commits reload for both seats (AIWALK1F3 Blocking 1 and 2).

    The player arm stores the record a human menu commit really writes: a
    ManualControllerAdapter choice (controller:manual.adapter). The local AI
    cannot re-derive that choice, so recovery must verify the stored record
    instead of comparing it with a locally re-derived one.
    """
    persistence = Gate4Persistence(ROOT, tmp_path)
    session = persistence.create_match(match_seed="GATE4-RECOVERY", typed_bundles=(foe_bundle(), foe_bundle(FOE2)), roster_setup=foe_roster())
    controller = LocalDeterministicController()
    policies = PolicyLibrary(ROOT)
    actor = session.engine.legal_candidates()[0].actor_id
    policy, _ = policies.for_actor(actor)
    match_id = session.match_id
    if seat == "ai":
        choice = controller.choose_primary_action(build_decision_context(session.engine, policy, for_ai=True))
        with pytest.raises(Gate3InjectedCrash):
            session.execute_controller_choice(choice, controller=controller, policy_library=policies,
                                              failure_injector=CrashAfterPrepare(), for_ai=True)
    else:
        context = build_decision_context(session.engine, policy, for_ai=False)
        candidate = context.legal_candidates[0]
        manual = ManualControllerAdapter(lambda _: (candidate.candidate_id, tuple(candidate.option_ids)))
        choice = manual.choose_primary_action(context)
        assert choice.record.controller_id == "controller:manual.adapter"
        with pytest.raises(Gate3InjectedCrash):
            session.submit_intent(choice.intent, primary_decision_record=choice.record,
                                  reaction_provider=None, failure_injector=CrashAfterPrepare())
        prepares = [json.loads(line) for line in session.controller_journal_path.read_text().splitlines()
                    if '"CONTROLLER_PREPARE"' in line]
        assert prepares and prepares[-1]["for_ai"] is False
    recovered = Gate4Persistence(ROOT, tmp_path).load_match(match_id, recover=True)
    verify = recovered.verify()
    assert verify["controller_open_transactions"] == []
    assert recovered.engine.state.state_version == 1

    # The next action after recovery must continue the controller journal
    # sequence the recovery append left behind (no duplicate sequence):
    # the recovered session seeds _controller_record_sequence from journal
    # rows, so counting rows read before recovery appended its
    # CONTROLLER_COMMIT would write a duplicate record_sequence and the
    # reloaded fight could no longer verify.
    next_actor = recovered.engine.legal_candidates()[0].actor_id
    next_policy, _ = policies.for_actor(next_actor)
    if seat == "ai":
        next_choice = controller.choose_primary_action(
            build_decision_context(recovered.engine, next_policy, for_ai=True))
        recovered.execute_controller_choice(next_choice, controller=controller,
                                            policy_library=policies, for_ai=True)
    else:
        context = build_decision_context(recovered.engine, next_policy, for_ai=False)
        candidate = context.legal_candidates[0]
        manual = ManualControllerAdapter(lambda _: (candidate.candidate_id, tuple(candidate.option_ids)))
        next_choice = manual.choose_primary_action(context)
        recovered.submit_intent(next_choice.intent, primary_decision_record=next_choice.record,
                                reaction_provider=None)
    reloaded = Gate4Persistence(ROOT, tmp_path).load_match(match_id)
    assert reloaded.verify()["status"] == "PASS"
    assert reloaded.verify()["controller_open_transactions"] == []
    assert reloaded.mechanical.replay()["status"] == "PASS"


def test_fallback_policy_is_typed_and_reports_diagnostic():
    e = engine("GATE4-FALLBACK")
    policy = PolicyLibrary(ROOT).fallback()
    context = build_decision_context(e, policy)
    record = LocalDeterministicController().choose_primary_action(context).record
    assert record.fallback_policy_used is True
    assert record.diagnostics[0]["code"] == "CONTROLLER_POLICY_MISSING_USING_FALLBACK"


