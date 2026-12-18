"""D1 data collector: AI-vs-AI self-play fights turned into training records.

In-process, no browser or server (the same style as hunt152_fast.py and the
agent_seats runner): every seat is set to MODEL control with a `SelfPlayProvider`
that reads the exact offered letter->payload binding and the built-in
controller's own pick from SeatRunner's documented self-play seam
(`SeatRunner._last_choice_binding`, see agent_seats/runner.py) and answers with
the alias whose payload *is* that pick -- never a fixed letter, since
agent_seats/choices.py's budget packing can drop the controller's own
alternative from the offered menu (it is "intentional"ally_support packing
behaviour, not something this collector can assume). When the built-in pick
genuinely is not offered this decision, the provider answers with the first
offered alias and the row is later recorded with a null teacher label -- it
is never counted as a "the model matched the teacher" row.

Because the live letter order from choices.py's packing is not independent of
the controller's own preference (its pick is preferentially placed first), the
collector re-letters every record deterministically per decision_id when it
writes the training shard, so a model trained on this data cannot infer the
answer from its position. Re-lettering uses `agent_seats.choices.decision_payload`
to recover the clean situation text and option texts from the captured prompt,
then re-renders the option list under the shuffled letters -- it does not
change what information is present, only its position.

This process is only ever run on, or deletes recursively from, paths that are
not the live data root (`~/.local/state/cultivation-factory`) or inside/above
it, and a one-time copy of the live roster/maps into --scratch-root is made
before any fight runs; every match plays in its own throwaway userdata root
under that scratch tree, deleted after each fight.

Usage:
  d1_collect.py --out-dir DIR --fights 6 --max-rounds 10 --seed 1
"""
import argparse
import gzip
import hashlib
import json
import multiprocessing
import os
import random
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from contextlib import contextmanager
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))

from agent_seats import decision_records  # noqa: E402
from agent_seats.choices import decision_payload  # noqa: E402
from agent_seats.providers import ProviderRegistry  # noqa: E402
from agent_seats.runner import SeatRunner  # noqa: E402
from tools.d1_validate import validate_record  # noqa: E402
from combat.factory_compiler import compile_character  # noqa: E402
from combat.gate4_controller import LocalDeterministicController  # noqa: E402
from combat.gate5_service import CombatService  # noqa: E402
from combat.tabletop import normalize_map, to_battlefield  # noqa: E402
from combat.tabletop_service import TabletopService  # noqa: E402

LIVE_ROOT = (Path.home() / ".local/state/cultivation-factory").resolve()
LIVE_ROSTER = LIVE_ROOT / "portable_characters"
LIVE_MAPS = LIVE_ROOT / "combat_maps"
BUILTIN_MAPS_DIR = APP / "combat" / "maps"
OWNER_MAPS = ("bamboo-road", "wooden-dungeon")
SHEET_NAME = "Tianxia_Owner_Character_Sheet_v1.json"
TEAM_SIZES = (1, 2, 3, 4)
DEFAULT_CAP_BYTES = 60_000
DEFAULT_FREE_FLOOR_GB = 40
FIGHT_WALL_CLOCK_S = 90
FIGHT_DRIVE_CHUNK = 16
HARD_KILL_GRACE_S = 30


def reject_if_protected(path, label):
    """Refuse a destination that is the live data root, under it, or above it.

    Resolves symlinks first, so a symlinked detour into the live root is
    caught the same as a direct path. Scratch and output locations are both
    checked with this before any directory is created or written to.
    """
    resolved = path.resolve()
    if resolved == LIVE_ROOT or resolved.is_relative_to(LIVE_ROOT) or LIVE_ROOT.is_relative_to(resolved):
        raise SystemExit(f"Refusing {label} at/under/over the live data root ({LIVE_ROOT}): {resolved}")


def safe_rmtree(path, scratch_root):
    """Delete only a path this run created strictly under its own scratch root."""
    resolved_path = assert_path_owned(path, scratch_root, "delete target")
    if resolved_path == scratch_root.resolve():
        raise RuntimeError("refusing to delete the scratch root itself")
    shutil.rmtree(resolved_path, ignore_errors=True)


def assert_path_owned(path, owner_root, label="path"):
    """Refuse to write/create/delete through a symlink escape.

    Checks the real, symlink-resolved location of `path` -- not just the
    two root directories (`reject_if_protected` only covers those) -- stays
    inside `owner_root`. A pre-existing symlink anywhere along the way (the
    leaf itself, or an ancestor like a `fights/` directory planted before
    this run) is exactly what `Path.resolve()` follows and this then
    catches: it never silently writes through such a link. Called before
    every mkdir/open/copy this script performs under a scratch or output
    root, not only once at the top.
    """
    path = Path(path).absolute()
    owner_root = Path(owner_root).absolute()
    for component in (path, *path.parents, owner_root, *owner_root.parents):
        if component.is_symlink():
            raise RuntimeError(f"refusing symlink in {label}: {component}")
    owner_resolved = owner_root.resolve()
    resolved = path.resolve()
    if resolved != owner_resolved and not resolved.is_relative_to(owner_resolved):
        raise RuntimeError(f"refusing to touch {label} outside its owned root "
                           f"(possible symlink escape): {path} -> {resolved}")
    return resolved


@contextmanager
def _owned_parent_fd(path, owner_root):
    """Pin a no-follow parent for owned file creation, publication and cleanup."""
    path = assert_path_owned(path, owner_root, "new file")
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in path.parts[1:-1]:
            next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        yield fd, path.name
    finally:
        os.close(fd)


def open_owned_new(path, owner_root):
    """Exclusively create a file through pinned no-follow parents and leaf."""
    with _owned_parent_fd(path, owner_root) as (fd, name):
        leaf_fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                          0o600, dir_fd=fd)
        return os.fdopen(leaf_fd, "wb")


@contextmanager
def atomic_owned_new(path, owner_root):
    """Publish a closed, synced shard without overwriting any existing file.

    Each unique lineage owns one hidden partial file on the output filesystem.
    A killed worker may leave that partial; its parent removes it only after
    joining the worker. Readers only see the final name after gzip is complete.
    """
    with _owned_parent_fd(path, owner_root) as (fd, name):
        partial = f".{name}.partial"
        leaf_fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                          0o600, dir_fd=fd)
        try:
            with os.fdopen(leaf_fd, "wb") as raw:
                yield raw
                raw.flush()
                os.fsync(raw.fileno())
            # link is atomic and refuses an existing destination, unlike rename.
            os.link(partial, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        finally:
            os.unlink(partial, dir_fd=fd)


def discard_partial_shard(out_dir, lineage_id):
    """Remove only this joined worker's unpublished shard, without following links."""
    path = out_dir / f".{lineage_id}.jsonl.gz.partial"
    with _owned_parent_fd(path, out_dir) as (fd, name):
        try:
            os.unlink(name, dir_fd=fd)
        except FileNotFoundError:
            pass


def mkdir_owned(path, owner_root, *, exist_ok=False):
    """Create directories through pinned no-follow parents, including the root.

    Validation alone cannot protect mkdir from a link substituted after the
    check. Each traversal refuses links before creating the next component.
    """
    path = assert_path_owned(path, owner_root, "directory")
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for index, part in enumerate(path.parts[1:]):
            try:
                os.mkdir(part, mode=0o700, dir_fd=fd)
            except FileExistsError:
                if index == len(path.parts) - 2 and not exist_ok:
                    raise
            next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = next_fd
    finally:
        os.close(fd)


def copy_owned_new(src, dest, owner_root):
    """Copy into a fresh, no-follow destination; never overwrite shared files."""
    with open(src, "rb") as source, open_owned_new(dest, owner_root) as target:
        shutil.copyfileobj(source, target)


def disk_free_gb(path):
    """Free space on path's filesystem; walks up to an existing ancestor first."""
    existing = path if path.exists() else next((p for p in path.parents if p.exists()), Path("/"))
    return shutil.disk_usage(existing).free / (1024 ** 3)


def ensure_scratch_roster(scratch_root):
    """Copy the live portable roster and usable maps once; never write back."""
    roster_dir = scratch_root / "portable_characters"
    maps_dir = scratch_root / "combat_maps"
    # Checked unconditionally, even on the "already exists" reuse path: a
    # symlink planted at exactly this path before the run would otherwise
    # be silently reused rather than rejected.
    assert_path_owned(roster_dir, scratch_root, "scratch roster directory")
    assert_path_owned(maps_dir, scratch_root, "scratch maps directory")
    if not roster_dir.exists():
        mkdir_owned(roster_dir, scratch_root)
        for src in sorted(LIVE_ROSTER.glob("*/current.zip")):
            dest = roster_dir / src.parent.name
            assert_path_owned(dest, scratch_root, "scratch roster pid directory")
            mkdir_owned(dest, scratch_root)
            dest_zip = dest / "current.zip"
            assert_path_owned(dest_zip, scratch_root, "scratch roster zip")
            copy_owned_new(src, dest_zip, scratch_root)
    if not maps_dir.exists():
        mkdir_owned(maps_dir, scratch_root)
        for name in OWNER_MAPS:
            dest_map = maps_dir / f"{name}.json"
            assert_path_owned(dest_map, scratch_root, "scratch owner map copy")
            copy_owned_new(LIVE_MAPS / f"{name}.json", dest_map, scratch_root)
        for src in sorted(BUILTIN_MAPS_DIR.glob("builtin-*.json")):
            if not json.loads(src.read_text(encoding="utf-8")).get("retired"):
                dest_map = maps_dir / src.name
                assert_path_owned(dest_map, scratch_root, "scratch builtin map copy")
                copy_owned_new(src, dest_map, scratch_root)
    return roster_dir, maps_dir


def load_roster(roster_dir):
    """pid -> parsed owner character sheet, from the scratch copy only."""
    sheets = {}
    for path in sorted(roster_dir.glob("*/current.zip")):
        with zipfile.ZipFile(path) as archive:
            sheets[path.parent.name] = json.loads(archive.read(SHEET_NAME))
    return sheets


def roster_hash(roster):
    """Stable short fingerprint of the exact roster content used this run."""
    return hashlib.sha256(json.dumps(roster, sort_keys=True).encode("utf-8")).hexdigest()[:10]


def load_maps(maps_dir):
    """map stem -> battlefield dict, normalized the same way hunt152_fast.py reads maps."""
    maps = {}
    for path in sorted(maps_dir.glob("*.json")):
        maps[path.stem] = to_battlefield(normalize_map(json.loads(path.read_text(encoding="utf-8"))))
    return maps


def team_positions(battlefield, side_key, actor_ids, default_xy):
    spots = [(spot["x"], spot["y"]) for spot in (battlefield.get("team_starts") or {}).get(side_key) or []]
    positions = {}
    for i, actor_id in enumerate(actor_ids):
        spot = spots[i] if i < len(spots) else (spots[0] if spots else default_xy)
        positions[actor_id] = {"x": spot[0], "y": spot[1]}
    return positions


class SelfPlayProvider:
    """Answers with the offered alias whose payload is the built-in
    controller's own pick, read from SeatRunner's documented self-play
    binding seam (`runner._last_choice_binding`) -- never decoded from the
    prompt text, which by design never reveals which alias is correct (that
    is exactly the property that keeps a real model's input fair).

    If the built-in pick is not actually offered this decision (choices.py's
    turn_options/build_prompt budget packing can drop it to fit a smaller
    menu), answers with the first offered alias so the fight still proceeds;
    SeatRunner's own `built_in_offer()` lookup already leaves `teacher_label`
    null for a row where the pick was not offered, so that row is correctly
    excluded as a "matches the teacher" label downstream, not misrepresented.
    """
    def __init__(self):
        self.runner = None  # type: SeatRunner | None

    def __call__(self, provider, prompt, png):
        binding = getattr(self.runner, "_last_choice_binding", None) if self.runner is not None else None
        if not binding:
            raise RuntimeError("SelfPlayProvider was called before a runner bound its choice binding")
        return self.pick(binding), None

    @staticmethod
    def pick(binding):
        answers, builtin, kind = binding["answers"], binding["builtin"], binding["kind"]
        if kind == "TURN":
            letter = next((k for k, v in answers.items() if (v.get("plan") or [None])[0] == builtin), None)
        else:
            letter = next((k for k, v in answers.items() if v == builtin), None)
        return letter if letter is not None else sorted(answers)[0]


def reshuffle_aliases(prompt, answers, chosen_id, built_in_id, decision_id):
    """Re-letter one decision's offered options, deterministically per
    decision_id, so the live execution's letter order -- which can put the
    controller's own pick first -- never leaks that position into training
    data. Returns (state, options, alias_payload, label, teacher_label).

    Uses agent_seats.choices.decision_payload to recover the clean situation
    text (already stripped of every "X) ..."/"For ...:"/"Reply ..." line) and
    each option's own complete text (shared-effect lines already folded in),
    then re-renders the option list under the new letters -- the information
    content is unchanged, only its position.
    """
    parsed = decision_payload(prompt)
    old_letters = sorted(parsed["options"])
    if not old_letters:
        return parsed["state"], dict(parsed["options"]), dict(answers or {}), chosen_id, built_in_id
    shuffled = old_letters[:]
    random.Random(f"alias-shuffle:{decision_id}").shuffle(shuffled)
    remap = dict(zip(old_letters, shuffled))  # old letter -> new letter
    reverse = {new: old for old, new in remap.items()}
    new_letters = sorted(reverse)
    # Build every exported structure by iterating the NEW letters in sorted
    # order, so dict/JSON insertion order -- not just the key names -- carries
    # no trace of which original letter the live execution offered first.
    # (A prior version kept the original iteration order here: the letters
    # changed but the first *position* in "options"/"alias_payload" was
    # still always the controller's own pick.)
    new_options = {letter: parsed["options"][reverse[letter]] for letter in new_letters}
    new_answers = {letter: (answers or {})[reverse[letter]] for letter in new_letters
                   if reverse[letter] in (answers or {})}
    new_label = remap.get(chosen_id) if chosen_id is not None else None
    new_teacher = remap.get(built_in_id) if built_in_id is not None else None
    letters_range = "A" if len(new_letters) == 1 else f"A-{chr(64 + len(new_letters))}"
    lines = [f"{letter}) {new_options[letter]}" for letter in new_letters]
    state = parsed["state"] + "\nReply " + letters_range + "\n" + "\n".join(lines)
    return state, new_options, new_answers, new_label, new_teacher


def _json_bytes(value):
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


def cap_to_bytes(record, cap_bytes):
    """Keep state, the complete offered menu and bindings as one atomic unit.

    Oversized decisions are dropped and counted by the caller. Cutting an
    option or its state text loses mechanics and can contradict its binding;
    preserving all legal offered options takes precedence over retaining a row.
    """
    if _json_bytes(record) <= cap_bytes:
        return record, False
    raise ValueError(f"record {record.get('record_id')} exceeds {cap_bytes} bytes; "
                     "refusing to split state/menu/bindings")


def enrich_and_shard(fight_root, out_dir, lineage_id, match_id, engine_revision, cap_bytes):
    """Read this fight's own live decision log and write one gzip training shard.

    Never overwrites an existing shard file: lineage ids are unique per run
    (see build_lineage_id), so an existing file at this path means a prior
    run's data, not this run's, and must not be replaced.
    """
    rows = []
    for name in (decision_records.FILE_NAME + ".1", decision_records.FILE_NAME):
        path = fight_root / name
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    out_path = out_dir / f"{lineage_id}.jsonl.gz"
    # A *dangling* symlink planted at this exact path would pass an
    # exists() check (dangling links report False) and then have
    # gzip.open() create its target for real; resolve() catches that too.
    assert_path_owned(out_path, out_dir, "shard output")
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite an existing shard: {out_path}")
    truncated_count = rejected_count = written_count = 0
    with atomic_owned_new(out_path, out_dir) as raw, gzip.open(raw, "wt", encoding="utf-8") as stream:
        for row in rows:
            prompt = row.get("prompt")
            decision_id = row.get("decision_id")
            if isinstance(prompt, str):
                state, options, alias_payload, label, teacher_label = reshuffle_aliases(
                    prompt, row.get("answers"), row.get("chosen_id"), row.get("built_in_id"), decision_id)
            else:
                state, options, alias_payload = prompt, row.get("options") or {}, row.get("answers") or {}
                label, teacher_label = row.get("chosen_id"), row.get("built_in_id")
            record = {
                "record_id": f"{lineage_id}:{decision_id}",
                "lineage_id": lineage_id,
                "match_id": match_id,
                "decision_id": decision_id,
                "kind": row.get("kind"),
                "engine_revision": engine_revision,
                # Same length as the real hash below (hexdigest()[:16]), so
                # cap_to_bytes enforces the cap on the record's true final
                # size -- replacing it afterward cannot push the record over
                # a cap that was only measured before this field existed.
                "menu_hash": "0" * 16,
                "original_menu_hash": hashlib.sha256((prompt or "").encode("utf-8")).hexdigest()[:16],
                "state": state,
                "options": options,
                "alias_payload": alias_payload,
                "label": label,
                "teacher_label": teacher_label,
                "chosen": row.get("chosen"),
                "built_in_pick": row.get("built_in_pick"),
                "fallback": row.get("fallback"),
                "origin": "contemporaneous",
            }
            try:
                if validate_record(record):
                    raise ValueError("invalid training record")
                record, was_truncated = cap_to_bytes(record, cap_bytes)
            except ValueError:
                rejected_count += 1
                continue
            # menu_hash binds the shuffled text actually stored; the original
            # execution prompt has its own hash above.
            record["menu_hash"] = hashlib.sha256((record.get("state") or "").encode("utf-8")).hexdigest()[:16]
            truncated_count += int(was_truncated)
            written_count += 1
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    return written_count, truncated_count, rejected_count, out_path.stat().st_size


def run_fight(*, lineage_id, roster, map_name, battlefield, team_size, rng,
             scratch_root, app_root, max_rounds, out_dir, cap_bytes, providers_path,
             fight_timeout_s=FIGHT_WALL_CLOCK_S, engine_revision="unknown"):
    pids = rng.sample(sorted(roster), 2 * team_size)
    team1_pids, team2_pids = pids[:team_size], pids[team_size:]
    bundles, team1_ids, team2_ids = [], [], []
    for pid in team1_pids:
        actor_id = f"actor:factory.{pid}"
        bundles.append(compile_character(roster[pid], actor_id=actor_id))
        team1_ids.append(actor_id)
    for pid in team2_pids:
        actor_id = f"actor:factory.{pid}"
        bundles.append(compile_character(roster[pid], actor_id=actor_id))
        team2_ids.append(actor_id)
    primary_ids = team1_ids + team2_ids
    teams = {**{aid: "team:factory" for aid in team1_ids}, **{aid: "team:opponents" for aid in team2_ids}}
    positions = {**team_positions(battlefield, "team1", team1_ids, (2, 5)),
                 **team_positions(battlefield, "team2", team2_ids, (37, 5))}

    fight_root = scratch_root / "fights" / lineage_id
    # A pre-existing symlink at "fights" (or at this exact lineage path) would
    # otherwise make mkdir(parents=True) silently create/use a directory
    # outside the scratch root; resolve() below walks through any such link.
    assert_path_owned(fight_root, scratch_root, "fight root")
    mkdir_owned(fight_root, scratch_root)
    roster_copy = fight_root / "portable_characters"
    for pid in team1_pids + team2_pids:
        dest = roster_copy / pid
        assert_path_owned(dest, scratch_root, "fight roster pid directory")
        mkdir_owned(dest, scratch_root)
        dest_zip = dest / "current.zip"
        assert_path_owned(dest_zip, scratch_root, "fight roster zip")
        copy_owned_new(scratch_root / "portable_characters" / pid / "current.zip", dest_zip, scratch_root)

    started = time.monotonic()
    terminal_kind, error = None, None
    n_records = n_truncated = n_rejected = shard_bytes = 0
    try:
        combat = CombatService(app_root, fight_root)
        combat.controller = LocalDeterministicController()
        table = TabletopService(combat, fight_root)
        match_id = combat._finish_factory_match(
            bundles, primary_ids, teams, positions, battlefield, team1_ids, team2_ids,
            control_modes={aid: "MANUAL" for aid in primary_ids}, match_seed=lineage_id,
            display_name=f"D1 collect {lineage_id}", maximum_rounds=max_rounds)["match_id"]
        registry = ProviderRegistry(providers_path)
        provider = SelfPlayProvider()
        runner = SeatRunner(table, registry=registry, provider=provider,
                            render_png=False, background=False)
        provider.runner = runner
        for actor_id in primary_ids:
            runner.set_seat(match_id, actor_id, "MODEL", "selfplay")
        total_steps = 0
        while time.monotonic() - started < fight_timeout_s:
            state = table.state(match_id)
            if state["presentation"].get("terminal"):
                # presentation's own "terminal" is a plain bool (combat/presentation.py);
                # it carries no further structure to read a "kind" out of.
                terminal_kind = "terminal"
                break
            # A small chunk keeps this wall-clock check frequent: a single
            # pathological decision inside one drive() call would otherwise
            # only be caught by the harder per-fight subprocess timeout below.
            stepped = runner.drive(match_id, max_steps=FIGHT_DRIVE_CHUNK)
            total_steps += stepped
            if stepped == 0:
                terminal_kind = "stalled"
                break
        else:
            terminal_kind = "wall_clock_timeout"
        n_records, n_truncated, n_rejected, shard_bytes = enrich_and_shard(
            fight_root, out_dir, lineage_id, match_id, engine_revision, cap_bytes)
    except Exception as exc:  # a broken single fight must not stop the batch
        error = f"{type(exc).__name__}: {exc}"
    finally:
        if error is None:
            safe_rmtree(fight_root, scratch_root)
    return {"lineage_id": lineage_id, "map": map_name, "team_size": team_size,
            "records": n_records, "truncated": n_truncated, "rejected": n_rejected, "shard_bytes": shard_bytes,
            "wall_s": round(time.monotonic() - started, 2), "terminal": terminal_kind, "error": error,
            "retained_source": str(fight_root) if error else None}


def _run_fight_worker(kwargs, result_queue):
    result_queue.put(run_fight(**kwargs))


def run_fight_with_hard_timeout(**kwargs):
    """Run one fight in a subprocess with a hard kill: a pathological single
    decision inside the engine/controller can outlast run_fight's own
    cooperative wall-clock check (that check only runs between drive()
    calls), and must not be able to hang the whole batch."""
    ctx = multiprocessing.get_context("fork")
    queue = ctx.Queue()
    proc = ctx.Process(target=_run_fight_worker, args=(kwargs, queue))
    started = time.monotonic()
    fight_timeout_s = kwargs.get("fight_timeout_s", FIGHT_WALL_CLOCK_S)
    proc.start()
    proc.join(fight_timeout_s + HARD_KILL_GRACE_S)
    if proc.is_alive():
        proc.terminate()
        proc.join(5)
        if proc.is_alive():
            proc.kill()
            proc.join(5)
        # The deadline includes export: discard an unpublished partial before
        # retrying from persisted decisions. Keep the source if recovery fails.
        fight_root = kwargs["scratch_root"] / "fights" / kwargs["lineage_id"]
        n_records = n_truncated = n_rejected = shard_bytes = 0
        recovery_error = None
        try:
            discard_partial_shard(kwargs["out_dir"], kwargs["lineage_id"])
            if fight_root.exists():
                n_records, n_truncated, n_rejected, shard_bytes = enrich_and_shard(
                    fight_root, kwargs["out_dir"], kwargs["lineage_id"], "unknown-hard-kill",
                    kwargs.get("engine_revision", "unknown"), kwargs["cap_bytes"])
                safe_rmtree(fight_root, kwargs["scratch_root"])
        except Exception as exc:
            recovery_error = f"; recovery failed: {type(exc).__name__}: {exc}"
        return {"lineage_id": kwargs["lineage_id"], "map": kwargs["map_name"], "team_size": kwargs["team_size"],
                "records": n_records, "truncated": n_truncated, "rejected": n_rejected, "shard_bytes": shard_bytes,
                "wall_s": round(time.monotonic() - started, 2), "terminal": "hard_kill_timeout",
                "error": f"exceeded hard subprocess timeout ({fight_timeout_s + HARD_KILL_GRACE_S}s)" + (recovery_error or ""),
                "retained_source": str(fight_root) if fight_root.exists() else None}
    if not queue.empty():
        return queue.get()
    return {"lineage_id": kwargs["lineage_id"], "map": kwargs["map_name"], "team_size": kwargs["team_size"],
            "records": 0, "truncated": 0, "rejected": 0, "shard_bytes": 0,
            "wall_s": round(time.monotonic() - started, 2),
            "terminal": "worker_exited_without_result", "error": f"worker exit code {proc.exitcode}"}


def git_revision(app_root):
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=app_root,
                             capture_output=True, text=True, timeout=10, check=True)
        return out.stdout.strip()
    except Exception:
        return "unknown"


def build_run_id():
    """A fresh, unique namespace for one invocation of this script."""
    return f"{int(time.time())}-{uuid.uuid4().hex[:8]}"


def build_lineage_id(run_id, engine_revision, roster_fingerprint, seed, index, map_name, team_size):
    """Unique per run+fight: a second run (same or different seed) never
    collides with a prior one's lineage ids, even with an unchanged roster
    and revision, because run_id is fresh every invocation."""
    return (f"D1COLLECT-{run_id}-rev{engine_revision}-ros{roster_fingerprint}"
            f"-s{seed}-{index:05d}-{map_name}-{team_size}v{team_size}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--fights", type=int, default=6)
    parser.add_argument("--max-rounds", type=int, default=10)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--scratch-root", default="/var/tmp/auto-audit/d1data-scratch")
    parser.add_argument("--free-floor-gb", type=float, default=DEFAULT_FREE_FLOOR_GB)
    parser.add_argument("--cap-bytes", type=int, default=DEFAULT_CAP_BYTES)
    parser.add_argument("--fight-timeout-s", type=float, default=FIGHT_WALL_CLOCK_S,
                        help="Soft per-fight time budget; a busy host may need more than the default.")
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir).absolute()
    scratch_root = Path(args.scratch_root).absolute()
    reject_if_protected(out_dir, "--out-dir")
    reject_if_protected(scratch_root, "--scratch-root")
    assert_path_owned(out_dir, out_dir, "--out-dir")
    assert_path_owned(scratch_root, scratch_root, "--scratch-root")
    mkdir_owned(out_dir, out_dir, exist_ok=True)
    mkdir_owned(scratch_root, scratch_root, exist_ok=True)
    if disk_free_gb(scratch_root) < args.free_floor_gb or disk_free_gb(out_dir) < args.free_floor_gb:
        raise SystemExit(f"Free space below the {args.free_floor_gb} GB floor on scratch or output "
                         f"filesystem before any copy was made.")

    # All mutable service/runner files live in a fresh private run directory.
    # Never hand the engine a reused tree with pre-existing descendant links.
    run_id = build_run_id()
    scratch_root = scratch_root / f"run-{run_id}"
    mkdir_owned(scratch_root, scratch_root)
    providers_path = scratch_root / "providers.json"
    assert_path_owned(providers_path, scratch_root, "providers.json")
    with open_owned_new(providers_path, scratch_root) as stream:
        stream.write(json.dumps({"providers": [
        {"id": "selfplay", "kind": "d1", "model": "builtin-selfplay",
         "base_url": "http://127.0.0.1:1/v1", "timeout_s": 10}]}).encode("utf-8"))

    roster_dir, maps_dir = ensure_scratch_roster(scratch_root)
    roster = load_roster(roster_dir)
    maps = load_maps(maps_dir)
    map_names = sorted(maps)
    if not map_names:
        raise SystemExit("No usable maps found in the scratch copy.")

    engine_revision = git_revision(APP)
    roster_fingerprint = roster_hash(roster)

    total_records = total_bytes = total_truncated = total_rejected = fights_run = 0
    stopped_early = False
    for i in range(args.fights):
        if disk_free_gb(scratch_root) < args.free_floor_gb or disk_free_gb(out_dir) < args.free_floor_gb:
            print(f"stopping: free space below floor {args.free_floor_gb} GB on scratch or output filesystem")
            stopped_early = True
            break
        map_name = map_names[i % len(map_names)]
        team_size = TEAM_SIZES[i % len(TEAM_SIZES)]
        rng = random.Random(f"{args.seed}-{i}")
        lineage_id = build_lineage_id(run_id, engine_revision, roster_fingerprint, args.seed, i, map_name, team_size)
        result = run_fight_with_hard_timeout(lineage_id=lineage_id, roster=roster, map_name=map_name,
                           battlefield=maps[map_name], team_size=team_size, rng=rng,
                           scratch_root=scratch_root, app_root=APP, max_rounds=args.max_rounds,
                           out_dir=out_dir, cap_bytes=args.cap_bytes, providers_path=providers_path,
                           fight_timeout_s=args.fight_timeout_s, engine_revision=engine_revision)
        fights_run += 1
        total_records += result["records"]
        total_bytes += result["shard_bytes"]
        total_truncated += result["truncated"]
        total_rejected += result["rejected"]
        print(json.dumps(result))
    mb_per_100 = (total_bytes / 1e6) / (total_records / 100) if total_records else 0.0
    print(json.dumps({"summary": True, "run_id": run_id, "fights_run": fights_run,
                      "stopped_early": stopped_early, "total_records": total_records,
                      "total_truncated": total_truncated, "total_rejected": total_rejected,
                      "total_shard_bytes": total_bytes,
                      "mb_per_100_decisions": round(mb_per_100, 4)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
