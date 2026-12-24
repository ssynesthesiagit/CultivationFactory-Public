"""Metal attack effects and the filings cloud."""
import json
from pathlib import Path

import pytest
from combat.typed_executor import condition_rules
from tests.auto_worker1_support import ALLY, LEFT, RIGHT, fight, act, reload, action_sender
from tests.auto_worker1_support import cell_send, turn
N = 'tianxia.talent.metal.control_magnetism_resonance_arts#meridian_nail'
C = 'tianxia.talent.metal.control_magnetism_resonance_arts#iron_filings_cloud'
POOL = 'resource:core.qi'
ROOT = Path(__file__).resolve().parents[1]
AUTH = json.loads((ROOT / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']

def settle(send, picker=None):
    answers, prompts = ([], [])
    for _ in range(20):
        result = send(answers)
        if result['status'] != 'REACTION_REQUIRED':
            assert result['status'] == 'COMMITTED', result
            return (result, prompts)
        p = result['reaction']
        prompts.append(p)
        choice = p.get('choice') or {}
        ids = [o['id'] for o in choice.get('options', [])]
        chosen = picker(p) if picker else ids[:max(1, choice.get('minimum', 1))]
        decline = not chosen and choice.get('allow_decline', True)
        answers.append({**p['context'], 'selection': 'DECLINE' if decline else 'USE', 'option_ids': [] if chosen is True else chosen})
    raise AssertionError('too many choices')

@pytest.mark.parametrize('ai', [False, True])
def test_meridian_choice_occurs_on_actual_hit_and_expires(tmp_path, ai):
    c, t, m = fight(tmp_path, [N], left_attack_bonus=100)
    settle(action_sender(c, t, m, 'Meridian Nail', ai=ai, target_id=RIGHT),
           lambda p: [p['choice']['options'][0]['id']])
    e = reload(c, m)
    assert e._effective_speed(e.state.actors[RIGHT]) == 0
    if ai:
        c.set_controller_mode(m, actor_id=LEFT, controller_mode='MANUAL')
    turn(t, m, RIGHT)
    turn(t, m, LEFT)
    e = reload(c, m)
    assert e._effective_speed(e.state.actors[RIGHT]) == 0

@pytest.mark.parametrize('success', [False, True])
def test_filings_cloud_strikes_an_enemy_that_starts_its_turn_inside(tmp_path, success):
    """Bible 46_metal.md:65: enemies entering or starting their turn in the cloud save against 3d8 Slashing (half on a
    success) and have their Speed halved. The caster and an ally inside it are never touched."""
    positions = {LEFT: {'x': 3, 'y': 6}, ALLY: {'x': 4, 'y': 6}, RIGHT: {'x': 6, 'y': 6}}
    c, t, m = fight(tmp_path, [C], ally=[], positions=positions, left_save_dc=-100 if success else 100)
    before = {aid: reload(c, m).state.actors[aid].current_hp for aid in (LEFT, ALLY, RIGHT)}
    settle(cell_send(t, m, 'Iron Filings Cloud', (4, 6)))
    e = reload(c, m)
    assert not [v for v in e.events if v.event_type == 'SAVE_ROLLED']
    assert e.state.actors[LEFT].resources[POOL] == 98
    turn(t, m, RIGHT)
    e = reload(c, m)
    (save,) = [v for v in e.events if v.event_type == 'SAVE_ROLLED']
    assert (save.actor_id, save.payload['success']) == (RIGHT, success)
    total = [v for v in e.events if v.event_type == 'DAMAGE_ROLLED'][-1].payload['total']
    assert e.state.actors[RIGHT].current_hp == before[RIGHT] - (total // 2 if success else total)
    assert e._effective_speed(e.state.actors[RIGHT]) == 15
    assert [e.state.actors[aid].current_hp for aid in (LEFT, ALLY)] == [before[LEFT], before[ALLY]]


def test_needle_flick_no_activity_does_not_penalize_unrelated_checks(tmp_path):
    c, t, m = fight(tmp_path, ['TAL_METAL_NEEDLE_FLICK'], left_attack_bonus=100)
    settle(lambda a: act(t, m, 'Needle Flick', a, target_id=RIGHT))
    e = reload(c, m)
    assert not any((r.get('check_mode') or r.get('concentration_mode') for r in condition_rules(e.state.actors[RIGHT])))

def _damage_rows(node):
    if isinstance(node, dict):
        if node.get('type') == 'damage':
            yield node
        for value in node.values():
            yield from _damage_rows(value)
    elif isinstance(node, list):
        for value in node:
            yield from _damage_rows(value)


def test_meridian_nail_prints_three_d8_plus_key_modifier():
    """The printed hit the Metal talent promises: `3d8 + key mod` Piercing (bible 46_metal.md line 66).

    The engine test above only watches the seal choices, so a silent edit to the damage
    (or to the key-ability bonus) would have changed the attack without any test saying so.
    """
    hits = list(_damage_rows({'e': AUTH[N]['effects']}))
    hit, pulled_out = hits  # pulling the nail out costs 1d8
    assert pulled_out['applies_to'] == 'self' and pulled_out['dice']['sides'] == 8
    assert hit['dice']['count'] == 3 and hit['dice']['sides'] == 8
    assert hit['dice']['bonus_formula'] == 'key_ability_modifier'
    assert hit['damage_types'] == ['piercing']


def test_iron_filings_cloud_prints_three_d8_slashing_in_a_fifteen_foot_aspect():
    """`3d8` Slashing, 15-ft radius, 60 ft (bible 46_metal.md line 65)."""
    cloud = AUTH[C]
    assert cloud['area']['shape'] == 'sphere' and cloud['area']['size_ft'] == 15
    assert cloud['area']['centered_on_self'] is False and cloud['range'] == {'kind': 'feet', 'feet': 60}
    (damage,) = list(_damage_rows(cloud['effects']))
    assert damage['damage_types'] == ['slashing']
    assert damage['dice']['count'] == 3 and damage['dice']['sides'] == 8
