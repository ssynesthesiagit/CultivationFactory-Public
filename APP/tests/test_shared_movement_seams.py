"""Shared movement, footing, passage and equipment seams (SPLITCW1 slice 1).

None of these tests read Git history, private fixtures or owner data.
"""
from tests.h1_support import ME, duel


def test_untransformed_actor_keeps_its_recorded_footprint_even_when_labelled_larger():
    """Only a recorded transformation grows the footprint; a size label alone never does."""
    engine = duel([], score=18)
    actor = engine.state.actors[ME]
    original = engine.actor_footprints[ME]
    assert max(original.width_cells, original.height_cells) == 1
    actor.size_category = 'Huge'
    assert actor.transformed_size_category is None
    assert engine._footprint(actor) == original
