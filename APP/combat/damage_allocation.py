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
    if row.get("type") in ("damage", "extra_damage") and row.get("bypass_temporary_hp") is True:
        return scope(ctx, row)
    return None


def bypass(engine, target, amount, kind, source, actor_id):
    held = getattr(engine, "_temporary_hp_bypass", None)
    if amount > 0 and held and target.entity_id in held[0] and held[1:] == (source, actor_id):
        return True
    return None


def available_temporary_hp(engine, target, amount, source_actor_id, *, source_id=None, damage_type=''):
    if source_id is None:
        from .damage_context import identity
        source_id = identity(engine)
    return 0 if bypass(engine, target, amount, damage_type, source_id, source_actor_id) else target.temporary_hp


def lethal_threshold(engine, target, amount, source_actor_id, *, source_id=None, damage_type=''):
    """Return HP damage after this packet's actual Temporary HP eligibility."""
    temporary = available_temporary_hp(engine, target, amount, source_actor_id,
                                       source_id=source_id, damage_type=damage_type)
    return max(0, amount - min(temporary, max(0, amount)))


def maximum_packet_before_hp_floor(engine, target, amount, floor, source_actor_id):
    """Maximum packet size that leaves the target at ``floor`` HP."""
    temporary = available_temporary_hp(engine, target, amount,
                                       source_actor_id)
    return min(max(0, amount), temporary) + max(0, target.current_hp - floor)


def _stands_with(engine, held):
    """Everybody who bears the same ``falls_last`` state and stands within its feet of whoever gave it, that one too or nobody."""
    feet = held.data["rule"]["falls_last"]
    giver = engine.state.actors[held.source_actor_id]
    row = [who for who in engine.state.actors.values() if who.active and who.current_hp > 0 and engine._distance_actor_to_actor(giver, who) <= feet
           and any(c.condition_id == held.condition_id and c.source_actor_id == held.source_actor_id for c in who.conditions.values())]
    return row if giver in row else []


def falls_last(target):
    return next((c for c in target.conditions.values() if (c.data.get("rule") or {}).get("falls_last")), None)


def stood_by(engine, who):
    """The HP that must go before this creature falls: its own, or those of everybody who stands for it."""
    held = falls_last(who)
    row = _stands_with(engine, held) if held else []
    return sum(one.current_hp for one in row) if who in row else who.current_hp


def nobody_falls(engine, target, loss, kind, dealer, depth):
    """Rule word ``falls_last`` (feet): nobody of those who bear the state falls while one has more than 1 HP. Whoever would
    drop keeps 1, and the rest goes to the one with the most HP, and on from there. Once all are at 1, the next blow fells all.
    What ``target`` itself loses comes back."""
    held = falls_last(target)
    row = _stands_with(engine, held) if held else []
    if target not in row:
        return loss
    left = {who.entity_id: who.current_hp for who in row}
    share = dict.fromkeys(left, 0)
    share[target.entity_id], rest = target.current_hp - 1, loss - target.current_hp + 1
    left[target.entity_id] = 1
    if target.current_hp == 1 and max(left.values()) == 1:
        for who in row:
            engine._remove_condition_instance(who, next(c.instance_id for c in who.conditions.values() if c.condition_id == held.condition_id), held.source_definition_id)
        share, left = dict.fromkeys(left, 1), {}
        share[target.entity_id] = loss
    while rest > 0 and left and max(left.values()) > 1:
        fullest = max(left, key=left.get)
        taken = min(rest, left[fullest] - 1)
        share[fullest], left[fullest], rest = share[fullest] + taken, left[fullest] - taken, rest - taken
    for who in row:
        if who is not target and share[who.entity_id]:
            engine._commit_damage(who, share[who.entity_id], kind, held.source_definition_id, dealer, None,
                                  reaction_depth=depth + 1, source_flags=("unreducible", "transferred"))
    return share[target.entity_id]
