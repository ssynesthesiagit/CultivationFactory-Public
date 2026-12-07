"""Catalog queries index compiled actions without storing anything in fight state.

Action parameters are fixed after compilation; a mid-fight change replaces the
action object. Identity therefore identifies the version used by every index.

Shared catalog index: catalog_fact(engine, name, compute) keeps facts derived
from the action catalog alone, once per catalog version. Consumers:
owned_actions below (hand_occupancy, zz_dual_wielding) and ext.fight_presence
(hook presence declarations). The index lives on the engine object, never in
fight state, so engine copies that share the catalog (flight_decision.query_copy
and project_at are shallow copies) reuse it instead of rebuilding it per view.
"""
from .read_queries import invariant_memo


def owned_actions(engine, owner_id):
    """Return this owner's actions in original catalog order, as a tuple."""
    return catalog_fact(engine, 'owners', _owners).get(owner_id, ())


def _owners(catalog):
    owners = {}
    for action in catalog.values():
        owners.setdefault(action.owner_id, []).append(action)
    return {owner: tuple(actions) for owner, actions in owners.items()}


def catalog_fact(engine, name, compute):
    """One fact derived only from the action catalog, computed once per catalog version.

    ``compute(catalog)`` must read nothing but the catalog's actions; ``name``
    tells facts apart. The version is the catalog object, every action object
    (identity: a C-level walk) and the state's revision, so an unrecorded
    catalog edit, a replaced action and a recorded change all rebuild it.
    That check runs once per candidate pass (invariant_memo), else per call.
    Callers must not mutate the returned value.
    """
    facts = invariant_memo(engine, ('catalog_index',), lambda: _catalog_index(engine))[1]
    if name not in facts:
        facts[name] = compute(engine.action_catalog)
    return facts[name]


def _catalog_index(engine):
    catalog = engine.action_catalog
    actions = tuple(catalog.values())
    signature = (id(catalog), tuple(map(id, actions)),
                 engine.state.state_version, engine.state.event_sequence)
    entry = engine.__dict__.get('_catalog_index')
    if entry is None or entry[0] != signature:
        # Retaining the catalog and its action objects keeps their ids from
        # being recycled while this entry can still match them.
        entry = (signature, {}, catalog, actions)
        engine.__dict__['_catalog_index'] = entry
    return entry


def catalog_matches(engine, name, predicate):
    """Return matching actions in catalog order, rechecking replaced objects."""
    cache = engine.__dict__.setdefault('_catalog_matches', {}).setdefault(name, {})
    result = []
    for source_id, action in engine.action_catalog.items():
        entry = cache.get(source_id)
        if entry is None or entry[0] is not action:
            entry = (action, bool(predicate(action)))
            cache[source_id] = entry
        if entry[1]:
            result.append(action)
    for source_id in cache.keys() - engine.action_catalog.keys():
        del cache[source_id]
    return tuple(result)
