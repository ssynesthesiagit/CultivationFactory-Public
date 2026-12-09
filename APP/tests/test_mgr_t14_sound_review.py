"""Review gaps through compiled menus, journaled actions and cold replay."""
import pytest

from tests.worker2_support import ALLY, fixture, candidate, reload, settle, turn
from tests.test_mgr_t14_sound_base import DAMPEN, cast


@pytest.mark.parametrize('issues,inside,expected', [
    ('sound', True, 'ADVANTAGE'), ('mixed', True, 'NORMAL'), ('sound', False, 'NORMAL')])
def test_production_quiet_check_menu(tmp_path, issues, inside, expected):
    combat, table, mid = fixture(tmp_path, [DAMPEN],
        ally_position={'x': 2 if inside else 7, 'y': 6})
    cast(combat, table, mid)
    turn(table, mid, ALLY)
    settle(table, mid, candidate(combat, mid, 'Check movement: move quietly').candidate_id,
        picks={'choice:needle.movement_issues': issues,
               'choice:needle.scene_gm_dc': ('0', 'done')})
    check = next(e for e in reversed(reload(tmp_path, mid).events) if e.event_type == 'CHECK_ROLLED')
    assert check.payload['actor']['mode'] == expected
    assert check.payload['check_metadata']['purpose'] == 'quiet_movement'
    assert check.payload['check_metadata']['issues'] == (['sound'] if issues == 'sound' else ['sound', 'sight'])


