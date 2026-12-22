"""Default Realm (CL) cap for new bundles, the explicit unlimited mode, and the legacy CL ceiling.

A failed save ends only the newest; legacy capped overflow ends the oldest.
combat/concentration.py, gate2_engine._start_concentration/_end_concentration.
"""

import pytest

from combat import concentration, senses
from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate4_engine import Gate4ControllerEngine
from tests.test_auto_docket import DARK, ME, ROOT, _my_turn, _sheet


@pytest.fixture
def capped_capacity(monkeypatch):
    """Retain the old overflow regressions for the explicitly configured legacy mode."""
    monkeypatch.setitem(concentration.rules(), "capacity", "cultivation_level")


def _engine(cl: int, talents=(), *, capacity=None):
    sheet = _sheet([*DARK, "TAL_DARK_DARKVISION", "TAL_DARK_CLEARSIGHT", *talents])
    sheet = {**sheet, "identity": {**sheet["identity"], "cultivation_level": cl}}
    bundle = compile_character(sheet, actor_id=ME)
    if capacity is not None:
        # Seal the chosen table rule into this fixture, without changing the shipped default.
        bundle["concentration_rules"] = {**bundle["concentration_rules"], "capacity": capacity}
        bundle.pop("bundle_sha256")
        bundle["bundle_sha256"] = canonical_sha256(bundle)
    engine = Gate4ControllerEngine(ROOT, match_seed="CONC", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 10, "y": 6}}})
    _my_turn(engine)
    return engine, engine.state.actors[ME]










def test_a_meld_on_concentration_lasts_while_it_is_held(capped_capacity):
    engine, me = _engine(5)
    meld = next(a for a in engine.action_catalog.values() if a.display_name == "Meld: Darkvision" and a.owner_id == ME)
    engine._start_concentration(me, meld.source_definition_id)
    engine._apply_condition(me, senses.MELD, meld.source_definition_id, ME, expires_on="UNTIL_REMOVED",
                            data={"talent": "TAL_DARK_DARKVISION", "concentration": True, "source": meld.source_definition_id})
    engine._start_concentration(me, "action:another")  # the Meld is held now, not ended
    assert "TAL_DARK_DARKVISION" in senses.melds_of(engine, me)
    engine._start_concentration(me, "action:a third")  # at CL5 two are held: the Meld, the oldest, ends
    assert "TAL_DARK_DARKVISION" not in senses.melds_of(engine, me)












