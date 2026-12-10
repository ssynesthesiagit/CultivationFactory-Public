"""Mud-Lotus Refined Lotus Recovery: +PB Temporary Hit Points on one paid Lotus-Root Recovery.
Also: foundations3 boons aimed at an ally grant that ally, and Heartfire Surge's chosen Advantage kind."""
import pytest

from tests.foundation_table_support import setup, use, pool
from tests.worker2_support import OWNER, ALLY, turn, reload

EXPRESSION = 'Foundation expression: Refined — Lotus Recovery'


def _recover(tmp_path, stage, *, choose):
    combat, table, mid = setup(tmp_path, 'lotus', initial=1, stage=stage)
    turn(table, mid, OWNER)
    if choose:
        use(combat, table, mid, EXPRESSION, OWNER)
    use(combat, table, mid, 'Lotus-Root Recovery', ALLY)
    return reload(tmp_path, mid)


def test_refined_expression_adds_proficiency_bonus_to_the_temporary_hit_points(tmp_path):
    engine = _recover(tmp_path, 'Refined', choose=True)
    assert engine.state.actors[ALLY].temporary_hp == 10
    assert engine.state.actors[OWNER].resources[pool('lotus')] == 0


def test_unchosen_expression_changes_nothing(tmp_path):
    engine = _recover(tmp_path, 'Refined', choose=False)
    assert engine.state.actors[ALLY].temporary_hp == 6


def test_awakened_foundation_has_no_refined_bonus(tmp_path):
    engine = _recover(tmp_path, 'Awakened', choose=False)
    assert engine.state.actors[ALLY].temporary_hp == 6


@pytest.mark.parametrize('kind,name,tag', [
    ('mirror', 'Still Lake Breath', 'frightened'),
    ('lotus', 'Lotus-Root Recovery', 'poisoned'),
])
def test_foundation_boon_on_an_ally_grants_the_ally_not_the_caster(tmp_path, kind, name, tag):
    combat, table, mid = setup(tmp_path, kind, initial=1)
    turn(table, mid, OWNER)
    use(combat, table, mid, name, ALLY)
    engine = reload(tmp_path, mid)
    ally, owner = engine.state.actors[ALLY], engine.state.actors[OWNER]
    assert ally.temporary_hp == 6
    assert owner.temporary_hp == 0
    grants = [c for c in ally.conditions.values() if c.condition_id == 'condition:typed.save_against']
    assert grants and grants[0].data['rule']['save_against']['mode'] == 'ADVANTAGE'
    assert tag in grants[0].data['rule']['save_against']['against']
    assert not [c for c in owner.conditions.values() if c.condition_id == 'condition:typed.save_against']


def _surge(tmp_path, label):
    combat, table, mid = setup(tmp_path, 'bitter', initial=1)
    turn(table, mid, OWNER)
    use(combat, table, mid, 'Heartfire Surge: ' + label)
    return reload(tmp_path, mid).state.actors[OWNER]


def test_heartfire_surge_attack_choice_grants_attack_advantage_only(tmp_path):
    owner = _surge(tmp_path, 'Advantage on your next attack roll')
    assert owner.temporary_hp == 10
    assert any(m.target_field == 'attack_mode' and m.value == 'ADVANTAGE' for m in owner.modifiers.values())
    assert not [c for c in owner.conditions.values() if c.condition_id == 'condition:typed.save_against']


def test_heartfire_surge_save_choice_grants_save_advantage_only(tmp_path):
    owner = _surge(tmp_path, 'Advantage on your next saving throw')
    assert owner.temporary_hp == 10
    assert not [m for m in owner.modifiers.values() if m.target_field == 'attack_mode']
    grants = [c for c in owner.conditions.values() if c.condition_id == 'condition:typed.save_against']
    assert grants and grants[0].data['rule']['save_against']['mode'] == 'ADVANTAGE'


def test_heartfire_surge_check_choice_grants_check_advantage_only(tmp_path):
    owner = _surge(tmp_path, 'Advantage on your next ability check')
    assert owner.temporary_hp == 10
    assert not [m for m in owner.modifiers.values() if m.target_field == 'attack_mode']
    grants = [c for c in owner.conditions.values() if c.condition_id == 'condition:typed.check_mode']
    assert grants and grants[0].data['rule']['check_mode'] == {'ALL': 'ADVANTAGE'}
    assert not [c for c in owner.conditions.values() if c.condition_id == 'condition:typed.save_against']
