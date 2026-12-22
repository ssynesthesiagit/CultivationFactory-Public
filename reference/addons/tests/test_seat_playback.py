"""Play/Pause through persisted table writes, including late provider replies."""
import threading
import json
import os
import subprocess

import pytest

from combat.tabletop import TabletopError
from combat.tabletop_service import TabletopService
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.test_agent_seats import FakeProvider, raw_state, runner_for
from tests.test_hunt5_player_choices import fixture, FOE, PLAYER












def test_paused_human_action_still_resolves_model_reaction_and_commits_after_reload(tmp_path):
    combat, table, mid, cid, _ = fixture(tmp_path, "TAL_FENCING_FOOTWORK")
    runner, fake = runner_for(tmp_path, table)
    runner.set_seat(mid, PLAYER, "MODEL", "fake")
    runner.set_paused(mid, True)
    before = raw_state(runner, mid)
    menu = before["menu"]
    result = table.act(mid, cid, menu["decision_id"], menu["state_version"], before["last_sequence"])
    assert result["status"] == "MODEL_DECIDING"
    assert result["state"]["menu"]["manual"]
    assert result["state"]["model_deciding"]
    reopened = TabletopService(CombatService(ROOT, tmp_path), tmp_path)
    reopened.combat.controller = combat.controller
    loaded, _ = runner_for(tmp_path, reopened, fake)
    assert loaded.status(mid)["paused"]
    assert loaded.drive(mid, max_steps=3) == 1
    after = raw_state(loaded, mid)
    assert after["pending_action"] is None
    assert after["last_sequence"] > before["last_sequence"]
    assert len(fake.prompts) == 1
    assert loaded.decisions(mid)[-1]["kind"] == "REACTION"
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.verify()["status"] == session.mechanical.replay()["status"] == "PASS"


def test_human_menu_model_reaction_followup_uses_real_node_lifecycle(tmp_path):
    from tests.r1i_service_support import OWNER, FOE as MODEL, fixture as team_fixture
    from combat.canonical import canonical_sha256
    def ask_opportunity(bundles):
        # The shared team fixture defaults its foe to Auto reactions. This model
        # must own the opportunity decision so the action pauses before Footwork.
        bundle = next(b for b in bundles if b["actor_id"] == MODEL)
        bundle["reaction_plan"]["mode"] = "ask"
        for row in bundle["typed_reactions"]:
            row["ask"] = True
        bundle.pop("bundle_sha256")
        bundle["bundle_sha256"] = canonical_sha256(bundle)
    combat, table, mid, *_ = team_fixture(tmp_path, ["TAL_FENCING_FOOTWORK"], bundle_transform=ask_opportunity)
    entered, release = threading.Event(), threading.Event()
    fake = FakeProvider()
    def blocked(config, prompt, png):
        entered.set()
        assert release.wait(15)
        return fake(config, prompt, png)
    runner, _ = runner_for(tmp_path, table, blocked, timeout=15)
    runner.set_seat(mid, MODEL, "MODEL", "fake")
    state = raw_state(runner, mid)
    menu = state["menu"]
    assert menu["actor_id"] == OWNER
    move = next(m for m in menu["moves"] if m["destination"] == {"x": 2, "y": 6})
    result = table.act(mid, move["candidate_id"], menu["decision_id"], menu["state_version"], state["last_sequence"])
    assert result["status"] == "MODEL_DECIDING"
    results = []
    worker = threading.Thread(target=lambda: results.append(runner.drive(mid, max_steps=1)))
    worker.start()
    try:
        assert entered.wait(15)
        waiting = table.state(mid)
        assert waiting["menu"]["manual"] and waiting["model_deciding"]
        assert waiting["last_sequence"] == state["last_sequence"]
    finally:
        release.set()
        worker.join(20)
    assert not worker.is_alive() and results == [1]
    human = table.state(mid)
    assert human["pending_action"]["reaction"]["context"]["reactor_id"] == OWNER
    assert human["last_sequence"] == waiting["last_sequence"]
    reopened = TabletopService(CombatService(ROOT, tmp_path), tmp_path)
    loaded, _ = runner_for(tmp_path, reopened, fake)
    assert reopened.state(mid)["pending_action"] == human["pending_action"]
    pending = human["pending_action"]
    answer = {**pending["reaction"]["context"], "selection": "DECLINE"}
    result = reopened.act(mid, **pending["request"], reactions=[*pending.get("reactions", []), answer])
    assert result["status"] == "COMMITTED"
    payload = {"waiting": waiting, "human": human, "committed": result["state"], "seats": loaded.seats(mid)}
    path = tmp_path / "seat-lifecycle.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    env = {**os.environ, "SEAT_LIFECYCLE_FIXTURE": str(path)}
    node = subprocess.run(["node", "--test", "--test-isolation=none", "--test-reporter=tap", "--test-name-pattern=service-backed",
                           "tests/seats_ui.test.mjs"], cwd=ROOT, env=env, text=True, capture_output=True, timeout=30)
    assert node.returncode == 0, node.stdout + node.stderr
    assert "# pass 1" in node.stdout
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.verify()["status"] == session.mechanical.replay()["status"] == "PASS"
