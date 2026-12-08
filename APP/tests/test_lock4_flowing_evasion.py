"""Seven R11 strict-xfail contracts ported from round18, now required to pass.

The old blocker-characterization tests asserted unchanged damage; those are not
acceptance criteria. These tests preserve the real compiled Dao/seeds/defenses.
"""
from pathlib import Path
import json
import zipfile
from dataclasses import FrozenInstanceError

import pytest

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = 'actor:factory.r11'
ATTACKER = 'actor:factory.r11.attacker'
FLOWING = 'tianxia.subpath.qi.abyssal_depths_cultivator.feature.flowing_evasion'


def sheet(owns=True):
    return {**SHEET, 'identity': {**SHEET['identity'], 'cultivation_level': 20},
        'ability_scores_and_statistics': {**SHEET['ability_scores_and_statistics'], 'technique_save_dc': 50},
        'spheres_and_talents': {}, 'path_and_subpath': {'path_feature_record_ids': [FLOWING] if owns else []}}


def fight(*, owns=True, defense=None, seed='R11-FLOWING'):
    attacker = {**sheet(False), 'equipment': [{'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.dao'}]}}]}
    engine = Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=(compile_character(sheet(owns), actor_id=ME),
        compile_character(attacker, actor_id=ATTACKER)), roster_setup={'primary_actor_ids': [ME, ATTACKER],
        'team_by_actor': {ME: 'a', ATTACKER: 'b'},
        'starting_positions': {ME: {'x': 3, 'y': 6}, ATTACKER: {'x': 4, 'y': 6}}})
    engine.typed_control_modes = {ME: 'LOCAL_AUTO', ATTACKER: 'LOCAL_AUTO'}
    engine.state.current_slot_index = engine.state.initiative_order.index(ATTACKER)
    engine.state.current_actor_id = ATTACKER
    engine._system_start_turn()
    defender = engine.state.actors[ME]
    defender.maximum_hp = defender.current_hp = 1000
    defender.armor_class = -100
    if defense:
        engine._add_modifier(defender, 'r11-defense-fixture', 'damage_' + defense,
            'SET', 'SLASHING', 'SELF', expires_on='START_OF_SELF_NEXT_TURN')
    return engine


def attack(engine):
    candidate = next(c for c in engine.legal_candidates() if c.display_name.startswith('Dao') and c.target_ids == (ME,))
    return engine.execute_intent(ActionIntent(intent_id='r11-flowing-attack', decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id, state_version=candidate.state_version, actor_id=ATTACKER,
        target_ids=candidate.target_ids, destination=candidate.destination))


@pytest.mark.parametrize('defense,seed', [
    (None, 'R11-FLOWING'), ('resistance', 'R11-FLOWING'), ('vulnerability', 'R11-FLOWING'),
    ('immunity', 'R11-FLOWING'), (None, 'R11-FLOWING-21'),
    ('resistance', 'R11-FLOWING-21'), ('vulnerability', 'R11-FLOWING-21')])
def test_flowing_evasion_halves_only_positive_post_defense_attack_damage(defense, seed):
    engine, control = fight(defense=defense, seed=seed), fight(owns=False, defense=defense, seed=seed)
    before_qi = engine.state.actors[ME].resources['resource:core.qi']
    attack(engine)
    attack(control)
    roll = next(e for e in engine.events if e.event_type == 'ATTACK_ROLLED')
    control_roll = next(e for e in control.events if e.event_type == 'ATTACK_ROLLED')
    assert roll.payload == control_roll.payload
    assert (roll.payload['natural_result'] == 20) == seed.endswith('-21')
    packet = next(e for e in engine.events if e.event_type == 'DAMAGE_COMMITTED' and ME in e.target_ids)
    original = next(e for e in control.events if e.event_type == 'DAMAGE_COMMITTED' and ME in e.target_ids)
    assert packet.payload['rolled_or_pending_damage'] == original.payload['rolled_or_pending_damage']
    pending = original.payload['reduced_to']
    assert packet.payload['reduced_to'] == pending // 2
    assert before_qi - engine.state.actors[ME].resources['resource:core.qi'] == (2 if pending else 0)


def test_owning_defender_does_not_evade_hazard_or_unrelated_packet():
    engine = fight()
    actor = engine.state.actors[ME]
    before = actor.resources['resource:core.qi']
    engine._commit_damage(actor, 10, 'FIRE', 'test:hazard', ATTACKER, None, reaction_depth=0)
    assert actor.resources['resource:core.qi'] == before
    assert not any(e.event_type == 'REACTION_RESOLVED' and e.source_definition_id == FLOWING for e in engine.events)


