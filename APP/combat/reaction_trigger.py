"""Transient trigger transport shared by d20 consent and service previews.

The scope covers one consent call, including exceptions; no fight state or
events change. Providers without an active scope keep their original request.
"""
from contextlib import contextmanager
from typing import Any


@contextmanager
def trigger_scope(engine, checkpoint, *, actor_id=None, target_id=None, source_id=None, roll_kind=None, action_name=None, **details):
    previous = getattr(engine, "_reaction_trigger", None)
    engine._reaction_trigger = {
        "checkpoint": checkpoint, "actor_id": actor_id, "target_id": target_id,
        "source_definition_id": source_id, "roll_kind": roll_kind, **details,
    }
    if action_name:
        engine._reaction_trigger['action_name'] = str(action_name)
    try:
        yield
    finally:
        if previous is None:
            engine.__dict__.pop("_reaction_trigger", None)
        else:
            engine._reaction_trigger = previous


def contextual_request(engine, request):
    """Enrich only the currently scoped checkpoint, preserving answer keys."""
    trigger = getattr(engine, "_reaction_trigger", None)
    if not trigger or request["checkpoint"].split("@", 1)[0] not in (
            trigger["checkpoint"], "TYPED:" + trigger["checkpoint"]):
        return request
    return {**request, "attacking_actor_id": trigger["actor_id"],
            "protected_target_id": trigger["target_id"],
            "choice_trigger": {**(request.get("choice_trigger") or {}), **trigger,
                               "action_actor_id": trigger["actor_id"]}}


def creature(ctx: Any) -> Any | None:
    """The creature this Reaction is about, or None when the question names nobody else."""
    typed = getattr(ctx, "typed", None) or {}
    source = typed.get("triggering_source_id")
    actors = getattr(getattr(ctx, "engine", None), "state", None)
    found = getattr(actors, "actors", {}).get(source) if source else None
    if found is None:
        target = getattr(ctx, "target", None)
        found = target if target is not None and target is not getattr(ctx, "actor", None) else None
    return found


def _in_flight_attack(engine: Any, who: Any) -> str:
    """The attack ``who`` has rolled *in the resolution being answered right now*, if any.

    Scoped to the engine's open transaction (``engine._transaction_id``, which the engine sets for the
    length of a resolution and clears afterwards).  An attack from an earlier turn, an earlier action
    of the same creature, or a fight the table loaded from a save belongs to a different transaction
    and is never offered, so a question can only ever name the action that is actually set off this
    moment.  Empty when nothing is resolving, or when the creature in question has not attacked in
    this resolution -- an ability's own turn then keeps its own printed words.
    """
    transaction = str(getattr(engine, "_transaction_id", "") or "")
    if not transaction:
        return ""
    for event in reversed(engine.events):
        if (event.event_type == "ATTACK_ROLLED" and event.actor_id == who.entity_id
                and str(getattr(event, "transaction_id", "") or "") == transaction):
            return event.source_definition_id
    return ""


def action_name(ctx: Any, default: str = "") -> str:
    """The name of the action ``creature(ctx)`` is using right now, in the words the table pressed."""
    engine = getattr(ctx, "engine", None)
    who = creature(ctx)
    if engine is None or who is None:
        return default  # no other creature is named, so nothing is answering an action
    catalog = getattr(engine, "action_catalog", {}) or {}
    pending = str(getattr(engine, "_active_action_source_id", "") or "")
    candidates = [pending] if pending else []
    candidates.append(_in_flight_attack(engine, who))
    for source_id in candidates:
        if not source_id:
            continue
        action = catalog.get(source_id)
        if action is None or getattr(action, "owner_id", None) != who.entity_id:
            continue
        name = str(getattr(action, "display_name", "") or "").strip()
        if name:
            return name
    return default


def described(ctx: Any, phrase: str = "", *, label: str = "", with_creature: bool = False) -> str:
    """One phrase for what set this question off, most specific last.

    Three sources, each dropped when it repeats one already there: the row's own printed ``trigger``, the
    ability whose reaction answered (``ctx.action``, skipped when the question already shows it as its own
    label), and the triggering action, most specific last.  An explicit ``triggering_action`` in the effect
    context (set by typed_reactions for the attack a rider answers) takes precedence over inferring the
    other creature's action by :func:`action_name`.  So a row that names its
    printed reaction reads "Turn the Blade Aside (Fu (Short Axe))", one that does not reads "Sever the
    Standard", and ``with_creature`` prefixes the action with its user's name for a question that names no
    other creature ("Mo Ruo's Sever the Standard").  Empty when nothing is in flight, and the caller keeps its
    own words.
    """
    explicit = str((getattr(ctx, "typed", None) or {}).get("triggering_action") or "").strip()
    action = explicit or action_name(ctx)
    # An explicit name may be the chooser's own attack, not the affected creature's.
    who = creature(ctx) if action and with_creature and not explicit else None
    named = f"{who.display_name}'s {action}" if who is not None else action
    answer = str(getattr(getattr(ctx, "action", None), "display_name", "") or "").strip()
    parts: list[str] = []
    for part in (str(phrase or "").strip(), answer if answer not in str(label or "") else "", named):
        if part and not any(part in kept for kept in parts):
            parts.append(part)
    if len(parts) < 2:
        return parts[0] if parts else ""
    return f"{parts[0]} ({', '.join(parts[1:])})"
