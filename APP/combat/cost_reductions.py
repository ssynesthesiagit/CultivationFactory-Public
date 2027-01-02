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
from .typed_executor import CP_POOLS, condition_rules, condition_rule_instances
from .typed_reactions import _aspect
from .effect_eligibility import once_gate
from .event_filters import _names, fits
from .source_compilation import _traits

PREFIX = "cost_reduction:"
PAID_THIS_TURN = "paid_cp_this_turn"  # a turn flag: the Cultivation Points its techniques cost it this turn


def seal_cap(rule: dict[str, Any] | None, numbers: dict[str, Any]) -> None:
    """A "cp_cap" of the user's "pb", or a "cost_cut" with "amount_by_cl", becomes that number as the rule is laid on a creature."""
    from .typed_amounts import by_cl

    cap, cut = (rule or {}).get("cp_cap"), (rule or {}).get("cost_cut")
    if cut and "amount_by_cl" in cut:
        cut["amount"] = by_cl(cut.pop("amount_by_cl"), numbers, 0)
    if cap and cap["most"] == "pb":
        cap["most"] = int(numbers["pb"])


def capped(actor: Any, amount: int) -> bool:
    """A rule "cp_cap" {"most", "per": "activation" | "turn"} forbids paying ``amount`` Cultivation Points now."""
    return amount > 0 and any(
        amount + (actor.turn_flags.get(PAID_THIS_TURN, 0) if cap.get("per") == "turn" else 0) > cap["most"]
        for cap in (rule.get("cp_cap") for rule in condition_rules(actor)) if cap)


def _concerns(engine: Any, actor: Any, rule: dict[str, Any], source_id: str) -> bool:
    """Whether a ``cost_plus`` or ``no_cp_regain`` rule speaks of this ability: "voiced" only of what is spoken aloud, "of" only of
    one system of its cultivation (combat/chosen_system.py), "aspects" only of techniques of an Aspect, "aspect" of this one,
    "named" only of abilities with one of these words in their name or tags, "from" only of what starts from an area of this name of its user,
    "source" only of this one."""
    from .action_availability import named_with
    from .event_filters import _in_state
    from .action_geometry import record_for
    from .chosen_system import closes
    from .speech import needs_voice
    from .zones import owned

    action = engine.action_catalog.get(source_id)
    typed = ((action.parameters or {}).get("typed") or {}) if action is not None else {}
    ability = str(typed.get("source") or source_id)
    return rule.get("source", source_id) == source_id and (not rule.get("aspects") or bool(typed.get("aspect"))) and (not rule.get("aspect") or typed.get("aspect") == rule["aspect"]) and (not rule.get("voiced") or needs_voice(action)) and (not rule.get("of") or closes({rule["of"]}, ability)) \
        and (not rule.get("while") or _in_state(engine, actor, actor, rule["while"])) \
        and (not rule.get("named") or action is not None and named_with(action, rule["named"])) \
        and (not rule.get("from") or any(zone.zone_id == (record_for(engine, actor) or {}).get("id") for zone in owned(engine, actor, rule["from"])))


def regain_barred(engine: Any, actor: Any, source_id: str) -> bool:
    from .effect_endings import known_source_cl
    from .typed_executor import condition_immune, condition_rule_instances

    return any((rule is True or _concerns(engine, actor, rule, source_id)) and not condition_immune(engine, actor, "no_cp_regain", known_source_cl(engine, held))
               for held, row in condition_rule_instances(actor) if (rule := row.get("no_cp_regain")))


def regained(actor: Any, amount: int) -> int:
    """What is left of Cultivation Points about to be regained under the rule "cp_regain": {"half": true}, {"less": 1} or {"less": "pb"} (of whoever laid it on)."""
    for held, rule in condition_rule_instances(actor):
        if cut := rule.get("cp_regain"):
            amount = amount // 2 if cut.get("half") else max(0, amount - (held.data["numbers"]["pb"] if cut["less"] == "pb" else cut["less"]))
    return amount


def paid(engine: Any, actor: Any, amount: int, source_id: str) -> None:
    """A technique's Cultivation Points were paid: a "next cost" increase is used up."""
    actor.turn_flags[PAID_THIS_TURN] = actor.turn_flags.get(PAID_THIS_TURN, 0) + amount
    action = engine.action_catalog.get(source_id)
    aspect = ((action.parameters or {}).get("typed") or {}).get("aspect") if action is not None else None
    actor.turn_flags[f"{PAID_THIS_TURN}:{aspect}"] = True
    for held, rule in condition_rule_instances(actor):
        plus = rule.get("cost_plus") or {}
        if plus.get("only") == "next" and _concerns(engine, actor, plus, source_id):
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


def next_cut(engine: Any, actor: Any, source_id: str, target_id=None) -> tuple[str, dict[str, Any]] | None:
    """The state that makes the owner's next technique of an Aspect ("any": of whatever Aspect), or next ability whose id begins with
    one of ``sources``, cost less, if this is such an ability: its instance id and its rule ``cost_cut`` {"aspect", "sources" (either), "pools",
    "amount", "minimum"} (``pools``: Cultivation Points when none are named; "but_not": not for this Aspect; "moves": only for a movement technique, "forged": only for a Forged Technique, "named": only for abilities and choices with one of these words in their name). Paying ends it (``cut_used``). With "hp_each" the points
    are not saved but paid in Hit Points, never the last one, and the rule stands until all its points are used ("once": for one technique)."""
    from .action_availability import named_with

    if (refined := actor.turn_flags.get("once_per_round:refinement")) and refined[0] == "First cost" and source_id in refined[1]:
        return "once_per_round:refinement", {"amount": 1, "minimum": 1}
    held = [(condition.instance_id, row["cost_cut"]) for condition, row in condition_rule_instances(actor) if row.get("cost_cut")]
    if not held:
        return None
    action = engine.action_catalog.get(source_id)
    typed = (action.parameters.get("typed") or {}) if action is not None else {"aspect": _aspect(source_id)}
    record, aspect = str(typed.get("source") or source_id), typed.get("aspect")
    # Before a target is selected, quote the best available price. Check again for each recipient and on payment.
    intent = engine._active_intent
    if target_id is None and intent and intent.actor_id == actor.entity_id and intent.target_ids:
        target_id = intent.target_ids[0]
    found = next(((iid, cut) for iid, cut in held if not target_id or cut.get("same_target", target_id) == target_id
                  if not cut.get("forged") or typed.get("forged_from")
                  if not cut.get("moves") or fits(engine, actor, {"moves": True}, {"actor": actor, "source_id": source_id})
                  if not cut.get("up_to") or action is not None and sum(amount for _rid, amount in action.costs) <= cut["up_to"]
                  if not cut.get("named") or action is not None and named_with(action, cut["named"])
                  if record.startswith(tuple(cut.get("sources") or ())) or aspect and cut.get("aspect") in (aspect, "any") and cut.get("but_not") != aspect), None)
    if found and found[1].get("hp_each"):
        return found[0], {**found[1], "amount": min(found[1]["amount"], (actor.current_hp - 1) // found[1]["hp_each"])}
    return found


def cheaper(engine: Any, actor: Any, source_id: str) -> tuple[str, dict[str, Any]] | None:
    """What the owner's Path takes off one of its techniques each turn (trait ``technique_cheaper``: {"of" (an Aspect, abilities, improvements or tags),
    "amount", "minimum"}), while this turn's use is left ("once": "fight": the fight's; "always": every use). Only a technique it makes cheaper spends the use.
    "of": ["any"] covers every technique, "pools" limits the payment, "nonstacking": true skips an already reduced cost."""
    traits = list(_traits(engine, actor, "technique_cheaper"))
    if not traits:
        return None
    action = engine.action_catalog.get(source_id)
    typed = ((action.parameters or {}).get("typed") or {}) if action is not None else {"source": source_id, "aspect": _aspect(source_id)}
    own = {*_names(typed), *str((typed.get("modifier") or {}).get("id")).split("+"), typed.get("aspect"),
           *([f"forged:{typed['forged_slot']}", f"forged:{typed.get('source')}"] if typed.get("forged_slot") else ())}
    return next(((key, row) for row in traits
                 if (own & set(row["of"]) or (typed.get("modifier") or {}).get("name") in row["of"] or row["of"] == ["any"] and typed and not typed.get("weapon"))
                 and typed.get("one_a_turn") != row["feature_id"]  # that button spends the turn's use on something else
                 and not once_gate(engine, actor, key := f"{'cheaper_round_fight' if row.get('once') == 'fight' else 'typed_once_turn'}:{row['feature_id']}", "turn")), None)


def quote(engine: Any, actor: Any, source_id: str, rows, *, target_id=None) -> tuple[tuple[tuple[str, int], ...], list[tuple[str, int]]]:
    """``rows`` as they are paid, and what is used up by paying them: [(state or trait, points saved)]."""
    if not any(amount for _rid, amount in rows):
        return tuple(rows), []
    action = engine.action_catalog.get(source_id)
    if action and (form := action.parameters.get("summon_form")) and form["operation"] == "change":
        from .summon_forms import free_change
        if free_change(engine, actor, form):
            return (), []
    if credit := actor.turn_flags.get("once_per_round:free_form"):
        action = engine.action_catalog.get(source_id)
        if action and action.parameters.get("typed", {}).get("source") == credit:
            return (), []
    listed = tuple(rows)
    if actor.conditions and not actor.turn_flags.get("once_per_turn:heavy_air") and engine.state.current_actor_id == actor.entity_id:
        if any((c.data.get("rule") or {}).get("double_first") for c in actor.conditions.values()):
            listed = tuple((rid, n * 2 if rid in CP_POOLS or rid == "resource:named.honey" else n) for rid, n in listed)
    rows, used = apply(engine, actor, listed, source_id), []
    for found in (next_cut(engine, actor, source_id, target_id), cheaper(engine, actor, source_id)):
        if found and not (found[1].get("nonstacking") and any(now < full for (_, now), (_, full) in zip(rows, listed))):
            pools = found[1].get("pools") or CP_POOLS
            paid_for = tuple((rid, max(min(amount, found[1]["minimum"]), amount - found[1]["amount"]) if rid in pools else amount) for rid, amount in rows)
            if found[1].get("once") != "always" and any(amount for rid, amount in rows if rid in pools):
                used.append((found[0], sum(amount for _rid, amount in rows) - sum(amount for _rid, amount in paid_for)))
            rows = paid_for
    from .typed_reactions import _rows
    if any(r.get("free_techniques") for r in condition_rules(actor)):
        return tuple((rid, n) for rid, n in rows if rid not in CP_POOLS), []
    if any(rid in CP_POOLS and n for rid, n in rows) and _rows(engine, actor.entity_id, "shared_cp"):
        # Use the listed pool first, then take only the shortfall from the others.
        due = sum(n for rid, n in rows if rid in CP_POOLS)
        paid = [(rid, n) for rid, n in rows if rid not in CP_POOLS]
        order = dict.fromkeys([rid for rid, _ in rows if rid in CP_POOLS] + list(CP_POOLS))
        for rid in order:
            if take := min(due, actor.resources.get(rid, 0)):
                paid.append((rid, take))
                due -= take
        if not due:
            rows = tuple(paid)
    return rows, used


def cut_used(engine: Any, actor: Any, iid: str, points: int, source_id: str) -> None:
    from .gate2_engine import lose_hp
    from .roll_modifiers import remove_instance
    from .typed_reactions import on_amount

    if iid == "once_per_round:refinement":
        actor.turn_flags.pop(iid)
        return
    if iid not in actor.conditions:  # a trait's use of this turn
        if points:
            actor.turn_flags[iid] = True
        return
    held = actor.conditions[iid]
    cut = held.data["rule"]["cost_cut"]
    if cut.get("ends_area"):  # the area that gives it is used up
        from .zones import remove
        remove(engine, engine.state.zones[held.data["zone_id"]], "SPENT")
        return
    if cut.get("hp_each"):
        lost = lose_hp(engine, actor, points * cut["hp_each"], f"{source_id}.hp_cost", floor=1)
        on_amount(engine, {"kind": "hp_paid", "actor": actor, "subject": actor, "amount": lost, "source_id": held.source_definition_id})
        if points < cut["amount"] and not cut.get("once"):
            actor.conditions[iid] = held.model_copy(update={"data": {**held.data, "rule": {**held.data["rule"], "cost_cut": {**cut, "amount": cut["amount"] - points}}}})
            return
    remove_instance(engine, actor, iid, source_id)


def apply(engine: Any, actor: Any, rows, source_id: str) -> tuple[tuple[str, int], ...]:
    """``rows`` with every live temporary reduction taken off, in their original order. A creature under a rule
    "no_cost_reduction" (Hollowed, a Void domain) pays them in full. A rule "cost_plus" {"amount", "only"} raises what
    a technique costs in Cultivation Points, or lowers it (below 0; "half": to half, rounded up); "only": "next" (it ends once paid) or "first_each_turn" (with "aspect": the first of that Aspect);
    "least": what a lower cost never goes below; "up_to": only a technique that costs this much or less; "pools": only what is paid from these; "voiced", "of", "aspects" and "from" narrow it (_concerns)."""
    full = any(rule.get("no_cost_reduction") for rule in condition_rules(actor))
    told = [row for rule in condition_rules(actor) if (row := rule.get("cost_plus"))]
    first = next((at for at, (pool, amount) in enumerate(rows) if amount and any(pool in row.get("pools", CP_POOLS) for row in told)), None)
    pool, listed = rows[first] if first is not None else ("", 0)
    more = lambda row: -(listed // 2) if row.get("half") else row["amount"]
    plus = [row for row in told if _concerns(engine, actor, row, source_id) and listed <= row.get("up_to", listed) and pool in row.get("pools", CP_POOLS)
            and not (full and more(row) < 0) and not (row.get("only") == "first_each_turn"
                                                                    and actor.turn_flags.get(f"{PAID_THIS_TURN}:{row['aspect']}" if row.get("aspect") else PAID_THIS_TURN))]
    if plus:
        least = min(listed, max(row.get("least", 0) for row in plus))
        rows = [(pool, max(least, amount + sum(map(more, plus))) if at == first else amount) for at, (pool, amount) in enumerate(rows)]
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
