"""Mud-Lotus Refined Lotus Recovery: +PB Temporary Hit Points on one paid Lotus-Root Recovery.
Also: foundations3 boons aimed at an ally grant that ally, and Heartfire Surge's chosen Advantage kind."""
import pytest

from tests.foundation_table_support import setup, use
from tests.worker2_support import OWNER, ALLY, FOE, turn, reload


@pytest.mark.parametrize('kind,name,tag,amount', [
    ('mirror', 'Still Lake Breath', 'frightened', 6),
    ('lotus', 'Lotus-Root Recovery', 'poisoned', 10),  # PB more: at CL 10 the Refined recovery is owned
])
def test_foundation_boon_on_an_ally_grants_the_ally_not_the_caster(tmp_path, kind, name, tag, amount):
    combat, table, mid = setup(tmp_path, kind, initial=1)
    turn(table, mid, OWNER)
    use(combat, table, mid, name, ALLY)
    engine = reload(tmp_path, mid)
    ally, owner = engine.state.actors[ALLY], engine.state.actors[OWNER]
    assert ally.temporary_hp == amount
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
    combat, table, mid = setup(tmp_path, 'bitter', initial=1)
    turn(table, mid, OWNER)
    use(combat, table, mid, 'Heartfire Surge: Advantage on your next saving throw')
    engine = reload(tmp_path, mid)
    owner = engine.state.actors[OWNER]
    assert owner.temporary_hp == 10
    assert not [m for m in owner.modifiers.values() if m.target_field == 'attack_mode']
    grants = [c for c in owner.conditions.values() if c.condition_id == 'condition:typed.save_against']
    assert grants and grants[0].data['rule']['save_against']['mode'] == 'ADVANTAGE'
    assert grants[0].data['rule']['save_against']['abilities'] == ['STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA']
    # Roll a save: the stored grant must be read by the save itself (combat/ext/save_against.py
    # skips a grant naming neither an effect nor an ability) and spent as the printed "next" save.
    from combat import typed_executor
    foe = engine.state.actors[FOE]
    action = next(iter(engine.action_catalog.values()))
    ctx = typed_executor.Context(engine, foe, action, None, {"numbers": {"pb": 4, "save_dc": 15}}, [owner], owner, {})
    typed_executor.block_save(ctx, {"type": "save", "ability": "wis", "on_fail": [
        {"type": "condition", "condition": "frightened", "applies_to": "target"}], "on_success": []})
    rolled = next(e for e in reversed(engine.events) if e.event_type == "SAVE_ROLLED")
    assert rolled.payload["mode"] == "ADVANTAGE"
    assert not [c for c in owner.conditions.values() if c.condition_id == 'condition:typed.save_against']


def test_heartfire_surge_check_choice_grants_check_advantage_only(tmp_path):
    owner = _surge(tmp_path, 'Advantage on your next ability check')
    assert owner.temporary_hp == 10
    assert not [m for m in owner.modifiers.values() if m.target_field == 'attack_mode']
    grants = [c for c in owner.conditions.values() if c.condition_id == 'condition:typed.check_mode']
    assert grants and grants[0].data['rule']['check_mode'] == {'ALL': 'ADVANTAGE'}
    assert not [c for c in owner.conditions.values() if c.condition_id == 'condition:typed.save_against']
