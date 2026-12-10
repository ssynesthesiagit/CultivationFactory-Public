"""Owned source grants on real table actions, represented contacts and cold reloads."""
import pytest

from combat import senses
from combat.gate2_runtime_models import Position
from tests.cw2_service_support import add_action, seal
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, reload, turn

AVATAR = 'tianxia.subpath.body.yamabushi.feature.avatar_of_the_mountain'
DRUM = 'tianxia.subpath.body.heaven_thunder_drum_body.feature.heaven_drum_circulation'


def press(combat, table, mid, name, target=None):
    settle(table, mid, candidate(combat, mid, name, target=target).candidate_id)


def contact(material='stone', **extra):
    return {'material': material, 'stable': False, 'touching': True, **extra}


def setup(bundles, owner_rule=None, target_rule=None, independent=False, flying=False):
    for bundle, initiative in zip(bundles, (100, 0, -100)):
        bundle['actor_template']['initiative_bonus'] = initiative
        if flying:
            bundle['actor_template']['fly_speed_ft'] = 30
        seal(bundle)
    for name, rule, target in [('Source contact', owner_rule, 'SELF'),
                               ('Target contact', target_rule, 'ANY_CREATURE')]:
        if rule is not None:
            add_action(bundles[0], name, [{'type': 'condition', 'condition': name.lower().replace(' ', '_'),
                'applies_to': 'self' if target == 'SELF' else 'target',
                'condition_data': {'rule': rule}, 'duration': {'kind': 'minutes', 'amount': 1}}], target=target)
    if independent:
        # Another real native sense activation; no invented owner passive grant.
        add_action(bundles[0], 'Independent sense', [{'type': 'gain_sense', 'sense': 'tremorsense', 'range_ft': 10}],
                   target='SELF', typed={'duration': {'kind': 'minutes', 'amount': 2}})


def make(tmp_path, feature, *, owner_rule=None, target_rule=None, independent=False,
         flying=False, owns=True, altitude=0, target_altitude=None, battlefield_transform=None):
    combat, table, mid = fixture(tmp_path, [], cl=18, primary='Stamina', owner_path='Body Refining',
        owner_features=[feature] if owns else [], seed='SURFACE-SENSES',
        positions={OWNER: {'x': 3, 'y': 8, 'z': altitude}, ALLY: {'x': 3, 'y': 3},
                   FOE: {'x': 6, 'y': 8, 'z': altitude if target_altitude is None else target_altitude}},
        bundle_transform=lambda bs: setup(bs, owner_rule, target_rule, independent, flying),
        battlefield_transform=battlefield_transform)
    if owner_rule is not None:
        press(combat, table, mid, 'Source contact')
    if target_rule is not None:
        press(combat, table, mid, 'Target contact', FOE)
    if independent:
        press(combat, table, mid, 'Independent sense')
    if feature == AVATAR and owns:
        before = reload(tmp_path, mid).state.actors[OWNER].resources['resource:core.stamina']
        press(combat, table, mid, 'Avatar of the Mountain')
        e = reload(tmp_path, mid)
        assert e.state.actors[OWNER].resources['resource:core.stamina'] == before - 6
        state = next(c for c in e.state.actors[OWNER].conditions.values()
                     if c.condition_id == 'condition:typed.state.avatar_of_the_mountain')
        assert e.action_catalog[state.source_definition_id].parameters['typed']['source'] == AVATAR
        assert any(c.condition_id == senses.SENSE and c.data['source'] == state.source_definition_id
                   for c in e.state.actors[OWNER].conditions.values())
    return combat, table, mid














def test_avatar_expires_through_native_turns_independent_source_survives(tmp_path):
    _, table, mid = make(tmp_path, AVATAR, independent=True)
    e = reload(tmp_path, mid)
    assert senses.of(e, e.state.actors[OWNER])['tremorsense']['range_ft'] == 30
    for _ in range(10):
        turn(table, mid, FOE)
        turn(table, mid, OWNER)
    e = reload(tmp_path, mid)
    assert not any(c.condition_id == 'condition:typed.state.avatar_of_the_mountain'
                   for c in e.state.actors[OWNER].conditions.values())
    assert not any(c.condition_id == senses.SENSE and str(c.data.get('source') or '').endswith(AVATAR)
                   for c in e.state.actors[OWNER].conditions.values())
    assert senses.of(e, e.state.actors[OWNER])['tremorsense']['range_ft'] == 10


