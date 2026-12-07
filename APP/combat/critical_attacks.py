"""Native pre-damage critical policy and scoped compatibility for typed providers."""
from contextlib import contextmanager


def hits(natural, total, armor_class, threshold=20):
    """The shared current/replacement attack outcome; natural 1 always misses."""
    return natural != 1 and (natural >= threshold or total >= armor_class)


@contextmanager
def typed_scope(ctx, target, spec, effect):
    engine = ctx.engine
    previous = getattr(engine, '_typed_critical_scope', None)
    old_spec, old_effect = getattr(ctx, 'attack_spec', None), getattr(ctx, 'attack_effect', None)
    engine._typed_critical_scope = (ctx, target, spec)
    ctx.attack_spec, ctx.attack_effect = spec, effect
    try:
        yield
    finally:
        ctx.attack_spec, ctx.attack_effect = old_spec, old_effect
        engine._typed_critical_scope = previous


def lowest(engine, attacker, target, spec, *, typed_ctx=None):
    from .ext.critical_hits import own_rows
    answers = []
    frame = getattr(engine, '_typed_critical_scope', None)
    if typed_ctx is None and frame and frame[0].actor is attacker and frame[1] is target and frame[2] is spec:
        typed_ctx = frame[0]
    if typed_ctx is not None:
        answer = own_rows(typed_ctx, target)
        if answer is not None:
            answers.append(answer)
    if any(type(answer) is not int or not 2 <= answer <= 20 for answer in answers):
        raise ValueError('critical range requires an integer from 2 through 20')
    return min([20, *answers])


def qualifies(engine, attacker, target, spec, roll, intent, threshold):
    """Query additional critical causes only after a confirmed hit; never makes a hit."""
    from .ext.standard_conditions import critical_condition
    answer = critical_condition(engine, attacker, target, spec, roll, intent)
    if answer is not None and type(answer) is not bool:
        raise ValueError('attack_critical_qualification requires a boolean')
    return (roll.natural_result or 0) >= threshold or answer is True


def resolve(engine, attacker, target, spec, roll, intent, source, threshold, *, qualified=None):
    from .ext.attack_modifiers import selected_roll_bonus
    from .ext.paid_hit import confirmed_paid_roll
    critical = qualifies(engine, attacker, target, spec, roll, intent, threshold) if qualified is None else qualified
    if threshold != 20 or critical and (roll.natural_result or 0) < threshold:
        engine._append_event('ATTACK_CRITICAL_RESOLVED', source, actor_id=attacker.entity_id,
                             target_ids=(target.entity_id,), payload={'roll_id': roll.roll_id,
                             'critical_threshold': threshold, 'critical': critical, 'cancelled': False})
    spec['resolved_critical_cancelled'] = False
    if spec.get('normal_damage_replaced'):
        # Explicit whole-packet replacements suppress normal damage-roll riders.
        # Non-damage hit triggers still resolve through the normal caller.
        return critical
    # Consent belongs to the confirmed hit, before its damage roll and defenses.
    bonuses = [value for value in (selected_roll_bonus(engine, attacker, target, spec, intent, source),
                                   confirmed_paid_roll(engine, attacker, target, spec, intent, source))
               if value is not None]
    if any(type(value) is not int for value in bonuses):
        raise ValueError('confirmed_hit_roll_bonus requires an integer')
    if bonuses and spec.get('damage') is not None:
        dice = spec['damage']
        spec['damage'] = dice.model_copy(update={'modifier': dice.modifier + sum(bonuses)})
    return critical
