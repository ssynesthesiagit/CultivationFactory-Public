"""Spend what is left of a named pool and scale an ability's dice by everything spent (rider lane C7, 2026-09-30).

Shared by abilities printed as "Cost: ... and all current <Pool>" with damage "+1d10 per <unit> spent" (Adamantine Descent:
"7 Stamina and all current Thunder Charges", "8d10 ... + 1d10 per Charge spent"), and by a printed "spend up to N <Pool>"
whose cost form carries a variable amount (VARSPEND1, 2026-12-08). The action's typed cost pays the printed
minimum (so an ability that needs "at least 3 Charges" is only offered with 3); this effect spends the rest when the ability
resolves and runs its nested effects with the extra dice:

    {"type": "spend_pool_scaled", "resource_id": "resource:named.thunder_charge", "counted_cost": 3,
     "maximum": 3, "maximum_formula": null,
     "per_unit": {"count": 1, "sides": 10}, "effects": [ ...rows run with the scaled dice... ]}

``counted_cost`` is how many units the action's own cost already spent (they count as spent). Every damage/extra_damage row
nested in ``effects`` whose dice have ``per_unit.sides`` sides gains ``per_unit.count`` dice per unit spent; the rows are
copied, never the character's compiled definitions. Spending uses the engine's evented _spend_resource. Inert for any other
action: nothing happens unless an owned typed action carries the row.

Without ``maximum`` the row spends the whole remaining pool, as it always has ("all current X"). With ``maximum`` (a number,
or ``maximum_formula`` naming a number the executor already evaluates, such as "pb") it spends between 0 and
``maximum - counted_cost`` more, never more than the actor holds, chosen through the shared choice transport (an automated
actor takes the largest amount). The total spent is published to the row's effects as the formula variable ``pool_spent``
(the same value the dice scaling reads): this module puts it in the nested effects' context numbers, and
typed_amounts resolves a supplied ``pool_spent`` like ``pb``. Core code never reads it back from here.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from typing import Any


def _scale(rows: Any, sides: int, extra: int) -> None:
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        dice = row.get("dice")
        if row.get("type") in ("damage", "extra_damage") and isinstance(dice, dict) and int(dice.get("sides") or 0) == sides \
                and dice.get("count") is not None:
            row["dice"] = {**dice, "count": int(dice["count"]) + extra}
        for key in ("on_fail", "on_success", "on_hit", "on_miss", "effects"):
            _scale(row.get(key), sides, extra)


def _choose_extra(ctx: Any, resource: str, cap: int, name: str) -> int:
    """How many units beyond the counted cost this use spends: the player's answer through the shared
    choice transport, the largest amount for an automated actor, and never above the cap."""
    if cap <= 0:
        return 0
    from .needle import ask, checkpoint_id

    from ..resource_labels import resource_name
    pool = resource_name(resource)
    options = [str(amount) for amount in range(1, cap + 1)]
    picked = ask(ctx.engine, ctx.intent,
                 checkpoint_id(ctx.engine, "variable_spend", ctx.source, resource),
                 ctx.actor, "choice:needle.variable_spend", options,
                 labels={option: f"Spend {option} more {pool}" for option in options},
                 preferred=[str(cap)], allow_decline=True,
                 prompt=f"{name}: choose how many more {pool} to spend (up to {cap}).",
                 name=name, feature_id=ctx.source)
    return int(picked[0]) if picked else 0


def spend_pool_scaled(ctx: Any, row: dict[str, Any]) -> None:
    from ..typed_executor import run_effects

    resource = str(row["resource_id"])
    left = int(ctx.actor.resources.get(resource, 0) or 0)
    counted = int(row.get("counted_cost") or 0)
    bounded = "maximum" in row or row.get("maximum_formula")
    if bounded:
        maximum = int(row.get("maximum") or 0)
        if row.get("maximum_formula"):
            maximum = int(ctx.formula(str(row["maximum_formula"])) or 0)
        extra = _choose_extra(ctx, resource, max(0, min(maximum - counted, left)), str(ctx.action.display_name))
    else:
        extra = left
    if extra > 0:
        ctx.engine._spend_resource(ctx.actor, resource, extra, ctx.source)
    spent = counted + extra
    per = row.get("per_unit") or {}
    rows = copy.deepcopy(row.get("effects") or [])
    _scale(rows, int(per.get("sides") or 0), int(per.get("count") or 1) * spent)
    # Publish the total to the nested effects as the formula variable ``pool_spent`` in their context
    # numbers (a child context, so the caller's numbers and any later effects keep their own values).
    run_effects(replace(ctx, typed={**ctx.typed, "numbers": {**ctx.numbers, "pool_spent": spent}}), rows)
