"""Reproducible synthetic AI replay capture; run with the selected source on PYTHONPATH.

Usage: python -m tests.hunt36_replay_capture /task/owned/output ordinary|radiance
The radiance case activates Heavenly Radiance and an Invisible opponent, without
Hidden Strike, Nullifying Strike or Demon Mark. Only task-owned tables are used.
Replay the reported PREPARE sequences using test_log1_saved_ai_replay.py.
"""
import json
import sys
from pathlib import Path

from tests.hunt36_support import LEFT, RIGHT, act, fight, reload, turn


def capture(path: Path, scenario: str) -> dict:
    assert path.is_relative_to(Path("/var/tmp/auto-audit/wt-fix36/.fix36f-replay"))
    heavenly = "tianxia.talent.radiance.heavenly_radiance"
    combat, table, mid = fight(path, [heavenly] if scenario == "radiance" else [],
        right_effects=[{"type": "condition", "condition": "invisible", "applies_to": "self", "expires_on": "UNTIL_REMOVED"}]
        if scenario == "radiance" else None, seed=f"H36-BASE-REPLAY-{scenario}")
    if scenario == "radiance":
        turn(combat, table, mid)
        act(combat, table, mid, "Heavenly Radiance")
        act(combat, table, mid, "end")
        act(combat, table, mid, "Test setup")
        from combat import ext
        engine = reload(combat, mid)
        masks = ext.run("masked_conditions", engine, engine.state.actors[LEFT], engine.state.actors[RIGHT])
        assert any(mask and RIGHT in mask for mask in masks), "exercise an actual concealment-mask user"
    for actor in (LEFT, RIGHT):
        combat.set_controller_mode(mid, actor_id=actor, controller_mode="LOCAL_AUTO")
    match = next(path.rglob("GenesisState.json")).parent
    before = max((row["record_sequence"] for row in map(json.loads, (match / "Journal.ndjson").read_text().splitlines())), default=0)
    for _ in range(6):
        state = table.state(mid)
        result = table.auto_step(mid, state["last_sequence"])
        assert result["status"] == "COMMITTED", result
        reload(combat, mid)
    rows = list(map(json.loads, (match / "Journal.ndjson").read_text().splitlines()))
    prepares = [row["record_sequence"] for row in rows if row["record_sequence"] > before and row["record_type"] == "PREPARE"]
    assert len(prepares) == 6
    return {"scenario": scenario, "match": str(match), "prepares": prepares}


if __name__ == "__main__":
    print(json.dumps(capture(Path(sys.argv[1]).resolve(), sys.argv[2])))
