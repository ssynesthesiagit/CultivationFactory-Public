"""Read shared resource-cost rows in either persisted pair or typed-dictionary form.

Decision text and extension policy hooks both consume compiled cost rows.
"""
from __future__ import annotations

import copy
from dataclasses import replace
from typing import Any


def parts(cost: Any) -> tuple[Any, Any]:
    """Return (resource id, amount) from a persisted pair or typed cost mapping."""
    if isinstance(cost, (tuple, list)):
        return (cost[0], cost[1]) if len(cost) >= 2 else (None, None)
    if isinstance(cost, dict):
        return cost.get("resource_id"), cost.get("amount")
    return None, None


def as_dict(cost: Any) -> dict[str, Any]:
    """Normalize a cost row for consumers whose policy hooks use typed mappings."""
    if isinstance(cost, dict):
        return cost
    resource, amount = parts(cost)
    return {"resource_id": resource, "amount": amount}

# Shared helpers for the pool a printed "CP" belongs to, at build time and in a
# live fight. "CP" is the game's Path pool, and it is not always Qi: a Body
# Refining fighter's is Stamina, a Spirit Awakening fighter's is Resonance.
# In a fight ask the fighter (of/restore_pool); while compiling there is no
# fighter yet, so build_pool returns None rather than guessing.


def path_pool_ids() -> tuple[str, ...]:
    """The pools a printed "CP" may mean, in the fixed tie-break order (the engine's own list)."""
    from .typed_executor import CP_POOLS

    return tuple(CP_POOLS)


def all_of(actor: Any) -> tuple[str, ...]:
    """Every Path pool this fighter really holds, in the fixed tie-break order."""
    pools = path_pool_ids()
    held = getattr(actor, "resources", None) or {}
    return tuple(pool for pool in pools if pool in held or held.get(pool, 0) > 0)


def of(actor: Any, *, at_least: int = 0) -> str | None:
    """This fighter's Path pool, or None when they have none (or none with at_least to spend)."""
    held = getattr(actor, "resources", None) or {}
    if at_least > 0:
        return next((pool for pool in all_of(actor) if int(held.get(pool, 0)) >= int(at_least)), None)
    return all_of(actor)[0] if all_of(actor) else None


# Spend from a named pool and scale an ability's dice by everything spent:
# {"type": "spend_pool_scaled", "resource_id": ..., "counted_cost": 3,
# "per_unit": {"count": 1, "sides": 10}, "effects": [...]}. Inert for any other action.
# Without "maximum" the row spends the whole remaining pool ("all current X"); with
# "maximum" (or "maximum_formula", e.g. "pb") it spends 0 to maximum-counted_cost more,
# never more than held, chosen through the shared choice transport. The total spent is
# published to the nested effects as the formula variable "pool_spent".

def _scale(rows: Any, sides: int, extra: int) -> None:
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        dice = row.get("dice")
        if row.get("type") in ("damage", "extra_damage", "damage_modifier", "healing") and isinstance(dice, dict) and int(dice.get("sides") or 0) == sides \
                and dice.get("count") is not None:
            row["dice"] = {**dice, "count": int(dice["count"]) + extra}
            if row.get("dice_by_cl"):  # the level table replaces "dice" when rolled, so it grows too
                row["dice_by_cl"] = [[low, high, count + extra, size] for low, high, count, size in row["dice_by_cl"]]
        for key in ("on_fail", "on_success", "on_hit", "on_miss", "effects"):
            _scale(row.get(key), sides, extra)


def per_unit_rows(row: dict[str, Any], total: int, numbers: dict[str, int]) -> list[dict[str, Any]]:
    """The ``effects`` of a row, grown by its ``per_unit`` dice for every unit spent."""
    from .typed_amounts import by_cl

    per, rows = row.get("per_unit") or {}, copy.deepcopy(row.get("effects") or [])
    _scale(rows, int(per.get("sides") or 0), min(total, per.get("most", total)) * by_cl(per.get("count_by_cl"), numbers, per.get("count", 1)))
    return rows


def scaled(ctx: Any, row: dict[str, Any], total: int) -> None:
    """Run ``per_unit_rows``; they read the number as ``pool_spent``."""
    from .typed_executor import run_effects

    run_effects(replace(ctx, typed={**ctx.typed, "numbers": {**ctx.numbers, "pool_spent": total}}), per_unit_rows(row, total, ctx.numbers))


def _choose_extra(ctx: Any, resource: str, cap: int, name: str) -> int:
    """How many units beyond the counted cost this use spends: the player's answer through the shared
    choice transport, the largest amount for an automated actor, and never above the cap."""
    if cap <= 0:
        return 0
    from .needle import ask, checkpoint_id
    from .resource_labels import resource_name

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
    """With both bounds (e.g. maximum 5 and maximum_formula "trigger_damage"), the smaller one applies.
    A resource_id of "held_in_<state>" spends a stored amount instead of pool points. ``choose`` False: as much as it can, nobody is asked.
    "reserve": {"amount": 2, "on_fail": [...]} spends those extra units on a replacement for the save's damage."""
    from .typed_executor import active, pool_of
    from .save_context import pick

    holder = ctx.targets[0] if row.get("from") == "target" and ctx.targets else ctx.actor
    resource = pool_of(holder, str(row["resource_id"]))
    store = resource.removeprefix("held_in_") if resource.startswith("held_in_") else None
    held = active(ctx.engine, holder, store) if store else None
    left = held.data["holds"] if held else int(holder.resources.get(resource, 0) or 0)
    counted = int(row.get("counted_cost") or 0)
    bounded = "maximum" in row or row.get("maximum_formula")
    if bounded:
        maximum = row.get("maximum")
        if row.get("maximum_formula"):
            worth = int(ctx.formula(str(row["maximum_formula"])) or 0)
            maximum = worth if maximum is None else min(maximum, worth)
        extra = max(0, min(int(maximum or 0) - counted, left))
        if row.get("choose") is not False:
            extra = _choose_extra(ctx, store or resource, extra, str(ctx.action.display_name))
    else:
        extra = left
    if held and extra:
        if extra == left:
            ctx.engine._remove_condition_instance(holder, held.instance_id, ctx.source)
        else:
            held.data["holds"] -= extra
            held.data["label"] = f"{held.data['label'].rsplit(': ', 1)[0]}: {left - extra}"
    elif extra > 0:
        ctx.engine._spend_resource(holder, resource, extra, ctx.source)
    spent = counted + extra
    reserve = row.get("reserve")
    if reserve and extra >= reserve["amount"] and pick(ctx.engine, holder, "reserve", ctx.action.display_name, [reserve["label"]], subject=holder):
        effects = copy.deepcopy(row["effects"])
        effects[0]["on_fail"][:1] = reserve["on_fail"]
        row = {"effects": effects}
    scaled(ctx, row, spent)


# Temporary represented-pool capacity, bound to an explicit condition anchor.

STATE = 'condition:typed.resource_capacity'


def grant(ctx, spec):
    """Independent sources stack; a source is idempotent. With ``lose`` the ``bonus`` lowers the maximum, and ``applies_to`` "target"
    names whose pool it is ("cp": whichever pool of Cultivation Points it has).

    An anchor row grows the maximum only while that named anchor condition is
    held and is withdrawn when it goes; a counted duration row with no anchor
    is the ordinary timed grant. The removal snapshot supplies the original base
    even when no grants remain.
    """
    from .typed_executor import pool_of

    actor, engine = ctx.target if spec.get('applies_to') == 'target' else ctx.actor, ctx.engine
    pool = pool_of(actor, spec['resource_id'])
    anchor = spec.get('anchor')
    if anchor:
        amount = int(spec['amount'])
        if amount <= 0 or pool not in actor.resources:
            return
        if not any(c.condition_id == anchor for c in actor.conditions.values()):
            return
    else:
        # Timed grant: the printed duration decides, and it must be one the engine removes.
        if pool not in actor.resource_maximums:
            raise ValueError('A temporary capacity grant requires an existing pool')
        amount = ctx.formula(spec['bonus']) * (-1 if spec.get('lose') else 1)
        from .typed_executor import effect_expiry
        expiry = effect_expiry(ctx, spec, actor, condition=True)
        if not expiry:
            raise ValueError('A temporary capacity grant requires a recognized expiry')
    held = [c for c in actor.conditions.values() if c.condition_id == STATE and c.data['resource_id'] == pool]
    if any(c.source_definition_id == ctx.source for c in held):
        return
    from .resource_labels import resource_name
    base = int(held[0].data['base']) if held else actor.resource_maximums[pool]
    if anchor:
        expires_on, label = 'UNTIL_REMOVED', f'Maximum {resource_name(pool)} increases by {amount} while its source is active'
    else:
        expires_on = expiry
        label = f'Maximum {resource_name(pool)} {amount:+d}' + (' for the duration' if expiry != 'UNTIL_REMOVED' else '')
    data = {'resource_id': pool, 'amount': amount, 'base': base, 'label': label}
    if anchor:
        data['anchor'] = anchor
    engine._apply_condition(actor, STATE, ctx.source, actor.entity_id, expires_on=expires_on, data=data)


def synchronize(engine, event_type, kwargs):
    if event_type not in {'CONDITION_APPLIED', 'CONDITION_REMOVED'}:
        return
    from .penalty_instances import drop_condition
    removed = (kwargs.get('payload') or {}).get('gate3_condition_before') or {}
    for actor in engine.state.actors.values():
        pools = {}
        withdrawn = (removed.get('data') or {}) if (removed.get('condition_id') == STATE
                      and removed.get('target_id') == actor.entity_id) else {}
        if withdrawn:
            pools[withdrawn['resource_id']] = []
        for iid, c in list(actor.conditions.items()):
            if c.condition_id == STATE:
                pools.setdefault(c.data['resource_id'], []).append((iid, c))
        for pool, held in pools.items():
            base = int(held[0][1].data['base'] if held else withdrawn['base'])
            # An anchored ledger counts only while its anchor is held; a timed grant
            # has no anchor and stays active for as long as the condition exists.
            active = [(iid, c) for iid, c in held
                      if c.data.get('anchor') is None
                      or any(a.condition_id == c.data['anchor'] for a in actor.conditions.values())]
            maximum = base + sum(int(c.data['amount']) for iid, c in active)
            source = held[0][1].source_definition_id if held else removed['source_definition_id']
            engine._set_resource_maximum(actor, pool, maximum, source)
            for iid, c in held:
                if not any(iid == kept for kept, _ in active):
                    drop_condition(engine, actor, iid, c.source_definition_id)
