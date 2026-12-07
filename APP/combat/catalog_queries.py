"""Catalog queries index compiled actions without storing anything in fight state.

A mid-fight change replaces the action object, so identity identifies the version
used by every index. Compile hooks also edit an action's parameter dictionaries
in place (adding an auxiliary row, an ammunition flag), and a frozen model keeps
those dictionaries mutable, so for a fact that precomputes parameter contents
identity is not the whole version: that fact also keeps a private copy of the
parameters it was built from and is dropped when they stop comparing equal.

Shared catalog index: catalog_fact(engine, name, compute) keeps facts derived
from the action catalog alone, once per catalog version. Consumers:
owned_actions below (hand_occupancy, zz_dual_wielding) and hand_occupancy's
supports_grips (per-owner grip-policy flags, with parameters=True). The index lives on the engine object, never in
fight state, so engine copies that share the catalog (flight_decision.query_copy
and project_at are shallow copies) reuse it instead of rebuilding it per view.
It is deliberately not observation-scoped: presence and ownership are catalog
facts, so one pass shares them between a knowledge-only and a full-roster query.
"""
import operator

from .read_queries import invariant_memo


def owned_actions(engine, owner_id):
    """Return this owner's actions in original catalog order, as a tuple."""
    return catalog_fact(engine, 'owners', _owners).get(owner_id, ())


def _owners(catalog):
    # Grouping reads owner_id, a field covered by the action object's identity,
    # and hands out the live action objects, so each caller reads their current
    # parameters. No parameter copy is kept or compared here.
    owners = {}
    for action in catalog.values():
        owners.setdefault(action.owner_id, []).append(action)
    return {owner: tuple(actions) for owner, actions in owners.items()}


def catalog_fact(engine, name, compute, *, parameters=False):
    """One fact derived only from the action catalog, once per catalog version.

    ``compute(catalog)`` must read nothing but the catalog's actions; ``name``
    tells facts apart. The version is the catalog object, every action object and
    the state's revision, so a replaced action, an unrecorded catalog edit and a
    recorded change all rebuild it. ``parameters=True`` additionally rebuilds
    when any action's parameter contents changed in place, which costs one
    comparison per action; facts that only read identity fields leave it off.
    The version check runs once per candidate pass (invariant_memo), else once
    per call. Callers must not mutate the returned value.
    """
    entry = invariant_memo(engine, ('catalog_index',),
                           lambda: _catalog_index(engine), observation=False)
    facts = entry[4]
    indexed = facts.get(name)
    if indexed is not None and (not parameters or _parameters_unchanged(entry[1], indexed[0])):
        return indexed[1]
    facts[name] = (_parameters_snapshot(entry[1]) if parameters else None, compute(entry[0]))
    return facts[name][1]


def _catalog_index(engine):
    """The index entry for this catalog revision, rebuilt when the identity changes.

    Retaining the catalog, its action objects and the facts keeps their ids from
    being recycled while the entry can still match them. The signature is
    compared without allocating: same length, then the same objects in order.
    """
    catalog = engine.action_catalog
    state = engine.state
    entry = engine.__dict__.get('_catalog_index')
    if entry is None or not _same_catalog(entry, catalog, state):
        # Snapshot the actions so a later in-place catalog edit cannot make the
        # stored "previous version" move with the live one.
        entry = (catalog, tuple(catalog.values()),
                 state.state_version, state.event_sequence, {})
        engine.__dict__['_catalog_index'] = entry
    return entry


def _same_catalog(entry, catalog, state):
    """Whether a live catalog is still the one an index entry was built from."""
    held, actions, version, sequence, _ = entry
    # Identity, compared in C through the same tuple: an action replaced by an
    # equal-valued copy is still a new object, which is the version change a
    # catalog index has to see.
    return (held is catalog and version == state.state_version
            and sequence == state.event_sequence
            and len(catalog) == len(actions)
            and all(map(operator.is_, catalog.values(), actions)))


def _parameters_snapshot(actions):
    """Private copies of the mutable parameter contents a fact was built from."""
    return tuple(_copy(action.parameters) for action in actions)


def _parameters_unchanged(actions, snapshot):
    """Whether every action still carries the parameters this fact was built from."""
    return (len(actions) == len(snapshot)
            and all(action.parameters == expected for action, expected in zip(actions, snapshot)))


def _copy(value):
    """A private copy that compares equal to the live value of the same shape."""
    if isinstance(value, dict):
        return {key: _copy(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return tuple(_copy(item) for item in value)
    if isinstance(value, list):
        return [_copy(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return set(value)
    return value


def catalog_matches(engine, name, predicate):
    """Return matching actions in catalog order, rechecking replaced objects.

    Keyed on the action object, exactly as before this pass change: parameters
    are fixed once compiled. A fact that precomputes parameter *contents* must
    use catalog_fact(parameters=True) instead, which does survive an in-place
    edit; this one caches a boolean per source id and cannot.
    """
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
