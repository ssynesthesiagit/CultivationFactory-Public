"""Catalog facts shared by combat plug-ins, weapon delivery and hook selection.

Definitions may be edited during binding. After match_start, replace a changed
definition through the catalog so all readers observe the same revision.
"""
from collections import defaultdict
from collections.abc import MutableMapping
from copy import deepcopy


class ActionCatalog(dict):
    """Ordered action mapping. All mutators invalidate through set/del item."""

    update = MutableMapping.update
    setdefault = MutableMapping.setdefault
    pop = MutableMapping.pop
    clear = MutableMapping.clear

    def __init__(self, actions=(), *, sealed=True):
        super().__init__(actions)
        self.sealed = sealed
        self.revision = 0
        self.index = None

    def _changed(self):
        self.revision += 1
        self.index = None

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self._changed()

    def __delitem__(self, key):
        super().__delitem__(key)
        self._changed()

    def popitem(self):
        item = super().popitem()
        self._changed()
        return item

    def __ior__(self, other):
        self.update(other)
        return self

    def _snapshot(self, entries=()):
        # Index views hold definitions from this catalog. Rebuild them on demand.
        snapshot = ActionCatalog(entries, sealed=self.sealed)
        snapshot.revision = self.revision
        return snapshot

    def copy(self):
        return self._snapshot(self)

    def __deepcopy__(self, memo):
        snapshot = self._snapshot()
        memo[id(self)] = snapshot
        for key, action in self.items():
            dict.__setitem__(snapshot, deepcopy(key, memo), deepcopy(action, memo))
        return snapshot


class CatalogIndex:
    """Ordered owner, parameter, weapon and typed-row views of one revision."""

    def __init__(self, entries):
        from .ext.spirit_traditions import feature_of

        owners, markers, weapons = defaultdict(list), defaultdict(list), defaultdict(list)
        rows, effect_owners = defaultdict(list), defaultdict(set)
        tokens = {kind: set() for kind in (
            'effects', 'features', 'conditions', 'parameters', 'typed_keys',
            'effect_keys', 'action_ids')}
        for key, action in entries:
            owner = getattr(action, 'owner_id', None)
            owners[owner].append(action)
            parameters = getattr(action, 'parameters', None) or {}
            typed = parameters.get('typed') or {}
            for marker in parameters:
                markers[owner, marker].append(action)
            if typed.get('weapon') or parameters.get('delivered_by'):
                weapons[owner].append(action)

            tokens['action_ids'].add(getattr(action, 'source_definition_id', key))
            tokens['parameters'].update(parameters)
            tokens['typed_keys'].update(typed)
            tokens['features'].add(feature_of(action))
            source = typed.get('source')
            if isinstance(source, dict):
                tokens['features'].update(str(value) for value in source.values())
            elif source:
                tokens['features'].add(str(source))

            # Pressure-point eligibility includes every typed row. Hook tokens
            # cover effects/options, while magma only considers actual effects.
            kinds = set()
            pending = [(typed, None)]
            while pending:
                value, section = pending.pop()
                if isinstance(value, dict):
                    kind = value.get('type')
                    if isinstance(kind, str):
                        kinds.add(kind)
                        if section == 'effects':
                            effect_owners[kind].add(owner)
                        if section in ('effects', 'options'):
                            tokens['effects'].add(kind)
                    if section in ('effects', 'options'):
                        tokens['effect_keys'].update(value)
                    pending.extend((child, field if value is typed else section)
                                   for field, child in value.items())
                elif isinstance(value, (list, tuple)):
                    pending.extend((child, section) for child in value)
            for kind in kinds:
                rows[kind].append(key)

        self.owners = {k: tuple(v) for k, v in owners.items()}
        self.markers = {k: tuple(v) for k, v in markers.items()}
        self.weapons = {k: tuple(v) for k, v in weapons.items()}
        self.rows = {k: tuple(v) for k, v in rows.items()}
        self.effect_owners = {k: frozenset(v) for k, v in effect_owners.items()}
        self.tokens = {k: frozenset(v) for k, v in tokens.items()}


_ALL_OWNERS = object()


def catalog_index(catalog, owner=_ALL_OWNERS):
    if not isinstance(catalog, ActionCatalog) or not catalog.sealed:
        entries = catalog.items()
        if owner is not _ALL_OWNERS:
            # An ad hoc caller can supply only the metadata of the queried owner.
            entries = ((key, action) for key, action in entries
                       if getattr(action, 'owner_id', None) == owner)
        return CatalogIndex(entries)
    if catalog.index is None:
        catalog.index = CatalogIndex(catalog.items())
    return catalog.index


def owned_actions(engine, owner_id):
    return catalog_index(engine.action_catalog, owner_id).owners.get(owner_id, ())


def marked_actions(engine, owner_id, key):
    return catalog_index(engine.action_catalog, owner_id).markers.get((owner_id, key), ())


def weapon_actions(engine, owner_id):
    return catalog_index(engine.action_catalog, owner_id).weapons.get(owner_id, ())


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
