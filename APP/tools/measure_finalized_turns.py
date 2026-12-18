"""Controlled eight-fighter empty-turn benchmark for SOL183's lock proposal.

No service, GUI, private characters or saved match is used. The experimental
control omits only finalized initiative slots in memory; it is not a fix. Both
arms retain all eight actor records and compare the same next living turn.
"""
from __future__ import annotations
import json
from pathlib import Path
import statistics
import sys
import time

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from combat.factory_compiler import compile_character
from combat.gate4_engine import Gate4ControllerEngine
from tests.h1_support import sheet


def measure(dead_count, samples=30):
    ids = [f"actor:factory.sol183-{i}" for i in range(8)]
    bundles = tuple(compile_character(sheet(["POISON_BASE_DELIVER_THE_DOSE"], cl=15), actor_id=aid) for aid in ids)
    engine = Gate4ControllerEngine(APP, match_seed="SOL183-cost", maximum_rounds=100,
        typed_bundles=bundles, roster_setup={"primary_actor_ids": ids, "rules": {"zero_hp": "dying_2024"},
        "team_by_actor": {aid: "team:left" if i < 4 else "team:right" for i, aid in enumerate(ids)},
        "starting_positions": {aid: {"x": 2 + i, "y": 4} for i, aid in enumerate(ids)}})
    order = list(engine.state.initiative_order)
    dead_ids = order[1:1 + dead_count]
    for aid in dead_ids:
        actor = engine.state.actors[aid]
        with engine._transaction("test:benchmark", f"test:kill:{aid}", order[0]):
            engine._commit_damage(actor, actor.maximum_hp * 3, "UNTYPED", "test:benchmark", order[0], None, reaction_depth=0)
        assert not actor.active and any(c.condition_id == "condition:typed.death_finalized" for c in actor.conditions.values())
    # At least one combatant on each side remains in the one-dead cost case.
    # The three-dead case can otherwise finish combat, so this benchmark resets
    # only the terminal flag before exercising the boundary, outside timing.
    base = engine.state.model_copy(deep=True)
    base.terminal_result = None
    base.current_slot_index = 0
    base.current_actor_id = order[0]
    events = list(engine.events)
    rolls = list(engine.rolls)
    result = {}
    for omit in (False, True):
        durations = []
        counts = []
        for _ in range(samples):
            engine.state = base.model_copy(deep=True)
            if omit:
                engine.state.initiative_order = [aid for aid in order if aid not in dead_ids]
            engine.events = list(events)
            engine.rolls = list(rolls)
            start = time.perf_counter_ns()
            engine.end_turn()
            durations.append((time.perf_counter_ns() - start) / 1e6)
            counts.append(sum(e.event_type == "TURN_STARTED" and e.actor_id in dead_ids for e in engine.events[len(events):]))
        result["slots_omitted_control" if omit else "current_engine"] = {
            "median_ms": round(statistics.median(durations), 3), "mean_ms": round(statistics.mean(durations), 3),
            "finalized_turns_per_advance": counts[0], "samples": samples}
    result["dead_count"] = dead_count
    result["median_extra_ms"] = round(result["current_engine"]["median_ms"] - result["slots_omitted_control"]["median_ms"], 3)
    return result


if __name__ == "__main__":
    print(json.dumps([measure(1), measure(3)], indent=2))
