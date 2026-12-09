"""Shared seal helper for the Redokensei disarm/flow tests.

Copied verbatim from the donor test module moved to reference/addons/tests,
so its remaining APP importers keep the same bundle-sealing contract
without importing a moved test module. Used by
test_redokensei_disarm_target.py and test_redokensei_flow_scopes.py.
"""
import copy

from combat.canonical import canonical_sha256


def seal(bundle, name, effects, *, target='SELF', economy='NONE', numbers=None):
    source = 'action:test.a2bod3.' + bundle['actor_id'].rsplit('.', 1)[-1] + '.' + name.lower().replace(' ', '_')
    row = {'source_definition_id': source, 'display_name': name, 'owner_id': bundle['actor_id'],
           'economy': economy, 'resolution_kind': 'TYPED', 'target_kind': target,
           'range_ft': 120 if target != 'SELF' else None, 'parameters': {
               'player_only': True, 'typed': {'source': source, 'effects': copy.deepcopy(effects),
               'numbers': numbers or {'cl': 18, 'pb': 6, 'save_dc': 50, 'attack_bonus': 100, 'key_mod': 4},
               'duration': {'kind': 'instant'}, 'riders': []}}, 'costs': []}
    bundle['action_catalog'].append(row)
    bundle['actor_template']['action_ids'].append(source)
    bundle.pop('bundle_sha256', None)
    bundle['bundle_sha256'] = canonical_sha256(bundle)
