"""Cold menu work bounds and cached/native equivalence without model calls."""
from types import SimpleNamespace

import pytest

from combat import menu_rank
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import Position
from tests.h1_support import ME, FOE, duel, ROOT


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv('CF_EMBED_MENU', '0')
    monkeypatch.setattr(menu_rank, '_CLIENT', SimpleNamespace(
        embed=lambda texts: (_ for _ in ()).throw(AssertionError('No live model')),
        prefetch=lambda *a, **kw: None))


def test_opportunity_distances_scale_with_cells_not_incoming_edges(monkeypatch):
    engine = duel([])
    actor, hostile = engine.state.actors[ME], engine.state.actors[FOE]
    points = [Position(x=3, y=y, z=z) for y in (4, 5, 6) for z in (0, 1)]
    edges = [(a, b) for a in points for b in points if a != b]
    expected = [engine.opportunity_eligible(actor, a, b, reactors=(hostile,)) for a, b in edges]
    calls = []
    original = Gate2Engine._distance_actor_to_actor
    def distance(self, *args, **kwargs):
        calls.append(kwargs.get('actor_position'))
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Gate2Engine, '_distance_actor_to_actor', distance)
    cache = {}
    actual = [engine.opportunity_eligible(actor, a, b, reactors=(hostile,), cache=cache) for a, b in edges]
    assert actual == expected
    # Some actual leave-reach edges also query defensive rules. Count only
    # the footprint distances whose explicit projected position we optimized.
    assert len([p for p in calls if p is not None]) <= len(points)


def test_table_cached_and_fresh_options_equal_across_committed_states(tmp_path):
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService
    from tests.worker2_support import fixture
    combat, table, mid = fixture(tmp_path, [], ask=False, seed='MENUSPEED6-equivalence')
    for _ in range(2):  # the opening state and one committed state
        cached = table.state(mid, compact_moves=True)
        assert cached == table.state(mid, compact_moves=True)
        fresh = TabletopService(CombatService(ROOT, tmp_path), tmp_path).state(mid, compact_moves=True)
        assert cached == fresh
        native = table.state(mid)['menu']
        compact = cached['menu']
        assert compact['actions'] == native['actions']
        # main's route quote carries the known-hazard column as the seventh
        # element; compact reads expose the same row unchanged so the client
        # can warn on it.
        assert {tuple(row) for row in compact['movement_grid']} == {
            (m['destination']['x'], m['destination']['y'], m['destination'].get('z', 0),
             m['cost_ft'], m['movement_mode'], bool(m.get('can_jump_down')),
             bool(m.get('hazard_exposure'))) for m in native['moves']}
        result = table.act(mid, compact['end_turn'], compact['decision_id'], compact['state_version'],
                           cached['last_sequence'], defer_menu=True, source='system:combat.turn')
        assert result['status'] == 'COMMITTED'
