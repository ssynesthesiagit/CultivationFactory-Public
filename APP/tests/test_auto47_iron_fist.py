"""Hundred-Form Combination through actual Attack sequences and later strikes."""
import pytest
from tests.auto_worker1_support import LEFT, RIGHT, act, action_sender, fight, reload, settle, turn
H = 'tianxia.talent.iron_fist.hundred_form_combination_sequence_prereq_flowing_combination'
B = 'tianxia.talent.iron_fist.form_talents_apply_1_form_per_unarmed_strike'
E = 'tianxia.talent.iron_fist.form_talents_apply_1_form_per_unarmed_strike#elbow_in_the_door'
X = 'tianxia.path.body_refining.feature.extra_attack'
TRAIN = 'TAL_IRON_FIST_IRON_FIST_TRAINING'
ACTIVE = 'condition:typed.hundred_form_combination'

def setup(tmp_path, owned=True, extra=True, cl=10):
    return fight(tmp_path, [TRAIN, B, E, *([H] if owned else []), *([X] if extra else [])], cl=cl, left_score=50, prepare=[{'type': 'attack', 'attack_kind': 'unarmed', 'on_hit': [{'type': 'damage', 'flat': 1, 'damage_types': ['bludgeoning'], 'applies_to': 'target'}]}], prepare_attack_bonus=100)

def combo(e):
    return next((c for c in e.state.actors[LEFT].conditions.values() if c.condition_id == ACTIVE), None)

def picker(p):
    source = p['context']['reaction_source_id']
    if source == 'choice:needle.hundred_forms':
        return [B, E]
    if source == 'choice:needle.iron_forms':
        return [p['choice']['options'][0]['id']]
    return [p['choice']['options'][0]['id']]



@pytest.mark.parametrize('owned,extra', [(False, True), (True, False)])
def test_unowned_or_one_attack_never_unlocks_combination(tmp_path, owned, extra):
    c, t, m = setup(tmp_path, owned=owned, extra=extra)
    _, prompts = settle(lambda a: act(t, m, 'Unarmed Strike (Iron Fist)', a, target_id=RIGHT), picker)
    assert combo(reload(c, m)) is None
    assert not any((p['context']['reaction_source_id'] == 'choice:needle.hundred_forms' for p in prompts))

def test_extra_strike_outside_attack_action_does_not_unlock_combination(tmp_path):
    c, t, m = setup(tmp_path)
    prompts = []
    for _ in range(2):
        _, p = settle(lambda a: act(t, m, 'Prepare', a, target_id=RIGHT), picker)
        prompts.extend(p)
    assert combo(reload(c, m)) is None and (not any((p['context']['reaction_source_id'] == 'choice:needle.hundred_forms' for p in prompts)))




def test_defeating_the_last_target_does_not_ask_a_post_terminal_form_choice(tmp_path):
    """Temporary HP absorbs strike one; strike two causes an actual massive-damage defeat."""
    c, t, m = fight(tmp_path, [TRAIN, B, E, H, X], cl=10, left_score=4010, cause_target='SELF', cause=[{'type': 'temp_hp', 'applies_to': 'self', 'flat': 2000}])
    turn(t, m, RIGHT)
    settle(lambda a: act(t, m, 'Cause', a))
    turn(t, m, LEFT)
    _, prompts = settle(lambda a: act(t, m, 'Unarmed Strike (Iron Fist)', a, target_id=RIGHT), picker)
    e = reload(c, m)
    assert not e.state.actors[RIGHT].active
    assert e.state.terminal_result is not None
    assert len([v for v in e.events if v.event_type == 'ATTACK_ROLLED']) == 2
    assert not any((p['context']['reaction_source_id'] == 'choice:needle.hundred_forms' for p in prompts))
    assert combo(e) is None
