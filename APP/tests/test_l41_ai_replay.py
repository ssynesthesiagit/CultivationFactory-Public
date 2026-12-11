"""Line-matcher check left after the L41 replay byte-pin was cut.

Commit 8724978171 (owner-ordered suite cut, 2026-12-08) deleted
tests/l41_replay_controls.py, the recorded CONTROL_STREAMS this file's
byte-exact AI replay test imported. That test and its capture helper were
removed with the data; only this mutation check remains.
"""
from itertools import zip_longest

import pytest


def assert_lines_match(expected, actual, kind):
    for index, (want, got) in enumerate(zip_longest(expected, actual)):
        assert want == got, f"first differing {kind} {index}: expected {want!r}; got {got!r}"


@pytest.mark.parametrize("kind", ("event", "roll", "genesis"))
def test_control_mutation_reports_first_differing_event(kind):
    expected = ["unchanged", "original record", "last record"]
    actual = expected.copy()
    actual[1] = "altered record"
    with pytest.raises(AssertionError, match=f"first differing {kind} 1:") as exc:
        assert_lines_match(expected, actual, kind)
    assert expected[1] in str(exc.value)
    assert "altered record" in str(exc.value)
