
import pytest

from combat.tabletop_service import TabletopService
from tests.darkness_fight_support import ME, QI, _fight, _do


@pytest.mark.parametrize("mode,expected", [("MANUAL", []), ("SUGGESTED", []), ("MANUAL_AI_BRIDGE", []),
                                          ("LOCAL_AUTO", ["Hungry Darkness"]), ("API_AUTO", ["Hungry Darkness"]), (None, [])])
def test_unchosen_shape_matches_controller_and_table_marker(mode, expected):
    engine = _fight()
    engine.typed_control_modes = {ME: mode} if mode else {}
    entries = TabletopService._shapes(None, engine)[ME]
    active = [option["label"] for entry in entries for option in entry["options"] if option["active"]]
    assert active == (["Hungry Darkness"] if expected else ["plain Darkness"])
    before = engine.state.actors[ME].resources[QI]
    _do(engine, "Darkness", at=(7, 6))
    zone = next(z for z in engine.state.zones.values() if z.active)
    assert zone.trigger_profile["talents"] == expected
    assert engine.state.actors[ME].resources[QI] == before


def test_explicit_player_shape_and_augment_both_survive_in_zone(monkeypatch):
    from tests import darkness_fight_support as darkness

    sheet = darkness._sheet()
    sheet["aspects_and_talents"]["learned_talent_record_ids"].append("tianxia.talent.dark.darkness_augments_utility#directional_darkness")
    monkeypatch.setattr(darkness, "_sheet", lambda: sheet)
    engine = _fight()
    engine.typed_control_modes = {ME: "MANUAL"}
    _do(engine, "Shape Darkness: Hungry Darkness")
    _do(engine, "Darkness + Directional Darkness", at=(7, 6))
    zone = next(z for z in engine.state.zones.values() if z.active)
    assert zone.trigger_profile["talents"] == ["Hungry Darkness"]
    assert zone.trigger_profile["augments"] == ["Directional Darkness"]


def test_disorienting_darkness_shape_carries_enter_traverse_leave_save(monkeypatch):
    # ENGPUSH286: Disorienting Darkness prints its Intelligence save for the first movement on a turn
    # entering, leaving or moving through the area, so its compiled shape carries all three moments
    # instead of the compiler deriving enter only. The 1d8 direction stays a GM rider on the failed save.
    from tests import darkness_fight_support as darkness

    sheet = darkness._sheet()
    sheet["aspects_and_talents"]["learned_talent_record_ids"].append("tianxia.talent.dark.creeping_lethargy_disorienting_darkness_darkness")
    monkeypatch.setattr(darkness, "_sheet", lambda: sheet)
    engine = _fight()
    engine.typed_control_modes = {ME: "MANUAL"}
    _do(engine, "Shape Darkness: Creeping Lethargy & Disorienting Darkness")
    _do(engine, "Darkness", at=(7, 6))
    zone = next(z for z in engine.state.zones.values() if z.active)
    assert zone.trigger_profile["talents"] == ["Creeping Lethargy & Disorienting Darkness"]
    trigger = next(t for t in zone.trigger_profile["triggers"]
                   if t.get("id") == "tianxia.talent.dark.creeping_lethargy_disorienting_darkness_darkness")
    assert set(trigger["on"]) == {"enter", "traverse", "leave"}
    save = trigger["effects"][0]
    assert save["type"] == "save" and save["ability"] == "int" and save["dc"] == "technique_save_dc"
    assert [row["type"] for row in save["on_fail"]] == ["rider"]
    # The sheet line the player reads must use plain words for the moments, never the engine's "traverse".
    chosen = next(action for action in engine.action_catalog.values()
                  if (action.parameters or {}).get("shape_talents") == ["tianxia.talent.dark.creeping_lethargy_disorienting_darkness_darkness"])
    summary = chosen.parameters["shape_summary"]
    assert "traverse" not in summary
    assert summary.startswith("Enter or move through or leave:")
