"""Host AI-turn probe, using table_speed_probe's real HTTP/owned-run harness.

Run this script from the probe checkout with --app pointing at the tree to
measure. Input data is copied: neither that tree nor the scene is patched.
Journal timestamps have 50 ms polling resolution, including profile boundaries.
Profile runs are explicitly separate from unprofiled timing runs.
"""
from __future__ import annotations

import argparse
import profile as python_profile

from httpx import HTTPStatusError
import hashlib
import json
import os
from pathlib import Path
import pstats
import resource
import shutil
import subprocess
import sys
import tempfile
import threading
import time

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.table_speed_probe import loopback_table, owned_run


def expand_table_texts(response):
    """Expand the compact table text pool at the JSON response boundary."""
    if not isinstance(response, dict) or not isinstance(response.get("table_texts"), list):
        return response
    texts = response["table_texts"]

    def expand(value):
        if isinstance(value, dict):
            if len(value) == 1 and "$table_text" in value:
                return texts[value["$table_text"]]
            return {key: expand(item) for key, item in value.items()}
        if isinstance(value, list):
            return [expand(item) for item in value]
        return value

    return expand({key: value for key, value in response.items() if key != "table_texts"})


class NotRunnable(Exception):
    """The requested app/scene lacks a prerequisite; never patch it."""


def journal_summary(journal: Path, reference: Path | None = None, *, through=None) -> dict:
    """Compare exact played bytes; an intentionally shorter prefix is valid."""
    lines = journal.read_bytes().splitlines(keepends=True)
    if through is not None:
        lines = [line for line in lines if json.loads(line)["record_sequence"] <= through]
    expected = reference.read_bytes().splitlines(keepends=True) if reference else []
    first_difference = None
    if reference:
        for index, line in enumerate(lines):
            if index >= len(expected) or line != expected[index]:
                first_difference = json.loads(line)["record_sequence"]
                break
    return {"journal_md5": hashlib.md5(b"".join(lines)).hexdigest(),
            "last_sequence": json.loads(lines[-1])["record_sequence"] if lines else 0,
            "first_different_sequence": first_difference}


class ThreadProfiles:
    """Thread-local deterministic profiles, merged into cProfile-compatible pstats.

    CPython 3.12's C profiler reserves one process-wide monitoring slot, so
    enabling a C profiler from every thread conflicts. One all-thread callback
    dispatches to stdlib Python profiles instead, keeping their stacks separate.
    No engine functions are wrapped; profile overhead never enters timing runs.
    """
    def __init__(self, path):
        self.path = Path(path) if path else None
        self.profiles = {}
        self.active = False
        self.started = False
        self.stopped_at = None

    def _time(self):
        return self.stopped_at if self.stopped_at is not None else time.perf_counter()

    def _attach(self, frame, event, arg):
        if not self.active:
            return
        # Thread objects, unlike numeric identifiers, cannot be reused by a
        # later worker while its predecessor's profile is still retained.
        thread = threading.current_thread()
        profiler = self.profiles.get(thread)
        if profiler is None:
            if event != "call":
                return
            profiler = self.profiles[thread] = python_profile.Profile(timer=self._time)
        # Attaching mid-stack also sees returns for callers that were never
        # entered. Start at complete Python calls, not those unmatched returns.
        if isinstance(profiler.cur[-2], python_profile.Profile.fake_frame) and event != "call":
            return
        profiler.dispatcher(frame, event, arg)

    def start(self):
        if self.path and not self.started:
            self.started = self.active = True
            threading.setprofile_all_threads(self._attach)

    def stop(self):
        if self.active:
            self.stopped_at = time.perf_counter()
            self.active = False
            threading.setprofile_all_threads(None)

    def save(self):
        self.stop()
        if self.path:
            if not self.started or not self.profiles:
                raise NotRunnable("the requested profile turn was not reached")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            stats = pstats.Stats()
            for profiler in self.profiles.values():
                stats.add(profiler)
            stats.dump_stats(str(self.path))


class JournalWatch:
    """Tail complete records on a probe thread, never through the HTTP server."""
    resolution = .05

    def __init__(self, match_dir, human, reference, until, profiles):
        self.path = match_dir / "Journal.ndjson"
        self.human, self.until, self.profiles = human, until, profiles
        self.expected = reference.read_bytes().splitlines(keepends=True)
        self.rows = []
        self.current = None
        self.last_sequence = 0
        self.cutoff = None
        self.reason = None
        self.error = None
        self.offset = 0
        self.index = 0
        self._lock = threading.RLock()
        self._done = threading.Event()
        genesis = json.loads((match_dir / "GenesisState.json").read_text())
        # Historical records establish the initial boundary but aren't timed.
        self._events(genesis["initial_events"], 0, None)
        self.poll(historical=True)
        self.thread = threading.Thread(target=self._run, name="ai-turn-journal", daemon=True)

    def _events(self, events, sequence, stamp):
        for event in events:
            actor = event.get("actor_id")
            key = (actor, event.get("payload", {}).get("round"))
            if event["event_type"] == "TURN_STARTED":
                self.current = {"actor_id": actor, "round": key[1],
                                "first_sequence": sequence, "started": stamp}
                if stamp is not None and self.until == key:
                    self.profiles.start()
            elif event["event_type"] == "TURN_ENDED":
                if self.current and self.current["actor_id"] == actor:
                    self._finish(sequence, stamp)
                if stamp is not None and self.until == key and self.reason is None:
                    self.profiles.stop()
                    self.cutoff, self.reason = sequence, "until_turn"

    def _finish(self, sequence, stamp):
        row, self.current = self.current, None
        if row and stamp is not None and row["started"] is not None and row["actor_id"] != self.human:
            started = row.pop("started")
            self.rows.append({**row, "last_sequence": sequence,
                              "ms": max(0, (stamp - started) * 1000)})

    def poll(self, historical=False):
        with self._lock, self.path.open("rb") as stream:
            stream.seek(self.offset)
            while line := stream.readline():
                if not line.endswith(b"\n"):
                    break  # an append in flight, not a malformed record
                self.offset = stream.tell()
                record = json.loads(line)
                stamp = None if historical else time.perf_counter()
                sequence = record["record_sequence"]
                self.last_sequence = sequence
                if self.reason is None:
                    if self.index >= len(self.expected) or line != self.expected[self.index]:
                        self.cutoff, self.reason = sequence, "journal_diverged"
                    self._events(record.get("events", []), sequence, stamp)
                    if record.get("terminal_result"):
                        self._finish(sequence, stamp)
                    if self.reason is None and self.index + 1 == len(self.expected):
                        self.cutoff, self.reason = sequence, "reference_end"
                self.index += 1
            if historical:
                # Existing scene data must be a byte-identical reference prefix.
                if self.reason == "journal_diverged":
                    raise NotRunnable("scene journal is not a prefix of --reference")
                self.rows.clear()

    def start(self):
        if self.current:
            self.current["started"] = time.perf_counter()
            if self.until == (self.current["actor_id"], self.current["round"]):
                self.profiles.start()
        self.thread.start()

    def _run(self):
        try:
            while not self._done.wait(self.resolution):
                self.poll()
        except Exception as exc:
            self.error = exc

    def stop_requested(self):
        if self.error:
            raise self.error
        return self.reason is not None

    def close(self):
        self._done.set()
        self.thread.join()
        self.poll()
        self.profiles.stop()


def reference_actions(reference):
    records = [json.loads(line) for line in reference.read_bytes().splitlines()]
    commits = {r["transaction_id"]: r for r in records if r["record_type"] == "COMMIT"}
    actions = {}
    for row in records:
        if row["record_type"] != "PREPARE" or row["transaction_id"] not in commits:
            continue
        commit = commits[row["transaction_id"]]
        # COMMIT contains the resolved answers (including REACTION_RESOLVED
        # checkpoints); PREPARE can still have an empty reaction_decisions list.
        if "reaction_decisions" not in commit["intent"]:
            raise NotRunnable("reference intent lacks reaction_decisions")
        actions[row["pre_state_version"]] = (row, commit["intent"])
    return actions


def replay_request(action, human):
    prepare, intent = action
    binding = prepare.get("candidate_binding", {})
    required = ("candidate_id", "decision_id", "actor_id")
    if any(not binding.get(k) for k in required):
        raise NotRunnable("reference candidate_binding lacks candidate/decision/actor")
    for key in ("placement_destination", "relation_change", "table_fact"):
        if intent.get(key) is not None:
            raise NotRunnable(f"reference needs a non-act table command: {key}")
    body = {"candidate_id": binding["candidate_id"], "decision_id": binding["decision_id"],
            "state_version": prepare["pre_state_version"], "option_ids": intent["option_ids"],
            # Let automatic reactors decide normally. Only replay the human's
            # answers, on both human actions and AI actions that asked them.
            "reactions": [r for r in intent["reaction_decisions"] if r["reactor_id"] == human]}
    suffix = "act"
    if intent.get("movement_path") is not None:
        suffix = "movement-path/commit"
        body.pop("option_ids")  # TabletopRouteCommitRequest has no option selector
        body.update(actor_id=binding["actor_id"], waypoints=intent["movement_path"],
                    movement_mode=intent.get("movement_mode") or "walk")
    return suffix, body


def app_commit(app_root):
    result = subprocess.run(["git", "-C", str(app_root), "rev-parse", "HEAD"],
                            text=True, capture_output=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def check_app(app_root):
    for path in ("app/api.py", "app/core.py", "agent_seats/runner.py"):
        if not (app_root / path).is_file():
            raise NotRunnable(f"--app lacks {path}")
    if not hasattr(threading, "setprofile_all_threads"):
        raise NotRunnable("Python lacks threading.setprofile_all_threads (requires 3.12+)")
    sys.path.insert(0, str(app_root))
    try:
        from app import api
        from app.models import TabletopActRequest
    except (ImportError, AttributeError) as exc:
        raise NotRunnable(f"app import: {exc}") from exc
    if not Path(api.__file__).resolve().is_relative_to(app_root):
        raise NotRunnable("another app tree is already imported; use a fresh process for --app")
    fields = getattr(TabletopActRequest, "model_fields", {})
    if any(name not in fields for name in ("candidate_id", "decision_id", "state_version", "reactions")):
        raise NotRunnable("TabletopActRequest lacks replay fields")


def run_probe(app_root, data, matches, scratch, *, reference, match_id=None, until=None, profile=None):
    """Measure one isolated run; the caller retains the single JSON result."""
    app_root, data, matches, reference = map(lambda p: Path(p).resolve(), (app_root, data, matches, reference))
    if profile and until is None:
        raise NotRunnable("--profile needs --until-turn ACTOR,ROUND (choose the slowest timing row)")
    check_app(app_root)
    commit = app_commit(app_root)
    if not commit:
        raise NotRunnable("--app has no readable git commit")
    try:
        rows = json.loads(matches.read_text())["matches"]
        selected = [r for r in rows if match_id is None or r["match_id"] == match_id]
        if len(selected) != 1:
            raise NotRunnable("matches.json must select one match; use --match-id")
        scene = selected[0]
        mid, human = scene["match_id"], scene["human_actor_id"]
        actions = reference_actions(reference)
    except (KeyError, ValueError, OSError) as exc:
        raise NotRunnable(f"scene/reference: {exc}") from exc
    destination = Path(scratch) / "data"
    shutil.copytree(data, destination)
    load_start = os.getloadavg()
    started = time.perf_counter()
    profiles = ThreadProfiles(profile)
    drives = []

    def record_drive(status):
        if status.get("turn_ms") is not None and (
                not drives or drives[-1]["turn_ms"] != status["turn_ms"]):
            drives.append({k: status.get(k) for k in ("turn_ms", "acquisition_ms", "acquisitions", "steps")})

    with loopback_table(app_root, destination) as (app, meter, raw_request, port):
        def request(*args, **kwargs):
            response, timing = raw_request(*args, **kwargs)
            return expand_table_texts(response), timing

        seats, combat = app.state.agent_seats, app.state.combat
        for name in ("start", "status", "set_paused", "drive"):
            if not callable(getattr(seats, name, None)):
                raise NotRunnable(f"app-owned seat runner lacks {name}")
        routes = {route.path for route in app.routes}
        for suffix in ("automatic-run", "seat-status", "act", "auto-step", "playback", "state"):
            if "/api/tabletop/matches/{match_id}/" + suffix not in routes:
                raise NotRunnable(f"app lacks the {suffix} route")
        match_dir = combat._match_dir(mid)
        for filename in ("Journal.ndjson", "GenesisState.json", "Manifest.json"):
            if not (match_dir / filename).is_file():
                raise NotRunnable(f"scene lacks {filename}")
        if any(row.get("control") == "MODEL" for row in seats.seats(mid).values()):
            raise NotRunnable("scene has a live model seat; use built-in AI")
        watcher = JournalWatch(match_dir, human, reference, until, profiles)
        watcher.start()
        try:
            while not watcher.stop_requested():
                manifest = json.loads((match_dir / "Manifest.json").read_text())
                if manifest.get("terminal_result") is not None:
                    break
                state, _ = request(mid, "state?fog=true&compact=true")
                if watcher.stop_requested():
                    break
                record_drive(seats.status(mid))
                menu, pending = state.get("menu"), state.get("pending_action")
                if not isinstance(menu, dict) or not menu:
                    raise NotRunnable("state lacks a complete menu")
                if pending or menu.get("manual"):
                    action = actions.get(menu.get("state_version"))
                    if action is None:
                        raise NotRunnable("reference lacks the next human intent/reaction")
                    suffix, body = replay_request(action, human)
                    if pending:
                        if pending["reaction"]["context"]["reactor_id"] != human:
                            raise NotRunnable("a non-human manual reaction needs an answer")
                        suffix = pending["method"].replace("_", "-")
                        body = {**pending["request"], "reactions": body["reactions"]}
                        if not body["reactions"]:
                            raise NotRunnable("reference lacks the human reaction answer")
                    elif action[0]["candidate_binding"]["actor_id"] != human or menu.get("actor_id") != human:
                        raise NotRunnable("a manual turn does not belong to human_actor_id")
                    result, _ = request(mid, suffix, body)
                    if result["status"] != "COMMITTED":
                        raise NotRunnable(f"reference human command returned {result['status']}")
                    watcher.poll()
                    if watcher.stop_requested():
                        break
                    # The human may take multiple actions before ending the turn.
                    if action[0]["candidate_binding"].get("kind") != "END_TURN" and not pending:
                        continue
                status = seats.status(mid)
                if (not status["running"] and status.get("turn_ms") is not None and
                        (not drives or drives[-1]["turn_ms"] != status["turn_ms"])):
                    # An act/reaction response can already have scheduled and
                    # finished the owned run; do not replace it with an empty drive.
                    record_drive(status)
                    continue
                status, _, _ = owned_run(request, mid, timeout=3600,
                                          stop_requested=watcher.stop_requested)
                record_drive(status)
                watcher.poll()
        finally:
            # Quiesce through the normal Pause command, never abandon a worker
            # that still owns the copied scene when TemporaryDirectory exits.
            if seats.status(mid)["running"]:
                request(mid, "playback", {"paused": True})
                while seats.status(mid)["running"]:
                    time.sleep(.05)
            record_drive(seats.status(mid))
            watcher.close()
        if until and watcher.reason not in ("until_turn", "journal_diverged"):
            raise NotRunnable(f"requested actor turn not reached: {until[0]},{until[1]}")
        profiles.save()
        summary = journal_summary(match_dir / "Journal.ndjson", reference, through=watcher.cutoff)
        report = {"probe_version": 1, "app": str(app_root), "app_commit": commit,
                  "match_id": mid, "human_actor_id": human, "port": port,
                  "profiled": bool(profile), "profile_file": str(Path(profile).resolve()) if profile else None,
                  "poll_resolution_ms": int(JournalWatch.resolution * 1000),
                  "turns": watcher.rows, "drives": drives, **summary,
                  "observed_last_sequence": watcher.last_sequence, "stop_reason": watcher.reason,
                  "wall_seconds": time.perf_counter() - started,
                  "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  "loadavg_start": list(load_start), "loadavg_end": list(os.getloadavg())}
    return report


def actor_round(value):
    try:
        actor, number = value.rsplit(",", 1)
        if not actor or int(number) < 1:
            raise ValueError
        return actor, int(number)
    except ValueError:
        raise argparse.ArgumentTypeError("expected ACTOR_ID,ROUND (positive round)")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--matches", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--match-id")
    parser.add_argument("--until-turn", type=actor_round)
    parser.add_argument("--profile", type=Path, help="separate cProfile-compatible pstats file; requires --until-turn")
    parser.add_argument("--output", type=Path, required=True, help="one JSON result (never overwritten)")
    parser.add_argument("--work-dir", type=Path, help="scratch parent, defaults to output's parent")
    args = parser.parse_args(argv)
    if args.output.exists() or (args.profile and args.profile.exists()):
        parser.error("output/profile already exists; preserve each run separately")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    work = args.work_dir or args.output.parent
    work.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="ai-turn-", dir=work) as scratch:
            report = run_probe(args.app, args.data, args.matches, scratch, reference=args.reference,
                               match_id=args.match_id, until=args.until_turn, profile=args.profile)
        code = 0
    except (NotRunnable, ImportError, AttributeError, FileNotFoundError, HTTPStatusError) as exc:
        reason = str(exc)
        if isinstance(exc, HTTPStatusError):
            reason += f"; response body: {exc.response.text}"
        report, code = {"status": "not runnable", "reason": reason}, 3
        print(f"not runnable: {reason}", file=sys.stderr)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
