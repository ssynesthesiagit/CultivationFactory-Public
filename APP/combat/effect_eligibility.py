"""Pure effect gates shared by typed execution and AI recovery estimates.

The caller owns activation-local damage_cache. Eligibility queries never mark a use,
open a menu, roll, emit events or invoke an effect. Typed execution also uses the
occurrence scope below to distinguish strikes without storing fight state.
"""
from contextlib import contextmanager
from typing import Any


@contextmanager
def attack_damage_occurrence(ctx):
    """Scope one strike's child packets, including all recipients of a nested area save.

    Only activation-local cache entries are used. Nested strikes receive distinct integers;
    restoring the caller's occurrence keeps its remaining packets on the original roll.
    """
    previous = ctx.damage_cache.get('_damage_bonus_occurrence', 0)
    occurrence = int(ctx.damage_cache.get('_damage_bonus_counter', 0)) + 1
    ctx.damage_cache['_damage_bonus_counter'] = occurrence
    ctx.damage_cache['_damage_bonus_occurrence'] = occurrence
    try:
        yield
    finally:
        ctx.damage_cache['_damage_bonus_occurrence'] = previous


def damage_bonus_slot(ctx, effect):
    """Stage plus strike occurrence; area recipients within that occurrence share a roll."""
    return (effect.get('damage_bonus_stage'), ctx.damage_cache.get('_damage_bonus_occurrence', 0))


def require_modifier_period(effect):
    """Reject gated effects without a supported explicit clock."""
    if effect.get('modifier_once') and effect.get('modifier_once_period') not in ('turn', 'owner_turn', 'round'):
        raise ValueError('modifier_once_period must be turn, owner_turn or round')


def modifier_key(effect):
    """Use clock shared by typed execution and recovery/term eligibility.

    Explicit owner-turn gates keep their historical reset; turn gates reset
    at every creature's turn, and round gates use the current round.
    """
    require_modifier_period(effect)
    gate = effect.get('modifier_once')
    period = effect.get('modifier_once_period')
    return (f'typed_once_turn:modifier:{gate}' if period == 'turn'
            else f'once_per_round:modifier:{gate}' if period == 'round'
            else f'typed_modifier_once:{gate}')


def once_gate(engine, actor, key, period, *, spend=False):
    """Check or spend a turn/round gate using the engine's current round."""
    if key is None:
        return False
    if spend:
        actor.turn_flags[key] = engine.state.round_number if period == 'round' else True
        return True
    value = actor.turn_flags.get(key)
    return value == engine.state.round_number if period == 'round' else bool(value)


def modifier_gate(engine, actor, effect, *, spend=False):
    """Check or spend an effect's modifier gate."""
    if not effect.get('modifier_once'):
        return False
    return once_gate(engine, actor, modifier_key(effect), effect.get('modifier_once_period'), spend=spend)


def damage_bonus_available(ctx, effect):
    """Optional compiler roll slot: stage and strike compete; area recipients share it.

    Used by typed effect dispatch and save-for-half's direct damage path. Absent metadata is
    inert. The string key survives the executor's between-hit cache copies, only for this use.
    """
    group = effect.get('damage_bonus_group')
    selected = ctx.damage_cache.get(f'damage_bonus_stage:{group}') if group else None
    return selected is None or selected == damage_bonus_slot(ctx, effect)


def normal_damage_available(ctx, effect):
    """Current hit's replacement policy, shared by dispatch and registered hit bonuses.

    The resolved attack spec belongs to one hit; no activation-wide cache marker
    may suppress a later strike. Non-damage effects and explicit exceptions remain.
    """
    return not ((getattr(ctx, 'attack_defense_spec', None) or {}).get('normal_damage_replaced')
                and effect.get('type') in ('damage', 'extra_damage', 'half_damage', 'weapon_damage')
                and not effect.get('applies_without_normal_damage'))


def eligible(ctx, effect, *, include_deferred=False):
    if not normal_damage_available(ctx, effect):
        return False
    if not damage_bonus_available(ctx, effect):
        return False
    cl = int(ctx.numbers.get('cl') or 1)
    if effect.get('min_cl') and cl < int(effect['min_cl']):
        return False
    if effect.get('max_cl') is not None and cl > int(effect['max_cl']):
        return False
    if effect.get('menu') and effect.get('option') and effect.get('type') not in ('menu', 'menu_pick'):
        from .ext.menus import picked
        if not picked(ctx, effect):
            return False
    # Printed "if the target is concentrating" clauses (Needle Flick): the row names
    # target_concentrating and runs only against a subject actually concentrating.
    if effect.get('target_concentrating'):
        pool = [ctx.target] if ctx.target is not None else list(ctx.targets or ())
        if not any(subject is not None and getattr(subject, "concentration", None) is not None for subject in pool):
            return False
    if effect.get('deferred'):
        return include_deferred  # execution registers watches before once gates
    gate = effect.get('modifier_once')
    if gate and effect.get('modifier_once_period') == 'owner_turn' and ctx.engine.state.current_actor_id != ctx.actor.entity_id:
        return False
    return not (gate and modifier_gate(ctx.engine, ctx.actor, effect)
                and not ctx.damage_cache.get(('modifier_once', gate)))



CONDITION = "condition:typed.denied_effects"


def denied_types(actor: Any) -> set[str]:
    """Union independent, still-active source instances without consuming them."""
    return {kind for state in actor.conditions.values() if state.condition_id == CONDITION
            for kind in (state.data or {}).get("effect_types", [])}


def contains_denied(value: Any, denied: set[str]) -> bool:
    if isinstance(value, dict):
        return value.get("type") in denied or any(contains_denied(child, denied) for child in value.values())
    if isinstance(value, list):
        return any(contains_denied(child, denied) for child in value)
    return False


def apply(ctx: Any, eff: dict) -> None:
    from .typed_executor import _default_subject, effect_expiry

    if not ctx.typed.get("source") or not eff.get("effect_types"):
        return
    for target in _default_subject(ctx, eff, harmful=True):
        ctx.engine._apply_condition(target, CONDITION, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, eff, target, condition=True),
            data={"effect_types": list(eff["effect_types"]), "label": str(eff.get("evidence") or ctx.action.display_name)})


def candidate_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    denied = denied_types(actor)
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    if denied and contains_denied(typed.get("effects") or [], denied):
        return False
    return None


def reaction_allowed(engine: Any, reactor: Any, other: Any, row: dict) -> bool | None:
    denied = denied_types(reactor)
    if denied and contains_denied(row, denied):
        return False
    return None


def effect_allowed(ctx: Any, eff: dict) -> bool | None:
    if eff.get("type") in denied_types(ctx.actor):
        return False
    return None



resist_ability_CONDITION = "condition:typed.resist_ability"


def ability_id(ctx: Any) -> str:
    """One printed ability across its compiled augment variants."""
    return str(ctx.typed.get("source") or ctx.source)


def source_ability(engine: Any, source: str) -> str:
    action = engine.action_catalog.get(source)
    return str((((action.parameters or {}).get("typed") or {}).get("source") if action is not None else None) or source)


def resist_ability(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import _default_subject, effect_expiry

    mode = str(row.get("mode") or "advantage").lower()
    for subject in _default_subject(ctx, row, harmful=False):
        if subject.active:
            ctx.engine._apply_condition(
                subject, resist_ability_CONDITION, ctx.source, ctx.actor.entity_id,
                expires_on=effect_expiry(ctx, row, subject, condition=True) or "UNTIL_REMOVED",
                data={"ability": ability_id(ctx), "mode": mode,
                      "label": ("Immune to" if mode == "immune" else "Advantage on saves against") + f" {ctx.actor.display_name}'s {row.get('name') or 'ability'}"})


def resists(ctx_actor_id: str, subject: Any, source: str, mode: str) -> bool:
    """Whether this subject resists this ability from this particular caster."""
    return any(c.condition_id == resist_ability_CONDITION and c.source_actor_id == ctx_actor_id and (c.data or {}).get("ability") == source
               and (c.data or {}).get("mode") == mode for c in subject.conditions.values())


def save_mode(ctx: Any, subject: Any, ability: str, named: Any) -> dict[str, Any] | None:
    if resists(ctx.actor.entity_id, subject, ability_id(ctx), "advantage"):
        return {"bonus": 0, "modes": ["ADVANTAGE"]}
    return None


def unaffected(ctx: Any, subject: Any) -> bool | None:
    return False if resists(ctx.actor.entity_id, subject, ability_id(ctx), "immune") else None


def offered(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    aimed = [engine.state.actors.get(target_id) for target_id in candidate.target_ids or ()]
    if len(aimed) == 1 and aimed[0] is not None and resists(actor.entity_id, aimed[0], source_ability(engine, candidate.source_definition_id), "immune"):
        return False
    return None




STATES = frozenset({"below_half", "bloodied"})


def holds(creature: Any, state: str | None) -> bool:
    """True when ``state`` is empty or the creature is in it; an unknown name never holds."""
    if not state:
        return True
    if state not in STATES:
        return False
    if state == "bloodied":
        return is_bloodied(creature)
    return bool(creature is not None and creature.active and creature.maximum_hp > 0
                and creature.current_hp * 2 < creature.maximum_hp)


def self_hp_state_effect_allowed(ctx: Any, eff: dict) -> bool | None:
    state = eff.get("requires_self")
    return False if state and not holds(ctx.actor, state) else None


LOOKBACK = 80


def is_bloodied(creature: Any, hp: int | None = None) -> bool:
    """Bloodied: still active and at or below half its maximum HP (combat/unmaking.py's test); ``hp``: HP to test instead of its current."""
    if creature is None or not creature.active or creature.maximum_hp <= 0:
        return False
    return (creature.current_hp if hp is None else hp) * 2 <= creature.maximum_hp


def hp_before_attack(ctx: Any, target: Any) -> int:
    """The target's HP when the attack that is resolving was rolled: its HP now plus what that attack's own damage took.

    Read from the events like Batter's Exertion (combat/ext/gu_berserker.py); with no attack roll of this actor against this
    target in the window (the gate used outside an attack) its HP now is returned.
    """
    lost = 0
    for event in reversed(ctx.engine.events[-LOOKBACK:]):
        if event.event_type == "ATTACK_ROLLED" and event.actor_id == ctx.actor.entity_id and target.entity_id in (event.target_ids or ()):
            return target.current_hp + lost
        if event.event_type == "DAMAGE_COMMITTED" and target.entity_id in (event.target_ids or ()):
            lost += int((event.payload or {}).get("hp_damage") or 0)
    return target.current_hp


def if_bloodied(ctx: Any, eff: dict[str, Any]) -> None:
    """Generic gate: run the nested ``effects`` only against those of this activation's subjects that are Bloodied."""
    from .typed_executor import Context, run_effects

    nested = eff.get("effects") or []
    if not nested:
        return
    pool = [ctx.target] if ctx.target is not None else list(ctx.targets)
    if eff.get("before_damage"):
        subjects = [subject for subject in pool if is_bloodied(subject, hp_before_attack(ctx, subject))]
    else:
        subjects = [subject for subject in pool if is_bloodied(subject)]
    if not subjects:
        return
    inner = Context(ctx.engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, subjects, subjects[0] if len(subjects) == 1 else None, ctx.damage_cache)
    run_effects(inner, nested)


def if_condition(ctx: Any, eff: dict[str, Any]) -> None:
    """Generic gate: run nested ``effects`` only against whichever of this activation's own targets already carry the
    named condition (a bare name, e.g. "battered", resolved as ``condition:typed.<name>``, or a full condition id).
    Mirrors typed_executor.block_if_marked's shape for a plain condition instead of a placed mark; added here because
    Heaven-Crushing Exertion's own "if the target was already Battered, add 6d10 Force damage" was compiling as an
    unconditional bonus (no gate existed for a plain named condition, only for the mark system)."""
    from .typed_executor import Context, run_effects

    name = str(eff.get("condition") or "").strip()
    nested = eff.get("effects") or []
    if not name or not nested:
        return
    condition_id = name if name.startswith("condition:") else f"condition:typed.{name}"
    pool = [ctx.target] if ctx.target is not None else list(ctx.targets)
    subjects = [subject for subject in pool if subject is not None and any(c.condition_id == condition_id for c in subject.conditions.values())]
    if not subjects:
        return
    inner = Context(ctx.engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, subjects, subjects[0] if len(subjects) == 1 else None, ctx.damage_cache)
    run_effects(inner, nested)
