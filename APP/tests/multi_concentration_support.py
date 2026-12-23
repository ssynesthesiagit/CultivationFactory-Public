"""Concentration engine fixture: a compiled character and its controller engine at a chosen CL,
plus the legacy capped-capacity rule. Used by test_r11m_concentration.py and
test_same_technique_concentration.py."""
import pytest

from combat import concentration
from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.gate4_engine import Gate4ControllerEngine
from tests.generic_reactions_support import FOE, foe_bundle
from tests.test_auto_docket import DARK, ME, ROOT, _do, _my_turn, _sheet

@pytest.fixture
def capped_capacity(monkeypatch):
    """Retain the old overflow regressions for the explicitly configured legacy mode."""
    monkeypatch.setitem(concentration.rules(), "capacity", "cultivation_level")

def _engine(cl: int, talents=(), *, capacity=None):
    sheet = _sheet([*DARK, "TAL_DARK_DARKVISION", *talents])
    sheet = {**sheet, "identity": {**sheet["identity"], "cultivation_level": cl}}
    bundle = compile_character(sheet, actor_id=ME)
    if capacity is not None:
        # Seal the chosen table rule into this fixture, without changing the shipped default.
        bundle["concentration_rules"] = {**bundle["concentration_rules"], "capacity": capacity}
        bundle.pop("bundle_sha256")
        bundle["bundle_sha256"] = canonical_sha256(bundle)
    engine = Gate4ControllerEngine(ROOT, match_seed="CONC", typed_bundles=(bundle, foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 10, "y": 6}}})
    _my_turn(engine)
    _do(engine, "Meld: Darkvision + Persistent Meld")  # sees through its own Darkness, without Concentration
    _my_turn(engine)
    return engine, engine.state.actors[ME]
