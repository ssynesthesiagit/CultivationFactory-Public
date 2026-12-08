"""A failed or nested effect resolution must not leak the resolution mode.

The tests interrupt resolution before any gameplay effect executes, so they
check only the run_effects bookkeeping that surrounds an effect batch.
"""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from combat import action_geometry, shot_geometry, typed_executor


def context(engine, source, resolution):
    """A real typed_executor.Context, so dispatch meets every field it reads. Its actor, action and intent stay
    empty: the geometry and collection they feed are replaced below, and effect_source gives Context.source
    without an action."""
    return typed_executor.Context(engine, None, None, None, {}, [], effect_source=source, effect_resolution=resolution)


def replace_resolution_edges(monkeypatch):
    """Keep the resolution context managers out of these bookkeeping tests."""
    monkeypatch.setattr(action_geometry, "attack", lambda *_: nullcontext())
    monkeypatch.setattr(shot_geometry, "attack_scope", lambda *_: nullcontext())
    monkeypatch.setattr(typed_executor, "_defeat_chain", lambda *_: nullcontext())
    monkeypatch.setattr(typed_executor, "_moment_scope", lambda *_: nullcontext())


@pytest.mark.parametrize("failure_type", [ValueError, RuntimeError])
def test_failed_effect_resolution_restores_the_resolution_mode(monkeypatch, failure_type):
    engine = SimpleNamespace(_effect_resolution_mode="ordinary")
    context_ = context(engine, "delayed-source", "delayed")
    failure = failure_type("interrupted before effect dispatch")

    def interrupt(*_):
        raise failure

    replace_resolution_edges(monkeypatch)
    monkeypatch.setattr(typed_executor, "_collect_effects_in_chain", interrupt)
    with pytest.raises(failure_type) as result:
        typed_executor.run_effects(context_, [])
    assert result.value is failure
    assert engine._effect_resolution_mode == "ordinary"


def test_nested_resolution_restores_the_outer_resolution_mode(monkeypatch):
    engine = SimpleNamespace(_effect_resolution_mode="ordinary")
    outer = context(engine, "outer", "delayed")
    inner = context(engine, "inner", "ordinary")
    observations = []
    replace_resolution_edges(monkeypatch)

    def resolve(ctx, effects):
        observations.append((ctx.source, engine._effect_resolution_mode))
        if ctx is outer:
            typed_executor.run_effects(inner, [])
            observations.append(("outer-restored", engine._effect_resolution_mode))

    monkeypatch.setattr(typed_executor, "_collect_effects_in_chain", resolve)
    typed_executor.run_effects(outer, [])
    assert observations == [("outer", "delayed"), ("inner", "ordinary"), ("outer-restored", "delayed")]
    assert engine._effect_resolution_mode == "ordinary"
