"""A pool whose points each remember the damage type they were made of ("each Essence records one damage type").

The types are kept beside the pool, one for each point, in a condition its owner can read. A point is spent like any
other cost; the damage it feeds then reads which types it may have (``damage_types_from``: the pool's id) and the type
chosen is the one the points spent take with them. ``alike``: every point spent was of that one type.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from .resource_labels import resource_name

MEMORY = "condition:typed.pool_types."


def held(actor: Any, pool: str) -> list[str]:
    return next((list(c.data["types"]) for c in actor.conditions.values() if c.condition_id == MEMORY + pool), [])


def _keep(engine: Any, actor: Any, pool: str, types: list[str], source: str) -> None:
    engine._remove_condition(actor, MEMORY + pool, source)
    if types:
        words = ", ".join(f"{kind.title()} {count}" for kind, count in Counter(types).items())
        engine._apply_condition(actor, MEMORY + pool, source, actor.entity_id, expires_on="END_OF_SCENE",
                                data={"types": types, "label": f"{resource_name(pool)}: {words}"})


def remember(engine: Any, actor: Any, pool: str, kind: str, points: int, source: str) -> None:
    if points > 0:
        _keep(engine, actor, pool, held(actor, pool) + [kind.upper()] * points, source)


def offered(actor: Any, effect: dict[str, Any]) -> dict[str, Any]:
    """The damage effect with the types the points just spent allow."""
    pool = effect["damage_types_from"]
    counts = Counter(held(actor, pool))
    least = sum(counts.values()) - actor.resources[pool] if effect.get("alike") else 1
    return {**effect, "damage_types": [kind for kind, count in counts.items() if count >= least] or effect["damage_types"]}


def spent(engine: Any, actor: Any, pool: str, kind: str, source: str) -> None:
    """The points spent are gone: first those of the type used, then the oldest."""
    types = held(actor, pool)
    for _ in range(len(types) - actor.resources[pool]):
        types.remove(kind if kind in types else types[0])
    _keep(engine, actor, pool, types, source)


def alike(actor: Any, pool: str) -> int:
    """How many of its points share one type."""
    return max(Counter(held(actor, pool)).values(), default=0)
