"""Shared movement and grappling queries: ``moved_ft(engine, actor)`` (this turn's willing movement; reloaded history,
teleports and free steps count, forced displacement does not) and ``grappled_by(engine, actor)`` (the creatures an actor is
grappling now).

The old add-on is kept read-only in reference/addons/combat/ext/hold_still.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

GRAPPLED = "condition:typed.grappled"


def moved_ft(engine: Any, actor: Any) -> int:
    """Willing movement this turn; shared by Shift Position and sniper_lines' Breath-Held Shot."""
    from ..gate2_runtime_models import Position
    from ..movement_history import willing_route

    total = 0
    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED" and event.actor_id == actor.entity_id:
            break
        payload = event.payload or {}
        if event.event_type != "MOVEMENT_COMMITTED" or event.actor_id != actor.entity_id or payload.get("forced"):
            continue
        if payload.get("teleport"):
            path = [Position(**cell) for cell in payload.get("path") or [] if isinstance(cell, dict)]
            if len(path) >= 2:
                total += engine.grid.distance_ft(path[0], path[-1])
        else:
            total += max(0, len(willing_route(payload)) - 1) * engine.grid.square_size_ft
    return total


def movement_requirement(ctx: Any, row: dict[str, Any], subject: Any) -> bool | None:
    """Whether ``subject`` moved at least ``row``'s ``if_moved_ft`` this turn (Turn the Foot's Prone clause).

    Called directly by ``typed_executor._subject_refused`` alongside the creature-kind, physiology and
    absence checks. None (the default) means the row prints no movement requirement, so every other
    ability is unaffected. A refused subject gets one table note naming what was required, unless the
    engine is listing legal choices (then a fight event would stale every offered button).
    """
    needed = row.get("if_moved_ft")
    if needed is None:
        return None
    moved = moved_ft(ctx.engine, subject)
    if moved >= int(needed):
        return None
    from ..history_feed import note
    from .d20_rewrite import _while_listing

    if not _while_listing():
        note(ctx.engine, ctx.source, ctx.actor,
             f"{subject.display_name} moved {moved} feet; {needed} feet are required.", (subject,))
    return False


def grappled_by(engine: Any, actor: Any) -> list[Any]:
    """The creatures this one is grappling now."""
    return sorted((other for other in engine.state.actors.values() if other.active and other.entity_id != actor.entity_id
                   and any(c.condition_id == GRAPPLED and c.source_actor_id == actor.entity_id for c in other.conditions.values())),
                  key=lambda other: other.entity_id)
