"""Default-inert transport for opt-in choices, including choices costing no Reaction."""
from __future__ import annotations

from .control_flow import ControllerPause
from .gate4_models import ExtensionChoice


class ChoicePause(ControllerPause):
    """A provider needs a player answer; unwind preview/transaction, never treat
    this control flow as malformed reaction data or commit a partial effect.
    Shared by service previews and generic reaction exception handlers.
    """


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
    trigger = context or {}
    if spec_override is not None:
        specs = [spec_override]
    else:
        from .ext.free_uses import funding_options
        from .ext.life_state import _options as life_options
        from .typed_executor import parent_options
        from .ext.needle import _options as needle_options
        from .alternative_payments import paid_options as paid_options
        from .placement_menu import choice_options as placement_options
        from .ext.repeat_saves import bell_choices
        from .alternative_payments import options as spend_options
        from .recipients import willing_options
        args = (engine, intent, checkpoint, reactor_id, reaction_id, trigger)
        specs = [spec for spec in (
            funding_options(*args), life_options(*args), parent_options(*args), needle_options(*args),
            paid_options(*args), placement_options(*args), bell_choices(*args), spend_options(*args),
            typed_options(*args), willing_options(*args)) if spec is not None]
    if not specs:
        return False, None
    if len(specs) != 1:
        raise ValueError("one plugin must own each extension choice")
    spec = ExtensionChoice.model_validate(specs[0])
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


# ---- folded from combat/ext/effect_choices.py (ENGINEIN4B): Shared post-resolution choices for Listening Sutra checks and Nail saves. ----
from typing import Any



def choose_effects(ctx: Any, eff: dict[str, Any]) -> None:
    from .typed_executor import run_effects
    from .ext.needle import CHOICE, ask, checkpoint_id
    from .ext.menus import picks

    # A generic reaction's context (typed_reactions.triggered_context) has no typed source: its own feature id stands in
    # (rider lane C14: Smothering Mandate on Smother the Breath, Flaw Within the Golden Technique).
    if not (ctx.typed.get("source") or (ctx.typed.get("reaction_attack") and ctx.source)) or ctx.target is None:
        return
    options = {str(row["label"]): row for row in eff.get("options") or []}
    if not options:
        return
    count = min(len(options), max(1, int(eff.get("count") or 1)))
    name = str(eff.get("name") or ctx.action.display_name)
    preferred = picks(ctx.engine, ctx.actor, str(eff["preference_menu"])) if eff.get("preference_menu") else None
    # The question names the ability, the creature it landed on and what the printed moment was. A
    # Reaction's own name is not repeated as its own trigger, and "one" reads as one choice rather
    # than a count of options.
    against = ctx.target.display_name
    moment = str(eff.get("result") or "succeeded")
    heading = f"{name}: " if ctx.action.display_name == name else f"{name} ({ctx.action.display_name}): "
    pick = "Choose one:" if count == 1 else f"Choose {count} of them:"
    picked = ask(ctx.engine, ctx.intent,
        checkpoint_id(ctx.engine, "effect_choices", ctx.actor.entity_id, ctx.source, ctx.target.entity_id),
        ctx.actor, CHOICE + "effect_choices", list(options), minimum=count, maximum=count,
        name=name, target_id=ctx.target.entity_id, preferred=preferred,
        labels={label: str(row["display_label"]) for label, row in options.items() if row.get("display_label")},
        prompt=f"{heading}{against} {moment}. {pick}")
    for label in picked:
        run_effects(ctx, [dict(row) for row in options[label].get("effects") or []])


def zone_choice_owners(engine: Any) -> tuple[str, ...]:
    """Potential owners of explicit, persisted zone-trigger choices.

    No ability IDs or prose inference. The service filters this result by each
    actor's recorded control mode before probing an AI action for player input.
    """
    owners = set()
    for zone in engine.state.zones.values():
        if not zone.active:
            continue
        for trigger in (zone.trigger_profile or {}).get("triggers") or []:
            if not isinstance(trigger, dict):
                continue
            owner = trigger.get("choice_owner")
            if owner == "source" and zone.owner_id in engine.state.actors:
                owners.add(zone.owner_id)
            elif owner == "recipient":
                owners.update(engine.state.actors)
    return tuple(sorted(owners))


# ---- folded from combat/ext/typed_choice.py (ENGINEIN4B): Typed reaction choices (SYS2 review finding 1): the transport for "choice:typed.*" menus. ----
from .ext.needle import option_spec

CHOICE = "choice:typed."


def typed_options(engine: Any, intent: Any, checkpoint: str, reactor_id: str, choice_id: str,
                  context: dict[str, Any]) -> dict[str, Any] | None:
    """Every typed reaction choice (id "choice:typed.*"), through the shared Needle transport's own spec."""
    return option_spec(choice_id, context, CHOICE)
