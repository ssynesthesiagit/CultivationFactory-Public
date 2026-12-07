"""Stamina Guard's spend is one to Proficiency Bonus; an answer outside that is refused with nothing spent."""
import pytest
from combat.gate5_service import CombatService, CombatServiceError
from tests.h1_support import ROOT
from tests.hunt24_support import table_fight, A, D
from tests.hunt23_support import action_sender, turn
from tests.test_hunt24_reduction import attack_bundle, GUARD, SOURCE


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
