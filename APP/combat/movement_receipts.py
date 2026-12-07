"""Primitive committed-motion notifications for teleport and motion consumers.

Every committed_teleport_receipt consumer was an ability add-on (STRIPALL), so a
committed landing publishes nothing and changes no persisted state.
"""


def teleport_committed(ctx, subject, previous, destination, movement_event, *,
                       movement_context, unwilling, forced,
                       settlement_source_id=None, settlement_feature_id=None):
    """Former publication of one actual landing; inert. Kept only for typed_executor's caller; remove with it."""
