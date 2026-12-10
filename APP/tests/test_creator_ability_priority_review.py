"""Regressions for attainment policy."""
from character_creation.path_attainment import INITIAL_PATH_ATTAINMENT_POLICY
from character_creation.creative_controller.linear_menus import CommittedState, _ability_priority
from tests.test_creator_ability_priority import BODY, QI, PATH_ROWS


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

