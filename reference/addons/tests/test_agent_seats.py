"""Offline model seats exercised through the real persisted table transport."""
import json
import threading
import time

import pytest

from agent_seats import SeatRunner
from agent_seats.providers import ProviderRegistry
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT
from tests.test_hunt5_player_choices import fixture, FOE, PLAYER


class FakeProvider:
    def __init__(self, attack=False):
        self.prompts = []
        self.attack = attack

    def __call__(self, provider, prompt, png):
        self.prompts.append(prompt)
        frame = json.loads(prompt.split("\n", 1)[1])
        legal = frame["legal_menu"]
        if "ability" in legal:
            choice = legal.get("choice") or {}
            opts = choice.get("options", [])
            stay = next((o for o in opts if "Stay put" in o["label"]), opts[0] if opts else None)
            return json.dumps({"selection": "USE", "option_ids": [stay["id"]] if stay else [], "spend": 0}), {"total_tokens": 12}
        end = next(k for k, v in legal.items() if v["action"] == "End turn")
        plan = [end]
        if self.attack:
            strike = next((k for k, v in legal.items() if PLAYER in v["targets"] and "weapon" in v["source"]), None)
            if strike:
                plan.insert(0, strike)
        return json.dumps({"plan": plan}), {"total_tokens": 12}


def runner_for(tmp_path, table, provider=None, timeout=1, **kwargs):
    registry = tmp_path / "providers.json"
    registry.write_text(json.dumps({"providers": [{"id": "fake", "kind": "local", "model": "offline",
        "base_url": "http://127.0.0.1:1/v1", "timeout_s": timeout}]}))
    fake = provider or FakeProvider()
    runner = SeatRunner(table, registry=ProviderRegistry(registry), provider=fake, background=False, **kwargs)
    return runner, fake


def raw_state(runner, mid):
    runner._local.active = True
    try:
        return runner.table.state(mid)
    finally:
        runner._local.active = False






@pytest.mark.parametrize("automatic", [False, True])
@pytest.mark.parametrize("profile", ["full", "compact", "tiny"])
@pytest.mark.parametrize("recording", [False, True])
def test_model_reaction_is_answered_on_opponents_turn_and_reload(tmp_path, automatic, profile, recording, monkeypatch):
    monkeypatch.setenv("FACTORY_SEAT_RECORDS", "1" if recording else "0")
    combat, table, mid, cid, _send = fixture(tmp_path, "TAL_FENCING_FOOTWORK")
    fake = FakeProvider()
    registry = tmp_path / "providers.json"
    registry.write_text(json.dumps({"providers": [{"id": "fake", "kind": "local", "model": "offline",
        "base_url": "http://127.0.0.1:1/v1", "timeout_s": 1, "prompt_profile": profile}]}))
    runner = SeatRunner(table, registry=ProviderRegistry(registry), provider=fake, background=False)
    runner.set_seat(mid, PLAYER, "MODEL", "fake")
    if automatic:
        runner.set_seat(mid, FOE, "AI")
    before = combat._load_session(mid).engine.state.actors[PLAYER].position
    menu = table.state(mid)["menu"]
    out = table.auto_step(mid, 0) if automatic else table.act(mid, cid, menu["decision_id"], menu["state_version"], 0)
    assert out["status"] == "MODEL_DECIDING"
    assert "reaction" not in out
    assert table.state(mid)["pending_action"] is None
    # Full reaction context travels with the saved pending request.
    reopened = TabletopService(CombatService(ROOT, tmp_path), tmp_path)
    reopened.combat.controller = combat.controller
    runner, _ = runner_for(tmp_path, reopened, fake)
    assert runner.seats(mid)[PLAYER] == {"control": "MODEL", "provider_id": "fake"}
    assert runner.drive(mid, max_steps=1) == 1
    assert raw_state(runner, mid)["pending_action"] is None
    session = reopened.combat._load_session(mid)
    assert session.engine.state.actors[PLAYER].position == before
    assert session.verify()["status"] == session.mechanical.replay()["status"] == "PASS"
    assert len(fake.prompts) == 1
    decision = runner.decisions(mid)[-1]
    assert decision["kind"] == "REACTION"
    assert decision["fallback"] is None
    assert decision["chosen"]["selection"] == "USE"
    records = tmp_path / "seat_decisions.jsonl"
    if recording:
        [record] = [json.loads(line) for line in records.read_text(encoding="utf-8").splitlines()]
        assert record["kind"] == "REACTION"
        assert isinstance(record["answers"]["reaction"]["ability"], str)
        assert record["answers"]["reaction"]["ability"]
        assert isinstance(record["answers"]["reaction"]["choice"], dict)
        assert record["answers"]["reaction"]["spend_options"]
    else:
        assert not records.exists()




















def test_reaction_timeout_falls_back_to_real_ai(tmp_path):
    combat, table, mid, cid, _send = fixture(tmp_path, "TAL_FENCING_FOOTWORK")
    def timeout(*args):
        raise TimeoutError()
    runner, _ = runner_for(tmp_path, table, timeout)
    runner.set_seat(mid, PLAYER, "MODEL", "fake")
    menu = table.state(mid)["menu"]
    assert table.act(mid, cid, menu["decision_id"], menu["state_version"], 0)["status"] == "MODEL_DECIDING"
    assert runner.drive(mid, max_steps=1) == 1
    assert raw_state(runner, mid)["pending_action"] is None
    row = runner.decisions(mid)[-1]
    assert row["fallback"] == "timeout" and row["chosen"] == row["built_in_pick"]
    assert combat._load_session(mid).mechanical.replay()["status"] == "PASS"


@pytest.mark.parametrize("automatic", [False, True])
def test_old_pending_reaction_can_be_adopted_by_model(tmp_path, automatic):
    combat, table, mid, cid, _send = fixture(tmp_path, "TAL_FENCING_FOOTWORK")
    menu = table.state(mid)["menu"]
    if automatic:
        combat.set_controller_mode(mid, actor_id=FOE, controller_mode="LOCAL_AUTO")
        table.auto_step(mid, 0)
    else:
        table.act(mid, cid, menu["decision_id"], menu["state_version"], 0)
    pending = table.state(mid)["pending_action"]
    pending.pop("reaction_context")
    table._save_pending_action(mid, pending)
    runner, _ = runner_for(tmp_path, table)
    runner.set_seat(mid, PLAYER, "MODEL", "fake")
    assert runner.drive(mid, max_steps=1) == 1
    assert raw_state(runner, mid)["pending_action"] is None






def test_own_turn_model_choice_refresh_and_reload_while_provider_is_blocked(tmp_path):
    from tests.r1i_service_support import OWNER, fixture as team_fixture, candidate
    combat, table, mid, send, _commit = team_fixture(tmp_path, ["RETRIBUTION_BASE_COUNTERSTRIKE"])
    cid = candidate(table, mid, "Counterstrike")
    assert send(cid)["status"] == "REACTION_REQUIRED"
    pending = table.state(mid)["pending_action"]
    assert pending["reaction"]["context"]["reactor_id"] == OWNER
    assert table.state(mid)["menu"]["actor_id"] == OWNER
    entered, release = threading.Event(), threading.Event()
    fake = FakeProvider()
    def waiting(provider, prompt, png):
        entered.set()
        assert release.wait(10)
        return fake(provider, prompt, png)
    runner, _ = runner_for(tmp_path, table, waiting, timeout=10)
    runner.set_seat(mid, OWNER, "MODEL", "fake")
    results = []
    worker = threading.Thread(target=lambda: results.append(runner.drive(mid, max_steps=1)))
    worker.start()
    try:
        assert entered.wait(10)
        for source in (table, TabletopService(CombatService(ROOT, tmp_path), tmp_path)):
            if source is not table:
                runner_for(tmp_path, source, fake)
            state = source.state(mid)
            assert state["pending_action"] is None
            assert state["menu"]["control_mode"] == "MODEL"
            assert worker.is_alive() and not release.is_set()
        assert raw_state(runner, mid)["pending_action"] == pending
    finally:
        release.set()
        worker.join(15)
    assert not worker.is_alive() and results == [1]
    assert raw_state(runner, mid)["pending_action"] is None
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.verify()["status"] == loaded.mechanical.replay()["status"] == "PASS"







