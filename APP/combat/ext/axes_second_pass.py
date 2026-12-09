"""Sealed second-pass Axes descent and a general next-opportunity penalty."""
from .condition_ownership import remove_instance, refresh_owned

PENALTY = 'condition:typed.next_opportunity_penalty'


def penalty(ctx, row):
    from ..typed_executor import effect_expiry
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
        return {'mode': 'DISADVANTAGE', 'effect': 'Next Opportunity Attack penalty',
                'why': 'your next Opportunity Attack before this attacker’s next turn has Disadvantage'}
    return None


def native_mode(engine, context):
    actor = engine.state.actors.get(context.get('actor_id'))
    if context.get('source_id') == 'system:combat.opportunity_attack' and actor is not None and held(actor):
        return {'mode': 'DISADVANTAGE', 'effect': 'Next Opportunity Attack penalty',
                'why': 'your next Opportunity Attack before this attacker’s next turn has Disadvantage'}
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

