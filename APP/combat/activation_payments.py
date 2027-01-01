"""Post-payment reaction eligibility, independent of ability rules and economy.

Shared resource-provenance helpers live here too: foundations3 reads
``prior_generated_units``, and the same-event payment holds are installed by the
event dispatcher.
"""


def reaction_completed(engine, actor, source, *, consumes_reaction=True, already_committed=False):
    """Payment riders may incapacitate the payer before its reaction resolves.

    Resource costs already paid remain spent. On interruption, consume any owed
    Reaction and record a plain explanation. Never consult reaction_available:
    callers may have consumed it already. Eligible actors change no bytes/events.
    """
    from .typed_executor import condition_rules
    denied = any(r.get('no_actions') or (consumes_reaction and not already_committed and r.get('no_reactions'))
                 for r in condition_rules(actor))
    if actor.active and actor.life_state is None and not denied:
        return True
    if consumes_reaction:
        from .reaction_spent import take
        take(engine, actor, source)
    benefit = 'reaction' if consumes_reaction else 'benefit'
    engine._append_event('PASSIVE_TRIGGERED', source, actor_id=actor.entity_id,
        payload={'log': f'{actor.display_name} cannot finish this {benefit} after paying its cost.'})
    from .typed_reactions import interrupt_reaction
    interrupt_reaction(engine, actor)
    return False



from typing import Any
from contextlib import contextmanager


# engine.__dict__ keys. Resolution-local bookkeeping, never part of MatchState.
_HOLDS = "_prior_event_holds"
_WINDOW = "_prior_event_window"
_SERIAL = "_prior_event_serial"
_DEPTH = "_prior_event_depth"

# The event whose generation is forbidden as a payment window: the act, and each attack in it.
_WINDOWS = ("INTENT_ACCEPTED", "ATTACK_ROLLED")


def _window(engine: Any) -> int:
    return int(engine.__dict__.get(_WINDOW) or 0)


def _open_window(engine: Any) -> None:
    """Allocate an identity without deleting an enclosing attack's grants."""
    from .paid_relocation import preserve_pending
    preserve_pending(engine, _SERIAL)
    preserve_pending(engine, _WINDOW)
    serial = int(engine.__dict__.get(_SERIAL) or 0) + 1
    engine.__dict__[_SERIAL] = serial
    engine.__dict__[_WINDOW] = serial


def _held(engine: Any, actor: Any, resource_id: str) -> bool:
    return _window(engine) in (engine.__dict__.get(_HOLDS) or {}).get(
        (getattr(actor, "entity_id", ""), str(resource_id)), set())


@contextmanager
def _attack_scope(engine: Any):
    parent = _window(engine)
    depth = int(engine.__dict__.get(_DEPTH) or 0)
    engine.__dict__[_DEPTH] = depth + 1
    try:
        yield
    finally:
        engine.__dict__[_DEPTH] = depth
        if depth:
            engine.__dict__[_WINDOW] = parent


def resource_scope(ctx: Any, effect: dict[str, Any]):
    engine = ctx.engine
    if effect.get("type") == "attack" and any(row.get("block") == "generate"
                               for rows in (getattr(engine, "typed_passive_rows", {}) or {}).values()
                               for row in rows):
        return _attack_scope(engine)
    return None


def _triggers(engine: Any, actor: Any, resource_id: str) -> bool:
    """Whether ``resource_id`` is one of this actor's ``generate`` rows (combat/pressure.py)."""
    return any(row.get("resource_id") == resource_id
               for row in (getattr(engine, "typed_passive_rows", {}) or {}).get(actor.entity_id, [])
               if row.get("block") == "generate")


def _grant_is_held_in_its_own_event(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """Open a new event window, or pin a trigger's grant to the window that produced it."""
    from .paid_relocation import preserve_pending
    preserve_pending(engine, _HOLDS)
    if event_type in _WINDOWS:
        if not any(row.get("block") == "generate"
                   for rows in (getattr(engine, "typed_passive_rows", {}) or {}).values() for row in rows):
            return
        if event_type == "INTENT_ACCEPTED":
            engine.__dict__[_HOLDS] = {}
        _open_window(engine)
        return
    if event_type != "RESOURCE_GAINED" or int((kwargs.get("payload") or {}).get("gained") or 0) <= 0:
        return
    payload = kwargs.get("payload") or {}
    actor = engine.state.actors.get(kwargs.get("actor_id") or "")
    resource_id = str(payload.get("resource_id") or "")
    if actor is None or not resource_id or not _triggers(engine, actor, resource_id):
        return  # an ordinary Qi payment, or a pool no trigger of this fighter can grant: nothing to hold
    engine.__dict__.setdefault(_HOLDS, {}).setdefault((actor.entity_id, resource_id), set()).add(_window(engine))


def prior_event_only(engine: Any, actor: Any, resource_id: str, amount: int, context: dict[str, Any]) -> bool | None:
    """The Foundation rule for the ``cost_available`` seam: a trigger's own grant is not yet payable."""
    if getattr(actor, "entity_id", "") not in (getattr(engine.state, "actors", None) or {}):
        return None  # not a creature in this fight
    if not _triggers(engine, actor, resource_id):
        return None
    return not _held(engine, actor, resource_id)
