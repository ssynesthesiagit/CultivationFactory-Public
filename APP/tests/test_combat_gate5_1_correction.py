from __future__ import annotations

from pathlib import Path

from combat.gate2_runtime_models import ActionIntent, CandidateKind
from combat.gate4_context import build_decision_context
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate4_policy import PolicyLibrary
from combat.object_interaction import FLAG
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]


def intent_for(candidate, *, target_ids=None, options=None, intent_id="gate5.1-test") -> ActionIntent:
    return ActionIntent(
        intent_id=intent_id,
        decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id,
        state_version=candidate.state_version,
        actor_id=candidate.actor_id,
        target_ids=tuple(candidate.target_ids if target_ids is None else target_ids),
        destination=candidate.destination,
        option_ids=tuple(candidate.option_ids if options is None else options),
        reaction_decisions=(),
    )


def _controller_context(engine: Gate4ControllerEngine):
    policy, _ = PolicyLibrary(ROOT).for_actor(engine.state.current_actor_id)
    return build_decision_context(engine, policy)


def _foe_controller_engine(seed: str) -> Gate4ControllerEngine:
    other = "actor:factory.foe_other"
    return Gate4ControllerEngine(
        ROOT, match_seed=seed,
        typed_bundles=(foe_bundle(), foe_bundle(other)),
        roster_setup={
            "primary_actor_ids": [FOE, other],
            "team_by_actor": {FOE: "team:a", other: "team:b"},
            "starting_positions": {FOE: {"x": 3, "y": 6}, other: {"x": 4, "y": 6}},
        },
    )


def test_controller_prefers_end_turn_and_suppresses_repeated_hold() -> None:
    engine = _foe_controller_engine("GATE5.1-HOLD")
    actor_id = engine.state.current_actor_id
    actor = engine.state.actors[actor_id]
    actor.action_available = False
    actor.bonus_action_available = False
    actor.movement_remaining_ft = 0
    actor.turn_flags[FLAG] = actor.turns_started

    context = _controller_context(engine)
    choice = LocalDeterministicController().choose_primary_action(context)
    selected = next(row for row in context.legal_candidates if row.candidate_id == choice.intent.candidate_id)
    assert selected.kind == CandidateKind.END_TURN

    hold = next(row for row in engine.legal_candidates() if row.kind == CandidateKind.HOLD_POSITION)
    engine.execute_intent(intent_for(hold, options=(), intent_id="manual-hold"))
    after_hold = _controller_context(engine)
    assert not any(row.kind == CandidateKind.HOLD_POSITION for row in after_hold.legal_candidates)
    choice_after = LocalDeterministicController().choose_primary_action(after_hold)
    selected_after = next(row for row in after_hold.legal_candidates if row.candidate_id == choice_after.intent.candidate_id)
    assert selected_after.kind == CandidateKind.END_TURN
    assert all(
        row.candidate_id != hold.candidate_id
        for row in choice_after.record.scored_alternatives
    )
