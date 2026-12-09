"""Review regressions through persisted service transactions and cold reload."""
import copy
import json
from pathlib import Path
import pytest
from tests.auto_worker1_support import LEFT, RIGHT, fight, reload, action_sender
from tests.void_support import settle, turn
from tests.test_a2_void import SHELL, PURCHASE, SOVEREIGN, attack, accurate, pressure, landing
from tests.h1_support import ROOT


def sovereign_fight(tmp_path, **kwargs):
    supplied_edit = kwargs.pop('bundle_edit', None)
    def edit(bundle):
        for action in bundle['action_catalog']:
            if action['display_name'] == 'Cause':
                action['parameters']['typed']['numbers']['attack_bonus'] = -100
        if supplied_edit:
            supplied_edit(bundle)
    c, t, m = fight(tmp_path, [SOVEREIGN], prepare=[
        {'type': 'condition', 'condition': 'hollowed', 'applies_to': 'target', 'duration': 'one_minute'}],
        cause=attack('weapon'), right_score=1, bundle_edit=edit, **kwargs)
    settle(action_sender(c, t, m, 'Prepare', target_id=RIGHT))
    settle(action_sender(c, t, m, 'Void-Sovereign Incarnation'))
    turn(t, m, RIGHT)
    return c, t, m


def test_paid_miss_cannot_use_only_resonance(tmp_path):
    def resources(bundle):
        if bundle['actor_id'] == LEFT:
            bundle['actor_template']['resources'].append(
                {'resource_id': 'resource:core.resonance', 'initial': 7, 'maximum': 7})
    c, t, m = sovereign_fight(tmp_path, bundle_edit=resources,
        extra_actions=[('Drain CP', {'effects': [
            {'type': 'spend_resource', 'resource_id': 'resource:core.qi', 'flat': 100}]})])
    turn(t, m, LEFT)
    settle(action_sender(c, t, m, 'Drain CP'))
    turn(t, m, RIGHT)
    settle(action_sender(c, t, m, 'Cause', target_id=LEFT), lambda p: landing(p, 2, 6))
    before = reload(c, m).state.actors[LEFT].model_dump(mode='json')
    _, prompts = settle(action_sender(c, t, m, 'Cause', target_id=LEFT))
    after = reload(c, m).state.actors[LEFT]
    assert not any(p['context']['reaction_source_id'].endswith('void_sovereign_step') for p in prompts)
    assert after.resources['resource:core.qi'] == 0
    assert after.resources['resource:core.resonance'] == 7
    assert after.position.model_dump(mode='json') == before['position']








