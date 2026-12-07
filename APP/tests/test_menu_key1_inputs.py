"""The saved-state menu cache is keyed on what the generator actually reads.

A recorded change that touches none of those inputs (a roll advancing
``roll_counter`` -- generation rolls no dice) must keep the cached menu with zero
generator runs; a change to a creature row the generator reads must rebuild it
and give exactly a fresh build. On the whole-state key this file replaced, the
roll assertion fails: the key went missing and the generator ran again.
"""
import socket
from types import SimpleNamespace

import pytest

from combat import menu_rank
from combat.gate2_runtime_models import Position
from combat.gate4_engine import Gate4ControllerEngine
from tests.worker2_support import FOE, fixture


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(menu_rank, '_CLIENT', SimpleNamespace(
        embed=lambda texts: [[1.0, 0.0] for _ in texts], prefetch=lambda *a, **kw: None))

    def denied(*a, **kw):
        raise AssertionError('No live model or socket in menu-key regressions')
    monkeypatch.setattr(socket.socket, 'connect', denied)


def _counted_generations(monkeypatch):
    calls = []
    native = Gate4ControllerEngine.legal_candidates

    def counted(engine):
        calls.append(1)
        return native(engine)
    monkeypatch.setattr(Gate4ControllerEngine, 'legal_candidates', counted)
    return calls


def test_roll_that_touches_no_menu_input_keeps_the_menu(tmp_path, monkeypatch):
    combat, _table, mid = fixture(tmp_path, [], ask=False, seed='MENUKEY1-ROLL')
    calls = _counted_generations(monkeypatch)
    session = combat._load_session(mid)
    first = combat._legal_candidates(session)
    assert first and len(calls) == 1

    # A recorded roll advances roll_counter (gate2_engine._record_roll) and
    # nothing the generator reads: no dice are rolled during generation.
    session.engine.state.roll_counter += 1
    again = combat._legal_candidates(session)
    assert again == first
    assert len(calls) == 1, 'menu rebuilt although nothing it reads changed'


def test_creature_row_change_rebuilds_the_fresh_menu(tmp_path, monkeypatch):
    combat, _table, mid = fixture(tmp_path, [], ask=False, seed='MENUKEY1-ROW')
    calls = _counted_generations(monkeypatch)
    session = combat._load_session(mid)
    combat._legal_candidates(session)
    assert len(calls) == 1

    foe = session.engine.state.actors[FOE]
    foe.position = Position(x=foe.position.x + 1, y=foe.position.y, z=foe.position.z)
    rebuilt = combat._legal_candidates(session)
    assert len(calls) == 2, 'menu served from cache although a creature row changed'

    combat._derived.clear()
    fresh = combat._legal_candidates(session)
    assert [c.model_dump(mode='json') for c in rebuilt] == [c.model_dump(mode='json') for c in fresh]
