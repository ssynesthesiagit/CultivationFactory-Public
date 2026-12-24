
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


def test_disorienting_darkness_shape_saves_on_moving_in_and_through(monkeypatch):
    # Disorienting Darkness asks for its save on the first movement in or through the area: "traverse" is any move
    # that starts inside, leaving included. A failed save sends the rest of the move in a random direction.
    from tests import darkness_fight_support as darkness

    sheet = darkness._sheet()
    sheet["aspects_and_talents"]["learned_talent_record_ids"].append("tianxia.talent.dark.creeping_lethargy_disorienting_darkness_darkness#disorienting_darkness")
    monkeypatch.setattr(darkness, "_sheet", lambda: sheet)
    engine = _fight()
    engine.typed_control_modes = {ME: "MANUAL"}
    _do(engine, "Shape Darkness: Disorienting Darkness")
    _do(engine, "Darkness", at=(7, 6))
    zone = next(z for z in engine.state.zones.values() if z.active)
    assert zone.trigger_profile["talents"] == ["Disorienting Darkness"]
    trigger = next(t for t in zone.trigger_profile["triggers"]
                   if t.get("id") == "disorienting_darkness")
    assert set(trigger["on"]) == {"enter", "traverse"}
    save = trigger["effects"][0]
    assert save["type"] == "save" and save["ability"] == "int" and save["dc"] == "technique_save_dc"
    assert [row["type"] for row in save["on_fail"]] == ["forced_movement", "choose_effects", "stop_movement"]  # the choice is from CL 10
    # The sheet line the player reads must use plain words for the moments, never the engine's "traverse".
    chosen = next(action for action in engine.action_catalog.values()
                  if (action.parameters or {}).get("shape_talents") == ["tianxia.talent.dark.creeping_lethargy_disorienting_darkness_darkness#disorienting_darkness"])
    summary = chosen.parameters["shape_summary"]
    assert "traverse" not in summary
    assert summary.startswith("Enter or move through:")
