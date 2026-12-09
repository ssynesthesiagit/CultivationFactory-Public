"""Native state-event delivery for Gate2 and its Gate3/Gate4 consumers.

The engine's condition, object and resource lifecycle observers receive every
recorded event here, without depending on Gate4's separate controller event
notifications.
"""
from typing import Any

from .control_flow import CheckpointError


def dispatch(engine, event):
    """Deliver a recorded event exactly once; strict nested calls are bounded."""
    depth = getattr(engine, '_state_event_depth', 0)
    if depth >= 8:
        raise CheckpointError('An effect repeated too many times; the action was cancelled.')
    engine._state_event_depth = depth + 1
    try:
        from .hit_settlement import after_damage

        # A committed damage receipt inside a hit waits for that hit's consequences.
        if not (event.event_type == 'DAMAGE_COMMITTED' and after_damage(engine, lambda: _observe(engine, event))):
            try:
                _observe(engine, event)
            except CheckpointError:
                raise
            except Exception as exc:
                raise CheckpointError(f'state_event: {exc}') from exc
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


def remember_recorded_event(engine: Any, event: Any) -> None:
    """Shared identity seam for prepared_actions.on_event and extension event dispatch.

    Gate 2 supplies the actual recorded Event to prepared_actions before Gate 4
    dispatches it. Remember it before Ready delivery and again in that delivery's
    finally block: children dispatch their own identity, then the parent resumes
    with its original identity even when Ready appended events or paused.
    Holds one transient reference on the engine; never serialized, never changes
    event bytes or delivery order, and performs no ability behavior.
    """
    engine._ext_recorded_event = event
