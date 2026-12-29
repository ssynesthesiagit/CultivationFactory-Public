"""Whole fights through the same setup and action paths as the Table."""
import json

import pytest

from combat.fight_rules import ROWS, start
from combat.gate5_service import CombatService, CombatServiceError, FACTORY_ACTOR_PREFIX as P
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.table_act_support import end_turn
from tests.worker2_support import reload, settle, turn

QI = "resource:core.qi"
BLADE = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao"}]}}
PILL = "tianxia.talent.alchemy.restorative_energy_treacherous_pills_uncommon_recipes#qi_infusion_pill_stamina_boiling_pill"


def bout(root, rules, arts=(), *, pairs=False, auto=(), near=False, seed="BOUT"):
    combat = CombatService(ROOT, root)
    table = TabletopService(combat, root)
    ids = "abcd" if pairs else "ab"
    (root / "character_sheets").mkdir(exist_ok=True)
    for key in ids:
        data = sheet(arts if key == "a" else [], kit=BLADE, name=key, score=20 if key == "a" else 10)
        (root / "character_sheets" / f"{key}.json").write_text(json.dumps(data))
    land = combat.tabletop_maps.save({"display_name": "Court", "width_squares": 12, "height_squares": 8,
        "starts": {"team1": [[2, 3], [2, 4]], "team2": [[1 if near else 8, 3], [8, 4]]}})
    mid = start(combat, fight_rules=rules, project_ids=list(ids[::2]), opponent_actor_ids=[P+i for i in ids[1::2]],
        arena_id="battlefield:map." + land["map_id"], match_seed=seed, prefight={P+i: [] for i in ids},
        starts={P+"a": {"current_hp": 40, "cp": {QI: 20}}},
        control_modes={P+i: "MANUAL" for i in ids if i not in auto})["match_id"]
    texts = table.state(mid)["fight_rules"]
    assert texts == [ROWS[key]["text"] for key in rules]
    log = json.dumps(table.events(mid, 0)["events"])
    assert all(text in log for text in texts)
    return table, mid


def choices(table, mid):
    return table.combat._legal_candidates(table.combat._load_session(mid))


def test_the_gale_prices_each_direction_and_the_sky_lifts_the_fighter(tmp_path):
    table, mid = bout(tmp_path, ["heavy_metal", "east_wind", "slick_ground", "thin_air", "upfall"])
    turn(table, mid, P+"a")
    state = table.state(mid)
    load = state["carrying"][P+"a"]
    assert load["weight_lb"] == load["items"][0]["weight_lb"] == "6"
    rows = choices(table, mid)
    assert not any(c.display_name == "Dash" for c in rows)
    moves = {c.destination.x: c for c in rows if c.kind == "MOVE" and c.destination.y == 3}
    assert (moves[1].movement_cost_ft, moves[3].movement_cost_ft) == (15, 10)
    settle(table, mid, moves[1])
    assert reload(tmp_path, mid).state.actors[P+"a"].movement_remaining_ft == 15
    end_turn(table, mid)
    engine = reload(tmp_path, mid)
    assert any(e.actor_id == P+"a" and e.payload.get("destination", {}).get("z") == 2 for e in engine.events)
    assert any(e.actor_id == P+"a" and e.payload.get("fall_distance_ft") == 10 for e in engine.events)


def test_silence_fire_and_recovery_laws_in_a_pair_match(tmp_path):
    arts = ["FIRE_TAL_FIREBALL_ART", "TAL_BRUTE_THUNDEROUS_CLAP", "WARLEADER_BASE_FIERCE_SHOUT", "LIFE_BASE_MEND_THE_PULSE", PILL]
    table, mid = bout(tmp_path, ["no_fire", "silence", "dry_qi", "open_wounds", "two_on_two"], arts, pairs=True)
    for label in ("Fireball Art", "Thunderous Clap", "Mend the Pulse"):
        turn(table, mid, P+"a")
        rows = choices(table, mid)
        assert not any(c.display_name.startswith("Fierce Shout") for c in rows)
        cast = next(c for c in rows if c.display_name.startswith(label) and " + " not in c.display_name and
                    (c.destination is None or (c.destination.x, c.destination.y) == (8, 3)) and
                    (label != "Mend the Pulse" or c.target_ids == (P+"a",)))
        settle(table, mid, cast)
        if label == "Fireball Art":
            settle(table, mid, next(c for c in choices(table, mid) if c.display_name.startswith("Qi Infusion")))
            assert reload(tmp_path, mid).state.actors[P+"a"].resources[QI] == 15
        end_turn(table, mid)
    engine = reload(tmp_path, mid)
    hits = [e for e in engine.events if e.event_type == "DAMAGE_COMMITTED"]
    assert {"FIRE", "THUNDER"} <= {e.payload["damage_type"].upper() for e in hits}
    assert all(e.payload["hp_damage"] == 0 for e in hits)
    assert engine.state.actors[P+"a"].current_hp == 40
    assert not any(c.condition_id.endswith(".burning") for a in engine.state.actors.values() for c in a.conditions.values())


def test_first_blood_is_a_new_wound_and_bare_hands_can_still_win(tmp_path):
    with pytest.raises(CombatServiceError):
        bout(tmp_path, ["two_on_two"])
    table, mid = bout(tmp_path, ["first_blood", "no_qi", "no_weapons"], ["FIRE_TAL_FIREBALL_ART"], near=True, auto="ab")
    rows = choices(table, mid)
    assert rows[0].actor_id == P+"a"
    assert not any(c.display_name.startswith(("Fireball Art", "Dao (")) for c in rows)
    for _ in range(16):
        settle(table, mid, None, auto=True)
        if table.combat._load_session(mid).engine.state.terminal_result:
            break
    engine = reload(tmp_path, mid)
    first = next(e for e in engine.events if e.event_type == "DAMAGE_COMMITTED" and e.payload["hp_damage"])
    assert engine.state.terminal_result.winning_team_id != engine.state.actors[first.target_ids[0]].team_id
    assert "first hit point" in engine.state.terminal_result.reason


def test_a_computer_pushes_its_rival_out(tmp_path):
    table, mid = bout(tmp_path, ["ring_out"], near=True, auto="a")
    turn(table, mid, P+"a")
    settle(table, mid, None, auto=True)
    engine = reload(tmp_path, mid)
    assert engine.state.actors[P+"b"].position.x == 0
    assert engine.state.terminal_result.winning_team_id == "team:factory"
    assert "ring" in engine.state.terminal_result.reason


def test_the_defender_hides_in_darkness_and_wins_at_ten(tmp_path):
    table, mid = bout(tmp_path, ["short_sight", "hold_ten"], auto="a")
    for _ in range(40):
        engine = table.combat._load_session(mid).engine
        if engine.state.terminal_result:
            break
        if engine.state.current_actor_id == P+"a":
            settle(table, mid, None, auto=True)
        else:
            end_turn(table, mid)
    engine = reload(tmp_path, mid)
    assert any(e.payload.get("condition_id") == "condition:typed.hidden" for e in engine.events)
    assert engine.state.round_number == 10
    assert engine.state.terminal_result.winning_team_id == "team:factory"
