"""Gather Charge willing-recipient table coverage (riders/c13).

The former Arc recipient test was deleted with REDR1I1: its
``choice:needle.arc`` prompt and secondary damage came from the stripped
``arcs`` add-on (now read-only in reference/addons/), which STRIPALL
(2026-12-07) took out of the game. Typed ``arc`` rows have no engine handler.
"""
import pytest
from combat import typed_executor as te
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.r1i_service_support import fixture, candidate, OWNER, FOE, SECOND


@pytest.mark.parametrize("recipient", [OWNER, SECOND])
def test_gather_charge_willing_menu_commit_reload_replay(tmp_path, recipient):
    """riders/c13, approved C13r3.review.md: self/allies legal, enemies excluded."""
    combat, table, mid, send, commit = fixture(tmp_path, ["TAL_LIGHTNING_LIGHTNING_LASH"], allies=[SECOND])
    groups = [g for g in table.state(mid)["menu"]["actions"] if "Gather Charge" in g["label"]]
    targets = {t for g in groups for o in g["options"] for t in o.get("target_ids", [])}
    assert targets == {OWNER, SECOND}
    label = "Gather Charge: Charge Yourself" if recipient == OWNER else "Gather Charge: Charge a Willing Creature"
    commit(candidate(table, mid, label, recipient))
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert te.bears_mark(loaded.engine.state.actors[recipient], OWNER, "Charged")
    assert not te.bears_mark(loaded.engine.state.actors[FOE], OWNER, "Charged")
    assert loaded.verify()["status"] == loaded.mechanical.replay()["status"] == "PASS"
