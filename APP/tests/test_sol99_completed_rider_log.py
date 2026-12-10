"""Completed and mixed riders must not invite the GM to apply an effect twice."""
import pytest

from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.hunt15_support import LEFT, RIGHT, act, fight, reload, turn


PARRY = "tianxia.talent.sabers.guard_cutting_parry"






@pytest.mark.parametrize("reminder", [
    pytest.param("Reflexive Stealth: the Hide attempt failed.", id="failed-check"),
    pytest.param("Wall: 4 slashing damage; 6 of 10 hit points left.", id="completed-wall-damage"),
    pytest.param("Iron Marrow: Mira stays in place after winning the check.", id="prevented-movement"),
    pytest.param("Ren acts against its Intent and suffers Contradiction.", id="completed-trigger"),
    pytest.param("The defender moved out of the attack's reach or sight; the attack misses.", id="legacy-locked-attack-miss"),
    pytest.param("The defender left the effect before the Dexterity save; it is no longer affected.", id="legacy-locked-save-cancelled"),
    pytest.param("Ren is marked. Choose one learned characteristic.", id="mixed-outcome-and-manual-choice"),
    pytest.param("Choose one learned characteristic.", id="manual-only"),
])
def test_table_legacy_unflagged_riders_keep_their_text_without_claiming_nonapplication(tmp_path, reminder):
    combat, table, mid = fight(tmp_path, effects=[{"type": "rider", "evidence": reminder}])
    turn(table, mid, LEFT)
    assert act(table, mid, "Test setup")["status"] == "COMMITTED"
    engine = reload(combat, mid)
    raw = next(e.payload for e in engine.events if e.event_type == "GM_RIDER")
    assert raw["rider"] == reminder
    assert "automated" not in raw  # old saves remain unclassified, not rewritten
    fresh_table = TabletopService(CombatService(combat.source_root, combat.userdata_root), combat.userdata_root)
    line = next(r["summary"] for r in fresh_table.events(mid, 0)["events"] if r["event_type"] == "GM_RIDER")
    assert reminder in line
    assert "Resolve only effects that the recorded outcomes have not already applied." in line
    assert "the table has not applied it" not in line
