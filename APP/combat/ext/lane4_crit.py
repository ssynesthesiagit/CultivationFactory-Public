"""critical_extra: a public reader for the extra dice the latest critical hit rolled, for downstream readers.

The old add-on (Find Gap and Helmet Discipline) is kept read-only in reference/addons/combat/ext/lane4_crit.py
(STRIPALL 2026-12-07).
"""
from __future__ import annotations

from typing import Any


def critical_extra(engine: Any, target_id: str, attacker_id: str | None) -> int:
    """The extra dice a critical hit on ``target_id`` by ``attacker_id`` just rolled (0 when the latest roll was no crit)."""
    for event in reversed(engine.events[-25:]):
        if event.event_type == "DAMAGE_ROLLED" and event.actor_id == attacker_id and target_id in (event.target_ids or ()):
            payload = event.payload or {}
            dice = list(payload.get("dice") or ())
            if not payload.get("critical") or len(dice) < 2:
                return 0
            return sum(int(value) for value in dice[len(dice) // 2:])  # the roller doubles the count: the second half is the crit
    return 0
