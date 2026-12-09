import pytest

from combat.directional_cover import crossed_edges, cover_bonus
from combat.gate2_runtime_models import Position
from tests.dark_duel_support import _engine, ME
from tests.h1_support import FOE as H1_FOE
from tests.dark_duel_support import intent


@pytest.mark.parametrize("start,end,edge", [((0, 0), (1, 0), "W"), ((1, 0), (0, 0), "E"),
    ((0, 0), (0, 1), "N"), ((0, 1), (0, 0), "S")])
def test_cardinal_entry_edges(start, end, edge):
    assert crossed_edges(start, end)[-1] == {"cell": list(end), "edge": edge, "direction": "enter"}


def test_vertex_crossing_two_edges_without_grazed_squares():
    rows = crossed_edges((0, 0), (1, 1))
    assert {r["edge"] for r in rows if r["direction"] == "enter"} == {"N", "W"}
    assert {tuple(r["cell"]) for r in rows} == {(0, 0), (1, 1)}
    assert crossed_edges((1, 1), (1, 1)) == []


