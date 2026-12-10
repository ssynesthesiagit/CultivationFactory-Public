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


@pytest.mark.parametrize("replacement", ["MANUAL", "AI"])
def test_removing_final_model_seat_releases_pause_for_browser_ai_after_reload(tmp_path, replacement):
    combat, table, mid, *_ = fixture(tmp_path, "AIR_BASE_GATHER_CURRENT")
    runner, fake = runner_for(tmp_path, table)
    runner.set_seat(mid, PLAYER, "MODEL", "fake")
    runner.set_seat(mid, FOE, "AI")
    runner.set_paused(mid, True)
    paused = runner.playback(mid)
    before = raw_state(runner, mid)
    with pytest.raises(TabletopError, match="Paused"):
        table.auto_step(mid, before["last_sequence"])
    runner.set_seat(mid, PLAYER, replacement)
    # Playback belongs to the automatic session, including ordinary AI seats.
    # Removing its last model must not silently resume a paused fight.
    assert runner.playback(mid) == paused
    after_seat = raw_state(runner, mid)
    assert runner.drive(mid, max_steps=1) == 0
    assert raw_state(runner, mid) == after_seat
    reopened = TabletopService(CombatService(ROOT, tmp_path), tmp_path)
    reopened.combat.controller = combat.controller
    loaded, _ = runner_for(tmp_path, reopened, fake)
    assert loaded.status(mid)["paused"]
    assert loaded.playback(mid) == paused
    state = reopened.state(mid)
    assert state["menu"]["actor_id"] == FOE
    with pytest.raises(TabletopError, match="Paused"):
        reopened.auto_step(mid, state["last_sequence"])
    assert not loaded.start(mid)["paused"]
    assert loaded.playback(mid)["revision"] > paused["revision"]
    assert loaded.drive(mid, max_steps=1) == 1
    assert raw_state(loaded, mid)["last_sequence"] > before["last_sequence"]
    assert fake.prompts == []
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.verify()["status"] == session.mechanical.replay()["status"] == "PASS"


def test_removing_one_of_two_model_seats_preserves_pause(tmp_path):
    _, table, mid, *_ = fixture(tmp_path, "AIR_BASE_GATHER_CURRENT")
    runner, _ = runner_for(tmp_path, table)
    for actor in (PLAYER, FOE):
        runner.set_seat(mid, actor, "MODEL", "fake")
    runner.set_paused(mid, True)
    paused = runner.playback(mid)
    runner.set_seat(mid, PLAYER, "MANUAL")
    assert runner.playback(mid) == paused
    assert runner.drive(mid, max_steps=1) == 0


@pytest.mark.parametrize("builtin", [False, True])
def test_pause_survives_reload_and_play_resumes_commits(tmp_path, builtin):
    combat, table, mid, *_ = fixture(tmp_path, "AIR_BASE_GATHER_CURRENT")
    runner, fake = runner_for(tmp_path, table)
    runner.set_seat(mid, PLAYER if builtin else FOE, "MODEL", "fake")
    if builtin:
        runner.set_seat(mid, FOE, "AI")
    assert runner.set_paused(mid, True)["paused"]
    before = raw_state(runner, mid)
    assert runner.drive(mid, max_steps=1) == 0
    assert raw_state(runner, mid) == before
    assert fake.prompts == []
    if builtin:
        with pytest.raises(TabletopError, match="Paused"):
            table.auto_step(mid, before["last_sequence"])
    reopened = TabletopService(CombatService(ROOT, tmp_path), tmp_path)
    reopened.combat.controller = combat.controller
    loaded, _ = runner_for(tmp_path, reopened, fake)
    assert loaded.status(mid)["paused"]
    assert loaded.seats(mid) == runner.seats(mid)
    assert loaded.drive(mid, max_steps=1) == 0
    assert not loaded.set_paused(mid, False)["paused"]
    assert loaded.drive(mid, max_steps=1) == 1
    assert raw_state(loaded, mid)["last_sequence"] > before["last_sequence"]
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.verify()["status"] == session.mechanical.replay()["status"] == "PASS"
    assert all(type(v) is int for v in loaded.playback(mid).values())


@pytest.mark.parametrize("resume_before_reply", [False, True])
def test_pause_fences_a_blocked_model_turn_reply(tmp_path, resume_before_reply):
    combat, table, mid, *_ = fixture(tmp_path, "AIR_BASE_GATHER_CURRENT")
    entered, release = threading.Event(), threading.Event()
    fake = FakeProvider()
    def blocked(config, prompt, png):
        entered.set()
        assert release.wait(15)
        return fake(config, prompt, png)
    runner, _ = runner_for(tmp_path, table, blocked, timeout=15)
    runner.set_seat(mid, FOE, "MODEL", "fake")
    before = raw_state(runner, mid)
    results = []
    worker = threading.Thread(target=lambda: results.append(runner.drive(mid, max_steps=1)))
    worker.start()
    try:
        assert entered.wait(15)
        runner.set_paused(mid, True)
        if resume_before_reply:
            runner.set_paused(mid, False)
    finally:
        release.set()
        worker.join(20)
    assert not worker.is_alive()
    assert results == [0]
    assert raw_state(runner, mid) == before
    if not resume_before_reply:
        runner.set_paused(mid, False)
    assert runner.drive(mid, max_steps=1) == 1


def test_writer_guard_fences_builtin_turn_after_pause(tmp_path):
    combat, table, mid, *_ = fixture(tmp_path, "AIR_BASE_GATHER_CURRENT")
    runner, _ = runner_for(tmp_path, table)
    runner.set_seat(mid, PLAYER, "MODEL", "fake")
    runner.set_seat(mid, FOE, "AI")
    before = raw_state(runner, mid)
    runner._local.active = True
    runner._local.expected_seats = runner.seats(mid)
    runner._local.expected_playback = runner.playback(mid)
    try:
        runner.set_paused(mid, True)
        with pytest.raises(TabletopError, match="Paused"):
            table.auto_step(mid, before["last_sequence"])
    finally:
        runner._local.active = False
        runner._local.expected_seats = None
        runner._local.expected_playback = None
    assert raw_state(runner, mid) == before




