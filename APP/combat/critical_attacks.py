"""Native pre-damage critical policy and scoped compatibility for typed providers."""
import itertools
import re
from contextlib import contextmanager
from typing import Any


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
    from .condition_requirements import critical_condition
    answer = critical_condition(engine, attacker, target, spec, roll, intent)
    if answer is not None and type(answer) is not bool:
        raise ValueError('attack_critical_qualification requires a boolean')
    return (roll.natural_result or 0) >= threshold or answer is True


def resolve(engine, attacker, target, spec, roll, intent, source, threshold, *, qualified=None):
    from .ext.attack_modifiers import selected_roll_bonus
    from .loadout import confirmed_paid_roll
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


def qualifying_pairs(engine: Any, actor: Any) -> list[tuple[str, str]]:
    """Enumerate allowed readied melee Lead weapons, including a Paired weapon itself."""
    from .carry import weapon_grips, weapon_allowed
    singles = []
    pairs = []
    for identity, hands in weapon_grips(engine, actor).items():
        action = engine.action_catalog.get(identity)
        if action is None or weapon_allowed(engine, actor, action) is False:
            continue
        typed = action.parameters.get('typed') or {}
        properties = str((typed.get('weapon') or {}).get('properties') or '')
        if (typed.get('pair_role') != 'lead' or typed.get('range_ft')
                or re.search(r'\bTwo-Handed\b', properties, re.I)):
            continue
        if re.search(r'\bPaired\b(?! Method)', properties, re.I):
            pairs.append((identity, identity))
        elif hands == 1:
            singles.append(identity)
    return pairs + list(itertools.combinations(singles, 2))


def qualifying_pair(engine: Any, actor: Any) -> bool:
    """Whether any readied Qualifying Pair exists, using the same enumeration."""
    return bool(qualifying_pairs(engine, actor))


BLOCK = "critical_range"


def _compile(block: str, spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any]) -> list[dict[str, Any]] | None:
    if block != BLOCK:
        return None
    return [{**row, **{key: value for key, value in spec.items() if key not in {"block", "resource", "why"}}, "keeps_compiling": True}]


def _weapon_fits(ctx: Any, wanted: str | None) -> bool:
    if not wanted:
        return True
    effect = getattr(ctx, "attack_effect", None) or {}
    unarmed = effect.get("attack_kind") == "unarmed" or ".natural." in str(ctx.source)
    if wanted == "unarmed":
        return unarmed
    if wanted == "unarmed_or_blade":
        if unarmed:
            return True
        from .factory_compiler import in_group

        # Integration variants seal a concrete eligible weapon selection. The
        # weapon stays integrated when its ordinary attack profile is selected.
        source = ctx.typed.get("source")
        return in_group(ctx.typed, "blade") and any(
            action.owner_id == ctx.actor.entity_id and "#integrated_" in action.source_definition_id
            and ((action.parameters or {}).get("typed") or {}).get("source") == source
            for action in ctx.engine.action_catalog.values())
    return False


def own_rows(ctx: Any, target: Any) -> int | None:
    best = None
    for row in getattr(ctx.engine, "typed_passive_rows", {}).get(ctx.actor.entity_id, []):
        if row.get("block") != BLOCK:
            continue
        if row.get("pair_role"):
            # A paired-strike critical row carries its identity in data (pair_role,
            # auto94): historical rows without auto94 stay deferred, and a live row
            # widens the range only below.
            if not row.get("auto94"):
                continue
            if (not qualifying_pair(ctx.engine, ctx.actor) or ctx.typed.get('opportunity_of')
                    or ctx.typed.get('reaction_attack') or ctx.engine.state.current_actor_id != ctx.actor.entity_id):
                continue
        if row.get("pair_role") and ctx.typed.get("pair_role") != row["pair_role"]:
            continue
        if row.get("while_state"):
            from .typed_executor import active

            if active(ctx.engine, ctx.actor, row["while_state"]) is None:
                continue
        if not _weapon_fits(ctx, row.get("weapons")):
            continue
        value = int(row.get("lowest") or 20)
        best = value if best is None else min(best, value)
    return best
