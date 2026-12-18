# D1 data collection: running the collector and getting a training file

## What this is

`APP/tools/d1_collect.py` runs built-in-AI-vs-built-in-AI fights in-process
(no browser, no server) and writes one gzip-compressed JSONL shard per fight
into an output directory you choose. Every decision in a shard already
matches the record contract (`D1_K3_FACTORY_TRAINING_PLAN_2026-10-11.md`
§3.1): model input is the acting creature's own perception-filtered view
plus the complete offered plans under short letter aliases; the binding
(lineage id, engine revision, menu hash, alias→payload map) is kept
alongside, not mixed into the model-visible text.

It reuses the exact same `agent_seats.runner.SeatRunner` / `TabletopService`
path the live app uses for model seats, so the fog/perception redaction is
the already-reviewed one (`own_view`, `combat.senses.perception`), not a
new reimplementation. Every seat is a "MODEL" seat whose `SelfPlayProvider`
reads the exact offered letter→payload binding and the built-in
controller's own pick from a documented self-play seam on `SeatRunner`
(`_last_choice_binding` in `agent_seats/runner.py`) and answers with the
alias whose payload *is* that pick — never a fixed letter, since
`agent_seats/choices.py`'s budget packing can drop the controller's own
alternative from the offered menu. The collector also re-letters every
record deterministically per decision before writing it to the shard, so
the live execution's letter order (which can otherwise place the
controller's own pick first) never leaks the answer's position into the
training data.

## Running it as a pueue job on Tabik

```
nohup python3 /var/tmp/auto-tools/heavyq.py run --label D1DATA-collect -- \
  nice -n 10 python3 /path/to/CultivationFactory/APP/tools/d1_collect.py \
    --out-dir /var/tmp/d1-training/raw \
    --fights 2000 \
    --max-rounds 10 \
    --seed 1 \
    --scratch-root /var/tmp/d1-training/scratch \
    --free-floor-gb 40 \
    --fight-timeout-s 90 \
  > /var/tmp/d1-training/collect.log 2>&1 &
```

- `--out-dir`: where the gzip shards land. **Never point this at, under, or
  above `~/.local/state/cultivation-factory`** (symlinks are resolved first)
  — the script refuses to run if you try. Use a scratch path on a drive
  with room (both `--out-dir`'s and `--scratch-root`'s filesystems are
  checked for free space before the one-time roster/map copy and before
  each fight; it stops itself once either drops below `--free-floor-gb`,
  default 40 GB).
- `--scratch-root`: same live-root protection as `--out-dir`. A fresh,
  read-only copy of the live portable roster
  (`~/.local/state/cultivation-factory/portable_characters`) and the usable
  maps (the owner's `bamboo-road`/`wooden-dungeon` plus every non-retired
  `combat/maps/builtin-*.json`) is made in `<scratch-root>/run-<run_id>/`
  for each invocation. Existing descendant links in an older scratch tree
  are never reused. File creation is exclusive and uses no-follow parent
  and leaf descriptors; directory creation also uses no-follow parents.
  Each fight gets its own throwaway userdata root under
  `<scratch-root>/run-<run_id>/fights/<lineage_id>/`, deleted as soon as that fight's
  shard is written (only ever a path strictly under `--scratch-root` is
  ever deleted) — nothing under `--scratch-root` or `--out-dir` ever
  touches the live app's data.
- `--fight-timeout-s` (default 90): soft per-fight time budget, checked
  between small chunks of decisions so a single pathological decision can't
  hide past it; a hard subprocess kill follows 30s after that if the fight
  is still running, salvaging whatever decisions it logged before being
  killed rather than discarding them. Raise this on a busy host — actual
  measured fights under heavy, unrelated host contention took up to ~630s.
- Every lineage id is unique per *invocation* (a fresh run id plus the
  engine revision and a roster-content hash, not just seed+index), and
  `enrich_and_shard()` refuses to overwrite an existing shard file. A
  second run — same or different seed — can never silently clobber a
  previous run's data.
- For 4 parallel workers on Tabik's 16 cores, launch 4 separate heavyq jobs
  with the same `--out-dir`/`--scratch-root` but different `--seed`
  (each invocation already gets its own unique lineage namespace, so
  shard filenames never collide even with the same seed).
- Parallel invocations use separate private run directories, including
  separate roster/map copies. Budget disk space for one copy per worker.
  Once an invocation has ended, its `run-<run_id>` copy may be removed.

Each run prints one JSON line per fight (`records`, `truncated`, `rejected`,
`shard_bytes`, `wall_s`, `terminal`) and a final `"summary": true` line with
totals and `mb_per_100_decisions` — grep the log for `"summary"` to check a
run without re-reading every shard. `rejected` counts invalid decisions
and complete records exceeding `--cap-bytes`. State, menu, and bindings
are kept together: oversized rows are dropped, with every offered legal
option preserved in accepted rows. `truncated` remains zero. Exported
options and bindings both iterate in sorted order by their new letters.

## Validating a batch

```
python3 APP/tools/d1_validate.py /var/tmp/d1-training/raw/*.jsonl.gz
```

Exits 0 and prints a count on success; exits 1 and prints every offending
line otherwise. It checks the record schema (required fields and types —
`state`/`alias_payload` must always be present; `label` must name a real
offered alias whose payload equals `chosen`. A non-null `teacher_label`
must bind to the built-in pick, and TURN `chosen` begins with that pick), a
structural no-hidden-info invariant (a position token `(x,y)` may only
appear on a line `build_prompt()` is known to put one on — an actor's own
HP/Threat/Ally/Defeated line, or an offered option's own destination), and
a teacher-contamination check (no raw `chosen`/`built_in_pick` payload
string of at least eight characters may appear verbatim in the model-visible
`state` text, and explicit `built_in_pick`/`teacher_label` hints of any length
are rejected in both state and option text). See the
module docstring for this check's limits — it is a structural check on the
collector's own output, not an independent re-derivation of what the
acting creature actually perceived; end-to-end perception correctness has
its own regression in `tests/test_d1_collect.py`.

## Collector training files and separate legacy exports

The live app's own recorder (`agent_seats/decision_records.py`) writes to
`seat_decisions.jsonl` under the *live* userdata root during normal play;
`APP/tools/seat_records_export.py` turns that (plus, with
`--backfill-matches`, old saved fights' own `Agent_Decisions.jsonl` logs)
into a **legacy export schema, not the D1 collector contract**. Do not
concatenate legacy live/backfill exports into a D1 training file. They lack
`record_id`, `lineage_id`, `engine_revision`, both menu hashes, `alias_payload`
and `origin`; backfill rows have `state=None`. Choices-profile live rows also
retain the original teacher-preferred ordering. They fail `d1_validate.py`
and can teach the model to select an option by its position.

The collector shards already use the D1 contract and need no legacy export
step. For a separate legacy archive (using an offline copy of the recorder
and saved fights):

```
python3 APP/tools/seat_records_export.py \
  --data-dir /var/tmp/d1-legacy/source-copy \
  --out /var/tmp/d1-legacy/live_rows.jsonl \
  --backfill-matches /var/tmp/d1-legacy/source-copy/Combat/Matches
```

This is where the two exporter bugs fixed in this change mattered: before
the fix, a saved fight's own decision log could duplicate a decision
already present in the live log (same match, same decision, counted
twice), and a backfilled row silently dropped the actual executed answer
and the built-in's raw pick. Both are fixed by giving every decision a
`decision_id` that is saved in *both* places (it only lived in the live
record before) and skipping a backfilled row only when that
`(match_id, decision_id)` pair already has a live row; older saved rows
that predate this change have no `decision_id` and are kept rather than
guessed at.

To combine **collector shards only**, validate every shard first, then
decompress each shard once into a new training file:

```
python3 APP/tools/d1_validate.py /var/tmp/d1-training/raw/*.jsonl.gz && \
for shard in /var/tmp/d1-training/raw/*.jsonl.gz; do zcat "$shard"; done \
  > /var/tmp/d1-training/combined.jsonl
```

Legacy records need separate normalization and filtering before D1 training:
recover the complete actor-visible prompt and offered payload bindings from
contemporaneous evidence; reject rows where those are missing (including
backfill with no prompt); recover provenance and engine revision rather than
guessing; re-letter and reorder the full menu independently of the teacher;
bind hashes to the stored and original prompts; keep labels separate from
model input; then validate the converted rows against `d1_validate.py`.
No legacy-to-D1 converter is provided here. Deduplication alone does not
make a legacy export suitable for D1 training.

## Interrupted exports

Final shard names appear only after the gzip stream is complete; an export
writes a hidden `.LINEAGE.jsonl.gz.partial` file first. After a hard timeout,
the parent joins the worker, removes only that lineage's partial file, and
retries export from the persisted decision log. A recovery error is reported
for that fight without stopping subsequent fights. On any fight/export error,
`retained_source` names the fight directory kept for manual recovery; remove
it only after recovering or deliberately discarding those decisions. Existing
final shards are never overwritten, even during recovery.
