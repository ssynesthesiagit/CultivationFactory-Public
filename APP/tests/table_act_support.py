"""Real table-commit helpers shared by service tests.

``act`` submits one candidate on the current menu and ``end_turn`` ends the pending turn; both go
through a real TabletopService commit. They live here (not in a test module) so fixtures such as
tests/worker2_support.py can drive the table without importing another lane's historical fight.
"""


def row_aim(row):
    return dict(source=row.source_definition_id,
                destination=row.destination.model_dump(mode="json") if row.destination else None)


def menu_aim(menu, cid):
    """Quote the same source and square as the table button."""
    if cid == menu.get("end_turn"):
        return dict(source="system:combat.turn")
    for move in menu.get("moves", ()):
        if move["candidate_id"] == cid:
            return dict(source="system:combat.movement", destination=move["destination"])
    for group in menu["actions"]:
        for option in group["options"]:
            if option["candidate_id"] == cid:
                return dict(source=group["source_definition_id"], destination=option.get("destination"))
    raise AssertionError(f"Not a menu option: {cid}")


def act(table, mid, cid, answers=()):
    if not isinstance(cid, str):
        return table.act(mid, cid.candidate_id, cid.decision_id, cid.state_version, 0, list(answers), **row_aim(cid))
    menu = table.state(mid)["menu"]
    return table.act(mid, cid, menu["decision_id"], menu["state_version"], 0, list(answers), **menu_aim(menu, cid))


def end_turn(table, mid):
    result = act(table, mid, table.state(mid)["menu"]["end_turn"])
    assert result["status"] == "COMMITTED"
    return result
