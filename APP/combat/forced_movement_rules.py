"""Pure rules math for forced movement (typed_executor.block_forced_movement reads it).

Owner-approved engine rule (2026-12-01): one pure function per piece of rules math. Nothing here
rolls dice, touches the engine or mutates a fight; each function answers one printed question.

  force_limit_cells(cultivation_level)      the Force Limit, the largest creature size a Force
                                            talent can move (Bible 02_aspects_of_the_dao/28_force.md:21)
  perpendicular_step(origin, aim, position)  the step perpendicular to the line, away from it,
                                            on the side the creature is on (Bible
                                            03_paths_and_subpaths/01_body_refining_subpaths.md:1854,
                                            02_aspects_of_the_dao/01_air.md:196)

Used by combat/typed_executor.py block_forced_movement and _push. The Force Limit's realm comes from
combat/realm_bands.py (the one table of the Cultivation Level bands).
"""

from __future__ import annotations

import math

from .realm_bands import realm_of

# The eight one-square steps a grid move can take.
_STEPS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))


# The largest creature footprint a Force talent moves, by realm (Large 2, Huge 3, Gargantuan 4 squares).
# A realm not listed (Nascent Soul, Immortal) has no limit.
_FORCE_LIMIT_BY_REALM = {"Mortal": 2, "Foundation": 3, "Core Formation": 4}


def force_limit_cells(cultivation_level: int) -> int | None:
    """The Force Limit's largest creature footprint in squares, or None for no limit.

    Bible 02_aspects_of_the_dao/28_force.md:21: "Force Limit (Max Creature Size Moved/Pinned):
    Mortal: Large - Foundation: Huge - Core Formation: Gargantuan - Nascent Soul: Any size." A
    creature's size is its footprint width in squares (Large 2, Huge 3, Gargantuan 4); the realm
    is read from the Cultivation Level bands in combat/realm_bands.py.
    """
    return _FORCE_LIMIT_BY_REALM.get(realm_of(cultivation_level))


def perpendicular_step(origin: tuple[int, int], aim: tuple[int, int], position: tuple[int, int]) -> tuple[int, int]:
    """One square step perpendicular to the line origin->aim, away from it, on the side position is on.

    Bible 02_aspects_of_the_dao/01_air.md:196 (Heaven-Splitting Gale, "hurled 40 feet perpendicular to
    the line") and
    03_paths_and_subpaths/01_body_refining_subpaths.md:1854 (Heaven-Returning Impact, "pushed up to 20
    feet perpendicular to the line"). The line runs from its user (origin) toward the square it was
    pointed at (aim); the creature stands on one side of it and is moved further to that side. A
    creature exactly on the line has no side; the first grid step of the perpendicular is used.
    The nearest of the eight grid steps to the exact perpendicular is chosen, so a diagonal line
    steps diagonally.
    """
    dx, dy = aim[0] - origin[0], aim[1] - origin[1]
    if not (dx or dy):
        return (0, 0)
    px, py = -dy, dx  # a perpendicular of the line, pointing to its left
    # Which side of the line the creature is on: the sign of the cross product of the line and it.
    side = dx * (position[1] - origin[1]) - dy * (position[0] - origin[0])
    sign = -1 if side < 0 else 1
    # The nearest grid step to the exact perpendicular: the largest cosine with it (a tie keeps the
    # first step in _STEPS order, so the answer is deterministic).
    step = max(_STEPS, key=lambda s: (s[0] * px + s[1] * py) / math.hypot(*s))
    return (step[0] * sign, step[1] * sign)

# --- Folded from APP/combat/ext/push_lengthening.py (ENGINLIVE20).
from typing import Any


BLOCK = "forced_movement_bonus"


def _compile(block: str, spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any]) -> list[dict[str, Any]] | None:
    if block != BLOCK:
        return None
    return [{**row, **{key: value for key, value in spec.items() if key not in {"block", "resource", "why"}}, "keeps_compiling": True}]


def _rows(engine: Any, actor_id: str) -> list[dict[str, Any]]:
    from .typed_reactions import _rows as rows

    return rows(engine, actor_id, BLOCK)


def _own(ctx: Any, subject: Any, row: dict[str, Any], effect: dict[str, Any]) -> bool:
    from .activation_settlement import profile
    from .typed_executor import size_width
    from .event_filters import ready
    from .source_expressions import mechanic_of

    if row.get("abilities") and mechanic_of(ctx.action).split("#")[0] not in row["abilities"] or not ready(ctx.engine, ctx.actor, row):
        return False
    if row.get("qi_powered") and not profile(ctx.engine, ctx.actor, ctx.action)["qi_powered"]:
        return False
    if row.get("once_per_turn"):  # one push or pull a turn
        flag = f"typed_once_turn:farther:{row['feature_id']}"
        if ctx.actor.turn_flags.get(flag):
            return False
        ctx.actor.turn_flags[flag] = 1
    if row.get("max_size_larger") is not None:
        return size_width(ctx, subject, "subject", effect) <= size_width(ctx, ctx.actor, "actor", effect) + int(row["max_size_larger"])
    return True


def _area(ctx: Any, subject: Any, zone: Any, owner: Any, row: dict[str, Any]) -> bool:
    if row.get("who") == "hostile" and subject.team_id == owner.team_id:
        return False
    if row.get("pusher") == "owner" and ctx.actor.entity_id != owner.entity_id:
        return False
    if row.get("aspect") and str(ctx.typed.get("aspect") or "") != str(row["aspect"]):
        return False
    if row.get("option"):
        action = ctx.engine.action_catalog.get(zone.source_definition_id)
        label = str((((getattr(action, "parameters", None) or {}).get("typed") or {}).get("option_label")) or "")
        if label.lower() != str(row["option"]).lower():
            return False
    return True


def bonus(ctx: Any, subject: Any, effect: dict[str, Any]) -> int | None:
    from . import zones
    from .source_expressions import mechanic_at

    engine = ctx.engine
    if not any(_rows(engine, actor_id) for actor_id in engine.state.actors):
        return None  # nobody in this fight has such a talent
    total = sum(int(row.get("ft") or 0) for row in _rows(engine, ctx.actor.entity_id) if not row.get("area") and _own(ctx, subject, row, effect))
    for zone in zones.typed_zones(engine):
        owner = engine.state.actors.get(zone.owner_id)
        if owner is None or engine.state.zones.get(zone.zone_id) is not zone or not engine._footprint_intersects(subject, zone.affected_cells):
            continue
        made_by = mechanic_at(engine, zone.source_definition_id).split("#")[0]
        total += sum(int(row.get("ft") or 0) for row in _rows(engine, owner.entity_id)
                     if row.get("area") and row.get("feature_id") == made_by and _area(ctx, subject, zone, owner, row))
    return total or None
