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
    if field in {'speed_ft', 'armor_class', 'armor_class_vs_melee', 'armor_class_vs_ranged',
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

from .ext.condition_ownership import remove_instance, refresh_owned

CONDITION = "condition:typed.damage_taken_bonus"
PENDING = "condition:typed.damage_taken_bonus.pending"


def apply(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import _default_subject, effect_expiry

    amount = int(row.get("amount") or 0) + int(ctx.formula(row.get("formula")))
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
    from .typed_executor import _default_subject, effect_expiry

    for target in _default_subject(ctx, row, harmful=True):
        # Hollow the Armor does not stack with itself, including another user's application.
        ctx.engine._remove_condition(target, next_attack_ac_CONDITION, ctx.source)
        ctx.engine._apply_condition(target, next_attack_ac_CONDITION, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, row, target, condition=True),
            data={'amount': int(row['amount'])})


def armor_class(engine: Any, target: Any) -> int:
    return sum(int(c.data['amount']) for c in target.conditions.values() if c.condition_id == next_attack_ac_CONDITION)


def consume(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    # ATTACK_ROLLED includes the already-computed target AC; consume on hit or miss.
    # A penalty created by the attack's later on-hit effects therefore survives for the next attack.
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
            or typed.get("sphere") in data.get("spheres", []))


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
    from .ext.riders_shared import remove_benefit_condition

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
                  "spheres": list(eff.get("spheres") or []),
                  "after_sequence": ctx.engine.events[-1].sequence if ctx.engine.events else 0,
                  "label": ctx.action.display_name})


def bonus(engine: Any, target: Any, amount: int, kind: str, source: str | None, actor_id: str | None) -> int:
    return sum(int((state.data or {}).get("bonus", 0)) for state in target.conditions.values()
               if state.condition_id.startswith(PREFIX) and not consumed(engine, target, state)
               and qualifying(engine, state.data or {}, kind, source))


def clear_consumed(engine: Any, target: Any) -> None:
    from .ext.riders_shared import remove_benefit_condition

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
    from .ext.condition_events import drop_condition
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
    from .ext.condition_events import drop_condition
    for held in list(actor.conditions.values()):
        if held.condition_id == PENALTY:
            drop_condition(engine, actor, held.instance_id, held.source_definition_id)


# ---- W3-L6 next_attack_damage: folded from reference/addons/combat/ext/next_attack_damage.py ----
# A creature's next attack roll deals reduced damage (riders lane 2, 2026-09-29: Bell-Ringing Body Shot, "the target's next attack
# roll before the end of its next turn deals reduced damage equal to twice your Proficiency Bonus").
#
#     {"type": "next_attack_damage", "applies_to": "target", "amount": "twice_pb", "duration": "until_end_of_next_turn"}
#
# puts the condition ``condition:typed.next_attack_damage`` on the affected creature (``amount``: a number, "pb" or "twice_pb" -- the
# Proficiency Bonus is the user's).  Its next attack roll is the first one it makes after that: a miss uses it up; a hit has its damage
# reduced (the attack's own damage, the first packet it deals, never below 0) and uses it up; it also ends at the printed deadline.
# Only an attack roll is affected -- a save technique or a damage-over-time tick the creature causes is not.
#
# The reduction is taken in ``source_damage_reduction`` (combat/typed_reactions.defend), before transfers or recipient defenses.
# The engine runs that hook for a Factory fighter that is
# hit, so an attacker that is a Factory fighter or an NPC is reduced the same way; a hit on an NPC target is not reduced (the
# engine's own damage commit does not run the hook there).
#
# Deterministic and evented: the condition is applied and removed with the engine's own methods; the "this attack was already rolled
# once" note is a turn flag whose key contains ``_round_`` (restored on reload).

NEXT_ATTACK_DAMAGE_CONDITION = "condition:typed.next_attack_damage"
SEEN = "_round_next_attack_damage_seen"


def _amount(ctx: Any, row: dict[str, Any]) -> int:
    value = row.get("amount")
    pb = int(ctx.numbers.get("pb") or 2)
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value or "pb").lower().replace(" ", "_")
    return pb * 2 if text in ("twice_pb", "2pb", "double_pb") else pb


def apply_next_attack_damage(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import _default_subject, effect_expiry

    amount = _amount(ctx, row)
    # The label (the condition pill) says what it does; the name is the printed option it was chosen as
    # (Bell-Ringing Body Shot's "Softened blows"), which the fight log calls it by.
    data = {"amount": amount, "label": f"Its next attack roll deals {amount} less damage"}
    if row.get("option"):
        data["name"] = str(row["option"])
    for target in _default_subject(ctx, row, harmful=True):
        refresh_owned(ctx.engine, target, NEXT_ATTACK_DAMAGE_CONDITION, ctx.actor.entity_id, ctx.source)
        ctx.engine._apply_condition(target, NEXT_ATTACK_DAMAGE_CONDITION, ctx.source, ctx.actor.entity_id, expires_on=effect_expiry(ctx, row, target, condition=True),
                                    data=dict(data))


def _held(actor: Any) -> Any | None:
    return next((condition for condition in actor.conditions.values() if condition.condition_id == NEXT_ATTACK_DAMAGE_CONDITION), None)


def roll_seen(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """The holder's attack roll: a second one finds the condition already used (no roll it made is affected but the first); a miss
    uses it up now."""
    if event_type != "ATTACK_ROLLED":
        return
    from .attack_provenance import current
    holder = engine.state.actors.get(kwargs.get("actor_id") or "")
    if holder is None:
        return
    seen = set(str(holder.turn_flags.get(SEEN) or "").split("|"))
    pending = []
    for held in list(holder.conditions.values()):
        if held.condition_id != NEXT_ATTACK_DAMAGE_CONDITION:
            continue
        if held.instance_id in seen and held.data.get("attack_roll_id"):
            if current(engine) is None:
                remove_instance(engine, holder, held.instance_id, "system:next_attack_damage.consumed")
                continue
            # A nested roll cannot steal a reduction bound to its parent roll.
            pending.append(held.instance_id)
            continue
        if held.instance_id in seen or not (kwargs.get("payload") or {}).get("provisional_hit"):
            remove_instance(engine, holder, held.instance_id, "system:next_attack_damage.consumed")
        else:
            pending.append(held.instance_id)
    if pending:
        holder.turn_flags[SEEN] = "|".join(pending)
        payload = kwargs.get("payload") or {}
        for instance_id in pending:
            if holder.conditions[instance_id].data.get("attack_roll_id"):
                continue
            holder.conditions[instance_id].data.update(
                attack_roll_id=str(payload["roll_id"]),
                attack_source=str(payload["reason"]).removeprefix("ATTACK:").rsplit(":", 1)[0],
                attack_target=str(next(iter(kwargs.get("target_ids") or ()), "")))
    else:
        holder.turn_flags.pop(SEEN, None)

def reduce(engine: Any, target: Any, amount: int, damage_type: str, source_definition_id: str | None, source_actor_id: str | None) -> int:
    holder = engine.state.actors.get(source_actor_id or "")
    if holder is None:
        return 0
    seen = set(str(holder.turn_flags.get(SEEN) or "").split("|"))
    held = [c for c in holder.conditions.values() if c.condition_id == NEXT_ATTACK_DAMAGE_CONDITION and c.instance_id in seen]
    if not held:
        return 0
    from .attack_provenance import current

    attack = current(engine)
    # Legacy engine attacks lack the typed scope. Retain their supported
    # non-recursive delivery using the holder's exact roll, never another
    # actor's latest roll or an arbitrary event window.
    roll_id = attack["roll_id"] if attack is not None else next(
        (e.payload.get("roll_id") for e in reversed(engine.events)
         if e.event_type == "ATTACK_ROLLED" and e.actor_id == holder.entity_id), "")
    held = [c for c in held if c.data.get("attack_source") == source_definition_id
            and c.data.get("attack_target") == target.entity_id
            and c.data.get("attack_roll_id") == roll_id]
    if not held:
        return 0
    # Preserve non-stacking magnitude while consuming every instance whose
    # printed next attack occurred. Never leave another caster's first-use
    # condition to penalize a later attack.
    cut = min(max(int(c.data.get("amount") or 0) for c in held), max(0, int(amount)))
    for c in held:
        remove_instance(engine, holder, c.instance_id, "system:next_attack_damage.consumed")
    holder.turn_flags.pop(SEEN, None)
    return cut


def finish(ctx: Any, target: Any, effect: dict[str, Any], roll_id: str) -> None:
    """A rolled attack consumes the benefit even if a defense cancels its damage."""
    if not roll_id:
        return
    for held in list(ctx.actor.conditions.values()):
        if held.condition_id == NEXT_ATTACK_DAMAGE_CONDITION and held.data.get("attack_roll_id") == roll_id:
            remove_instance(ctx.engine, ctx.actor, held.instance_id, "system:next_attack_damage.consumed")
    remaining = [c.instance_id for c in ctx.actor.conditions.values()
                 if c.condition_id == NEXT_ATTACK_DAMAGE_CONDITION and c.data.get("attack_roll_id")]
    if remaining:
        ctx.actor.turn_flags[SEEN] = "|".join(remaining)
    else:
        ctx.actor.turn_flags.pop(SEEN, None)
