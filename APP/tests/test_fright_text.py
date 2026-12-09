"""Condition readings through the actual table commit/reload boundary.

Movement notices await a locked-engine reason API; these tests cover the
independently reviewable condition-text correction only.
"""
import json
from pathlib import Path
import subprocess

from combat.condition_text import all_conditions
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.table_commit_support import act
from tests.test_tabletop_hunt6 import LEFT, RIGHT, HOLD, ROOT, table_fight, on_hold

IRON_VOICE = "action:typed.test.tianxia.path.body_refining.feature.iron_voice"


def test_frightened_reading_at_manual_table_after_commit_reload(tmp_path, monkeypatch):
    combat, table, mid = table_fight(tmp_path, [])

    def frighten(engine):
        from combat.ext.rider_movement import step
        source = engine.state.actors[RIGHT]
        step(engine, source, [source.position, source.position.model_copy(update={"x": 5}),
                              source.position.model_copy(update={"x": 6})], HOLD)
        engine._apply_condition(engine.state.actors[LEFT], "condition:typed.frightened", IRON_VOICE, RIGHT,
                                expires_on="END_OF_HOLDER_NEXT_TURN")

    with monkeypatch.context() as fixture:
        on_hold(fixture, frighten)
        assert act(table, mid, HOLD)["status"] == "COMMITTED"

    combat = CombatService(ROOT, tmp_path)
    state = TabletopService(combat, tmp_path).state(mid)
    assert state["menu"]["manual"] and state["menu"]["actor_id"] == LEFT
    actor = next(a for a in state["presentation"]["actors"] if a["entity_id"] == LEFT)
    row = next(c for c in actor["conditions"] if c["condition_id"] == "condition:typed.frightened")
    canonical = all_conditions()["frightened"]["reading"]
    # The service must surface the canonical frightened reading (no GM handoff) through commit+reload.
    assert canonical == row["rule_text"]
    assert "(GM)" not in row["rule_text"]
    assert row["applied_by"] == "Right"

    # Existing refusal is unchanged: a free adjacent square closer to the
    # visible fear source is absent, while moving away remains available.
    engine = combat._load_session(mid).engine
    mover, source = engine.state.actors[LEFT], engine.state.actors[RIGHT]
    fear = [c for c in mover.conditions.values() if c.condition_id == "condition:typed.frightened"]
    assert len(fear) == 1
    assert fear[0].expires_on == "END_OF_HOLDER_NEXT_TURN"
    assert mover.movement_remaining_ft > 0 and state["menu"]["moves"]
    assert engine.grid.step_legal(mover.position, mover.position.model_copy(update={"x": 4}),
                                 occupied_cells=engine._occupied_cells_except(LEFT), footprint=engine._footprint(mover))
    assert {"x": 4, "y": 4} not in [m["destination"] for m in state["menu"]["moves"]]
    assert all(engine.grid.distance_ft(engine.state.actors[LEFT].position.model_copy(update=m["destination"]), source.position)
               >= engine.grid.distance_ft(mover.position, source.position) for m in state["menu"]["moves"])

    conditions = all_conditions()
    payload = tmp_path / "condition_readings.json"
    payload.write_text(json.dumps({
        "conditions": conditions,
        "row": row,
        "expected_frightened": canonical,
        "expected_burning": conditions["burning"]["reading"],
        "expected_poisoned": conditions["poisoned"]["reading"],
    }), encoding="utf-8")
    result = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs")), str(payload)],
                            capture_output=True, text=True, check=True)
    assert "PASS" in result.stdout


def test_unimplemented_condition_rules_explain_the_game_master_ruling():
    """fix/h43-cond 66ef9c80 (QUEUE approval) automates Poisoned checks."""
    rows = all_conditions()
    for key in ("frightened", "burning"):
        assert "(GM)" not in rows[key]["reading"]
    burning = rows["burning"]["reading"]
    assert "Fire damage at the start of each of its turns" in burning
    assert "for the effect's duration" in burning
    assert "adjacent creature can use an Action" in burning
    assert "extinguish one Burn" in burning
    # These portions have no generic enforcement at this base commit.
    assert rows["poisoned"]["reading"] == "Its attack rolls and all ability checks have Disadvantage."
    assert "It takes half damage" in rows["petrified"]["reading"]
    assert "can't become Poisoned" in rows["petrified"]["reading"]
    # Lock18/19 now enforce nearby critical hits for these conditions.
    for key in ("paralyzed", "unconscious"):
        assert "critical hit: roll twice the damage dice" in rows[key]["reading"]
        assert "The table does not enforce" not in rows[key]["reading"]
    for key in ("charmed",):
        assert "The table does not enforce" in rows[key]["reading"]
        assert "your Game Master decides" in rows[key]["reading"]
    # AUTO Needle now enforces the sovereign's magical attacks; only Fatal Thrust remains manual.
    assert "attacks count as magical" in rows["needle_sovereign"]["reading"]
    assert "Fatal Thrust" in rows["needle_sovereign"]["reading"]
    assert "Game Master's call" in rows["needle_sovereign"]["reading"]
