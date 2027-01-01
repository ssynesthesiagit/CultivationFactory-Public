"""Default-inert transport for opt-in choices, including choices costing no Reaction."""
from __future__ import annotations

from .gate4_models import ExtensionChoice


class InvalidChoiceOptions(ValueError):
    """An answer violates an extension choice's option set or selection bounds.

    Callers that own a paid checkpoint may promote this rejection to
    CheckpointError; ordinary observational choices retain their error policy.
    """


def validate(decision, spec: ExtensionChoice):
    if decision is None:
        return
    if decision.selection == "DECLINE":
        if not spec.allow_decline or decision.option_ids or decision.spend:
            raise ValueError("invalid extension choice decline")
        return
    options = decision.option_ids
    if (decision.spend or len(options) != len(set(options))
            or not spec.minimum_selections <= len(options) <= spec.maximum_selections
            or not set(options) <= set(spec.option_ids)):
        raise InvalidChoiceOptions("invalid extension choice options")


def dynamic_choice(engine, intent, checkpoint, reactor_id, reaction_id, context=None, *, spec_override=None):
    """Return (handled, decision); no answering provider/spec leaves legacy transport intact."""
    from .typed_executor import bucket
    trigger = context or {}
    if spec_override is not None:
        specs = [spec_override]
    else:
        from .needle import asked_options
        from .effect_kinds import options as paid_options
        from .save_adjustments import repeat_choices
        from .alternative_payments import options as spend_options
        from .targeting import willing_options
        args = (engine, intent, checkpoint, reactor_id, reaction_id, trigger)
        specs = [spec for spec in (
            asked_options(engine, reactor_id, trigger), paid_options(*args),
            repeat_choices(*args), spend_options(*args), willing_options(*args)) if spec is not None]
    if not specs:
        return False, None
    if len(specs) != 1:
        raise ValueError("one plugin must own each extension choice")
    spec = ExtensionChoice.model_validate(specs[0])
    # Two questions under one name at one moment are still two questions: the second is numbered, so that the
    # first one's answer is never handed to it. The same question asked again keeps its answer.
    asked = bucket(engine).setdefault((checkpoint, reactor_id, reaction_id), [])
    question = (spec.option_ids, trigger.get("prompt"))
    if question not in asked:
        asked.append(question)
    if number := asked.index(question):
        checkpoint = f"{checkpoint}#{number + 1}"
    key = (checkpoint, reactor_id, reaction_id)
    answers = [d for d in intent.reaction_decisions if (d.checkpoint, d.reactor_id, d.reaction_source_id) == key]
    if len(answers) > 1:
        raise ValueError("duplicate extension choice answer")
    cache = getattr(engine, "_gate4_reaction_cache", {})
    provider = getattr(engine, "_gate4_reaction_provider", None)
    record = None
    if answers:
        decision = answers[0]
    elif key in cache:
        decision = cache[key]
    elif provider is None:
        # Nobody was asked, so this pass has no answer to remember: a preview pass under no
        # reaction provider memoized the lack of one, and the first real pose of that same
        # checkpoint then read a fabricated decline and never reached the table (KNOT1: the
        # printed Knot the Knee choice vanished while the Opportunity Attack was still asked).
        return True, None
    else:
        request = {
            "checkpoint": checkpoint, "reactor_id": reactor_id, "reaction_source_id": reaction_id,
            "protected_target_id": trigger.get("target_id", reactor_id),
            "attacking_actor_id": trigger.get("actor_id", intent.actor_id),
            "legal_reaction_ids": [reaction_id], "spend_options": [],
            "legal_option_ids": list(spec.option_ids), "extension_choice": spec.model_dump(mode="json"),
            "choice_trigger": trigger,
        }
        decision, record = provider(request)
    if decision is not None and (decision.checkpoint, decision.reactor_id, decision.reaction_source_id) != key:
        raise ValueError("extension choice returned for another checkpoint")
    validate(decision, spec)
    if hasattr(engine, "_gate4_reaction_cache"):
        engine._gate4_reaction_cache[key] = decision
    if record is not None:
        engine.gate4_reaction_decision_records.append(record)
    return True, decision


def roll_modes(base, results):
    modes = {base} - {"NORMAL", None}
    modes.update(r.get("mode") for r in results if isinstance(r, dict) and r.get("mode") in {"ADVANTAGE", "DISADVANTAGE"})
    return next(iter(modes)) if len(modes) == 1 else "NORMAL"
