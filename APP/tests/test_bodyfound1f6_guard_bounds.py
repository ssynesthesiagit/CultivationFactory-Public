"""Stamina Guard's spend is one to Proficiency Bonus; an answer outside that is refused with nothing spent."""
import pytest
from combat.gate5_service import CombatService, CombatServiceError
from tests.h1_support import ROOT
from tests.hunt24_support import table_fight, A, D
from tests.hunt23_support import action_sender, turn
from tests.fixture_actions import declare_free

GUARD = 'tianxia.path.body_refining.feature.stamina_guard'
SOURCE = 'action:test.h24.mixed'


def attack_bundle(bundle, *, small=False):
    if bundle['actor_id'] != A:
        return
    action = next(a for a in bundle['action_catalog'] if a['resolution_kind'] == 'TYPED')
    bundle['action_catalog'].append(declare_free({**action, 'source_definition_id': SOURCE, 'display_name': 'Mixed strike',
        'target_kind': 'HOSTILE_ENTITY', 'range_ft': 5, 'economy': 'ACTION', 'costs': [],
        'parameters': {'typed': {'numbers': {'cl': 15, 'pb': 4, 'attack_bonus': 100, 'save_dc': 100},
            'effects': [{'type': 'attack', 'attack_kind': 'unarmed', 'count': 1, 'on_hit': [
                {'type': 'damage', 'dice': {'count': 1, 'sides': 2, 'bonus': 0 if small else 7}, 'damage_types': ['bludgeoning']},
                *([] if small else [{'type': 'damage', 'flat': 7, 'damage_types': ['force']}])]}],
            'duration': {'kind': 'instant'}, 'riders': []}}}))
    bundle['actor_template']['action_ids'].append(SOURCE)


@pytest.mark.parametrize('option', ['0', '5'])
def test_guard_refuses_spend_outside_one_to_proficiency_bonus(tmp_path, option):
    # The table_fight sheet has Proficiency Bonus 4, so offered spends are 1..4 (see test_guard_offers_spend_on_two_damage).
    svc, table, mid = table_fight(tmp_path, [GUARD], primary='Stamina', prepare=lambda b: attack_bundle(b, small=True))
    turn(table, mid, A)
    send = action_sender(svc, table, mid, SOURCE, ai=False, target_id=D)
    result = send([])
    assert result['status'] == 'REACTION_REQUIRED'
    prompt = result['reaction']
    try:
        refused = send([{**prompt['context'], 'selection': 'USE', 'option_ids': [option]}])
    except CombatServiceError:
        refused = None
    assert refused is None or refused['status'] != 'COMMITTED'
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.engine.state.actors[D].resources['resource:core.stamina'] == 30
    assert loaded.engine.state.actors[D].reaction_available
    assert not [e for e in loaded.engine.events if e.event_type == 'DAMAGE_REDUCTION_APPLIED' and e.source_definition_id == GUARD]
    assert not [r for r in loaded.engine.rolls if r.reason == f'DAMAGE_SOAK:{GUARD}']
