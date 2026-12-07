"""Catalog views match ordered scans, even as the fight and catalog change."""
from collections import defaultdict
from copy import deepcopy

import pytest

from combat import catalog_queries
from combat.canonical import canonical_sha256
from tests.h1_support import duel, ME, ROOT


def dictionaries(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from dictionaries(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from dictionaries(child)


def assert_views(catalog):
    owners, markers, weapons = defaultdict(list), defaultdict(list), defaultdict(list)
    rows, effect_owners = defaultdict(list), defaultdict(set)
    tokens = {k: set() for k in ('conditions', 'parameters', 'features', 'typed_keys',
                                 'action_ids', 'effect_keys', 'effects')}
    for key, action in catalog.items():
        owner, params = action.owner_id, action.parameters
        owners[owner].append(action)
        for marker in params:
            markers[owner, marker].append(action)
        typed = params.get('typed') or {}
        if typed.get('weapon') or params.get('delivered_by'):
            weapons[owner].append(action)
        kinds = {d['type'] for d in dictionaries(typed) if isinstance(d.get('type'), str)}
        for kind in kinds:
            rows[kind].append(key)
        for d in dictionaries(typed.get('effects')):
            if isinstance(d.get('type'), str):
                effect_owners[d['type']].add(owner)
        tokens['parameters'].update(params)
        tokens['action_ids'].add(action.source_definition_id)
        tokens['typed_keys'].update(typed)
        source = typed.get('source')
        tokens['features'].add(str(typed.get('option_of') or source or ''))
        if isinstance(source, dict):
            tokens['features'].update(map(str, source.values()))
        elif source:
            tokens['features'].add(str(source))
        for d in dictionaries([typed.get('effects'), typed.get('options')]):
            tokens['effect_keys'].update(d)
            if isinstance(d.get('type'), str):
                tokens['effects'].add(d['type'])

    index = catalog_queries.catalog_index(catalog)
    for actual, expected in ((index.owners, owners), (index.markers, markers),
                             (index.weapons, weapons), (index.rows, rows)):
        assert actual == {key: tuple(values) for key, values in expected.items()}
    assert index.effect_owners == effect_owners
    assert index.tokens == tokens


def test_full_fight_views_follow_insert_replace_and_remove():
    engine = duel(['TALISMANS_BASE_READ_THE_SCRIPT'], ally_mids=[], seed='catalog-parity')
    catalog = engine.action_catalog
    assert_views(catalog)
    action = next(a for a in catalog.values() if a.owner_id == ME)
    rev = catalog.revision
    catalog['duplicate'] = action
    assert catalog.revision == rev + 1
    assert_views(catalog)
    catalog['duplicate'] = action.model_copy(update={'owner_id': '*', 'parameters': {
        'marker': False, 'delivered_by': 'native', 'typed': {
            'effects': [{'type': 'outer', 'on_hit': [{'type': 'inner'}]}],
            'options': [{'type': 'optional'}], 'metadata': {'type': 'outside'}}}})
    assert catalog.revision == rev + 2
    assert_views(catalog)
    del catalog['duplicate']
    assert catalog.revision == rev + 3
    assert_views(catalog)

    # A failed command restores the typed mapping and drops its transient answers.
    with pytest.raises(ValueError, match='abort catalog edit'):
        with engine._transaction('test:catalog', 'catalog-rollback', ME):
            catalog['duplicate'] = action
            assert_views(catalog)
            raise ValueError('abort catalog edit')
    restored = engine.action_catalog
    assert restored.revision == rev + 3
    assert 'duplicate' not in restored
    assert_views(restored)

    index = restored.index
    with pytest.raises(ValueError, match='abort without edit'):
        with engine._transaction('test:catalog', 'unchanged-rollback', ME):
            raise ValueError('abort without edit')
    assert engine.action_catalog is restored
    assert restored.index is index


def test_engine_deepcopy_preserves_catalog_revision_and_isolates_writes():
    engine = duel([], seed='catalog-copy')
    catalog = engine.action_catalog
    index = catalog_queries.catalog_index(catalog)
    revision = catalog.revision

    copied = deepcopy(engine).action_catalog
    assert isinstance(copied, catalog_queries.ActionCatalog)
    assert copied.sealed is catalog.sealed is True
    assert copied.revision == revision
    assert copied.index is None
    source = next(iter(catalog))
    assert copied[source] is not catalog[source]
    copied_index = catalog_queries.catalog_index(copied)
    assert copied_index is copied.index and copied_index is not index
    del copied[source]
    assert copied.revision == revision + 1
    assert copied.index is None
    assert source in catalog
    assert catalog.revision == revision
    assert catalog.index is index


def test_rollback_restores_a_replaced_catalog_even_at_the_same_revision():
    engine = duel([], seed='catalog-rollback')
    catalog = engine.action_catalog
    index = catalog_queries.catalog_index(catalog)
    revision = catalog.revision
    entries = dict(catalog)
    replacement = catalog.copy()

    with pytest.raises(ValueError, match='test:abort'):
        with engine._transaction('test:rollback', 'test:rollback', ME):
            engine.action_catalog = replacement
            assert replacement.revision == revision
            raise ValueError('test:abort')
    # The replacement carries the same revision, so only identity shows it was swapped.
    assert engine.action_catalog is not replacement
    assert isinstance(engine.action_catalog, catalog_queries.ActionCatalog)
    assert engine.action_catalog.revision == revision
    assert dict(engine.action_catalog) == entries
    assert catalog.index is index


def test_rollback_keeps_an_unchanged_catalog_and_its_index():
    engine = duel([], seed='catalog-rollback-keep')
    catalog = engine.action_catalog
    index = catalog_queries.catalog_index(catalog)

    with pytest.raises(ValueError, match='test:abort'):
        with engine._transaction('test:rollback', 'test:rollback', ME):
            raise ValueError('test:abort')
    assert engine.action_catalog is catalog
    assert catalog.index is index


def test_reloaded_fight_reuses_bound_owner_actions(tmp_path, monkeypatch):
    from combat.gate5_service import CombatService
    from tests.worker2_support import OWNER, fixture

    _, _, mid = fixture(tmp_path, [], seed='catalog-reload')
    engine = CombatService(ROOT, tmp_path)._load_session(mid).engine
    assert engine.action_catalog.sealed is True

    builds = 0
    initialize = catalog_queries.CatalogIndex.__init__

    def counted(index, entries):
        nonlocal builds
        builds += 1
        initialize(index, entries)

    monkeypatch.setattr(catalog_queries.CatalogIndex, '__init__', counted)
    actions = catalog_queries.owned_actions(engine, OWNER)
    assert actions
    assert catalog_queries.owned_actions(engine, OWNER) is actions
    assert builds <= 1


def test_unchanged_catalog_is_built_once_across_commands():
    engine = duel([], seed='catalog-lifetime')
    built = []

    class ObservedCatalog(type(engine.action_catalog)):
        def __setattr__(self, name, value):
            if name == 'index' and value is not None:
                built.append(value)
            super().__setattr__(name, value)

    engine.action_catalog = ObservedCatalog(engine.action_catalog)

    def hashes():
        return {key: canonical_sha256(action.model_dump(mode='json'))
                for key, action in engine.action_catalog.items()}

    # Use the same public query on the base for the lead's negative control.
    before = hashes()
    first = catalog_queries.owned_actions(engine, ME)
    assert first
    for step in range(3):
        version = engine.state.state_version
        engine.end_turn(f'catalog-turn-{step}')
        assert engine.state.state_version > version
        assert catalog_queries.owned_actions(engine, ME) is first
        assert hashes() == before
    assert len(built) == 1


@pytest.mark.parametrize(('name', 'event_type'), [
    ('Read the Script', 'CHECK_ROLLED'),
    ('Anchor expression', 'OBJECT_UPDATED'),
    ('Spirit-Touch Unarmed Strike', 'ATTACK_ROLLED'),
])
def test_object_activations_leave_the_bound_definition_and_revision_intact(tmp_path, name, event_type):
    from combat.gate2_runtime_models import ActionIntent
    from tests.fixture_actions import free_setup_action
    from tests.worker2_support import OWNER, fixture

    def place_anchor(arena):
        arena['map_objects'] = [{
            'id': 1, 'kind': 'custom', 'name': 'Inscribed anchor', 'x': 3, 'y': 5,
            'size': 'small', 'material': 'stone', 'ac': 10, 'hp': 100, 'blocks': False,
            'properties': {'inspection': {'kind': 'inscription', 'dc': 10, 'facts': {'family': 'Binding'}}},
            'spiritual_profile': {'external_anchor': 1, 'affectable': 1, 'known_to': [OWNER]},
        }]

    def add_expression(bundles):
        action = free_setup_action(OWNER, 'test:catalog.expression', 'Anchor expression', [{
            'type': 'object_source_expression', 'id': 'link', 'name': 'External link',
            'category': 'external_control', 'ordinary': 1, 'known_to': [OWNER],
        }], target_kind='OBJECT', range_ft=30, numbers={'cl': 10, 'save_dc': 14})
        bundles[0]['action_catalog'].append(action)
        bundles[0]['actor_template']['action_ids'].append(action['source_definition_id'])

    combat, _, mid = fixture(tmp_path, ['TALISMANS_BASE_READ_THE_SCRIPT'],
        owner_features=['tianxia.tradition.spirit.last_inch_palm.feature.the_last_inch'],
        seed='catalog-object-activations', battlefield_transform=place_anchor, bundle_transform=add_expression)
    session = combat._load_session(mid)
    engine = session.engine

    candidate = next(c for c in engine.legal_candidates()
                     if c.display_name == name and c.target_ids == ('object:map.1',))
    source = candidate.source_definition_id
    catalog = engine.action_catalog
    before = canonical_sha256(catalog[source].model_dump(mode='json'))
    revision = getattr(catalog, 'revision', None)  # allow the same hash check on the base
    start = len(engine.events)
    session.mechanical.execute_intent(ActionIntent(
        intent_id='catalog-object', actor_id=candidate.actor_id, state_version=candidate.state_version,
        decision_id=candidate.decision_id, candidate_id=candidate.candidate_id, target_ids=candidate.target_ids))
    assert any(e.event_type == event_type and e.source_definition_id == source for e in engine.events[start:])
    assert canonical_sha256(engine.action_catalog[source].model_dump(mode='json')) == before
    assert getattr(engine.action_catalog, 'revision', None) == revision
