"""Black-Claw rider answers at the table, and a paralyzed Storm-Heart owner makes no strike.

riders/c13 (14cd285f, approved C13r3.review.md, merged 51edf97d)
restricts Gather Charge to its printed willing recipients. Establish the hostile
Charge with the shared native Lash setup; keep every cap/replacement assertion.
lock7-punishment-aegis (e48f3767, L7aegis2.review.md) stops the Storm-Heart
strike when a pre-effect paralyzes its attacker.

The Lightning-God Body missed-Opportunity-Attack Charge tests that stood here
were removed (MAINREDMUSE150): that offer lived only in the lightning riders
add-on, which STRIPALL moved to reference/addons/combat/ext/lightning_riders.py.
No engine code in APP/combat asks ``choice:needle.god_body_charge`` any more.
"""
import pytest
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.r1i_service_support import fixture, candidate, charge_setup, commit_charge, immobilize_on_action, OWNER, FOE

STORM = "tianxia.talent.lightning.core_circuit_storm_techniques#storm_heart_engine"


def next_owner(table, mid, commit):
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        commit(table.state(mid)["menu"]["end_turn"])


def test_black_claw_rider_answers_only_unarmed_or_natural_weapon_hits(tmp_path):
    """Printed: "when you hit with an Unarmed Strike or natural weapon" -- a melee weapon hit earns no menu."""
    combat, table, mid, send, commit = fixture(
        tmp_path, ["TAL_DAEMONIC_CULTIVATION_DEMON_SEED", "tianxia.talent.daemonic_cultivation.black_claw_manifestation_dread_appetite_demon_mark"],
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
        tmp_path, ["TAL_DAEMONIC_CULTIVATION_DEMON_SEED", "tianxia.talent.daemonic_cultivation.black_claw_manifestation_dread_appetite_demon_mark"],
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
    combat, table, mid, send, commit = fixture(tmp_path, [STORM, "tianxia.talent.lightning.crackling_arrow_charged_needle_0_cp_or_1_charge#crackling_arrow"],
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
