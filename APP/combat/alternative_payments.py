"""Owned shortfall quotes/payments shared by native actions and plug-in costs.

This is substitution, not a resource grant/refund or damage packet. Ability
consumers own their rate, eligibility, usage limits and automatic-use policy.
"""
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


def options(engine, actor, source_id, costs):
    """Owned payment quotes. No engine shortfall or substitution provider remains
    (STRIPALL), so there is never an alternative; kept for the affordability and
    payment callers (gate2_engine, action_availability)."""
    return ()


def pay(engine, actor, source_id, costs, intent):
    """Without a quoted alternative there is nothing to pay; refuse as before."""
    raise error('GATE2_PAYMENT_UNAVAILABLE', f'{actor.display_name} cannot pay for this technique.',
                phase='RESOLUTION', subsystem='RESOURCE', recovery=RecoveryDisposition.RETRY,
                recommended_action='Choose another technique or an affordable payment.')
