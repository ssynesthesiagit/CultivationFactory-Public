"""Transactional d20 rewrites, before any caller consumes the result.

Native callers must resolve modes BEFORE drawing. Gate2Engine.roll_check merges
actor-wide/scoped check rules with independent unresolved sources; auxiliary
attack/save callers use direct_attack_mode/direct_save_mode. Already resolved
native callers keep their full source-set resolution. Never add a new source to
a cancelled NORMAL: retain both original contributions until final cancellation.
The existing post-draw hook consumes allowances even on a cancelled NORMAL roll.
Raw rerolls preserve the settled mode and do not open a second consumption hook.
"""
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any


def _optional_user_id(answer: dict[str, Any]) -> str | None:
    """The creature that used the ability, or None when the producer does not say.

    The roll being changed often belongs to a different creature -- an ally rerolls
    another's save -- and the fight log reads the event as "the user rerolled the
    roller", so the owner travels with the answer. Producers written before the key
    existed omit it: the event then keeps exactly the shape it was recorded with, and
    the log falls back to the roll's own creature.
    """
    user_id = answer.get("user_id")
    if user_id is None:
        return None
    if not isinstance(user_id, str) or not user_id:
        raise ValueError("d20 rewrite user_id must be a creature entity id")
    return user_id


@contextmanager
def _bonus_answers(engine, answers, label):
    """Close lazy paid ownership before the enclosing action can unwind."""
    iterator = iter(answers)
    try:
        yield iterator
    finally:
        close = getattr(iterator, "close", None)
        if close is not None:
            with engine._response_consequence(None, label, "d20 bonus completion"):
                close()


def _add_bonuses(engine, roll, result, reply, label):
    """Apply one d20 bonus reply (a dict or lazy iterator of dicts) to the effective result."""
    from .typed_reactions import dispatch
    if reply is None:
        return result
    if isinstance(reply, dict):
        answers = (reply,)
    elif isinstance(reply, Iterator):
        answers = reply
    else:
        raise ValueError("d20 bonus provider requires a dict or lazy iterator of dicts")
    with _bonus_answers(engine, answers, label) as iterator:
        exhausted = object()
        while True:
            # Advance while still inside the foreground transaction;
            # accepted producer failures must unwind it, never retry it.
            answer = dispatch(next, iterator, exhausted)
            if answer is exhausted:
                break
            if answer is None:
                continue
            source = answer.get("source_id") if isinstance(answer, dict) else None
            actor = engine.state.actors.get(answer.get("user_id")) if isinstance(answer, dict) else None
            with engine._response_consequence(actor, source or label, "d20_bonus"):
                if not isinstance(answer, dict) or type(answer.get("bonus")) is not int or not answer.get("source_id"):
                    raise ValueError("d20 bonus requires integer bonus and source_id")
                bonus = answer["bonus"]
                if not bonus:
                    continue
                original = result
                result = result.model_copy(update={"modifier": result.modifier + bonus, "total": result.total + bonus})
                payload = {"operation": "bonus", "bonus": bonus, "original": original.model_dump(mode="json"),
                           "result": result.model_dump(mode="json")}
                user_id = _optional_user_id(answer)
                if user_id is not None:
                    payload["user_id"] = user_id
                engine._append_event("D20_REWRITTEN", answer["source_id"], actor_id=roll.actor_id, payload=payload)
    return result


def rewrite_d20(engine, roll):
    """Apply a rewrite, then optional bonuses before any outcome is consumed.

    Each d20 bonus sees the effective result, including earlier bonuses:
    printed rewrite bonuses, then next-roll modes, then consented additive
    rules. Optional consent therefore tests the current outcome. Neither
    bonuses nor their events reopen the exclusive d20 rewrite checkpoint.
    The finalizers then settle riders/text on this final record; pauses and
    errors unwind the same action transaction as bonus consent.
    """
    from .ext.d20_rewrite import (finalize_additive_bonuses, finalize_rewrite, optional_roll_bonus,
                                  rewritten_check_bonus)
    from .typed_reactions import dispatch
    result = _rewrite_d20(engine, roll)
    if getattr(engine, "_rewriting_d20", False):
        return result
    intent = engine._active_intent
    # Paid bonuses share the reaction interruption boundary (typed_reactions.dispatch).
    result = _add_bonuses(engine, roll, result, dispatch(rewritten_check_bonus, engine, result, intent),
                          rewritten_check_bonus.__module__)
    result = _add_bonuses(engine, roll, result, dispatch(consume_next_mode, engine, result, intent),
                          consume_next_mode.__module__)
    result = _add_bonuses(engine, roll, result, dispatch(optional_roll_bonus, engine, result, intent),
                          optional_roll_bonus.__module__)
    finalize_additive_bonuses(engine, result, intent)
    finalize_rewrite(engine, result, intent)
    return result


def _rewrite_d20(engine, roll):
    from .ext.d20_rewrite import rewrite
    if getattr(engine, "_rewriting_d20", False):
        return roll
    engine._rewriting_d20 = True
    try:
        answer = rewrite(engine, roll, engine._active_intent)
        if answer is None:
            return roll
        source = answer.get("source_id") if isinstance(answer, dict) else None
        actor = engine.state.actors.get(answer.get("user_id")) if isinstance(answer, dict) else None
        with engine._response_consequence(actor, source or "system:d20.rewrite", "d20_rewritten"):
            if not isinstance(answer, dict) or not isinstance(answer.get("source_id"), str) or not answer["source_id"]:
                raise ValueError("d20 rewrite requires source_id")
            # Optional: the creature that used the ability, which is not always the one
            # whose roll is rewritten (an ally rerolls another's save). Older producers
            # omit it and the event keeps its recorded shape.
            user_id = _optional_user_id(answer)
            operation = answer.get("operation")
            if operation == "replace":
                natural = answer.get("natural_result")
                if type(natural) is not int or not 1 <= natural <= 20:
                    raise ValueError("d20 replacement must be an integer in 1..20")
                result = roll.model_copy(update={"natural_result": natural, "total": natural + roll.modifier})
            elif operation == "reroll":
                # The reroll keeps the original mode and modifier; plugins cannot silently change either.
                drawn = engine.roller.raw_d20(modifier=roll.modifier, actor_id=roll.actor_id,
                                              reason=roll.reason, mode=roll.mode)
                result = drawn.model_copy(update={"roll_id": roll.roll_id, "counter_start": roll.counter_start})
            else:
                raise ValueError("unknown d20 rewrite operation")
            # A save rewrite may recheck the DC with a printed signed modifier.
            # Apply it before observers/riders and callers consume the effective roll.
            bonus = answer.get("save_bonus", 0)
            if type(bonus) is not int:
                raise ValueError("save rewrite bonus must be an integer")
            if bonus:
                context = engine.d20_context(roll)
                if context is None or context["kind"] != "save":
                    raise ValueError("save rewrite bonus requires a saving throw")
                result = result.model_copy(update={"modifier": result.modifier + bonus, "total": result.total + bonus})
            engine.state.roll_counter = engine.roller.counter
            payload = {"operation": operation, "original": roll.model_dump(mode="json"),
                       "result": result.model_dump(mode="json")}
            if user_id is not None:
                payload["user_id"] = user_id
            engine._append_event("D20_REWRITTEN", answer["source_id"], actor_id=roll.actor_id, payload=payload)
            return result
    finally:
        engine._rewriting_d20 = False


NEXT = 'condition:typed.next_d20_mode'


def subjects(ctx):
    return [ctx.target] if ctx.target is not None else list(ctx.targets)


def next_mode(ctx, row):
    from .typed_executor import effect_expiry
    mode = row.get('mode', 'ADVANTAGE')
    kinds = row.get('kinds', ['attack', 'check', 'save'])
    if mode not in {'ADVANTAGE', 'DISADVANTAGE'} or not set(kinds) <= {'attack', 'check', 'save'}:
        raise ValueError('next_d20_mode requires valid mode and roll kinds')
    rule = {}
    if 'attack' in kinds:
        rule['attacks_have'] = mode
    if 'check' in kinds:
        rule['check_mode'] = {'ALL': mode}
    if 'save' in kinds:
        rule['save_mode'] = {a: mode for a in ('STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA')}
        # Death saves read a separate native rule but share the d20 checkpoint.
        rule['death_save_mode'] = {'mode': mode, 'first': False}
    for subject in subjects(ctx):
        ctx.engine._apply_condition(subject, NEXT, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, row, subject, condition=True),
            data={'rule': rule, 'kinds': list(kinds), 'label': f'{mode.title()} on the next qualifying roll'})


def consume_next_mode(engine, roll, intent):
    # This is the actual post-draw checkpoint, never a menu/AI mode query.
    category = {'ATTACK': 'attack', 'CHECK': 'check', 'SAVE': 'save',
                'QI_HAZARD_DEX_SAVE': 'save'}.get(str(roll.reason).partition(':')[0])
    actor = engine.state.actors.get(roll.actor_id)
    if actor is None or category is None or roll.natural_result is None:
        return None
    from .ext.condition_ownership import remove_instance
    for held in list(actor.conditions.values()):
        if held.condition_id == NEXT and category in held.data.get('kinds', []):
            remove_instance(engine, actor, held.instance_id, held.source_definition_id)
    return None


def relief_options(ctx, subject, row):
    from .effect_endings import source_cl
    from .ext.repeat_saves import save_of
    names = set(row.get('conditions') or [])
    categories = set(row.get('categories') or [])
    mine = int(ctx.numbers.get('cl') or 1)
    result = []
    for iid, held in subject.conditions.items():
        name = held.condition_id.removeprefix('condition:typed.')
        if not held.condition_id.startswith('condition:typed.'):
            continue
        tags = set(held.data.get('categories') or [])
        if name not in names and name not in categories and not tags.intersection(categories):
            continue
        if held.data.get('secret') or held.data.get('permanent'):
            continue
        level = source_cl(ctx, held)
        if row.get('operation') == 'repeat':
            if save_of(held) is not None and (not row.get('higher_only') or level > mine):
                result.append((iid, held))
        elif level <= mine:
            result.append((iid, held))
    return result


def condition_relief(ctx, row):
    from .ext.needle import ask, checkpoint_id, CHOICE
    from .effect_endings import remove_effect_instance
    from .ext.repeat_saves import save_of
    for subject in subjects(ctx):
        options = relief_options(ctx, subject, row)
        if not options:
            continue
        labels = {iid: held.data.get('label') or held.condition_id.rsplit('.', 1)[-1].replace('_', ' ').title()
                  for iid, held in options}
        chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'source_relief', ctx.source, subject.entity_id),
            ctx.actor, CHOICE + 'source_relief', list(labels), labels=labels, minimum=1, maximum=1,
            preferred=list(labels)[:1], target_id=subject.entity_id,
            prompt=f'{ctx.action.display_name}: choose one effect on {subject.display_name} to '
                   + ('repeat its saving throw with Advantage.' if row.get('operation') == 'repeat' else 'end.'))
        for iid, held in options:
            if iid not in chosen or iid not in subject.conditions:
                continue
            if row.get('operation') == 'repeat':
                save = save_of(held)
                roll = ctx.engine._roll_save(subject, str(save['ability']).upper(), int(save['dc']), ctx.source,
                    'ADVANTAGE', roll_context={'source_actor_id': held.source_actor_id,
                        'named': [held.condition_id.removeprefix('condition:typed.')]})
                if roll is None or roll.total < int(save['dc']):
                    continue
            remove_effect_instance(ctx, subject, 'condition', iid, held)


