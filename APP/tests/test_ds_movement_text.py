"""Manual owner's prompt for another creature's voluntary move."""
from combat import typed_reactions
from tests.test_tabletop_hunt6 import table_fight, on_hold, LEFT, RIGHT, HOLD
from tests.test_lock2_persistence import act
from tests.menu_identity import action_group


def test_unbroken_pursuit_names_the_mover_once(tmp_path, monkeypatch):
    combat, table, mid = table_fight(tmp_path, ["TAL_ATHLETICS_UNBROKEN_PURSUIT"], ask=True, ally_talents=[])
    on_hold(monkeypatch, lambda engine: typed_reactions.on_creature_event(engine, engine.state.actors[RIGHT], "moved", moved_ft=5))
    result = act(table, mid, HOLD)
    assert result["status"] == "REACTION_REQUIRED"
    prompt = result["reaction"]
    assert prompt["reaction"] == "Unbroken Pursuit"
    assert prompt["trigger"] == "Right moved willingly."
    assert prompt["moment"] == "Right moved willingly."


def test_unbroken_pursuit_moves_reactor_closer_without_opportunity_attack(tmp_path, monkeypatch):
    # Printed Unbroken Pursuit: "Move up to half your Speed ... must end closer to the triggering
    # creature ... does not provoke Opportunity Attacks from the triggering creature."
    starts = {"team1": [[2, 4], [3, 5]], "team2": [[6, 4]]}
    combat, table, mid = table_fight(tmp_path, ["TAL_ATHLETICS_UNBROKEN_PURSUIT"], ask=True, ally_talents=[], starts=starts)
    on_hold(monkeypatch, lambda engine: typed_reactions.on_creature_event(engine, engine.state.actors[RIGHT], "moved", moved_ft=5))
    answers = []
    for _ in range(8):
        state = table.state(mid)
        menu = state["menu"]
        cid = action_group(menu, HOLD)["options"][0]["candidate_id"]
        result = table.act(mid, cid, menu["decision_id"], menu["state_version"], state["last_sequence"], answers)
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        prompt = result["reaction"]
        if prompt["reaction"] == "Unbroken Pursuit":
            choice = prompt.get("choice") or {}
            legal = [row["id"] for row in choice.get("options") or []]
            picked = (choice.get("preferred") or legal)[: int(choice.get("minimum") or 1)]
            answers.append({**prompt["context"], "selection": "USE", "option_ids": picked})
        else:
            answers.append({**prompt["context"], "selection": "DECLINE"})
    else:
        raise AssertionError("Hold action did not finish")
    loaded = combat._load_session(mid)
    engine = loaded.engine
    left, right = engine.state.actors[LEFT], engine.state.actors[RIGHT]
    assert engine.grid.distance_ft(left.position, right.position) < 20
    assert left.position.x > 2 and left.position.y == 4
    assert not any(event.event_type == "OPPORTUNITY_ATTACK" for event in engine.events)
    assert loaded.mechanical.replay()["status"] == "PASS"
