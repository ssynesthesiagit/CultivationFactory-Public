"""Missed Opportunity Attacks offer Lightning-God Body's optional Charge, and a paralyzed Storm-Heart owner makes no strike.

riders/c13 (14cd285f, approved C13r3.review.md, merged 51edf97d)
restricts Gather Charge to its printed willing recipients. Establish the hostile
Charge with the shared native Lash setup; keep every cap/replacement assertion.
lock7-punishment-aegis (e48f3767, L7aegis2.review.md) stops the Storm-Heart
strike when a pre-effect paralyzes its attacker.
"""
import pytest
from combat import typed_executor as te
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.r1i_service_support import fixture, candidate, force_ai_candidate, charge_setup, commit_charge, immobilize_on_action, OWNER, FOE, SECOND

BODY = "TAL_LIGHTNING_LIGHTNING_GOD_BODY"
STORM = "TAL_LIGHTNING_STORM_HEART_ENGINE"


def next_owner(table, mid, commit):
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        commit(table.state(mid)["menu"]["end_turn"])


def answer_body(combat, mid, send, cid, *, auto=False, use=True, replace=True, off_turn=False):
    before = combat._load_session(mid).engine.state.model_dump(mode="json")
    answers, seen = [], []
    for _ in range(16):
        result = send(cid, answers, auto=auto)
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        p = result["reaction"]
        source = p["context"]["reaction_source_id"]
        seen.append(source)
        assert combat._load_session(mid).engine.state.model_dump(mode="json") == before
        assert send(cid, answers, auto=auto)["reaction"] == p
        a = {**p["context"], "selection": "USE"}
        if source.endswith("god_body_charge") or source.endswith("god_body_replace"):
            assert "Lightning-God Body" in p["moment"] and "Opportunity Attack" in p["moment"]
            assert "Owner" in p["moment"] and ("Second" if off_turn else "Foe") in p["moment"]
            if not (replace if source.endswith("god_body_replace") else use):
                a["selection"] = "DECLINE"
            else:
                a["option_ids"] = [p["choice"]["options"][0]["id"]]
        elif source.endswith("black_claw"):
            a["option_ids"] = ["move"]
        elif source == "choice:needle.rider_step":
            # Leave Second's reach so their missed OA offers Lightning-God Body.
            step = "cell:4,5"
            assert step in {option["id"] for option in p["choice"]["options"]}
            a["option_ids"] = [step]
        elif p.get("choice"):
            a["option_ids"] = [p["choice"]["options"][0]["id"]]
        else:
            # Only the second creature's missed OA is needed on off-turns.
            a["selection"] = "USE" if off_turn or p["context"]["reactor_id"] == FOE else "DECLINE"
        answers.append(a)
    assert result["status"] == "COMMITTED", result
    assert "choice:needle.god_body_charge" in seen, seen
    return before, seen


@pytest.mark.parametrize("use,replace", [(False, False), (True, False), (True, True)])
def test_body_charge_optional_cap_preview_reload(tmp_path, use, replace):
    combat, table, mid, send, commit = fixture(tmp_path, [BODY], owner_ac=500, owner_pb=1, bundle_transform=charge_setup)
    commit(candidate(table, mid, "Lightning-God Body"))
    next_owner(table, mid, commit)
    commit_charge(table, mid, send, SECOND)
    cid = next(o["candidate_id"] for o in table.state(mid)["menu"]["moves"] if o["destination"] == {"x": 3, "y": 8})
    before, seen = answer_body(combat, mid, send, cid, use=use, replace=replace)
    assert ("choice:needle.god_body_replace" in seen) == use
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert te.bears_mark(loaded.engine.state.actors[FOE], OWNER, "Charged") == (use and replace)
    assert te.bears_mark(loaded.engine.state.actors[SECOND], OWNER, "Charged") == (not (use and replace))
    if not (use and replace):
        assert loaded.engine.state.actors[SECOND].model_dump(mode="json")["conditions"] == before["actors"][SECOND]["conditions"]
    assert loaded.mechanical.replay()["status"] == "PASS"


def test_ai_body_charge_resolves_automatically_at_cap(tmp_path):
    combat, table, mid, send, commit = fixture(tmp_path, [BODY], owner_ac=500, owner_pb=1, bundle_transform=charge_setup)
    commit(candidate(table, mid, "Lightning-God Body"))
    next_owner(table, mid, commit)
    commit_charge(table, mid, send, SECOND)
    cid = next(o["candidate_id"] for o in table.state(mid)["menu"]["moves"] if o["destination"] == {"x": 3, "y": 8})
    force_ai_candidate(combat, mid, OWNER, cid)
    assert send(cid, auto=True)["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert te.bears_mark(loaded.engine.state.actors[FOE], OWNER, "Charged")
    assert not te.bears_mark(loaded.engine.state.actors[SECOND], OWNER, "Charged")
    assert loaded.mechanical.replay()["status"] == "PASS"


@pytest.mark.parametrize("auto_turn", [False, True])
@pytest.mark.parametrize("use,replace", [(False, False), (True, False), (True, True)])
def test_off_turn_body_charge_asks_owner_after_missed_oa(tmp_path, auto_turn, use, replace):
    combat, table, mid, send, commit = fixture(tmp_path, [BODY, "TAL_DAEMONIC_CULTIVATION_DEMON_SEED",
        "TAL_DAEMONIC_CULTIVATION_BLACK_CLAW_MANIFESTATION"], owner_ac=500, owner_pb=1, foe_ac=0, seed="R1I-CLAW", bundle_transform=charge_setup,
        positions={OWNER: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}, SECOND: {"x": 2, "y": 6}})
    for label in ["Demon Seed", "Black-Claw Manifestation", "Lightning-God Body"]:
        commit(candidate(table, mid, label))
        if label != "Lightning-God Body":
            next_owner(table, mid, commit)
    next_owner(table, mid, commit)
    commit_charge(table, mid, send, FOE)
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != FOE:
        commit(table.state(mid)["menu"]["end_turn"])
    cid = next(o["candidate_id"] for o in table.state(mid)["menu"]["moves"] if o["destination"] == {"x": 4, "y": 8})
    if auto_turn:
        force_ai_candidate(combat, mid, FOE, cid)
    answer_body(combat, mid, send, cid, auto=auto_turn, use=use, replace=replace, off_turn=True)
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert te.bears_mark(loaded.engine.state.actors[SECOND], OWNER, "Charged") == (use and replace)
    assert te.bears_mark(loaded.engine.state.actors[FOE], OWNER, "Charged") == (not (use and replace))
    assert loaded.mechanical.replay()["status"] == "PASS"


def test_black_claw_rider_answers_only_unarmed_or_natural_weapon_hits(tmp_path):
    """Printed: "when you hit with an Unarmed Strike or natural weapon" -- a melee weapon hit earns no menu."""
    combat, table, mid, send, commit = fixture(
        tmp_path, ["TAL_DAEMONIC_CULTIVATION_DEMON_SEED", "TAL_DAEMONIC_CULTIVATION_BLACK_CLAW_MANIFESTATION"],
        owner_pb=1, foe_ac=0, seed="R1I-CLAW-KINDS")
    commit(candidate(table, mid, "Demon Seed"))
    next_owner(table, mid, commit)
    commit(candidate(table, mid, "Black-Claw Manifestation"))
    owner = combat._load_session(mid).engine.state.actors[OWNER]
    condition = next(c for c in owner.conditions.values() if "black_claw" in c.condition_id)
    assert condition.data["spec"]["dealt_kinds"] == ["unarmed"]


def _claw_bundle_setup(setup):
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
    from combat.tabletop import normalize_map, to_battlefield

    arena.update(to_battlefield(normalize_map({
        "display_name": "Black-Claw climb yard", "width_squares": 12, "height_squares": 12,
        "background": {"style": "wood"},
        "walls": [{"shape": "rect", "points": [[1, 1], [6, 5]], "filled": False, "height_ft": 10}],
        "roofs": {"enabled": True, "height_ft": 10},
    })))


@pytest.mark.parametrize("setup", ["climb", "speed_two"])
def test_black_claw_step_climb_route_and_speed_cap(tmp_path, setup):
    """Printed: "move 5 feet" -- a Climb Speed opens the climb square, but extra movement cannot override effective Speed.

    At effective Speed 2 no five-foot square is offered or committed.
    """
    combat, table, mid, send, commit = fixture(
        tmp_path, ["TAL_DAEMONIC_CULTIVATION_DEMON_SEED", "TAL_DAEMONIC_CULTIVATION_BLACK_CLAW_MANIFESTATION"],
        foe_ac=0, seed="R1I-CLAW", bundle_transform=_claw_bundle_setup(setup),
        arena_edit=_add_roof if setup == "climb" else None)
    commit(candidate(table, mid, "Demon Seed"))
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        commit(table.state(mid)["menu"]["end_turn"])
    commit(candidate(table, mid, "Black-Claw Manifestation"))
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != FOE:
        commit(table.state(mid)["menu"]["end_turn"])
    engine = combat._load_session(mid).engine
    mover = engine.state.actors[OWNER]
    if setup == "climb":
        from combat import flight, roof_movement

        assert mover.position.z == 0 and flight.profile(engine, mover).speed_ft == 0
        assert roof_movement.profile(engine, mover).speed_ft == 30
    else:
        assert engine._effective_speed(mover) == 2
    before = engine.state.model_dump(mode="json")
    cid = next(o["candidate_id"] for o in table.state(mid)["menu"]["moves"] if o["destination"] == {"x": 4, "y": 8})
    answers, seen = [], []
    for _ in range(12):
        result = send(cid, answers)
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        p = result["reaction"]
        source = p["context"]["reaction_source_id"]
        seen.append(source)
        answer = {**p["context"], "selection": "USE"}
        if p.get("choice"):
            if source.endswith("black_claw"):
                answer["option_ids"] = ["move"]
            elif source.endswith("rider_step"):
                offered = {o["id"]: o["label"] for o in p["choice"]["options"]}
                assert offered["cell:3,6,1"] == "Climb to 3,6 at 5 feet altitude (5 feet of movement)"
                assert "cell:3,6,2" not in offered  # the ordinary Climb Speed cannot enlarge the grant
                answer["option_ids"] = ["cell:3,6,1"]
            else:
                answer["option_ids"] = [p["choice"]["options"][0]["id"]]
        answers.append(answer)
    assert result["status"] == "COMMITTED"
    assert "choice:needle.black_claw" in seen, seen
    assert ("choice:needle.rider_step" in seen) == (setup == "climb"), seen
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    owner = loaded.engine.state.actors[OWNER]
    recent = [e for e in loaded.engine.events if e.sequence > before["event_sequence"]]
    moves = [e for e in recent if e.event_type == "MOVEMENT_COMMITTED" and e.actor_id == OWNER]
    if setup == "climb":
        assert owner.position.model_dump(mode="json") == {"x": 3, "y": 6, "z": 1}
        move, = moves
        assert move.payload["movement_mode"] == "climb"
        assert move.payload["granted_cost_ft"] == 5
    else:
        assert owner.position.model_dump(mode="json") == before["actors"][OWNER]["position"]
        assert not moves
        assert loaded.engine._effective_speed(owner) == 2
    assert owner.movement_remaining_ft == before["actors"][OWNER]["movement_remaining_ft"]
    assert loaded.mechanical.replay()["status"] == "PASS"


def test_storm_step_paralyzed_during_triggering_action_commit_reload(tmp_path):
    """lock7-punishment-aegis, approved L7aegis2.review.md: no strike while Paralyzed."""
    def setup(bundles):
        charge_setup(bundles)
        immobilize_on_action("Lightning Lash: Jolt", "paralyzed")(bundles)
    combat, table, mid, send, commit = fixture(tmp_path, [STORM, "TAL_LIGHTNING_CRACKLING_ARROW"],
        foe_ac=0, bundle_transform=setup)
    commit_charge(table, mid, send, FOE)
    before = combat._load_session(mid).engine.state.actors[OWNER].model_copy(deep=True)
    sequence = combat._load_session(mid).engine.state.event_sequence
    cid = candidate(table, mid, "Lightning Lash: Jolt", FOE)
    answers, seen = [], []
    for _ in range(12):
        result = send(cid, answers)
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        p = result["reaction"]
        source = p["context"]["reaction_source_id"]
        seen.append(source)
        assert not source.endswith("storm_heart_step")
        a = {**p["context"], "selection": "USE"}
        if p.get("choice"):
            a["option_ids"] = ["move"] if source.endswith("storm_heart") else [p["choice"]["options"][0]["id"]]
        answers.append(a)
    # As in the Black Claw case, lock7-punishment-aegis (e48f3767,
    # L7aegis2.review.md) prevents a strike after its pre-effect paralyzes us.
    assert result["status"] == "COMMITTED" and "choice:needle.storm_heart" not in seen
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    owner = loaded.engine.state.actors[OWNER]
    assert owner.position == before.position and owner.movement_remaining_ft == before.movement_remaining_ft
    assert any(c.condition_id == "condition:typed.paralyzed" for c in owner.conditions.values())
    assert not any(e.event_type == "ATTACK_ROLLED" and e.actor_id == OWNER
                   for e in loaded.engine.events if e.sequence > sequence)
    assert loaded.mechanical.replay()["status"] == "PASS"
