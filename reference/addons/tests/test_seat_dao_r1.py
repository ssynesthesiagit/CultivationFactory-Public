"""Real Factory menus and persisted target choices; no GUI or inference."""
import json
import re

import pytest

from agent_seats import choices
from combat.factory_compiler import compile_character
from combat.gate4_controller import LocalDeterministicController
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.placement_support import square_candidate
from tests.test_agent_seats import runner_for, raw_state
from tests.test_seat_choices import configure

ME, LEFT, RIGHT = "actor:factory.dao", "actor:factory.guard1", "actor:factory.guard2"


def real_fight(tmp_path, *, attack_line=False):
    mids = ["AIR_BASE_GATHER_CURRENT", "tianxia.path.body_refining.feature.extra_attack"]
    if attack_line:
        mids += ["tianxia.subpath.body.still_water_draw_body.feature.drawn_from_stillness",
                 "tianxia.subpath.body.still_water_draw_body.feature.one_breath_three_horizons"]
    docs = [sheet(mids, cl=18, primary="Stamina", kit={"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao"}]}}),
            sheet([], cl=18), sheet([], cl=18)]
    docs[0]["path_and_subpath"]["path_record_ids"] = ["tianxia.path.body_refining"]
    bundles = [compile_character(d, actor_id=a, reaction_plan={"ask": True})
               for d, a in zip(docs, (ME, LEFT, RIGHT))]
    for bundle, name in zip(bundles, ("Air fighter", "Guard", "Guard")):
        bundle["actor_template"]["display_name"] = name
    combat = CombatService(ROOT, tmp_path)
    combat.controller = LocalDeterministicController()
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(bundles, [ME, LEFT, RIGHT],
        {ME: "team:factory", LEFT: "team:opponents", RIGHT: "team:opponents"},
        {ME: {"x": 3, "y": 6}, LEFT: {"x": 4, "y": 6}, RIGHT: {"x": 3, "y": 7}},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"], [ME], [LEFT, RIGHT],
        control_modes={a: "MANUAL" for a in (ME, LEFT, RIGHT)}, match_seed="DAO-R1",
        display_name="Seat target regression", maximum_rounds=10)["match_id"]
    while table.state(mid)["menu"]["actor_id"] != ME:
        state = table.state(mid); menu = state["menu"]
        table.act(mid, menu["end_turn"], menu["decision_id"], menu["state_version"], state["last_sequence"], [])
    return combat, table, mid


def menu_frame(runner, combat, mid):
    state = raw_state(runner, mid)
    view, known = runner.own_view(mid, state, ME, combat._load_session(mid))
    menu = runner._menu(state, known)
    legal = {k: v["description"] for k, v in menu.items()}
    return view, legal










def test_same_named_targets_seat_commit_reload(tmp_path):
    combat, table, mid = real_fight(tmp_path, attack_line=True)
    state = table.state(mid); menu = state["menu"]
    group = next(g for g in menu["actions"] if g["label"].startswith("One Breath, Three Horizons"))
    cid = square_candidate(table, mid, group["label"], (8, 6))
    answers = []
    def send():
        return table.act(mid, cid, menu["decision_id"], menu["state_version"], state["last_sequence"], answers)
    result = send()
    while result["status"] == "REACTION_REQUIRED" and result["reaction"]["context"]["reaction_source_id"] != "choice:needle.attack_line_attack":
        prompt = result["reaction"]; choice = prompt.get("choice") or {}
        decline = choice.get("allow_decline", True)
        answers.append({**prompt["context"], "selection": "DECLINE" if decline else "USE",
                        "option_ids": [] if decline else [choice["options"][0]["id"]], "spend": 0})
        result = send()
    assert result["status"] == "REACTION_REQUIRED"
    assert result["reaction"]["context"]["reaction_source_id"] == "choice:needle.attack_line_attack"
    prompts = []
    def provider(config, prompt, png):
        prompts.append(prompt)
        if "Attack whom?" in prompt:
            assert "Guard (at 4,6)" in prompt and "Guard (at 3,7)" in prompt
            return next(line[0] for line in prompt.splitlines() if ") Use: Guard (at 3,7)" in line), None
        return next(line[0] for line in prompt.splitlines() if ") Pass;" in line), None
    runner, _ = runner_for(tmp_path, table, provider, timeout=10)
    configure(runner)
    runner.set_seat(mid, ME, "MODEL", "fake")
    steps = 0
    while raw_state(runner, mid).get("pending_action"):
        assert steps < 8
        assert runner.drive(mid, max_steps=1) == 1
        steps += 1
    assert prompts and all(len(p.encode()) <= 800 and "Dao:" in p for p in prompts)
    records = runner.decisions(mid)
    assert all(not r["fallback"] for r in records)
    assert all("dao_policy_top2" in r for r in records)
    assert all(r["dao_policy_top2"][0] == r["built_in_pick"] and
               r["dao_policy_top2"][1]["selection"] == "DECLINE" for r in records)
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    attacks = [e for e in loaded.engine.events if e.event_type == "ATTACK_ROLLED" and e.actor_id == ME]
    assert attacks and all(e.target_ids == (RIGHT,) for e in attacks)
    assert loaded.verify()["status"] == loaded.mechanical.replay()["status"] == "PASS"
