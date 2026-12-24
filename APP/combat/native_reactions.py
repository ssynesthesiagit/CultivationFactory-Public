from .condition_requirements import remove_instance, refresh_owned

PENALTY = 'condition:typed.next_opportunity_penalty'


def penalty(ctx, row):
    from .typed_executor import effect_expiry
    target = ctx.target
    if target is None or not target.active:
        return
    refresh_owned(ctx.engine, target, PENALTY, ctx.actor.entity_id, ctx.source)
    ctx.engine._apply_condition(target, PENALTY, ctx.source, ctx.actor.entity_id,
        expires_on=effect_expiry(ctx, row, target, condition=True),
        data={'label': f'Disadvantage on your next Opportunity Attack before the start of {ctx.actor.display_name}’s next turn.'})


def held(actor):
    return [(iid, c) for iid, c in actor.conditions.items() if c.condition_id == PENALTY]


def opportunity_mode(ctx, target):
    if ctx.typed.get('opportunity_of') and held(ctx.actor):
        return 'DISADVANTAGE'
    return None


def consume(engine, event_type, kwargs):
    if event_type != 'ATTACK_ROLLED':
        return
    source = kwargs.get('source_definition_id')
    action = engine.action_catalog.get(source)
    typed = ((action.parameters or {}).get('typed') or {}) if action else {}
    if source != 'system:combat.opportunity_attack' and not typed.get('opportunity_of'):
        return
    actor = engine.state.actors.get(kwargs.get('actor_id'))
    if actor is not None:
        for iid, condition in held(actor):
            remove_instance(engine, actor, iid, source)


def descent(ctx, row):
    """Resolve the printed safe descent to a supported surface beneath a flyer."""
    from .flight import profile
    from .falling import supported
    from .movement_routes import volume_route
    from .typed_executor import run_effects
    target = ctx.target
    if target is None or target.position.z <= 0:
        return
    capability = profile(ctx.engine, target)
    if capability.hover or capability.speed_ft <= 0:
        return
    surface = next((target.position.model_copy(update={'z': z})
                    for z in range(target.position.z - 1, max(-1, target.position.z - 7), -1)
                    if supported(ctx.engine, target, target.position.model_copy(update={'z': z}))), None)
    path = ([target.position] + [target.position.model_copy(update={'z': z})
            for z in range(target.position.z - 1, surface.z - 1, -1)]) if surface is not None else []
    if not path or not volume_route(ctx.engine, target, path, ctx.source):
        ctx.engine._append_event('PASSIVE_TRIGGERED', ctx.source, actor_id=ctx.actor.entity_id,
            target_ids=(target.entity_id,), payload={'log':
                f'{target.display_name} needs a manual safe descent ruling: the complete route and landing could not be completed. Choose a legal landing within 30 feet; do not apply falling damage.'})
        return
    if target.position == surface:
        run_effects(ctx, [{'type': 'condition', 'condition': 'prone', 'duration': 'instant'}])



from typing import Any

from .typed_executor import CONDITION_PREFIX, is_active_typed_condition

CONDITION = CONDITION_PREFIX + "opportunity_attack_mode"
MAKER = "maker"
TARGET = "target"


def apply_next_opportunity_attack_mode(engine: Any, holder: Any, mode: str, *, side: str, source_definition_id: str,
                                       source_actor_id: Any, expires_on: str, label: str, source_ability: str = "Opportunity Attack",
                                       origin_save: dict[str, Any] | None = None) -> None:
    """Give `holder` one "next Opportunity Attack" mode (side MAKER or TARGET) until `expires_on`."""
    data = {"rule": {"opportunity_attack_mode": {"mode": mode, "next": True, "side": side, "source_ability": source_ability}},
            "label": label, **({"origin_save": origin_save} if origin_save else {})}
    engine._apply_condition(holder, CONDITION, source_definition_id, source_actor_id, expires_on=expires_on, data=data)


def _in_opportunity_attack_window(engine: Any, actor_id: Any) -> bool:
    from .typed_reactions import current_opportunity_attacker
    return actor_id is not None and current_opportunity_attacker(engine) == actor_id


def _held_rules(creature: Any, side: str) -> list[tuple[Any, dict[str, Any]]]:
    out = []
    for held in creature.conditions.values():
        if held.condition_id == CONDITION and is_active_typed_condition(held):
            rule = ((held.data or {}).get("rule") or {}).get("opportunity_attack_mode") or {}
            if rule.get("side", MAKER) == side:
                out.append((held, rule))
    return out


def opportunity_attack_mode(ctx: Any, target: Any) -> str | None:
    """Read-only: the mode a "maker" condition on the attacker gives the Opportunity Attack being rolled."""
    if not _in_opportunity_attack_window(ctx.engine, ctx.actor.entity_id):
        return None
    return next((rule["mode"] for _held, rule in _held_rules(ctx.actor, MAKER)
                 if rule.get("mode") in ("ADVANTAGE", "DISADVANTAGE")), None)


def opportunity_attack_mode_against_target(ctx: Any, target: Any) -> str | None:
    """Read-only: the mode a "target" condition on the attacked creature gives the Opportunity Attack made against it."""
    if target is None or not _in_opportunity_attack_window(ctx.engine, ctx.actor.entity_id):
        return None
    from .event_filters import walked_ft

    return next((rule["mode"] for _held, rule in _held_rules(target, TARGET) if rule.get("mode") in ("ADVANTAGE", "DISADVANTAGE")
                 and (not rule.get("after_moving_ft") or walked_ft(ctx.engine, target) >= rule["after_moving_ft"])), None)


def _spend(creature: Any, engine: Any, side: str) -> None:
    for held, rule in _held_rules(creature, side):
        if rule.get("next"):
            engine._remove_condition(creature, CONDITION, held.source_definition_id)
            return


def opportunity_attack_spent(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """A "next" Opportunity Attack uses its condition up on the roll it was answered for (either side)."""
    actor_id = kwargs.get("actor_id")
    if event_type != "ATTACK_ROLLED" or not _in_opportunity_attack_window(engine, actor_id):
        return
    if (actor := engine.state.actors.get(actor_id)) is not None:
        _spend(actor, engine, MAKER)
    for target_id in kwargs.get("target_ids") or ():
        if (target := engine.state.actors.get(target_id)) is not None:
            _spend(target, engine, TARGET)
