import pytest
from combat.gate5_service import CombatService
from combat.tabletop import normalize_map, to_battlefield
from tests.h1_support import ROOT
from tests.r1i_service_support import fixture, candidate, immobilize_on_action, OWNER, FOE, SECOND


def _claw_setup(setup):
    if setup not in {"climb", "speed_two"}:
        return immobilize_on_action(
            "Opportunity Attack" if setup == "paralyzed" else "Black-Claw Manifestation", setup)

    def prepare(bundles):
        from combat.canonical import canonical_sha256

        owner = next(b for b in bundles if b["actor_id"] == OWNER)
        if setup == "climb":
            owner["actor_template"]["climb_speed_ft"] = 30
        else:
            owner["actor_template"]["speed_ft"] = 2
        owner.pop("bundle_sha256", None)
        owner["bundle_sha256"] = canonical_sha256(owner)
    return prepare


def _add_roof(arena):
    # The owner's ground square (3,6) is just outside the building's south wall.
    arena.update(to_battlefield(normalize_map({
        "display_name": "Black-Claw climb yard", "width_squares": 12, "height_squares": 12,
        "background": {"style": "wood"},
        "walls": [{"shape": "rect", "points": [[1, 1], [6, 5]], "filled": False, "height_ft": 10}],
        "roofs": {"enabled": True, "height_ft": 10},
    })))


@pytest.mark.parametrize("setup", [None, "climb", "speed_two", "paralyzed", "speed_zero"])
def test_black_claw_opportunity_hit_choice_and_step_commit_reload(tmp_path, setup):
    """The landed attack earns a step only as far as usable native movement permits.

    A paralyzed reactor cannot land the attack at all (lock7-punishment-aegis); at
    effective Speed 2 or 0 no five-foot square is offered or committed.
    """
    can_step = setup in {None, "climb"}
    step_id = "cell:3,6,1" if setup == "climb" else "cell:2,6"
    combat, table, mid, send, commit = fixture(tmp_path, ["TAL_DAEMONIC_CULTIVATION_DEMON_SEED",
                                                       "TAL_DAEMONIC_CULTIVATION_BLACK_CLAW_MANIFESTATION"], foe_ac=0, seed="R1I-CLAW",
        bundle_transform=_claw_setup(setup), arena_edit=_add_roof if setup == "climb" else None)
    commit(candidate(table, mid, "Demon Seed"))
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        commit(table.state(mid)["menu"]["end_turn"])
    commit(candidate(table, mid, "Black-Claw Manifestation"))
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != FOE:
        commit(table.state(mid)["menu"]["end_turn"])
    cid = next(o["candidate_id"] for o in table.state(mid)["menu"]["moves"] if o["destination"] == {"x": 4, "y": 8})
    engine = combat._load_session(mid).engine
    mover = engine.state.actors[OWNER]
    if setup == "climb":
        from combat import flight, roof_movement

        assert mover.position.z == 0 and flight.profile(engine, mover).speed_ft == 0
        assert roof_movement.profile(engine, mover).speed_ft == 30
    elif setup == "speed_two":
        assert engine._effective_speed(mover) == 2
    before = engine.state.model_dump(mode="json")
    answers, seen = [], []
    for _ in range(12):
        result = send(cid, answers)
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        p = result["reaction"]
        source = p["context"]["reaction_source_id"]
        seen.append(source)
        assert combat._load_session(mid).engine.state.model_dump(mode="json") == before
        answer = {**p["context"], "selection": "USE"}
        if p.get("choice"):
            if source.endswith("black_claw"):
                answer["option_ids"] = ["move"]
            elif source.endswith("rider_step"):
                assert can_step, p  # no five-foot destination at effective Speed 2 or 0
                if setup is None:
                    # The separate exemption sentence also names Opportunity Attacks.
                    assert "Opportunity Attack" in p["moment"].partition(". No extra action")[0]
                    # ... and the step itself names the attack that earned it (the Opportunity Attack
                    # the foe's move provoked) before naming the creature it landed on.
                    assert "Opportunity Attack" in p["moment"].partition(" against ")[0]
                offered = {o["id"]: o["label"] for o in p["choice"]["options"]}
                assert "2,6" in offered["cell:2,6"]
                if setup == "climb":
                    assert offered[step_id] == "Climb to 3,6 at 5 feet altitude (5 feet of movement)"
                    assert "cell:3,6,2" not in offered  # the ordinary Climb Speed cannot enlarge the grant
                answer["option_ids"] = [step_id]
            else:
                answer["option_ids"] = [p["choice"]["options"][0]["id"]]
        answers.append(answer)
    assert result["status"] == "COMMITTED"
    assert ("choice:needle.black_claw" in seen) == (setup != "paralyzed") and ("choice:needle.rider_step" in seen) == can_step, (
        seen, [e.payload for e in combat._load_session(mid).engine.events if e.event_type == "ATTACK_ROLLED"])
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    owner = loaded.engine.state.actors[OWNER]
    recent = [e for e in loaded.engine.events if e.sequence > before["event_sequence"]]
    if setup == "paralyzed":
        assert not any(e.event_type == "ATTACK_ROLLED" and e.actor_id == OWNER for e in recent)
        assert not any(e.event_type == "DAMAGE_COMMITTED" and e.actor_id == OWNER for e in recent)
        assert loaded.engine.state.actors[FOE].current_hp == before["actors"][FOE]["current_hp"]
    expected = before["actors"][OWNER]["position"]
    if can_step:
        expected = {"x": 3, "y": 6, "z": 1} if setup == "climb" else {"x": 2, "y": 6}
    assert owner.position.model_dump(mode="json") == expected
    assert owner.movement_remaining_ft == before["actors"][OWNER]["movement_remaining_ft"]
    moves = [e for e in recent if e.event_type == "MOVEMENT_COMMITTED" and e.actor_id == OWNER]
    if setup == "climb":
        move, = moves
        assert move.payload["movement_mode"] == "climb"
        assert move.payload["granted_cost_ft"] == 5
    elif not can_step:
        assert not moves
        assert loaded.engine._effective_speed(owner) == (2 if setup == "speed_two" else 0)
        if setup == "paralyzed":
            assert any(c.condition_id == "condition:typed." + setup for c in owner.conditions.values())
    assert loaded.mechanical.replay()["status"] == "PASS"


def test_black_claw_step_provokes_second_enemy_after_table_reload(tmp_path):
    positions = {OWNER: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}, SECOND: {"x": 4, "y": 7}}
    combat, table, mid, send, commit = fixture(
        tmp_path, ["TAL_DAEMONIC_CULTIVATION_DEMON_SEED", "TAL_DAEMONIC_CULTIVATION_BLACK_CLAW_MANIFESTATION"],
        foe_ac=0, seed="OAFROM4-SECOND", positions=positions)
    commit(candidate(table, mid, "Demon Seed"))
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        commit(table.state(mid)["menu"]["end_turn"])
    commit(candidate(table, mid, "Black-Claw Manifestation"))
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != FOE:
        commit(table.state(mid)["menu"]["end_turn"])
    before = combat._load_session(mid).engine.state.event_sequence
    cid = next(o["candidate_id"] for o in table.state(mid)["menu"]["moves"] if o["destination"] == {"x": 4, "y": 8})
    answers = []
    for _ in range(20):
        result = send(cid, answers)
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        prompt = result["reaction"]
        source = prompt["context"]["reaction_source_id"]
        answer = {**prompt["context"], "selection": "USE"}
        if prompt.get("choice"):
            options = prompt["choice"]["options"]
            selected = "move" if source.endswith("black_claw") else (
                "cell:2,6" if source.endswith("rider_step") else options[0]["id"])
            assert selected in {o["id"] for o in options}
            answer["option_ids"] = [selected]
        answers.append(answer)
    assert result["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    events = [e for e in loaded.engine.events if e.sequence > before]
    assert loaded.engine.state.actors[OWNER].position.model_dump(mode="json") == {"x": 2, "y": 6}
    assert any(e.event_type == "ATTACK_ROLLED" and e.actor_id == SECOND for e in events)
    assert not any(e.event_type == "ATTACK_ROLLED" and e.actor_id == FOE for e in events)
    assert loaded.mechanical.replay()["status"] == "PASS"
