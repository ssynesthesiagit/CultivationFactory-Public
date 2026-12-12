"""Shared table helper: act on the live table by a menu action's source name.

Used by tests/test_tabletop_hunt6.py's table_fight (and, through it, the borrowed-weapon test in
tests/test_weapon_dice.py). It lives here, not in tests/test_lock2_persistence.py, so following hunt6 never
reaches that module's hook-framework test helper (tests.test_lock_choices, stripped to reference/ by
STRIPALL/HOOKCUT5B). test_lock2_persistence.py is untouched STRIPALL debt: it keeps its own dead copy.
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
