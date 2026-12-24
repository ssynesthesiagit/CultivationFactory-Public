"""Exact-instance removal for a typed effect row, shared by its two callers.

Consumers: combat/effect_endings.py (the end_effect handler, for the instance
it selected to end) and combat/roll_checkpoints.py (condition_relief, for the
instance the player chose to end). Both remove through the engine's
``_remove_*_instance`` seam, so CONDITION_REMOVED / MODIFIER_REMOVED
subscribers run as usual.

An ended condition is remembered in ``ctx.damage_cache["ended_conditions"]``
at this one removal point, in removal order, for a later ``reapply_ended``
row in the same activation (combat/effect_kinds.py reads it). Removals by
subscribers during the cascade do not come through here, so they are not
remembered. A suppressed condition is not removed here and is not remembered.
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
        if key not in holder.conditions:
            ctx.damage_cache.setdefault("ended_conditions", []).append(item)
    else:
        ctx.engine._remove_modifier_instance(holder, key, ctx.source, actor_id=ctx.actor.entity_id,
            payload={"modifier_id": key, "reason": "ENDED"}, expected=item)
