"""A breath_multiplier passive row scales the explicit breath clock; independent benefits take the longest, not a product."""
import pytest
from combat import breath_clock


class _Actor:
    def __init__(self, entity_id='actor:test.breath'):
        self.entity_id = entity_id
        self.display_name = 'Tester'


class _Engine:
    def __init__(self, rows=None):
        self.typed_passive_rows = rows or {}
        self.applied = []

    def _apply_condition(self, actor, condition, source, owner, *, expires_on, data):
        self.applied.append((condition, data))


def _row(multiplier, actor_id='actor:test.breath'):
    return {'block': 'breath_multiplier', 'multiplier': multiplier}


def _seconds(engine):
    return engine.applied[-1][1]['remaining_seconds']


def test_no_rows_keeps_the_normal_breath_duration():
    engine = _Engine()
    breath_clock.start(engine, _Actor(), 'source:test', 60, 2)
    assert _seconds(engine) == 60


def test_a_breath_multiplier_row_scales_the_duration_for_its_own_actor():
    actor = _Actor()
    engine = _Engine({actor.entity_id: [_row(10)]})
    breath_clock.start(engine, actor, 'source:test', 60, 2)
    assert _seconds(engine) == 600


def test_independent_multipliers_take_the_longest_and_do_not_stack():
    actor = _Actor()
    engine = _Engine({actor.entity_id: [_row(10), _row(2)]})
    breath_clock.start(engine, actor, 'source:test', 60, 2)
    assert _seconds(engine) == 600


def test_other_rows_and_other_actors_are_ignored():
    actor = _Actor()
    engine = _Engine({actor.entity_id: [{'block': 'extra_attack', 'multiplier': 9}], 'actor:someone.else': [_row(10)]})
    breath_clock.start(engine, actor, 'source:test', 60, 2)
    assert _seconds(engine) == 60


@pytest.mark.parametrize('bad', [0, -5, 1.5, '60'])
def test_non_positive_or_non_integer_seconds_are_refused(bad):
    with pytest.raises(ValueError):
        breath_clock.start(_Engine(), _Actor(), 'source:test', bad, 2)
