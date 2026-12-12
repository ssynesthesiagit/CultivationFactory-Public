"""Attack declaration checkpoint shared by typed, fixture and C3 attacks."""

from __future__ import annotations

from typing import Any, Callable


def can_target(engine, actor, target, source_id, *, action=None, typed=None, effect=None, index=1, typed_profile=None, range_ft=None):
    """Voluntary attack-recipient query for Challenge and reaction consumers.

    Supply the actual typed profile for generic reactions; the catalog entry may
    only describe their activation. The transient attack copy never changes the
    catalog or profile. Forced redirection retains its separate existing rules.
    """
    from copy import deepcopy
    from .gate2_runtime_models import ActionDefinition, EconomyKind
    from .recipients import allowed

    if typed_profile is not None and (type(range_ft) is not int or range_ft < 0):
        raise ValueError('a typed attack recipient query requires its actual range')
    action = action if action is not None else engine.action_catalog.get(source_id)
    if action is None:
        if typed_profile is None:
            return False
        action = ActionDefinition(source_definition_id=source_id, display_name='Reaction attack',
            owner_id=actor.entity_id, economy=EconomyKind.REACTION, resolution_kind='TYPED', target_kind='HOSTILE_ENTITY')
    if typed is not None:
        action = action.model_copy(deep=True, update={'parameters': {**deepcopy(action.parameters), 'typed': deepcopy(typed)}})
    actual_typed = typed_profile if typed_profile is not None else action.parameters.get('typed') or {}
    effect = effect or {}
    if range_ft is None:
        if actual_typed.get('reaction_attack'):
            from .typed_reactions import attack_reaches
            if not attack_reaches(engine, actor, target, effect, actual_typed.get('reaction_range_ft')):
                return False
        else:
            reach = action.range_ft if action.range_ft is not None else action.reach_ft
            if reach is not None:
                range_ft = max(int(reach), int(actual_typed.get('range_ft') or 0), int(actual_typed.get('long_range_ft') or 0))
        if index > 1 and effect.get('later_reach_ft') is not None:
            range_ft = int(effect['later_reach_ft'])
    if typed_profile is not None:
        # The attack payload, not the reaction activation's SELF/ALLY descriptor.
        action = action.model_copy(deep=True, update={'target_kind': 'HOSTILE_ENTITY', 'resolution_kind': 'TYPED',
            'parameters': {**deepcopy(action.parameters), 'typed': deepcopy(typed_profile)}})
    if range_ft is not None:
        action = action.model_copy(update={'range_ft': range_ft, 'reach_ft': None})
    if not allowed(engine, actor, target, action):
        return False
    from .gate2_runtime_models import CandidateKind
    kind = {EconomyKind.ACTION: CandidateKind.ACTION, EconomyKind.REACTION: CandidateKind.REACTION}.get(action.economy, CandidateKind.BONUS_ACTION)
    candidate = engine._candidate(kind, actor, source_id, action.display_name, target_ids=(target.entity_id,))
    from .action_legality import vetoed
    return not vetoed(engine, actor, candidate, action)


def declare(engine, actor, target, source, intent, index=1, *, range_ft=None, context=None):
    trigger = {**(context or {}), "actor_id": actor.entity_id, "target_id": target.entity_id,
               "source_id": source, "attack_index": index, "range_ft": range_ft}
    # Typed callers supply their future resolver spec explicitly. Native callers
    # own a declaration scratch frame bounded by the existing roll_context_end.
    if "attack_spec" not in trigger:
        from .attack_provenance import declaration_spec

        trigger["attack_spec"] = declaration_spec(engine, actor, source, index)
    answer = retarget(engine, actor, target, intent, trigger)
    if answer is None:
        return target, 0
    if not isinstance(answer, dict):
        raise ValueError("attack redirection must return a mapping or None")
    redirected = engine.state.actors.get(answer.get("target_id"))
    cover = answer.get("cover_bonus", 0)
    if not isinstance(answer.get("source_id"), str) or not answer["source_id"]:
        raise ValueError("redirection requires a source_id")
    if (redirected is None or not redirected.active or redirected.entity_id == actor.entity_id
            or not engine._line_of_sight_actor_to_actor(actor, redirected)
            or (range_ft is not None and engine._effect_distance(actor, redirected) > range_ft)):
        raise ValueError("illegal redirected attack target")
    if type(cover) is not int or cover not in {0, 2, 5}:
        raise ValueError("redirection cover must be 0, 2 or 5")
    engine._append_event("ATTACK_RETARGETED", answer["source_id"], actor_id=actor.entity_id,
        target_ids=(redirected.entity_id,), payload={"original_target_id": target.entity_id,
            "attack_source_id": source, "attack_index": index, "cover_bonus": cover})
    return redirected, cover


# --- Attack redirection (moved from combat/ext/redirection.py) ---
# Shared retarget eligibility/choice API (legal_target, owns, provider, constraint) for mount_guard and redirect_reactions.
#
# The one owner of the lock round's ``retarget_attack`` hook (automation lane H2, 2026-09-29).
#
# The engine allows exactly one plug-in to answer ``retarget_attack`` (combat/attack_declaration.py: "one plugin must own attack
# redirection"), so abilities that change an attack's target before it is rolled cannot each register their own. They register a
# *provider* here instead; the first provider (lowest priority number) that answers wins, and its answer is the attack's target
# (``{"source_id", "target_id", "cover_bonus"}``, the engine's own shape). A provider must return None unless it really redirects,
# and must never return a target the engine would reject (an inactive creature, the attacker, one out of sight or out of range):
# ``legal_target`` below is the engine's own test.
#
# TWO KINDS OF ANSWER, AND WHY THEY ARE ASKED IN THAT ORDER (AUTO52r2f1, 2026-10-05).  A provider answers *for the defender*
# ("redirect the attack to yourself", "turn it on another creature"): it takes an attack already aimed somewhere and moves it.
# A *constraint* answers *for the attacker*, about whether it may declare the attack at all and against whom -- the printed
# "the first time on each of its turns that it targets a creature other than you with an attack, it must make a saving throw ...
# on failure it must choose you if legal".  A defender's redirection cannot answer that question, and winner-takes-first let it
# pretend to: because only the first answer counted, Defensive Rider (priority 10) or Harmonious Body (40) could re-aim a
# Captivated creature's first attack without ever running its save, offering its player the remedy or spending its printed
# clock.  So the two kinds are separate registries and the constraints are asked first, in priority order among themselves,
# and each attack's constraint stage is asked exactly once -- the constraint that wins decides what the attacker may declare,
# and no other constraint is asked about that declaration afterwards, so a save is never run twice on one attack and no
# redirection recurses through this hook.
#
# WHAT A CONSTRAINT'S ANSWER DOES *NOT* DO (AUTO52r3f1, 2026-10-05).  Winning the constraint stage settles the attacker's
# declaration; it does not delete the new target's own printed defences.  A constraint that answers names the creature the
# attack is now aimed at, and that creature's defensive redirections are then answered for the attack it now faces -- the
# providers are asked with the *resulting* defender in place of the declared one, so a captive told to aim at a charmer who
# owns Meat Shield is still offered Reactive Cover ("Reaction when targeted by an attack roll"), and is still offered Defensive
# Rider when the charmer is riding.  This is not a rerun of the declaration: the constraint stage is not consulted a second
# time, so the attacker's save is asked once and its once-each-turn clock is spent once.  A constraint that returns None
# leaves the declaration exactly as it was, and the providers answer for the declared defender as before, so a rule that only
# *loses* an attack never costs a defender its printed redirection either.  Both registries are empty for a fight with no
# such rule, so no attack moves that did not move before.
#
# Also here: the feature block ``redirect`` (combat/rules/feature_blocks.d/zz_h2.json) that marks who owns which redirecting
# ability, so the compiled fighter carries a passive row for it.

BLOCK = "redirect"
Provider = Callable[[Any, Any, Any, Any, dict[str, Any]], "dict[str, Any] | None"]
_PROVIDERS: list[tuple[int, str, Provider]] = []
_CONSTRAINTS: list[tuple[int, str, Provider]] = []


def provider(priority: int) -> Callable[[Provider], Provider]:
    """Register a redirecting ability: ``function(engine, attacker, defender, intent, context)``."""
    def register(function: Provider) -> Provider:
        _PROVIDERS.append((priority, f"{function.__module__}.{function.__name__}", function))
        _PROVIDERS.sort(key=lambda row: (row[0], row[1]))
        return function
    return register


def constraint(priority: int) -> Callable[[Provider], Provider]:
    """Register a printed constraint on the attacker's own declaration (see the module docstring).

    Same call and answer shape as :func:`provider` -- it may re-aim the attack -- but constraints are consulted before any
    redirection provider, each attack's constraint stage is asked exactly once, and a constraint's answer ends that stage:
    the attacker's own printed rule has decided what it may declare, and no other constraint is asked about it.  The
    creature the answer names is then the attack's defender, so its own printed defensive redirections are still answered.
    Use it only for a printed rule that constrains what the *attacker* may declare (its own saving throw, its own declared
    target); a rule that answers for the defender belongs in :func:`provider`.
    """
    def register(function: Provider) -> Provider:
        _CONSTRAINTS.append((priority, f"{function.__module__}.{function.__name__}", function))
        _CONSTRAINTS.sort(key=lambda row: (row[0], row[1]))
        return function
    return register


def rows(engine: Any, actor: Any, kind: str | None = None) -> list[dict[str, Any]]:
    """The actor's compiled ``redirect`` passive rows (optionally one kind)."""
    found = [row for row in (getattr(engine, "typed_passive_rows", {}) or {}).get(actor.entity_id, []) if row.get("block") == BLOCK]
    return [row for row in found if kind is None or row.get("kind") == kind]


def owns(engine: Any, actor: Any, kind: str) -> bool:
    return bool(rows(engine, actor, kind))


def legal_target(engine: Any, attacker: Any, target: Any, range_ft: int | None) -> bool:
    """The engine's own test of a redirected target (combat/attack_declaration.py): an active creature that is not the
    attacker, in sight, and within the attack's range or reach."""
    return (target is not None and target.active and target.entity_id != attacker.entity_id
            and bool(engine._line_of_sight_actor_to_actor(attacker, target))
            and (range_ft is None or engine._distance_actor_to_actor(attacker, target) <= range_ft))


def compile_redirect_block(block: str, spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any]) -> list[dict[str, Any]] | None:
    if block != BLOCK:
        return None
    return [{**row, "block": BLOCK, "kind": spec.get("kind"), "pb": int(numbers.get("pb") or 2), "keeps_compiling": bool(spec.get("keeps_compiling"))}]


def retarget(engine: Any, attacker: Any, defender: Any, intent: Any, context: dict[str, Any]) -> dict[str, Any] | None:
    if not (_PROVIDERS or _CONSTRAINTS) or getattr(engine, "_redirection_busy", False):
        return None
    engine._redirection_busy = True  # an attack made by an answer to a redirection is not itself redirected again
    try:
        forced = None
        for _priority, _name, answer in _CONSTRAINTS:
            forced = answer(engine, attacker, defender, intent, context)
            if forced:
                break
        # A constraint that answered has settled what the attacker may declare, and that is final: no other
        # constraint is asked, so its own saving throw is not run again.  The attack now faces the creature the
        # answer names, and that creature's own printed defensive redirection is still answered for it (see the
        # module docstring); otherwise it faces the creature it was declared against, as before.
        current = defender if forced is None else engine.state.actors.get(forced.get("target_id"))
        if current is None:
            return forced
        for _priority, _name, answer in _PROVIDERS:
            from .typed_reactions import dispatch as invoke_strict

            result = invoke_strict(answer, engine, attacker, current, intent, context)
            if result:
                return result
        return forced
    finally:
        engine._redirection_busy = False
