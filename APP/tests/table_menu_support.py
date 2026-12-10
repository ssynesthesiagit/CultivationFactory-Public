"""Shared table helpers: act on the live table by a menu action's source name, and end turns until a fighter acts again.

Used by the table-level tests (tests/test_tabletop_hunt6.py's table_fight, tests/test_lock2_persistence.py and the many
tests that import act from there). These live here, not in test_lock2_persistence, so a table helper never depends on
that module's hook-framework test helper (tests.test_lock_choices, stripped to reference/ by STRIPALL/HOOKCUT5B).
"""
from tests.menu_identity import action_group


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
