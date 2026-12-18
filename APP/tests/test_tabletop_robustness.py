"""Run the page coordination regressions against its real function bodies."""
import subprocess
from pathlib import Path
from types import SimpleNamespace

from combat.tabletop_service import TabletopService


def test_page_coordination():
    subprocess.run(["node", str(Path(__file__).with_name("tabletop_robustness.cjs"))], check=True)


def test_state_session_comes_from_the_warm_host(tmp_path):
    # A read reuses FightHost's warm session; it never cold-loads the fight.
    # The load under the host already waits out a writer lock before any 409
    # (gate5_service._load_waiting_for_lock), so there is no retry here.
    calls = []
    session = object()

    def host_session(match_id):
        calls.append(match_id)
        return session

    def cold_load(match_id):
        raise AssertionError('a state read must not cold-load the fight')

    combat = SimpleNamespace(
        fight_host=lambda: SimpleNamespace(session=host_session),
        _load_session=cold_load)
    table = TabletopService(combat, tmp_path)
    assert table._load_state_session("fight") is session
    assert calls == ["fight"]
