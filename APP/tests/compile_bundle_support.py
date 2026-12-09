"""Seal synthetic actions into a compiled bundle before hashing.

The deleted compile_actions hook let a test add rows at compile time. The
surviving seam is the bundle itself: factory_compiler seals
``bundle_sha256`` over the catalog, so a test that adds a row must re-seal.
``add_actions`` does exactly that, once, for every compile_actions user.
"""
from combat.canonical import canonical_sha256


def add_actions(bundle, actions):
    rows = [a.model_dump(mode='json') if hasattr(a, 'model_dump') else dict(a) for a in actions]
    bundle['action_catalog'].extend(rows)
    for row in rows:
        if row['source_definition_id'] not in bundle['actor_template']['action_ids']:
            bundle['actor_template']['action_ids'].append(row['source_definition_id'])
    # A fixture row with no economy needs the declared free activation flag,
    # or the menu never lists it (tests/fixture_actions.py).
    from tests.fixture_actions import declare_free
    for row in bundle['action_catalog']:
        if row['source_definition_id'] in {r['source_definition_id'] for r in rows}:
            declare_free(row)
    bundle.pop('bundle_sha256', None)
    bundle['bundle_sha256'] = canonical_sha256(bundle)
    return bundle


def compile_with(monkeypatch, actions_fn):
    """Patch CombatService._compile_factory so every sealed bundle gains ``actions_fn(info)`` rows."""
    from combat.gate5_service import CombatService
    original = CombatService._compile_factory

    def compile_with_actions(service, project_id, **kwargs):
        bundle = original(service, project_id, **kwargs)
        # The old compile_actions info carried the compiler's sealed numbers
        # under 'numbers'; the bundle keeps them under 'actor_numbers'.
        numbers = bundle.get('actor_numbers') or bundle.get('numbers') or {}
        info = {'actor_id': bundle['actor_id'], 'numbers': numbers}
        rows = actions_fn(info) or []
        if rows:
            add_actions(bundle, rows)
        return bundle

    monkeypatch.setattr(CombatService, '_compile_factory', compile_with_actions)
    return original
