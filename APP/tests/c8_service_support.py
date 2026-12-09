"""Service commit helper for the C8 recovery tests (copied from the reference
riders_c8_review helper body; the APP tests may not import reference/)."""
import pytest

from combat.gate2_runtime_models import ActionIntent
from tests.thrum_grave_support import ME


def service_commit(service, session, metadata, name, target=None, *, assign=True, choose=None):
    """Answer real service choices, then persist exactly the previewed intent.

    Optional unrelated reactions are declined by the manual fixture. AI choices
    use the real local controller. No production function or die roller is replaced.
    """
    from combat.gate2_runtime_models import ReactionDecision
    from combat.gate5_service import _ReactionRequired

    candidate = next(c for c in session.engine.legal_candidates()
                     if c.display_name == name and (target is None or target in c.target_ids))
    intent = ActionIntent(intent_id=f"c8-healing-{candidate.state_version}",
                          decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                          state_version=candidate.state_version, actor_id=candidate.actor_id,
                          target_ids=candidate.target_ids, destination=candidate.destination)
    decisions, prompts = [], []
    for _ in range(24):
        try:
            preview = service._run_preview(session, metadata, intent, tuple(decisions))
            break
        except _ReactionRequired as paused:
            context = paused.context
            prompts.append(context)
            spec = context.extension_choice
            choice = context.reaction_source_id
            if choose is not None:
                options = choose(context)
            elif choice.endswith("well.refuse"):
                options = ("refuse",) if (context.choice_trigger or {}).get("target_id") == ME else ()
            elif choice.endswith("well.deferred_healing"):
                options = ("assign",) if assign else ()
            elif spec is not None and not spec.allow_decline:
                options = spec.option_ids[:spec.minimum_selections]
            else:
                options = ()
            decisions.append(ReactionDecision(
                checkpoint=context.checkpoint, reactor_id=context.reactor_id,
                reaction_source_id=choice, selection="USE" if options else "DECLINE",
                option_ids=options))
    else:
        pytest.fail("Healing fixture produced too many service choices")
    before = len(session.engine.events)
    session.mechanical.execute_intent(ActionIntent.model_validate(preview["intent"]))
    events = session.engine.events[before:]
    assert [e.model_dump(mode="json") for e in events] == preview["events"]
    return events, prompts, preview["resolved_reactions"]
