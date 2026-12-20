"""Shared real-table helpers moved out of tests/test_lock2_persistence.py.

That donor is slated for deletion in the ruthless test cut, but surviving
tests import ``act``/``table_match`` from it. The bodies below are verbatim
copies of the donor's helpers (and of ``_install`` from
tests/test_factory_live_match.py, which ``table_match`` needs), so no
survivor imports a test module that is going away. The donor's own hook-era
tests are not moved here.
"""
import json
import zipfile
from pathlib import Path

from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.factory_character_support import SHEET
from tests.menu_identity import action_group

ROOT = Path(__file__).resolve().parents[1]


def _install(userdata: Path, project_id: str) -> None:
    folder = userdata / "portable_characters" / project_id
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "current.zip", "w") as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(SHEET))


def table_match(tmp_path):
    for side in ("left", "right"):
        _install(tmp_path, side)
    combat = CombatService(ROOT, tmp_path)
    combat.tabletop_maps.save({"display_name": "Lock2 yard", "width_squares": 12, "height_squares": 8,
        "walls": [], "starts": {"team1": [[3, 4]], "team2": [[4, 4]]}})
    modes = {FACTORY_ACTOR_PREFIX + side: "MANUAL" for side in ("left", "right")}
    view = combat.create_factory_match(project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"],
        control_modes=modes, arena_id="battlefield:map.lock2-yard", match_seed="LOCK2-TABLE-READY")
    return combat, TabletopService(combat, tmp_path), view["match_id"]


def act(table, mid, source):
    state = table.state(mid)
    menu = state["menu"]
    if source == "end":
        cid = menu["end_turn"]
    else:
        group = action_group(menu, source)
        cid = group["options"][0]["candidate_id"]
    from tests.iron_fist_support import answering_iron_fist  # an Iron Fist strike's damage-type question (L45)
    return answering_iron_fist(lambda answers: table.act(mid, cid, menu["decision_id"], menu["state_version"],
                                                         state["last_sequence"], answers))()


def next_own_turn(table, mid):
    """End this turn and pass the others until the same fighter acts again.

    Hold Position is once per turn (f985d6783, hunt170), so a test that already arranged the board on this turn's
    Hold takes its next Hold on the fighter's next turn. A fight that ends first says so instead of failing far away
    with a TypeError on a missing menu."""
    menu = table.state(mid)["menu"]
    assert menu, "the fight ended before this fighter could take its next turn"
    actor = menu["actor_id"]
    assert act(table, mid, "end")["status"] == "COMMITTED"
    for _ in range(64):  # bounded: a fight needs a couple of turn ends, never dozens
        menu = table.state(mid)["menu"]
        if menu is None:
            raise AssertionError(f"the fight ended before {actor} acted again")
        if menu["actor_id"] == actor:
            return
        assert act(table, mid, "end")["status"] == "COMMITTED"
    raise AssertionError(f"{actor} never acted again after ending the turn")
