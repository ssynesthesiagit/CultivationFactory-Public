"""Seeded stock fights with d1 on each team in turn; scratch is never live data."""
import argparse
import json
from pathlib import Path
import shutil
import statistics
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2] / "APP"
sys.path.insert(0, str(ROOT))

from agent_seats import SeatRunner
from agent_seats.providers import ProviderRegistry
from combat.gate4_persistence import Gate4Persistence
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService

STOCK_SEEDS = ("LOCK5-A", "LOCK5-B", "LOCK5-C", "GATE4-TEST", "GATE4-AN-1", "GATE4-LEE")


def summarize(fights):
    rows = [r for f in fights for r in f["decisions"]]
    successful = [r for r in rows if not r["fallback"]]
    completed = [f for f in fights if f["terminal"] is not None]
    def agrees(row):
        return (row["chosen"][0] == row["built_in_pick"] if row["kind"] == "TURN"
                else all(row["chosen"][k] == row["built_in_pick"][k]
                         for k in ("selection", "option_ids", "spend")))
    return {"fights": len(fights), "completed": len(completed),
        "unfinished": len(fights) - len(completed),
        "wins": sum(f["terminal"]["winning_team_id"] == f["d1_team"] for f in completed),
        "draws": sum(f["terminal"]["winning_team_id"] is None for f in completed),
        "win_rate": (sum(f["terminal"]["winning_team_id"] == f["d1_team"] for f in completed) / len(completed)
                     if completed else None),
        "decisions": len(rows), "fallback_count": sum(bool(r["fallback"]) for r in rows),
        "average_decision_ms": statistics.mean(r["latency_ms"] for r in rows) if rows else None,
        "average_model_ms": statistics.mean(r["decision"]["ms"] for r in successful if "decision" in r)
                             if any("decision" in r for r in successful) else None,
        "agreement_rate": sum(agrees(r) for r in successful) / len(successful) if successful else None,
        "fallback_agreement_rate": sum(agrees(r) for r in rows if r["fallback"]) /
                                   sum(bool(r["fallback"]) for r in rows) if any(r["fallback"] for r in rows) else None}


def run_fight(data, seed, team_index, endpoint, max_steps=200, maximum_rounds=3, timeout=2):
    session = Gate4Persistence(ROOT, data).create_match(match_seed=seed, maximum_rounds=maximum_rounds)
    mid = session.match_id
    fighters = [a for a in session.engine.state.actors.values() if a.primary_combatant]
    teams = sorted({a.team_id for a in fighters})
    if len(teams) != 2:
        raise ValueError("Stock comparison requires exactly two teams.")
    team = teams[team_index]
    registry = data / "providers.json"
    registry.write_text(json.dumps({"providers": [{"id": "d1", "label": "Liquid d1",
        "kind": "d1", "base_url": endpoint, "timeout_s": timeout,
        "choices_bytes": 2400, "max_options": 12}]}))
    table = TabletopService(CombatService(ROOT, data), data)
    runner = SeatRunner(table, registry=ProviderRegistry(registry), background=False)
    # Companions inherit their owner's seat through the runner; the table only
    # permits explicit controller assignments to primary fighters.
    for actor in fighters:
        runner.set_seat(mid, actor.entity_id, "MODEL" if actor.team_id == team else "AI",
                        "d1" if actor.team_id == team else None)
    steps = runner.drive(mid, max_steps=max_steps)
    final = table.combat._load_session(mid)
    path = table._match_dir(mid) / "Agent_Decisions.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    return {"seed": seed, "d1_team": team, "steps": steps,
            "terminal": final.engine.state.terminal_result.model_dump(mode="json")
                        if final.engine.state.terminal_result else None,
            "decisions": [r for r in rows if r["kind"] in {"TURN", "REACTION"}]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", required=True, help="Base URL, e.g. http://127.0.0.1:11450")
    parser.add_argument("--pairs", type=int, default=6, help="N seeded pairs; 2N fights, swapped sides")
    parser.add_argument("--max-steps", type=int, default=200)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=2)
    parser.add_argument("--scratch", type=Path, default=Path("/var/tmp/d1seat"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    scratch = args.scratch.resolve()
    if not scratch.is_relative_to(Path("/var/tmp/d1seat")):
        parser.error("--scratch must be under /var/tmp/d1seat")
    if min(args.pairs, args.max_steps, args.rounds) < 1:
        parser.error("pairs, max-steps and rounds must be positive")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    scratch.mkdir(parents=True, exist_ok=True)
    # Only remove directories uniquely created by this invocation, even on failure.
    run = Path(tempfile.mkdtemp(prefix="run-", dir=scratch))
    fights = []
    try:
        for pair in range(args.pairs):
            seed = STOCK_SEEDS[pair % len(STOCK_SEEDS)]
            if pair >= len(STOCK_SEEDS):
                seed += f"-{pair // len(STOCK_SEEDS)}"
            for team_index in (0, 1):
                data = run / f"pair-{pair}-team-{team_index}"
                data.mkdir()
                fight = run_fight(data, seed, team_index, args.endpoint, args.max_steps, args.rounds, args.timeout)
                fights.append(fight)
                args.output.write_text(json.dumps({"endpoint": args.endpoint, "maximum_rounds": args.rounds,
                    "max_steps": args.max_steps, "summary": summarize(fights), "fights": fights}, indent=2) + "\n")
                print(json.dumps({k: v for k, v in fight.items() if k != "decisions"}), flush=True)
                shutil.rmtree(data)
        print(json.dumps(summarize(fights), indent=2))
    finally:
        shutil.rmtree(run)


if __name__ == "__main__":
    main()
