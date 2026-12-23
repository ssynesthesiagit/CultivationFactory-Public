"""Attack declaration checkpoint shared by typed, fixture and C3 attacks."""

from __future__ import annotations

from typing import Any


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


# --- Who the attack is aimed at when it is rolled ---
# Two rules can change that, in this order. A declaration save (combat/relations.py declaration_redirect) says whom the
# attacker may aim at. Then an ally of the creature it is aimed at may answer with "become the attack's target instead":
# an ``ally_attacked`` row whose effects hold ``redirect_attack``.


def legal_target(engine: Any, attacker: Any, target: Any, range_ft: int | None) -> bool:
    """An active creature that is not the attacker, in sight, and within the attack's range or reach."""
    return (target is not None and target.active and target.entity_id != attacker.entity_id
            and bool(engine._line_of_sight_actor_to_actor(attacker, target))
            and (range_ft is None or engine._distance_actor_to_actor(attacker, target) <= range_ft))


def retarget(engine: Any, attacker: Any, defender: Any, intent: Any, context: dict[str, Any]) -> dict[str, Any] | None:
    from .relations import declaration_redirect

    if getattr(engine, "_redirection_busy", False):
        return None
    engine._redirection_busy = True  # an attack made by an answer to a redirection is not itself redirected again
    try:
        forced = declaration_redirect(engine, attacker, defender, intent, context)
        aimed_at = engine.state.actors[forced["target_id"]] if forced else defender
        return take_the_attack(engine, attacker, aimed_at, intent, context) or forced
    finally:
        engine._redirection_busy = False


def take_the_attack(engine: Any, attacker: Any, ally: Any, intent: Any, context: dict[str, Any]) -> dict[str, Any] | None:
    """"Move up to 10 feet into an open space adjacent to the ally and become the attack's target instead" (Interpose).

    ``move_ft`` is how far the reactor may step for it; without one it takes the attack where it stands. It is offered
    only from a space where the attack can still reach it. A computer fighter takes the blow for a weaker ally only."""
    from . import typed_reactions as reactions
    from .typed_executor import commit_reaction_walk, reaction_walks

    spec, range_ft = context["attack_spec"], context.get("range_ft")
    declared = {**spec, "range_ft": range_ft, "source_definition_id": context.get("source_id")}
    for bystander, row in reactions.ally_attacked_rows(engine, ally, attacker, declared, takes_the_attack=True):
        step = next(effect for effect in row["effects"] if effect.get("type") == "redirect_attack")
        stood = bystander.position
        walks = reaction_walks(engine, bystander, int(step.get("move_ft") or 0))
        path = None
        for square in walks:
            bystander.position = square
            if (legal_target(engine, attacker, bystander, range_ft)
                    and (not step.get("move_ft") or engine._distance_actor_to_actor(bystander, ally) <= 5)):
                path = walks[square]
                break
        bystander.position = stood
        if path is None or (not reactions._asking(engine, bystander, row) and bystander.current_hp <= ally.current_hp):
            continue
        if not reactions._consent(engine, row, bystander, "ATTACK_DECLARED", trigger={
                "actor_id": attacker.entity_id, "target_id": ally.entity_id, "source_id": context.get("source_id")}):
            continue
        with reactions._reaction_activation(engine, bystander, attacker, row, range_subject=ally) as permitted:
            if not permitted:
                continue
            reactions._open(engine, row, bystander, (attacker.entity_id, ally.entity_id), "ATTACK_DECLARED", {"protects": ally.entity_id})
            if not reactions._spend_generic(engine, bystander, row):
                continue
            reactions.spend_reaction(engine, bystander, row)
            commit_reaction_walk(engine, bystander, row["feature_id"], path)
            reactions._run_generic_effects(engine, bystander, attacker, row, [e for e in row["effects"] if e is not step],
                                           intent, protects=ally, recipient=bystander, attack_spec=spec)
            engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=bystander.entity_id, target_ids=(attacker.entity_id,),
                                 payload={"checkpoint": "ATTACK_DECLARED", "protects": ally.entity_id})
            return {"source_id": row["feature_id"], "target_id": bystander.entity_id}
    return None
