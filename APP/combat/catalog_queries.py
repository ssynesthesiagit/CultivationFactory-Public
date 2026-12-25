"""Facts read from the compiled actions alone, asked once per catalog.

A fight's actions are complete once its engine is built: nothing adds, replaces or edits one while it is played, so
a fact holds for as long as the engine carries the same catalog object. While an engine is still being built its
catalog grows; the count notices that. Facts live on the engine, never in fight state, so shallow engine copies
(flight_decision.query_copy, project_at) share them.
"""


def owned_actions(engine, owner_id):
    """Return this owner's actions in original catalog order, as a tuple."""
    return catalog_fact(engine, 'owners', _owners).get(owner_id, ())


def _owners(catalog):
    owners = {}
    for action in catalog.values():
        owners.setdefault(action.owner_id, []).append(action)
    return {owner: tuple(actions) for owner, actions in owners.items()}


def catalog_fact(engine, name, compute):
    """``compute(catalog)``, which reads nothing but the catalog's actions; ``name`` tells facts apart. Callers must not
    change the returned value."""
    catalog = engine.action_catalog
    held, count, facts = engine.__dict__.get('_catalog_facts', (None, 0, None))
    if held is not catalog or count != len(catalog):
        facts = {}
        engine.__dict__['_catalog_facts'] = (catalog, len(catalog), facts)
    if name not in facts:
        facts[name] = compute(catalog)
    return facts[name]
