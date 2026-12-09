"""Capped movement is not a Disengage effect; later ordinary steps still provoke."""
import pytest
from combat import typed_executor
from combat.gate2_runtime_models import ActionDefinition, Position
from combat.technique_interception import activation
from combat.gate5_service import CombatService
from tests import test_tabletop_hunt6 as H
from tests.test_lock2_persistence import act
from tests.h1_support import ROOT, duel, ME, FOE

CAPPED_MOVEMENT = 'test:capped-movement'


def test_explicit_zero_distance_disengage_keeps_its_existing_meaning():
    e = duel([])
    actor = e.state.actors[ME]
    action = next(a for a in e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(e, actor, action, None, {}, [], None)
    typed_executor.block_movement(ctx, {'distance_ft': 0, 'no_opportunity_attacks': True})
    assert actor.turn_flags['disengaged'] is True
