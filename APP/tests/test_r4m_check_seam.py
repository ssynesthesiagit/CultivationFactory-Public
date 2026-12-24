"""The shared check seam combines creature provenance and named hazards."""
from types import SimpleNamespace

import pytest

from combat import typed_executor as te


@pytest.fixture(autouse=True)
def no_stored_rule_rows(monkeypatch):
    """Read the core combination alone: no stored check-mode row answers by default.

    These tests stand in for the fight engine with ``object()`` because they read
    ``check_modes``' own combination of the creature's declared mode and one
    condition's named hazard. The seam now reads stored rule rows directly
    (``condition_rules`` / ``condition_rule_instances``) and calls the Dim Light
    checks in ``combat.lighting`` directly; the old ``combat.ext`` hook dispatch
    (``run`` / ``run_strict``) was deleted by HOOKCUT5A/HOOKCUT, so nothing is
    stubbed on ``ext``. The Dim Light answers in ``check_modes`` return nothing
    for a non-Perception skill without reading the engine, so ``object()`` is
    safe here. The creature doubles therefore carry the ``entity_id`` /
    ``team_id`` a real ``ActorState`` always has: the vessel seam in
    ``check_modes`` reads those before looking up vessel rows, and the row
    lookup reads no attributes the placeholder engine lacks, so it finds no
    rows and stays inert. Stubbing the stored rows to nothing leaves the
    condition's own ``check_against`` rule as the only hazard source. A test
    that needs a creature check-mode contribution stubs
    ``condition_rule_instances`` with that row: the live typed data path
    ``check_modes`` reads when an engine is supplied.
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
    actor = SimpleNamespace(entity_id="actor", team_id="team:actor",
        conditions={"buff": SimpleNamespace(
            condition_id=te.CONDITION_PREFIX + "check_against",
            data={"rule": {"check_against": {"abilities": ["STR"],
                  "against": ["grappled"], "mode": hazard_mode}}})})
    engine = SimpleNamespace(state=SimpleNamespace(actors={}))
    opponent = SimpleNamespace(entity_id="opponent", team_id="team:opponent")

    def creature_rows(actual_actor, *, engine=None, _expected=engine):
        assert actual_actor is actor and engine is _expected
        # Both keys: check_modes reads a check_mode row by ability or by skill.
        return [(None, {"check_mode": {"STR": creature_mode,
                                        "Athletics": creature_mode}})]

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
