"""One evented standing transition, shared by turn starts and explicit abilities."""

SOURCE = 'system:combat.stand_up'
RESTRAINT = 'condition:typed.cannot_stand'


def may_stand(engine, actor):
    if any(c.data.get('cannot_stand') is True for c in actor.conditions.values()):
        return False
    return None


def cannot_stand(ctx, eff):
    target = ctx.target or ctx.actor
    ctx.engine._apply_condition(target, RESTRAINT, ctx.source, ctx.actor.entity_id,
        expires_on=eff['expires_on'], data={'cannot_stand': True, 'label': eff['label']})


def prone_conditions(actor):
    """Return conditions whose rule ends on standing, regardless of expiry.

    Typed conditions use the shared rule-instance reader (including inline
    rules and suppression). The character runtime's core conditions use the
    same named rules, without changing their serialized IDs or deadlines.
    """
    from .typed_executor import condition_rule_instances, rules
    instances = condition_rule_instances(actor)
    resolved = {condition.instance_id for condition, _rule in instances}
    table = rules()['conditions']
    for condition in actor.conditions.values():
        if (condition.condition_id.startswith('condition:core.') and condition.instance_id not in resolved
                and not condition.data.get('suppressed')):
            name = condition.condition_id.removeprefix('condition:core.')
            instances.append((condition, table.get(name, {})))
    return [condition for condition, rule in instances if rule.get('ends_on_stand_up')]


def walking_extra(engine, actor):
    """Condition-defined extra feet per foot walked; duplicate conditions do not stack."""
    from .typed_executor import condition_rules
    return max((int(row.get('walking_extra_cost', 0)) for row in condition_rules(actor)), default=0)


def allows_jumping(actor):
    """Pure condition restriction, independent of extra walking costs."""
    from .typed_executor import condition_rules
    return not any(row.get('no_jumping') for row in condition_rules(actor))


def _standing_cost_parts(engine, actor, *, cost=None, ignore_speed=False):
    """Return the standing base and additive burdens after pure eligibility checks."""
    from .ext.general_combat_riders import standing_extra
    from .source_compilation import stand_cost
    if not prone_conditions(actor) or not actor.active or actor.life_state is not None:
        return None
    speed = engine._effective_speed(actor)
    if speed <= 0 and not ignore_speed:
        return None
    if may_stand(engine, actor) is False:
        return None
    if cost is not None:
        if type(cost) is not int or cost < 0:
            raise ValueError('standing cost must be a nonnegative integer')
        return cost, 0
    base = speed // 2
    answer = stand_cost(engine, actor, base)
    if answer is not None:
        if type(answer) is not int or answer < 0:
            raise ValueError('stand_cost must return None or a nonnegative integer')
        base = min(base, answer)
    extra = standing_extra(engine, actor) or 0
    if type(extra) is not int or extra < 0:
        raise ValueError('stand_extra_cost must return None or a nonnegative integer')
    return base, extra


def standing_cost(engine, actor, *, cost=None, ignore_speed=False, include_offers=True, check_budget=True):
    """Pure eligibility/cost query shared by offers and the standing transition.

    An explicit cost bypasses cost providers, not standing vetoes. ignore_speed
    permits standing at zero Speed; neither override bypasses the movement budget.
    Return None when ineligible, otherwise nonnegative integer feet (including 0).
    ``include_offers`` no longer changes the price (no engine rule offers a cheaper stand).
    """
    parts = _standing_cost_parts(engine, actor, cost=cost, ignore_speed=ignore_speed)
    if parts is None:
        return None
    total = sum(parts)
    return total if not check_budget or actor.movement_remaining_ft >= total else None


def stand_up(engine, actor, *, source_id=SOURCE, cost=None, ignore_speed=False):
    """Stand once, remove all Prone instances, then publish STOOD_UP.

    Explicit abilities may supply a cost and ignore zero Speed, but cannot bypass
    a stand_allowed veto. Ordinary standing requires positive effective Speed.
    No eligible Prone, no allowance, or a veto makes no changes and emits no event.
    """
    parts = _standing_cost_parts(engine, actor, cost=cost, ignore_speed=ignore_speed)
    cost = None if parts is None else sum(parts)
    # Every path, including an explicit ability supplied cost, must fit the
    # actor's remaining movement before any conditions or events are changed.
    if cost is not None and actor.movement_remaining_ft < cost:
        cost = None
    if cost is None:
        return False
    conditions = prone_conditions(actor)
    before = actor.movement_remaining_ft
    actor.movement_remaining_ft -= cost
    for condition in conditions:
        del actor.conditions[condition.instance_id]
        engine._append_event('CONDITION_REMOVED', source_id, actor_id=actor.entity_id,
            target_ids=(actor.entity_id,), payload={'instance_id': condition.instance_id,
                'condition_id': condition.condition_id, 'checkpoint': 'STAND_UP'})
    engine._append_event('STOOD_UP', source_id, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
        payload={'movement_before': before, 'movement_after': actor.movement_remaining_ft, 'cost_ft': cost,
                 'log': f'{actor.display_name} stands up, spending {cost} feet of movement.'})
    return True
