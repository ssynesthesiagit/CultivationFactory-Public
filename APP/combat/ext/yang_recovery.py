"""Recovery creature-event checkpoints and the ``recovery_bonus`` effect.

TEMP_HP_GRANTED with a real gain offers ``temp_hp_gained``; a positive gain in one of the three core CP pools offers
``cp_restored``. ``recovery_bonus`` adds PB + key to Temporary HP when answering that grant, otherwise uses the ordinary
healing block. The transient event context is restored in finally.

The old Yang add-on is kept read-only in reference/addons/combat/ext/yang_recovery.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

from . import effect, hook

CP = {"resource:core.qi", "resource:core.stamina", "resource:core.resonance"}


@effect("recovery_bonus")
def bonus(ctx: Any, row: dict[str, Any]) -> None:
    from ..typed_executor import _default_subject, block_healing

    event = getattr(ctx.engine, "_yang_recovery_event", None) or {}
    if event.get("kind") != "temp_hp_gained":
        block_healing(ctx, {**row, "type": "healing"})
        return
    amount = int(ctx.numbers.get("pb") or 0) + int(ctx.numbers.get("key_mod") or 0)
    for subject in _default_subject(ctx, row, harmful=False):
        if subject.entity_id == event.get("subject"):
            ctx.engine._grant_temp_hp(subject, max(0, subject.temporary_hp + amount), ctx.source, ctx.actor.entity_id)


@hook("event")
def recovery(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    payload = kwargs.get("payload") or {}
    if event_type == "TEMP_HP_GRANTED" and int(payload.get("after") or 0) > int(payload.get("before") or 0):
        kind = "temp_hp_gained"
        targets = kwargs.get("target_ids") or ()
    elif event_type == "RESOURCE_GAINED" and payload.get("resource_id") in CP and int(payload.get("gained") or 0) > 0:
        kind, targets = "cp_restored", [kwargs.get("actor_id")]
    else:
        return
    from .. import typed_reactions

    prior = getattr(engine, "_yang_recovery_event", None)
    try:
        for target_id in targets:
            subject = engine.state.actors.get(target_id)
            if subject is None or not subject.active:
                continue
            engine._yang_recovery_event = {"kind": kind, "subject": target_id}
            typed_reactions.on_creature_event(engine, subject, kind)
    finally:
        engine._yang_recovery_event = prior
