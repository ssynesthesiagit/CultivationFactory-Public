"""The shared check seam combines creature provenance and named hazards."""
from types import SimpleNamespace

import pytest

from combat import typed_executor as te


@pytest.fixture(autouse=True)
def no_stored_rule_rows(monkeypatch):
    """Read the core combination alone: no stored rule row answers.

    These tests stand in for the fight engine with ``object()`` because they read ``check_modes``'
    own combination of a creature source mode and one condition's named hazard. The seam's
    remaining sources are typed condition rows, the scoped ``check_against`` rule and the
    Dim Light answers in ``combat/lighting.py``; the last answers nothing for an Athletics
    or skill-less check, so the condition's own ``check_against`` rule is the only hazard
    source here. The old ``combat.ext`` hook dispatch (``run``/``run_strict``) is deleted
    (HOOKCUT), so nothing is stubbed on ``ext``.
    """
    monkeypatch.setattr(te, "condition_rules", lambda _, *, engine=None: [])
    monkeypatch.setattr(te, "condition_rule_instances", lambda _, *, engine=None: [])


@pytest.mark.parametrize("creature_mode,hazard_mode,expected", [
    ("DISADVANTAGE", "ADVANTAGE", "NORMAL"),
    ("ADVANTAGE", "DISADVANTAGE", "NORMAL"),
    ("ADVANTAGE", "ADVANTAGE", "ADVANTAGE"),
])
def test_creature_and_hazard_sources_combine_before_cancellation(
        monkeypatch, creature_mode, hazard_mode, expected):
    actor = SimpleNamespace(conditions={"buff": SimpleNamespace(
        condition_id=te.CONDITION_PREFIX + "check_against",
        data={"rule": {"check_against": {"abilities": ["STR"],
              "against": ["grappled"], "mode": hazard_mode}}})})
    engine, opponent = object(), object()

    def creature_rows(actual_actor, *, engine=None, _expected=engine):
        assert actual_actor is actor and engine is _expected
        return [(None, {"check_mode": {"Athletics": creature_mode}})]

    monkeypatch.setattr(te, "condition_rule_instances", creature_rows)
    kwargs = {"engine": engine, "against_creature": opponent, "hazards": ("grappled",)}
    assert te.check_modes(actor, "STR", "Athletics", **kwargs) == {creature_mode, hazard_mode}
    assert te.check_mode(actor, "STR", "Athletics", **kwargs) == expected


@pytest.mark.parametrize("condition_name,hazards,ability,expected", [
    ("check_against", ("grappled",), "STR", "ADVANTAGE"),
    ("check_against", (), "STR", "NORMAL"),
    ("check_against", ("frightened",), "STR", "NORMAL"),
    ("check_against", ("grappled",), "DEX", "NORMAL"),
    ("suppressed.check_against", ("grappled",), "STR", "NORMAL"),
])
def test_hazards_are_explicit_and_suppressed_scopes_are_inert(
        condition_name, hazards, ability, expected):
    actor = SimpleNamespace(conditions={"buff": SimpleNamespace(
        condition_id=te.CONDITION_PREFIX + condition_name,
        data={"rule": {"check_against": {"abilities": ["STR"],
              "against": ["grappled"], "mode": "ADVANTAGE"}}})})

    assert te.check_mode(actor, ability, hazards=hazards) == expected
    assert te.check_mode(actor, ability, engine=object(), hazards=hazards) == expected
    assert te.check_mode(actor, ability, against_creature=object(), hazards=hazards) == expected
