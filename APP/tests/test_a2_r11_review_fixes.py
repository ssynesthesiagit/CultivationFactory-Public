"""A2R01H review edges through real table commits and cold replay."""

import pytest
from tests.test_a2_r11_foundations import (
    _fight, _strike, _save, _typed_action, _move_20, _condition,
    DRAGON, DREAM, TYRANT, DRAGON_POOL, TRACE, PULSE, GENERATE_MIRROR_TRACE,
)
from tests.worker2_support import OWNER, FOE, candidate, settle, reload

CUT = 'foundation.dream_mirror_soul_anchor_v0_2B.reflection_cut'


@pytest.mark.parametrize('success_damage', [False, True])
def test_cut_ignores_non_damaging_failed_save(tmp_path, success_damage):
    restraint = _save('Binding Dream', OWNER, dc=100,
        on_fail=[{'type': 'condition', 'condition': 'restrained', 'applies_to': 'target',
                  'duration': 'until_end_of_next_turn'}],
        on_success=[{'type': 'damage', 'flat': 6, 'damage_types': ['FORCE']}] if success_damage else [])
    combat, table, mid = _fight(tmp_path, DREAM, 'Mirror Trace', stage='Refined',
                              held=1, owner_actions=[restraint])
    prompts = settle(table, mid, candidate(combat, mid, 'Binding Dream').candidate_id,
                     choices={'choice:needle.dream_mirror_round_cut': 'force'})
    engine = reload(tmp_path, mid)
    assert engine.state.actors[OWNER].resources[TRACE] == 1
    assert engine.state.actors[FOE].current_hp == engine.state.actors[FOE].maximum_hp
    assert _condition(engine, engine.state.actors[FOE], 'condition:typed.restrained')
    assert not _condition(engine, engine.state.actors[FOE], 'condition:typed.dream_mirror_reflection_counter')
    assert not [p for p in prompts if p['context']['reaction_source_id'] == 'choice:needle.dream_mirror_round_cut']


def _check(name, *, ability='WIS', hazards=(), contest=False):
    action = _typed_action(name, OWNER, [{'type': 'contest_against',
        'actor_check': {'kind': 'check', 'ability': ability, 'hazards': list(hazards)},
        'target_check': ({'kind': 'check', 'ability': 'INT'} if contest else {'kind': 'dc', 'dc': 1})}],
        economy='NONE')
    action['parameters']['free_primary'] = True
    return action


@pytest.mark.parametrize('contest', [False, True])
# The grappled-hazard case generated a pulse only through the stripped
# foundation_combat add-on (reference/addons/combat/ext/foundation_combat.py);
# the no-pressure control stays live.
@pytest.mark.parametrize('hazards,expected', [((), 0)])
def test_strength_check_requires_hostile_body_pressure(tmp_path, contest, hazards, expected, monkeypatch):
    from combat.gate2_rolls import DeterministicRollAuthority
    original = DeterministicRollAuthority.raw_d20
    def succeed(self, **kwargs):
        roll = original(self, **kwargs)
        die = 20 if kwargs['actor_id'] == OWNER else 1
        return roll.model_copy(update={'dice': (die,), 'natural_result': die,
                                       'total': die + roll.modifier})
    monkeypatch.setattr(DeterministicRollAuthority, 'raw_d20', succeed)
    combat, table, mid = _fight(tmp_path, TYRANT, 'Tyrant Form Pulse', held=0,
        owner_actions=[_check('Lift or race', ability='STR', hazards=hazards, contest=contest)])
    settle(table, mid, candidate(combat, mid, 'Lift or race').candidate_id)
    engine = reload(tmp_path, mid)
    assert engine.state.actors[OWNER].resources[PULSE] == expected


