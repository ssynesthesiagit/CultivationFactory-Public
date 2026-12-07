"""Regressions for attainment policy and Grow's saved Path projection."""
import pytest

from character_creation.path_attainment import INITIAL_PATH_ATTAINMENT_POLICY
from character_creation.creative_controller.linear_menus import CommittedState, _ability_priority
from tests.test_creator_ability_priority import BODY, QI, PATH_ROWS
from tests.test_grow3_levelup import PID, baseline, service
from tests.test_grow3_review_fixes import install
from tests.test_grow4a_multipath import _add_payload, _reach


def test_equal_attainment_ignores_uneven_representatives():
    request = {"server_owned_authority": {"initial_path_attainment_policy": INITIAL_PATH_ATTAINMENT_POLICY}}
    envelope = {"frozen_owner_target_cl": 8, "choices_by_slot": {"path_choice": PATH_ROWS}}
    # Each Path's key is chosen with the Path (02_character_creation.md:46).
    state = CommittedState(by_slot={"path_choice": [BODY, QI]},
                           bounded={"path_key_ability_by_path_id": {BODY: "CON", QI: "INT"}})
    for cl in range(1, 9):
        state = state.with_path_progression(cl, BODY if cl in (4, 8) else QI)
    assert _ability_priority(state, request, envelope)[:2] == ("CON", "INT")
    assert _ability_priority(state, {}, envelope)[:2] == ("INT", "CON")


@pytest.mark.parametrize("detail_rows", ["sparse", "missing", "empty"])
def test_saved_grow_path_appears_in_table_sheet_payload(tmp_path, detail_rows):
    sheet = baseline(BODY)
    if detail_rows == "missing":
        del sheet["identity"]["paths"]
    elif detail_rows == "empty":
        sheet["identity"]["paths"] = []
    install(tmp_path, sheet)

    s = service(tmp_path, BODY)
    assert s.sheet(PID)["summary"]["path_key_abilities"] == [
        {"path": "Body Refining", "key_ability": "CON", "modifier": 3},
    ]
    _reach(s, 5)  # Includes the CL4 +2 CON increase.
    s.level_up(PID, _add_payload(s.advancement(PID), QI))
    cold = service(tmp_path, BODY)
    assert cold.combat._factory_owner_sheet(PID)["identity"]["path_ids"] == [BODY, QI]
    assert cold.sheet(PID)["summary"]["path_key_abilities"] == [
        {"path": "Body Refining", "key_ability": "CON", "modifier": 4},
        {"path": "Qi Cultivation", "key_ability": "INT", "modifier": 3},
    ]
