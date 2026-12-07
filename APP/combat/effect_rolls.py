"""Shared non-d20 amount rolls for typed effects, reactions and plug-in responses.

Consumers: typed_executor, typed_reactions and ext.yang_sun_marks.
Callers retain event recording and delivery.
"""
from typing import Any


def roll_amount(engine: Any, actor: Any, spec: Any, source: str, reason: str, *,
                critical: bool = False) -> Any:
    return engine.roller.roll(spec, actor_id=actor.entity_id, reason=reason, critical=critical)
