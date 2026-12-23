"""Temporary cost reductions a creature carries -- one ordinary temporary benefit.

Printed examples: Erode Technique's trigger names "a cost reduction from an ordinary
temporary effect", Nullification Seal lists "one cost reduction" among the temporary
benefits it can suppress, and Hollowed stops a creature "reducing a technique's cost
below its listed cost". The engine represents one such benefit as a modifier on the
creature it helps whose target field is ``cost_reduction:<resource>`` and whose
integer value is the number of points it takes off that resource's listed cost.

Anything that grants one writes that modifier -- the typed ``cost_reduction`` effect
block in combat/typed_executor.py is the general producer. combat/technique_costs.py
reads every live row in the ordinary cost quote (``Engine.effective_costs``, used by
availability, payment and the plug-in quotes), so suppressing, expiring or removing
the benefit puts the cost back to its listed value. A row is an ordinary modifier: it
persists, expires and is suppressed by combat/gate2_engine.py like any
other temporary benefit.

Shared by combat/technique_costs.py (the cost quote) and
combat/gate2_engine.py (the plain-language name of the benefit).
"""
from __future__ import annotations

from typing import Any

PREFIX = "cost_reduction:"
PAID_THIS_TURN = "paid_cp_this_turn"  # a turn flag: the Cultivation Points its techniques cost it this turn


def capped(actor: Any, amount: int) -> bool:
    """A rule "cp_cap" {"most", "per": "activation" | "turn"} forbids paying ``amount`` Cultivation Points now."""
    from .typed_executor import condition_rules

    return amount > 0 and any(
        amount + (actor.turn_flags.get(PAID_THIS_TURN, 0) if cap.get("per") == "turn" else 0) > cap["most"]
        for cap in (rule.get("cp_cap") for rule in condition_rules(actor)) if cap)


def paid(engine: Any, actor: Any, amount: int) -> None:
    """A technique's Cultivation Points were paid: a "next cost" increase is used up."""
    from .typed_executor import condition_rule_instances

    actor.turn_flags[PAID_THIS_TURN] = actor.turn_flags.get(PAID_THIS_TURN, 0) + amount
    for held, rule in condition_rule_instances(actor):
        if (rule.get("cost_plus") or {}).get("only") == "next":
            engine._remove_condition_instance(actor, held.instance_id, held.source_definition_id)


def field(resource_id: str) -> str:
    """The modifier target field one temporary reduction of ``resource_id`` is filed under."""
    return PREFIX + str(resource_id)


def resource(field_name: Any) -> str:
    """The resource a ``cost_reduction:<resource>`` field reduces; "" for any other field."""
    name = str(field_name or "")
    return name[len(PREFIX):] if name.startswith(PREFIX) else ""


def reductions(actor: Any, totals: dict[str, int]) -> dict[str, int]:
    """{resource: points off} from the live temporary reductions ``actor`` owns.

    Only listed resources are answered, only nonnegative integers count, and a
    reduction never takes more than the resource's quoted amount.
    """
    cuts: dict[str, int] = {}
    for modifier in actor.modifiers.values():
        resource_id = resource(modifier.target_field)
        if not resource_id or resource_id not in totals:
            continue
        value = modifier.value
        if type(value) is not int or value <= 0:
            continue
        cuts[resource_id] = cuts.get(resource_id, 0) + value
    return {resource_id: min(totals[resource_id], cut) for resource_id, cut in cuts.items() if cut}


def next_cut(engine: Any, actor: Any, source_id: str) -> tuple[str, dict[str, Any]] | None:
    """The state that makes the owner's next technique of an Aspect cost less CP, if this is such a technique: its instance id and
    its rule ``cost_cut`` {"aspect", "amount", "minimum"}. Paying ends it (gate2_engine._spend_costs)."""
    from .typed_executor import condition_rule_instances
    from .typed_reactions import _aspect

    held = [(condition.instance_id, row["cost_cut"]) for condition, row in condition_rule_instances(actor) if row.get("cost_cut")]
    if not held:
        return None
    action = engine.action_catalog.get(source_id)
    aspect = (action.parameters.get("typed") or {}).get("aspect") if action is not None else _aspect(source_id)
    return next(((iid, cut) for iid, cut in held if cut["aspect"] == aspect), None)


def apply(actor: Any, rows) -> tuple[tuple[str, int], ...]:
    """``rows`` with every live temporary reduction taken off, in their original order. A creature under a rule
    "no_cost_reduction" (Hollowed, a Void domain) pays them in full. A rule "cost_plus" {"amount", "only"} raises what
    a technique costs in Cultivation Points, or lowers it (below 0); "only": "next" (it ends once paid) or "first_each_turn"."""
    from .typed_executor import CP_POOLS, condition_rules

    full = any(rule.get("no_cost_reduction") for rule in condition_rules(actor))
    extra = sum(rule["cost_plus"]["amount"] for rule in condition_rules(actor) if rule.get("cost_plus")
                and not (full and rule["cost_plus"]["amount"] < 0) and not (rule["cost_plus"].get("only") == "first_each_turn" and actor.turn_flags.get(PAID_THIS_TURN)))
    first = next((at for at, (pool, amount) in enumerate(rows) if amount and pool in CP_POOLS), None)
    if extra and first is not None:
        rows = [(pool, max(0, amount + extra) if at == first else amount) for at, (pool, amount) in enumerate(rows)]
    if full:
        return tuple(rows)
    totals: dict[str, int] = {}
    for resource_id, amount in rows:
        totals[resource_id] = totals.get(resource_id, 0) + amount
    cuts = reductions(actor, totals)
    if not cuts:
        return tuple(rows)
    result = []
    for resource_id, amount in rows:
        cut = min(amount, cuts.get(resource_id, 0))
        cuts[resource_id] = cuts.get(resource_id, 0) - cut
        result.append((resource_id, amount - cut))
    return tuple(result)
