#!/usr/bin/env python3
"""Double-elimination Factory tournament (owner 2026-09-24).

usage: tournament_de.py <out_dir> <roster.json> [bracket_seed] [workers]
Each match is best of 3 with sides alternating (draws replay, up to 5 fights; still
level -> more total damage wins).  Grand final resets if the losers-bracket champion
wins the first set.  Writes bracket.md, fighters.csv and results.json.
"""

from __future__ import annotations

import collections
import csv
import json
import math
import multiprocessing
import os
import random
import shutil
import statistics
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tournament as T  # noqa: E402

BASE: Path | None = None
PIDS: list[str] = []


def _init(base: str, pids: list[str], app: str) -> None:
    userdata = Path(base) / f"worker-{os.getpid()}"
    shutil.rmtree(userdata, ignore_errors=True)
    for pid in pids:
        target = userdata / "portable_characters" / pid
        target.mkdir(parents=True)
        shutil.copy2(T.LIVE / pid / "current.zip", target / "current.zip")
    T.APP = Path(app)
    T._worker_init(str(userdata))


def play_match(spec: dict) -> dict:
    a, b, label = spec["a"], spec["b"], spec["label"]
    wins = collections.Counter()
    damage = collections.Counter()
    fights = []
    for index in range(5):
        west, east = (a, b) if index % 2 == 0 else (b, a)
        record = T.fight((west, east, f"DE-{spec['bracket_seed']}-{label}-{index}", {}))
        fights.append(record)
        if record.get("error"):
            continue
        for pid in (a, b):
            damage[pid] += (record.get("damage") or {}).get(pid, 0)
        if record.get("winner"):
            wins[record["winner"]] += 1
        if max(wins[a], wins[b]) >= 2:
            break
    if wins[a] != wins[b]:
        winner = a if wins[a] > wins[b] else b
        decided = "fights"
    elif damage[a] != damage[b]:
        winner = a if damage[a] > damage[b] else b
        decided = "damage"
    else:
        winner, decided = a, "higher seed"
    return {"label": label, "a": a, "b": b, "winner": winner, "loser": b if winner == a else a,
            "score": [wins[a], wins[b]], "damage": [damage[a], damage[b]], "decided_by": decided, "fights": fights}


def run_round(pool, specs: list[dict], matches: list[dict]) -> list[dict]:
    """Play one round.  A None slot is a bye: the other side advances, no loser."""
    live = [s for s in specs if s["a"] and s["b"]]
    played = {m["label"]: m for m in pool.map(play_match, live)} if live else {}
    out = []
    for spec in specs:
        if spec["a"] and spec["b"]:
            result = played[spec["label"]]
            matches.append(result)
        else:
            result = {"label": spec["label"], "winner": spec["a"] or spec["b"], "loser": None, "bye": True}
        out.append(result)
    return out


def main() -> None:
    out = Path(sys.argv[1])
    roster = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    bracket_seed = sys.argv[3] if len(sys.argv) > 3 else "DE-20260924"
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(T.APP))
    from combat.factory_compiler import compile_character

    fighters = {}
    for row in roster:
        pid = row["project_id"]
        with zipfile.ZipFile(T.LIVE / pid / "current.zip") as archive:
            owner = json.loads(archive.read("Tianxia_Owner_Character_Sheet_v1.json"))
        identity = owner.get("identity") or {}
        info = {**row, "name": identity.get("display_name") or pid[:8], "title": identity.get("title"), "cl": identity.get("cultivation_level"),
                "path": identity.get("path"), "concept": identity.get("concept")}
        try:
            bundle = compile_character(owner, actor_id=T.PREFIX + pid)
            info.update(hp=bundle["actor_template"].get("maximum_hp"), ac=bundle["actor_template"].get("armor_class"),
                        actions=[r.get("display_name") for r in bundle["action_catalog"]], skipped=bundle["diagnostics"]["skipped"])
        except Exception as exc:  # noqa: BLE001
            info["compile_error"] = f"{type(exc).__name__}: {exc}"
        fighters[pid] = info
    entrants = [pid for pid in fighters if "compile_error" not in fighters[pid]]
    random.Random(bracket_seed).shuffle(entrants)
    size = 2 ** math.ceil(math.log2(max(2, len(entrants))))
    slots: list[str | None] = entrants + [None] * (size - len(entrants))
    # Spread byes: pair slot i with slot size-1-i so byes meet the top of the draw.
    order = [slots[i] for pair in zip(range(size // 2), range(size - 1, size // 2 - 1, -1)) for i in pair]
    assert sorted(x for x in order if x) == sorted(entrants)
    matches: list[dict] = []
    eliminated: dict[str, str] = {}
    started = time.time()
    base = out / "scratch"
    with multiprocessing.get_context("spawn").Pool(workers, initializer=_init, initargs=(str(base), entrants, str(T.APP))) as pool:
        def spec(label, a, b):
            return {"label": label, "a": a, "b": b, "bracket_seed": bracket_seed}

        wb = order
        wb_losers_by_round = []
        rnd = 0
        while len(wb) > 1:
            rnd += 1
            results = run_round(pool, [spec(f"WB{rnd}-{i + 1}", wb[2 * i], wb[2 * i + 1]) for i in range(len(wb) // 2)], matches)
            wb = [r["winner"] for r in results]
            wb_losers_by_round.append([r["loser"] for r in results])
            print(f"WB round {rnd} done ({int(time.time() - started)} s)", flush=True)
        wb_champion = wb[0]
        lb: list[str | None] = []
        lb_round = 0
        for r, losers in enumerate(wb_losers_by_round, 1):
            if r == 1:
                lb_round += 1
                results = run_round(pool, [spec(f"LB{lb_round}-{i + 1}", losers[2 * i], losers[2 * i + 1]) for i in range(len(losers) // 2)], matches)
            else:
                lb_round += 1
                incoming = list(reversed(losers))  # cross over to avoid immediate rematches
                results = run_round(pool, [spec(f"LB{lb_round}-{i + 1}", lb[i], incoming[i]) for i in range(len(lb))], matches)
            for result in results:
                if result.get("loser"):
                    eliminated[result["loser"]] = f"LB{lb_round}"
            lb = [x["winner"] for x in results]
            if r > 1 and len(lb) > 1:  # consolidate only after the drop-in round, so the next WB losers each meet one survivor
                lb_round += 1
                results = run_round(pool, [spec(f"LB{lb_round}-{i + 1}", lb[2 * i], lb[2 * i + 1]) for i in range(len(lb) // 2)], matches)
                for result in results:
                    if result.get("loser"):
                        eliminated[result["loser"]] = f"LB{lb_round}"
                lb = [x["winner"] for x in results]
            print(f"LB through WB round {r} losers ({int(time.time() - started)} s)", flush=True)
        lb_champion = lb[0]
        final = run_round(pool, [spec("GF-1", wb_champion, lb_champion)], matches)[0]
        grand = [final]
        if lb_champion and final["winner"] == lb_champion:
            reset = run_round(pool, [spec("GF-2 (reset)", wb_champion, lb_champion)], matches)[0]
            grand.append(reset)
        champion = grand[-1]["winner"]
        runner_up = grand[-1]["loser"] or (lb_champion if champion == wb_champion else wb_champion)
    shutil.rmtree(base, ignore_errors=True)
    print(f"{len(matches)} matches, {sum(len(m['fights']) for m in matches)} fights in {int(time.time() - started)} s", flush=True)
    write_reports(out, fighters, matches, eliminated, champion, runner_up, bracket_seed, lb_round)


def write_reports(out, fighters, matches, eliminated, champion, runner_up, bracket_seed, last_lb_round) -> None:
    stats = {pid: {"mw": 0, "ml": 0, "fw": 0, "fl": 0, "fd": 0, "dmg": [], "err": 0} for pid in fighters}
    for m in matches:
        stats[m["winner"]]["mw"] += 1
        stats[m["loser"]]["ml"] += 1
        for f in m["fights"]:
            for pid in (m["a"], m["b"]):
                if f.get("error"):
                    stats[pid]["err"] += 1
                    continue
                stats[pid]["dmg"].append((f.get("damage") or {}).get(pid, 0))
                if f.get("winner") == pid:
                    stats[pid]["fw"] += 1
                elif f.get("winner") is None:
                    stats[pid]["fd"] += 1
                else:
                    stats[pid]["fl"] += 1

    def placement(pid):
        if pid == champion:
            return 1
        if pid == runner_up:
            return 2
        where = eliminated.get(pid)
        if where is None:
            return None
        # Standard placing: 3 + everyone knocked out in a later losers round.
        return 3 + sum(1 for other in eliminated.values() if int(other[2:]) > int(where[2:]))

    rows = []
    for pid, info in fighters.items():
        s = stats[pid]
        rows.append({
            "place": placement(pid) if "compile_error" not in info else None, "name": info["name"], "builder": info.get("builder"),
            "seed": info.get("seed") or "", "path": info.get("path"), "hp": info.get("hp"), "ac": info.get("ac"),
            "matches_won": s["mw"], "matches_lost": s["ml"], "fights_won": s["fw"], "fights_lost": s["fl"], "fights_drawn": s["fd"],
            "fight_errors": s["err"], "avg_damage": round(statistics.mean(s["dmg"]), 1) if s["dmg"] else None,
            "eliminated_in": eliminated.get(pid, "" if pid in (champion, runner_up) else "-"), "project_id": pid,
            "compile_error": info.get("compile_error", ""),
        })
    rows.sort(key=lambda r: (r["place"] or 999, -(r["avg_damage"] or 0)))
    (out / "results.json").write_text(json.dumps({"bracket_seed": bracket_seed, "fighters": fighters, "matches": matches, "standings": rows},
                                                 indent=1, ensure_ascii=False), encoding="utf-8")
    with (out / "fighters.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    name = lambda pid: fighters[pid]["name"] if pid else "bye"  # noqa: E731
    lines = [f"# Factory double-elimination tournament", "",
             f"Bracket seed `{bracket_seed}`. The current default arena, local Dao AI on both sides, best of 3 with sides alternating.", "",
             f"**Champion: {name(champion)}** ({fighters[champion].get('builder')}). Runner-up: {name(runner_up)}.", "",
             "## Final standings", "",
             "| Place | Character | Builder | Seed | Path | HP | AC | Matches W-L | Fights W-L-D | Avg dmg/fight | Out in |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['place']} | {r['name']} | {r['builder']} | {r['seed']} | {r['path']} | {r['hp']} | {r['ac']} | "
                     f"{r['matches_won']}-{r['matches_lost']} | {r['fights_won']}-{r['fights_lost']}-{r['fights_drawn']} | {r['avg_damage']} | {r['eliminated_in']} |")
    groups = collections.defaultdict(list)
    for r in rows:
        if r["place"]:
            groups[r["builder"]].append(r)
    lines += ["", "## By builder", "", "| Builder | Characters | Avg place | Best place | Avg dmg/fight |", "|---|---|---|---|---|"]
    for builder, members in sorted(groups.items()):
        lines.append(f"| {builder} | {len(members)} | {statistics.mean(m['place'] for m in members):.1f} | {min(m['place'] for m in members)} | "
                     f"{statistics.mean(m['avg_damage'] or 0 for m in members):.1f} |")
    lines += ["", "## Matches", ""]
    for m in matches:
        fights = "; ".join(
            f"{name(f['winner']) if f.get('winner') else ('error' if f.get('error') else 'draw')} r{f.get('rounds')}" for f in m["fights"])
        lines.append(f"- **{m['label']}**: {name(m['winner'])} def. {name(m['loser'])} {max(m['score'])}-{min(m['score'])}"
                     f"{' (on damage)' if m['decided_by'] == 'damage' else ''} — {fights}")
    errors = [(m, f) for m in matches for f in m["fights"] if f.get("error")]
    draws = sum(1 for m in matches for f in m["fights"] if not f.get("error") and not f.get("winner"))
    total = sum(len(m["fights"]) for m in matches)
    lines += ["", "## Problems", "", f"- Fights that hit the 20-round limit: {draws} of {total}"]
    lines += [f"- Fight error in {m['label']}: {f['error'][:300]}" for m, f in errors[:20]]
    lines += [f"- Could not compile {r['name']}: {r['compile_error']}" for r in rows if r["compile_error"]]
    (out / "bracket.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
