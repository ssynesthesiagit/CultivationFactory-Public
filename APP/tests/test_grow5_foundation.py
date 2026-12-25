"""A Foundation gained with a level on the table's record: sheet numbers and undo."""
from copy import deepcopy

import pytest

from app.core import FoundryError
from combat import table_levelup as lu
from tests.grow5_support import PID, QI, TALENTS, service, gain, _reach, baseline, install

SACRED = {"id": "ancient_desolate_sacred_body_v0_2C", "stage": "Awakened"}


def test_flat_hp_tracks_pb_without_stacking(tmp_path):
    s = service(tmp_path)
    _reach(s, 5)
    gain(s)
    plain = s.combat._factory_owner_sheet(PID)["ability_scores_and_statistics"]["hit_points"]["maximum"]
    s.undo_level(PID)
    gain(s, foundation=SACRED)
    first = service(tmp_path).combat._factory_owner_sheet(PID)
    assert first["foundation"]["stage"] == "Awakened"
    assert first["ability_scores_and_statistics"]["hit_points"]["maximum"] == plain + 6
    assert first["ability_scores_and_statistics"]["hit_points"]["table_foundation_delta"] == 6
    gain(s)
    assert service(tmp_path).combat._factory_owner_sheet(PID)["ability_scores_and_statistics"]["hit_points"]["table_foundation_delta"] == 6
    grown = lu.advance_sheet(first, [{"cl": cl} for cl in (6, 7, 8, 9)], preview=True)
    assert grown["ability_scores_and_statistics"]["hit_points"]["table_foundation_delta"] == 8
    assert grown["foundation"]["stage"] == "Awakened"  # CL alone never advances its stage.


def test_explicit_none_baseline_becomes_a_foundation_and_undo_restores_none(tmp_path):
    sheet = baseline(QI)
    absent = {"state": "none", "source_backed": True}
    sheet["foundation"] = deepcopy(absent)
    sheet["explicit_none_systems"] = {"foundation": deepcopy(absent)}
    install(tmp_path, sheet)
    s = service(tmp_path)
    _reach(s, 5)
    gain(s, foundation=SACRED)
    current = service(tmp_path).combat._factory_owner_sheet(PID)
    assert current["foundation"]["record_id"] == SACRED["id"]
    assert "foundation" not in current["explicit_none_systems"]
    service(tmp_path).undo_level(PID)
    current = service(tmp_path).combat._factory_owner_sheet(PID)
    assert current["foundation"] == absent
    assert current["explicit_none_systems"]["foundation"] == absent


def test_later_campaign_gain_blocks_destructive_undo(tmp_path):
    s = service(tmp_path)
    _reach(s, 5)
    gain(s, foundation=SACRED)
    s.add_advancement(PID, "talent", TALENTS[5]["canonical_talent_id"])
    with pytest.raises(FoundryError, match="after this level"):
        s.undo_level(PID)
    assert service(tmp_path).combat._factory_owner_sheet(PID)["foundation"]["foundation_id"] == SACRED["id"]
