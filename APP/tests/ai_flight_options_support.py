"""Shared flyer fight for the AI-flight seat tests: real flyer menus and persisted seat actions; offline, no browsers."""

from agent_seats.action_options import expand_menu
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop import normalize_map
from combat.tabletop import to_battlefield
from combat.tabletop_service import TabletopService
from tests.h1_support import sheet
from tests.h1_support import ROOT
from tests.test_agent_seats import raw_state
from tests.test_agent_seats import runner_for


FLYER, GROUND, AIR = ["actor:factory.aiflight-" + name for name in ("flyer", "ground", "air")]


def flyer_fight(tmp_path, height=0, *, flyer_kit=None):
    """Native Fly Speed, ground/air foes and a finite wall in a real saved table."""
    bundles = []
    for aid in (FLYER, GROUND, AIR):
        doc = sheet(["TAL_AIR_WIND_BORNE_BODY"] if aid == FLYER else [],
                    kit=flyer_kit if aid == FLYER else None)
        doc["identity"]["display_name"] = aid.rsplit('-', 1)[-1].title()
        bundle = compile_character(doc, actor_id=aid)
        if aid != GROUND:
            bundle["actor_template"].update(fly_speed_ft=30, hover=True)
        bundles.append(bundle)
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    arena = to_battlefield(normalize_map({"display_name": "Flight yard", "width_squares": 10,
        "height_squares": 8, "walls": [{"shape": "line", "points": [[5, 0], [5, 8]], "height_ft": 10}],
        "starts": {"team1": [[3, 4]], "team2": [[4, 4], [7, 4]]}}))
    mid = combat._finish_factory_match(bundles, [FLYER, GROUND, AIR],
        {FLYER: "team:a", GROUND: "team:b", AIR: "team:b"},
        {FLYER: {"x": 3, "y": 4, "z": height}, GROUND: {"x": 4, "y": 4}, AIR: {"x": 7, "y": 4, "z": 6}},
        arena, [FLYER, GROUND, AIR], [], control_modes={a: "MANUAL" for a in (FLYER, GROUND, AIR)},
        match_seed="AIFLIGHT", display_name="Flight options", maximum_rounds=10)["match_id"]
    runner, _ = runner_for(tmp_path, table)
    while raw_state(runner, mid)["menu"]["actor_id"] != FLYER:
        state = raw_state(runner, mid)
        menu = state["menu"]
        assert table.act(mid, menu["end_turn"], menu["decision_id"], menu["state_version"], state["last_sequence"])["status"] == "COMMITTED"
    return combat, table, mid, runner


def menu_frame(combat, mid, runner):
    state = raw_state(runner, mid)
    session = combat._load_session(mid)
    view, known = runner.own_view(mid, state, FLYER, session)
    options = expand_menu(runner._menu(state, known), session.engine, view)
    ranked, scores = [], {}
    builtin, _ = runner._builtin(mid, session, known, options, view["visible_cells"], ranked, scores)
    legal = {k: v["description"] for k, v in options.items()}
    return view, legal, builtin, ranked, scores
