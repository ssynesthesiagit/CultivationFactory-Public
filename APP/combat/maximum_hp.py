"""Evented, independently removable Hit Point maximum adjustments.

Keys identify condition instances (or another caller-owned lifetime). Recompute
from the unmodified maximum, so overlapping reductions at the floor do not lose
their magnitude. Current HP changes are explicit; removing a penalty never heals.
This is not damage or healing and does not fire either kind of rider.
"""
from .gate2_runtime_models import MaximumHPAdjustment


def constitution_hit_points(current, maximum, hp_delta):
    """Move both totals by a CON modifier delta × Overall CL.

    Loss of equipment cannot knock out a living creature, and changing gear
    does not revive a creature that is already down.
    """
    new_maximum = max(1, maximum + hp_delta)
    return (min(new_maximum, max(1, current + hp_delta)) if current > 0 else 0), new_maximum


def change(engine, target, key, amount, source_id, source_actor_id, *, label,
           current_delta=0, expiry_current_delta=0, current_floor=0):
    """Set a named signed adjustment; zero removes it. Returns the max-HP delta.

    Expiry policy belongs to the effect, not the engine. A current-HP floor only
    protects an already living target; expiry cannot revive a creature at zero.
    Callers reducing current HP to zero must resolve the resulting life state.
    """
    for value in (amount, current_delta, expiry_current_delta, current_floor):
        if type(value) is not int:
            raise ValueError('Hit Point adjustments require integers, not booleans')
    if not key or not source_id or not label or current_floor not in (0, 1):
        raise ValueError('Hit Point adjustment needs a key, source, label and floor of zero or one')
    previous = target.maximum_hp_adjustments.get(key)
    if not amount and previous is None:
        return 0
    proposed = dict(target.maximum_hp_adjustments)
    if amount:
        entry = MaximumHPAdjustment(amount=amount, source_id=source_id, source_actor_id=source_actor_id,
                                    expiry_current_delta=expiry_current_delta,
                                    current_floor=current_floor, label=label)
        if previous == entry:
            return 0  # Reapplying the same receipt cannot heal again.
        proposed[key] = entry
    else:
        del proposed[key]
    base = target.maximum_hp_base if target.maximum_hp_base is not None else target.maximum_hp
    before, hp_before = target.maximum_hp, target.current_hp
    after = max(1, base + sum(row.amount for row in proposed.values()))
    hp_after = min(after, max(current_floor if hp_before > 0 else 0, hp_before + current_delta))
    # Assignment validation must also hold between the two writes.
    target.current_hp = min(target.current_hp, after)
    target.maximum_hp = after
    target.current_hp = hp_after
    target.maximum_hp_base = base if proposed else None
    target.maximum_hp_adjustments = proposed
    engine._append_event('MAXIMUM_HP_CHANGED', source_id, actor_id=source_actor_id,
        target_ids=(target.entity_id,), payload={
            'key': key, 'maximum_before': before, 'maximum_after': after,
            'current_before': hp_before, 'current_after': hp_after,
            'base_after': target.maximum_hp_base,
            'adjustments_after': {k: v.model_dump(mode='json') for k, v in proposed.items()},
            'log': f'{label}: {target.display_name} now has {hp_after}/{after} Hit Points.'})
    return after - before


def expire(engine, target, key):
    row = target.maximum_hp_adjustments.get(key)
    if row is not None:
        change(engine, target, key, 0, row.source_id, row.source_actor_id,
               label=f'{row.label} ends', current_delta=row.expiry_current_delta,
               current_floor=row.current_floor)


def on_event(engine, event):
    if event.event_type == 'CONDITION_REMOVED':
        for aid in event.target_ids:
            expire(engine, engine.state.actors[aid], event.payload.get('instance_id'))


def lost(target, condition_id):
    """What the state of this id already takes from the creature's maximum."""
    return max((-row.amount for key, row in target.maximum_hp_adjustments.items()
                if key in target.conditions and target.conditions[key].condition_id == condition_id), default=0)


def bind(engine, target, condition, amount, *, label, current_delta=0, expiry_current_delta=0, current_floor=0):
    """Attach an adjustment to an already-recorded condition's exact lifetime.

    Returns the same signed maximum-HP delta :func:`change` returns, so a caller that has to log what the condition did
    does not have to measure the actor itself.
    """
    return change(engine, target, condition.instance_id, amount, condition.source_definition_id,
                  condition.source_actor_id, label=label, current_delta=current_delta,
                  expiry_current_delta=expiry_current_delta, current_floor=current_floor)


def max_hp(ctx, row):
    """"Its Hit Point maximum increases by twice your PB, and its current Hit Points by the same": both leave with the effect.
    ``adds_up``: the same effect again adds to what it already took from the maximum, instead of replacing it.
    ``already_lost``: the blow has taken these Hit Points; only the maximum follows."""
    from .typed_executor import CONDITION_PREFIX, default_subjects, effect_expiry

    amount, name = ctx.formula(row["formula"]), CONDITION_PREFIX + "max_hp." + ctx.source.rsplit(".", 1)[-1]
    each, name_it = amount, row.get("label")
    for subject in default_subjects(ctx, row):
        amount = each - lost(subject, name) if row.get("adds_up") else each
        label = name_it or f"{ctx.action.display_name}: Hit Point maximum {amount:+d}"
        ctx.engine._remove_condition(subject, name, ctx.source)
        ctx.engine._apply_condition(subject, name, ctx.source, ctx.actor.entity_id,
                                    expires_on=effect_expiry(ctx, row, subject, condition=True), data={"label": label})
        held = next(held for held in subject.conditions.values() if held.condition_id == name)
        current = 0 if row.get("already_lost") else amount
        bind(ctx.engine, subject, held, amount, label=label, current_delta=current, expiry_current_delta=-current, current_floor=1)


def restore(ctx, row):
    """Treat one identified loss. Reduce its own receipt so its expiry cannot refund the same points twice.
    ``end_loss`` ends this user's named loss on each target, runs ``effects`` on those whose maximum rose
    and heals the user by the total restored."""
    from dataclasses import replace
    from .effect_endings import may_change, treatment
    from .typed_executor import PREFIX, block_healing, default_subjects, run_effects

    if state := row.get('end_loss'):
        total = 0
        for subject in default_subjects(ctx, row):
            injury = next((c for c in subject.conditions.values() if c.condition_id == PREFIX + state
                           and c.source_actor_id == ctx.actor.entity_id), None)
            if injury and may_change(ctx, subject, injury):
                before = subject.maximum_hp
                ctx.engine._remove_condition_instance(subject, injury.instance_id, ctx.source, actor_id=ctx.actor.entity_id)
                if subject.maximum_hp > before:
                    total += subject.maximum_hp - before
                    run_effects(replace(ctx, target=subject, targets=[subject]), row['effects'])
        if total:
            block_healing(ctx, {'applies_to': 'self', 'flat': total})
        return

    for subject in default_subjects(ctx, row):
        for key, loss in subject.maximum_hp_adjustments.items():
            if loss.amount >= 0:
                continue
            injury = subject.conditions[key]
            if not may_change(ctx, subject, injury):
                break
            margin = treatment(ctx, subject, injury, row['check'])
            if margin >= 0:
                gain = change(ctx.engine, subject, key, min(0, loss.amount + row['amount']), ctx.source,
                              ctx.actor.entity_id, label=loss.label)
                if gain and margin >= 5 and row.get('heal'):
                    block_healing(replace(ctx, target=subject, targets=[subject]), {'applies_to': 'target', 'flat': gain})
            break
