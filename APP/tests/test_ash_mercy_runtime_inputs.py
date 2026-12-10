"""Foundation data must ship with its native service regressions.

Explicit resource paths also let the public test exporter follow the data that
the runtime loader discovers through a directory glob. Missing registration data
must fail visibly instead of silently turning every owned ability inert.
"""
import json
from pathlib import Path

import pytest

from tests.foundation_table_support import owner_bundle
from tests.h1_support import sheet
from tests.placement_support import square_candidate
from tests.r1i_service_support import fixture, OWNER, FOE, SECOND
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('path,feature,block', [
    ('combat/rules/feature_blocks.d/foundations3.json',
     'foundation.red_lotus_ash_returning_v0_2B.generate_funeral_ash', 'generate'),
    ('combat/rules/feature_blocks.d/foundations3.json',
     'foundation.red_lotus_ash_returning_v0_2B.refined_ash_mercy_boundary', 'foundation_mercy'),
    ('combat/rules/feature_blocks.d/mgr_t14_spirit_vessel_value.json',
     'foundation.origin_spirit_body_v0_2B.origin_spirit_vessel', 'foundations3_spirit_value'),
])
def test_native_service_registration_data_is_packaged(path, feature, block):
    data = json.loads((ROOT / path).read_text())
    assert data['features'][feature]['block'] == block


@pytest.mark.parametrize('kind', ['ash', 'mirror', 'lotus', 'bitter', 'spirit'])
def test_compiled_foundation_keeps_owned_generation_registration(kind):
    bundle = owner_bundle(kind, initial=0)
    assert any(row.get('block') == 'generate' and 'foundations3_' + kind in row.get('on', [])
               for row in bundle['typed_passives'])


def test_compiled_foundation_keeps_owned_optional_support_registration():
    """The amount driver's Life fixture needs Vessel's dynamically loaded row."""
    feature = 'foundation.origin_spirit_body_v0_2B.origin_spirit_vessel'
    bundle = compile_character(sheet(['tianxia.talent.life.greater_invigorate', feature]),
                               actor_id='actor:test.packaged_spirit_vessel')
    assert any(row.get('block') == 'foundations3_spirit_value'
               and row.get('kind') == 'temporary_hp' and row.get('feature_id') == feature
               and row.get('pb') == 4 for row in bundle['typed_passives'])


def _turn(table, match_id, commit, actor_id):
    for _ in range(30):
        if table.state(match_id)["menu"]["actor_id"] == actor_id:
            return
        commit(table.state(match_id)["menu"]["end_turn"])
    raise AssertionError("actor turn unavailable")


def _move(table, match_id, commit, x, y):
    move = next(row for row in table.state(match_id)["menu"]["moves"]
                if row["destination"] == {"x": x, "y": y})
    commit(move["candidate_id"])


def test_ash_distance_accumulates_across_saved_movement_events(tmp_path):
    combat, table, match_id, _send, commit = fixture(
        tmp_path, ["ASH_BASE_ASHFALL"],
        positions={OWNER: {"x": 2, "y": 6}, FOE: {"x": 4, "y": 4}, SECOND: {"x": 17, "y": 12}},
        seed="ASH-SPLIT-MOVEMENT-REGRESSION",
    )
    commit(square_candidate(table, match_id, "Ashfall", (4, 6)))
    _turn(table, match_id, commit, FOE)

    for y in (5, 6, 7):
        _move(table, match_id, commit, 4, y)

    engine = combat._load_session(match_id).engine
    triggers = [event for event in engine.events
                if event.event_type == "PASSIVE_TRIGGERED"
                and event.payload.get("moment") == "move_through"
                and FOE in event.target_ids]
    assert triggers, "three committed 5-foot moves through Ash Terrain exceed its 10-foot threshold"

    fresh = CombatService(ROOT, tmp_path)._load_session(match_id)
    assert fresh.engine.state.model_dump(mode="json") == engine.state.model_dump(mode="json")
    assert fresh.verify()["status"] == "PASS"
    assert fresh.mechanical.replay()["status"] == "PASS"
