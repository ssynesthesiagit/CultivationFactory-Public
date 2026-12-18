# MENUPRUNE1: lead-operated measurement only

No defaults or registry bytes change. Live registries still reject
max_options="all" and choices_bytes >4800. C requires explicit
experiment="menuprune1" at both the builder and packer, called only by this
tool. It retains all eligible first legal steps, including family variants,
non-representative movement and reaction combinations. It uses the existing
plan composer (not every permutation of future actions); existing navigation
pages remain pages. Large menus use A..Z, P27, P28...; no silent C byte trimming.

## Inputs: do not reconstruct omitted facts from a packed prompt

--decisions takes seat_decisions.jsonl. The private 577-row sample has
TURN/REACTION rows, answer bindings and opaque decision IDs, but no complete
view, legal menu, original provider row, ranking or tier evaluations.
Its prompt alone CANNOT supply a larger legal menu. Never relabel its
shortlist as "full". No sample prompt or derivative fixture is committed.

Prefer a read-only offline exact-state JSONL supplied using --states.
One row per response boundary:
- match_id, decision_id, attempt (0 when absent): exact join key;
- state.view: the redacted observation supplied to the seat;
- state.legal: complete redacted legal-key -> description binding;
- state.provider: original effective provider row, including original menu
  budget/count, primer, kind and seat style; not the experimental endpoint;
- state.ranked, state.scores: original ranked keys and numeric scoring components;
- state.limit: original choices plan limit (normally 3);
- state.repair: original repair string, if this is a repair;
- state.geometry: supplied geometry tag (otherwise "unknown");
- state.reference_top_k: MASTERMIND/TRICKY -> arrays of evaluated first-step
  legal keys (turns) or complete answer objects (reactions);
- state.useful_keys: first-step keys evaluated as useful by the offline scorer;
- state.useful_reactions: complete useful USE answers, with useful_keys=[].
  Missing useful_keys is UNKNOWN, never "every non-End action is useful".
  For reproducibility the lead should label usefulness with a documented,
  positive offline score versus End, never model reasoning.
- Optional state.pages: original RankedPages snapshot attributes (first,
  remaining, history, page_number, detail_offset, rule_offsets,
  situation_offset), plus state.selected_steps. Preserve the response's
  attempt to distinguish navigation/repair frames sharing one decision ID.

An enriched decisions row may contain state directly. Exact-state sidecars
should be extracted from copied capture data, not by contacting live 8765.
The lane does NOT provide missing private state.

As a limited backfill, --captures COPY/Combat/Matches --providers ORIGINAL.json
uses score_seat_tactics.capture_menus, which verifies replayed journal hashes.
Only TURN boundaries are recoverable by that older helper; modern expanded
menus/Dao/ranking may differ. EVERY replay verifies reconstructed A prompt
bytes against the recorded prompt. Drift or missing state emits an error row
without inference. STEP/reactions need exact-state sidecars. Missing tier
evaluations and geometry remain unknown. Errors are evidence, not removed rows.

## Host commands (lead only; use heavyq/pueue host experiment queue)

The lane runs none of these model requests. Set paths on the host:
```sh
cd /var/tmp/auto-audit/wt-menuprune-1/APP
PY="$HOME/Projects/CultivationFactory/.venv/bin/python"
DECISIONS=/path/to/offline/seat_decisions.jsonl
STATES=/path/to/offline/exact-states.jsonl
LIVE_MATCHES=/path/to/owner/UserData/Combat/Matches
OUT=/path/to/d1-fights/owner-requests/menuprune1
```
Do not point --captures at LIVE_MATCHES. The safety check reads live receipts
only, never loads a repairing store or calls a service. It refuses any
unfinished unpaused fight (conservative: not only manual/human seats).
Missing/corrupt safety data fails closed. Paused saves are not active fights.
Checks happen before generation and immediately before each inference.
The host operator must supply the actual owner matches directory.

For each model, run A, B, C in that order against IDENTICAL inputs:
```sh
for ARM in A B C; do
  "$PY" tools/menuprune_replay.py --decisions "$DECISIONS" --states "$STATES" \
    --endpoint http://127.0.0.1:11461 --protocol systemone --model d1-omni-2b \
    --arm "$ARM" --max-decisions 200 --timeout 60 \
    --live-matches "$LIVE_MATCHES" --out "$OUT/d1-omni-2b-$ARM.jsonl"
done
for ARM in A B C; do
  "$PY" tools/menuprune_replay.py --decisions "$DECISIONS" --states "$STATES" \
    --endpoint http://127.0.0.1:11452 --protocol local-app --model d1-600m \
    --arm "$ARM" --max-decisions 200 --timeout 60 \
    --live-matches "$LIVE_MATCHES" --out "$OUT/d1-600m-$ARM.jsonl"
done
# Use Luna's configured model name, OpenAI-compatible base URL and key-env
# NAME; do not place a credential in the URL or command.
for ARM in A B C; do
  "$PY" tools/menuprune_replay.py --decisions "$DECISIONS" --states "$STATES" \
    --endpoint "$LUNA_BASE_URL" --protocol openai --model "$LUNA_MODEL" \
    --key-env LUNA_API_KEY --arm "$ARM" --max-decisions 200 --timeout 60 \
    --live-matches "$LIVE_MATCHES" --out "$OUT/luna-$ARM.jsonl"
done
"$PY" tools/menuprune_report.py "$OUT"/*.jsonl --expected-decisions 200 \
  --json "$OUT/summary.json" > "$OUT/report.md"
```
Submit the commands through the lead's host queue, not a lane pytest wrapper.
No Haiku/Sol. Load models first; the lead unloads d1 after 1 hour idle.
The harness does not control model loading or touch the AI app.

Protocol contract: openai uses BASE/chat/completions (include /v1 in BASE
when needed); d1 uses BASE/decide state/options. local-app and systemone use
BASE/session then BASE/decide with named action questions and X-D1-Token.
systemone is the uncapped named-question variant, pending SEATD1SYS1 deployment;
the lead must verify that deployment exposes this contract before using it.
Only local-app checks the serialized 6000-character limit; overflow is retained
as an error, not a smaller C menu or an extra request.

All runs set nice=19, make <=200 decision requests per model/arm/output,
at most one inference per selected response, <=5 HTTP requests/sec including
session requests, no model retries. Resume skips prior identities, rejects
changed-state reuse, and counts failures toward the cap. Use one output per
model/arm; do not defeat the cap by creating more outputs. PSI pauses at local
full avg60 >5%; pass --psi /proc/pressure/io --psi /mounted/Swarmlord/io
(and a mounted Tabik file when running elsewhere) to monitor both hosts.
Unreadable PSI fails closed. The lead owns providing fresh remote PSI files.

Selection round-robins kind/geometry strata (unknown is explicit). Requested
200 is a maximum, not an assertion that 200 reconstructible states exist.
A rerun does not silently retry failed inference rows: preserve partial runs.

## Reading the report

Observation table shows denominators for every boolean metric, mean menu
count/bytes, candidate-generation ms separately from inference ms, errors and
fallbacks. Generation timing includes the selected arm's own builders/packing,
not A comparison work, disk reconstruction, throttling or offline tier scoring.
Inference time is wall-clock transport including rate limit/session overhead;
endpoint d1 ms is NOT confused with end-to-end transport latency.
"Fallback" marks a failed request/build; fallback_pick is separate and is
never counted as a model pick or valid agreement.

Built-in coverage compares executable identity, not the old letter's position.
Top-k coverage counts evaluated references, not a guessed rank from prompt text.
Larger-only means complete answer absent from reconstructed A's offered menu.
END-while-useful only counts pure End, not an action plan ending in implicit End.

Legacy live selection changes family/composition/order with max_options.
The harness uses the SAME recorded ranking inputs, preserves incumbent order
for shared plans in B/C, and retains incumbent plan compositions in C.
New C plans follow the incumbent alternatives (End remains at its incumbent
end of the list). It also reports common-order changes after packing; any
remaining change is a confound, not evidence for a size-only effect. Paired
stop eligibility excludes such rows, errors, missing arms, mismatched state
hashes and failed A byte identity. Complete successful triplets must meet
--expected-decisions (100 can be selected explicitly on both tools) before
>=95% three-way agreement says stop. Output also shows AB/AC/BC agreement.

Decision replay establishes neither useful-action execution nor win rate.
Only the lead decides whether differences justify phase 2 (<=40 fights per
model/arm, fixed seed, side swaps, executed plans, fallbacks and 95% intervals).
Keep observations, measurements and recommendations separate; any default
change requires its own reviewed branch.
