"""Exact ending of one penalty and its explicitly linked native components.

Used by foundations3's optional relief. Producers such as Dreams record
`data.consequences` as exact dependent instance IDs, not broad condition names.
Only components with the same native source/owner/target may follow the parent;
ordinary unlinked conditions/modifiers use their existing one-instance ending.
This helper neither classifies penalties nor grants permission to end them.
"""

from typing import Any

from .condition_requirements import remove_instance, refresh_owned

CONDITION = "condition:typed.damage_taken_bonus"
PENDING = "condition:typed.damage_taken_bonus.pending"


def apply(ctx: Any, row: dict[str, Any]) -> None:
    """With damage_types (e.g. ["cold"]), add a component to the next damage, not a bonus to a roll."""
    from .typed_executor import effect_subjects, _effect_dice, _roll, effect_expiry

    amount = _roll(ctx, ctx.dice(_effect_dice(ctx, row), flat=int(row.get("amount") or 0), formula=row.get("formula")), "NEXT_DAMAGE_TAKEN")
    if amount <= 0:
        return
    data = {"amount": amount, "label": f"The first damage roll against it gains +{amount}"}
    if row.get("damage_types"):
        kind = row["damage_types"][0]
        data = {"amount": amount, "damage_type": kind.upper(), "label": f"+{amount} {kind} damage"}
    for target in effect_subjects(ctx, row, harmful=True):
        refresh_owned(ctx.engine, target, CONDITION, ctx.actor.entity_id, ctx.source)
        ctx.engine._apply_condition(target, CONDITION, ctx.source, ctx.actor.entity_id, expires_on=effect_expiry(ctx, row, target, condition=True),
                                    data=data)


def add(engine: Any, target: Any, amount: int, damage_type: str, source_definition_id: str | None, source_actor_id: str | None) -> int:
    held = [c for c in target.conditions.values() if c.condition_id == PENDING
            and c.data.get("damage_source") == source_definition_id
            and c.data.get("damage_actor") == source_actor_id]
    if not held:
        return 0
    amount = max(int(c.data.get("amount") or 0) for c in held)
    for c in held:
        remove_instance(engine, target, c.instance_id, "system:damage_taken_bonus.applied")
    return -amount  # same named benefit does not stack; all first rolls occurred


def rolled(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    payload = kwargs.get("payload") or {}
    if event_type == "DAMAGE_ROLLED":
        if not str(payload.get("reason") or "").startswith("DAMAGE:") or not payload.get("dice"):
            return
        source = engine.events[-1].source_definition_id
        for target_id in kwargs.get("target_ids") or ():
            target = engine.state.actors.get(target_id)
            if target is None:
                continue
            for held in list(target.conditions.values()):
                if held.condition_id != CONDITION or held.data.get("damage_type"):
                    continue
                remove_instance(engine, target, held.instance_id, "system:damage_taken_bonus.consumed")
                engine._apply_condition(target, PENDING, held.source_definition_id, held.source_actor_id, expires_on="END_OF_CURRENT_TURN",
                                        data={"amount": held.data.get("amount", 0), "damage_source": source,
                                              "damage_actor": kwargs.get("actor_id")})
    elif event_type == "DAMAGE_COMMITTED":
        completed_source = engine.events[-1].source_definition_id
        for target_id in kwargs.get("target_ids") or ():
            target = engine.state.actors.get(target_id)
            if target is not None:
                for held in list(target.conditions.values()):
                    if held.condition_id == PENDING and held.data.get("damage_source") == completed_source \
                            and held.data.get("damage_actor") == kwargs.get("actor_id"):
                        remove_instance(engine, target, held.instance_id, "system:damage_taken_bonus.finished")


from typing import Any


next_attack_ac_CONDITION = 'condition:typed.next_attack_ac'


def next_attack_ac_apply(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_amounts import by_cl
    from .typed_executor import effect_subjects, effect_expiry

    for target in effect_subjects(ctx, row, harmful=True):
        # Hollow the Armor does not stack with itself, including another user's application.
        ctx.engine._remove_condition(target, next_attack_ac_CONDITION, ctx.source)
        ctx.engine._apply_condition(target, next_attack_ac_CONDITION, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, row, target, condition=True),
            data={'amount': int(by_cl(row.get('flat_by_cl'), ctx.numbers, row['amount']))})


def armor_class(engine: Any, target: Any) -> int:
    # A next-attack penalty, and what a named state grants while it lasts ("rule": {"ac": 1}).
    return sum(int(c.data['amount']) if c.condition_id == next_attack_ac_CONDITION else int((c.data.get('rule') or {}).get('ac') or 0)
               for c in target.conditions.values())


def _spend_next_check(engine: Any, actor_id: Any, payload: dict[str, Any]) -> None:
    """One use of each "next check" mode that covered the check just rolled."""
    actor = engine.state.actors.get(actor_id)
    for iid, held in list(actor.conditions.items()) if actor is not None else ():
        rule = (held.data or {}).get('rule') or {}
        if not rule.get('check_mode') or not rule.get('next'):
            continue
        if not {payload.get('ability'), payload.get('skill'), 'ALL'} & set(rule['check_mode']):
            continue
        if rule['next'] > 1:
            held.data['rule'] = {**rule, 'next': rule['next'] - 1}
        else:
            engine._remove_condition_instance(actor, iid, 'system:next_check.consumed')


def consume(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    # ATTACK_ROLLED includes the already-computed target AC; consume on hit or miss.
    # A penalty created by the attack's later on-hit effects therefore survives for the next attack.
    if event_type == 'CHECK_ROLLED':
        payload = kwargs['payload']
        _spend_next_check(engine, kwargs.get('actor_id'), payload)
        if payload.get('target_skill'):
            _spend_next_check(engine, payload['target']['actor_id'], {'skill': payload['target_skill']})
    if event_type == 'ATTACK_ROLLED':
        for target_id in kwargs.get('target_ids') or ():
            target = engine.state.actors.get(target_id)
            if target is not None and any(c.condition_id == next_attack_ac_CONDITION for c in target.conditions.values()):
                engine._remove_condition(target, next_attack_ac_CONDITION, 'system:next_attack_ac.consumed')


from typing import Any

PENALTY = 'condition:typed.next_weapon_attack_penalty'


def apply_penalty(ctx, row):
    from .typed_executor import effect_expiry
    subject = ctx.target
    if subject is None:
        return
    for held in list(subject.conditions.values()):
        if held.condition_id == PENALTY and held.source_actor_id == ctx.actor.entity_id:
            drop_condition(ctx.engine, subject, held.instance_id, ctx.source)
    ctx.engine._apply_condition(subject, PENALTY, ctx.source, ctx.actor.entity_id,
        expires_on=effect_expiry(ctx, row, subject),
        data={'label': 'Disadvantage on your next weapon attack'})


def weapon_roll(engine, actor):
    frame = engine.d20_context()
    if not frame or frame.get('kind') != 'attack' or frame.get('actor_id') != actor.entity_id:
        return False
    return frame.get("attack_delivery") == "weapon"


def penalty_mode(engine, attacker, defender, intent, context):
    if any(c.condition_id == PENALTY for c in attacker.conditions.values()) and weapon_roll(engine, attacker):
        return {'mode': 'DISADVANTAGE'}
    return None


def spend_penalty(engine, event_type, kwargs):
    if event_type != 'ATTACK_ROLLED':
        return
    actor = engine.state.actors.get(kwargs.get('actor_id'))
    if actor is None or not any(c.condition_id == PENALTY for c in actor.conditions.values()) or not weapon_roll(engine, actor):
        return
    for held in list(actor.conditions.values()):
        if held.condition_id == PENALTY:
            drop_condition(engine, actor, held.instance_id, held.source_definition_id)



def drop_condition(engine: Any, creature: Any, instance_id: str, source: str) -> None:
    """Remove precisely one condition instance and retain its replay identity."""
    engine._remove_condition_instance(creature, instance_id, source)


def committed(engine, event_type, kwargs):
    """Nothing listens any more; gate4_engine still delivers to it."""
