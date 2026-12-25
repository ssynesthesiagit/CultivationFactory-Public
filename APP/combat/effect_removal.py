"""Exact-instance removal for a typed effect row, shared by its two callers.

Consumers: combat/effect_endings.py (the end_effect handler, for the instance
it selected to end) and combat/roll_checkpoints.py (condition_relief, for the
instance the player chose to end). Both remove through the engine's
``_remove_*_instance`` seam, so CONDITION_REMOVED / MODIFIER_REMOVED
subscribers run as usual.
"""
from __future__ import annotations

from typing import Any


def remove_instance(ctx: Any, holder: Any, kind: str, key: str, item: Any) -> None:
    if kind == "condition":
        from .typed_executor import removal_refused

        if removal_refused(ctx):
            return
        ctx.engine._remove_condition_instance(holder, key, ctx.source, actor_id=ctx.actor.entity_id,
            payload={"condition_id": item.condition_id, "instance_id": key, "reason": "ENDED"}, expected=item)
    else:
        ctx.engine._remove_modifier_instance(holder, key, ctx.source, actor_id=ctx.actor.entity_id,
            payload={"modifier_id": key, "reason": "ENDED"}, expected=item)
