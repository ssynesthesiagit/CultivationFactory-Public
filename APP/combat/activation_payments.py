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
        actor.reaction_available = False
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


def prior_generated_units(engine: Any, actor_id: str, resource_id: str, producer_id: str,
                          *, before_sequence: int, transaction_id: str) -> int:
    """Return guaranteed unspent credit from an exact prior native producer.

    Heart-Ash's Cautery value provider consumes this public, read-only ledger.
    It supplements (never replaces) native affordability and same-event holds.
    Initial/unknown/other-source balances confer no credit. Every spend and
    expiry consumes credited units first; mixed multi-unit pools therefore
    return a conservative lower bound, while Funeral Ash's one-unit pool is
    exact. Query before the candidate payment, then let its native owner pay.
    No resource is granted, reserved or mutated by a preview.
    """
    credit = 0
    for event in engine.events:
        if event.sequence >= before_sequence:
            break
        if event.actor_id != actor_id:
            continue
        payload = event.payload or {}
        if (payload.get('resource_id') or event.source_definition_id) != resource_id:
            continue
        if event.event_type == 'RESOURCE_GAINED':
            if event.source_definition_id == producer_id and event.transaction_id != transaction_id:
                credit += max(0, int(payload.get('gained') or 0))
            credit = min(credit, max(0, int(payload.get('current') or 0)))
        elif event.event_type == 'RESOURCE_SPENT':
            credit = min(max(0, credit - int(payload.get('amount') or 0)),
                         max(0, int(payload.get('remaining') or 0)))
        elif event.event_type == 'RESOURCE_EXPIRED':
            credit = min(credit, max(0, int(payload.get('after') or 0)))
        elif event.event_type == 'RESOURCE_MAXIMUM_CHANGED':
            credit = min(credit, max(0, int(payload.get('current') or 0)))
    return credit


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


def native_resource_scope(engine: Any, context: dict[str, Any]):
    """Use the same provenance stack for accepted native reaction attacks."""
    if any(row.get("block") == "generate"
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
