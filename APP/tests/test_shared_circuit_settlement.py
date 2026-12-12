"""Shared Circuit fixture controls that run on the live engine.

The settlement tests that need the stripped foundations3 handler moved
unchanged to reference/addons/tests/test_shared_circuit_settlement_guard_memory.py
(MAINREDMUSE9, 2026-12-09). What stays here: the no-spend controls, the
unsupported-fear control, and menu-preview purity over this fixture.
"""
import json
import pytest
from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.worker2_support import (
    OWNER, ALLY, FOE, fixture, sealed_native_attack, candidate, settle, turn, reload,
)

PREFIX = 'foundation.origin_spirit_body_v0_2B.'
GUARD = PREFIX + 'returning_source_guard'
RIDER = PREFIX + 'refined_shared_circuit_memory'
CHOICE = 'choice:needle.shared_circuit_memory'
MEMORY = 'condition:typed.foundations3_shared_memory.'
OTHER = 'actor:factory.worker2-foe1'
FEED = PREFIX + 'feed_the_living_circuit'


@pytest.fixture(autouse=True)
def fake_menu_embeddings(monkeypatch):
    from combat.menu_rank import default_client
    client = default_client()
    def transport(url, body, timeout):
        inputs = json.loads(body)['input']
        return json.dumps({'data': [{'index': i, 'embedding': [1.0] + [0.0] * 767}
                                    for i in range(len(inputs))]}).encode()
    monkeypatch.setattr(client, 'transport', transport)
    monkeypatch.setattr(client, 'background', False)
    monkeypatch.setattr(client, 'before_request', None)
    monkeypatch.setattr(client, 'request_result', None)


def add_action(bundle, name, effects, *, target_kind='HOSTILE_ENTITY', economy='ACTION'):
    """Seal synthetic pressure directly, without importing historical test suites."""
    source = 'action:test.foundations3.' + bundle['actor_id'].split('.')[-1] + '.' + name.lower().replace(' ', '_')
    row = {'source_definition_id': source, 'display_name': name, 'owner_id': bundle['actor_id'],
           'economy': economy, 'resolution_kind': 'TYPED', 'target_kind': target_kind, 'range_ft': 60,
           'parameters': {'typed': {'source': source, 'range_ft': 60,
               'numbers': {'pb': 4, 'key_mod': 2, 'save_dc': 30, 'attack_bonus': 8},
               'effects': effects, 'duration': {'kind': 'instant'}, 'riders': []}, 'expected_damage': 1}}
    if economy == 'NONE':
        row['parameters']['free_primary'] = True
    bundle['action_catalog'].append(row)
    bundle['actor_template']['action_ids'].append(source)
    bundle.pop('bundle_sha256', None)
    bundle['bundle_sha256'] = canonical_sha256(bundle)


def _setup(tmp_path, *, stage='Refined', held=1, modes=None, movement=False, concentration=False):
    owner = compile_character(sheet([GUARD, RIDER], name='Wren', foundation={
        'foundation_id': 'origin_spirit_body_v0_2B', 'stage': stage,
        'resource': {'name': 'Spirit-Source Dew', 'resource_id': 'tianxia.resource.test',
                     'maximum': 2, 'current': held}}), actor_id=OWNER, reaction_plan={'ask': True})
    def actions(bundles):
        for i, b in enumerate(bundles):
            # Fixture scheduling only: source then other hostile act before
            # the owner's next start, so source/expiry controls are independent.
            b['actor_template']['initiative_bonus'] = 80 - 40 * i
            b.pop('bundle_sha256', None)
            b['bundle_sha256'] = canonical_sha256(b)
        sealed_native_attack(bundles[2], 'Hostile pressure', modifier=20, attack_bonus=100)
        if concentration:
            add_action(bundles[1], 'Maintain technique',
                [{'type': 'temp_hp', 'flat': 1, 'applies_to': 'self'}],
                target_kind='SELF', economy='ACTION')
            bundles[1]['action_catalog'][-1]['parameters']['typed']['duration'] = {
                'kind': 'one_minute', 'concentration': True}
            # Leave the ally standing, but set a native damage-based DC that
            # even the paid positive Feed bonus cannot rescue.
            sealed_native_attack(bundles[2], 'Concentration pressure', count=1,
                                 sides=2, modifier=54, attack_bonus=100)
        for b in bundles[2:]:
            add_action(b, 'WIS pressure', [{'type': 'save', 'ability': 'WIS', 'dc': 30,
                'save_categories': ['damage:psychic'],
                'on_fail': [{'type': 'damage', 'flat': 1, 'damage_types': ['psychic'], 'applies_to': 'target'}],
                'on_success': []}], economy='NONE')
            add_action(b, 'Feed eligible fear', [{'type': 'save', 'ability': 'WIS', 'dc': 30,
                'save_categories': ['frightened'],
                'on_fail': [{'type': 'condition', 'condition': 'frightened', 'applies_to': 'target',
                             'duration': {'kind': 'until_end_of_next_turn'}}], 'on_success': []}], economy='NONE')
            for kind, title in (('cultivation', 'Cultivation pressure'), ('ability', 'Ordinary check')):
                add_action(b, title, [{'type': 'contest_against',
                    'actor_check': {'kind': 'ability', 'ability': 'WIS'},
                    'target_check': {'kind': kind, 'ability': 'WIS'},
                    'on_success': [{'type': 'damage', 'flat': 1, 'damage_types': ['psychic'], 'applies_to': 'target'}],
                    'on_fail': []}], economy='NONE')
            # These are deliberately free fixture pressure actions, not
            # storage-only selectors or fragments of a parent activation.
            for action in b['action_catalog']:
                if action['source_definition_id'].startswith('action:test.foundations3.') and action['economy'] == 'NONE':
                    action['parameters']['free_primary'] = True
            b.pop('bundle_sha256', None)
            b['bundle_sha256'] = canonical_sha256(b)
    positions = ({OWNER: {'x': 2, 'y': 6}, ALLY: {'x': 4, 'y': 6},
                  FOE: {'x': 4, 'y': 5}, OTHER: {'x': 3, 'y': 5}} if movement else None)
    combat, table, mid = fixture(tmp_path, [], owner_bundle=owner, bundle_transform=actions,
        named=True, seed='SHARED-CIRCUIT-CONTROLS', extra_foes=1, positions=positions,
        ally_score=2 if concentration else 14)
    if concentration:
        turn(table, mid, ALLY)
        settle(table, mid, candidate(combat, mid, 'Maintain technique').candidate_id, choices={})
    turn(table, mid, FOE)
    for actor_id, mode in (modes or {}).items():
        if mode != 'MANUAL':
            combat.set_controller_mode(mid, actor_id=actor_id, controller_mode=mode)
    return combat, table, mid


def _protect(combat, table, mid, benefit='advantage', *, target=ALLY, extra=None, auto=False):
    cid = candidate(combat, mid, 'Hostile pressure', target=target).candidate_id
    if auto:
        from combat.gate4_adapters import ManualControllerAdapter
        policy = combat.controller
        combat.controller = ManualControllerAdapter(lambda context: (cid, ()),
            reaction_chooser=lambda context: policy.choose_reaction(context).decision)
    return settle(table, mid, cid, choices={'reaction:typed.' + GUARD: 'first',
        CHOICE: benefit, **(extra or {})}, auto=auto)


def _memory(engine):
    return [c for c in engine.state.actors[ALLY].conditions.values() if c.condition_id.startswith(MEMORY)]


def _use(combat, table, mid, name):
    settle(table, mid, candidate(combat, mid, name, target=ALLY).candidate_id, choices={})


# The Shared Circuit settlement tests that stood here (compiled ownership,
# guard choice, save/cultivation memory consumption, move benefit, paid Feed,
# recipient choice) moved unchanged to
# reference/addons/tests/test_shared_circuit_settlement_guard_memory.py
# (MAINREDMUSE9, 2026-12-09): STRIPALL moved their handler to reference/addons/.


@pytest.mark.parametrize('case', ['unowned', 'self', 'decline', 'empty'])
def test_ownership_target_and_no_spend_controls(tmp_path, case):
    combat, table, mid = _setup(tmp_path, stage='Awakened' if case == 'unowned' else 'Refined',
                                 held=0 if case == 'empty' else 1)
    prompts = _protect(combat, table, mid, target=OWNER if case == 'self' else ALLY,
                       extra={'reaction:typed.' + GUARD: None} if case == 'decline' else None)
    engine = reload(tmp_path, mid)
    assert not [p for p in prompts if p['context']['reaction_source_id'] == CHOICE]
    assert not _memory(engine)


def test_feed_fear_save_is_unsupported_and_spends_nothing(tmp_path):
    combat, table, mid = _setup(tmp_path)
    prompts = settle(table, mid, candidate(combat, mid, 'Feed eligible fear', target=ALLY).candidate_id,
                     choices={'reaction:typed.' + FEED: 'first'})
    engine = reload(tmp_path, mid)
    assert not any(e.event_type == 'RESOURCE_SPENT' and e.source_definition_id == FEED
                   for e in engine.events)
    assert engine.state.actors[OWNER].reaction_available
    assert engine.state.actors[ALLY].temporary_hp == 0
    assert any(e.event_type == 'SAVE_ROLLED' and e.actor_id == ALLY and e.payload['total'] < 30
               for e in engine.events)
    assert any(c.condition_id == 'condition:typed.frightened'
               for c in engine.state.actors[ALLY].conditions.values())
    assert not [p for p in prompts if p['context']['reaction_source_id'] in (
        'reaction:typed.' + FEED, 'choice:needle.foundations3_feed_accept', CHOICE)]
    assert not _memory(engine)


def test_repeated_native_menu_preview_is_pure(tmp_path):
    combat, table, mid = _setup(tmp_path)
    engine = reload(tmp_path, mid)
    before = canonical_sha256(engine.state.model_dump(mode='json'))
    events = len(engine.events)
    for _ in range(3):
        table.state(mid)
        candidate(combat, mid, 'Hostile pressure', target=ALLY)
    engine = reload(tmp_path, mid)
    assert canonical_sha256(engine.state.model_dump(mode='json')) == before
    assert len(engine.events) == events
    assert not _memory(engine)
