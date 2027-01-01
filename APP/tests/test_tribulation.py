"""A trial is an ordinary table fight, including after a cold load."""
from combat import tribulation as storm
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.table_act_support import end_turn
from tests.worker2_support import reload, settle


ME = "actor:factory.trial-lu"


def trial(root, hp, *, mode="MANUAL", cl=25, seed="storm", **options):
    combat = CombatService(ROOT, root)
    page = sheet(["tianxia.talent.earth.humble_wall_action_30_ft_1_min_1_cp"], cl=cl, name="Lu", score=24)
    page["ability_scores_and_statistics"]["hit_points"]["maximum"] = hp
    land = combat.tabletop_maps.save({"display_name": "Court", "width_squares": 15, "height_squares": 15,
        "starts": {"team1": [[7, 7]], "team2": [[14, 14]]}})
    mid = storm.start(combat, project_ids=["trial-lu"], guests={ME: page}, match_seed=seed, control_modes={ME:mode},
                      arena_id="battlefield:map." + land["map_id"], **options)["match_id"]
    table = TabletopService(combat, root)
    table.buttons.save_token_look("trial-lu", "Lu")
    return table, mid


def test_surviving_the_three_waves_and_ascending(tmp_path):
    table, mid = trial(tmp_path, 650, preparation=70)
    sides = [(7, 1), (13, 7), (7, 13), (1, 7)]
    for i, count in enumerate(storm.DATA["gates"]["25"]["eyes"]):
        state = table.state(mid)
        view = state["trial"]
        assert {row["entity_id"] for row in state["presentation"]["actors"]} == {ME, *view["eyes"]}
        assert view["deed"] == {"x":7, "y":7}
        assert [(at["x"], at["y"]) for at in view["eyes"].values()] == sides[i:i+count]
        assert f"{count} eye" in view["text"]
        end_turn(table, mid)
        engine = reload(tmp_path, mid)
    assert len([e for e in engine.events if e.event_type == "SAVE_ROLLED" and e.source_definition_id == storm.SOURCE]) == 3
    assert storm.outcome(engine)["ascended"] and engine.state.actors[ME].current_hp == engine.state.actors[ME].maximum_hp


def test_the_storm_stops_at_zero(tmp_path):
    from tests.test_low_words import _ritual
    bond = _ritual("432.sworn_siblings_cups")
    bond.my_turn_ends()
    before = bond.ally.current_hp
    storm._hurt(bond.e, bond.me, 12, "FIRE")
    assert bond.ally.current_hp == before

    table, mid = trial(tmp_path, 180)
    end_turn(table, mid)
    end_turn(table, mid)
    engine = reload(tmp_path, mid)
    assert engine.state.actors[ME].life_state == "STABLE"
    assert storm.outcome(engine)["exhaustion"] == 3
    assert not any(r.reason == "Breakthrough" for r in engine.rolls)


def test_attack_the_eye_and_intercept(tmp_path):
    table, mid = trial(tmp_path, 500, cl=30, seed="storm-5", deed="rescue", direction=1)
    engine = reload(tmp_path, mid)
    step = next(c for c in engine.legal_candidates() if c.kind == "MOVE" and c.destination.x == 9 and c.destination.y == 7)
    settle(table, mid, step)
    engine = reload(tmp_path, mid)
    lines = storm.approaches(engine)
    caught = next(aid for aid, line in lines.items() if storm.intercepted(line, storm.hero(engine).position))
    shots = [c for c in engine.legal_candidates() if c.display_name == "Weight-Seeking Clod"]
    assert caught not in storm.tactics(engine, storm.hero(engine), shots)[0].target_ids
    shot = next(c for c in shots if caught in c.target_ids)
    settle(table, mid, shot)
    end_turn(table, mid)
    engine = reload(tmp_path, mid)
    strike = next(e.payload for e in engine.events if "intercepted" in e.payload)
    assert strike["intercepted"] == strike["broken"] == [caught]
    assert strike["amount"] == strike["roll"] * 3 // 4
    assert all(engine.state.actors[aid].current_hp == engine.state.actors[aid].maximum_hp for aid in storm.approaches(engine))


def test_computer_gets_between_the_eye_and_the_deed(tmp_path):
    table, mid = trial(tmp_path, 400, mode="LOCAL_AUTO")
    settle(table, mid, None, auto=True)
    engine = reload(tmp_path, mid)
    assert any(storm.intercepted(line, storm.hero(engine).position) for line in storm.approaches(engine).values())
