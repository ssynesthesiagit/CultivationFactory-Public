"""Owned shortfall quotes/payments shared by native actions and plug-in costs.

This is substitution, not a resource grant/refund or damage packet. Ability
consumers own their rate, eligibility, usage limits and automatic-use policy.

Option admission payments also live here (formerly the ext option_payments module):
a top-level spend_resource with a resolved resource, positive integer flat
amount and no formula is a price, not a contingent effect. It moves into
ActionDefinition.costs at compile time so normal manual/AI admission refuses
an unaffordable choice before its benefits; legacy saved definitions keep
their effect payments but cannot buy benefits free.
"""
import re
from dataclasses import dataclass

from .diagnostics import error, RecoveryDisposition


@dataclass(frozen=True)
class PaymentAlternative:
    source_id: str
    label: str
    covered: tuple[tuple[str, int], ...]
    costs: tuple[tuple[str, int], ...] = ()
    hp_cost: int = 0
    minimum_hp: int = 1


def totals(rows):
    result = {}
    for row in rows:
        if not isinstance(row, tuple) or len(row) != 2:
            raise ValueError('payment costs require immutable resource/amount pairs')
        resource, amount = row
        if not isinstance(resource, str) or type(amount) is not int or amount < 0:
            raise ValueError('payment costs require resource names and nonnegative integers')
        result[resource] = result.get(resource, 0) + amount
    return result


def shortfall(actor, costs):
    return {r: n - actor.resources.get(r, 0) for r, n in totals(costs).items() if n > actor.resources.get(r, 0)}


def owned(engine, actor, source):
    """Public compiled ownership query shared by payment and fight-setup tasks."""
    if source in (*actor.passive_ids, *actor.augment_ids, *actor.action_ids, *actor.reaction_ids):
        return True
    for field in ('typed_passive_rows', 'typed_reaction_rows'):
        if any(row.get('feature_id') == source for row in getattr(engine, field, {}).get(actor.entity_id, [])):
            return True
    return any((action := engine.action_catalog.get(aid)) is not None
               and action.parameters.get('typed', {}).get('source') == source for aid in actor.action_ids)






def options(engine, intent, checkpoint, reactor_id, choice_id, context):
    if not choice_id.startswith(("reaction:typed.", "choice:spend.")) or "spend_options" not in context:
        return None
    return {"option_ids": context["spend_options"], "minimum_selections": 1,
            "maximum_selections": 1, "allow_decline": True, "automatic_use": True,
            "preferred_option_ids": [context["automatic_spend"]]}


def description(engine, context, printed_rules):
    trigger = context.get("choice_trigger") or {}
    if "spend_options" not in trigger:
        return None
    return {"cost": trigger["cost"], **({"trigger": trigger["prompt"]} if trigger.get("payment_note") else {}),
            **({"table_note": trigger["payment_note"]} if trigger.get("payment_note") else {})}


def choose_spend(engine, row, reactor, checkpoint, maximum, automatic, trigger):
    from .typed_reactions import _asking, ask_key
    from .decision_text import agrees, resource_name

    if not _asking(engine, reactor, row):
        return automatic
    intent = getattr(engine, "_active_intent", None)
    if intent is None:
        return 0
    pool = trigger.get("pool_name") or resource_name(row["resource_id"])
    action = engine.action_catalog.get(trigger.get("source_id"))
    # A caller that knows what actually struck names it here; otherwise the catalog entry for the
    # feature, and only then the printed fallback.
    action_name = trigger.get("action_name") or (action.display_name if action else "the triggering damage")
    damage_source = (f"their own effect: {action_name}" if trigger.get("actor_id") == reactor.entity_id
                     else action_name)
    choices = [str(n) for n in range(1, maximum + 1)]
    context = {"spend_options": choices, "automatic_spend": str(max(1, automatic)),
               "payment_note": trigger.get("payment_note", ""),
               "labels": trigger.get("labels") or {n: f"Spend {n} {pool}" for n in choices},
               "cost": trigger.get("cost") or f"Reaction and your chosen amount (1–{maximum} {pool})",
               "feature_id": row["feature_id"], "name": row["name"],
               "actor_id": trigger.get("actor_id"), "target_id": trigger.get("target_id") or reactor.entity_id,
               "affected_id": trigger.get("target_id") or reactor.entity_id, "action_name": action_name,
               "source_definition_id": trigger.get("source_id"),
               "prompt": trigger.get("prompt") or (
                         f"{reactor.display_name} {agrees(reactor.display_name, 'is', 'are')} about to take {trigger['damage_amount']} damage from {damage_source}. "
                         f"{row['name']}: choose how much {pool} to spend, or pass.")}
    decision = engine._reaction_decision(intent, ask_key(checkpoint, engine), reactor.entity_id,
                                        trigger.get("choice_id") or "reaction:typed." + row["feature_id"], context=context)
    return int(decision.option_ids[0]) if decision is not None and decision.selection == "USE" else 0


def unresolved_fixed_alternative(action):
    """Fail closed when a fixed printed CP-or-Stamina price compiled to no cost.

    Reviewed alternatives supply normal priced actions. Older saved definitions
    with neither alternative encoded remain loadable but cannot apply benefits
    free; they need recompilation to expose a way to pay. No ability IDs here.
    """
    if action is None:
        return False  # movement/end-turn candidates have no typed action
    from .source_expressions import mechanic_of
    from .rule_help import printed_rule_text
    if any(pool in {'resource:core.qi', 'resource:core.stamina', 'resource:core.resonance'}
           and amount > 0 for pool, amount in action.costs):
        return False
    source = mechanic_of(action)
    return bool(source and re.search(r'^Cost:\s*[1-9]\d* CP or Stamina\.?\s*$',
                                     printed_rule_text(source), re.MULTILINE | re.IGNORECASE))


def fixed_payment(row):
    """Return the fixed self-price, or None for contingent/variable effects."""
    amount = row.get('flat')
    if (row.get('type') == 'spend_resource' and row.get('applies_to') == 'self'
            and row.get('resource_id') and type(amount) is int and amount > 0
            and row.get('formula') in (None, '', 'none')
            and not any(row.get(key) not in (None, '', 'none', False) for key in ('dice', 'condition', 'precondition'))):
        return row['resource_id'], amount
    return None


def pending_prices(action):
    typed = (getattr(action, 'parameters', None) or {}).get('typed') or {}
    return [price for row in typed.get('effects') or [] if (price := fixed_payment(row))] if typed.get('option_of') else []


def option_payment(action, info):
    typed = (action.parameters or {}).get('typed') or {}
    if not typed.get('option_of'):
        return None
    costs = list(action.costs)
    effects = []
    changed = False
    for row in typed.get('effects') or []:
        if price := fixed_payment(row):
            costs.append(price)
            changed = True
        else:
            effects.append(row)
    if not changed:
        return None
    return action.model_copy(update={'costs': tuple(costs), 'parameters': {**action.parameters, 'typed': {**typed, 'effects': effects}}})


def affordable(actor, prices):
    totals = {}
    for pool, amount in prices:
        totals[pool] = totals.get(pool, 0) + amount
    return all(actor.resources.get(pool, 0) >= amount for pool, amount in totals.items())


def target_mark_prices(action):
    """Unconditional target-mark prices must come from the explicit selected bearer.

    Shared by any typed action whose printed cost names the target's mark.
    Other top-level spends may create/consume a mark as a rider or spend a
    separate bearer to support an ally; those are not target admission prices.
    Nested spends remain contingent and keep their existing resolution contract.
    """
    from .source_expressions import mechanic_of
    from .rule_help import printed_rule_text
    cost = re.search(r'^Cost:([^\n]+)', printed_rule_text(mechanic_of(action)), re.MULTILINE)
    if not cost or not re.search(r"\btarget(?:['’]s|\b)", cost.group(1), re.I):
        return []
    typed = (getattr(action, 'parameters', None) or {}).get('typed') or {}
    return [row['mark'] for row in typed.get('effects') or []
            if row.get('type') == 'spend_mark' and row.get('applies_to') == 'target' and row.get('mark')
            and str(row['mark']).lower() in cost.group(1).lower()]


def marks_payable(engine, actor, targets, names):
    from .typed_executor import bears_mark
    return bool(targets) and all(t in engine.state.actors and all(
        bears_mark(engine.state.actors[t], actor.entity_id, name) for name in names) for t in targets)


def legacy_option_admission(engine, actor, candidate, action):
    """Old saved definitions retain effect payments, but cannot buy benefits free."""
    if unresolved_fixed_alternative(action):
        return False
    prices = pending_prices(action)
    if prices and not affordable(actor, [*action.costs, *prices]):
        return False
    names = target_mark_prices(action)
    if names and not marks_payable(engine, actor, candidate.target_ids, names):
        return False
    return None


def legacy_option_start(engine, actor, action):
    """Recheck after admission/base payment; never apply an unaffordable benefit."""
    from .history_feed import note

    if unresolved_fixed_alternative(action):
        note(engine, action.source_definition_id, actor,
             f'{action.display_name}: this saved technique has no recorded way to pay its cost. Prepare a new fight before using it.')
        return True
    prices = pending_prices(action)
    if prices and not affordable(actor, prices):
        note(engine, action.source_definition_id, actor,
             f'{action.display_name}: insufficient resources; the effect is refused.')
        return True
    names = target_mark_prices(action)
    intent = getattr(engine, '_active_intent', None)
    if names and not marks_payable(engine, actor, getattr(intent, 'target_ids', ()), names):
        note(engine, action.source_definition_id, actor,
             f'{action.display_name}: the selected target does not bear a mark placed by you that you can spend; the effect is refused.')
        return True
    return None
