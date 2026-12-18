"""Hold Position's evented once-per-turn receipt, shared by every seat.

The ordinary per-turn reset and reducer own this integer receipt. Hold remains
available on each new turn; accepting it never spends an Action or ends a turn.
"""
from typing import Any

SOURCE = 'system:combat.hold_position'
FLAG = 'once_per_turn:' + SOURCE


def used(actor):
    return actor.turn_flags.get(FLAG) == actor.turns_started


def claim(engine, actor):
    if used(actor):
        raise ValueError('Hold Position has already been used this turn.')
    actor.turn_flags[FLAG] = int(actor.turns_started)
    engine._append_event('ONCE_PER_TURN_CLAIMED', SOURCE, actor_id=actor.entity_id,
        payload={'scope': SOURCE, 'turns_started': int(actor.turns_started)})


# --- Folded from combat.ext.hold_still (ENGINLIVE16).
GRAPPLED = "condition:typed.grappled"


def moved_ft(engine: Any, actor: Any) -> int:
    """Willing movement this turn; shared by Shift Position and sniper_lines' Breath-Held Shot."""
    from .gate2_runtime_models import Position
    from .movement_history import willing_route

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


def grappled_by(engine: Any, actor: Any) -> list[Any]:
    """The creatures this one is grappling now."""
    return sorted((other for other in engine.state.actors.values() if other.active and other.entity_id != actor.entity_id
                   and any(c.condition_id == GRAPPLED and c.source_actor_id == actor.entity_id for c in other.conditions.values())),
                  key=lambda other: other.entity_id)
