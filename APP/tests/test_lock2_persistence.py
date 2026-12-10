"""Shared table helpers for lock/hunt tests, using synthetic characters.

This module is a helper hub: many living tests import ``act``, ``table_match``
and ``next_own_turn`` from here. Its own three hook-framework tests retired
with the framework (HOOKCUT5A deleted the hook registry they patched through
``tests.test_lock_choices.install``; HOOKCUT5B moved that helper and its tests
to ``reference/addons/tests/``). Keeping the dead import here broke collection
for every importer, so the hook tests are gone and only the helpers remain.
"""
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.test_factory_live_match import _install, ROOT
from tests.menu_identity import action_group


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
