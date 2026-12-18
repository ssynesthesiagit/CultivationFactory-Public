from pathlib import Path

import pytest
from types import SimpleNamespace

from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.darkness_fight_support import ME, QI, _fight, _do
from tests.test_factory_live_match import _install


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


def test_loaded_control_modes_reach_preview_without_writing_metadata(tmp_path):
    _install(tmp_path, "left")
    _install(tmp_path, "right")
    combat = CombatService(Path(__file__).resolve().parents[1], tmp_path)
    actor = FACTORY_ACTOR_PREFIX + "left"
    match = combat.create_factory_match(project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"],
                                        control_modes={actor: "MANUAL"}, match_seed="C1-MODES")
    metadata = combat._metadata_path(match["match_id"])
    before = metadata.read_bytes()
    session = combat._load_session(match["match_id"])
    assert session.engine.typed_control_modes[actor] == "MANUAL"
    clone = combat._clone_engine(combat.source_root, session.engine)
    assert clone.typed_control_modes == session.engine.typed_control_modes
    assert clone.typed_control_modes is not session.engine.typed_control_modes
    assert metadata.read_bytes() == before


def test_legacy_zone_labels_are_enriched_without_mutating_the_presentation():
    profile = {"name": "Darkness", "talents": ["Hungry Darkness"]}
    presentation = {"zones": [{"source_definition_id": "directional", "trigger_profile": profile}]}
    engine = SimpleNamespace(action_catalog={"directional": SimpleNamespace(parameters={"typed": {
        "augments": ["directional"], "modifier": {"name": "Directional Darkness"}}})})
    labelled = TabletopService._label_zone_augments(presentation, engine)
    assert labelled["zones"][0]["trigger_profile"]["augments"] == ["Directional Darkness"]
    assert "augments" not in profile
    assert labelled["zones"][0] is not presentation["zones"][0]
    assert TabletopService._label_zone_augments(presentation, None) is presentation
