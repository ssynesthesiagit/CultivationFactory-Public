# Cut from APP/tests/test_lock11_flight_review.py by ENGINEIN1AF1: these tests use combat.ext modules archived to reference/addons/combat/ext. Not collected by APP.
"""Round-11 flight review regressions, including actual Table transport."""
import pytest

from combat import falling, flight
from combat.ext import granted_moves, rider_step
from combat.gate2_runtime_models import ActionDefinition, Position
from combat.gate5_service import CombatService
from combat.typed_executor import Context
from tests.h1_support import ROOT, ME, duel, script
from tests import lock8_support as S
from tests.test_lock_choices import install
from tests.test_lock10_falling import prone
from tests.test_lock10_flight_movement import grant, request
from tests.test_tabletop_hunt6 import table_fight, on_hold, HOLD, LEFT
from tests.test_lock2_persistence import act
from tests.r10_fixup_support import cast_sender, answer


def test_ground_level_fly_grant_adapter_commits_and_reloads(monkeypatch, tmp_path):
    combat, table, mid = table_fight(tmp_path, [])
    def move(engine):
        a = engine.state.actors[LEFT]
        grant(engine, a)
        destination = Position(x=2, y=4)
        engine.grid.base_movement_cost[(2, 4)] = 2
        before = a.movement_remaining_ft
        _, route, cost = next(row for row in granted_moves.destinations(engine, a, 5, lambda p: p == destination))
        assert route.mode == 'fly' and cost == 5
        assert granted_moves.commit(engine, a, route, 'test:grant', budget_ft=5) == 5
        assert a.movement_remaining_ft == before
    on_hold(monkeypatch, move)
    assert act(table, mid, HOLD)['status'] == 'COMMITTED'
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.engine.state.actors[LEFT].position == Position(x=2, y=4)
    event = next(ev for ev in loaded.engine.events if ev.event_type == 'MOVEMENT_COMMITTED' and ev.source_definition_id == 'test:grant')
    assert event.payload['movement_mode'] == 'fly' and event.payload['granted_cost_ft'] == 5
    assert loaded.verify()['status'] == loaded.mechanical.replay()['status'] == 'PASS'
