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


def seal_cap(rule: dict[str, Any] | None, numbers: dict[str, Any]) -> None:
    """A "cp_cap" of the user's "pb" becomes that number as the rule is laid on a creature."""
    cap = (rule or {}).get("cp_cap")
    if cap and cap["most"] == "pb":
        cap["most"] = int(numbers["pb"])


def capped(actor: Any, amount: int) -> bool:
    """A rule "cp_cap" {"most", "per": "activation" | "turn"} forbids paying ``amount`` Cultivation Points now."""
    from .typed_executor import condition_rules

    return amount > 0 and any(
        amount + (actor.turn_flags.get(PAID_THIS_TURN, 0) if cap.get("per") == "turn" else 0) > cap["most"]
        for cap in (rule.get("cp_cap") for rule in condition_rules(actor)) if cap)


def _concerns(engine: Any, rule: dict[str, Any], source_id: str) -> bool:
    """Whether a ``cost_plus`` or ``no_cp_regain`` rule speaks of this ability: "voiced" only of what is spoken aloud, "of" only of
    one system of its cultivation (combat/chosen_system.py)."""
    from .chosen_system import closes
    from .speech import needs_voice

    action = engine.action_catalog.get(source_id)
    ability = str(((action.parameters or {}).get("typed") or {}).get("source") or source_id) if action is not None else source_id
    return (not rule.get("voiced") or needs_voice(action)) and (not rule.get("of") or closes({rule["of"]}, ability))


def regain_barred(engine: Any, actor: Any, source_id: str) -> bool:
    from .effect_endings import known_source_cl
    from .typed_executor import condition_immune, condition_rule_instances

    return any((rule is True or _concerns(engine, rule, source_id)) and not condition_immune(engine, actor, "no_cp_regain", known_source_cl(engine, held))
               for held, row in condition_rule_instances(actor) if (rule := row.get("no_cp_regain")))


def paid(engine: Any, actor: Any, amount: int, source_id: str) -> None:
    """A technique's Cultivation Points were paid: a "next cost" increase is used up."""
    from .typed_executor import condition_rule_instances

    actor.turn_flags[PAID_THIS_TURN] = actor.turn_flags.get(PAID_THIS_TURN, 0) + amount
    for held, rule in condition_rule_instances(actor):
        plus = rule.get("cost_plus") or {}
        if plus.get("only") == "next" and _concerns(engine, plus, source_id):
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
    """The state that makes the owner's next technique of an Aspect ("any": of whatever Aspect), or next ability whose id begins with
    one of ``sources``, cost less, if this is such an ability: its instance id and its rule ``cost_cut`` {"aspect" | "sources", "pools",
    "amount", "minimum"} (``pools``: Cultivation Points when none are named). Paying ends it (``cut_used``). With "hp_each" the points
    are not saved but paid in Hit Points, never the last one, and the rule stands until all its points are used."""
    from .typed_executor import condition_rule_instances
    from .typed_reactions import _aspect

    held = [(condition.instance_id, row["cost_cut"]) for condition, row in condition_rule_instances(actor) if row.get("cost_cut")]
    if not held:
        return None
    action = engine.action_catalog.get(source_id)
    typed = (action.parameters.get("typed") or {}) if action is not None else {"aspect": _aspect(source_id)}
    record, aspect = str(typed.get("source") or source_id), typed.get("aspect")
    found = next(((iid, cut) for iid, cut in held
                  if (record.startswith(tuple(cut["sources"])) if "sources" in cut else aspect and cut["aspect"] in (aspect, "any"))), None)
    if found and found[1].get("hp_each"):
        return found[0], {**found[1], "amount": min(found[1]["amount"], (actor.current_hp - 1) // found[1]["hp_each"])}
    return found


def cut_pools(cut: dict[str, Any]) -> Any:
    from .typed_executor import CP_POOLS

    return cut.get("pools") or CP_POOLS


def cut_used(engine: Any, actor: Any, iid: str, points: int, source_id: str) -> None:
    from .gate2_engine import lose_hp
    from .roll_modifiers import remove_instance

    held = actor.conditions[iid]
    cut = held.data["rule"]["cost_cut"]
    if cut.get("hp_each"):
        lose_hp(engine, actor, points * cut["hp_each"], f"{source_id}.hp_cost", floor=1)
        if points < cut["amount"]:
            actor.conditions[iid] = held.model_copy(update={"data": {**held.data, "rule": {**held.data["rule"], "cost_cut": {**cut, "amount": cut["amount"] - points}}}})
            return
    remove_instance(engine, actor, iid, source_id)


def apply(engine: Any, actor: Any, rows, source_id: str) -> tuple[tuple[str, int], ...]:
    """``rows`` with every live temporary reduction taken off, in their original order. A creature under a rule
    "no_cost_reduction" (Hollowed, a Void domain) pays them in full. A rule "cost_plus" {"amount", "only"} raises what
    a technique costs in Cultivation Points, or lowers it (below 0); "only": "next" (it ends once paid) or "first_each_turn";
    "voiced" and "of" narrow it (_concerns)."""
    from .typed_executor import CP_POOLS, condition_rules

    full = any(rule.get("no_cost_reduction") for rule in condition_rules(actor))
    extra = sum(rule["cost_plus"]["amount"] for rule in condition_rules(actor) if rule.get("cost_plus") and _concerns(engine, rule["cost_plus"], source_id)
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
