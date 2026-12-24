"""Regression for PLAYSTALL3: a computer move past an unseen ally must not stall the turn."""
from __future__ import annotations

import json
import socket

from agent_seats import SeatRunner
from agent_seats.providers import ProviderRegistry
from combat import menu_rank
from combat.embedding_rank import EmbeddingError
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from combat.target_knowledge import located
from tests.h1_support import ROOT, sheet
from tests.persistence_support import replays

AI_ACTOR = "actor:factory.playstall3-ai"
ALLY_ACTOR = "actor:factory.playstall3-ally"
HUMAN_ACTOR = "actor:factory.playstall3-human"


class _OfflineEmbedding:
    def embed(self, texts):
        raise EmbeddingError("offline test")

    def prefetch(self, *args, **kwargs):
        pass


def _setup_unseen_ally_search_state(tmp_path, monkeypatch):
    monkeypatch.setenv("CF_EMBED_MENU", "0")
    client = _OfflineEmbedding()
    monkeypatch.setattr(menu_rank, "default_client", lambda: client)
    monkeypatch.setattr(menu_rank, "_CLIENT", client)

    def no_network(*args, **kwargs):
        raise AssertionError("No live model or embedding server in this regression")

    monkeypatch.setattr(socket.socket, "connect", no_network)

    ai_bundle = compile_character(sheet([], name="Lantern Seeker"), actor_id=AI_ACTOR)
    ally_bundle = compile_character(sheet([], name="Shrine Guard"), actor_id=ALLY_ACTOR)
    human_bundle = compile_character(
        sheet(["tianxia.path.qi_cultivation.feature.qi_armor"], name="Human Defender"),
        actor_id=HUMAN_ACTOR,
        reaction_plan={"ask": True},
    )
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    # One post at (25, 18) stands between AI_ACTOR at (26, 18) and both ALLY_ACTOR at (24, 18) and HUMAN_ACTOR at
    # (23, 18), so it sees neither.
    combat.tabletop_maps.save({"map_id": "one-post", "display_name": "One post", "width_squares": 48, "height_squares": 36,
                               "walls": [{"shape": "rect", "points": [[25, 18], [26, 19]], "filled": True}]})
    arena = combat.factory_arena("battlefield:map.one-post")
    mid = combat._finish_factory_match(
        [ai_bundle, ally_bundle, human_bundle],
        [AI_ACTOR, ALLY_ACTOR, HUMAN_ACTOR],
        {AI_ACTOR: "team:a", ALLY_ACTOR: "team:a", HUMAN_ACTOR: "team:b"},
        {
            AI_ACTOR: {"x": 26, "y": 18},
            ALLY_ACTOR: {"x": 24, "y": 18},
            HUMAN_ACTOR: {"x": 23, "y": 18},
        },
        arena,
        [AI_ACTOR, ALLY_ACTOR],
        [HUMAN_ACTOR],
        control_modes={AI_ACTOR: "MANUAL", ALLY_ACTOR: "MANUAL", HUMAN_ACTOR: "MANUAL"},
        match_seed="PLAYSTALL3-AI-TURN-END",
        display_name="Playstall3 unseen ally move",
        maximum_rounds=5,
    )["match_id"]

    for _ in range(4):
        state = table.state(mid)
        menu = state["menu"]
        if menu["actor_id"] == AI_ACTOR:
            break
        assert table.act(
            mid, menu["end_turn"], menu["decision_id"], menu["state_version"], state["last_sequence"]
        )["status"] == "COMMITTED"
    else:
        raise AssertionError("AI actor never received its turn")

    # Spend the AI's Action so its turn is open with no action left to take.
    dodge = next(group for group in menu["actions"] if group["source_definition_id"] == "system:combat.dodge")
    assert table.act(
        mid, dodge["options"][0]["candidate_id"], menu["decision_id"], menu["state_version"], state["last_sequence"]
    )["status"] == "COMMITTED"

    combat.set_controller_mode(mid, actor_id=AI_ACTOR, controller_mode="LOCAL_AUTO")
    session = combat._load_session(mid)
    assert HUMAN_ACTOR in session.engine.typed_ask_reactors
    assert not session.engine.state.actors[AI_ACTOR].action_available
    assert not located(session.engine, session.engine.state.actors[AI_ACTOR], session.engine.state.actors[ALLY_ACTOR])
    assert not located(session.engine, session.engine.state.actors[AI_ACTOR], session.engine.state.actors[HUMAN_ACTOR])
    return combat, table, mid


def test_seat_runner_advances_and_ends_mastermind_turn_past_unseen_ally(tmp_path, monkeypatch):
    combat, table, mid = _setup_unseen_ally_search_state(tmp_path, monkeypatch)
    # A move onto the square of an ally it cannot see is among its choices, and binds again for recovery.
    session = combat._load_session(mid)
    context = combat.ai_decision_context(session, progress_guard=True)
    selected = next(c for c in combat._legal_candidates(session, knowledge_only=True)
                    if c.kind.value == "MOVE" and (c.destination.x, c.destination.y) == (24, 18))
    intent = combat.controller.choose_primary_action(context.model_copy(update={"legal_candidates": (selected,)})).intent

    assert session.engine.candidates_for_intent(intent) == (selected,)
    assert session.engine.bind_recorded_move(intent, selected.model_dump(mode="json")) == selected

    providers = tmp_path / "providers.json"
    providers.write_text(json.dumps({"providers": []}), encoding="utf-8")
    runner = SeatRunner(table, registry=ProviderRegistry(providers), background=False)

    before = table.state(mid)
    assert before["presentation"]["current_actor_id"] == AI_ACTOR

    steps = runner.drive(mid)
    assert steps > 0
    assert runner.status(mid)["status"] == "IDLE"

    events = table.events(mid, before["last_sequence"])["events"]
    assert any(ev["event_type"] == "TURN_ENDED" and ev["actor_id"] == AI_ACTOR for ev in events)

    after = table.state(mid)
    assert after["last_sequence"] > before["last_sequence"]
    assert after["menu"]["actor_id"] != AI_ACTOR
    assert after["menu"]["manual"] is True

    cold = CombatService(ROOT, tmp_path)._load_session(mid)
    assert replays(cold)
