"""Temporary HP availability for a damage packet and its early drop checks, and the bypass scope."""
from contextlib import contextmanager


@contextmanager
def scope(ctx, row):
    from .typed_executor import effect_subjects
    old = getattr(ctx.engine, "_temporary_hp_bypass", None)
    targets = frozenset(t.entity_id for t in effect_subjects(ctx, row, harmful=True))
    ctx.engine._temporary_hp_bypass = (targets, ctx.damage_source, ctx.actor.entity_id)
    try:
        yield
    finally:
        if old is None:
            ctx.engine.__dict__.pop("_temporary_hp_bypass", None)
        else:
            ctx.engine._temporary_hp_bypass = old


def allocation_scope(ctx, row):
    if row.get("type") == "damage" and row.get("bypass_temporary_hp") is True:
        return scope(ctx, row)
    return None


def bypass(engine, target, amount, kind, source, actor_id):
    held = getattr(engine, "_temporary_hp_bypass", None)
    if amount > 0 and held and target.entity_id in held[0] and held[1:] == (source, actor_id):
        return True
    return None


def available_temporary_hp(engine, target, amount, source_actor_id, *, source_id=None, damage_type=''):
    if source_id is None:
        from .ext.damage_delivery import identity
        source_id = identity(engine)
    return 0 if bypass(engine, target, amount, damage_type, source_id, source_actor_id) else target.temporary_hp


def lethal_threshold(engine, target, amount, source_actor_id, *, source_id=None, damage_type=''):
    """Return HP damage after this packet's actual Temporary HP eligibility."""
    temporary = available_temporary_hp(engine, target, amount, source_actor_id,
                                       source_id=source_id, damage_type=damage_type)
    return max(0, amount - min(temporary, max(0, amount)))


def maximum_packet_before_hp_floor(engine, target, amount, floor, source_actor_id, *, source_id=None, damage_type=''):
    """Maximum packet size that leaves the target at ``floor`` HP."""
    temporary = available_temporary_hp(engine, target, amount,
                                       source_actor_id, source_id=source_id, damage_type=damage_type)
    return min(max(0, amount), temporary) + max(0, target.current_hp - floor)
