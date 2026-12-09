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
    from .ext.end_effect import source_cl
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
    from .ext.end_effect import remove_instance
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
            remove_instance(ctx, subject, 'condition', iid, held)




# ---- folded from combat/ext/d20_floor.py (ENGINEIN4B): A floor under a d20 roll (sys-resources-states 2026-09-29: Complete Mandala Auspice, TAL_FATE_COMPLETE_MANDALA_AUSPICE). ----
from .paid_relocation import activation

import re

from .control_modes import ai_controlled
from .history_feed import note

CONDITION = "condition:typed.d20_floor"
CHECKPOINT = "ALLY_CHECK_ROLLED"


def _rule(condition: Any) -> dict[str, Any]:
    from .typed_executor import is_active_typed_condition

    if not is_active_typed_condition(condition):
        return {}
    return ((condition.data or {}).get("rule") or {}).get("d20_floor") or {}


def _keep_cost(rule: dict[str, Any]) -> list[Any]:
    """A printed "spend N CP to keep it active" cost: [["cp", 1]] -> [("resource id", 1)] is resolved by the payer."""
    return [list(row) for row in (rule.get("keep") or []) if isinstance(row, (list, tuple)) and len(row) == 2]


def _scope_abilities(rule: dict[str, Any]) -> list[str]:
    """The abilities this floor covers, upper-cased three-letter codes; empty when the row names none (and so covers
    every check, which is what an older saved row did)."""
    return [str(value).upper()[:3] for value in rule.get("abilities") or [] if str(value).strip()]


def _check_ability(engine: Any, roll: Any) -> str:
    """The ability of the check being floored, or "" when the table records none.

    Two places carry it, and neither is this plug-in's business to add: the roll's own d20 scope
    (``engine.d20_context``), which the engine's own checks set, and the roll's reason, which names the skill for every
    skill check the table rolls (``CHECK:<source>:<Skill>``, mapped through the table's own skill list)."""
    try:
        ability = str((engine.d20_context(roll) or {}).get("ability") or "")[:3].upper()
    except Exception:  # pragma: no cover - a plug-in never decides a printed rule on a broken engine
        ability = ""
    if ability in ("STR", "DEX", "CON", "INT", "WIS", "CHA"):
        return ability
    _, _, tail = str(getattr(roll, "reason", "") or "").partition(":")
    label = tail.rpartition(":")[2] or tail
    if label in ("STR", "DEX", "CON", "INT", "WIS", "CHA"):
        return label
    from .sheet_fields import skill_ability
    from .tabletop import ABILITY_NAMES

    label = label.strip("() ")
    spelled = next((code for code, name in ABILITY_NAMES.items() if name.lower() == label.lower()), "")
    return spelled or skill_ability(label)


def _covers(engine: Any, rule: dict[str, Any], roll: Any) -> bool:
    """Whether this floor covers the check the table is rolling now (the printed "one *such* ability check")."""
    wanted = _scope_abilities(rule)
    return not wanted or _check_ability(engine, roll) in wanted


def _payer(engine: Any, bearer: Any, condition: Any, rule: dict[str, Any]) -> Any:
    """Who the printed "spend ... to keep it active" names. ``"keep_payer": "caster"`` is "you" in a sentence whose
    subject is the caster (Imbuement's Clarify); otherwise it is the bearer."""
    if str(rule.get("keep_payer") or "bearer").lower() == "caster":
        return engine.state.actors.get(condition.source_actor_id) or bearer
    return bearer


def _source_name(engine: Any, condition: Any, rule: dict[str, Any]) -> str:
    """The plain name of the ability that granted this floor ("Place Mandate: Clarify").

    Presentation, so it lives beside the printed rule on the condition (``data["source_name"]``) and not inside it:
    a row's rule dictionary is the printed rule and nothing else, and Complete Mandala Auspice's own regression
    (tests/test_sys_resources_states.py) requires its rule to stay exactly ``{"floor": 10, "release_range_ft": 30}``.
    A row saved before the name existed reads it from inside the rule if it is there, and otherwise from the action
    catalog, which is the table's own record of what the feature is called; a feature id nothing in the catalog
    knows names nothing, so a player is never shown an internal id (AUTO20r1f1, AUTO20r2f1)."""
    stored = str((condition.data or {}).get("source_name") or rule.get("source_name") or "").strip()
    if stored:
        return stored
    action = (getattr(engine, "action_catalog", {}) or {}).get(str(condition.source_definition_id))
    name = str(getattr(action, "display_name", "") or "").strip()
    return name if name and name != str(condition.source_definition_id) else ""


def _skill_of(engine: Any, roll: Any) -> str:
    """The skill the table rolled, in plain words, or "".

    The roll's own d20 scope names it ("Insight"), which is where every check the engine raises carries it. The roll's
    reason is only a fallback, and only when its tail is plainly a name: a check rolled against an action carries that
    action's id there, and an internal id is never player text (AUTO20r1f1)."""
    try:
        skill = str((engine.d20_context(roll) or {}).get("skill") or "").strip()
    except Exception:  # pragma: no cover - a plug-in never reads player text off a broken engine
        skill = ""
    if skill:
        return skill
    tail = str(getattr(roll, "reason", "") or "").partition(":")[2].rpartition(":")[2].strip()
    return tail if re.fullmatch(r"[A-Za-z][A-Za-z '\-]*", tail or "x") else ""


def _check_label(engine: Any, rule: dict[str, Any], roll: Any) -> str:
    """The check being floored, in the words a player would use: the skill the table named and the ability it
    uses, e.g. "Insight (Wisdom)", "Wisdom", or "this ability check" when the roll records neither."""
    from .ext.escape_dc_text import ability_name

    codes = _scope_abilities(rule)
    code = _check_ability(engine, roll) or (codes[0] if codes else "")
    named = ability_name(code) if code else ""
    skill = _skill_of(engine, roll)
    if skill and skill.lower() != named.lower():
        return f"{skill} ({named})" if named else skill
    return named or "this ability check"


def _scope_label(rule: dict[str, Any]) -> str:
    """What the floor still covers after the roll it just raised: the printed "one *such* ability check" scope,
    not the skill that happened to trigger it (AUTO20r2f1).

    A Wisdom Clarify stores ``abilities: ["WIS"]``, so keeping it alive for an Insight check also keeps it for the
    next Perception check. Saying "the next low Insight (Wisdom) roll" would promise the payer a narrower benefit
    than the row grants, so this names the ability the choice was made from and leaves the triggering skill to the
    sentence that reports the roll that was raised."""
    from .ext.escape_dc_text import ability_name

    codes = _scope_abilities(rule)
    if not codes:
        return "ability check"
    return f"{' or '.join(ability_name(code) for code in codes)} ability check"



def grant(ctx: Any, eff: dict[str, Any]) -> None:
    from . import typed_executor

    floor = int(eff.get("floor") or 0)
    if floor < 2:
        return
    release = eff.get("release") if isinstance(eff.get("release"), dict) else {}
    keep = _keep_cost(eff)
    abilities = _scope_abilities(eff)
    payer = ctx.actor if str(eff.get("keep_payer") or "bearer").lower() == "caster" else None
    for subject in typed_executor._default_subject(ctx, eff, harmful=False):
        if subject is None or not subject.active:
            continue
        for iid, condition in list(subject.conditions.items()):  # a second Auspice of the kind replaces the first
            if condition.condition_id == CONDITION and condition.source_definition_id == ctx.source \
                    and condition.source_actor_id == ctx.actor.entity_id:
                ctx.engine._remove_condition(subject, condition.condition_id, ctx.source)
        what = (f"an ability check using {' or '.join(code.title() for code in abilities)}" if abilities
                else "an ability check using a skill or tool proficiency")
        # "The next time" belongs to a printed single replacement; a row with no ``once`` keeps working on
        # every roll, and must not tell the player it is spent after the first one (AUTO20r1f1).
        reading = ((f"The next time {subject.display_name} makes {what}, " if eff.get("once")
                    else f"Each time {subject.display_name} makes {what}, ")
                   + f"a d20 roll of {floor - 1} or lower counts as a {floor}.")
        if eff.get("optional"):
            reading += (f" {subject.display_name} chooses whether to use it on each such roll, and a roll it does not use "
                        "is left as it came up.")
        if release.get("range_ft"):
            reading += (f" It can also end early: if an ally within {int(release['range_ft'])} feet rolls lower than {floor} on "
                        "an ability check and spending the Auspice would turn that failure into a success, the ally's roll "
                        "counts as a " + str(floor) + " and the Auspice ends there.")
        if eff.get("once"):
            reading += (f" It raises one low roll and no more; the moment it does, {payer.display_name if payer else subject.display_name} "
                        f"may spend {' or '.join(f'{amount} {str(resource).upper()}' for resource, amount in keep) or 'nothing'} "
                        "to keep this going, or the effect ends there.")

        rule = {"floor": floor, "release_range_ft": int(release.get("range_ft") or 0)}
        if eff.get("once"):
            rule["once"] = True
        if keep:
            rule["keep"] = keep
        if abilities:
            rule["abilities"] = abilities
        if eff.get("optional"):
            rule["optional"] = True
        if payer is not None:
            rule["keep_payer"] = "caster"
        data = {"rule": {"d20_floor": rule},
                "label": f"A roll of {floor - 1} or lower counts as a {floor} on {what}", "reading": reading}
        # The ability's own name, so a later question can name the ability that asked (AUTO20r1f1). It is player
        # text, so it is stored beside the printed rule rather than inside it (AUTO20r2f1): every granted floor's
        # rule dictionary is read by its own regression, and Complete Mandala Auspice's is required to hold nothing
        # but its two printed numbers.
        granted_by = str(getattr(ctx, "action", None).display_name or "").strip() if getattr(ctx, "action", None) else ""
        if granted_by and granted_by != str(ctx.source):
            data["source_name"] = granted_by
        ctx.engine._apply_condition(
            subject, CONDITION, ctx.source, ctx.actor.entity_id,
            expires_on=typed_executor.effect_expiry(ctx, eff, subject, condition=True) or "UNTIL_REMOVED",
            data=data)


def end_auspice(engine: Any, bearer: Any, condition: Any, why: str) -> None:
    """End this bearer's grant; other recipients and concentration copies stay."""
    from . import concentration

    concentration.end_recipient(engine, engine.state.actors.get(condition.source_actor_id),
                                condition.source_definition_id, bearer, why,
                                applied_sequence=condition.applied_sequence)



def _release(engine: Any, actor: Any, roll: Any, dc: int | None) -> int | None:
    """A bearer within range of the ally's check Releases the Auspice when that turns the ally's failure into a success."""
    from . import typed_reactions

    if dc is None or roll.total >= dc:
        return None
    for bearer in sorted(engine.state.actors.values(), key=lambda row: row.entity_id):
        if bearer.entity_id == actor.entity_id or bearer.team_id != actor.team_id:
            continue
        for condition in list(bearer.conditions.values()):
            if condition.condition_id != CONDITION or not _rule(condition):
                continue
            rule = _rule(condition)
            floor, reach = int(rule.get("floor") or 0), int(rule.get("release_range_ft") or 0)
            if not reach or roll.natural_result >= floor or roll.total + floor - roll.natural_result < dc:
                continue
            if engine._distance_actor_to_actor(bearer, actor) > reach or not typed_reactions._can_react(engine, bearer):
                continue
            row = {"feature_id": condition.source_definition_id, "ask": True}
            if not typed_reactions._consent(engine, row, bearer, CHECKPOINT):
                continue
            with activation(engine, bearer, condition.source_definition_id):
                typed_reactions._open(engine, row, bearer, (actor.entity_id,), CHECKPOINT)
                bearer.reaction_available = False
                note(engine, condition.source_definition_id, bearer,
                     f"{bearer.display_name} releases the Auspice: {actor.display_name}'s d20 {roll.natural_result} counts as {floor}.", (actor,))
                end_auspice(engine, bearer, condition, "RELEASED")
                return floor
    return None


def _ranked(own: list[tuple[Any, dict[str, Any]]]) -> list[tuple[Any, dict[str, Any]]]:
    """The floors that could cover this roll, best first: the highest floor, and a floor that applies on its
    own before one that has to spend a replacement its bearer may decline (AUTO20r1f1).

    With two Auspices of floor 10 on one bearer, an unconditional one is used without asking anything,
    and the optional Clarify that would have to be spent to reach the same number is never asked.
    """
    return sorted(own, key=lambda pair: (int(pair[1].get("floor") or 0), not pair[1].get("optional")), reverse=True)


def check_floor(engine: Any, actor: Any, roll: Any, dc: int | None) -> int | None:
    own = [(condition, _rule(condition)) for condition in actor.conditions.values()
           if condition.condition_id == CONDITION and _rule(condition) and _covers(engine, _rule(condition), roll)]
    if not own:
        return _release(engine, actor, roll, dc)
    for condition, rule in _ranked(own):
        floor = int(rule.get("floor") or 0)
        if roll.natural_result >= floor:
            return floor
        if rule.get("optional") and not _accepted(engine, actor, condition, rule, roll):
            # "it may treat a roll lower than 10 as a 10": a decline leaves the roll as rolled and this
            # effect alive -- but another floor this roll really does qualify for may still raise it
            # (AUTO20r1f1: declining one Mandate used to silence an unrelated Auspice on the same bearer).
            continue
        note(engine, "d20_floor", actor, f"{actor.display_name}'s roll of {roll.natural_result} counts as {floor}.")
        if rule.get("once"):
            _spent(engine, actor, condition, rule, roll)
        return floor
    return None


def _accepted(engine: Any, bearer: Any, condition: Any, rule: dict[str, Any], roll: Any) -> bool:
    """The printed "it may": the bearer is asked whether to use the replacement. Asked on the player's turn and on an AI
    turn, answered for the AI without a prompt, and a decline (or nobody there to answer) leaves the roll alone."""
    from .ext import needle

    floor = int(rule.get("floor") or 10)
    natural = int(getattr(roll, "natural_result", 0) or 0)
    check = _check_label(engine, rule, roll)
    named = _source_name(engine, condition, rule)
    subject = f"{named} on {bearer.display_name}" if named else f"an effect on {bearer.display_name}"
    picked = needle.ask(engine, None, needle.checkpoint_id(engine, "D20_FLOOR_USE", condition.source_definition_id,
                                                           bearer.entity_id),
                        bearer, needle.CHOICE + "d20_floor_use", ["use", "skip"],
                        labels={"use": f"Count the {check} roll of {natural} as a {floor}",
                                "skip": f"Leave the {check} roll of {natural} as it came up"},
                        preferred=["use"], allow_decline=True, name=f"Use this low {check} roll as a {floor}",
                        prompt=(f"{subject} lets {bearer.display_name} treat a d20 roll of {floor - 1} or lower as a "
                                f"{floor} on {check}. {bearer.display_name} just rolled {natural} on {check}. Count that "
                                f"{check} roll as a {floor}?"),
                        automatic=ai_controlled(engine, bearer), target_id=bearer.entity_id,
                        default="decline")
    return bool(picked) and picked[0] == "use"


def _spent(engine: Any, bearer: Any, condition: Any, rule: dict[str, Any], roll: Any) -> None:
    """"Once this replacement is used, the Mandate ends unless you spend 1 CP to keep it active": the printed payer is
    asked. They may keep paying for the next low roll; a decline, or a payer who cannot afford it, ends the effect now --
    which is what the printed sentence says happens when the cost is not spent."""
    from . import resource_costs
    from .ext import needle
    from .alternative_payments import payable

    amount = sum(int(value) for resource, value in _keep_cost(rule) if str(resource).lower() == "cp")
    payer = _payer(engine, bearer, condition, rule)
    pool = resource_costs.of(payer, at_least=amount) if amount else None
    payment = payable(payer, pool, amount) if pool else None
    floor = int(rule.get("floor") or 10)
    paid = False
    if payment is not None:
        named = _source_name(engine, condition, rule)
        subject = f"{named} on {bearer.display_name}" if named else f"this effect on {bearer.display_name}"
        check = _check_label(engine, rule, roll)
        scope = _scope_label(rule)
        picked = needle.ask(engine, None, needle.checkpoint_id(engine, "D20_FLOOR_KEEP", condition.source_definition_id,
                                                                payer.entity_id),
                            payer, needle.CHOICE + "d20_floor_keep", ["keep", "end"],
                            labels={"keep": f"Spend {payment.quote()} so it can raise one more low {scope}",
                                    "end": "Let the effect end now"},
                            preferred=["keep"], allow_decline=True, name="Keep the effect going",
                            prompt=(f"{subject} has just raised {bearer.display_name}'s {check} roll to a {floor}. "
                                    f"{payer.display_name} may spend {payment.quote()} to keep it active for the next "
                                    f"low {scope}; if it is not spent, the effect ends. Pay, or let it end?"),
                            automatic=ai_controlled(engine, payer), target_id=bearer.entity_id,
                            default="decline",
                            prompt_context={"cost": payment.quote(), "paying_pool": payment.pool})
        if picked and picked[0] == "keep":
            with activation(engine, payer, f"{condition.source_definition_id}.d20_floor.keep"):
                payment.pay(engine, payer, f"{condition.source_definition_id}.d20_floor.keep")
                note(engine, condition.source_definition_id, payer,
                     f"{payer.display_name} spends {payment.quote()} to keep the effect on {bearer.display_name} going.", (bearer,))
                paid = True
    if not paid:
        note(engine, condition.source_definition_id, payer,
             f"The effect has raised one low roll and nothing was spent to keep it, so it ends on {bearer.display_name}.", (bearer,))
        end_auspice(engine, bearer, condition, "FLOOR_SPENT")


def floored(engine: Any, actor: Any, roll: Any, dc: int | None = None, *, ability: str | None = None,
            skill: str | None = None) -> Any:
    """``roll`` (a d20 check the actor just rolled) with its total raised to ``check_floor``'s floor, or ``roll``
    itself. The natural die stays as rolled (a natural 1 is still shown as a 1); only the total changes. ``dc`` is what
    the check must reach when the caller knows it (a floor may spend something only when it turns a failure into
    a success). Callers compare ``roll.total`` afterwards, as they always did.
    Grapple, Binding and granted escape options share escape_checks.resolve_escape_check, which calls this.
    ``ability=``/``skill=`` name the check being floored for a caller that rolls outside a ``d20_scope``; they publish
    that on the roll's own frame, so ``check_floor`` can narrow a floor to the printed "one *such* ability check".
    Omitting them reads whatever the active scope already carries, which is what every caller
    inside ``d20_scope`` did before."""
    if roll is None or roll.natural_result is None:
        return roll
    if ability or skill:
        with engine.d20_scope({"kind": "check", "actor_id": actor.entity_id, "source_id": str(roll.reason or ""),
                               "ability": ability, "skill": skill, "dc": dc}):
            return floored(engine, actor, roll, dc)
    floors = [int(value) for value in (check_floor(engine, actor, roll, dc),)
              if isinstance(value, int) and not isinstance(value, bool)]
    if not floors or roll.natural_result >= max(floors):
        return roll
    return roll.model_copy(update={"total": roll.total + max(floors) - roll.natural_result})
