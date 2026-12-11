"""Ground-compatible altitude, range, sight and volumetric occupancy."""
import pytest

from combat.footprints import ActorFootprintDefinition
from combat.gate2_grid import SquareGrid
from combat.gate2_runtime_models import Position, RuntimeObjectState
from combat.space import volume
from tests.h1_support import ME, FOE, duel


def grid(kind="BLOCKED", **region):
    return SquareGrid({"width_squares": 8, "height_squares": 8, "square_size_ft": 5,
        "starting_positions": {}, "terrain_regions": [{"terrain_type": kind, "cells": [{"x": 3, "y": 3}],
                                                       "movement_cost": 1, **region}]})


def test_missing_altitude_and_object_height_preserve_old_serialization():
    old = {"x": 1, "y": 2}
    assert Position.model_validate(old).z == 0
    assert Position.model_validate(old).model_dump(mode="json") == old
    assert Position(x=1, y=2, z=3).model_dump(mode="json") == {**old, "z": 3}
    obj = RuntimeObjectState(object_id="test:object", object_kind="box", position=Position(**old), unattended=True, flammable=False)
    assert "height_ft" not in obj.model_dump(mode="json")
    assert "z" not in obj.model_dump(mode="json")["position"]
    with pytest.raises(ValueError):
        Position(x=0, y=0, z=-1)


def test_three_dimensional_chebyshev_distance():
    g = grid()
    assert g.distance_ft(Position(x=0, y=0), Position(x=1, y=1, z=2)) == 10
    assert g.distance_between_cell_sets_ft([(0, 0, 1)], [(1, 1, 3)]) == 10
    e = duel([])
    actor, target = e.state.actors[ME], e.state.actors[FOE]
    target.position = actor.position.model_copy(update={"z": 2})
    assert e._distance_actor_to_actor(actor, target) == 10
    assert e._distance_actor_to_cell(actor, target.position) == 10


@pytest.mark.parametrize("kind", ["BLOCKED", "SIGHT_BLOCKED"])
def test_default_wall_is_unlimited_but_explicit_height_can_be_seen_over(kind):
    low, high = Position(x=2, y=3), Position(x=4, y=3)
    assert not grid(kind).line_of_sight(low, high)
    start, end = low.model_copy(update={"z": 4}), high.model_copy(update={"z": 4})
    assert not grid(kind).line_of_sight(start, end)
    assert grid(kind, height_ft=10).line_of_sight(start, end)
    assert not grid(kind, height_ft=10).line_of_sight(low, high)


def test_cover_height_and_vertical_diagonal_side_collision():
    start, end = Position(x=2, y=3, z=3), Position(x=4, y=3, z=3)
    assert grid("SIMPLE_COVER").cover_bonus(start, end) == 2
    assert grid("SIMPLE_COVER", height_ft=10).cover_bonus(start, end) == 0
    g = grid(height_ft=5)
    assert g.volume_legal(Position(x=3, y=3, z=1))
    # Crossing diagonally up must not clip the blocked lower side square.
    assert not g.volume_step_legal(Position(x=2, y=3), Position(x=3, y=3, z=1))
    assert g.volume_step_legal(Position(x=2, y=3, z=1), Position(x=3, y=3, z=2))


def test_same_square_different_altitudes_are_distinct_occupied_volumes():
    e = duel([])
    actor, target = e.state.actors[ME], e.state.actors[FOE]
    target.position = actor.position.model_copy(update={"z": 1})
    assert not set(e._actor_volume(actor)) & set(e._actor_volume(target))
    assert not e._vertical_overlap(actor, target)
    e._assert_invariants()
    target.position = actor.position
    with pytest.raises(ValueError, match="occupied footprint"):
        e._assert_invariants()


def _cell_set_distance_reference(engine, actor, cell, anchor=None):
    """The pre-change computation: minimum over the built occupied cell set."""
    cells = engine._actor_volume if (anchor or actor.position).z or cell.z else engine._actor_cells
    return engine.grid.distance_between_cell_sets_ft(cells(actor, anchor), (cell,))


@pytest.mark.parametrize("relative_cells", [
    ((0, 0),),
    ((0, 0), (1, 0), (0, 1), (1, 1)),
    ((0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1)),
    ((0, 0), (1, 0), (0, 1)),
    ((0, 0), (1, 0), (2, 0), (0, 1), (2, 1)),
    ((0, 0), (0, 1), (1, 0), (1, 1), (1, 2), (2, 1)),
])
def test_distance_actor_to_cell_matches_occupied_cells_for_every_shape(relative_cells):
    e = duel([])
    actor = e.state.actors[ME]
    e.actor_footprints[ME] = ActorFootprintDefinition(
        footprint_id="footprint:test.distance.shape",
        source_definition_id="test:distance.shape",
        width_cells=1 + max(x for x, _ in relative_cells),
        height_cells=1 + max(y for _, y in relative_cells),
        occupied_relative_cells=tuple(Position(x=x, y=y) for x, y in relative_cells))
    for anchor in (Position(x=2, y=2), Position(x=2, y=2, z=1)):
        actor.position = anchor
        for x in range(7):
            for y in range(7):
                for z in (0, 1, 4):
                    target = Position(x=x, y=y, z=z)
                    assert e._distance_actor_to_cell(actor, target) == \
                        _cell_set_distance_reference(e, actor, target)
        elsewhere = anchor.model_copy(update={"x": 0, "y": 0})
        actor.position = elsewhere
        target = Position(x=3, y=3)
        assert e._distance_actor_to_cell(actor, target, actor_position=anchor) == \
            _cell_set_distance_reference(e, actor, target, anchor)


def test_large_creature_height_matches_its_footprint():
    class Large:
        def occupied_cells(self, anchor):
            return tuple((anchor[0]+x, anchor[1]+y) for x in range(2) for y in range(2))
    cells = set(volume(Position(x=0, y=0, z=2), Large()))
    assert len(cells) == 8 and {cell[2] for cell in cells} == {2, 3}
