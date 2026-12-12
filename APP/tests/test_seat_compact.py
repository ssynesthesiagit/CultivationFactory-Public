"""Small-model profile: bounded prompts, scored menus and persisted transport."""
import json

import pytest

from agent_seats import SeatRunner
from agent_seats.action_options import expand_menu
from agent_seats.compact import PROMPT_BUDGET, TINY_PROMPT_BUDGET, select_menu
from agent_seats.menu_pages import RankedPages
from agent_seats.protocol import build_prompt, parse_reply, validate_answer
from agent_seats.providers import ProviderRegistry
from combat.gate4_controller import LocalDeterministicController
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT
from tests.test_agent_seats import runner_for, raw_state
from tests.test_hunt5_player_choices import fixture, FOE, PLAYER


def frame(prompt):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            assert key not in result, f"Duplicate prompt key: {key}"
            result[key] = value
        return result
    return json.loads(prompt.split("\n", 1)[1], object_pairs_hook=unique_object)


def large_fight():
    """Largest profile stress fixture: 100x100 observed map, 10,002 legal choices."""
    own = {"entity_id": "me", "display_name": "Fighter", "position": {"x": 50, "y": 50},
           "resources": {"Stamina": 7}, "action_available": True}
    nearby = {"entity_id": "near", "display_name": "Nearby foe", "position": {"x": 51, "y": 50},
              "hit_points": 20, "resources": {"private-secret": 99}}
    far = {"entity_id": "far", "display_name": "Distant foe", "position": {"x": 99, "y": 99}}
    view = {"fighter": "me", "round": 1, "actors": [own, nearby, far], "dao": {"role": ["Defender"]},
            "last_seen": [{"position": {"x": 90, "y": 90}, "round": 0}],
            "map": {"width": 100, "height": 100,
                    "terrain": [{"name": "Rough ground", "cells": [[x, y] for x in range(100) for y in range(100)]}],
                    "trees": [{"name": "Tree trunk: blocks movement and sight", "cells": [[49, 50], [90, 90]]}],
                    "walls": [{"points": [[49000, 50000], [50000, 50000]], "filled": False},
                              {"points": [[90000, 90000], [91000, 90000]], "filled": False}]}}
    legal = {f"move-{x}-{y}": {"action": "Move", "source": "Move", "targets": [],
                               "destination": {"x": x, "y": y}, "options": []}
             for x in range(100) for y in range(100)}
    legal.update(hit={"action": "Attack", "source": "weapon", "targets": ["near"],
                      "description": "Attack a creature in reach.", "cost_label": "No Stamina cost", "economy": "Action"},
                 end={"action": "End turn", "source": "End turn", "targets": []})
    return view, legal


def test_largest_profile_fixture_budget_determinism_own_view_and_scripted_parse():
    view, legal = large_fight()
    ranked = ["hit", *sorted(k for k in legal if k.startswith("move")), "end"]
    prompt = build_prompt(view, legal, "hit", "Hit", "TURN", 32, None, "compact", ranked)
    assert prompt == build_prompt(view, legal, "hit", "Hit", "TURN", 32, None, "compact", ranked)
    assert len(prompt) <= PROMPT_BUDGET
    assert len(build_prompt(view, legal, "hit", "Hit", "TURN")) > 1000000
    data = frame(prompt)
    assert {"hit", "end"} <= set(data["legal_menu"])
    assert data["reply_schema"]["properties"]["plan"]["maxItems"] == 3
    assert {a["entity_id"] for a in data["state"]["actors"]} == {"me", "near"}
    assert "private-secret" not in prompt and "Distant foe" not in prompt and "last_seen" not in prompt
    assert data["state"]["actors"][0]["resources"] == {"Stamina": 7}
    assert data["visible_map"]["window"] == [44, 44, 56, 56]
    assert data["visible_map"]["trees"][0]["cell_runs"] == [[50, 49, 49]]
    assert len(data["visible_map"]["walls"]) == 1
    reply = 'My choice:\n' + json.dumps(data["worked_example"])[:-1] + ',}\nReady.'
    assert validate_answer(parse_reply(reply), data["legal_menu"], "TURN", 3) == {"plan": ["hit", "end"]}


def test_ranked_menu_retains_top_groups_and_multiple_destinations():
    _, legal = large_fight()
    legal.update({f"spell-{i}": {"action": f"Spell {i}", "source": f"spell-{i}", "targets": []} for i in range(20)})
    ranked = ["spell-9", "move-50-51", "move-51-50", "move-52-50", *[f"spell-{i}" for i in range(20)]]
    menu = select_menu(legal, "hit", ranked)
    assert list(menu)[:5] == ["hit", "end", "spell-9", "move-50-51", "move-51-50"]
    assert "move-52-50" not in menu
    assert len({v["source"] for v in menu.values()}) == 6
    assert "spell-19" not in menu


@pytest.mark.parametrize("profile", [None, "full", "compact"])
def test_registry_profile_default_and_selection(tmp_path, profile):
    path = tmp_path / "providers.json"
    row = {"id": "fake", "kind": "local", "base_url": "http://localhost:1", "model": "fake"}
    if profile is not None:
        row["prompt_profile"] = profile
    path.write_text(json.dumps({"providers": [row]}))
    assert ProviderRegistry(path).load()["fake"]["prompt_profile"] == (profile or "full")
    for invalid in ["small", False, [], None]:
        path.write_text(json.dumps({"providers": [dict(row, prompt_profile=invalid)]}))
        with pytest.raises(ValueError):
            ProviderRegistry(path).load()


def set_compact(runner):
    path = runner.registry.path
    config = json.loads(path.read_text())
    config["providers"][0].update(prompt_profile="compact", max_plan_length=32, vision=True)
    path.write_text(json.dumps(config))


@pytest.mark.parametrize("mechanic", ["AIR_BASE_GATHER_CURRENT", "TAL_FENCING_FOOTWORK"])
def test_real_table_compact_scoring_repair_commit_reload(tmp_path, mechanic, monkeypatch):
    from combat import embedding_rank, menu_rank

    def offline(*_):
        raise OSError("offline test transport")

    monkeypatch.setenv("CF_EMBED_MENU", "1")
    monkeypatch.setattr(menu_rank, "_CLIENT", embedding_rank.EmbeddingClient(transport=offline))
    gather = mechanic == "AIR_BASE_GATHER_CURRENT"
    combat, table, mid, *_ = fixture(tmp_path, mechanic)
    combat.controller = LocalDeterministicController()
    prompts = []
    placement = []
    suggested_cells = []
    turn_more = []
    reaction_more = []
    def scripted(config, prompt, png):
        assert not config["vision"] and png is None
        prompts.append(prompt)
        if len(prompts) == 1:
            return "invalid", None
        data = frame(prompt)
        answer = data["worked_example"]
        if data["decision_kind"] == "REACTION":
            choice = data["legal_menu"]["choice"]
            if not suggested_cells:
                suggested = next(o for o in choice["options"] if o["id"] == answer["option_ids"][0])
                suggested_cells.append(suggested["cell"])
            if gather and "Reply MORE" in prompt.split("\n", 1)[0]:
                reaction_more.append(prompt)
                return "MORE", None
            option = next(o for o in choice["options"] if o["cell"] != suggested_cells[0])
            answer["option_ids"] = [option["id"]]
            placement.append(option["cell"])
        elif gather:
            menu = data["legal_menu"]
            current = next((k for k, option in menu.items()
                            if option["action"].split(":", 1)[0] == "Gather Current"), None)
            if current is None:
                assert "Reply MORE" in prompt.split("\n", 1)[0], menu
                turn_more.append(prompt)
                return "MORE", None
            end = next(k for k, option in menu.items() if option["action"] == "End turn")
            answer = {"plan": [current, end]}
        return "My choice:\n" + json.dumps(answer)[:-1] + ",}\nReady.", None
    runner, _ = runner_for(tmp_path, table, scripted, timeout=10)
    set_compact(runner)
    # Give the high-menu fighter its own current turn before model assignment.
    state = raw_state(runner, mid)
    table.act(mid, state["menu"]["end_turn"], state["menu"]["decision_id"], state["menu"]["state_version"], state["last_sequence"], [])
    state = raw_state(runner, mid)
    session = combat._load_session(mid)
    view, known = runner.own_view(mid, state, PLAYER, session)
    # Mirror _prepare_step: expanded seat options are what _builtin scores.
    options = expand_menu(runner._menu(state, known), session.engine, view,
                          candidates=runner.table.combat._legal_candidates(session))
    ranked = []
    builtin, reason = runner._builtin(mid, session, known, options, view["visible_cells"], ranked,
                                     ranked_slots=state["menu"].get("ranked_slots"))
    assert ranked[0] == builtin and len(ranked) > 2
    legal = {k: v["description"] for k, v in options.items()}
    full = build_prompt(view, legal, builtin, reason, "TURN")
    compact = build_prompt(view, legal, builtin, reason, "TURN", 32, None, "compact", ranked)
    assert len(compact) <= PROMPT_BUDGET and len(compact) < len(full)
    print(f"OFFLINE {mechanic}: choices={len(legal)} full={len(full)} compact={len(compact)}")
    runner.set_seat(mid, PLAYER, "MODEL", "fake")
    assert runner.drive(mid, max_steps=1) == 1
    turn, first_step = runner.decisions(mid)
    assert not turn["fallback"], turn
    picker = first_step["status"] == "REACTION_REQUIRED"
    if gather:
        assert turn["chosen_menu"][0]["action"].split(":", 1)[0] == "Gather Current"
        assert picker, first_step
    if picker:
        pending = raw_state(runner, mid)["pending_action"]
        assert pending["reaction"]["context"]["reaction_source_id"] == "choice:placement_menu.square"
    assert runner.drive(mid, max_steps=1) == 1
    decisions = runner.decisions(mid)
    dispatched = [frame(p) for p in prompts]
    sizes = [(data["decision_kind"], len(p)) for data, p in zip(dispatched, prompts)]
    reaction_sizes = [size for kind, size in sizes if kind == "REACTION"]
    print(f"OFFLINE {mechanic}: dispatched chars={sizes}; chosen turn key={turn['chosen'][0]}; "
          f"reaction pages={len(reaction_sizes)}; largest reaction={max(reaction_sizes, default=0)} chars")
    assert [row["kind"] for row in decisions if row["kind"] != "STEP"] == (
        ["TURN", "REACTION"] if picker else ["TURN"])
    if picker:
        reaction = next(row for row in decisions if row["kind"] == "REACTION")
        assert not reaction["fallback"] and reaction["invalid_replies"] == 0, reaction
        assert reaction["attempts"] == len(reaction_sizes)
    if gather:
        assert reaction_more
    assert len(prompts) == 2 + len(turn_more) + len(reaction_more) + int(picker)
    assert all(len(p) <= PROMPT_BUDGET for p in prompts)
    assert turn["attempts"] == 2 + len(turn_more) and turn["invalid_replies"] == 1
    assert ["repair" in data for data in dispatched] == [False, True] + [False] * (len(prompts) - 2)
    if picker:
        assert len(placement) == 1
        assert placement[0] != suggested_cells[0]
        reaction_pages = [data["legal_menu"]["choice"] for data in dispatched if data["decision_kind"] == "REACTION"]
        native = pending["reaction"]["choice"]
        browser_fields = {"space_map", "map_pick"}
        assert browser_fields <= native.keys()
        assert all(browser_fields.isdisjoint(page) for page in reaction_pages)
        offered = [o for page in reaction_pages for o in page["options"]]
        assert len(offered) == len(native["options"])
        assert sorted(json.dumps(o["cell"], sort_keys=True) for o in offered) == sorted(
            json.dumps(o["cell"], sort_keys=True) for o in native["options"])
    reopened = TabletopService(CombatService(ROOT, tmp_path), tmp_path)
    assert reopened.state(mid)["last_sequence"] > state["last_sequence"]
    saved = reopened.combat._load_session(mid)
    assert saved.verify()["status"] == saved.mechanical.replay()["status"] == "PASS"
    if picker:
        cell = placement[0]
        assert any(z.center.x == cell["x"] and z.center.y == cell["y"]
                   and z.center.z == cell.get("z", 0) for z in saved.engine.state.zones.values())
        assert not saved.engine.state.actors[PLAYER].bonus_action_available


def test_oversized_mandatory_frame_falls_back_without_dispatch(tmp_path):
    _, table, mid, *_ = fixture(tmp_path, "AIR_BASE_GATHER_CURRENT")
    runner, fake = runner_for(tmp_path, table)
    set_compact(runner)
    view, legal = large_fight()
    legal["hit"]["description"] = "Too large " * 2000
    answer = runner._decide(mid, FOE, {"provider_id": "fake"}, view, legal, "hit", "Hit", "TURN")
    assert answer == {"plan": ["hit"], "fallback": True}
    assert not fake.prompts


def test_compact_reaction_preserves_offered_choices_and_costs():
    view, _ = large_fight()
    legal = {"ability": "Footwork", "trigger": "Nearby foe attacks you", "affected": "Fighter",
             "choice": {"minimum": 1, "maximum": 1, "allow_decline": False,
                        "options": [{"id": "stay", "label": "Stay put; spend 1 Martial Focus"}]},
             "spend_options": [0]}
    builtin = {"selection": "USE", "option_ids": ["stay"], "spend": 0}
    prompt = build_prompt(view, legal, builtin, "", "REACTION", 32, "Use required options", "compact")
    assert len(prompt) <= PROMPT_BUDGET
    data = frame(prompt)
    assert data["legal_menu"] == legal
    assert validate_answer(data["worked_example"], legal, "REACTION") == builtin


def test_distant_selected_target_retained_and_low_ranked_large_prose_removed():
    view, legal = large_fight()
    legal["shot"] = {"action": "Bow attack", "source": "bow", "targets": ["far"], "cost_label": "Action"}
    legal["huge"] = {"action": "Other action", "source": "other", "targets": [], "description": "long " * 4000}
    prompt = build_prompt(view, legal, "hit", "Hit", "TURN", 32, None, "compact", ["shot", "huge"])
    data = frame(prompt)
    assert len(prompt) <= PROMPT_BUDGET and "huge" not in data["legal_menu"]
    assert {"hit", "end", "shot"} == set(data["legal_menu"])
    assert "far" in {a["entity_id"] for a in data["state"]["actors"]}


def test_runner_rejects_unoffered_key_and_overlength_plan(tmp_path):
    _, table, mid, *_ = fixture(tmp_path, "AIR_BASE_GATHER_CURRENT")
    view, legal = large_fight()
    calls = []
    def bad(config, prompt, png):
        calls.append(prompt)
        return json.dumps({"plan": ["move-99-99", "end"]} if len(calls) == 1
                          else {"plan": ["hit", "hit", "hit", "end"]}), None
    runner, _ = runner_for(tmp_path, table, bad, timeout=10)
    set_compact(runner)
    answer = runner._decide(mid, FOE, {"provider_id": "fake"}, view, legal, "hit", "Hit", "TURN")
    assert answer["fallback"] and len(calls) == 2
    assert runner.decisions(mid)[0]["invalid_replies"] == 2


@pytest.mark.parametrize("profile,budget", [("compact", PROMPT_BUDGET), ("tiny", TINY_PROMPT_BUDGET)])
@pytest.mark.parametrize("more", [True, False], ids=["has-more", "final-page"])
def test_paged_no_primer_near_cap_dispatches(tmp_path, monkeypatch, profile, budget, more):
    from combat import menu_rank

    mid = "synthetic"
    view = {"fighter": "me", "round": 1,
            "actors": [{"entity_id": "me", "display_name": "Fighter", "position": {"x": 1, "y": 1}}],
            "map": {"width": 10 if more else 3, "height": 10 if more else 3}}
    moves = [f"move-{i}" for i in range(6)] if more else []
    legal = {key: {"action": "Move", "source": "Move", "targets": [],
                   "destination": {"x": i, "y": 1}} for i, key in enumerate(moves)}
    legal["hit"] = {"action": "Attack", "source": "weapon", "targets": []}
    legal["end"] = {"action": "End turn", "source": "End turn", "targets": []}
    ranked = ["hit", *moves]
    pages = RankedPages(legal, ranked, "hit", 4)
    view["actors"][0]["padding"] = ""
    base = build_prompt(view, pages.display_menu(), "hit", "", "TURN", 3, None, profile, ranked)
    steps_note = (" You may reply with active steps without End to build a plan; "
                  "choose End explicitly to finish. Steps already chosen: []. Reply DETAILS followed by a current menu key "
                  "to read its next full rules page without acting.")
    headroom = 40 if more else len(steps_note)
    view["actors"][0]["padding"] = "x" * (budget - headroom - len(base))
    unnoted = build_prompt(view, pages.display_menu(), "hit", "", "TURN", 3, None, profile, ranked)
    assert len(unnoted) == budget - headroom

    prompts = []
    def model(config, prompt, png):
        prompts.append(prompt)
        return json.dumps({"plan": ["hit", "end"]}), None

    class Table:
        def _match_dir(self, match_id):
            return tmp_path

    registry = tmp_path / "providers.json"
    registry.write_text(json.dumps({"providers": [{"id": "fake", "kind": "local", "model": "offline",
        "base_url": "http://127.0.0.1:1/v1", "timeout_s": 10, "prompt_profile": profile}]}))
    runner = SeatRunner(Table(), registry=ProviderRegistry(registry), provider=model, background=False)
    monkeypatch.setattr(menu_rank, "enabled", lambda: True)
    answer = runner._decide(mid, "me", {"provider_id": "fake"}, view, legal,
                            "hit", "", "TURN", ranked, slot_ranked=True)
    assert answer == {"plan": ["hit", "end"], "fallback": False}, runner.decisions(mid)
    assert len(prompts) == 1 and len(prompts[0]) <= budget
    instructions = prompts[0].split("\n", 1)[0]
    assert ("Reply MORE" in instructions) == more
    assert instructions.endswith(steps_note)
    if not more:
        assert len(prompts[0]) == budget


def test_mandatory_reaction_pages_offer_every_ranked_option_once(tmp_path):
    view = {"fighter": "me", "round": 1, "actors": [{"entity_id": "me", "display_name": "Fighter"}]}
    rows = [{"id": f"option:{i}", "label": f"Square {i}", "cell": {"x": i, "y": 0},
             "description": "Complete option details. " * (i % 11 + 25)} for i in range(1, 25)]
    legal = {"ability": "Choose two squares", "spend_options": [0],
             "choice": {"options": rows, "minimum": 2, "maximum": 2, "allow_decline": False,
                        "preferred": ["option:24", "option:21"]}}
    builtin = {"selection": "USE", "option_ids": ["option:24", "option:21"], "spend": 0}
    ranking = [builtin, {**builtin, "option_ids": ["option:23", "option:22"]}]
    ordered = list(dict.fromkeys([*builtin["option_ids"], *ranking[1]["option_ids"], *(o["id"] for o in rows)]))
    seen, sizes = [], []

    def model(config, prompt, png):
        instructions, payload = prompt.split("\n", 1)
        options = json.loads(payload)["legal_menu"]["choice"]["options"]
        assert options and len(prompt) <= PROMPT_BUDGET
        sizes.append(len(prompt))
        seen.extend(options)
        if "Reply MORE" in instructions:
            return ("MORE " + options[0]["id"] if len(sizes) == 1 else "MORE"), None
        saved = json.loads(instructions.split("Saved option ids (include any you still want): ", 1)[1][:-1])
        return json.dumps({**builtin, "option_ids": [*saved, options[-1]["id"]]}), None

    class Table:
        def _match_dir(self, match_id):
            return tmp_path

    registry = tmp_path / "providers.json"
    registry.write_text(json.dumps({"providers": [{"id": "fake", "kind": "local", "model": "offline",
        "base_url": "http://127.0.0.1:1/v1", "timeout_s": 10, "prompt_profile": "compact"}]}))
    runner = SeatRunner(Table(), registry=ProviderRegistry(registry), provider=model, background=False)
    answer = runner._decide("synthetic", "me", {"provider_id": "fake"}, view, legal, builtin, "",
                            "REACTION", dao_policy_top2=ranking)
    decision, = runner.decisions("synthetic")
    assert not decision["fallback"] and decision["invalid_replies"] == 0, decision
    assert decision["attempts"] == len(sizes) > 1
    by_id = {o["id"]: o for o in rows}
    assert seen == [by_id[key] for key in ordered]
    assert answer == {**builtin, "option_ids": [ordered[0], ordered[-1]]}

