"""Off-turn modifier expiry through real table intents, saved service and replay.

The World-Cleansing Cycle tests that used to live here were removed with
STRIPALL: every behaviour they drive (starting-element choice, element
advance, per-element ally benefits, Water distance choice) lived only in
the stripped qi_element_cycle add-on, now read-only under
reference/addons/. See the lane report's Accepted debt section.
"""
import pytest

from combat.canonical import canonical_sha256
from combat.gate2_runtime_models import ActionDefinition, EconomyKind
from tests.worker2_support import OWNER, FOE, fixture, candidate, settle, turn, reload


def controls(bundles):
    for bundle in bundles:
        bundle['actor_template']['maximum_hp'] = 500
        aid = bundle['actor_id']
        for label, effect, target in [
            ('Test healing', {'type': 'healing', 'applies_to': 'self', 'flat': 10}, 'SELF'),
            ('Test Temporary HP', {'type': 'temp_hp', 'applies_to': 'self', 'flat': 10}, 'SELF'),
            ('Test double damage', {'type': 'damage', 'applies_to': 'target', 'flat': 10, 'damage_types': ['force']}, 'HOSTILE_ENTITY'),
            ('Test Prone save', {'type': 'save', 'applies_to': 'target', 'ability': 'str', 'dc': 'technique_save_dc',
                'on_fail': [{'type': 'condition', 'condition': 'prone', 'applies_to': 'target'}], 'on_success': []}, 'HOSTILE_ENTITY'),
            ('Test shared healing', {'type': 'healing', 'applies_to': 'self', 'flat': 10}, 'SELF')]:
            source = 'action:test.' + aid + '.' + label.replace(' ', '_')
            effects = [effect]
            if label == 'Test double damage':
                effects += [dict(effect)]
            if label == 'Test shared healing':
                effects += [{'type': 'temp_hp', 'applies_to': 'self', 'flat': 10}]
            action = ActionDefinition(source_definition_id=source, owner_id=aid, display_name=label,
                economy=EconomyKind.BONUS_ACTION, resolution_kind='TYPED', target_kind=target,
                range_ft=60, parameters={'typed': {'source': source, 'numbers': {'cl': 18, 'pb': 6, 'key_mod': 4, 'save_dc': 18},
                'effects': effects, 'riders': [], 'duration': {'kind': 'instant'}}})
            bundle['action_catalog'].append(action.model_dump(mode='json'))
            bundle['actor_template']['action_ids'].append(source)
        bundle.pop('bundle_sha256', None)
        bundle['bundle_sha256'] = canonical_sha256(bundle)


@pytest.mark.parametrize('provider', ['direct', 'ordinary', 'source_owned'])
def test_off_turn_modifier_provider_expires_on_reactors_next_start_after_reload(tmp_path, provider):
    """Existing providers share expiry ownership with persisted modifiers.

    A test-only sealed generic reaction drives the production direct provider
    (resistance_next) or ordinary _modifier (AC). No runtime methods or hooks
    are replaced. The hostile's committed typed damage opens the manual prompt.
    """
    feature = 'test:off_turn_modifier.' + provider
    effect = ({'type': 'resistance_next', 'damage_types': ['FIRE']} if provider == 'direct'
              else {'type': 'ac_bonus', 'flat': 2, **({'source_owned': True} if provider == 'source_owned' else {})})
    effect.update({'applies_to': 'self', 'duration': 'until_start_of_your_next_turn'})

    def prepare(bundles):
        controls(bundles)
        owner = next(b for b in bundles if b['actor_id'] == OWNER)
        owner['typed_reactions'].append({'block': 'generic', 'kind': 'damaged',
            'feature_id': feature, 'name': 'Test off-turn protection', 'ask': True,
            'costs': [], 'range_ft': 60, 'numbers': {'cl': 18, 'pb': 6, 'key_mod': 4},
            'effects': [effect]})
        owner.pop('bundle_sha256')
        owner['bundle_sha256'] = canonical_sha256(owner)

    combat, table, mid = fixture(tmp_path, [], cl=18, seed='QI-OFF-TURN', bundle_transform=prepare)
    turn(table, mid, FOE)
    before = reload(tmp_path, mid)
    assert before.state.current_actor_id == FOE
    next_start = before.state.actors[OWNER].turns_started + 1
    prompts = settle(table, mid, candidate(combat, mid, 'Test double damage', target=OWNER).candidate_id,
                     choices={'reaction:typed.' + feature: 'first'})
    prompt = next(p for p in prompts if p['context']['reaction_source_id'] == 'reaction:typed.' + feature)
    assert prompt['context']['reactor_id'] == OWNER
    active = reload(tmp_path, mid)
    field = 'damage_resistance_next' if provider == 'direct' else 'armor_class'
    rows = [m for m in active.state.actors[OWNER].modifiers.values()
            if m.source_definition_id == feature and m.target_field == field]
    assert len(rows) == 1
    row = rows[0]
    assert row.source_actor_id == (OWNER if provider == 'source_owned' else FOE)
    assert not active.state.actors[OWNER].reaction_available
    # Retain the actual modifier until the reactor's next start, even across
    # any intervening actor and separate saved service transactions.
    for _ in range(8):
        current = reload(tmp_path, mid)
        if current.state.current_actor_id == OWNER:
            break
        assert row.modifier_id in current.state.actors[OWNER].modifiers
        settle(table, mid, table.state(mid)['menu']['end_turn'])
    expired = reload(tmp_path, mid)
    assert expired.state.current_actor_id == OWNER
    assert expired.state.actors[OWNER].turns_started == next_start
    assert row.modifier_id not in expired.state.actors[OWNER].modifiers
    assert row.expires_on == ('START_OF_SOURCE_NEXT_TURN' if provider == 'source_owned'
                              else f'START_OF_TURN_AT:{OWNER}:{next_start}')
    removals = [e for e in expired.events if e.event_type == 'MODIFIER_REMOVED'
                and e.payload.get('modifier_id') == row.modifier_id]
    assert len(removals) == 1 and removals[0].target_ids == (OWNER,)
