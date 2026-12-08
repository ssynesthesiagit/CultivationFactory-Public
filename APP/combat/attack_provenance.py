"""Pure delivery descriptors shared by attack defense, tactical cover and wall cover.

Only the resolving packet (or an explicitly supplied catalogue action for a
preview) is authoritative. Range is never evidence of weapon delivery. These
immutable query values are transient and never enter a fight's saved state.
"""
from collections.abc import Mapping
from types import MappingProxyType
from .weapon_delivery import delivery_kind, weapon_identity


def _freeze(value):
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return None


def describe(engine, actor, spec, source_id=None):
    """Describe the actual spec without d20_context, a scope, or any mutation."""
    source = source_id or spec.get('source_definition_id')
    delivering_source = spec.get('source_definition_id') or source
    action = engine.action_catalog.get(delivering_source)
    parameters = spec.get('parameters')
    if parameters is None:
        parameters = action.parameters if action else {}
    typed = spec.get('typed')
    if typed is None:
        typed = parameters.get('typed') or {}
    effect = (spec.get('checkpoint_context') or {}).get('effect')
    # Native actions may retain typed equipment metadata, but not a particular
    # effect: never substitute the first effect for the actual resolving one.
    delivery = delivery_kind(typed, effect, parameters)
    opportunity = typed.get('opportunity_of') or parameters.get('opportunity_of')
    explicit = any(typed.get(key) or parameters.get(key) for key in ('weapon_source_id', 'delivered_by', 'opportunity_of'))
    identity = weapon_identity(engine, delivering_source, typed, parameters) if delivery == 'weapon' or explicit else None
    return _freeze({'source_id': source, 'delivering_source_id': delivering_source, 'actor_id': actor.entity_id,
                    'parameters': parameters, 'typed': typed, 'effect': effect,
                    'ranged': spec.get('range_ft') is not None,
                    'range_ft': spec.get('range_ft'), 'reach_ft': spec.get('reach_ft'),
                    'delivery': delivery,
                    'weapon_source_id': str(identity).split('#', 1)[0] if identity else None,
                    'opportunity_of': opportunity})


def ranged_attacks(engine, actor):
    """Known possessed ranged attacks, independent of current turn economy.

    Disabled/dropped weapons are excluded. Mixed typed actions supply one
    descriptor per attack effect; no candidate generation or defense recursion.
    """
    disabled = {c.data.get('disables_action') for c in actor.conditions.values()}
    held = {c.data.get('disables_action') for a in engine.state.actors.values()
            for c in a.conditions.values() if c.data.get('held_by') == actor.entity_id}
    for source in actor.action_ids:
        action = engine.action_catalog.get(source)
        if action is None or action.range_ft is None or source.split('#', 1)[0] in disabled:
            continue
        required = action.parameters.get('requires_held_weapon')
        if required and required not in held:
            continue
        typed = action.parameters.get('typed') or {}
        # Catalogue range is also used for melee reach. Delivery follows the
        # actual typed packet; retain catalogue long range for threat distance.
        if action.resolution_kind == 'TYPED' and typed.get('range_ft') is None:
            continue
        effects = [e for e in typed.get('effects') or () if e.get('type') == 'attack']
        if action.resolution_kind != 'TYPED':
            effects = [None] if action.resolution_kind == 'ATTACK' else []
        for effect in effects:
            yield describe(engine, actor, {'parameters': action.parameters,
                'range_ft': action.range_ft, 'reach_ft': action.reach_ft,
                'checkpoint_context': {'effect': effect}}, source)


from contextlib import contextmanager
from contextvars import ContextVar


_CURRENT = ContextVar("resolved_typed_attack", default=None)


def current(engine):
    """Return this engine's active attack, or None outside typed resolution."""
    frame = _CURRENT.get()
    return frame if frame is not None and frame["engine"] is engine else None


def retarget(engine, previous, target):
    """Keep the active typed roll frame bound to a same-roll cover recipient."""
    from dataclasses import replace
    frame = current(engine)
    if frame is None or frame['target_id'] != previous.entity_id:
        return
    ctx = frame['context']
    snapshots = ctx.damage_cache.get('_marks_at_hit', {})
    if previous.entity_id in snapshots:
        from .typed_executor import bears_mark
        snapshots[target.entity_id] = {name: bears_mark(target, ctx.actor.entity_id, name)
                                       for name in snapshots[previous.entity_id]}
    frame['target_id'] = target.entity_id
    frame['context'] = replace(ctx, target=target, targets=[target])


@contextmanager
def resolving(ctx, target, effect):
    frame = {"engine": ctx.engine, "actor_id": ctx.actor.entity_id,
             "target_id": target.entity_id, "source": ctx.source,
             "effect": effect, "roll_id": "", "context": ctx}
    token = _CURRENT.set(frame)
    try:
        yield frame
    finally:
        try:
            from .ext.next_attack_damage import finish
            finish(frame['context'], ctx.engine.state.actors[frame['target_id']], effect, frame["roll_id"])
        finally:
            _CURRENT.reset(token)


def record_roll(engine, event_type, kwargs):
    if event_type == "ATTACK_ROLLED":
        capture_roll(engine, kwargs)


def capture_roll(engine, kwargs):
    """Bind the actual event to its scope, independent of hook import order."""
    frame = current(engine)
    if frame is None:
        return None
    payload = kwargs.get("payload") or {}
    if (kwargs.get("actor_id") == frame["actor_id"]
            and tuple(kwargs.get("target_ids") or ()) == (frame["target_id"],)
            and str(payload.get("reason") or "").rsplit(":", 1)[0] == "ATTACK:" + frame["source"]):
        frame["roll_id"] = str(payload["roll_id"])
        return frame
    return None
