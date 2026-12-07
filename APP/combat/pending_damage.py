"""Transactional packet context shared by reaction ranking and numeric responses.

Devouring Return and other source-sensitive reductions consume this contract.
Contexts and query caches are ephemeral; only consumers' ordinary events/state
are persisted. Nested packets restore the enclosing context, including on pause.
``packet_scratch`` is that same nesting for per-packet bookkeeping: it holds only
what one packet's own resolution may read, never fight state.
"""
from contextlib import contextmanager
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class PendingDamage:
    amount: int
    damage_type: str
    pressure_kind: str
    source_id: str
    source_actor_id: str | None
    target_id: str
    hostile: bool
    source_wounded: bool
    source_flags: frozenset[str]
    event_sequence: int
    transaction_id: str | None
    resources_before: tuple
    hp_before: int

    def resource_before(self, actor_id, resource_id):
        return dict(dict(self.resources_before).get(actor_id, ())).get(resource_id, 0)


def resources(engine):
    return tuple((a.entity_id, tuple(sorted(a.resources.items()))) for a in engine.state.actors.values())


def current(engine):
    """Current immutable damage/drain context, or None outside its transaction."""
    return getattr(engine, '_pending_damage_context', None)


def packet_scratch(engine):
    """Transient scratch shared by everyone reading the damage packet in flight.

    ``scope`` installs an empty one for every packet and restores the enclosing
    packet's on the way out, so a nested packet starts empty and a return to the
    enclosing packet finds its own entries exactly as it left them. Keys belong to
    the caller. Scratch lives and dies with its packet and is never saved, so it
    holds in-flight values only, never fight state.
    """
    return getattr(engine, '_pending_damage_scratch', None)


@contextmanager
def scope(engine, target, amount, damage_type, source_id, source_actor_id, *, pressure_kind='damage', source_flags=()):
    if type(amount) is not int or not isinstance(pressure_kind, str) or not pressure_kind:
        raise ValueError('Pending damage requires an integer amount and a named pressure kind')
    if any(not isinstance(flag, str) or not flag for flag in source_flags):
        raise ValueError('Pending damage source flags must be names')
    # Producers may seal intent/exclusion facts on an action as well as pass
    # them explicitly for one packet. Never infer intent from damage or names.
    action = engine.action_catalog.get(source_id)
    metadata = (action.parameters.get('typed') or {}) if action is not None else {}
    declared = metadata.get('damage_source_flags') or ()
    if not isinstance(declared, (list, tuple)) or any(type(flag) is not str or not flag for flag in declared):
        raise ValueError('Damage source flags must be a sequence of names')
    source_flags = (*source_flags, *declared)
    source = engine.state.actors.get(source_actor_id)
    packet = PendingDamage(max(0, amount), str(damage_type), pressure_kind, source_id, source_actor_id,
        target.entity_id, bool(source and source.team_id != target.team_id),
        bool(source and source.current_hp < source.maximum_hp), frozenset(source_flags),
        engine.state.event_sequence, getattr(engine, '_transaction_id', None), resources(engine), target.current_hp)
    previous = (current(engine), packet_scratch(engine))
    engine._pending_damage_context, engine._pending_damage_scratch = packet, {}
    try:
        yield packet
    finally:
        engine._pending_damage_context, engine._pending_damage_scratch = previous


def prepare(engine, pending, intent):
    """Record the pending amount on the current packet, before ranking, consent or numeric use."""
    packet = current(engine)
    if packet is None:
        return
    engine._pending_damage_context = replace(packet, amount=pending)


def answer(engine, row):
    """(eligible, reduction bonus) of a damage reaction row for this packet: no engine rule narrows it."""
    return True, 0
