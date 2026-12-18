"""A forced save outcome is read only from the exact roll it was recorded on.

A forced outcome (for example Crown Opening) is recorded on the exact roll at
draw time. ``declared_outcome`` reads that record without changing it: it
answers only for that roll and that target creature.
"""
from types import SimpleNamespace

from combat.save_adjustments import declared_outcome


class Roll(SimpleNamespace):
    def model_copy(self, update):
        return Roll(**{**vars(self), **update})


def test_declared_outcome_is_read_only_and_roll_scoped():
    roll = Roll(roll_id='r1', total=5, modifier=0)
    forced = {'r1': {'target_id': 'ally', 'outcome': 'success', 'source_id': 'crown'}}
    engine = SimpleNamespace(_d20_forced_native_saves=forced)
    assert declared_outcome(engine, SimpleNamespace(entity_id='ally'), roll) == 'success'
    assert declared_outcome(engine, SimpleNamespace(entity_id='foe'), roll) is None
    assert declared_outcome(engine, SimpleNamespace(entity_id='ally'), Roll(roll_id='r2', total=5, modifier=0)) is None
    assert forced == {'r1': {'target_id': 'ally', 'outcome': 'success', 'source_id': 'crown'}}
