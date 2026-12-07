"""Native state-event delivery for Gate2 and its Gate3/Gate4 consumers.

The engine's condition, object and resource lifecycle observers receive every
recorded event here, without depending on Gate4's separate controller event
notifications.
"""
from . import ext


def dispatch(engine, event):
    """Deliver a recorded event exactly once; strict nested calls are bounded."""
    depth = getattr(engine, '_state_event_depth', 0)
    if depth >= 8:
        raise ext.CheckpointError('An effect repeated too many times; the action was cancelled.')
    engine._state_event_depth = depth + 1
    try:
        from .hit_settlement import after_damage

        # A committed damage receipt inside a hit waits for that hit's consequences.
        if not (event.event_type == 'DAMAGE_COMMITTED' and after_damage(engine, lambda: _observe(engine, event))):
            try:
                _observe(engine, event)
            except ext.CheckpointError:
                raise
            except Exception as exc:
                raise ext.CheckpointError(f'state_event: {exc}') from exc
    finally:
        engine._state_event_depth = depth


def _observe(engine, event):
    """The engine's state-event observers, in the order they always ran (by module)."""
    from .ext.bound_objects import native_lifecycle
    from .ext.carrying import encumbered_applied
    from .ext.item_lifecycle import destroyed_object
    from .ext.response_limits import clear_old_round
    from .ext.standard_conditions import lost_benefits
    from .ext.trigger_occurrence import reset_on_intent
    from .ext.zero_hp_triggers import fresh_zero
    from .ext.zone_tick_producers import spent_in_field

    native_lifecycle(engine, event)
    encumbered_applied(engine, event)
    destroyed_object(engine, event)
    clear_old_round(engine, event)
    lost_benefits(engine, event)
    reset_on_intent(engine, event)
    fresh_zero(engine, event)
    spent_in_field(engine, event)


def reaction_completed(engine, actor, source_definition_id):
    """Completion of a native receipt or finalized d20 reaction: no engine rule acts on it.

    Kept for combat/ext/d20_rewrite.py's caller until HOOKCUT5 removes the plug-in layer.
    """
