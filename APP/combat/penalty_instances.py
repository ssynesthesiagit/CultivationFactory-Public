"""Exact ending of one penalty and its explicitly linked native components.

Used by foundations3's optional relief. Producers such as Dreams record
`data.consequences` as exact dependent instance IDs, not broad condition names.
Only components with the same native source/owner/target may follow the parent;
ordinary unlinked conditions/modifiers use their existing one-instance ending.
This helper neither classifies penalties nor grants permission to end them.
"""


def modifier_penalty(modifier):
    """True/False for known native harm/benefit, None for GM-classified semantics.

    Field names here are engine mechanics, not source names or damage guesses.
    Unknown compound modifiers need the source consumer's explicit GM facts.
    This pure contract is shared by admission and exact-instance relief.
    """
    field, value = modifier['target_field'], modifier['value']
    if modifier['operation'] != 'ADD':
        return None
    if field in {'speed_ft', 'armor_class', 'armor_class_vs_melee', 'armor_class_vs_ranged', 'armor_class_vs_weapons',
                 'attack_bonus', 'attack_roll', 'saving_throw_bonus', 'eye_sense_range',
                 'next_qualifying_attack_damage'} and type(value) is int:
        return value < 0
    if field in {'attack_mode', 'attack_mode_vs', 'check_mode', 'save_mode'}:
        return value == 'DISADVANTAGE'
    if field == 'incoming_attack_mode':
        return value == 'ADVANTAGE'
    if field in {'damage_resistance', 'damage_immunity', 'condition_immunity', 'damage_resistance_next'}:
        return False
    if field in {'speed_halved', 'healing_reduction', 'resistance_suppressed'}:
        return True
    return None


def end_instance(engine, subject, instance_id, source, *, seen=None):
    seen = set() if seen is None else seen
    if instance_id in seen:
        return False
    seen.add(instance_id)
    parent = subject.conditions.get(instance_id) or subject.modifiers.get(instance_id)
    if parent is None:
        return False
    children = list(getattr(parent, 'data', {}).get('consequences') or ())
    remove = engine._remove_condition_instance if instance_id in subject.conditions else engine._remove_modifier_instance
    if not remove(subject, instance_id, source):
        return False
    for key in children:
        child = subject.conditions.get(key) or subject.modifiers.get(key)
        if child is not None and (child.source_definition_id, child.source_actor_id, child.target_id) == (
                parent.source_definition_id, parent.source_actor_id, parent.target_id):
            end_instance(engine, subject, key, source, seen=seen)
    return True




from typing import Any

from .condition_requirements import remove_instance, refresh_owned

CONDITION = "condition:typed.damage_taken_bonus"
PENDING = "condition:typed.damage_taken_bonus.pending"


def apply(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import _default_subject, _effect_dice, _roll, effect_expiry

    amount = _roll(ctx, ctx.dice(_effect_dice(ctx, row), flat=int(row.get("amount") or 0), formula=row.get("formula")), "NEXT_DAMAGE_TAKEN")
    if amount <= 0:
        return
    for target in _default_subject(ctx, row, harmful=True):
        refresh_owned(ctx.engine, target, CONDITION, ctx.actor.entity_id, ctx.source)
        ctx.engine._apply_condition(target, CONDITION, ctx.source, ctx.actor.entity_id, expires_on=effect_expiry(ctx, row, target, condition=True),
                                    data={"amount": amount, "label": f"The first damage roll against it gains +{amount}"})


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
                if held.condition_id != CONDITION:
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
    from .typed_executor import _default_subject, effect_expiry

    for target in _default_subject(ctx, row, harmful=True):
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
        if held.condition_id != 'condition:typed.check_mode' or not rule.get('next'):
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
        _spend_next_check(engine, kwargs.get('actor_id'), kwargs.get('payload') or {})
    if event_type == 'ATTACK_ROLLED':
        for target_id in kwargs.get('target_ids') or ():
            target = engine.state.actors.get(target_id)
            if target is not None and any(c.condition_id == next_attack_ac_CONDITION for c in target.conditions.values()):
                engine._remove_condition(target, next_attack_ac_CONDITION, 'system:next_attack_ac.consumed')


from typing import Any


PREFIX = "condition:typed.mark.next_damage_bonus:"


def hostile_choices(info: dict) -> list | None:
    """Add the hostile domain to this effect's existing ally/self domain.

    Both actions retain the original economy, costs, source and duration.
    """
    out = []
    for action in info["actions"]:
        typed = (action.parameters or {}).get("typed") or {}
        if action.target_kind != "ALLY_OR_SELF" or not any(
                row.get("type") == "next_damage_bonus" for row in typed.get("effects") or []):
            continue
        out.append(action.model_copy(update={
            "source_definition_id": action.source_definition_id + ".hostile",
            "target_kind": "HOSTILE_ENTITY"}))
    return out or None


def supported_targets(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    if any(row.get("type") == "next_damage_bonus" for row in typed.get("effects") or []):
        if any(target_id not in getattr(engine, "typed_actor_ids", set()) for target_id in candidate.target_ids):
            return False
    return None


def qualifying(engine: Any, data: dict, kind: str, source: str | None) -> bool:
    action = engine.action_catalog.get(source or "")
    typed = (action.parameters or {}).get("typed") or {} if action else {}
    return (str(kind).lower() in data.get("damage_types", [])
            or typed.get("aspect") in data.get("aspects", []))


def consumed(engine: Any, target: Any, state: Any) -> bool:
    """Read actual commits, including those made inside another event hook."""
    data = state.data or {}
    for event in reversed(engine.events):
        if event.sequence <= int(data.get("after_sequence", 0)):
            break
        if (event.event_type == "DAMAGE_COMMITTED" and target.entity_id in event.target_ids
                and int(event.payload.get("reduced_to", 0)) > 0
                and qualifying(engine, data, event.payload.get("damage_type", ""), event.source_definition_id)):
            return True
    return False


def next_damage_bonus_apply(ctx: Any, eff: dict) -> None:
    from .typed_executor import _default_subject, effect_expiry
    from .on_hit_data import remove_benefit_condition

    group = str(eff.get("singleton") or "")
    if not ctx.typed.get("source") or not group:
        return
    cid = PREFIX + group
    bonus = ctx.numbers.get("pb", 2) if eff.get("bonus") == "pb" else int(eff.get("bonus", 0))
    for target in _default_subject(ctx, eff, harmful=False):
        # The locked native/object damage paths have no additive seam.
        if target.entity_id not in getattr(ctx.engine, "typed_actor_ids", set()):
            continue
        for state in list(target.conditions.values()):
            if state.condition_id == cid:
                remove_benefit_condition(ctx.engine, target, state, "REPLACED")
        ctx.engine._apply_condition(target, cid, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, eff, target, condition=True),
            data={"bonus": int(bonus), "damage_types": list(eff.get("damage_types") or []),
                  "aspects": list(eff.get("aspects") or []),
                  "after_sequence": ctx.engine.events[-1].sequence if ctx.engine.events else 0,
                  "label": ctx.action.display_name})


def bonus(engine: Any, target: Any, amount: int, kind: str, source: str | None, actor_id: str | None) -> int:
    return sum(int((state.data or {}).get("bonus", 0)) for state in target.conditions.values()
               if state.condition_id.startswith(PREFIX) and not consumed(engine, target, state)
               and qualifying(engine, state.data or {}, kind, source))


def clear_consumed(engine: Any, target: Any) -> None:
    from .on_hit_data import remove_benefit_condition

    for state in list(target.conditions.values()):
        if state.condition_id.startswith(PREFIX) and consumed(engine, target, state):
            remove_benefit_condition(engine, target, state, "CONSUMED")


def committed(engine: Any, event_type: str, kwargs: dict) -> None:
    if event_type != "DAMAGE_COMMITTED":
        return
    for target_id in kwargs.get("target_ids") or ():
        target = engine.state.actors.get(target_id)
        if target is not None:
            clear_consumed(engine, target)


def sweep(engine: Any, actor: Any) -> None:
    for target in engine.state.actors.values():
        clear_consumed(engine, target)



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


# ---- folded from combat/ext/condition_events.py ----

def drop_condition(engine: Any, creature: Any, instance_id: str, source: str) -> None:
    """Remove precisely one condition instance and retain its replay identity."""
    engine._remove_condition_instance(creature, instance_id, source)
