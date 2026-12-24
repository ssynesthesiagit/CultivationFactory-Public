from __future__ import annotations

import json
from pathlib import Path

import pytest

from combat.gate4_adapters import ManualControllerAdapter
from combat.gate4_context import build_decision_context
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_persistence import Gate4Persistence
from combat.gate4_policy import PolicyLibrary
from tests.generic_reactions_support import FOE, foe_bundle
from tests.persistence_support import replays, stopped_halfway

ROOT = Path(__file__).resolve().parents[1]
FOE2 = "actor:factory.foe_other"


def foe_roster():
    return {
        "primary_actor_ids": [FOE, FOE2],
        "team_by_actor": {FOE: "team:a", FOE2: "team:b"},
        "starting_positions": {FOE: {"x": 3, "y": 6}, FOE2: {"x": 4, "y": 6}},
    }


def controller_rows(session):
    return [json.loads(line) for line in session.controller_journal_path.read_text().splitlines()]


def choose(e, actor_id):
    e.state.current_actor_id = actor_id
    policy, _ = PolicyLibrary(ROOT).for_actor(actor_id)
    context = build_decision_context(e, policy)
    return LocalDeterministicController().choose_primary_action(context), context


def selected_source(context, choice):
    return next(c.source_definition_id for c in context.legal_candidates if c.candidate_id == choice.intent.candidate_id)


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
        with stopped_halfway():
            session.execute_controller_choice(choice, controller=controller, policy_library=policies)
    else:
        context = build_decision_context(session.engine, policy, for_ai=False)
        candidate = context.legal_candidates[0]
        manual = ManualControllerAdapter(lambda _: (candidate.candidate_id, tuple(candidate.option_ids)))
        choice = manual.choose_primary_action(context)
        assert choice.record.controller_id == "controller:manual.adapter"
        with stopped_halfway():
            session.submit_intent(choice.intent, primary_decision_record=choice.record, reaction_provider=None)
    recovered = Gate4Persistence(ROOT, tmp_path).load_match(match_id)
    assert controller_rows(recovered)[-1]["record_type"] == "CONTROLLER_COMMIT"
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
        recovered.execute_controller_choice(next_choice, controller=controller, policy_library=policies)
    else:
        context = build_decision_context(recovered.engine, next_policy, for_ai=False)
        candidate = context.legal_candidates[0]
        manual = ManualControllerAdapter(lambda _: (candidate.candidate_id, tuple(candidate.option_ids)))
        next_choice = manual.choose_primary_action(context)
        recovered.submit_intent(next_choice.intent, primary_decision_record=next_choice.record,
                                reaction_provider=None)
    reloaded = Gate4Persistence(ROOT, tmp_path).load_match(match_id)
    assert replays(reloaded)
    rows = controller_rows(reloaded)
    assert [row["record_sequence"] for row in rows] == list(range(1, len(rows) + 1))
