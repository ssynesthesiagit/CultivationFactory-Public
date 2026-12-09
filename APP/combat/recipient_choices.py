"""Transactional subset selection before technique target reactions.

The engine's recipient selectors (qi_subpaths_2.choose_before_smoke and
rider_outcomes.choose_area_recipients_before_reactions), normally an opted-in
effect plus the existing choice transport, may replace ctx.targets with a unique
subset of the already filtered live ActorState objects, never widen eligibility.
Every target reaction, save and effect receives that final action-local roster.
No transient roster is written into saved state.
"""


def apply(ctx):
    from .control_flow import CheckpointError
    from .ext.qi_subpaths_2 import choose_before_smoke
    from .ext.rider_outcomes import choose_area_recipients_before_reactions
    eligible = {actor.entity_id: actor for actor in ctx.targets}
    try:
        replies = (choose_before_smoke(ctx), choose_area_recipients_before_reactions(ctx))
    except CheckpointError:
        raise
    except Exception as exc:
        raise CheckpointError(f'before_target_reactions: {exc}') from exc
    if any(reply is not None for reply in replies):
        raise CheckpointError('Recipient choice hooks must return None')
    if (not isinstance(ctx.targets, list) or any(eligible.get(getattr(actor, 'entity_id', None)) is not actor
            or not actor.active for actor in ctx.targets)
            or len({actor.entity_id for actor in ctx.targets}) != len(ctx.targets)):
        raise CheckpointError('Recipient choices must be a unique subset of eligible creatures')
    ctx.target = ctx.targets[0] if len(ctx.targets) == 1 else None
