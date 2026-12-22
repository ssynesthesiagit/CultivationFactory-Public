"""Printed Iron Fist second-pass mechanics through table intents and cold replay."""
import pytest

from combat.typed_executor import bears_mark
from tests.auto_worker1_support import LEFT, RIGHT, ALLY, fight, act, action_sender, reload, settle, turn

TRAIN = 'TAL_IRON_FIST_IRON_FIST_TRAINING'
SWEEP = 'tianxia.talent.iron_fist.form_talents_apply_1_form_per_unarmed_strike#sweeping_kick'
WAR = 'TAL_IRON_FIST_THOUSAND_HAND_WAR_BODY'
PALM = 'tianxia.talent.iron_fist.sovereign_empty_hand_techniques#palm_that_moves_the_empty_bell'
FOCUS = 'resource:core.martial_focus'
OPEN = {'type': 'mark', 'mark': 'Opened', 'duration': {'kind': 'one_minute'}, 'applies_to': 'target'}
BURDEN = 'condition:typed.standing_burden'


def pick(prompt):
    source = prompt['context']['reaction_source_id']
    ids = [o['id'] for o in prompt['choice']['options']]
    if source == 'choice:needle.directed_movement':
        return ['south']
    if source == 'choice:needle.flowing_combination':
        return ['Shove: Prone']
    if source == 'choice:needle.iron_fist_step':
        return ['cell:3,7'] if 'cell:3,7' in ids else []
    if 'movement' in source or 'rider_step' in source:
        return []
    return ids[:max(1, prompt['choice'].get('minimum', 1))]


# Gone with STRIPALL (reference/addons/combat/ext/iron_fist_riders.py):
# - test_sweeping_kick_damages_and_charges_actual_standing_only_if_preopened
#   (the iron_sweeping_kick effect: bonus damage plus the standing_burden
#   charge only on a pre-Opened target -- its damage/minimum/modifier
#   companions below went with it for the same reason)
# The two remaining Sweeping-Kick tests assert live Shove behaviour only
# (other options and a successful save stay untouched) and stay.
# test_falling_leaf_secondary_targets_use_printed_origin_and_ai_enemy_side
# stays: main repointed it at choice:needle.beauty_targets, the live
# extra_targets typed seam for tianxia.talent.iron_fist.falling_leaf_sweep_form_prereq_sweeping_kick, not the
# stripped add-on.


@pytest.mark.parametrize('kind', ['Grapple', 'Shove: Push 5 ft'])
def test_sweeping_kick_never_adds_prone_damage_to_other_options(tmp_path, kind):
    c, t, m = fight(tmp_path, [TRAIN, SWEEP], left_score=50, prepare=[OPEN])
    settle(lambda a: act(t, m, 'Prepare', a, target_id=RIGHT), pick)
    e = reload(c, m)
    label = kind + ' + Sweeping Kick' if any(a.display_name == kind + ' + Sweeping Kick'
                 for a in e.action_catalog.values()) else kind
    settle(lambda a: act(t, m, label, a, target_id=RIGHT), pick)
    target = reload(c, m).state.actors[RIGHT]
    assert target.current_hp == 1000
    assert not any(x.condition_id == BURDEN for x in target.conditions.values())


def test_sweeping_kick_successful_save_does_nothing(tmp_path):
    c, t, m = fight(tmp_path, [TRAIN, SWEEP], right_score=100)
    settle(lambda a: act(t, m, 'Shove: Prone', a, target_id=RIGHT), pick)
    target = reload(c, m).state.actors[RIGHT]
    assert target.current_hp == 1000
    assert not any(x.condition_id in (BURDEN, 'condition:typed.prone') for x in target.conditions.values())


@pytest.mark.parametrize('ai', [False, True])
@pytest.mark.parametrize('failed', [False, True])
def test_thousand_hand_strikes_every_other_creature_in_its_emanation(tmp_path, ai, failed):
    c, t, m = fight(tmp_path, [TRAIN, WAR], left_score=50, right_score=14 if failed else 100, ally=[],
                    positions={LEFT: {'x': 3, 'y': 6}, RIGHT: {'x': 4, 'y': 6}, ALLY: {'x': 2, 'y': 6}})
    settle(action_sender(c, t, m, 'Thousand-Hand War Body', ai=ai), pick)
    e = reload(c, m)
    foe = e.state.actors[RIGHT]
    assert foe.current_hp < 1000 and e.state.actors[ALLY].current_hp < 1000
    assert e.state.actors[LEFT].current_hp == 1000
    assert bears_mark(foe, LEFT, 'Opened') == failed
    assert foe.position.x == (6 if failed else 4)
    assert e.state.actors[LEFT].resources[FOCUS] == 0


@pytest.mark.parametrize('ai', [False, True])
def test_falling_leaf_secondary_targets_use_printed_origin_and_ai_enemy_side(tmp_path, ai):
    leaf = 'tianxia.talent.iron_fist.falling_leaf_sweep_form_prereq_sweeping_kick'
    witness = 'actor:factory.auto111-witness'
    c, t, m = fight(tmp_path, [TRAIN, leaf], left_score=50, prepare=[OPEN] if ai else [], ally=[],
                    extra_witness=True, witness_team='team:opponents',
                    positions={LEFT: {'x': 1, 'y': 6}, RIGHT: {'x': 2, 'y': 6}, ALLY: {'x': 1, 'y': 7}})
    # Witness's shared fixture square (3,5) lies within five feet of the
    # primary target; the allied user is also within that printed radius.
    if ai:
        settle(lambda a: act(t, m, 'Prepare', a, target_id=RIGHT), pick)
    def sweep_pick(p):
        if p['context']['reaction_source_id'] == 'choice:needle.beauty_targets':
            return [witness]
        return pick(p)
    settle(action_sender(c, t, m, 'Shove: Prone', ai=ai, target_id=RIGHT), sweep_pick)
    e = reload(c, m)
    assert any(x.condition_id.endswith('.prone') for x in e.state.actors[witness].conditions.values())
    for friend in (LEFT, ALLY):
        assert not any(x.condition_id.endswith('.prone') for x in e.state.actors[friend].conditions.values())
    saves = [v for v in e.events if v.event_type == 'SAVE_ROLLED' and v.actor_id == witness]
    assert len(saves) == 1


def test_long_rest_techniques_cannot_repeat_in_the_same_fight_after_focus_returns(tmp_path):
    talent, label = PALM, 'Palm That Moves the Empty Bell'
    c, t, m = fight(tmp_path, [TRAIN, talent], left_score=50,
                    prepare_target='SELF', prepare=[{'type': 'gain_resource', 'resource_id': FOCUS, 'flat': 1, 'applies_to': 'self'}])
    settle(lambda a: act(t, m, label, a, target_id=RIGHT), pick)
    settle(lambda a: act(t, m, 'Prepare', a), pick)
    turn(t, m, RIGHT)
    turn(t, m, LEFT)
    e = reload(c, m)
    assert e.state.actors[LEFT].resources[FOCUS] == 1
    assert not any(c.display_name == label for c in e.legal_candidates())
