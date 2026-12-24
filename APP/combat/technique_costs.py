"""Pure cost floors shared by native actions and plug-in activations.

Callers retain listed costs separately from their discounted/surcharged proposal.
The query never spends resources, consumes a discount, or changes the catalog.

A creature's live temporary cost reductions (combat/cost_reductions.py) are taken off
the quote first in every path, including a proposal a caller has already discounted
itself, so one printed benefit -- "a cost reduction from an ordinary temporary
effect" -- has exactly one consumer and suppressing it raises the cost back to its
listed value. A caller that supplies its own discounted proposal owns that arithmetic
and its use limits, and the ordinary reduction composes with it.
"""


def effective(engine, actor, source_id, listed_costs, reduced_costs=None):
    from .cost_reductions import apply, cut_pools, next_cut

    listed = tuple(listed_costs)
    proposed = listed if reduced_costs is None else tuple(reduced_costs)
    for resource, amount in (*listed, *proposed):
        if not isinstance(resource, str) or type(amount) is not int or amount < 0:
            raise ValueError('technique costs must have resource IDs and nonnegative integer amounts')
    # A temporary cost reduction is an ordinary modifier on the payer; it is read
    # here so every native and plug-in quote (availability and payment alike) agrees,
    # including a proposal the caller has already discounted itself.
    # No engine discount, surcharge or floor provider remains (STRIPALL).
    quoted = apply(engine, actor, proposed, source_id)
    cut = next_cut(engine, actor, source_id)
    if cut is None:
        return quoted
    pools = cut_pools(cut[1])
    return tuple((rid, max(min(amount, cut[1]["minimum"]), amount - cut[1]["amount"]) if rid in pools else amount) for rid, amount in quoted)


def permitted_refund(engine, actor, source_id, listed_costs, resource, refund, *, refund_source=None):
    """Keep older post-use discount consumers subject to the same cost floor.

    Qi path and Second Furnace still deliver their other benefits on resolution;
    this bounds their refund without treating it as an unrelated resource gain.
    """
    listed = tuple(listed_costs)
    paid = sum(amount for rid, amount in listed if rid == resource)
    already = 0
    for event in reversed(engine.events):
        if (event.event_type == 'ALTERNATIVE_PAYMENT_COMMITTED' and event.actor_id == actor.entity_id
                and event.payload.get('technique_source_id') == source_id):
            # Substituted HP/other pools were never spent as this resource: a
            # later discount must not turn that substitution into free CP.
            paid = min(paid, event.payload['resources_paid'].get(resource, 0))
        if event.actor_id != actor.entity_id or event.payload.get('resource_id') != resource:
            continue
        if event.event_type == 'RESOURCE_SPENT' and event.source_definition_id == source_id:
            # The listed total is only the ceiling: the spend event records what
            # was actually paid, which a live cost_reduction may have cut below
            # the listed amount, and a refund never returns more than that.
            spent = event.payload.get('amount')
            if type(spent) is int:
                paid = min(paid, spent)
            break
        if event.event_type == 'RESOURCE_GAINED' and event.payload.get('cost_source_id') == source_id:
            already += event.payload.get('gained', 0)
    proposed = tuple((rid, amount) for rid, amount in listed if rid != resource) + ((resource, max(0, paid - already - refund)),)
    final = effective(engine, actor, source_id, listed, proposed)
    return max(0, paid - already - sum(amount for rid, amount in final if rid == resource))


def refund(engine, actor, source_id, listed_costs, resource, amount, refund_source):
    """Evented bounded refund; its receipt prevents two discounts crossing a floor."""
    allowed = permitted_refund(engine, actor, source_id, listed_costs, resource, amount,refund_source=refund_source)
    if allowed:
        engine._gain_resource(actor, resource, allowed, refund_source, cost_source_id=source_id)
    return allowed
