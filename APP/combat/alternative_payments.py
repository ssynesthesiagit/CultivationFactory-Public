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


# ---- folded from combat/ext/option_payments.py (ENGINEIN4B): Admission costs for unconditional, fixed self-payment in typed options. ----

from .history_feed import note


def unresolved_fixed_alternative(action):
    """Fail closed when a fixed printed CP-or-Stamina price compiled to no cost.

    Reviewed alternatives supply normal priced actions. Older saved definitions
    with neither alternative encoded remain loadable but cannot apply benefits
    free; they need recompilation to expose a way to pay. No ability IDs here.
    """
    if action is None:
        return False  # movement/end-turn candidates have no typed action
    from .ext.ability_source import mechanic_of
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
    from .ext.ability_source import mechanic_of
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


# ---- folded from combat/ext/paid_option.py (ENGINEIN4B): A talent that rides a reaction and costs something of its own (riders lane 2, 2026-09-29: Yang's Force Completion "Cost: 2 CP", ----
from typing import Any


CHOICE = "choice:paid_option."


def paid_options(engine: Any, intent: Any, checkpoint: str, reactor_id: str, choice_id: str, context: dict[str, Any]) -> dict[str, Any] | None:
    if not choice_id.startswith(CHOICE) or "payment_options" not in context:
        return None
    return {"option_ids": context["payment_options"], "minimum_selections": 1, "maximum_selections": 1,
            "allow_decline": True, "automatic_use": True}


def run(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import run_effects

    actor = ctx.actor
    affordable = {str(index): paid for index, paid in enumerate(row.get("ways") or [[]])
                  if all(actor.resources.get(part["resource_id"], 0) >= int(part["amount"]) for part in paid)}
    if not affordable:
        return
    talent = str(row.get("talent") or ctx.source)
    limit = row.get("limit")
    flag = f"paid_option_round:{talent}" if limit == "once_per_round" else f"paid_option_turn:{talent}"
    current = ctx.engine.state.actors.get(ctx.engine.state.current_actor_id)
    stamp = ctx.engine.state.round_number if limit == "once_per_round" else (
        f"{ctx.engine.state.round_number}:{current.entity_id}:{current.turns_started}" if current else str(actor.turns_started))
    if limit in ("once_per_turn", "once_per_round") and actor.turn_flags.get(flag) == stamp:
        return
    selected = next(iter(affordable))
    accepted = next((i for i in range(len(ctx.engine.events) - 1, -1, -1)
                     if ctx.engine.events[i].event_type == "INTENT_ACCEPTED"), 0)
    attack = next((e for e in reversed(ctx.engine.events[accepted:]) if e.event_type == "ATTACK_ROLLED"
                   and e.actor_id == actor.entity_id), None)
    action = ctx.engine.action_catalog.get(attack.source_definition_id if attack else ctx.engine.events[accepted].source_definition_id) if ctx.engine.events else None
    triggering = action.display_name if action else next((r.get("name") for r in
        (getattr(ctx.engine, "typed_reaction_rows", {}) or {}).get(actor.entity_id, [])
        if attack and r.get("feature_id") == attack.source_definition_id), ctx.action.display_name)
    intent = ctx.intent or getattr(ctx.engine, "_active_intent", None)
    if intent is not None and hasattr(ctx.engine, "_gate4_reaction_cache"):
        # The checkpoint identifies *what is being paid for*, not how many events the fight has
        # recorded so far. Keying it on ``state.event_sequence`` made the same question carry a
        # different id on the replay that commits than on the pass where the player answered it,
        # so a recorded answer silently stopped matching and the payment fell back to its automatic
        # default -- a decline was charged for. Talent + payer + the creature it affects + the action
        # that triggered it is stable across those replays. The occurrence number then tells two
        # activations of the same talent off the same action apart, because an action definition is
        # not one triggering event: without it a USE answered for the first creature authorized
        # payment for the second, and a DECLINE answered for the first suppressed the second.
        # next_occurrence counts per resolution, which both passes of one action enter at 0.
        from .typed_executor import next_occurrence

        target_id = ctx.target.entity_id if ctx.target else actor.entity_id
        trigger = str(attack.source_definition_id if attack else ctx.source)
        occurrence = next_occurrence(
            ctx.engine, f"paid_option:{talent}:{actor.entity_id}:{target_id}:{trigger}")
        checkpoint = f"PAID_OPTION:{talent}:{actor.entity_id}:{target_id}:{trigger}:{occurrence}"
        decision = ctx.engine._reaction_decision(intent, checkpoint, actor.entity_id,
                                                CHOICE + talent, context={"payment_options": list(affordable), "actor_id": intent.actor_id,
                                                                         "target_id": target_id,
                                                                         "name": row.get("name") or talent, "feature_id": talent,
                                                                         "labels": {key: ", ".join(f"{part['amount']} {part['resource_id'].rsplit('.', 1)[-1].replace('_', ' ')}" for part in parts) or "No cost"
                                                                                     for key, parts in affordable.items()},
                                                                         "prompt": f"{row.get('name') or talent} after {triggering} affects "
                                                                                    f"{ctx.target.display_name if ctx.target else actor.display_name}: choose payment or decline",
                                                                         "payments": affordable})
        if decision is not None:
            if decision.selection == "DECLINE":
                return
            selected = decision.option_ids[0]
    way = affordable[selected]
    for part in way:
        ctx.engine._spend_resource(actor, part["resource_id"], int(part["amount"]), str(row.get("talent") or ctx.source))
    if limit in ("once_per_turn", "once_per_round"):
        actor.turn_flags[flag] = stamp
    run_effects(ctx, row.get("effects") or [])


# ---- folded from combat/ext/choice_costs.py (ENGINEIN4B): One price, one wording, one payment: the shared cost quote for choice prompts. ----
# Trigger keys the choice transport already carries to the table.
COST = "cost"
POOL = "paying_pool"


def quote(costs: Any) -> str:
    """A price in the table's own cost wording ("1 Stamina"), or "" when nothing is charged.

    Delegates to the single formatter every other cost on the table uses, so a
    choice prompt cannot invent a phrasing the rest of the sheet does not use.
    """
    from .decision_text import costs_text

    return costs_text(costs or ())


@dataclass(frozen=True)
class Payment:
    """One price a choice charges its own chooser: which pool, and how much of it."""

    pool: str
    amount: int

    def quote(self) -> str:
        """The price as the table reads it, from the same formatter as every other cost."""
        return quote(((self.pool, self.amount),))

    def context(self) -> dict[str, str]:
        """The display keys ``prompt_context`` already accepts; payment stays the caller's."""
        return {COST: self.quote(), POOL: self.pool}

    def available(self, engine: Any, actor: Any) -> bool:
        """Shared affordability query, including same-event generation holds.

        Foundation combat and damage-support conversions use this before
        consent, so a count alone cannot authorize an illegal same-event spend.
        """
        from .typed_reactions import _holds
        return _holds(engine, actor, self.pool, self.amount)

    def pay(self, engine: Any, actor: Any, source_id: str) -> None:
        """Spend exactly what was quoted -- the caller's promise, kept by this object."""
        engine._spend_resource(actor, self.pool, self.amount, source_id)


def payable(actor: Any, pool: str, amount: int) -> Payment | None:
    """A Payment only when the chooser really holds it, so a quote is never a promise the table breaks.

    ``None`` means "do not offer this", which is how a plug-in keeps a rider off
    the table for a chooser who cannot pay: no option, no quote, no charge.
    """
    return Payment(pool, amount) if int(amount) > 0 and int(actor.resources.get(pool, 0)) >= int(amount) else None


def separating(action_cost: str, own_cost: str) -> str:
    """A choice's own price and the price of the action it rides, kept apart.

    A paid action is charged whether or not the choice is taken, so a player who
    answers "Not now" has still paid it. Naming one number for both makes the
    choice look dearer or cheaper than it is, so when a choice pays something of
    its own the two are stated separately: what answering spends, then what the
    enclosing action already costs.

    Two payments are two payments even when the numbers match: accepting spends
    both and declining still spends one, so an equal pair is described exactly
    like any other. Collapsing them to a single figure would promise a total
    that no outcome actually charges.

    With only one of the two known, that one is the whole answer -- a free action
    stays free, and an unpaid choice shows only its own price.
    """
    if not own_cost:
        return action_cost
    if not action_cost:
        return own_cost
    return f"{own_cost} to answer this choice; the action you are already paying for costs {action_cost} separately"


def covering(costs: Any) -> str:
    """What a payment menu has to cover, phrased so it cannot be read as the price paid.

    The options of that menu each name their own price in their label, and the
    price actually paid is the option chosen -- HP, or a different pool. So the
    header names the amount being covered and points at the options.
    """
    text = quote(costs)
    return f"{text} to cover; each option below states what paying it costs you" if text else ""
